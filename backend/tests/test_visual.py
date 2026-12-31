import base64
import io
import json
from uuid import uuid4

import httpx
import pytest
from PIL import Image
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_auth import ORIGIN, login
from test_lore import document

from app.config import get_settings
from app.lore.document import LoreError
from app.lore.service import LoreService
from app.runtime import tasks
from app.runtime.models import Task, Usage
from app.visual import jobs, library, provider, storage

URL = "/api/v1/images"


def raster(size=1024):
    buf = io.BytesIO()
    Image.new("RGB", (size, size), "navy").save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture
def studio(client, tmp_path, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "vault_root", str(tmp_path))
    monkeypatch.setattr(settings, "image_enabled", True)
    monkeypatch.setattr(settings, "openai_api_key", SecretStr("fixture"))
    monkeypatch.setattr(tasks, "get_redis", lambda: client.test_redis)
    headers = {**ORIGIN, "X-CSRF-Token": login(client).json()["csrf_token"]}
    with Session(client.test_engine) as db:
        lore = LoreService(db, "test-user")
        src = lore.mutate(
            "create",
            "visual-test",
            raw=document(status="canon", body="Mavi kule."),
            approve_canon=True,
        )
    return headers, src


def upload(client, studio, key=None):
    headers, src = studio
    return client.post(
        URL + "/upload",
        params={"entity_ids": src["id"]},
        headers={**headers, "Idempotency-Key": key or str(uuid4())},
        content=raster(64),
    )


def request_job(client, studio, refs=None):
    headers, src = studio
    body = dict(original="Kuleyi çiz", entity_ids=[src["id"]], reference_ids=refs or [])
    brief = client.post(URL + "/brief", headers=headers, json=body).json()
    assert brief["sources"][0]["passage"] == "Mavi kule."
    body.update(brief_hash=brief["brief_hash"], request_key=str(uuid4()))
    return body


def run(client, identity):
    with Session(client.test_engine, expire_on_commit=False) as db:
        return jobs.execute(db, db.get(Task, identity))["status"]


def test_upload_review_and_stale(client, studio, tmp_path):
    headers, src = studio
    key = str(uuid4())
    row = upload(client, studio, key).json()
    assert upload(client, studio, key).json() == row
    url = URL + "/" + row["id"]
    assert client.get(url + "/media").content == raster(64)
    thumb = client.get(url + "/media?thumbnail=true")
    assert thumb.headers["cache-control"] == "private, no-store"
    assert Image.open(io.BytesIO(thumb.content)).format == "JPEG"
    with Session(client.test_engine) as db, pytest.raises(LoreError):
        library.owned(LoreService(db, "foreign"), row["id"])
    decision = dict(decision="approve", proposal_hash=row["proposal_hash"])
    assert client.post(url + "/decision", headers=ORIGIN, json=decision).status_code == 403
    assert (
        client.post(
            url + "/decision", headers=headers, json={**decision, "proposal_hash": "f" * 64}
        ).status_code
        == 409
    )
    assert (
        client.post(url + "/decision", headers=headers, json=decision).json()["status"] == "canon"
    )
    assert client.post(url + "/decision", headers=headers, json=decision).status_code == 409
    second = upload(client, studio).json()
    assert len(client.get(URL + "?approved=true").json()["items"]) == 1
    vault = tmp_path / "test-user"
    assert "[[notes/" in (vault / row["path"]).read_text()
    (vault / "notes" / src["path"]).write_text("Değişti")
    assert client.get(url).json()["status"] == "stale"
    assert not client.get(URL + "?approved=true").json()["items"]
    assert (
        client.post(
            URL + "/" + second["id"] + "/decision",
            headers=headers,
            json=dict(decision="approve", proposal_hash=second["proposal_hash"]),
        ).status_code
        == 409
    )
    client.cookies.clear()
    assert client.get(url + "/media").status_code == 401


@pytest.mark.parametrize("editing", [True, False])
def test_generation_and_recovery(client, studio, monkeypatch, editing):
    headers, src = studio
    refs = []
    if editing:
        ref = upload(client, studio).json()
        refs = [ref["id"]]
        assert (
            client.post(
                URL + "/brief",
                headers=headers,
                json=dict(original="Kent", entity_ids=[src["id"]], reference_ids=refs),
            ).status_code
            == 409
        )
        client.post(
            URL + "/" + ref["id"] + "/decision",
            headers=headers,
            json=dict(decision="approve", proposal_hash=ref["proposal_hash"]),
        )
    calls = []

    def handle(request):
        calls.append(request.url.path)
        if editing:
            assert raster(64) in request.content
        else:
            assert json.loads(request.content)["n"] == 1
        return httpx.Response(
            200,
            json={
                "data": [{"b64_json": base64.b64encode(raster()).decode()}],
                "usage": {
                    "input_tokens": 25,
                    "input_tokens_details": {"text_tokens": 15, "image_tokens": 10},
                    "output_tokens": 12,
                },
            },
        )

    real = httpx.Client
    monkeypatch.setattr(
        provider.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handle), **kw)
    )
    body = request_job(client, studio, refs)
    response = client.post(URL + "/generate", headers=headers, json=body)
    assert response.status_code == 202, response.text
    identity = response.json()["task_id"]
    assert client.post(URL + "/generate", headers=headers, json=body).json() == response.json()
    assert tasks.get_queue().count == 1
    publish = storage.publish
    monkeypatch.setattr(storage, "publish", lambda *_: (_ for _ in ()).throw(OSError()))
    assert run(client, identity) == "publishing"
    monkeypatch.setattr(storage, "publish", publish)
    assert run(client, identity) == "completed"
    assert run(client, identity) == "completed"
    assert calls == ["/v1/images/" + ("edits" if editing else "generations")]
    row = client.get(URL + "/" + identity).json()
    assert row["status"] == "draft" and row["reference_ids"] == refs
    assert row["cost_micros"] == 515
    assert client.get("/api/v1/tasks/" + identity).json()["image_id"] == identity
    assert client.get("/api/v1/usage").json()["budgets"]["daily"]["spent_micros"] == 515


def test_disabled_budget_cancel_and_uncertain(client, studio, monkeypatch):
    headers, _ = studio
    settings = get_settings()

    def send():
        return client.post(URL + "/generate", headers=headers, json=request_job(client, studio))

    monkeypatch.setattr(settings, "image_enabled", False)
    assert send().status_code == 503
    monkeypatch.setattr(settings, "image_enabled", True)
    first = send().json()["task_id"]
    assert client.post(URL + "/" + first + "/cancel", headers=headers).status_code == 200
    assert run(client, first) == "cancelled"
    monkeypatch.setattr(settings, "image_task_budget_usd", 0)
    assert run(client, send().json()["task_id"]) == "budget_exhausted"
    monkeypatch.setattr(settings, "image_task_budget_usd", 1)
    calls = []

    def timeout(*args):
        calls.append(True)
        raise httpx.ReadTimeout("synthetic")

    monkeypatch.setattr(provider, "generate", timeout)
    identity = send().json()["task_id"]
    assert run(client, identity) == run(client, identity) == "uncertain"
    assert len(calls) == 1
    with Session(client.test_engine) as db:
        assert db.scalars(select(Usage)).one().status == "reserved"
    monkeypatch.setattr(settings, "image_storage_bytes", 100)
    assert upload(client, studio).status_code == 507


@pytest.mark.parametrize("gap", ["pending", "queued", "pending_queue"])
def test_interrupted_enqueue_replay(client, studio, monkeypatch, gap):
    from redis.exceptions import ConnectionError as RedisError
    from rq import Queue

    from app.visual import api

    headers, _ = studio
    body = request_job(client, studio)
    url = URL + "/generate"

    def interrupted(*args, **kwargs):
        if gap == "pending_queue":
            raise RedisError("offline")
        raise RuntimeError("API stopped")

    with monkeypatch.context() as patch:
        if gap == "pending":
            patch.setattr(api, "enqueue", interrupted)
        else:
            patch.setattr(Queue, "enqueue", interrupted)
        if gap == "pending_queue":
            assert client.post(url, headers=headers, json=body).json()["status"] == gap
        else:
            with pytest.raises(RuntimeError, match="API stopped"):
                client.post(url, headers=headers, json=body)
    with Session(client.test_engine) as db:
        task = db.scalars(select(Task)).one()
        assert task.status == gap
        identity = task.id
        assert not db.scalar(select(Usage))
    queue = tasks.get_queue()
    assert queue.count == 0
    changed = {**body, "original": "Başka bir istek"}
    assert client.post(url, headers=headers, json=changed).status_code == 409
    assert queue.count == 0
    expected = dict(task_id=identity, status="queued")
    for _ in range(2):
        assert client.post(url, headers=headers, json=body).json() == expected
    assert queue.count == 1
    assert list(queue.jobs[0].args) == [identity, "test-user"]
    # Lose the Redis job after enqueue. Manual recovery uses the same guard.
    queue.jobs[0].delete()
    assert queue.count == 0
    for _ in range(2):
        reply = client.post(f"/api/v1/tasks/{identity}/resume", headers=headers)
        assert reply.json()["status"] == "queued"
        assert queue.count == 1


@pytest.mark.parametrize(
    "status", ["completed", "cancelled", "failed", "uncertain", "generating", "publishing"]
)
def test_image_replay_never_restarts_paid_work(client, studio, monkeypatch, status):
    from app.visual import api

    headers, _ = studio
    body = request_job(client, studio)
    monkeypatch.setattr(api, "enqueue", lambda *_: pytest.fail("Unexpected delivery"))
    with Session(client.test_engine, expire_on_commit=False) as db:
        task = jobs.submit(LoreService(db, "test-user"), jobs.Generation.model_validate(body))
        task.status = status
        db.commit()
        expected = dict(task_id=task.id, status=status)
    assert client.post(URL + "/generate", headers=headers, json=body).json() == expected
