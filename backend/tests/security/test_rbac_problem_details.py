"""RFC 9457 and RBAC boundary checks for protected API responses."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.rate_limit import rate_limiter
from app.db.models import User
from app.services.approval_service import create_pending_approval

TEST_PASSWORD = "OfflineTestPassword123!"


def _login(client: TestClient, email: str) -> str:
    response = client.post(
        "/api/auth/login",
        json={"email": email, "password": TEST_PASSWORD},
    )
    assert response.status_code == 200
    return response.json()["access_token"]


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _assert_problem(response: Any, status: int) -> dict[str, Any]:
    assert response.status_code == status
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["type"] == "about:blank"
    assert body["title"]
    assert body["status"] == status
    assert body["detail"]
    assert body["instance"]
    assert body["code"]
    return body


def _create_approval(
    sessions: sessionmaker[Session],
    settings: Settings,
    *,
    owner_email: str = "alice@company.com",
    expires_delta: timedelta | None = None,
    tamper: bool = False,
) -> tuple[int, str]:
    with sessions() as db:
        owner = db.query(User).filter(User.email == owner_email).one()
        token = secrets.token_urlsafe(32)
        pending = create_pending_approval(
            db,
            user=owner,
            proposed_payload={
                "title": "VPN access request",
                "description": "Work laptop VPN access",
                "category": "vpn",
                "priority": "medium",
            },
            raw_token=token,
            settings=settings,
        )
        if expires_delta is not None:
            pending.approval.expires_at = datetime.now(UTC) + expires_delta
            db.commit()
        if tamper:
            pending.approval.payload_hash = "0" * 64
            db.commit()
        return pending.approval.id, token


def _approve(client: TestClient, token: str, approval_id: int, bearer: str):
    return client.post(
        "/api/chat/approve",
        headers=_headers(bearer),
        json={"approval_id": approval_id, "token": token, "decision": "approve"},
    )


def test_400_401_403_and_404_are_problem_details(phase4_client) -> None:
    client, _sessions, _settings = phase4_client
    alice = _login(client, "alice@company.com")
    bad_query = _assert_problem(
        client.get("/api/tickets?status=INVALID", headers=_headers(alice)),
        400,
    )
    assert bad_query["code"] == "invalid_query"

    unauthenticated = _assert_problem(client.get("/metrics/summary"), 401)
    assert unauthenticated["code"] == "auth_required"

    forbidden = _assert_problem(
        client.post(
            "/api/admin/tickets/TKT-102/decision",
            headers=_headers(alice),
            json={"decision": "APPROVED", "resolution_note": "Unauthorized"},
        ),
        403,
    )
    assert forbidden["code"] == "forbidden"
    _assert_problem(client.get("/metrics/summary", headers=_headers(alice)), 403)

    not_found = _assert_problem(client.get("/api/tickets/TKT-102", headers=_headers(alice)), 404)
    assert not_found["detail"] == "Ticket not found."


def test_409_closed_ticket_and_approval_replay_expiry_tamper_and_ownership(phase4_client) -> None:
    client, sessions, settings = phase4_client
    alice = _login(client, "alice@company.com")
    bob = _login(client, "bob@company.com")
    admin = _login(client, "admin@company.com")

    closed = _assert_problem(
        client.post(
            "/api/admin/tickets/TKT-101/decision",
            headers=_headers(admin),
            json={"decision": "APPROVED", "resolution_note": "Already closed"},
        ),
        409,
    )
    assert closed["code"] == "conflict"

    replay_id, replay_token = _create_approval(sessions, settings)
    assert _approve(client, replay_token, replay_id, alice).status_code == 200
    _assert_problem(_approve(client, replay_token, replay_id, alice), 409)

    expired_id, expired_token = _create_approval(
        sessions, settings, expires_delta=timedelta(minutes=-1)
    )
    _assert_problem(_approve(client, expired_token, expired_id, alice), 409)

    tampered_id, tampered_token = _create_approval(sessions, settings, tamper=True)
    _assert_problem(_approve(client, tampered_token, tampered_id, alice), 409)

    cross_user_id, cross_user_token = _create_approval(sessions, settings)
    _assert_problem(_approve(client, cross_user_token, cross_user_id, bob), 409)


def test_422_extra_fields_chat_lengths_and_ticket_code(phase4_client) -> None:
    client, _sessions, settings = phase4_client
    alice = _login(client, "alice@company.com")
    headers = _headers(alice)

    extra = _assert_problem(
        client.post(
            "/api/tickets",
            headers=headers,
            json={
                "title": "Extra field",
                "description": "Should fail validation",
                "category": "vpn",
                "role": "it_agent",
            },
        ),
        422,
    )
    assert any("role" in error["field"] for error in extra["errors"])

    _assert_problem(client.post("/api/chat", headers=headers, json={"message": ""}), 422)
    settings.chat_max_chars = 2000
    _assert_problem(
        client.post("/api/chat", headers=headers, json={"message": "x" * 2001}),
        422,
    )
    _assert_problem(client.get("/api/tickets/not-a-ticket-id", headers=headers), 422)


def test_429_includes_retry_after_and_problem_fields(phase4_client) -> None:
    client, _sessions, settings = phase4_client
    alice = _login(client, "alice@company.com")
    settings.rate_limit_requests = 1
    rate_limiter.reset()
    assert client.get("/api/auth/me", headers=_headers(alice)).status_code == 200

    blocked = client.get("/api/auth/me", headers=_headers(alice))
    body = _assert_problem(blocked, 429)
    assert body["code"] == "rate_limited"
    assert int(blocked.headers["Retry-After"]) >= 1


def test_503_is_an_rfc9457_problem_when_database_is_unhealthy(
    phase4_client,
    monkeypatch,
) -> None:
    client, _sessions, _settings = phase4_client
    import app.main as main_module

    class FailedSession:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    monkeypatch.setattr(main_module, "SessionLocal", FailedSession)
    monkeypatch.setattr(main_module, "check_database_connection", lambda _db: False)
    body = _assert_problem(client.get("/health"), 503)
    assert body["title"] == "Service Unavailable"
    assert body["instance"] == "/health"
    assert body["code"] == "unhealthy"
