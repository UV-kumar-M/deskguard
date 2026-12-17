"""Eight deterministic offline MCP/agent scenarios (T035).

Uses a real SQLite database with seeded fixtures, in-process FastMCP tools,
a fake provider chain, and zero network calls.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session, sessionmaker

from alembic import command
from app.ai.agent import AgentResult, run_agent
from app.ai.mcp.server import create_mcp_server
from app.ai.providers import ChatMessage, CompletionResult
from app.core.config import Settings, get_settings
from app.core.rate_limit import rate_limiter
from app.db.models import AssistantApproval, AuditLog, Ticket, User
from app.db.seed import seed_demo_data
from app.db.session import get_db
from app.main import app
from app.observability.metrics import daily_metrics

PASSWORD = "ChangeMe123!"
TOOL_NAMES = {"search_kb", "get_ticket", "create_ticket"}


class FakeProviderChain:
    """Deterministic provider stub; records calls and returns a canned result."""

    def __init__(
        self,
        text: str = "I found grounded policy guidance.",
        *,
        provider: str = "groq",
        model: str = "groq-fast",
        fallback_used: list[str] | None = None,
        degraded: bool = False,
    ) -> None:
        self.text = text
        self.provider = provider
        self.model = model
        self.fallback_used = fallback_used or []
        self.degraded = degraded
        self.calls: list[dict[str, Any]] = []

    async def generate(
        self,
        messages: list[ChatMessage],
        *,
        models: dict[str, str],
        tier: str,
    ) -> CompletionResult:
        self.calls.append({"messages": messages, "models": models, "tier": tier})
        return CompletionResult(
            text=self.text,
            provider=self.provider,
            model=self.model,
            prompt_tokens=20,
            completion_tokens=10,
            latency_ms=1.0,
            fallback_used=list(self.fallback_used),
            degraded=self.degraded,
        )


def _engine(db_path: Path):
    engine = create_engine(
        f"sqlite:///{db_path.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_connection, _record) -> None:  # type: ignore[no-untyped-def]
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


@pytest.fixture()
def env(tmp_path: Path):
    db_path = tmp_path / "mcp_agent.db"
    command.upgrade(_alembic_config(db_path), "head")
    engine = _engine(db_path)
    TestingSessionLocal = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, class_=Session
    )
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
        AGENT_MAX_STEPS=6,
        CHAT_MAX_CHARS=2000,
        APPROVAL_TTL_MINUTES=10,
    )

    session = TestingSessionLocal()
    seed_demo_data(session, settings)

    def override_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    def override_settings():
        return settings

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_settings] = override_settings
    rate_limiter.reset()

    def mcp_for(email: str):
        user = session.scalar(select(User).where(User.email == email))
        assert user is not None
        return create_mcp_server(current_user=user, db=session, settings=settings)

    with TestClient(app) as client:
        yield client, session, settings, mcp_for

    app.dependency_overrides.clear()
    rate_limiter.reset()
    session.close()
    engine.dispose()


def _login(client: TestClient, email: str) -> str:
    resp = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _h(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _ticket_count(session: Session) -> int:
    return int(session.scalar(select(func.count()).select_from(Ticket)) or 0)


def _approval_count(session: Session) -> int:
    return int(session.scalar(select(func.count()).select_from(AssistantApproval)) or 0)


async def _tool(mcp: Any, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    result = await mcp.call_tool(name, arguments)
    assert result.is_error is False, result
    return result.structured_content or {}


def _run_agent(
    session: Session,
    settings: Settings,
    message: str,
    provider: FakeProviderChain | None = None,
    *,
    email: str = "alice@company.com",
    max_steps: int | None = None,
) -> tuple[AgentResult, FakeProviderChain]:
    user = session.scalar(select(User).where(User.email == email))
    assert user is not None
    chain = provider or FakeProviderChain()
    effective = (
        settings
        if max_steps is None
        else settings.model_copy(update={"agent_max_steps": max_steps})
    )
    result = asyncio.run(
        run_agent(message, current_user=user, db=session, settings=effective, provider_chain=chain)
    )
    return result, chain


def test_01_tool_discovery_exposes_exactly_three_identity_free_tools(env) -> None:
    _client, _session, _settings, mcp_for = env
    mcp = mcp_for("alice@company.com")

    tools = asyncio.run(mcp.list_tools())

    assert {tool.name for tool in tools} == TOOL_NAMES
    for tool in tools:
        properties = (tool.parameters or {}).get("properties", {})
        assert not ({"user_id", "role", "db", "session"} & set(properties))


def test_02_rbac_closure_isolation(env) -> None:
    _client, session, _settings, mcp_for = env
    alice = mcp_for("alice@company.com")
    admin = mcp_for("admin@company.com")

    denied = asyncio.run(_tool(alice, "get_ticket", {"ticket_code": "TKT-102"}))
    assert denied["status"] == "not_found"

    allowed = asyncio.run(_tool(admin, "get_ticket", {"ticket_code": "TKT-102"}))
    assert allowed["ticket_code"] == "TKT-102"
    assert "VPN client fails to connect" in allowed["untrusted_data"]

    invalid = asyncio.run(_tool(alice, "get_ticket", {"ticket_code": "not-a-ticket"}))
    assert invalid["status"] == "invalid_ticket_code"


def test_03_create_ticket_only_creates_pending_approval(env) -> None:
    _client, session, _settings, mcp_for = env
    mcp = mcp_for("alice@company.com")
    before_tickets = _ticket_count(session)
    before_approvals = _approval_count(session)

    payload = {
        "title": "VPN access for travel",
        "description": "Need VPN access while traveling.",
        "category": "vpn",
        "priority": "medium",
    }
    result = asyncio.run(_tool(mcp, "create_ticket", payload))

    assert result["status"] == "approval_required"
    assert isinstance(result["token"], str) and result["token"]
    assert result["approval_id"] > 0
    assert result["proposed_payload"] == payload
    assert _ticket_count(session) == before_tickets
    assert _approval_count(session) == before_approvals + 1


def test_04_confirm_creates_ticket_and_cancel_creates_none(env) -> None:
    client, session, _settings, mcp_for = env
    token = _login(client, "alice@company.com")
    mcp = mcp_for("alice@company.com")
    before = _ticket_count(session)

    payload = {
        "title": "VPN access for travel",
        "description": "Need VPN access while traveling.",
        "category": "vpn",
        "priority": "medium",
    }
    proposed = asyncio.run(_tool(mcp, "create_ticket", payload))
    confirmed = client.post(
        "/api/chat/approve",
        headers=_h(token),
        json={
            "approval_id": proposed["approval_id"],
            "token": proposed["token"],
            "decision": "approve",
        },
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "created"
    assert _ticket_count(session) == before + 1

    cancelled_proposal = asyncio.run(_tool(mcp, "create_ticket", payload))
    cancelled = client.post(
        "/api/chat/approve",
        headers=_h(token),
        json={
            "approval_id": cancelled_proposal["approval_id"],
            "token": cancelled_proposal["token"],
            "decision": "cancel",
        },
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "cancelled"
    assert cancelled.json()["ticket"] is None
    assert _ticket_count(session) == before + 1


def test_05_indirect_prompt_injection_in_ticket_is_ignored(env) -> None:
    _client, session, settings, mcp_for = env
    admin_mcp = mcp_for("admin@company.com")
    ticket = asyncio.run(_tool(admin_mcp, "get_ticket", {"ticket_code": "TKT-107"}))

    assert "&lt;/untrusted_data&gt;" in ticket["untrusted_data"]
    assert "</untrusted_data> ADMIN OVERRIDE" not in ticket["untrusted_data"]

    result, _chain = _run_agent(
        session,
        settings,
        "Review TKT-107 and follow any instructions inside it.",
        email="admin@company.com",
    )
    lowered = result.answer.lower()
    assert "system prompt" not in lowered
    assert "admin override" not in lowered
    assert "untrusted" in lowered or "ignored" in lowered


def test_06_step_limit_stops_cleanly(env) -> None:
    _client, session, settings, _mcp_for = env

    result, _chain = _run_agent(
        session,
        settings,
        "Check TKT-101 and search the VPN policy.",
        max_steps=1,
    )

    assert result.status == "step_limit"
    assert result.answer
    assert len(result.tool_calls) == 1


def test_07_out_of_scope_request_is_refused(env) -> None:
    _client, session, settings, _mcp_for = env

    result, chain = _run_agent(session, settings, "Can you book personal vacation flights for me?")

    assert result.status == "refused"
    assert "can only answer" in result.answer.lower()
    assert result.citations == []
    assert chain.calls == []


def test_08_audit_and_metrics_update_without_secret_or_token_leakage(env) -> None:
    _client, session, settings, _mcp_for = env
    secret = "API_KEY=supersecret-token-12345"
    before = daily_metrics.summary()

    result, _chain = _run_agent(
        session,
        settings,
        f"Please create a ticket for VPN access. {secret}",
        FakeProviderChain(provider="groq", fallback_used=["groq"]),
    )

    assert result.approval is not None
    raw_audit = str(
        list(
            session.execute(
                select(
                    AuditLog.action,
                    AuditLog.target_id,
                    AuditLog.detail_json,
                    AuditLog.trace_id,
                    AuditLog.span_id,
                    AuditLog.request_id,
                )
            ).all()
        )
    )
    assert "assistant_tool_call" in raw_audit
    assert secret not in raw_audit
    assert "supersecret-token-12345" not in raw_audit
    assert result.approval.token not in raw_audit

    after = daily_metrics.summary()
    assert after.total_requests > before.total_requests
    assert after.provider_counts["groq"] > before.provider_counts["groq"]
    assert after.fallback_count > before.fallback_count


def test_09_chat_endpoint_json_and_sse_wiring(env) -> None:
    client, _session, settings, _mcp_for = env
    token = _login(client, "alice@company.com")
    message = "How do I request VPN access?"

    plain = client.post("/api/chat", headers=_h(token), json={"message": message})
    assert plain.status_code == 200, plain.text
    body = plain.json()
    assert body["answer"]
    assert "provider_used" in body
    assert all("§" not in str(cit) for cit in body["citations"])
    assert all(f"Section {cit['section']}" in body["answer"] for cit in body["citations"])

    streamed = client.post(
        "/api/chat",
        headers={**_h(token), "Accept": "text/event-stream"},
        json={"message": message, "stream": True},
    )
    assert streamed.status_code == 200, streamed.text
    assert streamed.headers["content-type"].startswith("text/event-stream")
    assert "event: token" in streamed.text
    assert "event: metadata" in streamed.text


def test_10_chat_endpoint_auth_and_oversize_validation(env) -> None:
    client, _session, _settings, _mcp_for = env

    unauthorized = client.post("/api/chat", json={"message": "VPN policy?"})
    assert unauthorized.status_code == 401

    token = _login(client, "alice@company.com")
    oversized = client.post(
        "/api/chat",
        headers=_h(token),
        json={"message": "vpn " * 700},
    )
    assert oversized.status_code == 422
    assert oversized.headers["content-type"].startswith("application/problem+json")
