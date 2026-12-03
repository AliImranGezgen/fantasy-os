from functools import lru_cache
from typing import cast

from redis import Redis
from rq import Queue
from rq.serializers import JSONSerializer

from app.config import get_settings


@lru_cache
def get_redis() -> Redis:
    return Redis.from_url(
        get_settings().redis_url, socket_connect_timeout=3, socket_timeout=3, max_connections=10
    )


def get_queue() -> Queue:
    return Queue("default", connection=get_redis(), serializer=JSONSerializer, default_timeout=120)


def heartbeat() -> dict[str, str]:
    """Harmless operational task; no model calls or lore processing."""
    return {"status": "ok"}


def enqueue_heartbeat() -> str:
    redis = get_redis()
    with redis.lock("fantasy:enqueue", timeout=5, blocking_timeout=2):
        queue = get_queue()
        if queue.count >= get_settings().queue_max_jobs:
            raise RuntimeError("Queue capacity reached")
        job = queue.enqueue(heartbeat, job_timeout=30, result_ttl=60, failure_ttl=86400, ttl=300)
        return job.id


def check_login_budget(email: str) -> bool:
    from app.security import token_hash

    # Atomic increment + expiry; a global bound limits attacks against many accounts.
    script = """
    local count = redis.call('INCR', KEYS[1])
    if count == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
    return count
    """
    client = get_redis()
    global_count = cast(int, client.eval(script, 1, "fantasy:login:global", 60))
    if global_count > 60:
        return False
    count = cast(int, client.eval(script, 1, "fantasy:login:" + token_hash(email), 300))
    return count <= get_settings().login_limit and global_count <= 60
