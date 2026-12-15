"""Environment-based configuration. Every setting can be overridden with a RELAYOPS_* variable."""

from functools import cached_property
from typing import Literal

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

INSECURE_DEFAULT_SECRET = "dev-only-insecure-secret-change-me"


class Settings(BaseSettings):
    app_name: str = "RelayOps API"
    version: str = "1.0.0"
    environment: Literal["development", "test", "staging", "production"] = "development"
    log_level: str = "INFO"
    log_json: bool = False

    secret_key: SecretStr = SecretStr(INSECURE_DEFAULT_SECRET)
    access_token_minutes: int = 120
    jwt_algorithm: str = "HS256"

    database_url: str = "sqlite+aiosqlite:///./relayops.db"
    redis_url: str | None = "redis://localhost:6379/0"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8080"

    # "auto": call a live provider when its API key is configured, otherwise simulate.
    # "demo": always use the deterministic simulator (no network, no cost).
    # "live": require provider credentials; runs fail if a key is missing.
    llm_mode: Literal["auto", "demo", "live"] = "auto"
    demo_latency: bool = True  # simulator sleeps for its simulated latency on interactive runs
    seed_demo_data: bool = True
    auto_create_schema: bool = True  # dev/test convenience; production uses `alembic upgrade head`

    openai_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None
    openai_embedding_model: str = "text-embedding-3-small"
    embedding_dim: int = 384
    model_pricing_json: str | None = None  # optional override: {"model": [input_per_mtok, output_per_mtok]}

    login_rate_limit_per_minute: int = 10
    max_document_chars: int = 400_000

    model_config = SettingsConfigDict(env_file=".env", env_prefix="RELAYOPS_", extra="ignore")

    @model_validator(mode="after")
    def _production_guards(self) -> "Settings":
        if self.environment == "production":
            if self.secret_key.get_secret_value() == INSECURE_DEFAULT_SECRET or len(self.secret_key.get_secret_value()) < 32:
                raise ValueError("RELAYOPS_SECRET_KEY must be set to a random value of at least 32 characters in production")
            if self.seed_demo_data:
                raise ValueError("RELAYOPS_SEED_DEMO_DATA must be false in production")
        return self

    @cached_property
    def allowed_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith("postgresql")

    def provider_key(self, provider: str) -> str | None:
        secret = {"openai": self.openai_api_key, "anthropic": self.anthropic_api_key}.get(provider)
        value = secret.get_secret_value().strip() if secret else ""
        return value or None


settings = Settings()
