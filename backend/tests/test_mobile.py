import io
import wave
from datetime import timedelta
from uuid import uuid4

import pytest
from pydantic import SecretStr
from sqlalchemy.orm import Session
from test_auth import ORIGIN, login
from test_lore import document

from app.config import get_settings
from app.lore.document import LoreError
from app.speech import service
from app.speech.models import SpeechJob

URL = "/api/v1/transcriptions"


def wav(seconds=1, rate=16000):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setparams((1, 2, rate, 0, "NONE", ""))
        w.writeframes(bytes(seconds * rate * 2))
    return b.getvalue()


@pytest.fixture
def headers(client, monkeypatch, tmp_path):
    settings = get_settings()
    monkeypatch.setattr(settings, "vault_root", str(tmp_path))
    monkeypatch.setattr(settings, "stt_enabled", True)
    monkeypatch.setattr(settings, "stt_model", "synthetic")
    monkeypatch.setattr(settings, "stt_usd_per_minute", 0.006)
    monkeypatch.setattr(settings, "openai_api_key", SecretStr("fixture"))
    monkeypatch.setattr(
        service, "session_factory", lambda: Session(client.test_engine, expire_on_commit=False)
    )
    monkeypatch.setattr(service, "get_redis", lambda: client.test_redis)
    monkeypatch.setattr(
        service,
        "transcribe",
        lambda raw: ("Gökte bir ay", {"input_tokens": 11, "output_tokens": 4}),
    )
    return {**ORIGIN, "X-CSRF-Token": login(client).json()["csrf_token"]}


def upload(client, headers, raw=None, key="recording-1"):
    return client.post(
        URL,
        headers={**headers, "Idempotency-Key": key, "Content-Type": "audio/wav"},
        content=raw if raw is not None else wav(),
    )


def test_upload_security_limits_and_replay(client, headers):
    assert upload(client, ORIGIN).status_code == 403
    for raw in (b"bad", wav(91), wav(rate=8000), wav() + b"extra"):
        assert upload(client, headers, raw).status_code == 422
    assert upload(client, headers, bytes(3000001)).status_code == 413
    job = upload(client, headers).json()
    assert job["status"] == "queued"
    assert upload(client, headers).json()["id"] == job["id"]
    assert upload(client, headers, wav(2)).status_code == 409
    with service.session_factory() as db, pytest.raises(LoreError) as err:
        service.owned(db, "other", job["id"])
    assert err.value.status == 404
    assert service.get_queue().count == 1
    for _ in range(4):
        assert upload(client, headers, key=str(uuid4())).status_code == 202
    assert upload(client, headers, key=str(uuid4())).status_code == 429


def test_speech_usage_and_budget(client, headers, monkeypatch):
    job = upload(client, headers).json()
    service.process(job["id"], "test-user")
    service.process(job["id"], "test-user")
    result = client.get(f"{URL}/{job['id']}").json()
    assert result["transcript"] == "Gökte bir ay"
    assert result["estimated_cost_micros"] == 100
    assert client.get("/api/v1/tasks").json()["items"] == []
    monkeypatch.setattr(get_settings(), "ai_daily_budget_usd", 0.0001)
    second = upload(client, headers, key="recording-2").json()
    service.process(second["id"], "test-user")
    report = client.get("/api/v1/usage").json()
    assert report["budgets"]["daily"] == dict(limit_micros=100, spent_micros=100, reserved_micros=0)
    assert report["failures"] == {"budget_exhausted": 1}
    assert report["tasks"]["items"][0]["transcription_id"] == job["id"]
    assert report["models"] == [
        dict(
            model="synthetic",
            input_tokens=11,
            output_tokens=4,
            cached_tokens=None,
            calls=1,
            estimated_cost_micros=100,
            reserved_cost_micros=0,
        )
    ]


def test_cancel_inflight_and_expire(client, headers, monkeypatch):
    identity = upload(client, headers).json()["id"]

    def cancel(raw):
        assert (
            client.post(f"{URL}/{identity}/cancel", headers=headers).json()["status"] == "cancelled"
        )
        return "Dönmemeli", {}

    monkeypatch.setattr(service, "transcribe", cancel)
    service.process(identity, "test-user")
    result = client.post(f"{URL}/{identity}/resume", headers=headers).json()
    assert result["status"] == "cancelled" and result["transcript"] is None
    assert result["estimated_cost_micros"] == 100
    other = upload(client, headers, key="second-recording").json()["id"]
    with service.session_factory() as db:
        job = db.get(SpeechJob, other)
        job.expires_at = service.now() - timedelta(seconds=1)
        db.commit()
        service.expire(db)
        db.refresh(job)
        assert job.audio is None and job.status == "expired"


def test_crash_recovery_and_provider_failures(client, headers, monkeypatch):
    identity = upload(client, headers).json()["id"]

    def fail(raw):
        raise TimeoutError()

    monkeypatch.setattr(service, "transcribe", fail)
    with service.session_factory() as db:
        job = db.get(SpeechJob, identity)
        job.status = "processing"
        job.claimed_at = service.now() - timedelta(minutes=4)
        db.commit()
    assert client.get(f"{URL}/{identity}").json()["status"] == "failed"
    for _ in range(4):
        assert client.post(f"{URL}/{identity}/resume", headers=headers).json()["status"] == "queued"
        service.process(identity, "test-user")
    assert client.get(f"{URL}/{identity}").json()["status"] == "budget_exhausted"
    report = client.get("/api/v1/usage").json()
    assert report["budgets"]["daily"]["reserved_micros"] == 300
    assert report["models"][0]["input_tokens"] is None


def test_timeline_and_search_types(client, headers):
    for name, kind, chronology in [
        ("Kent", "city", None),
        ("Dönem", "era", None),
        ("Göç", "event", {"sort_order": -5, "label": "İlk çağ"}),
        ("Yol", "city", {"label": "Göçten sonra"}),
    ]:
        raw = document(name=name, type=kind, chronology=chronology)
        result = client.post(
            "/api/v1/entities",
            headers=headers,
            json={"markdown": raw.decode(), "idempotency_key": str(uuid4())},
        )
        assert result.status_code == 201, result.text
    assert client.get("/api/v1/timeline").json()["items"] == []
    page = client.get("/api/v1/timeline?status=draft&limit=1").json()
    assert page["has_more"] and page["items"][0]["name"] == "Göç"
    later = client.get("/api/v1/timeline?status=draft&offset=1").json()
    assert {item["name"] for item in later["items"]} == {"Yol", "Dönem"}
    assert len(client.get("/api/v1/search?status=draft&type=city").json()["items"]) == 2
