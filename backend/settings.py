"""Application settings — the single place environment is read (ADR-0007/0009).

Every variable is documented in `.env.example`. Defaults preserve the
zero-config behaviour (open local API, SQLite at backend/state.db) so Demo
Mode and the test suite run unchanged; setting API keys turns auth on.
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="", extra="ignore", populate_by_name=True)

    db_path: str = Field(default="backend/state.db", validation_alias=AliasChoices("WARPSPEED_DB_PATH", "DB_PATH"))
    database_url: str | None = Field(default=None, validation_alias="WARPSPEED_DATABASE_URL")
    cors_origins: str = Field(default="*", validation_alias="CORS_ORIGINS")
    sse_heartbeat_s: float = Field(default=15.0, validation_alias="SSE_HEARTBEAT_S")
    log_level: str = Field(default="INFO", validation_alias="LOG_LEVEL")
    subscriber_queue_max: int = Field(default=1000, validation_alias="WARPSPEED_SSE_QUEUE_MAX")
    api_keys_operator: str = Field(default="", validation_alias="WARPSPEED_API_KEYS_OPERATOR")
    api_keys_viewer: str = Field(default="", validation_alias="WARPSPEED_API_KEYS_VIEWER")
    rate_limit_per_minute: int = Field(default=600, validation_alias="WARPSPEED_RATE_LIMIT_PER_MINUTE")
    otlp_endpoint: str | None = Field(default=None, validation_alias="WARPSPEED_OTLP_ENDPOINT")
    gate_default_expiry_s: float | None = Field(default=None, validation_alias="WARPSPEED_GATE_DEFAULT_EXPIRY_S")

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def operator_keys(self) -> set[str]:
        return {k.strip() for k in self.api_keys_operator.split(",") if k.strip()}

    @property
    def viewer_keys(self) -> set[str]:
        return {k.strip() for k in self.api_keys_viewer.split(",") if k.strip()}

    @property
    def auth_enabled(self) -> bool:
        """Auth is enforced only when at least one key is configured (ADR-0009)."""
        return bool(self.operator_keys or self.viewer_keys)

    def role_for_key(self, key: str | None) -> str | None:
        if not self.auth_enabled:
            return "operator"
        if not key:
            return None
        if key in self.operator_keys:
            return "operator"
        if key in self.viewer_keys:
            return "viewer"
        return None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
