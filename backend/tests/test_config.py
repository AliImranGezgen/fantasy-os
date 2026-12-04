import pytest
from pydantic import ValidationError

from app.config import Settings

VALID = dict(
    environment="production",
    database_url="postgresql+psycopg://app:" + "a" * 32 + "@postgres/db",
    redis_url="redis://:" + "b" * 32 + "@redis/0",
    allowed_origins=["https://example.com"],
    trusted_hosts=["example.com"],
)


@pytest.mark.parametrize(
    "overrides",
    [
        {"redis_url": "redis://localhost/0"},
        {"database_url": "sqlite://"},
        {"allowed_origins": ["http://example.com"]},
        {"trusted_hosts": ["*"]},
    ],
)
def test_production_rejects_unsafe_config(overrides):
    with pytest.raises(ValidationError) as exc:
        Settings(_env_file=None, **{**VALID, **overrides})
    assert "a" * 32 not in str(exc.value)
    assert "b" * 32 not in str(exc.value)


def test_production_accepts_explicit_config():
    assert Settings(_env_file=None, **VALID).environment == "production"
