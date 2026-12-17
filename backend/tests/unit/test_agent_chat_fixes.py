from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx
from alembic.config import Config
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker

from alembic import command
from app.ai.agent import run_agent
from app.ai.providers import PROVIDER_GROQ, ChatMessage, CompletionResult, LLMProviderChain
from app.core.config import Settings
from app.db.models import User
from app.db.seed import seed_demo_data


class FakeProviderChain:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def generate(self, messages, *, models, tier, **kwargs):
        self.calls.append({"messages": messages, "models": models, "tier": tier, "kwargs": kwargs})
        return CompletionResult(
            text="Hi there! How can I help with your IT request today?",
            provider="groq",
            model="fake-model",
            prompt_tokens=1,
            completion_tokens=1,
        )


def _engine(db_path: Path):
    engine = create_engine(
        f"sqlite:///{db_path.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_connection, _record):  # type: ignore[no-untyped-def]
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    return engine


def _alembic_config(db_path: Path) -> Config:
    backend_dir = Path(__file__).resolve().parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    config.set_main_option("script_location", str(backend_dir / "alembic"))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    return config


def _seeded_session(tmp_path: Path):
    db_path = tmp_path / "chatfix.db"
    command.upgrade(_alembic_config(db_path), "head")
    engine = _engine(db_path)
    session_local = sessionmaker(bind=engine, autoflush=False, autocommit=False, class_=Session)
    session = session_local()
    docs_dir = Path(__file__).resolve().parents[3] / "data" / "policy_docs"
    settings = Settings(
        _env_file=None,
        APP_ENV="test",
        OFFLINE_MODE=True,
        SECRET_KEY="test-secret-key-for-jwt-32chars-plus",
        SQLITE_PATH=str(db_path),
        POLICY_DOCS_DIR=str(docs_dir),
        CHROMA_DIR=str(tmp_path / "chroma"),
        RATE_LIMIT_REQUESTS=1000,
        RATE_LIMIT_WINDOW_SECONDS=60,
    )
    seed_demo_data(session, settings)
    return session, settings, engine


def test_ticket_not_found_has_no_none_no_sources(tmp_path: Path) -> None:
    session, settings, engine = _seeded_session(tmp_path)
    try:
        alice = session.scalar(select(User).where(User.email == "alice@company.com"))
        assert alice is not None
        result = asyncio.run(
            run_agent(
                "What is ticket 102 about?",
                current_user=alice,
                db=session,
                settings=settings,
            )
        )
        assert "None" not in result.answer
        assert "Sources:" not in result.answer
        assert result.citations == []
        assert "TKT-102" in result.answer
        assert "couldn't find ticket" in result.answer.lower()
    finally:
        session.close()
        engine.dispose()


def test_live_provider_receives_history_and_greeting_not_short_circuited(tmp_path: Path) -> None:
    session, settings, engine = _seeded_session(tmp_path)
    try:
        # Simulate live provider configured (so keyword refusal gate is skipped).
        settings = settings.model_copy(update={"offline_mode": False, "groq_api_key": "test-key"})
        alice = session.scalar(select(User).where(User.email == "alice@company.com"))
        assert alice is not None
        chain = FakeProviderChain()

        r1 = asyncio.run(
            run_agent(
                "Hello",
                current_user=alice,
                db=session,
                settings=settings,
                provider_chain=chain,
                history=[],
            )
        )
        assert r1.provider_used == "groq"
        assert r1.model_used != "offline-keyword"
        assert chain.calls
        sent_hello = chain.calls[-1]["messages"]
        assert any(m.role == "user" and "Hello" in m.content for m in sent_hello)

        # 3-turn follow-up context
        history = [
            {"role": "user", "content": "Do I need approval to install PyCharm Pro?"},
            {"role": "assistant", "content": "Yes, paid software needs IT approval."},
            {"role": "user", "content": "can you draft a ticket for me?"},
            {"role": "assistant", "content": "Sure, what software do you need?"},
        ]
        r2 = asyncio.run(
            run_agent(
                "I need Pycharm Pro",
                current_user=alice,
                db=session,
                settings=settings,
                provider_chain=chain,
                history=history,
            )
        )
        assert r2.provider_used == "groq"
        sent = chain.calls[-1]["messages"]
        contents = [m.content for m in sent]
        assert "Do I need approval to install PyCharm Pro?" in contents
        assert "can you draft a ticket for me?" in contents
        assert any("I need Pycharm Pro" in c for c in contents)
    finally:
        session.close()
        engine.dispose()


def test_provider_null_content_falls_back_not_none() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if "groq.com" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"role": "assistant", "content": None}}],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1},
                },
            )
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": "Fallback answer"}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1},
            },
        )

    settings = Settings(
        _env_file=None,
        APP_ENV="test",
        OFFLINE_MODE=False,
        GROQ_API_KEY="g",
        OPENROUTER_API_KEY="o",
        GEMINI_API_KEY="",
    )
    chain = LLMProviderChain(settings, transport=httpx.MockTransport(handler))
    result = asyncio.run(chain.generate([ChatMessage(role="user", content="hi")], tier="cheap"))

    assert result.text == "Fallback answer"
    assert result.provider == "openrouter"
    assert "groq" in result.fallback_used
    assert result.fallback_used == ["groq"]
    assert result.text.strip()
    assert "None" not in result.text


def test_provider_omits_tools_and_tool_choice_when_disabled() -> None:
    seen: dict[str, dict] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["json"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": "ok"}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1},
            },
        )

    settings = Settings(
        _env_file=None,
        APP_ENV="test",
        OFFLINE_MODE=False,
        GROQ_API_KEY="k",
        OPENROUTER_API_KEY="",
        GEMINI_API_KEY="",
    )
    chain = LLMProviderChain(settings, transport=httpx.MockTransport(handler))
    result = asyncio.run(
        chain.generate(
            [ChatMessage(role="user", content="hi")],
            models={PROVIDER_GROQ: "m"},
            tier="cheap",
            tools=None,
            tool_choice="none",
        )
    )
    assert result.text == "ok"
    assert "tools" not in seen["json"]
    assert "tool_choice" not in seen["json"]


def test_offline_fallback_refuses_out_of_scope(tmp_path: Path) -> None:
    session, settings, engine = _seeded_session(tmp_path)
    try:
        alice = session.scalar(select(User).where(User.email == "alice@company.com"))
        assert alice is not None
        # OFFLINE_MODE True (default in fixture) => deterministic refusal path
        result = asyncio.run(
            run_agent(
                "Can you book personal vacation flights for me?",
                current_user=alice,
                db=session,
                settings=settings,
            )
        )
        assert result.status == "refused"
        assert result.provider_used == "offline"
        assert "can only answer" in result.answer.lower()
    finally:
        session.close()
        engine.dispose()
