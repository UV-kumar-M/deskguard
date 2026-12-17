from __future__ import annotations

from fastapi.testclient import TestClient

from app.db import session as db_session_module


def test_health_returns_200_when_db_ok(monkeypatch) -> None:
    from app.main import app

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    monkeypatch.setattr(db_session_module, "SessionLocal", lambda: FakeSession())
    monkeypatch.setattr(db_session_module, "check_database_connection", lambda db: True)
    # Also patch the symbols imported into app.main.
    import app.main as main_module

    monkeypatch.setattr(main_module, "SessionLocal", lambda: FakeSession())
    monkeypatch.setattr(main_module, "check_database_connection", lambda db: True)

    client = TestClient(app)
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "db": "ok"}


def test_health_returns_503_problem_details_when_db_down(monkeypatch) -> None:
    from app.main import app

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    import app.main as main_module

    monkeypatch.setattr(main_module, "SessionLocal", lambda: FakeSession())
    monkeypatch.setattr(main_module, "check_database_connection", lambda db: False)

    client = TestClient(app)
    response = client.get("/health")

    assert response.status_code == 503
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["type"] == "about:blank"
    assert body["title"] == "Service Unavailable"
    assert body["status"] == 503
    assert body["detail"] == "Database health check failed."
    assert body["instance"] == "/health"
    assert body["code"] == "unhealthy"