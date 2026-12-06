from redis.exceptions import RedisError

from app.config import get_settings
from app.db import session_factory
from app.jobs import get_queue, get_redis
from app.lore.document import LoreError
from app.lore.service import LoreService


def reindex(owner_id: str) -> dict[str, object]:
    with session_factory() as db:
        return LoreService(db, owner_id).rebuild()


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
