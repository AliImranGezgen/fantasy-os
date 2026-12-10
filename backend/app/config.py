from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)
    environment: Literal["development", "test", "production"] = "development"
    database_url: str = "postgresql+psycopg://fantasy:local-only@127.0.0.1:5432/fantasy"
    redis_url: str = "redis://127.0.0.1:6379/0"
    allowed_origins: list[str] = ["http://localhost:3000"]
    trusted_hosts: list[str] = ["localhost", "127.0.0.1", "testserver"]
    session_ttl_seconds: int = Field(default=43200, ge=300, le=604800)
    login_limit: int = Field(default=5, ge=1, le=100)
    vault_root: str = "/vault"
    vault_max_files: int = Field(default=1000, ge=1, le=10000)
    vault_scan_max_bytes: int = Field(default=33554432, ge=524288, le=134217728)
    queue_max_jobs: int = Field(default=100, ge=1, le=10000)

    @model_validator(mode="after")
    def production_is_explicit(self) -> "Settings":
        if self.environment == "production":
            db, redis = urlsplit(self.database_url), urlsplit(self.redis_url)
            if not db.scheme.startswith("postgresql") or not db.password or not redis.password:
                raise ValueError("Production requires authenticated PostgreSQL and Redis")
            if any(len(p or "") < 24 or p == "local-only" for p in [db.password, redis.password]):
                raise ValueError("Production passwords must be at least 24 characters")
            if not self.allowed_origins or any(
                not o.startswith("https://") or urlsplit(o).path for o in self.allowed_origins
            ):
                raise ValueError("Production requires explicit HTTPS origins without paths")
            if not self.trusted_hosts or any(h in {"*", "testserver"} for h in self.trusted_hosts):
                raise ValueError("Production requires explicit trusted hosts")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
