"""Real PostgreSQL checkpoint restart, reservation isolation and existing RQ integration."""

import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from redis import Redis
from rq import Queue, SimpleWorker
from rq.serializers import JSONSerializer
from sqlalchemy import create_engine, delete, select, text
from sqlalchemy.orm import Session
from test_lore import document
from test_runtime import FakeProvider

from app.config import ModelRates, get_settings
from app.lore.models import (
    Alias,
    Audit,
    Conflict,
    Entity,
    IndexState,
    Proposal,
    Relation,
    Revision,
    Source,
)
from app.lore.service import LoreService
from app.models import User
from app.runtime import tasks
from app.runtime.gateway import Blocked, call
from app.runtime.models import Approval, Cache, Event, Task, Usage
from app.runtime.schemas import ApprovalDecision, IdeaInput, LoreCorrection
from app.runtime.service import RuntimeService


@pytest.mark.integration
def test_postgres_checkpoint_restart_budget_lock_and_rq(tmp_path, monkeypatch):
    url, redis_url = os.environ.get("TEST_DATABASE_URL"), os.environ.get("TEST_REDIS_URL")
    if not url or not redis_url:
        pytest.skip("Explicit disposable PostgreSQL and Redis URLs required")
    root = tmp_path / "vault"
    root.mkdir(mode=0o700)
    settings = get_settings()
    for key, value in {
        "vault_root": str(root),
        "database_url": url,
        "ai_enabled": True,
        "ai_models": {
            "fixture": ModelRates(
                input_per_million=0.1, output_per_million=0.1, cached_per_million=0.01
            )
        },
        "ai_model_routes": {"editor": "fixture", "consistency": "fixture"},
    }.items():
        monkeypatch.setattr(settings, key, value)
    engine = create_engine(url, pool_size=3, max_overflow=2)
    owner = str(uuid4())
    thread_ids = []
    with Session(engine, expire_on_commit=False) as db:
        db.add(
            User(
                id=owner,
                email=f"{owner}@example.com",
                display_name="Fixture",
                password_hash="unused",
                is_active=True,
            )
        )
        db.commit()
        try:
            svc = RuntimeService(db, owner)
            lore = LoreService(db, owner)
            item = lore.mutate(
                "create",
                "pg-fixture",
                raw=document(name="Qel’Thar", status="canon"),
                approve_canon=True,
            )
            task = svc.submit(
                IdeaInput(
                    idempotency_key="pg-approval",
                    text="Qel’Thar ormanda yaşar.",
                    name="Qel’Thar",
                    target_entity_id=item["id"],
                )
            )
            thread_ids.append(task.id)
            with tasks.postgres_checkpointer() as saver:
                result = tasks.execute(db, task, saver, FakeProvider())
                assert result["status"] == "awaiting_approval"
            decision = db.scalar(select(Approval).where(Approval.task_id == task.id))
            svc.decide(
                decision.id,
                ApprovalDecision(decision="approve", proposal_hash=decision.proposal_hash),
            )
            # New connection + saver + graph restores the durable interrupt, not in-memory state.
            with tasks.postgres_checkpointer() as restored:
                assert restored.get_tuple({"configurable": {"thread_id": task.id}})
                assert tasks.execute(db, task, restored, FakeProvider())["status"] == "completed"
            assert lore.entity(item["id"]).revision != item["revision"]
            # Parallel ownerscope reservations cannot both consume the same remaining daily budget.
            monkeypatch.setattr(settings, "ai_daily_budget_usd", 0.0049)
            pending = [
                svc.submit(IdeaInput(idempotency_key=f"budget-{i}", text=f"fixture-{i}"))
                for i in range(2)
            ]

            def reserve(task_id):
                with Session(engine, expire_on_commit=False) as concurrent_db:
                    t = RuntimeService(concurrent_db, owner).task(task_id)
                    try:
                        call(
                            concurrent_db,
                            t,
                            "editor",
                            {"text": t.original},
                            LoreCorrection,
                            FakeProvider(fail="provider_timeout"),
                        )
                    except Blocked as exc:
                        return exc.code

            with ThreadPoolExecutor(max_workers=2) as pool:
                statuses = list(pool.map(reserve, [p.id for p in pending]))
            assert sorted(statuses) == ["budget_exhausted", "provider_timeout"]
            # Existing RQ infrastructure imports runtime cold and persists blocked-provider input.
            monkeypatch.setattr(settings, "ai_enabled", False)
            monkeypatch.setattr(tasks, "get_engine", lambda: engine)
            monkeypatch.setattr(
                tasks, "session_factory", lambda: Session(engine, expire_on_commit=False)
            )
            queued = svc.submit(
                IdeaInput(idempotency_key="rq-preserve", text="Yalıtılmış özgün fikir.")
            )
            thread_ids.append(queued.id)
            redis = Redis.from_url(redis_url)
            queue = Queue("runtime-test-" + owner, connection=redis, serializer=JSONSerializer)
            job = queue.enqueue(tasks.process, queued.id, owner, job_timeout=120, result_ttl=30)
            try:
                SimpleWorker([queue], connection=redis, serializer=JSONSerializer).work(burst=True)
                assert job.return_value(refresh=True)["status"] == "blocked_provider"
                db.refresh(queued)
                assert queued.original == "Yalıtılmış özgün fikir."
            finally:
                job.delete()
                queue.delete()
        finally:
            db.rollback()
            for table in ("checkpoint_writes", "checkpoint_blobs", "checkpoints"):
                for tid in thread_ids:
                    db.execute(text(f"DELETE FROM {table} WHERE thread_id=:tid"), {"tid": tid})
            for model in (Event, Usage, Cache, Approval, Task):
                db.execute(delete(model).where(model.owner_id == owner))
            ids = select(Entity.id).where(Entity.owner_id == owner)
            for model in (Alias, Relation, Source):
                db.execute(delete(model).where(model.entity_id.in_(ids)))
            for model in (Audit, Conflict, IndexState, Proposal, Revision, Entity):
                db.execute(delete(model).where(model.owner_id == owner))
            db.execute(delete(User).where(User.id == owner))
            db.commit()
    engine.dispose()
