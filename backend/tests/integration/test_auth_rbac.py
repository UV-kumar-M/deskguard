"""Integration tests for auth and RBAC (Feature 2)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import jwt
import pytest
from alembic.config import Config
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker

from alembic import command
from app.core.config import Settings, get_settings
from app.core.rate_limit import rate_limiter
from app.core.rbac import require_roles
from app.db.models import AuditLog, User
from app.db.seed import seed_demo_data
from app.db.session import get_db
from app.main import app


def _make_engine(db_path: Path):
    engine = create_engine(
        f"sqlite:///{db_path.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragmas(dbapi_connection, _connection_record) -> None:  # type: ignore[no-untyped-def]
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine


def _alembic_config(db_path: Path) -> Config:
    backend_dir = Path(__file__).resolve().parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    config.set_main_option("script_location", str(backend_dir / "alembic"))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    return config


@pytest.fixture()
def auth_client(tmp_path: Path) -> tuple[TestClient, sessionmaker[Session], Settings]:
    db_path = tmp_path / "auth.db"
    command.upgrade(_alembic_config(db_path), "head")
    engine = _make_engine(db_path)
    TestingSessionLocal = sessionmaker(
        bind=engine,
        autocommit=False,
        autoflush=False,
        class_=Session,
    )

    settings = Settings(
        _env_file=None,
        APP_ENV="test",
        SECRET_KEY="test-secret-key-for-jwt-32chars-plus",
        JWT_EXPIRE_MINUTES=60,
        SEED_DEMO_PASSWORD="ChangeMe123!",
        RATE_LIMIT_REQUESTS=3,
        RATE_LIMIT_WINDOW_SECONDS=60,
        SQLITE_PATH=str(db_path),
    )

    with TestingSessionLocal() as db:
        seed_demo_data(db, settings)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    def override_get_settings():
        return settings

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = override_get_settings
    rate_limiter.reset()

    # Minimal test-only route for RBAC negative case (does not add product surface area).
    # Registered once; harmless in test process.
    if not any(getattr(route, "path", None) == "/__test/it-only" for route in app.router.routes):

        @app.get("/__test/it-only")
        def _it_only(_: User = Depends(require_roles("it_agent"))):  # noqa: B008
            return {"ok": True}

    with TestClient(app) as client:
        yield client, TestingSessionLocal, settings

    app.dependency_overrides.clear()
    rate_limiter.reset()
    engine.dispose()


def _login(client: TestClient, email: str, password: str):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def _problem_assertions(body: dict) -> None:
    for key in ("type", "title", "status", "detail", "instance", "code"):
        assert key in body


def test_login_success_employee_and_it_agent_and_audits(auth_client) -> None:
    client, SessionLocal, _settings = auth_client

    for email, role in [("alice@company.com", "employee"), ("admin@company.com", "it_agent")]:
        resp = _login(client, email, "ChangeMe123!")
        assert resp.status_code == 200
        body = resp.json()
        assert body["token_type"] == "bearer"
        assert body["user"]["email"] == email
        assert body["user"]["role"] == role
        assert isinstance(body["access_token"], str) and body["access_token"]

    with SessionLocal() as db:
        actions = list(db.execute(select(AuditLog.action, AuditLog.outcome)).all())
    assert ("login_success", "success") in actions
    # no secrets in audit
    with SessionLocal() as db:
        details = [row[0] for row in db.execute(select(AuditLog.detail_json)).all()]
    assert all(d is None for d in details)


def test_login_wrong_password_returns_401_and_audits_no_secret(auth_client) -> None:
    client, SessionLocal, _settings = auth_client
    resp = _login(client, "alice@company.com", "WrongPassword123!")
    assert resp.status_code == 401
    assert resp.headers["content-type"].startswith("application/problem+json")
    body = resp.json()
    _problem_assertions(body)
    assert body["status"] == 401
    assert body["code"] == "invalid_credentials"
    assert "WrongPassword123!" not in str(body)

    with SessionLocal() as db:
        logs = db.query(AuditLog).filter(AuditLog.action == "login_failure").all()
    assert len(logs) >= 1
    assert all(log.actor_id is not None for log in logs)  # known user
    assert all(log.detail_json is None for log in logs)
    # ensure password/token not stored anywhere in audit columns
    with SessionLocal() as db:
        raw = [
            (log.action, log.target_type, log.target_id, log.outcome, log.detail_json)
            for log in db.query(AuditLog).all()
        ]
    assert "WrongPassword123!" not in str(raw)


def test_login_unknown_email_returns_401_generic(auth_client) -> None:
    client, SessionLocal, _settings = auth_client
    resp = _login(client, "nobody@company.com", "Whatever123!")
    assert resp.status_code == 401
    body = resp.json()
    _problem_assertions(body)
    assert body["code"] == "invalid_credentials"
    assert body["detail"] == "Invalid email or password."


def test_me_with_valid_token_returns_200(auth_client) -> None:
    client, _SessionLocal, _settings = auth_client
    login = _login(client, "alice@company.com", "ChangeMe123!").json()
    resp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {login['access_token']}"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["email"] == "alice@company.com"
    assert body["role"] == "employee"
    assert "password_hash" not in body


def test_me_missing_malformed_tampered_expired_token_return_401_problem(auth_client) -> None:
    client, _SessionLocal, settings = auth_client

    # missing
    resp = client.get("/api/auth/me")
    assert resp.status_code == 401
    body = resp.json()
    _problem_assertions(body)
    assert body["code"] == "auth_required"

    # malformed
    resp = client.get("/api/auth/me", headers={"Authorization": "Bearer not-a-jwt"})
    assert resp.status_code == 401
    assert resp.json()["status"] == 401

    # tampered (valid shape but wrong signature)
    token = jwt.encode(
        {
            "sub": "1",
            "iat": int(datetime.now(UTC).timestamp()),
            "exp": int((datetime.now(UTC) + timedelta(minutes=5)).timestamp()),
        },
        "wrong-secret-key-32-chars-minimum!!",
        algorithm="HS256",
    )
    resp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 401
    assert resp.headers["content-type"].startswith("application/problem+json")
    _problem_assertions(resp.json())

    # expired
    expired = jwt.encode(
        {
            "sub": "1",
            "iat": int((datetime.now(UTC) - timedelta(minutes=10)).timestamp()),
            "exp": int((datetime.now(UTC) - timedelta(minutes=5)).timestamp()),
        },
        settings.secret_key.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )
    resp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired}"})
    assert resp.status_code == 401
    body = resp.json()
    _problem_assertions(body)
    assert body["status"] == 401


def test_login_unknown_extra_field_returns_422_problem_details(auth_client) -> None:
    client, _SessionLocal, _settings = auth_client
    resp = client.post(
        "/api/auth/login",
        json={"email": "alice@company.com", "password": "ChangeMe123!", "role": "admin"},
    )
    assert resp.status_code == 422
    assert resp.headers["content-type"].startswith("application/problem+json")
    body = resp.json()
    _problem_assertions(body)
    assert body["status"] == 422
    assert body["code"] == "validation_error"
    assert isinstance(body.get("errors"), list)
    assert len(body["errors"]) >= 1
    assert any("role" in str(err.get("field", "")) for err in body["errors"])


def test_rbac_employee_denied_from_it_agent_route_returns_403(auth_client) -> None:
    client, _SessionLocal, _settings = auth_client
    login = _login(client, "alice@company.com", "ChangeMe123!").json()
    resp = client.get(
        "/__test/it-only",
        headers={"Authorization": f"Bearer {login['access_token']}"},
    )
    assert resp.status_code == 403
    assert resp.headers["content-type"].startswith("application/problem+json")
    body = resp.json()
    _problem_assertions(body)
    assert body["status"] == 403
    assert body["code"] == "forbidden"


def test_per_user_rate_limiter_returns_429_with_retry_after(auth_client) -> None:
    client, _SessionLocal, settings = auth_client
    # Login to get a token (login itself not rate-limited by user identity dependency)
    login = _login(client, "alice@company.com", "ChangeMe123!").json()
    headers = {"Authorization": f"Bearer {login['access_token']}"}

    # limit is 3 in this fixture
    for _ in range(settings.rate_limit_requests):
        ok = client.get("/api/auth/me", headers=headers)
        assert ok.status_code == 200

    blocked = client.get("/api/auth/me", headers=headers)
    assert blocked.status_code == 429
    assert blocked.headers["content-type"].startswith("application/problem+json")
    assert "Retry-After" in blocked.headers
    assert int(blocked.headers["Retry-After"]) >= 1
    body = blocked.json()
    _problem_assertions(body)
    assert body["status"] == 429
    assert body["code"] == "rate_limited"
    assert body["retry_after_seconds"] >= 1


def test_request_trace_and_span_ids_are_attached(auth_client) -> None:
    client, _SessionLocal, _settings = auth_client
    response = client.get(
        "/api/auth/me",
        headers={"X-Request-ID": "client-request-id"},
    )

    assert response.status_code == 401
    assert response.headers["X-Request-ID"] == "client-request-id"
    assert len(response.headers["X-Trace-ID"]) == 32
    assert len(response.headers["X-Span-ID"]) == 16
