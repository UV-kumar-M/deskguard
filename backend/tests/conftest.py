"""Shared pytest fixtures for offline backend tests."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker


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