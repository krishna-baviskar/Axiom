"""Database engine, session management, and readiness checks (SQLite WAL + PostgreSQL)."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from axiom.core.config import Settings, get_settings


class Base(DeclarativeBase):
    """Declarative base for all migration-managed AXIOM ORM models."""


def _configure_sqlite_pragmas(dbapi_connection: Any, _connection_record: Any) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL;")
    cursor.execute("PRAGMA synchronous=NORMAL;")
    cursor.execute("PRAGMA foreign_keys=ON;")
    cursor.execute("PRAGMA busy_timeout=10000;")
    cursor.close()


def create_db_engine(settings: Settings | None = None) -> Engine:
    """Create a configured SQLAlchemy engine for SQLite WAL or PostgreSQL."""
    cfg = settings or get_settings()
    cfg.ensure_runtime_directories()
    is_sqlite = cfg.database_url.startswith("sqlite")
    connect_args: dict[str, Any] = {"check_same_thread": False, "timeout": 30} if is_sqlite else {}
    engine = create_engine(
        cfg.database_url,
        connect_args=connect_args,
        pool_pre_ping=True,
        future=True,
    )
    if is_sqlite:
        event.listen(engine, "connect", _configure_sqlite_pragmas)
    return engine


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create a session factory bound to an initialized engine."""
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def check_database_readiness(
    engine: Engine,
    required_tables: tuple[str, ...] = ("workspaces", "tender_packs", "documents"),
) -> tuple[bool, list[str]]:
    """Verify live DB connectivity and confirm core migrated tables exist."""
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
        existing = set(inspect(conn).get_table_names())
    missing = [table for table in required_tables if table not in existing]
    return (len(missing) == 0, missing)


def check_storage_writable(storage_dir: Path) -> bool:
    """Verify configured externalized storage directory exists and is writable."""
    storage_dir.mkdir(parents=True, exist_ok=True)
    probe = storage_dir / ".axiom_write_probe"
    probe.write_text("ok", encoding="utf-8")
    probe.unlink(missing_ok=True)
    return True


def iter_session(session_factory: sessionmaker[Session]) -> Generator[Session, None, None]:
    """Yield a transactional SQLAlchemy session with guaranteed cleanup."""
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
