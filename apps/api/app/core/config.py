"""Application settings loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


def _env_files() -> tuple[str, ...]:
    here = Path(__file__).resolve()
    candidates = [
        Path.cwd() / ".env",
        here.parents[3] / ".env",  # repo root when installed as apps/api/app/core
        here.parents[2] / ".env",  # apps/api/.env
    ]
    return tuple(str(path) for path in candidates if path.is_file())


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=_env_files() or (".env",),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    env: str = Field(default="development", alias="DEVOS_ENV")
    log_level: str = Field(default="INFO", alias="DEVOS_LOG_LEVEL")
    secret_key: str = Field(default="dev-only-change-me", alias="DEVOS_SECRET_KEY")

    api_host: str = Field(default="0.0.0.0", alias="API_HOST")
    api_port: int = Field(default=8000, alias="API_PORT")
    api_cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000"],
        alias="API_CORS_ORIGINS",
    )

    database_url: str = Field(
        default="postgresql+asyncpg://devos:devos@localhost:5432/devos",
        alias="DATABASE_URL",
    )
    redis_url: str = Field(default="redis://localhost:6379/0", alias="REDIS_URL")

    openai_api_key: str | None = Field(default=None, alias="OPENAI_API_KEY")
    openai_default_model: str = Field(default="gpt-4.1-mini", alias="OPENAI_DEFAULT_MODEL")
    anthropic_api_key: str | None = Field(default=None, alias="ANTHROPIC_API_KEY")
    anthropic_default_model: str = Field(
        default="claude-sonnet-4-5",
        alias="ANTHROPIC_DEFAULT_MODEL",
    )

    ai_daily_budget_usd: float = Field(default=25.0, alias="AI_DAILY_BUDGET_USD")
    ai_request_timeout_seconds: int = Field(default=60, alias="AI_REQUEST_TIMEOUT_SECONDS")

    # Phase 2 worker / orchestration
    worker_id: str | None = Field(default=None, alias="DEVOS_WORKER_ID")
    worker_concurrency: int = Field(default=2, alias="WORKER_CONCURRENCY")
    worker_poll_interval_seconds: float = Field(default=1.0, alias="WORKER_POLL_INTERVAL_SECONDS")
    worker_job_timeout_seconds: int = Field(default=120, alias="WORKER_JOB_TIMEOUT_SECONDS")
    worker_max_attempts: int = Field(default=3, alias="WORKER_MAX_ATTEMPTS")
    worker_heartbeat_seconds: int = Field(default=15, alias="WORKER_HEARTBEAT_SECONDS")
    file_lease_ttl_seconds: int = Field(default=300, alias="FILE_LEASE_TTL_SECONDS")
    redis_queue_key: str = Field(default="devos:jobs", alias="REDIS_QUEUE_KEY")
    redis_cancel_prefix: str = Field(default="devos:cancel:", alias="REDIS_CANCEL_PREFIX")

    # Phase 3 project intelligence
    intelligence_max_files: int = Field(default=500, alias="INTELLIGENCE_MAX_FILES")
    intelligence_max_file_bytes: int = Field(default=256_000, alias="INTELLIGENCE_MAX_FILE_BYTES")
    intelligence_chunk_chars: int = Field(default=4000, alias="INTELLIGENCE_CHUNK_CHARS")

    # Phase 4 autonomous developer / sandbox
    worktree_root: str = Field(default="/tmp/devos-worktrees", alias="DEVOS_WORKTREE_ROOT")
    sandbox_default_timeout_seconds: int = Field(default=120, alias="SANDBOX_DEFAULT_TIMEOUT_SECONDS")
    sandbox_max_output_bytes: int = Field(default=512_000, alias="SANDBOX_MAX_OUTPUT_BYTES")
    sandbox_enable_docker: bool = Field(default=False, alias="SANDBOX_ENABLE_DOCKER")
    sandbox_enable_network: bool = Field(default=False, alias="SANDBOX_ENABLE_NETWORK")
    sandbox_max_memory_mb: int = Field(default=512, alias="SANDBOX_MAX_MEMORY_MB")
    autonomous_apply_writes: bool = Field(default=True, alias="AUTONOMOUS_APPLY_WRITES")

    @field_validator("api_cors_origins", mode="before")
    @classmethod
    def parse_cors(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @property
    def openai_configured(self) -> bool:
        return bool(self.openai_api_key and self.openai_api_key.strip())

    @property
    def anthropic_configured(self) -> bool:
        return bool(self.anthropic_api_key and self.anthropic_api_key.strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()
