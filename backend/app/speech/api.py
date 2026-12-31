from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request
from sqlalchemy import update
from starlette.concurrency import run_in_threadpool

from app.lore.document import LoreError
from app.runtime.api import service
from app.runtime.service import RuntimeService
from app.speech import service as speech
from app.speech.models import SpeechJob

router = APIRouter(prefix="/api/v1/transcriptions", tags=["speech"])
Service = Annotated[RuntimeService, Depends(service)]


@router.post("", status_code=202)
async def create(
    request: Request,
    svc: Service,
    idempotency_key: Annotated[str, Header(min_length=8, max_length=100)],
) -> dict[str, Any]:
    if request.headers.get("content-type", "").split(";")[0] != "audio/wav":
        raise LoreError("audio_format", "WAV ses dosyası gerekiyor.", 415)
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > speech.MAX_BYTES:
            raise LoreError("audio_size", "Ses dosyası çok büyük.", 413)
        body.extend(chunk)

    def persist() -> dict[str, Any]:
        job, created = speech.submit(svc.db, svc.owner, idempotency_key, bytes(body))
        if created:
            speech.enqueue(svc.db, job)
        return speech.output(svc.db, job)

    return await run_in_threadpool(persist)


@router.get("/{identity}")
def result(identity: UUID, svc: Service) -> dict[str, Any]:
    return speech.output(svc.db, speech.owned(svc.db, svc.owner, str(identity)))


@router.post("/{identity}/resume", status_code=202)
def resume(identity: UUID, svc: Service) -> dict[str, Any]:
    job = speech.owned(svc.db, svc.owner, str(identity))
    speech.enqueue(svc.db, job)
    return speech.output(svc.db, job)


@router.post("/{identity}/cancel")
def cancel(identity: UUID, svc: Service) -> dict[str, Any]:
    job = speech.owned(svc.db, svc.owner, str(identity))
    svc.db.execute(
        update(SpeechJob)
        .where(
            SpeechJob.id == job.id, SpeechJob.status.not_in(["completed", "expired", "cancelled"])
        )
        .values(status="cancelled", audio=None)
    )
    svc.db.commit()
    svc.db.refresh(job)
    return speech.output(svc.db, job)
