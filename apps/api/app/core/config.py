"""Application settings loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


def _env_files() -> tuple[str, ...]:
    here = Path(__file__).resolve()
    candidates = [
        Path.cwd() / ".env",
        here.parents[4] / ".env",  # repo root: apps/api/app/core → parents[4]
        here.parents[3] / ".env",  # apps/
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

    # Auth — CORS is not authentication. Set DEVOS_AUTH_REQUIRED=true in shared/prod.
    auth_required: bool = Field(default=False, alias="DEVOS_AUTH_REQUIRED")
    api_token: str | None = Field(default=None, alias="DEVOS_API_TOKEN")
    api_tokens: str | None = Field(default=None, alias="DEVOS_API_TOKENS")

    api_host: str = Field(default="127.0.0.1", alias="API_HOST")
    api_port: int = Field(default=8100, alias="API_PORT")
    api_cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3100", "http://127.0.0.1:3100"],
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

    # Phase 6 integrations (optional — prefer encrypted vault over env for tokens)
    github_token: str | None = Field(default=None, alias="GITHUB_TOKEN")
    github_api_base: str = Field(default="https://api.github.com", alias="GITHUB_API_BASE")
    browser_enabled: bool = Field(default=True, alias="BROWSER_INTEGRATION_ENABLED")
    browser_max_bytes: int = Field(default=512_000, alias="BROWSER_MAX_BYTES")
    browser_timeout_seconds: int = Field(default=20, alias="BROWSER_TIMEOUT_SECONDS")
    computer_enabled: bool = Field(default=False, alias="COMPUTER_INTEGRATION_ENABLED")
    integrations_allow_env_tokens: bool = Field(
        default=True,
        alias="INTEGRATIONS_ALLOW_ENV_TOKENS",
    )

    # Phase 7 voice (opt-in channel — not always-on listening)
    voice_enabled: bool = Field(default=True, alias="VOICE_ENABLED")
    voice_stt_provider: str = Field(default="auto", alias="VOICE_STT_PROVIDER")
    voice_tts_provider: str = Field(default="auto", alias="VOICE_TTS_PROVIDER")
    voice_stt_model: str = Field(default="whisper-1", alias="VOICE_STT_MODEL")
    voice_tts_model: str = Field(default="tts-1", alias="VOICE_TTS_MODEL")
    voice_tts_voice: str = Field(default="alloy", alias="VOICE_TTS_VOICE")
    voice_max_audio_bytes: int = Field(default=5_000_000, alias="VOICE_MAX_AUDIO_BYTES")
    voice_request_timeout_seconds: int = Field(default=60, alias="VOICE_REQUEST_TIMEOUT_SECONDS")

    # Phase 8 proactive intelligence (default recommend-only)
    proactive_enabled: bool = Field(default=True, alias="PROACTIVE_ENABLED")
    proactive_monitor_enabled: bool = Field(default=True, alias="PROACTIVE_MONITOR_ENABLED")
    proactive_tick_seconds: int = Field(default=60, alias="PROACTIVE_TICK_SECONDS")
    telemetry_retention_days: int = Field(default=7, alias="TELEMETRY_RETENTION_DAYS")
    external_storage_path: str = Field(
        default="/Volumes/Brainwavez", alias="JARVIS_EXTERNAL_STORAGE_PATH"
    )
    alert_disk_warn_percent: float = Field(default=90.0, alias="ALERT_DISK_WARN_PERCENT")
    alert_disk_critical_percent: float = Field(default=95.0, alias="ALERT_DISK_CRITICAL_PERCENT")
    alert_memory_warn_percent: float = Field(default=88.0, alias="ALERT_MEMORY_WARN_PERCENT")

    ai_daily_budget_usd: float = Field(default=25.0, alias="AI_DAILY_BUDGET_USD")
    ai_monthly_budget_usd: float = Field(default=500.0, alias="AI_MONTHLY_BUDGET_USD")
    ai_max_request_usd: float = Field(default=2.0, alias="AI_MAX_REQUEST_USD")
    ai_budget_warn_ratio: float = Field(default=0.8, alias="AI_BUDGET_WARN_RATIO")
    ai_budget_enforcement: bool = Field(default=True, alias="AI_BUDGET_ENFORCEMENT")
    ai_unknown_token_cost_usd_per_1k: float = Field(
        default=0.05, alias="AI_UNKNOWN_TOKEN_COST_USD_PER_1K"
    )
    ai_default_max_output_tokens: int = Field(default=4096, alias="AI_DEFAULT_MAX_OUTPUT_TOKENS")
    ai_request_timeout_seconds: int = Field(default=60, alias="AI_REQUEST_TIMEOUT_SECONDS")

    # Phase 9 M2 — LLM-assisted intent (heuristic fallback always available)
    jarvis_llm_intent: bool = Field(default=True, alias="JARVIS_LLM_INTENT")

    # Phase 9 M3 — semantic memory / embeddings
    embedding_provider: str = Field(default="auto", alias="EMBEDDING_PROVIDER")
    embedding_model: str = Field(default="text-embedding-3-small", alias="EMBEDDING_MODEL")
    ollama_embedding_model: str = Field(
        default="nomic-embed-text", alias="OLLAMA_EMBEDDING_MODEL"
    )
    memory_archived_retention_days: int = Field(
        default=90, alias="MEMORY_ARCHIVED_RETENTION_DAYS"
    )
    embedding_hybrid_semantic_weight: float = Field(
        default=0.55, alias="EMBEDDING_HYBRID_SEMANTIC_WEIGHT"
    )
    embedding_hybrid_keyword_weight: float = Field(
        default=0.45, alias="EMBEDDING_HYBRID_KEYWORD_WEIGHT"
    )
    context_assembler_max_chars: int = Field(
        default=12000, alias="CONTEXT_ASSEMBLER_MAX_CHARS"
    )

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

    # Phase 4 / 4.5 autonomous developer / sandbox
    worktree_root: str = Field(default="/tmp/devos-worktrees", alias="DEVOS_WORKTREE_ROOT")
    sandbox_backend: str = Field(default="local_process", alias="SANDBOX_BACKEND")
    sandbox_default_timeout_seconds: int = Field(default=120, alias="SANDBOX_DEFAULT_TIMEOUT_SECONDS")
    sandbox_max_output_bytes: int = Field(default=512_000, alias="SANDBOX_MAX_OUTPUT_BYTES")
    sandbox_enable_docker: bool = Field(default=False, alias="SANDBOX_ENABLE_DOCKER")
    sandbox_enable_network: bool = Field(default=False, alias="SANDBOX_ENABLE_NETWORK")
    sandbox_max_memory_mb: int = Field(default=512, alias="SANDBOX_MAX_MEMORY_MB")
    sandbox_max_cpus: float = Field(default=1.0, alias="SANDBOX_MAX_CPUS")
    sandbox_max_pids: int = Field(default=64, alias="SANDBOX_MAX_PIDS")
    sandbox_enforce_nproc: bool = Field(default=False, alias="SANDBOX_ENFORCE_NPROC")
    sandbox_docker_image: str = Field(
        default="python:3.12-slim",
        alias="SANDBOX_DOCKER_IMAGE",
    )
    sandbox_docker_user: str = Field(default="65534:65534", alias="SANDBOX_DOCKER_USER")
    autonomous_apply_writes: bool = Field(default=True, alias="AUTONOMOUS_APPLY_WRITES")

    # --- JARVIS Integration (Hermes primary + OpenJarvis legacy + shared Ollama + voice) ---
    web_port: int = Field(default=3100, alias="WEB_PORT")
    jarvis_agent_runtime: str = Field(default="auto", alias="JARVIS_AGENT_RUNTIME")

    hermes_enabled: bool = Field(default=False, alias="HERMES_ENABLED")
    hermes_host: str = Field(default="127.0.0.1", alias="HERMES_HOST")
    hermes_port: int = Field(default=8642, alias="HERMES_PORT")
    hermes_base_url: str = Field(default="http://127.0.0.1:8642", alias="HERMES_BASE_URL")
    hermes_api_key: str | None = Field(default=None, alias="HERMES_API_KEY")
    hermes_timeout_seconds: int = Field(default=180, alias="HERMES_TIMEOUT_SECONDS")
    hermes_default_model: str = Field(default="", alias="HERMES_DEFAULT_MODEL")
    hermes_approval_ttl_seconds: int = Field(default=600, alias="HERMES_APPROVAL_TTL_SECONDS")
    jarvis_autonomy_level: int = Field(default=2, alias="JARVIS_AUTONOMY_LEVEL")

    openjarvis_enabled: bool = Field(default=False, alias="OPENJARVIS_ENABLED")
    openjarvis_host: str = Field(default="127.0.0.1", alias="OPENJARVIS_HOST")
    openjarvis_port: int = Field(default=8000, alias="OPENJARVIS_PORT")
    openjarvis_base_url: str = Field(
        default="http://127.0.0.1:8000",
        alias="OPENJARVIS_BASE_URL",
    )
    openjarvis_api_key: str | None = Field(default=None, alias="OPENJARVIS_API_KEY")
    openjarvis_mcp_config_path: str = Field(default="", alias="OPENJARVIS_MCP_CONFIG_PATH")
    openjarvis_timeout_seconds: int = Field(default=120, alias="OPENJARVIS_TIMEOUT_SECONDS")
    openjarvis_default_model: str = Field(default="", alias="OPENJARVIS_DEFAULT_MODEL")

    ollama_enabled: bool = Field(default=False, alias="OLLAMA_ENABLED")
    ollama_host: str = Field(default="http://127.0.0.1:11434", alias="OLLAMA_HOST")
    ollama_default_model: str = Field(default="", alias="OLLAMA_DEFAULT_MODEL")
    ollama_timeout_seconds: int = Field(default=120, alias="OLLAMA_TIMEOUT_SECONDS")
    ollama_max_loaded_models: int = Field(default=1, alias="OLLAMA_MAX_LOADED_MODELS")
    ollama_num_parallel: int = Field(default=1, alias="OLLAMA_NUM_PARALLEL")
    ollama_keep_alive: str = Field(default="10m", alias="OLLAMA_KEEP_ALIVE")
    jarvis_rate_limit_per_minute: int = Field(default=60, alias="JARVIS_RATE_LIMIT_PER_MINUTE")
    internal_tool_token: str | None = Field(default=None, alias="DEVOS_INTERNAL_TOOL_TOKEN")

    jarvis_tier_fast_model: str = Field(default="", alias="JARVIS_TIER_FAST_MODEL")
    jarvis_tier_standard_model: str = Field(default="", alias="JARVIS_TIER_STANDARD_MODEL")
    jarvis_tier_reasoning_model: str = Field(default="", alias="JARVIS_TIER_REASONING_MODEL")

    # Safe-by-default feature flags
    voice_daemon_enabled: bool = Field(default=False, alias="VOICE_DAEMON_ENABLED")
    wake_word_enabled: bool = Field(default=False, alias="WAKE_WORD_ENABLED")
    desktop_actions_enabled: bool = Field(default=False, alias="DESKTOP_ACTIONS_ENABLED")
    autonomous_execution_enabled: bool = Field(
        default=False,
        alias="AUTONOMOUS_EXECUTION_ENABLED",
    )

    @field_validator("api_cors_origins", mode="before")
    @classmethod
    def parse_cors(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @model_validator(mode="after")
    def _validate_openjarvis_settings(self) -> "Settings":
        # Derive OPENJARVIS_BASE_URL from host/port when not explicitly overridden (D12).
        if not self.openjarvis_base_url.strip() or (
            "openjarvis_base_url" not in self.model_fields_set
            and (
                "openjarvis_host" in self.model_fields_set
                or "openjarvis_port" in self.model_fields_set
            )
        ):
            self.openjarvis_base_url = f"http://{self.openjarvis_host}:{self.openjarvis_port}"

        # Require OPENJARVIS_API_KEY whenever OpenJarvis is enabled (D11).
        if self.openjarvis_enabled and not (self.openjarvis_api_key or "").strip():
            raise ValueError(
                "OPENJARVIS_API_KEY is required when OPENJARVIS_ENABLED=true."
            )

        # Derive HERMES_BASE_URL from host/port when not explicitly overridden.
        if not self.hermes_base_url.strip() or (
            "hermes_base_url" not in self.model_fields_set
            and ("hermes_host" in self.model_fields_set or "hermes_port" in self.model_fields_set)
        ):
            self.hermes_base_url = f"http://{self.hermes_host}:{self.hermes_port}"

        # Require HERMES_API_KEY whenever Hermes is enabled (fail-closed).
        if self.hermes_enabled and not (self.hermes_api_key or "").strip():
            raise ValueError("HERMES_API_KEY is required when HERMES_ENABLED=true.")
        return self

    @property
    def openai_configured(self) -> bool:
        return bool(self.openai_api_key and self.openai_api_key.strip())

    @property
    def anthropic_configured(self) -> bool:
        return bool(self.anthropic_api_key and self.anthropic_api_key.strip())

    @property
    def hermes_configured(self) -> bool:
        return bool(
            self.hermes_enabled
            and self.hermes_base_url.strip()
            and (self.hermes_api_key or "").strip()
        )

    @property
    def openjarvis_configured(self) -> bool:
        return bool(
            self.openjarvis_enabled
            and self.openjarvis_base_url.strip()
            and (self.openjarvis_api_key or "").strip()
        )

    @property
    def effective_desktop_actions_enabled(self) -> bool:
        """DESKTOP_ACTIONS_ENABLED gates desktop control (supersedes COMPUTER_INTEGRATION_ENABLED)."""
        return bool(self.desktop_actions_enabled)

    @property
    def normalized_ollama_host(self) -> str:
        raw = self.ollama_host.strip().rstrip("/")
        if not raw:
            return "http://127.0.0.1:11434"
        if "://" not in raw:
            return f"http://{raw}"
        return raw


_WEAK_SECRET_KEYS = frozenset(
    {"", "dev-only-change-me", "change-me-in-production", "changeme", "secret"}
)


def validate_security_settings(settings: Settings) -> None:
    """Fail-closed startup guard for security-sensitive configuration (D11)."""
    if (
        settings.auth_required or settings.env.strip().lower() not in {"development", "test"}
    ) and settings.secret_key.strip() in _WEAK_SECRET_KEYS:
        raise RuntimeError(
            "Refusing to start with default/weak DEVOS_SECRET_KEY when "
            "DEVOS_AUTH_REQUIRED=true or DEVOS_ENV is not development/test."
        )
    if settings.openjarvis_enabled and not (settings.openjarvis_api_key or "").strip():
        raise RuntimeError("OPENJARVIS_API_KEY is required when OPENJARVIS_ENABLED=true.")
    if settings.hermes_enabled and not (settings.hermes_api_key or "").strip():
        raise RuntimeError("HERMES_API_KEY is required when HERMES_ENABLED=true.")


@lru_cache
def get_settings() -> Settings:
    return Settings()
