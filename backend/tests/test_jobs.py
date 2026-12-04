import pytest

from app import jobs


def test_queue_is_bounded_and_uses_json(client, monkeypatch):
    first = jobs.enqueue_heartbeat()
    assert first
    monkeypatch.setattr(jobs.get_settings(), "queue_max_jobs", 1)
    with pytest.raises(RuntimeError, match="capacity"):
        jobs.enqueue_heartbeat()
    assert jobs.get_queue().count == 1


def test_global_login_limit_does_not_allocate_unbounded_keys(client):
    client.test_redis.set("fantasy:login:global", 60, ex=60)
    assert not jobs.check_login_budget("different-account@example.com")
    assert len(client.test_redis.keys("fantasy:login:*")) == 1
