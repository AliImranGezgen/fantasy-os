"""Bounded private WAV jobs; no automatic idea submission."""

import math
import struct
from datetime import UTC, timedelta
from typing import Any, cast
from uuid import uuid4

from openai import OpenAI
from redis.exceptions import RedisError
from sqlalchemy import case, func, select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import session_factory
from app.jobs import get_queue, get_redis
from app.lore.document import LoreError, checksum
from app.lore.service import now
from app.models import User
from app.runtime.models import Usage
from app.speech.models import SpeechJob

MAX_BYTES = 3_000_000


def duration(raw: bytes) -> int:
    # Accept the browser encoder's exact PCM container. Extra data chunks or
    # misleading headers must not let provider duration exceed our reservation.
    size = len(raw) - 44
    if (
        not 0 < size <= 90 * 32000
        or size % 2
        or raw[:44]
        != struct.pack(
            "<4sI8sIHHIIHH4sI",
            b"RIFF",
            size + 36,
            b"WAVEfmt ",
            16,
            1,
            1,
            16000,
            32000,
            2,
            16,
            b"data",
            size,
        )
    ):
        raise LoreError(
            "invalid_audio", "16 kHz tek kanallı PCM16 WAV ve en fazla 90 saniye gerekiyor.", 422
        )
    return math.ceil(size / 32)


def expire(db: Session) -> None:
    batch = (
        select(SpeechJob.id)
        .where(SpeechJob.expires_at <= now(), SpeechJob.audio.is_not(None))
        .limit(100)
    )
    db.execute(
        update(SpeechJob)
        .where(SpeechJob.id.in_(batch), SpeechJob.audio.is_not(None))
        .values(status="expired", audio=None)
        .execution_options(synchronize_session=False)
    )
    db.commit()


def owned(db: Session, owner: str, identity: str) -> SpeechJob:
    job = db.get(SpeechJob, identity)
    if not job or job.owner_id != owner:
        raise LoreError("not_found", "Ses kaydı bulunamadı.", 404)
    if (
        job.status not in {"completed", "expired", "cancelled"}
        and job.expires_at.replace(tzinfo=UTC) <= now()
    ):
        db.execute(
            update(SpeechJob)
            .where(SpeechJob.id == identity, SpeechJob.audio.is_not(None))
            .values(status="expired", audio=None)
        )
        db.commit()
        db.refresh(job)
    elif (
        job.status in {"queued", "processing"}
        and job.claimed_at
        and job.claimed_at.replace(tzinfo=UTC) < now() - timedelta(minutes=3)
    ):
        # RQ TTL and work-horse timeout have elapsed. Expose a manual retry,
        # preserving the reservation for any unconfirmed provider call.
        db.execute(
            update(SpeechJob)
            .where(
                SpeechJob.id == identity,
                SpeechJob.status == job.status,
                SpeechJob.claimed_at == job.claimed_at,
            )
            .values(status="failed", error="worker_timeout")
            .execution_options(synchronize_session=False)
        )
        db.commit()
        db.refresh(job)
    return job


def output(db: Session, job: SpeechJob) -> dict[str, Any]:
    rows = db.scalars(select(Usage).where(Usage.transcription_id == job.id)).all()
    return dict(
        id=job.id,
        status=job.status,
        transcript=job.transcript,
        duration_seconds=job.duration_ms / 1000,
        created_at=job.created_at,
        error=job.error,
        message="Ses işlemi durumu kaydedildi; metni göndermeden önce inceleyin.",
        estimated_cost_micros=sum(r.cost_micros for r in rows),
        reserved_cost_micros=sum(r.reserved_micros for r in rows if r.status != "complete"),
    )


def submit(db: Session, owner: str, key: str, raw: bytes) -> tuple[SpeechJob, bool]:
    if len(raw) > MAX_BYTES:
        raise LoreError("audio_size", "Ses dosyası çok büyük.", 413)
    milliseconds = duration(raw)
    db.execute(select(User).where(User.id == owner).with_for_update()).scalar_one()
    prior = db.scalar(
        select(SpeechJob).where(SpeechJob.owner_id == owner, SpeechJob.request_key == key)
    )
    if prior:
        if prior.checksum != checksum(raw):
            raise LoreError("idempotency_conflict", "İstek anahtarı farklı sesle kullanıldı.")
        db.commit()
        return owned(db, owner, prior.id), False
    db.execute(
        update(SpeechJob)
        .where(
            SpeechJob.owner_id == owner, SpeechJob.expires_at < now(), SpeechJob.audio.is_not(None)
        )
        .values(audio=None, status="expired")
    )
    count = (
        db.scalar(
            select(func.count())
            .select_from(SpeechJob)
            .where(SpeechJob.owner_id == owner, SpeechJob.audio.is_not(None))
        )
        or 0
    )
    if count >= 5:
        raise LoreError("audio_capacity", "En fazla beş bekleyen ses kaydı tutulabilir.", 429)
    job = SpeechJob(
        id=str(uuid4()),
        owner_id=owner,
        request_key=key,
        checksum=checksum(raw),
        audio=raw,
        duration_ms=milliseconds,
        status="pending_queue",
        created_at=now(),
        expires_at=now() + timedelta(hours=24),
    )
    db.add(job)
    db.commit()
    return job, True


def enqueue(db: Session, job: SpeechJob) -> None:
    stamp = now()
    claimed = False
    try:
        with get_redis().lock("fantasy:enqueue", timeout=5, blocking_timeout=2):
            queue = get_queue()
            if queue.count >= get_settings().queue_max_jobs:
                raise RedisError()
            result = db.execute(
                update(SpeechJob)
                .where(
                    SpeechJob.id == job.id,
                    SpeechJob.status.in_(
                        ["pending_queue", "blocked_provider", "budget_exhausted", "failed"]
                    ),
                    SpeechJob.expires_at > stamp,
                )
                .values(status="queued", error=None, claimed_at=stamp)
                .execution_options(synchronize_session=False)
            )
            db.commit()
            claimed = bool(cast(Any, result).rowcount)
            if claimed:
                queue.enqueue(
                    process,
                    job.id,
                    job.owner_id,
                    job_timeout=120,
                    ttl=180,
                    result_ttl=300,
                    failure_ttl=86400,
                )
    except RedisError:
        if not claimed:
            db.refresh(job)
            return
        db.execute(
            update(SpeechJob)
            .where(
                SpeechJob.id == job.id, SpeechJob.status == "queued", SpeechJob.claimed_at == stamp
            )
            .values(status="pending_queue", error="queue_unavailable")
            .execution_options(synchronize_session=False)
        )
        db.commit()
    db.refresh(job)


def transcribe(raw: bytes) -> tuple[str, dict[str, Any]]:
    settings = get_settings()
    assert settings.openai_api_key
    with OpenAI(
        api_key=settings.openai_api_key.get_secret_value(),
        max_retries=0,
        timeout=settings.ai_timeout_seconds,
    ) as client:
        response = client.audio.transcriptions.create(
            model=settings.stt_model,
            file=("recording.wav", raw, "audio/wav"),
            response_format="json",
        )
    metadata = response.model_dump().get("usage") or {}
    return response.text, metadata


def process(identity: str, owner: str) -> None:
    settings = get_settings()
    with session_factory() as db:
        job = owned(db, owner, identity)
        db.execute(select(User).where(User.id == owner).with_for_update()).scalar_one()
        db.refresh(job, with_for_update=True)
        if job.status != "queued":
            return
        if job.expires_at.replace(tzinfo=UTC) <= now() or not job.audio:
            job.status, job.audio = "expired", None
            db.commit()
            return
        if (
            not settings.stt_enabled
            or not settings.stt_model
            or not settings.stt_usd_per_minute
            or not settings.openai_api_key
        ):
            job.status = "blocked_provider"
            db.commit()
            return
        charge = case((Usage.status == "complete", Usage.cost_micros), else_=Usage.reserved_micros)
        stamp = now()
        reserve = math.ceil(job.duration_ms / 60000 * settings.stt_usd_per_minute * 1_000_000)
        task_spend, calls = db.execute(
            select(func.coalesce(func.sum(charge), 0), func.count()).where(
                Usage.transcription_id == job.id
            )
        ).one()
        task_spend, calls = int(cast(Any, task_spend)), int(cast(Any, calls))
        exceeded = calls >= 3 or task_spend + reserve > settings.stt_task_budget_usd * 1_000_000
        for boundary, limit in [
            (
                stamp.replace(hour=0, minute=0, second=0, microsecond=0),
                settings.ai_daily_budget_usd,
            ),
            (
                stamp.replace(day=1, hour=0, minute=0, second=0, microsecond=0),
                settings.ai_monthly_budget_usd,
            ),
        ]:
            spent = (
                db.scalar(
                    select(func.coalesce(func.sum(charge), 0)).where(
                        Usage.owner_id == owner, Usage.created_at >= boundary
                    )
                )
                or 0
            )
            exceeded = exceeded or spent + reserve > limit * 1_000_000
        if exceeded:
            job.status = "budget_exhausted"
            db.commit()
            return
        usage = Usage(
            id=str(uuid4()),
            owner_id=owner,
            transcription_id=job.id,
            role="transcription",
            model=settings.stt_model,
            prompt_version="speech-1",
            status="reserved",
            reserved_micros=reserve,
            created_at=stamp,
            usage_metadata={
                "duration_seconds": job.duration_ms / 1000,
                "cost_basis": "configured_duration_estimate",
                "tokens_available": False,
            },
        )
        db.add(usage)
        job.status = "processing"
        job.claimed_at = stamp
        raw = job.audio
        db.commit()
        try:
            transcript, metadata = transcribe(raw)
            if not transcript.strip() or len(transcript) > 12000:
                raise ValueError("invalid_transcript")
            usage.status, usage.cost_micros = "complete", reserve

            def token(value: Any) -> int | None:
                return value if type(value) is int and 0 <= value <= 2**31 - 1 else None

            usage.input_tokens = token(metadata.get("input_tokens"))
            usage.output_tokens = token(metadata.get("output_tokens"))
            usage.cached_tokens = token(
                (metadata.get("input_token_details") or {}).get("cached_tokens")
            )
            usage.usage_metadata = {
                **(usage.usage_metadata or {}),
                "provider_usage": metadata,
                "tokens_available": usage.input_tokens is not None,
            }
            db.execute(
                update(SpeechJob)
                .where(
                    SpeechJob.id == identity,
                    SpeechJob.status == "processing",
                    SpeechJob.claimed_at == stamp,
                )
                .execution_options(synchronize_session=False)
                .values(status="completed", transcript=transcript, audio=None, error=None)
            )
            db.commit()
        except Exception:
            db.rollback()
            db.execute(
                update(SpeechJob)
                .where(
                    SpeechJob.id == identity,
                    SpeechJob.status == "processing",
                    SpeechJob.claimed_at == stamp,
                )
                .execution_options(synchronize_session=False)
                .values(status="failed", error="provider_failed")
            )
            db.commit()
