"""Tests verifying Alembic migrations, all 16 schema tables, and SQLite WAL mode."""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text

from axiom.core.config import Settings
from axiom.persistence.database import check_database_readiness, create_db_engine

EXPECTED_TABLES = {
    "users",
    "workspaces",
    "tender_packs",
    "documents",
    "processing_jobs",
    "document_fragments",
    "pump_entities",
    "requirements",
    "evidence_references",
    "requirement_revisions",
    "relationships",
    "validation_findings",
    "ledger_entries",
    "processing_events",
    "benchmark_runs",
    "human_review_decisions",
}


def test_alembic_upgrade_downgrade_and_wal_mode(tmp_path: Path) -> None:
    db_path = tmp_path / "axiom_migration_test.db"
    db_url = f"sqlite:///{db_path.as_posix()}"

    api_root = Path(__file__).resolve().parent.parent
    alembic_cfg = Config(str(api_root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(api_root / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)
    alembic_cfg.cmd_opts = type("CmdOpts", (), {"x": [f"db_url={db_url}"]})()

    command.upgrade(alembic_cfg, "head")

    settings = Settings(
        _env_file=None,
        database_url=db_url,
        storage_location=tmp_path / "storage",
        cache_location=tmp_path / "cache",
        export_location=tmp_path / "exports",
    )
    engine = create_db_engine(settings)
    try:
        with engine.connect() as conn:
            journal_mode = conn.execute(text("PRAGMA journal_mode;")).scalar()
            fk_enabled = conn.execute(text("PRAGMA foreign_keys;")).scalar()
            tables = set(inspect(conn).get_table_names())

        assert str(journal_mode).lower() == "wal"
        assert fk_enabled == 1
        assert EXPECTED_TABLES.issubset(tables)

        ready, missing = check_database_readiness(engine, tuple(sorted(EXPECTED_TABLES)))
        assert ready is True
        assert missing == []
    finally:
        engine.dispose()

    command.downgrade(alembic_cfg, "base")

    engine_after = create_db_engine(settings)
    try:
        ready_after, missing_after = check_database_readiness(engine_after)
        assert ready_after is False
        assert set(missing_after) == {"workspaces", "tender_packs", "documents"}
    finally:
        engine_after.dispose()
