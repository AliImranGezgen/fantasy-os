"""Existing RQ execution with PostgreSQL checkpoints, bounded recovery and task locks."""

from __future__ import annotations

import hashlib
import logging
from contextlib import contextmanager
from typing import Any
from uuid import uuid4

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.types import Command
from psycopg import Connection
from psycopg.rows import dict_row
from redis.exceptions import RedisError
from sqlalchemy import select, text, update
from sqlalchemy.engine import make_url

from app import models  # noqa: F401
from app.config import get_settings
from app.db import get_engine, session_factory
from app.jobs import get_queue, get_redis
from app.lore.document import LoreError
from app.lore.service import now
from app.runtime.engine import build_graph
from app.runtime.gateway import Blocked, Provider
from app.runtime.models import Approval, Task
from app.runtime.service import RuntimeService, event

logger = logging.getLogger(__name__)
IMAGE_WAITING = {"pending", "pending_queue", "queued"}
TERMINAL = {"completed", "rejected", "stale_approval", "dead_letter"}


@contextmanager
def postgres_checkpointer() -> Any:
    url = make_url(get_settings().database_url).set(drivername="postgresql")
    with Connection.connect(
        url.render_as_string(hide_password=False),
        autocommit=True,
        prepare_threshold=0,
        row_factory=dict_row,
        connect_timeout=5,
    ) as conn:
        yield PostgresSaver(conn, serde=JsonPlusSerializer(pickle_fallback=False))


def execute(db: Any, task: Task, saver: Any, provider: Provider | None = None) -> dict[str, str]:
    if task.status in TERMINAL:
        return {"task_id": task.id, "status": task.status}
    decision = db.scalar(select(Approval).where(Approval.task_id == task.id))
    approved = decision is not None and decision.status == "approved"
    if task.attempts >= get_settings().ai_max_attempts:
        task.status, task.error = "dead_letter", "attempt_limit"
        event(db, task, "dead_letter")
        db.commit()
        return {"task_id": task.id, "status": task.status}
    if task.status != "awaiting_approval":
        task.attempts += 1
    task.error = None
    db.commit()
    config = {"configurable": {"thread_id": task.id}, "recursion_limit": 16}
    graph = build_graph(db, task, saver, provider)
    snapshot = graph.get_state(config)
    try:
        if snapshot.next:
            graph.invoke(Command(resume=True) if approved else None, config)
        elif snapshot.values:
            # A completed checkpoint must never restart an approval or publication.
            if task.status != "completed":
                raise Blocked("checkpoint_conflict")
        else:
            graph.invoke({"task_id": task.id}, config)
    except (Blocked, LoreError) as exc:
        db.rollback()
        db.refresh(task)
        code = exc.code
        task.status = (
            code
            if code in {"blocked_provider", "budget_exhausted", "rejected", "stale_approval"}
            else "failed"
        )
        task.error = code
        if task.attempts >= get_settings().ai_max_attempts and task.status == "failed":
            task.status = "dead_letter"
        event(db, task, "blocked", code=code)
        db.commit()
    except Exception:
        db.rollback()
        db.refresh(task)
        task.status = "dead_letter" if task.attempts >= get_settings().ai_max_attempts else "failed"
        task.error = "processing_failed"
        event(db, task, "failed", code=task.error)
        db.commit()
        # Never log provider exceptions, SQL parameters or source text.
        logger.warning("runtime_processing_failed", extra={"task_id": task.id})
    logger.info("runtime_transition", extra={"task_id": task.id, "status": task.status})
    return {"task_id": task.id, "status": task.status}


def process(task_id: str, owner_id: str) -> dict[str, str]:
    # Session-level lock survives db commits. A crashed connection releases it automatically.
    lock_key = int.from_bytes(hashlib.sha256(task_id.encode()).digest()[:8], "big", signed=True)
    with get_engine().connect() as lock:
        acquired = lock.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": lock_key})
        if not acquired:
            return {"task_id": task_id, "status": "already_running"}
        try:
            with session_factory() as db:
                task = RuntimeService(db, owner_id).task(task_id)
                if "image" in task.request:
                    from app.visual.jobs import execute as execute_image

                    return execute_image(db, task)
                with postgres_checkpointer() as saver:
                    return execute(db, task, saver)
        finally:
            lock.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": lock_key})


def enqueue(db: Any, task: Task) -> None:
    # A stale API snapshot must not overwrite a worker's terminal or interrupted state.
    enqueueable = {
        "pending",
        "pending_queue",
        "queued",
        "approved",
        "failed",
        "blocked_provider",
        "budget_exhausted",
    }

    image = "image" in task.request
    recovering = image and task.status in {"publishing", "generating"}
    if image:
        enqueueable = IMAGE_WAITING

    def transition(status: str, error: str | None) -> bool:
        result = db.execute(
            update(Task)
            .where(Task.id == task.id, Task.owner_id == task.owner_id, Task.status.in_(enqueueable))
            .values(status=status, error=error, updated_at=now())
            .execution_options(synchronize_session=False)
        )
        db.commit()
        db.refresh(task)
        return bool(result.rowcount)

    try:
        redis = get_redis()
        with redis.lock("fantasy:enqueue", timeout=5, blocking_timeout=2):
            queue = get_queue()
            limit = get_settings().queue_max_jobs
            delivery = None
            if image and not recovering:
                # A committed queued status does not prove Redis received the job.
                # Check live queue membership under the producer lock. Give each
                # replacement a fresh ID so it cannot overwrite a dequeued job.
                prefix = f"image-{task.id}-"
                for job_id in queue.get_job_ids(length=limit):
                    if job_id.startswith(prefix) and queue.fetch_job(job_id) is not None:
                        transition("queued", None)
                        return
                delivery = prefix + str(uuid4())
            if queue.count >= limit:
                raise Blocked("queue_full")
            if not recovering and not transition("queued", None):
                return
            queue.enqueue(
                process,
                task.id,
                task.owner_id,
                job_id=delivery,
                job_timeout=get_settings().image_timeout_seconds + 60 if image else 120,
                ttl=3600,
                result_ttl=300,
                failure_ttl=86400,
            )
    except (RedisError, Blocked):
        if transition("pending_queue", "queue_unavailable"):
            event(db, task, "queue_unavailable")
            db.commit()
