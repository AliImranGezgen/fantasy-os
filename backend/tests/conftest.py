import os

os.environ["ENVIRONMENT"] = "test"
import fakeredis
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import jobs, main
from app.db import Base
from app.models import User
from app.security import password_hasher


@pytest.fixture
def client(monkeypatch):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    with engine.begin() as c:
        c.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32))"))
        c.execute(text("INSERT INTO alembic_version VALUES ('0001_auth')"))
    with Session(engine) as db:
        db.add(
            User(
                id="test-user",
                email="author@example.com",
                display_name="Yazar",
                password_hash=password_hasher.hash("a-long-test-password"),
            )
        )
        db.commit()
    redis = fakeredis.FakeRedis()
    monkeypatch.setattr(main, "session_factory", lambda: Session(engine, expire_on_commit=False))
    monkeypatch.setattr(main, "get_engine", lambda: engine)
    monkeypatch.setattr(main, "get_redis", lambda: redis)
    monkeypatch.setattr(jobs, "get_redis", lambda: redis)
    with TestClient(main.app) as c:
        c.test_engine = engine
        c.test_redis = redis
        yield c
    engine.dispose()
