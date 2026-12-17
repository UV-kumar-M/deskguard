"""Alembic environment configuration."""

from __future__ import annotations

from logging.config import fileConfig
from pathlib import Path

from sqlalchemy import engine_from_config, pool
from sqlalchemy.engine.url import make_url

from alembic import context
from app.core.config import get_settings
from app.db.models import Base

config = context.config

if config.config_file_name is not None:
    # Keep loggers created by the host application (e.g. Uvicorn) enabled.
    # The default disable_existing_loggers=True silences Uvicorn's startup
    # messages during FastAPI lifespan migrations, making a successful boot
    # look like a hang.
    fileConfig(config.config_file_name, disable_existing_loggers=False)

def _ensure_sqlite_parent_dir(database_url: str) -> None:
    """Create parent directory for file-backed SQLite URLs (skip :memory:)."""
    url = make_url(database_url)
    if not url.drivername.startswith("sqlite"):
        return
    database = url.database
    if not database or database == ":memory:":
        return
    db_path = Path(database)
    parent = db_path.parent
    if str(parent) and str(parent) != ".":
        parent.mkdir(parents=True, exist_ok=True)


# Prefer an explicit non-default URL (used by tests/CI); otherwise use app settings.
configured_url = config.get_main_option("sqlalchemy.url")
default_ini_url = "sqlite:///./data/deskguard.db"
if not configured_url or configured_url == default_ini_url:
    config.set_main_option("sqlalchemy.url", get_settings().database_url)

resolved_url = config.get_main_option("sqlalchemy.url")
if resolved_url:
    _ensure_sqlite_parent_dir(resolved_url)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=True,
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
