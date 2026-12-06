"""Synthetic container-only lore smoke; never run against a real author's deployment."""

import http.cookiejar
import json
import sys
import time
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from uuid import uuid4

BASE = "http://127.0.0.1:8000"
NAME = "CI Işıkşehir Qel’Thar"
client = urllib.request.build_opener(
    urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
)
csrf = ""


def request(path: str, body: dict | None = None) -> dict:
    headers = {"Origin": "http://localhost:3000"}
    if body is not None:
        headers.update({"Content-Type": "application/json", "X-CSRF-Token": csrf})
    data = json.dumps(body).encode() if body is not None else None
    with client.open(
        urllib.request.Request(BASE + path, data=data, headers=headers), timeout=15
    ) as response:
        return json.load(response)


csrf = request(
    "/api/auth/login",
    {
        "email": "lore-fixture@example.com",
        "password": "synthetic-browser-password",
    },
)["csrf_token"]
query = urllib.parse.urlencode({"q": NAME, "status": "draft"})
if "--verify-only" not in sys.argv:
    entity_id, revision = str(uuid4()), str(uuid4())
    stamp = datetime.now(UTC).isoformat()
    raw = f"""---
id: {entity_id}
type: city
name: {NAME}
aliases: [Işık Yurdu]
status: draft
revision: {revision}
created_at: {stamp}
updated_at: {stamp}
sources: [isolated-ci-fixture]
relations: []
---
Yalnızca yalıtılmış CI için kurmaca bir kayıt. [[Bilinmeyen Yer]]
"""
    created = request(
        "/api/v1/entities",
        {
            "markdown": raw,
            "path": "cities/ci-fixture.md",
            "idempotency_key": str(uuid4()),
        },
    )
    renamed = request(
        f"/api/v1/entities/{entity_id}/rename",
        {
            "path": "cities/ci-renamed.md",
            "idempotency_key": str(uuid4()),
            "expected_revision": created["revision"],
            "expected_checksum": created["checksum"],
        },
    )
    assert renamed["id"] == entity_id
items = request("/api/v1/search?" + query)["items"]
assert len(items) == 1 and items[0]["path"] == "cities/ci-renamed.md"
assert items[0]["sources"] and items[0]["status"] == "draft"
canon = request("/api/v1/search?" + urllib.parse.urlencode({"q": NAME}))["items"]
assert not canon, "Draft fixture leaked into default canon retrieval"
if "--verify-only" not in sys.argv:
    queued = request("/api/v1/index/rebuild", {})
    assert queued["status"] == "queued"
    for _ in range(60):
        state = request("/api/v1/index/status")
        if state["status"] == "ready":
            assert state["scanned"] == 1
            break
        time.sleep(0.5)
    else:
        raise AssertionError(
            "The real worker did not finish lore indexing within 30 seconds"
        )
    print("Queued lore reindex completed on the existing worker.")
print(
    "Authenticated lore create/rename/search/source/canon isolation passed."
    if "--verify-only" not in sys.argv
    else "Lore persisted after API container recreation."
)
