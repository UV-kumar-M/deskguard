"""Shared pytest fixtures for offline backend tests."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings


@pytest.fixture(autouse=True)
def configure_required_test_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    """Provide non-production credentials to tests unless a test overrides them."""
    monkeypatch.setenv("SECRET_KEY", "offline-test-signing-key-not-for-production")
    monkeypatch.setenv("SEED_DEMO_PASSWORD", "ChangeMe123!")


@pytest.fixture()
def sqlite_engine(tmp_path: Path) -> Generator[Engine, None, None]:
    """Create a file-backed SQLite engine with WAL/FK pragmas for tests."""
    db_path = tmp_path / "test.db"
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

    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture()
def db_session(sqlite_engine: Engine) -> Generator[Session, None, None]:
    """Provide a DB session bound to the test engine."""
    testing_session_local = sessionmaker(
        bind=sqlite_engine,
        autocommit=False,
        autoflush=False,
        class_=Session,
    )
    session = testing_session_local()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def api_client() -> TestClient:
    """Test client for the minimal FastAPI app."""
    from app.main import app

    return TestClient(app)


@pytest.fixture(autouse=True)
def reset_circuit_breakers() -> Generator[None, None, None]:
    """Keep per-provider circuit breakers isolated between offline tests."""
    from app.ai.providers import reset_circuit_breakers as _reset

    _reset()
    yield
    _reset()


@pytest.fixture()
def phase4_client(
    tmp_path: Path,
) -> Generator[tuple[TestClient, sessionmaker[Session], Settings], None, None]:
    """Provide an isolated, seeded, offline API for Phase 4 security tests."""
    from app.core.config import get_settings
    from app.core.rate_limit import rate_limiter
    from app.db.models import Base
    from app.db.seed import seed_demo_data
    from app.db.session import get_db
    from app.main import app

    engine = create_engine(
        f"sqlite:///{(tmp_path / 'phase4.db').as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _set_phase4_pragmas(dbapi_connection, _connection_record) -> None:  # type: ignore[no-untyped-def]
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    test_sessions = sessionmaker(bind=engine, autoflush=False, class_=Session)
    settings = Settings(
        _env_file=None,
        APP_ENV="test",
        OFFLINE_MODE=True,
        SECRET_KEY="phase4-test-secret-key-not-for-production",
        SEED_DEMO_PASSWORD="OfflineTestPassword123!",
        SQLITE_PATH=str(tmp_path / "phase4.db"),
        RATE_LIMIT_REQUESTS=1000,
        RATE_LIMIT_WINDOW_SECONDS=60,
        CHAT_MAX_CHARS=2000,
    )
    with test_sessions() as db:
        seed_demo_data(db, settings)

    def override_get_db():
        db = test_sessions()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = lambda: settings
    rate_limiter.reset()
    client = TestClient(app)
    try:
        yield client, test_sessions, settings
    finally:
        client.close()
        app.dependency_overrides.clear()
        rate_limiter.reset()
        engine.dispose()