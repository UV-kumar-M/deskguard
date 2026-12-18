"""Integration tests for tickets, approvals, RBAC, and metrics (Feature 3)."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker

from alembic import command
from app.core.config import Settings, get_settings
from app.core.rate_limit import rate_limiter
from app.db.models import AssistantApproval, AuditLog, Ticket, User
from app.db.seed import seed_demo_data
from app.db.session import get_db
from app.main import app
from app.services.approval_service import (
    canonical_payload_json,
    create_pending_approval,
    hash_token,
)

PASSWORD = "ChangeMe123!"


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
    db_path = tmp_path / "tickets_approvals.db"
    command.upgrade(_alembic_config(db_path), "head")
    engine = _engine(db_path)
    TestingSessionLocal = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, class_=Session
    )
    settings = Settings(
        _env_file=None,
        APP_ENV="test",
        SECRET_KEY="test-secret-key-for-jwt-32chars-plus",
        SQLITE_PATH=str(db_path),
        RATE_LIMIT_REQUESTS=1000,
        RATE_LIMIT_WINDOW_SECONDS=60,
        APPROVAL_TTL_MINUTES=10,
        CHAT_MAX_CHARS=2000,
    )
    with TestingSessionLocal() as db:
        seed_demo_data(db, settings)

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
    with TestClient(app) as client:
        yield client, TestingSessionLocal, settings
    app.dependency_overrides.clear()
    rate_limiter.reset()
    engine.dispose()


def _login(client: TestClient, email: str) -> str:
    resp = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _h(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _problem_assertions(body: dict) -> None:
    for key in ("type", "title", "status", "detail", "instance", "code"):
        assert key in body


def test_role_scoped_listing_filters_and_empty_state(env) -> None:
    client, _, _ = env
    alice = _login(client, "alice@company.com")
    admin = _login(client, "admin@company.com")

    own = client.get("/api/tickets", headers=_h(alice))
    assert own.status_code == 200
    body = own.json()
    assert body["total"] == len(body["items"])
    assert all(t["ticket_code"] != "TKT-102" for t in body["items"])
    codes = [t["ticket_code"] for t in body["items"]]
    assert codes == sorted(codes, reverse=True)

    all_tickets = client.get("/api/tickets", headers=_h(admin)).json()["items"]
    assert any(t["ticket_code"] == "TKT-102" for t in all_tickets)

    pending = client.get("/api/tickets?status=PENDING_APPROVAL", headers=_h(admin)).json()
    assert pending["items"]
    assert all(t["status"] == "PENDING_APPROVAL" for t in pending["items"])

    searched = client.get("/api/tickets?q=VPN", headers=_h(admin)).json()
    assert searched["items"]
    assert all("vpn" in (t["category"] + t["title"]).lower() for t in searched["items"])

    empty = client.get("/api/tickets?q=does-not-exist", headers=_h(alice)).json()
    assert empty["total"] == 0 and empty["items"] == []

    invalid = client.get("/api/tickets?status=BOGUS", headers=_h(alice))
    assert invalid.status_code == 400
    assert invalid.headers["content-type"].startswith("application/problem+json")
    _problem_assertions(invalid.json())


def test_cross_user_get_and_malformed_ids(env) -> None:
    client, _, _ = env
    alice = _login(client, "alice@company.com")

    missing = client.get("/api/tickets/TKT-102", headers=_h(alice))
    assert missing.status_code == 404
    assert missing.headers["content-type"].startswith("application/problem+json")
    _problem_assertions(missing.json())

    for bad in ["TKT-abc", "TKT-1;DROP TABLE tickets", "1=1", "TKT-"]:
        resp = client.get(f"/api/tickets/{bad}", headers=_h(alice))
        assert resp.status_code == 422, bad
        assert resp.headers["content-type"].startswith("application/problem+json")


def test_manual_create_sets_owner_status_and_audit(env) -> None:
    client, SessionLocal, _ = env
    alice = _login(client, "alice@company.com")
    resp = client.post(
        "/api/tickets",
        headers=_h(alice),
        json={
            "title": "Manual request",
            "description": "Created without assistant",
            "category": "software",
            "priority": "low",
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["status"] == "PENDING_APPROVAL"
    assert body["ticket_code"].startswith("TKT-")
    assert body["title"] == "Manual request"

    with SessionLocal() as db:
        ticket = db.scalar(select(Ticket).where(Ticket.ticket_code == body["ticket_code"]))
        assert ticket is not None
        alice_user = db.scalar(select(User).where(User.email == "alice@company.com"))
        assert ticket.requester_id == alice_user.id
        created = list(
            db.execute(
                select(AuditLog).where(
                    AuditLog.action == "ticket_created",
                    AuditLog.target_id == body["ticket_code"],
                )
            ).all()
        )
        assert len(created) >= 1


def test_negative_rbac_and_metrics(env) -> None:
    client, _, _ = env
    alice = _login(client, "alice@company.com")
    admin = _login(client, "admin@company.com")

    denied = client.post(
        "/api/admin/tickets/TKT-107/decision",
        headers=_h(alice),
        json={"decision": "APPROVED", "resolution_note": "nope"},
    )
    assert denied.status_code == 403
    _problem_assertions(denied.json())

    denied_metrics = client.get("/metrics/summary", headers=_h(alice))
    assert denied_metrics.status_code == 403
    _problem_assertions(denied_metrics.json())

    ok = client.get("/metrics/summary", headers=_h(admin))
    assert ok.status_code == 200
    body = ok.json()
    for key in (
        "date",
        "total_requests",
        "errors",
        "avg_latency_ms",
        "p95_latency_ms",
        "tokens",
        "estimated_usd_cost",
        "fallback_count",
        "provider_counts",
    ):
        assert key in body


def test_admin_decision_once_then_conflict(env) -> None:
    client, SessionLocal, _ = env
    admin = _login(client, "admin@company.com")
    resp = client.post(
        "/api/admin/tickets/TKT-103/decision",
        headers=_h(admin),
        json={"decision": "APPROVED", "resolution_note": "Approved for demo."},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "APPROVED"
    assert resp.json()["resolution_note"] == "Approved for demo."

    replay = client.post(
        "/api/admin/tickets/TKT-103/decision",
        headers=_h(admin),
        json={"decision": "REJECTED", "resolution_note": "Replay attempt."},
    )
    assert replay.status_code == 409
    _problem_assertions(replay.json())

    with SessionLocal() as db:
        ticket = db.scalar(select(Ticket).where(Ticket.ticket_code == "TKT-103"))
        assert ticket is not None
        assert ticket.status == "APPROVED"
        logs = list(
            db.execute(select(AuditLog).where(AuditLog.action == "ticket_decided")).all()
        )
        assert any(row[0].outcome == "conflict" for row in logs)


def _create_approval(
    env,
    *,
    user_email: str,
    expires_delta: timedelta | None = None,
    tamper: bool = False,
) -> tuple[int, str, dict]:
    _client, SessionLocal, settings = env
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == user_email))
        assert user is not None
        raw_token = secrets.token_urlsafe(32)
        payload = {
            "title": "Approved VPN",
            "description": "Access confirmed by employee",
            "category": "vpn",
            "priority": "medium",
        }
        result = create_pending_approval(
            db,
            user=user,
            proposed_payload=payload,
            raw_token=raw_token,
            settings=settings,
        )
        approval_id = result.approval.id
        if expires_delta is not None:
            result.approval.expires_at = datetime.now(UTC) + expires_delta
            db.commit()
        if tamper:
            result.approval.payload_hash = "0" * 64
            db.commit()
    return approval_id, raw_token, payload


def test_approval_valid_approve_creates_one_ticket_and_replay_conflicts(env) -> None:
    client, SessionLocal, _ = env
    alice = _login(client, "alice@company.com")
    approval_id, raw_token, _ = _create_approval(env, user_email="alice@company.com")

    def call(decision: str = "approve", token: str = raw_token):
        return client.post(
            "/api/chat/approve",
            headers=_h(alice),
            json={
                "approval_id": approval_id,
                "token": token,
                "decision": decision,
            },
        )

    before = client.get("/api/tickets", headers=_h(alice)).json()["total"]
    first = call()
    assert first.status_code == 200, first.text
    assert first.json()["status"] == "created"
    after = client.get("/api/tickets", headers=_h(alice)).json()["total"]
    assert after == before + 1

    replay = call()
    assert replay.status_code == 409
    _problem_assertions(replay.json())
    after_replay = client.get("/api/tickets", headers=_h(alice)).json()["total"]
    assert after_replay == after

    with SessionLocal() as db:
        approval = db.get(AssistantApproval, approval_id)
        assert approval is not None
        assert approval.status == "used"
        actions = [row[0] for row in db.execute(select(AuditLog.action)).all()]
        for action in ("approval_requested", "approval_confirmed", "approval_conflict"):
            assert action in actions


def test_approval_expired_cross_user_tampered_conflict(env) -> None:
    client, SessionLocal, _ = env
    alice = _login(client, "alice@company.com")
    bob = _login(client, "bob@company.com")

    expired_id, expired_token, _ = _create_approval(
        env, user_email="alice@company.com", expires_delta=timedelta(minutes=-2)
    )
    resp = client.post(
        "/api/chat/approve",
        headers=_h(alice),
        json={"approval_id": expired_id, "token": expired_token, "decision": "approve"},
    )
    assert resp.status_code == 409

    cross_id, cross_token, _ = _create_approval(env, user_email="alice@company.com")
    resp = client.post(
        "/api/chat/approve",
        headers=_h(bob),
        json={"approval_id": cross_id, "token": cross_token, "decision": "approve"},
    )
    assert resp.status_code == 409

    tampered_id, tampered_token, _ = _create_approval(
        env, user_email="alice@company.com", tamper=True
    )
    resp = client.post(
        "/api/chat/approve",
        headers=_h(alice),
        json={"approval_id": tampered_id, "token": tampered_token, "decision": "approve"},
    )
    assert resp.status_code == 409

    with SessionLocal() as db:
        conflict_logs = list(
            db.execute(
                select(AuditLog).where(AuditLog.action == "approval_conflict")
            ).all()
        )
        assert len(conflict_logs) >= 3


def test_approval_cancel_marks_cancelled_no_ticket_replay_conflicts(env) -> None:
    client, SessionLocal, _ = env
    alice = _login(client, "alice@company.com")
    approval_id, raw_token, _ = _create_approval(env, user_email="alice@company.com")
    before = client.get("/api/tickets", headers=_h(alice)).json()["total"]

    resp = client.post(
        "/api/chat/approve",
        headers=_h(alice),
        json={"approval_id": approval_id, "token": raw_token, "decision": "cancel"},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "cancelled"
    assert resp.json()["ticket"] is None
    after = client.get("/api/tickets", headers=_h(alice)).json()["total"]
    assert after == before

    replay = client.post(
        "/api/chat/approve",
        headers=_h(alice),
        json={"approval_id": approval_id, "token": raw_token, "decision": "cancel"},
    )
    assert replay.status_code == 409

    with SessionLocal() as db:
        approval = db.get(AssistantApproval, approval_id)
        assert approval is not None
        assert approval.status == "cancelled"
        actions = [row[0] for row in db.execute(select(AuditLog.action)).all()]
        assert "approval_cancelled" in actions


def test_chat_validation_empty_oversized(env) -> None:
    client, _, settings = env
    alice = _login(client, "alice@company.com")

    for message in ["", "   ", "\n\t"]:
        resp = client.post("/api/chat", headers=_h(alice), json={"message": message})
        assert resp.status_code == 422
        _problem_assertions(resp.json())

    too_long = "x" * (settings.chat_max_chars + 1)
    resp = client.post("/api/chat", headers=_h(alice), json={"message": too_long})
    assert resp.status_code == 422
    _problem_assertions(resp.json())


def test_token_hash_only_no_raw_token_stored(env) -> None:
    _client, SessionLocal, settings = env
    raw_token = secrets.token_urlsafe(48)
    payload = {
        "title": "x",
        "description": "y",
        "category": "general",
        "priority": "low",
    }
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == "alice@company.com"))
        result = create_pending_approval(
            db,
            user=user,
            proposed_payload=payload,
            raw_token=raw_token,
            settings=settings,
        )
        stored = db.get(AssistantApproval, result.approval.id)
        assert stored is not None
        assert stored.token_hash == hash_token(raw_token)
        assert stored.token_hash != raw_token
        assert raw_token not in stored.proposed_payload_json
        assert stored.payload_hash == hash_token(canonical_payload_json(payload))


def test_approval_persists_citation_summary_and_requester_email_and_escapes_like(env) -> None:
    client, SessionLocal, settings = env
    alice_token = _login(client, "alice@company.com")
    admin_token = _login(client, "admin@company.com")
    raw_token = secrets.token_urlsafe(32)
    payload = {
        "title": "Travel VPN access",
        "description": "Need WireGuard VPN access for client travel.",
        "category": "vpn",
        "priority": "medium",
        "policy_citation": "vpn-access-policy.md, Section 2.1",
    }
    with SessionLocal() as db:
        alice = db.scalar(select(User).where(User.email == "alice@company.com"))
        assert alice is not None
        pending = create_pending_approval(
            db,
            user=alice,
            proposed_payload=payload,
            raw_token=raw_token,
            settings=settings,
        )
        approval_id = pending.approval.id

    approved = client.post(
        "/api/chat/approve",
        headers=_h(alice_token),
        json={"approval_id": approval_id, "token": raw_token, "decision": "approve"},
    )
    assert approved.status_code == 200
    ticket = approved.json()["ticket"]
    assert ticket["policy_doc"] == "vpn-access-policy.md"
    assert ticket["policy_section"] == "2.1"
    assert ticket["ai_summary"]
    assert ticket["requester_email"] == "alice@company.com"

    admin_list = client.get("/api/tickets", headers=_h(admin_token)).json()["items"]
    assert any(
        t["ticket_code"] == ticket["ticket_code"]
        and t["requester_email"] == "alice@company.com"
        for t in admin_list
    )

    wildcard_search = client.get("/api/tickets?q=%25", headers=_h(admin_token))
    assert wildcard_search.status_code == 200
    assert wildcard_search.json()["total"] == 0
