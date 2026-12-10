from redis.exceptions import RedisError

from app import models  # noqa: F401 -- cold RQ imports must register users and all foreign keys
from app.config import get_settings
from app.db import session_factory
from app.jobs import get_queue, get_redis
from app.lore.document import LoreError
from app.lore.models import IndexState
from app.lore.service import LoreService, now


def reindex(owner_id: str) -> dict[str, object]:
    with session_factory() as db:
        try:
            return LoreService(db, owner_id).rebuild()
        except Exception as exc:
            from uuid import uuid4

            db.rollback()
            state = db.get(IndexState, owner_id)
            if state is None:
                state = IndexState(owner_id=owner_id, generation=str(uuid4()), scanned=0)
                db.add(state)
            state.status, state.updated_at = "failed", now()
            state.errors = [{"code": exc.code if isinstance(exc, LoreError) else "index_failed"}]
            db.commit()
            raise


def enqueue_index(owner_id: str) -> str:
    try:
        return _enqueue_index(owner_id)
    except RedisError as exc:
        raise LoreError(
            "queue_unavailable", "İndeks kuyruğu geçici olarak kullanılamıyor.", 503
        ) from exc


def _enqueue_index(owner_id: str) -> str:
    redis = get_redis()
    with redis.lock("fantasy:enqueue", timeout=5, blocking_timeout=2):
        queue = get_queue()
        if queue.count >= get_settings().queue_max_jobs:
            raise LoreError("queue_full", "İş kuyruğu dolu; daha sonra deneyin.", 429)
        job = queue.enqueue(
            reindex, owner_id, job_timeout=120, ttl=300, result_ttl=300, failure_ttl=86400
        )
        return job.id
