"""Real PostgreSQL checkpoint restart, reservation isolation and existing RQ integration."""

import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from threading import Event as ThreadEvent
from uuid import uuid4

import pytest
from pydantic import SecretStr
from redis import Redis
from redis.exceptions import ConnectionError as RedisConnectionError
from rq import Queue, SimpleWorker
from rq.serializers import JSONSerializer
from sqlalchemy import create_engine, delete, event, select, text, update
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
from app.runtime.gateway import Blocked, call, reserve_call
from app.runtime.models import Approval, Cache, Event, Task, Usage
from app.runtime.schemas import ApprovalDecision, IdeaInput, LoreCorrection
from app.runtime.service import RuntimeService
from app.visual import api as visual_api
from app.visual import jobs as visual_jobs
from app.visual import provider
from app.visual.brief import BriefInput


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
            # Start a decision while the worker is about to commit its waiting status.
            # Both must lock the same approval row; Redis failure must remain recoverable.
            attempted, decided = ThreadEvent(), ThreadEvent()
            decisions = []

            def redis_down():
                raise RedisConnectionError("synthetic approval enqueue failure")

            def decide_concurrently():
                with Session(engine, expire_on_commit=False) as api_db:
                    api_svc = RuntimeService(api_db, owner)
                    record = api_db.scalar(select(Approval).where(Approval.task_id == task.id))
                    attempted.set()
                    try:
                        approved = api_svc.decide(
                            record.id,
                            ApprovalDecision(
                                decision="approve", proposal_hash=record.proposal_hash
                            ),
                        )
                        tasks.enqueue(api_db, approved)
                    finally:
                        decided.set()

            with ThreadPoolExecutor(max_workers=1) as decision_pool, monkeypatch.context() as patch:
                patch.setattr(tasks, "get_redis", redis_down)

                def before_wait_commit(session):
                    if task.status == "awaiting_approval" and not decisions:
                        decisions.append(decision_pool.submit(decide_concurrently))
                        assert attempted.wait(timeout=10)
                        assert not decided.wait(timeout=0.3), (
                            "Decision bypassed the worker row lock"
                        )

                event.listen(db, "before_commit", before_wait_commit)
                try:
                    with tasks.postgres_checkpointer() as saver:
                        result = tasks.execute(db, task, saver, FakeProvider())
                        assert result["status"] == "awaiting_approval"
                    assert len(decisions) == 1
                    decisions[0].result(timeout=10)
                finally:
                    event.remove(db, "before_commit", before_wait_commit)
            db.expire_all()
            assert task.status == "pending_queue"
            assert (
                db.scalar(select(Approval).where(Approval.task_id == task.id)).status == "approved"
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
            # A different pair competes for a single daily image slot.
            monkeypatch.setattr(settings, "ai_daily_budget_usd", 1)
            monkeypatch.setattr(settings, "image_daily_limit", 1)
            images = [
                svc.submit(IdeaInput(idempotency_key=f"visual-{i}", text="Kule")) for i in range(2)
            ]
            gate = Barrier(2)

            def image_charge(task_id):
                with Session(engine, expire_on_commit=False) as other:
                    image_task = RuntimeService(other, owner).task(task_id)
                    gate.wait(timeout=10)
                    try:
                        return reserve_call(
                            other, image_task, "image", "fixture", 90000, "visual-1"
                        ).status
                    except Blocked as exc:
                        return exc.code

            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(image_charge, [i.id for i in images]))
            assert sorted(results) == ["budget_exhausted", "reserved"]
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
                monkeypatch.setattr(tasks, "get_redis", lambda: redis)
                monkeypatch.setattr(tasks, "get_queue", lambda: queue)
                # Lose the first API process after commit. Two new API sessions
                # retry the same payload through the real Redis producer lock.
                monkeypatch.setattr(settings, "image_enabled", True)
                monkeypatch.setattr(settings, "image_daily_limit", 10)
                monkeypatch.setattr(settings, "openai_api_key", SecretStr("fixture"))
                body = BriefInput(original="Kule", entity_ids=[item["id"]])
                preview = visual_jobs.preview(lore, body)
                payload = visual_jobs.Generation(
                    **body.model_dump(), brief_hash=preview["brief_hash"], request_key=uuid4()
                )
                image = visual_jobs.submit(lore, payload)
                gate = Barrier(2)

                def retry():
                    with Session(engine, expire_on_commit=False) as retry_db:
                        gate.wait(timeout=10)
                        return visual_api.generate(payload, LoreService(retry_db, owner))

                with ThreadPoolExecutor(max_workers=2) as pool:
                    replies = [pool.submit(retry) for _ in range(2)]
                    for reply in replies:
                        assert reply.result(timeout=15) == dict(task_id=image.id, status="queued")
                assert queue.count == 1
                calls = []

                def timeout(*args):
                    calls.append(True)
                    raise TimeoutError()

                monkeypatch.setattr(provider, "generate", timeout)
                # Even if a delivery was already dequeued during recovery,
                # the second delivery cannot retry an ambiguous paid call.
                queue.enqueue(tasks.process, image.id, owner)
                SimpleWorker([queue], connection=redis, serializer=JSONSerializer).work(burst=True)
                db.expire_all()
                assert image.status == "uncertain"
                assert visual_api.generate(payload, lore)["status"] == "uncertain"
                assert queue.count == 0 and calls == [True]
                charge = db.scalars(select(Usage).where(Usage.task_id == image.id)).one()
                assert (
                    charge.status == "reserved"
                    and charge.reserved_micros == preview["estimate_micros"]
                )
                # Two HTTP-like sessions load old state before a worker transaction
                # finishes/interrupts. Neither concurrent resume may overwrite it.
                for final_status in ("completed", "awaiting_approval", "rejected", "dead_letter"):
                    raced = svc.submit(
                        IdeaInput(
                            idempotency_key="race-" + final_status, text="Özgün yarış girdisi."
                        )
                    )
                    loaded, release = Barrier(3), ThreadEvent()

                    def resume_stale(task_id=raced.id, loaded=loaded, release=release):
                        with Session(engine, expire_on_commit=False) as api_db:
                            stale = RuntimeService(api_db, owner).task(task_id)
                            assert stale.status == "pending"
                            loaded.wait(timeout=10)
                            assert release.wait(timeout=10)
                            tasks.enqueue(api_db, stale)
                            return stale.status, stale.original

                    with ThreadPoolExecutor(max_workers=2) as pool:
                        resumes = [pool.submit(resume_stale) for _ in range(2)]
                        try:
                            loaded.wait(timeout=10)
                            db.execute(
                                update(Task).where(Task.id == raced.id).values(status=final_status)
                            )
                            db.commit()
                        finally:
                            release.set()
                        assert [future.result(timeout=10) for future in resumes] == [
                            (final_status, "Özgün yarış girdisi."),
                            (final_status, "Özgün yarış girdisi."),
                        ]
                    assert queue.count == 0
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
