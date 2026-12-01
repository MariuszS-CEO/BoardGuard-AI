"""Runtime configuration, loaded from ``BG_*`` environment variables (12-factor)."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="BG_", env_file=".env", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"
    database_url: str = "sqlite:///./boardguard.db"
    # Local development and tests only. Production schemas are managed by Alembic.
    auto_create_schema: bool = False

    bcrypt_rounds: int = Field(default=12, ge=4, le=16)
    token_ttl_hours: int = Field(default=12, ge=1, le=24 * 30)
    login_max_failures: int = Field(default=5, ge=1)
    login_lockout_minutes: int = Field(default=15, ge=1)

    # Narrative engine. "local" is deterministic and needs no network or API key.
    # "openai_compatible" routes narrative rewriting and assistant phrasing through LangChain to any
    # OpenAI-compatible endpoint (OpenAI, Azure OpenAI, vLLM, Ollama...). Facts and citations always
    # come from the local engine, so the LLM can only rephrase grounded statements.
    llm_provider: Literal["local", "openai_compatible"] = "local"
    llm_base_url: str | None = None
    llm_model: str = "gpt-4o-mini"
    llm_api_key: SecretStr | None = None
    llm_timeout_seconds: float = Field(default=30, gt=0, le=300)

    cors_origins: list[str] = ["http://localhost:5173", "http://localhost:8080"]
    log_level: str = "INFO"

    @field_validator("database_url")
    @classmethod
    def _normalize_pg_driver(cls, value: str) -> str:
        # Accept plain postgres URLs (as issued by managed services) and pin the psycopg 3 driver.
        if value.startswith("postgres://"):
            value = "postgresql://" + value[len("postgres://") :]
        if value.startswith("postgresql://"):
            value = "postgresql+psycopg://" + value[len("postgresql://") :]
        return value

    @property
    def llm_enabled(self) -> bool:
        return self.llm_provider == "openai_compatible"


@lru_cache
def get_settings() -> Settings:
    return Settings()
