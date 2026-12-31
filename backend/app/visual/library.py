"""Publication evidence, review and revision checks under the vault writer lock."""

import shutil
from typing import Any
from uuid import uuid4

from sqlalchemy import func, select

from app.config import get_settings
from app.lore.document import LoreError, checksum
from app.lore.service import LoreService, now
from app.runtime.schemas import ApprovalDecision
from app.runtime.service import digest
from app.visual import storage
from app.visual.models import Image, Subject


def owned(lore: LoreService, identity: str) -> Image:
    row = lore.db.scalar(select(Image).where(Image.id == identity, Image.owner_id == lore.owner))
    if not row:
        raise LoreError("not_found", "Görsel bulunamadı.", 404)
    return row


def current(lore: LoreService, record: dict[str, Any]) -> bool:
    try:
        checked = set()
        for src in record["sources"] + record.get("inherited", []):
            key = (src["entity_id"], src["path"], src["revision"], src["checksum"], src["status"])
            if key in checked:
                continue
            checked.add(key)
            entity = lore.entity(src["entity_id"])
            if (
                not entity.available
                or entity.revision != src["revision"]
                or entity.checksum != src["checksum"]
                or entity.path != src["path"]
                or entity.status != src["status"]
                or checksum(lore.storage.read(entity.path)) != entity.checksum
            ):
                return False
    except LoreError:
        return False
    return True


def output(lore: LoreService, row: Image) -> dict[str, Any]:
    status = row.status
    if status == "publishing":
        raise LoreError("publishing", "Dosyalar henüz yayımlanmadı.")
    proof = digest(row.record)
    if not current(lore, row.record) or (status == "canon" and row.decision_hash != proof):
        status = "stale"
    return {**row.record, "status": status, "proposal_hash": proof}


def decide(lore: LoreService, identity: str, body: ApprovalDecision) -> dict[str, Any]:
    with lore.storage.lock():
        row = owned(lore, identity)
        record = output(lore, row)
        if record["status"] != "draft" or record["proposal_hash"] != body.proposal_hash:
            raise LoreError("stale_approval", "Görseli ve kaynakları yeniden inceleyin.")
        storage.media(lore.storage, row.record)
        if body.decision == "approve" and any(
            src["status"] != "canon" for src in record["sources"]
        ):
            raise LoreError(
                "draft_source", "Önce taslak kaynakları onaylayıp yeni görsel hazırlayın."
            )
        row.status = "canon" if body.decision == "approve" else "rejected"
        row.decision_hash = body.proposal_hash
        row.decided_at = now()
        lore.db.commit()
        return output(lore, row)


def capacity(lore: LoreService, additional: int = 0) -> dict[str, int]:
    s = get_settings()
    used = int(
        lore.db.scalar(select(func.sum(Image.byte_count)).where(Image.owner_id == lore.owner)) or 0
    )
    free = shutil.disk_usage(lore.storage.root).free
    if additional and (
        used + additional > s.image_storage_bytes or free - 2 * additional < s.image_min_free_bytes
    ):
        raise LoreError("storage_limit", "Görsel depolama sınırına ulaşıldı.", 507)
    return dict(used_bytes=used, limit_bytes=s.image_storage_bytes, free_bytes=free)


def save(
    lore: LoreService,
    raw: bytes,
    key: str,
    subjects: list[str],
    *,
    generation: dict[str, Any] | None = None,
) -> Image:
    fmt, width, height, thumb = storage.validate(raw)
    size = f"{width}x{height}"
    db = lore.db
    with lore.storage.lock():
        row = db.scalar(select(Image).where(Image.owner_id == lore.owner, Image.request_key == key))
        if row:
            if row.record["checksum"] != checksum(raw) or row.record["entity_ids"] != subjects:
                raise LoreError("conflict", "Aynı anahtarla farklı görsel kaydedilemez.")
            if row.status != "publishing":
                return row
        else:
            if generation:
                if size != generation["size"] or fmt != generation["format"]:
                    raise LoreError(
                        "invalid_output", "Sağlayıcı beklenen görüntü biçimini döndürmedi."
                    )
                identity = generation["id"]
                data = generation
            else:
                sources = []
                for uid in subjects:
                    entity = lore.entity(uid)
                    if entity.status != "canon":
                        raise LoreError("draft_source", "Onaylı varlık seçin.")
                    sources.append(
                        dict(
                            entity_id=uid,
                            name=entity.name,
                            path=entity.path,
                            status=entity.status,
                            revision=entity.revision,
                            checksum=entity.checksum,
                            passage="",
                        )
                    )
                identity = str(uuid4())
                data = dict(
                    original="Referans yüklemesi",
                    prompt="",
                    provider="upload",
                    model="",
                    sources=sources,
                    reference_ids=[],
                    cost_micros=0,
                    quality="original",
                )
                if not current(lore, data):
                    raise LoreError("stale", "Kaynak güncel değil.")
            stamp = now()
            record = {
                **data,
                "id": identity,
                "owner_id": lore.owner,
                "entity_ids": subjects,
                "created_at": stamp.isoformat(),
                "checksum": checksum(raw),
                "thumbnail_checksum": checksum(thumb),
                "width": width,
                "height": height,
                "format": fmt,
                "size": size,
                "status": "draft",
                "path": f"Visuals/{identity}.md",
            }
            count = len(raw) + len(thumb) + 16384
            capacity(lore, count)
            row = Image(
                id=identity,
                owner_id=lore.owner,
                request_key=key,
                record=record,
                created_at=stamp,
                status="publishing",
                byte_count=count,
            )
            db.add(row)
            db.flush()
            db.add_all(Subject(image_id=identity, entity_id=uid) for uid in subjects)
            db.commit()
        storage.stage(lore.storage, row.id, raw, thumb)
        storage.publish(lore.storage, row.record)
        row.status = "draft"
        db.commit()
        return row
