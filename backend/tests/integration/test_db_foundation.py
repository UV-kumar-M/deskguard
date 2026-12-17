from __future__ import annotations

from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from alembic import command
from app.core.config import Settings
from app.db import seed as seed_module
from app.db.models import Ticket, User
from app.db.seed import SEED_TICKETS, SEED_USERS, reset_demo_data, seed_demo_data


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


def test_sqlite_wal_and_foreign_keys_enforced(tmp_path: Path) -> None:
    db_path = tmp_path / "wal_fk.db"
    engine = _make_engine(db_path)
    try:
        with engine.begin() as conn:
            mode = conn.execute(text("PRAGMA journal_mode")).scalar_one()
            fk = conn.execute(text("PRAGMA foreign_keys")).scalar_one()
            conn.execute(text("CREATE TABLE parent(id INTEGER PRIMARY KEY)"))
            conn.execute(
                text(
                    "CREATE TABLE child(id INTEGER PRIMARY KEY, parent_id INTEGER NOT NULL "
                    "REFERENCES parent(id))"
                )
            )

        assert str(mode).lower() == "wal"
        assert int(fk) == 1

        with pytest.raises(IntegrityError):
            with engine.begin() as conn:
                conn.execute(text("INSERT INTO child(id, parent_id) VALUES (1, 999)"))
    finally:
        engine.dispose()


def test_alembic_upgrade_creates_required_tables(tmp_path: Path) -> None:
    db_path = tmp_path / "migrated.db"
    config = _alembic_config(db_path)
    command.upgrade(config, "head")

    engine = _make_engine(db_path)
    try:
        with engine.connect() as conn:
            tables = {
                row[0]
                for row in conn.execute(
                    text("SELECT name FROM sqlite_master WHERE type='table'")
                ).all()
            }
        assert {"users", "tickets", "assistant_approvals", "audit_logs"}.issubset(tables)
    finally:
        engine.dispose()


def test_seed_is_idempotent_and_creates_expected_rows(tmp_path: Path) -> None:
    db_path = tmp_path / "seed.db"
    config = _alembic_config(db_path)
    command.upgrade(config, "head")

    engine = _make_engine(db_path)
    SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, class_=Session)
    settings = Settings(
        _env_file=None,
        APP_ENV="development",
        ALLOW_SEED_RESET=True,
        SQLITE_PATH=str(db_path),
    )

    try:
        with SessionLocal() as db:
            first = seed_demo_data(db, settings)
        with SessionLocal() as db:
            second = seed_demo_data(db, settings)

        assert first == {"users": len(SEED_USERS), "tickets": len(SEED_TICKETS)}
        assert second == {"users": len(SEED_USERS), "tickets": len(SEED_TICKETS)}

        with SessionLocal() as db:
            users = db.query(User).all()
            tickets = db.query(Ticket).all()
            emails = {u.email for u in users}
            ticket_codes = {t.ticket_code for t in tickets}

        assert len(users) == 3
        assert len(tickets) == 8
        assert {"alice@company.com", "bob@company.com", "admin@company.com"} == emails
        assert {f"TKT-{n}" for n in range(101, 109)} == ticket_codes
    finally:
        engine.dispose()


def test_seed_reset_guard_blocks_production_and_requires_flag(tmp_path: Path) -> None:
    db_path = tmp_path / "guard.db"
    config = _alembic_config(db_path)
    command.upgrade(config, "head")
    engine = _make_engine(db_path)
    SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, class_=Session)

    try:
        prod_settings = Settings(
            _env_file=None,
            APP_ENV="production",
            ALLOW_SEED_RESET=True,
            SQLITE_PATH=str(db_path),
        )
        no_flag_settings = Settings(
            _env_file=None,
            APP_ENV="development",
            ALLOW_SEED_RESET=False,
            SQLITE_PATH=str(db_path),
        )
        with SessionLocal() as db:
            with pytest.raises(RuntimeError):
                reset_demo_data(db, prod_settings)
            with pytest.raises(RuntimeError):
                reset_demo_data(db, no_flag_settings)
    finally:
        engine.dispose()


def test_seed_reset_recreates_rows_when_allowed(tmp_path: Path) -> None:
    db_path = tmp_path / "reset.db"
    config = _alembic_config(db_path)
    command.upgrade(config, "head")
    engine = _make_engine(db_path)
    SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, class_=Session)
    settings = Settings(
        _env_file=None,
        APP_ENV="development",
        ALLOW_SEED_RESET=True,
        SQLITE_PATH=str(db_path),
    )

    try:
        with SessionLocal() as db:
            seed_demo_data(db, settings)
            # mutate to prove reset actually recreates
            ticket = db.query(Ticket).filter(Ticket.ticket_code == "TKT-101").one()
            ticket.title = "mutated"
            db.commit()

        with SessionLocal() as db:
            counts = reset_demo_data(db, settings)
        assert counts == {"users": 3, "tickets": 8}

        with SessionLocal() as db:
            ticket = db.query(Ticket).filter(Ticket.ticket_code == "TKT-101").one()
            assert ticket.title == "Remote VPN access for Q4 client travel"
    finally:
        engine.dispose()


def test_seed_main_reset_flag_dispatch(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # Avoid touching real DB; just verify CLI wiring calls reset path.
    called: dict[str, object] = {}

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    def fake_reset_demo_data(db, settings=None):
        called["reset"] = True
        return {"users": 3, "tickets": 8}

    def fake_seed_demo_data(db, settings=None):
        called["seed"] = True
        return {"users": 3, "tickets": 8}

    monkeypatch.setattr(seed_module, "SessionLocal", lambda: FakeSession())
    monkeypatch.setattr(seed_module, "_ensure_sqlite_ready", lambda: None)
    monkeypatch.setattr(seed_module, "check_database_connection", lambda db: True)
    monkeypatch.setattr(seed_module, "reset_demo_data", fake_reset_demo_data)
    monkeypatch.setattr(seed_module, "seed_demo_data", fake_seed_demo_data)

    exit_code = seed_module.main(["--reset"])
    assert exit_code == 0
    assert called == {"reset": True}
