"""One synchronous Images API request with a bounded raster response."""

import base64
import json
import math
from typing import Any

import httpx

from app.config import get_settings
from app.runtime.gateway import Blocked
from app.runtime.models import Usage


def price(text: int, images: int, output: int) -> int:
    s = get_settings()
    return math.ceil(
        text * s.image_text_rate + images * s.image_input_rate + output * s.image_output_rate
    )


def estimate(prompt: str, count: int) -> int:
    # Local conservative envelopes, independent of cache hits and quality discounts.
    return price(len(prompt.encode()) + 1024, 8192 * count, 16384)


def reconcile(row: Usage, usage: dict[str, Any]) -> int:
    details = usage.get("input_tokens_details")
    if not isinstance(details, dict):
        return row.reserved_micros
    tokens: list[Any] = [
        details.get("text_tokens"),
        details.get("image_tokens"),
        usage.get("output_tokens"),
    ]
    if not all(type(v) is int and 0 <= v <= 500000 for v in tokens):
        return row.reserved_micros
    text, images, out = map(int, tokens)
    if text + images != usage.get("input_tokens"):
        return row.reserved_micros
    row.usage_metadata = dict(text_tokens=text, image_tokens=images, output_tokens=out)
    row.input_tokens = text + images
    row.output_tokens = out
    row.cached_tokens = -1
    row.status = "complete"
    row.cost_micros = price(text, images, out)
    return row.cost_micros


def generate(
    prompt: str, options: dict[str, Any], refs: list[tuple[str, bytes]]
) -> tuple[bytes, dict[str, Any]]:
    s = get_settings()
    if not s.image_enabled or not s.openai_api_key:
        raise Blocked("blocked_provider")
    params = dict(
        model=s.image_model,
        prompt=prompt,
        quality=options["quality"],
        output_format=options["format"],
        size=options["size"],
        complexity="low",
    )
    endpoint = "edits" if refs else "generations"
    files = [
        ("image[]", (f"ref{i}.{fmt}", data, f"image/{fmt}")) for i, (fmt, data) in enumerate(refs)
    ]
    with httpx.Client(timeout=s.image_timeout_seconds, trust_env=False) as client:
        with client.stream(
            "POST",
            f"https://api.openai.com/v1/images/{endpoint}",
            headers={
                "Authorization": "Bearer " + s.openai_api_key.get_secret_value(),
                "Accept-Encoding": "identity",
            },
            data={**params, "n": "1"} if refs else None,
            files=files or None,
            json=None if refs else {**params, "n": 1},
        ) as response:
            if response.status_code in (400, 401, 403, 404, 422, 429):
                raise Blocked("provider_rejected")
            response.raise_for_status()
            if response.headers.get("content-encoding", "identity") != "identity":
                raise Blocked("response_encoding")
            raw = bytearray()
            for chunk in response.iter_bytes(65536):
                if len(raw) + len(chunk) > 9 * 1024**2:
                    raise Blocked("response_limit")
                raw.extend(chunk)
    payload = json.loads(raw)
    (result,) = payload["data"]
    return base64.b64decode(result["b64_json"], validate=True), payload.get("usage") or {}
