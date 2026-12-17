"""Application settings loaded from environment variables.

All tunable values are defined here (and overridable via .env) to avoid magic numbers.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration for the DeskGuard backend."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # App & Auth
    app_name: str = "DeskGuard API"
    app_env: Literal["development", "test", "production"] = Field(default="development")
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = Field(default="INFO")
    secret_key: SecretStr = Field(
        default=SecretStr("dev-only-change-me-in-env-32-chars"),
        min_length=16,
    )
    jwt_algorithm: str = Field(default="HS256")
    jwt_expire_minutes: int = Field(default=60, ge=1, le=1440)
    seed_demo_password: SecretStr = Field(
        default=SecretStr("ChangeMe123!"),
        min_length=8,
    )
    allow_seed_reset: bool = Field(default=False)

    # Storage
    sqlite_path: str = Field(default="./data/deskguard.db")
    chroma_dir: str = Field(default="./data/chromadb")
    policy_docs_dir: str = Field(default="../data/policy_docs")

    # Providers & Models
    groq_api_key: SecretStr = SecretStr("")
    groq_model_fast: str = Field(default="llama-3.1-8b-instant")
    groq_model_strong: str = Field(default="llama-3.3-70b-versatile")
    openrouter_api_key: SecretStr = SecretStr("")
    openrouter_model: str = Field(default="google/gemini-2.0-flash-exp:free")
    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = Field(default="gemini-2.0-flash")
    gemini_embedding_model: str = Field(default="gemini-embedding-001")

    # Estimated provider prices (USD per 1M tokens); tunable via .env, never logged.
    groq_fast_prompt_usd_per_1m: float = Field(default=0.05, ge=0)
    groq_fast_completion_usd_per_1m: float = Field(default=0.08, ge=0)
    groq_strong_prompt_usd_per_1m: float = Field(default=0.59, ge=0)
    groq_strong_completion_usd_per_1m: float = Field(default=0.79, ge=0)
    openrouter_prompt_usd_per_1m: float = Field(default=0.0, ge=0)
    openrouter_completion_usd_per_1m: float = Field(default=0.0, ge=0)
    gemini_prompt_usd_per_1m: float = Field(default=0.0, ge=0)
    gemini_completion_usd_per_1m: float = Field(default=0.075, ge=0)

    # Reliability & Limits
    llm_timeout_seconds: float = Field(default=20.0, gt=0)
    llm_max_retries: int = Field(default=2, ge=0, le=10)
    llm_retry_base_seconds: float = Field(default=0.5, gt=0)
    llm_retry_max_seconds: float = Field(default=8.0, gt=0)
    llm_retry_after_max_seconds: float = Field(default=60.0, gt=0)
    llm_temperature: float = Field(default=0.2, ge=0, le=2)
    llm_max_output_tokens: int = Field(default=512, ge=1)
    cb_failure_threshold: int = Field(default=3, ge=1)
    cb_recovery_seconds: int = Field(default=30, ge=1)
    rate_limit_requests: int = Field(default=30, ge=1)
    rate_limit_window_seconds: int = Field(default=60, ge=1)

    # Agent, Approval & RAG
    agent_max_steps: int = Field(default=6, ge=1, le=20)
    agent_title_max_chars: int = Field(default=200, ge=1)
    approval_ttl_minutes: int = Field(default=10, ge=1, le=120)
    approval_token_bytes: int = Field(default=32, ge=16)
    chat_max_chars: int = Field(default=2000, ge=1, le=10000)
    router_strong_message_chars: int = Field(default=240, ge=1)
    rag_top_k: int = Field(default=4, ge=1, le=20)
    rag_min_score: float = Field(default=0.2, ge=0.0, le=1.0)
    rag_chunk_max_chars: int = Field(default=1200, ge=200)

    # Observability & Mode
    offline_mode: bool = Field(default=False)
    otel_exporter_otlp_endpoint: str = Field(default="")
    prompt_version: str = Field(default="assistant_v1")
    log_level_name: str | None = None  # deprecated alias guard; use LOG_LEVEL

    # Frontend passthrough documentation (read by the build, not backend runtime).
    vite_show_demo_hints: bool = Field(default=False)

    def resolved_sqlite_path(self) -> Path:
        """Return an absolute path for the configured SQLite database."""
        path = Path(self.sqlite_path)
        if not path.is_absolute():
            backend_dir = Path(__file__).resolve().parents[2]
            path = (backend_dir / path).resolve()
        return path

    def resolved_chroma_dir(self) -> Path:
        """Return an absolute path for the configured Chroma directory."""
        path = Path(self.chroma_dir)
        if not path.is_absolute():
            backend_dir = Path(__file__).resolve().parents[2]
            path = (backend_dir / path).resolve()
        return path

    def resolved_policy_docs_dir(self) -> Path:
        """Return an absolute path for policy docs."""
        path = Path(self.policy_docs_dir)
        if not path.is_absolute():
            backend_dir = Path(__file__).resolve().parents[2]
            path = (backend_dir / path).resolve()
        return path

    @property
    def database_url(self) -> str:
        """SQLAlchemy database URL for the configured SQLite database."""
        return f"sqlite:///{self.resolved_sqlite_path().as_posix()}"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
