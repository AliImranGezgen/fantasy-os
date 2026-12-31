"""Disposable CI only: exercise mobile API proxy using synthetic text and silence."""

import http.cookiejar
import io
import json
import time
import urllib.error
import urllib.request
import wave
from uuid import uuid4

BASE = "http://127.0.0.1:3000"
client = urllib.request.build_opener(
    urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
)
csrf = ""


def request(path, body=None, *, audio=False, key=None):
    headers = {"Origin": "http://localhost:3000"}
    if body is not None:
        headers.update(
            {"Content-Type": "audio/wav" if audio else "application/json", "X-CSRF-Token": csrf}
        )
    if key:
        headers["Idempotency-Key"] = key
    data = body if audio else json.dumps(body).encode() if body is not None else None
    with client.open(
        urllib.request.Request(BASE + path, data=data, headers=headers), timeout=15
    ) as response:
        return json.load(response)


csrf = request(
    "/api/auth/login",
    {"email": "runtime-fixture@example.com", "password": "synthetic-browser-password"},
)["csrf_token"]
usage = request("/api/v1/usage")
assert usage["currency"] == "USD" and usage["unit"] == "microdollar"
assert {"models", "tasks", "budgets", "failures"} <= usage.keys()
assert request("/api/v1/timeline?limit=1")["items"] == []
audio = io.BytesIO()
with wave.open(audio, "wb") as output:
    output.setnchannels(1)
    output.setsampwidth(2)
    output.setframerate(16000)
    output.writeframes(b"\0" * 32000)
key = str(uuid4())
created = request("/api/v1/transcriptions", audio.getvalue(), audio=True, key=key)
identity = created["id"]
assert request("/api/v1/transcriptions", audio.getvalue(), audio=True, key=key)["id"] == identity
for _ in range(60):
    state = request(f"/api/v1/transcriptions/{identity}")
    if state["status"] == "blocked_provider":
        assert state["transcript"] is None
        break
    time.sleep(0.5)
else:
    raise AssertionError("Real worker did not preserve disabled-provider transcription status")
assert request(f"/api/v1/transcriptions/{identity}/cancel", {})["status"] == "cancelled"
try:
    request("/api/v1/transcriptions", b"not-a-wave-file", audio=True, key=str(uuid4()))
except urllib.error.HTTPError as exc:
    assert exc.code in {415, 422}
else:
    raise AssertionError("Malformed audio accepted")
print("Next.js authenticated usage/timeline and bounded WAV transcription contracts passed.")
print("Real worker blocked-provider preservation, idempotency and cancellation passed.")
