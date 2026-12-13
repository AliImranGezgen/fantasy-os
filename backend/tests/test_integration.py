"""Run only against an explicitly supplied disposable database and Redis DB.
The test removes its own unique user, not database contents.
"""

import os
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from redis import Redis
from rq import Queue, SimpleWorker
from rq.serializers import JSONSerializer
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.jobs import heartbeat
from app.models import AuthSession, User
from app.security import password_hasher


@pytest.mark.integration
def test_postgres_and_worker():
    url = os.environ.get("TEST_DATABASE_URL")
    redis_url = os.environ.get("TEST_REDIS_URL")
    if not url or not redis_url:
        pytest.skip("Explicit disposable PostgreSQL and Redis URLs required")
    engine = create_engine(url)
    uid = str(uuid.uuid4())
    with Session(engine) as db:
        assert (
            db.execute(text("SELECT version_num FROM alembic_version")).scalar() == "0003_runtime"
        )
        if os.environ.get("REQUIRE_PGVECTOR") == "1":
            assert db.execute(
                text("SELECT extversion FROM pg_extension WHERE extname='vector'")
            ).scalar()
        user = User(
            id=uid,
            email=f"{uid}@example.com",
            display_name="Test",
            password_hash=password_hasher.hash("integration-only-password"),
        )
        db.add(user)
        db.flush()
        db.add(
            AuthSession(
                token_hash=uuid.uuid4().hex,
                user_id=uid,
                expires_at=datetime.now(UTC) + timedelta(minutes=1),
            )
        )
        db.commit()
        db.delete(user)
        db.commit()
    connection = Redis.from_url(redis_url)
    queue = Queue("test-" + uid, connection=connection, serializer=JSONSerializer)
    job = queue.enqueue(heartbeat, result_ttl=60, job_timeout=10)
    SimpleWorker([queue], connection=connection, serializer=JSONSerializer).work(burst=True)
    assert job.return_value(refresh=True) == {"status": "ok"}
    job.delete()
    queue.delete()
    engine.dispose()
