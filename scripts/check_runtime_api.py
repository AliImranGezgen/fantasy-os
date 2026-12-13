"""Synthetic, loopback-only runtime smoke for disposable CI containers."""

import argparse
import http.cookiejar
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from uuid import uuid4

parser = argparse.ArgumentParser()
parser.add_argument("--state-file", type=Path, required=True)
parser.add_argument("--verify-only", action="store_true")
args = parser.parse_args()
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
        urllib.request.Request(
            "http://127.0.0.1:8000" + path, data=data, headers=headers
        ),
        timeout=15,
    ) as response:
        return json.load(response)


csrf = request(
    "/api/auth/login",
    {
        "email": "runtime-fixture@example.com",
        "password": "synthetic-browser-password",
    },
)["csrf_token"]
if not args.verify_only:
    submission = {
        "idempotency_key": str(uuid4()),
        "text": "Qel’Thar adlı kurmaca yaratık yalnızca bu yalıtılmış CI kaydıdır.",
        "intent": "create",
        "entity_type": "creature",
        "name": "CI Qel’Thar",
        "protected_terms": ["Qel’Thar"],
    }
    submitted = request("/api/v1/ideas", submission)
    task_id = submitted["task_id"]
    for _ in range(60):
        result = request(f"/api/v1/tasks/{task_id}/result")
        if result["status"] == "blocked_provider":
            break
        time.sleep(0.5)
    else:
        raise AssertionError("Real RQ worker did not record disabled provider status")
    assert result["original"] == submission["text"]
    assert request("/api/v1/ideas", submission)["task_id"] == task_id
    try:
        request("/api/v1/ideas", {**submission, "text": "Farklı kurmaca girdi"})
    except urllib.error.HTTPError as exc:
        assert exc.code == 409, f"Expected idempotency conflict, got {exc.code}"
    else:
        raise AssertionError("Changed input reused an existing task identity")
    with os.fdopen(
        os.open(args.state_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w"
    ) as state:
        json.dump({"task_id": task_id, "original": submission["text"]}, state)
    print("Real RQ blocked-provider preservation and task idempotency passed.")
else:
    saved = json.loads(args.state_file.read_text())
    result = request(f"/api/v1/tasks/{saved['task_id']}/result")
    assert result["original"] == saved["original"]
    assert result["status"] == "blocked_provider"
    print("Original idea and workflow status survived API/worker recreation.")
