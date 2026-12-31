from threading import BoundedSemaphore
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Header, Query, Request, Response
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from app.lore.api import Service
from app.lore.document import LoreError
from app.runtime.models import Task
from app.runtime.schemas import ApprovalDecision
from app.runtime.tasks import IMAGE_WAITING, enqueue
from app.visual import jobs, library, storage
from app.visual.brief import BriefInput
from app.visual.models import Image, Subject

router = APIRouter(prefix="/api/v1/images", tags=["images"])
uploads = BoundedSemaphore(2)


@router.post("/brief")
def brief(body: BriefInput, svc: Service) -> dict[str, Any]:
    result = jobs.preview(svc, body)
    svc.db.commit()
    return result


@router.post("/generate", status_code=202)
def generate(body: jobs.Generation, svc: Service) -> dict[str, str]:
    task = jobs.submit(svc, body)
    if task.status in IMAGE_WAITING:
        enqueue(svc.db, task)
    return dict(task_id=task.id, status=task.status)


@router.post("/{identity}/cancel")
def cancel(identity: UUID, svc: Service) -> dict[str, str]:
    task = svc.db.scalar(
        select(Task).where(Task.id == str(identity), Task.owner_id == svc.owner).with_for_update()
    )
    if not task or "image" not in task.request:
        raise LoreError("not_found", "Görsel görevi bulunamadı.", 404)
    if task.status not in IMAGE_WAITING:
        raise LoreError("started", "Bu görev artık iptal edilemez.")
    jobs.finish(svc.db, task, "cancelled")
    return dict(task_id=task.id, status=task.status)


@router.post("/upload")
async def upload(
    request: Request,
    svc: Service,
    idempotency_key: Annotated[UUID, Header()],
    entity_ids: Annotated[list[UUID], Query(min_length=1, max_length=5)],
) -> dict[str, Any]:
    if len(set(entity_ids)) != len(entity_ids):
        raise LoreError("duplicate", "Her varlığı bir kez seçin.", 422)
    if not uploads.acquire(blocking=False):
        raise LoreError("busy", "Yükleme sürüyor, biraz sonra tekrar deneyin.", 429)
    try:
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > storage.MAX_BYTES:
                raise LoreError("image_size", "Görsel 6 MiB sınırını aşıyor.", 413)
            data.extend(chunk)

        def persist() -> dict[str, Any]:
            row = library.save(
                svc, bytes(data), "upload:" + str(idempotency_key), list(map(str, entity_ids))
            )
            return library.output(svc, row)

        return await run_in_threadpool(persist)
    finally:
        uploads.release()


@router.get("")
def gallery(
    svc: Service,
    limit: int = Query(12, ge=1, le=24),
    offset: int = Query(0, ge=0, le=100000),
    approved: bool = False,
    entity_id: UUID | None = None,
) -> dict[str, Any]:
    query = select(Image).where(Image.owner_id == svc.owner, Image.status != "publishing")
    if approved:
        query = query.where(Image.status == "canon")
    if entity_id:
        query = query.join(Subject).where(Subject.entity_id == str(entity_id))
    rows = svc.db.scalars(
        query.order_by(Image.created_at.desc(), Image.id).offset(offset).limit(limit + 1)
    ).all()
    with svc.storage.lock(shared=True):
        items = [library.output(svc, row) for row in rows[:limit]]
    return dict(
        items=[item for item in items if not approved or item["status"] == "canon"],
        has_more=len(rows) > limit,
        storage=library.capacity(svc),
    )


@router.get("/{identity}")
def detail(identity: UUID, svc: Service) -> dict[str, Any]:
    with svc.storage.lock(shared=True):
        return library.output(svc, library.owned(svc, str(identity)))


@router.post("/{identity}/decision")
def decide(identity: UUID, body: ApprovalDecision, svc: Service) -> dict[str, Any]:
    return library.decide(svc, str(identity), body)


@router.get("/{identity}/media")
def media(
    identity: UUID, svc: Service, thumbnail: bool = False, download: bool = False
) -> Response:
    row = library.owned(svc, str(identity))
    if row.status == "publishing":
        raise LoreError("publishing", "Görsel henüz hazır değil.")
    raw = storage.media(svc.storage, row.record, thumbnail)
    fmt = "jpeg" if thumbnail else row.record["format"]
    mode = "attachment" if download else "inline"
    return Response(
        raw,
        media_type="image/" + fmt,
        headers={
            "Cross-Origin-Resource-Policy": "same-origin",
            "Content-Security-Policy": "default-src 'none'",
            "Content-Disposition": f'{mode}; filename="{identity}.{fmt}"',
        },
    )
