from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import Settings, get_settings


def _clear_settings_cache() -> None:
    get_settings.cache_clear()  # type: ignore[attr-defined]


def test_settings_defaults() -> None:
    _clear_settings_cache()
    settings = Settings(
        _env_file=None,
        SECRET_KEY="unit-test-secret-key-at-least-16",
        SEED_DEMO_PASSWORD="UnitTestPass123!",
    )

    assert settings.app_env == "development"
    assert settings.jwt_algorithm == "HS256"
    assert settings.jwt_expire_minutes == 60
    assert settings.allow_seed_reset is False
    assert settings.offline_mode is False
    assert settings.llm_timeout_seconds == 20.0
    assert settings.llm_max_retries == 2
    assert settings.llm_max_output_tokens == 2048
    assert settings.groq_reasoning_effort == "low"
    assert settings.llm_retry_base_seconds == 0.5
    assert settings.llm_retry_max_seconds == 8.0
    assert settings.cb_failure_threshold == 3
    assert settings.cb_recovery_seconds == 30
    assert settings.rate_limit_requests == 30
    assert settings.rate_limit_window_seconds == 60
    assert settings.agent_max_steps == 6
    assert settings.approval_ttl_minutes == 10
    assert settings.chat_max_chars == 2000
    assert settings.rag_top_k == 4
    assert settings.rag_min_score == 0.55
    assert settings.rag_chunk_max_chars == 1200
    assert settings.prompt_version == "assistant_v1"
    assert settings.log_level == "INFO"
    assert settings.sqlite_path == "./data/deskguard.db"
    assert settings.chroma_dir == "./data/chromadb"
    assert settings.policy_docs_dir == "../data/policy_docs"
    assert settings.groq_model_fast == "openai/gpt-oss-20b"
    assert settings.groq_model_strong == "openai/gpt-oss-120b"
    assert settings.gemini_model == "gemini-3.5-flash-lite"
    assert settings.openrouter_model == "openrouter/free"


def test_env_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_settings_cache()
    monkeypatch.setenv("SECRET_KEY", "unit-test-secret-key-at-least-16")
    monkeypatch.setenv("SEED_DEMO_PASSWORD", "UnitTestPass123!")
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("JWT_EXPIRE_MINUTES", "15")
    monkeypatch.setenv("LLM_MAX_RETRIES", "4")
    monkeypatch.setenv("RATE_LIMIT_REQUESTS", "10")
    monkeypatch.setenv("RATE_LIMIT_WINDOW_SECONDS", "30")
    monkeypatch.setenv("OFFLINE_MODE", "true")
    monkeypatch.setenv("ALLOW_SEED_RESET", "true")
    monkeypatch.setenv("CHAT_MAX_CHARS", "1500")
    monkeypatch.setenv("RAG_TOP_K", "7")
    monkeypatch.setenv("PROMPT_VERSION", "assistant_v2")

    settings = Settings(_env_file=None)

    assert settings.app_env == "test"
    assert settings.jwt_expire_minutes == 15
    assert settings.llm_max_retries == 4
    assert settings.rate_limit_requests == 10
    assert settings.rate_limit_window_seconds == 30
    assert settings.offline_mode is True
    assert settings.allow_seed_reset is True
    assert settings.chat_max_chars == 1500
    assert settings.rag_top_k == 7
    assert settings.prompt_version == "assistant_v2"
    _clear_settings_cache()


def test_secretstr_fields_hide_values(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SECRET_KEY", "super-secret-key-value-123456")
    monkeypatch.setenv("SEED_DEMO_PASSWORD", "DemoPass123!")
    monkeypatch.setenv("GROQ_API_KEY", "groq-secret")
    monkeypatch.setenv("OPENROUTER_API_KEY", "openrouter-secret")
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-secret")

    settings = Settings(_env_file=None)

    assert isinstance(settings.secret_key, SecretStr)
    assert isinstance(settings.seed_demo_password, SecretStr)
    assert isinstance(settings.groq_api_key, SecretStr)
    assert isinstance(settings.openrouter_api_key, SecretStr)
    assert isinstance(settings.gemini_api_key, SecretStr)

    dumped = settings.model_dump()
    assert dumped["secret_key"].get_secret_value() == "super-secret-key-value-123456"
    assert "super-secret-key-value-123456" not in str(settings.secret_key)
    assert "DemoPass123!" not in str(settings.seed_demo_password)
    assert "groq-secret" not in repr(settings.groq_api_key)
    assert "openrouter-secret" not in repr(settings.openrouter_api_key)
    assert "gemini-secret" not in repr(settings.gemini_api_key)


def test_resolved_paths_are_absolute(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SECRET_KEY", "unit-test-secret-key-at-least-16")
    monkeypatch.setenv("SEED_DEMO_PASSWORD", "UnitTestPass123!")
    monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "deskguard.db"))
    monkeypatch.setenv("CHROMA_DIR", str(tmp_path / "chroma"))
    monkeypatch.setenv("POLICY_DOCS_DIR", str(tmp_path / "policy_docs"))

    settings = Settings(_env_file=None)

    assert settings.resolved_sqlite_path().is_absolute()
    assert settings.resolved_chroma_dir().is_absolute()
    assert settings.resolved_policy_docs_dir().is_absolute()
    assert settings.database_url.startswith("sqlite:///")


def test_invalid_numeric_setting_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SECRET_KEY", "unit-test-secret-key-at-least-16")
    monkeypatch.setenv("SEED_DEMO_PASSWORD", "UnitTestPass123!")
    monkeypatch.setenv("JWT_EXPIRE_MINUTES", "0")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_secret_settings_are_required(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.delenv("SEED_DEMO_PASSWORD", raising=False)

    with pytest.raises(ValidationError):
        Settings(_env_file=None, SEED_DEMO_PASSWORD="UnitTestPass123!")

    with pytest.raises(ValidationError):
        Settings(_env_file=None, SECRET_KEY="unit-test-secret-key-at-least-16")
