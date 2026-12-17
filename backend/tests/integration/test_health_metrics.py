"""Health check and role-protected metrics integration tests."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.db.session import check_database_connection

TEST_PASSWORD = "OfflineTestPassword123!"


def _login(client: TestClient, email: str) -> str:
    response = client.post(
        "/api/auth/login",
        json={"email": email, "password": TEST_PASSWORD},
    )
    assert response.status_code == 200
    return response.json()["access_token"]


def test_health_returns_200_after_database_select_one(
    phase4_client,
    monkeypatch,
) -> None:
    client, sessions, _settings = phase4_client
    import app.main as main_module

    calls: list[bool] = []

    def health_check(db: Session) -> bool:
        result = check_database_connection(db)
        calls.append(result)
        return result

    monkeypatch.setattr(main_module, "SessionLocal", sessions)
    monkeypatch.setattr(main_module, "check_database_connection", health_check)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "db": "ok"}
    assert calls == [True]


def test_health_returns_503_on_database_failure(phase4_client, monkeypatch) -> None:
    client, _sessions, _settings = phase4_client
    import app.main as main_module

    class FailedSession:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    monkeypatch.setattr(main_module, "SessionLocal", FailedSession)
    monkeypatch.setattr(main_module, "check_database_connection", lambda _db: False)
    response = client.get("/health")
    assert response.status_code == 503
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["status"] == 503
    assert response.json()["code"] == "unhealthy"


def test_metrics_summary_is_authenticated_and_it_agent_only(
    phase4_client: tuple[TestClient, sessionmaker[Session], object],
) -> None:
    client, _sessions, _settings = phase4_client
    unauthenticated = client.get("/metrics/summary")
    assert unauthenticated.status_code == 401
    assert unauthenticated.headers["content-type"].startswith("application/problem+json")

    alice = _login(client, "alice@company.com")
    forbidden = client.get(
        "/metrics/summary",
        headers={"Authorization": f"Bearer {alice}"},
    )
    assert forbidden.status_code == 403
    assert forbidden.headers["content-type"].startswith("application/problem+json")

    admin = _login(client, "admin@company.com")
    allowed = client.get(
        "/metrics/summary",
        headers={"Authorization": f"Bearer {admin}"},
    )
    assert allowed.status_code == 200
    assert {
        "date",
        "total_requests",
        "errors",
        "avg_latency_ms",
        "p95_latency_ms",
        "tokens",
        "estimated_usd_cost",
        "fallback_count",
        "provider_counts",
    }.issubset(allowed.json())
