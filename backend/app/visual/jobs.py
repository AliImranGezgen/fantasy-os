"""Explicit, at-most-once paid generation on the existing runtime queue."""

from typing import Any
from uuid import UUID, uuid4

from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.lore.document import LoreError
from app.lore.service import LoreService, now
from app.models import User
from app.runtime.gateway import Blocked, reserve_call
from app.runtime.models import Task
from app.runtime.schemas import ImageBrief
from app.runtime.service import digest, event
from app.visual import library, provider, storage
from app.visual.brief import BriefInput, prepare
from app.visual.models import Image


class Generation(BriefInput):
    brief_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    request_key: UUID


def preview(
    lore: LoreService, body: BriefInput, files: list[tuple[str, bytes]] | None = None
) -> dict[str, Any]:
    s = get_settings()
    refs = []
    inherited = {}
    with lore.storage.lock(shared=True):
        for uid in body.reference_ids:
            row = library.owned(lore, str(uid))
            ref = library.output(lore, row)
            if ref["status"] != "canon":
                raise LoreError("invalid_reference", "Güncel, onaylı bir referans seçin.")
            raw = storage.media(lore.storage, ref)
            if files is not None:
                files.append((ref["format"], raw))
            refs.append(ref)
            for src in ref["sources"] + ref.get("inherited", []):
                inherited[src["entity_id"]] = {k: v for k, v in src.items() if k != "passage"}
        if len(inherited) > 12:
            raise LoreError("reference_limit", "Daha az kaynak içeren referanslar seçin.")
        result = prepare(lore, body, refs)
        result.update(
            model=s.image_model,
            enabled=s.image_enabled,
            estimate_micros=provider.estimate(result["prompt"], len(refs)),
            inherited=list(inherited.values()),
            reference_checksums=[r["checksum"] for r in refs],
        )
        result["brief_hash"] = digest(
            [
                lore.owner,
                body.model_dump(mode="json"),
                result,
                s.image_text_rate,
                s.image_input_rate,
                s.image_output_rate,
            ]
        )
        return result


def submit(lore: LoreService, body: Generation) -> Task:
    db = lore.db
    key = "image:" + str(body.request_key)
    fingerprint = digest(body.model_dump(mode="json"))
    db.execute(select(User).where(User.id == lore.owner).with_for_update()).scalar_one()
    existing = db.scalar(select(Task).where(Task.owner_id == lore.owner, Task.request_key == key))
    if existing:
        if existing.input_hash != fingerprint:
            raise LoreError("conflict", "İstek anahtarı farklı içerikle kullanıldı.")
        # Release the owner lock before waiting on Redis or a worker's task lock.
        db.commit()
        return existing
    options = body.model_dump(mode="json", exclude={"brief_hash", "request_key"})
    brief = preview(lore, BriefInput.model_validate(options))
    if not brief["enabled"]:
        raise LoreError("blocked_provider", "Görsel üretimi kapalı.", 503)
    if body.brief_hash != brief["brief_hash"]:
        raise LoreError("stale", "Kaynaklar veya ücret değişti. Özeti yenileyin.")
    identity = str(uuid4())
    task = Task(
        id=identity,
        owner_id=lore.owner,
        request_key=key,
        input_hash=fingerprint,
        original=body.original,
        status="pending",
        state={
            "image_id": identity,
            "sources": [
                {**{k: v for k, v in src.items() if k != "path"}, "document": src["path"]}
                for src in brief["sources"]
            ],
            "image_brief": {k: brief[k] for k in ImageBrief.model_fields},
        },
        request=dict(image=options, brief_hash=body.brief_hash),
        budget_micros=int(get_settings().image_task_budget_usd * 1e6),
        created_at=now(),
        updated_at=now(),
    )
    db.add(task)
    db.flush()
    event(db, task, "image_requested")
    db.commit()
    return task


def finish(db: Session, task: Task, status: str, error: str | None = None) -> None:
    task.status, task.error, task.updated_at = status, error, now()
    event(db, task, status, code=error)
    db.commit()


def execute(db: Session, task: Task) -> dict[str, str]:
    """Caller owns the task advisory lock. Reentry can only finish publication."""
    db.refresh(task, with_for_update=True)
    try:
        if task.status == "publishing":
            lore = LoreService(db, task.owner_id)
            with lore.storage.lock():
                row = library.owned(lore, task.id)
                if row.status == "publishing":
                    storage.publish(lore.storage, row.record)
                    row.status = "draft"
                finish(db, task, "completed")
        elif task.status == "generating":
            finish(db, task, "uncertain", "interrupted")
        elif task.status in {"pending", "queued", "pending_queue"}:
            run(db, task)
    except Exception as exc:
        db.rollback()
        db.refresh(task)
        code = exc.code if isinstance(exc, (Blocked, LoreError)) else "image_failed"
        if task.status == "generating":
            status = "failed" if code == "provider_rejected" else "uncertain"
        elif task.status == "publishing":
            status = "publishing" if db.get(Image, task.id) else "failed"
        elif code in {"source_changed", "invalid_reference", "not_found"}:
            status = "stale"
        elif code in {"blocked_provider", "budget_exhausted", "stale"}:
            status = code
        else:
            status = "failed"
        finish(db, task, status, code)
    return dict(task_id=task.id, status=task.status)


def run(db: Session, task: Task) -> None:
    s = get_settings()
    if not s.image_enabled or not s.openai_api_key:
        raise Blocked("blocked_provider")
    lore = LoreService(db, task.owner_id)
    options = task.request["image"]
    files: list[tuple[str, bytes]] = []
    with lore.storage.lock(shared=True):
        brief = preview(lore, BriefInput.model_validate(options), files)
        if brief["brief_hash"] != task.request["brief_hash"]:
            raise Blocked("stale")
        library.capacity(lore, 7 * 1024**2)
        task.status = "generating"
        task.updated_at = now()
        task.attempts += 1
        task.budget_micros = min(task.budget_micros, int(s.image_task_budget_usd * 1e6))
        event(db, task, "generating")
        charge = reserve_call(
            db, task, "image", s.image_model, brief["estimate_micros"], "visual-1"
        )
    raw, usage = provider.generate(brief["prompt"], options, files)
    cost = provider.reconcile(charge, usage)
    finish(
        db,
        task,
        "publishing",
        "usage_exceeded_reservation" if cost > charge.reserved_micros else None,
    )
    record = {
        **brief,
        **options,
        "id": task.id,
        "provider": "openai",
        "cost_micros": cost,
        "cost_confirmed": charge.status == "complete",
    }
    library.save(lore, raw, task.request_key, options["entity_ids"], generation=record)
    finish(db, task, "completed", task.error)
