from datetime import UTC, datetime, timedelta

from redis.exceptions import ConnectionError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import jobs, main
from app.models import AuthSession, User

ORIGIN = {"Origin": "http://localhost:3000"}
CREDENTIALS = {"email": "author@example.com", "password": "a-long-test-password"}


def login(client):
    return client.post("/api/auth/login", json=CREDENTIALS, headers=ORIGIN)


def test_lifecycle_and_revocation(client):
    assert client.get("/api/auth/me").status_code == 401
    response = login(client)
    assert response.status_code == 200
    assert "HttpOnly" in response.headers["set-cookie"]
    assert "SameSite=lax" in response.headers["set-cookie"]
    token = client.cookies.get("fantasy_session")
    with Session(client.test_engine) as db:
        session = db.scalar(select(AuthSession))
        assert session.token_hash != token
    assert client.get("/api/auth/me").json()["user"]["display_name"] == "Yazar"
    assert client.post("/api/auth/logout", headers=ORIGIN).status_code == 403
    assert (
        client.post(
            "/api/auth/logout", headers={**ORIGIN, "X-CSRF-Token": response.json()["csrf_token"]}
        ).status_code
        == 204
    )
    client.cookies.set("fantasy_session", token)
    assert client.get("/api/auth/me").status_code == 401


def test_origins_and_validation(client):
    for headers in [{}, {"Origin": "https://attacker.example"}]:
        assert client.post("/api/auth/login", json=CREDENTIALS, headers=headers).status_code == 403
    response = client.post(
        "/api/auth/login", json={"email": "bad", "password": "sensitive"}, headers=ORIGIN
    )
    assert response.status_code == 422
    assert "sensitive" not in response.text


def test_generic_failure_and_rate_limit(client):
    bad = client.post("/api/auth/login", json={**CREDENTIALS, "password": "wrong"}, headers=ORIGIN)
    missing = client.post(
        "/api/auth/login", json={**CREDENTIALS, "email": "unknown@example.com"}, headers=ORIGIN
    )
    assert bad.status_code == missing.status_code == 401
    assert bad.json() == missing.json()
    for _ in range(4):
        login(client)
    assert login(client).status_code == 429


def test_rotation_expiry_and_disabled_user(client):
    first = login(client)
    old = client.cookies.get("fantasy_session")
    second = login(client)
    assert first.json()["csrf_token"] != second.json()["csrf_token"]
    new = client.cookies.get("fantasy_session")
    client.cookies.clear()
    client.cookies.set("fantasy_session", old)
    assert client.get("/api/auth/me").status_code == 401
    client.cookies.clear()
    client.cookies.set("fantasy_session", new)
    with Session(client.test_engine) as db:
        session = db.scalar(select(AuthSession))
        session.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    assert client.get("/api/auth/me").status_code == 401
    login(client)
    with Session(client.test_engine) as db:
        user = db.get(User, "test-user")
        user.is_active = False
        db.commit()
    assert client.get("/api/auth/me").status_code == 401


def test_dependency_failure_closed(client, monkeypatch):
    class Down:
        def eval(self, *args):
            raise ConnectionError("secret connection string must not escape")

        def ping(self):
            raise ConnectionError("down")

    monkeypatch.setattr(jobs, "get_redis", lambda: Down())
    monkeypatch.setattr(main, "get_redis", lambda: Down())
    assert login(client).status_code == 503
    assert client.get("/api/ready").status_code == 503
    assert client.get("/api/health").status_code == 200


def test_security_headers_and_logging(client, caplog):
    response = login(client)
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-request-id"]
    assert CREDENTIALS["password"] not in caplog.text
    assert client.cookies.get("fantasy_session") not in caplog.text


def test_production_cookie(client, monkeypatch):
    monkeypatch.setattr(main.settings, "environment", "production")
    assert "Secure" in login(client).headers["set-cookie"]


def test_readiness_requires_migration(client):
    assert client.get("/api/ready").status_code == 200
    from sqlalchemy import text

    with client.test_engine.begin() as c:
        c.execute(text("DROP TABLE alembic_version"))
    assert client.get("/api/ready").status_code == 503


def test_login_memory_budget(client):
    assert main.login_slots.acquire(blocking=False)
    assert main.login_slots.acquire(blocking=False)
    try:
        assert login(client).status_code == 429
    finally:
        main.login_slots.release()
        main.login_slots.release()


def test_logout_rejects_cross_origin_even_with_csrf(client):
    response = login(client)
    denied = client.post(
        "/api/auth/logout",
        headers={
            "Origin": "https://attacker.example",
            "X-CSRF-Token": response.json()["csrf_token"],
        },
    )
    assert denied.status_code == 403
    assert client.get("/api/auth/me").status_code == 200
