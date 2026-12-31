from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class ModelRates(BaseModel):
    input_per_million: float = Field(gt=0, le=1000)
    output_per_million: float = Field(gt=0, le=1000)
    cached_per_million: float = Field(ge=0, le=1000)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", hide_input_in_errors=True, env_ignore_empty=True
    )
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

    ai_enabled: bool = False
    openai_api_key: SecretStr | None = None
    ai_models: dict[str, ModelRates] = Field(default_factory=dict)
    ai_model_routes: dict[str, str] = Field(default_factory=dict)
    ai_task_budget_usd: float = Field(default=0.10, ge=0, le=10)
    ai_daily_budget_usd: float = Field(default=1, ge=0, le=100)
    ai_monthly_budget_usd: float = Field(default=10, ge=0, le=1000)
    ai_max_calls: int = Field(default=2, ge=1, le=4)
    ai_timeout_seconds: int = Field(default=20, ge=1, le=30)
    ai_max_attempts: int = Field(default=3, ge=1, le=5)

    image_enabled: bool = False
    image_model: Literal["gpt-image-2.6-flare", "gpt-image-2.6-sunburst"] = "gpt-image-2.6-flare"
    image_task_budget_usd: float = Field(default=1, ge=0, le=10)
    image_daily_limit: int = Field(default=10, ge=0, le=100)
    image_timeout_seconds: int = Field(default=150, ge=10, le=240)
    image_storage_bytes: int = Field(default=2147483648, ge=0, le=20 * 1024**3)
    image_min_free_bytes: int = Field(default=1073741824, ge=0)
    image_text_rate: float = Field(default=5, gt=0, le=1000)
    image_input_rate: float = Field(default=8, gt=0, le=1000)
    image_output_rate: float = Field(default=30, gt=0, le=1000)

    stt_enabled: bool = False
    stt_model: str = Field(default="", max_length=200)
    stt_usd_per_minute: float = Field(default=0, ge=0, le=100, allow_inf_nan=False)
    stt_task_budget_usd: float = Field(default=0.10, ge=0, le=10, allow_inf_nan=False)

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
