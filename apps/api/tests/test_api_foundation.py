"""End-to-end API foundation tests: health, readiness, request IDs, errors, workspaces."""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import SecretStr

from axiom.core.config import Settings
from axiom.main import create_app


def _make_migrated_app(tmp_path: Path):
    db_path = tmp_path / "api_test.db"
    db_url = f"sqlite:///{db_path.as_posix()}"

    api_root = Path(__file__).resolve().parent.parent
    alembic_cfg = Config(str(api_root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(api_root / "migrations"))
    alembic_cfg.cmd_opts = type("CmdOpts", (), {"x": [f"db_url={db_url}"]})()
    command.upgrade(alembic_cfg, "head")

    settings = Settings(
        _env_file=None,
        database_url=db_url,
        storage_location=tmp_path / "storage",
        cache_location=tmp_path / "cache",
        export_location=tmp_path / "exports",
        openai_api_key=SecretStr("sk-super-secret-should-never-leak"),
    )
    return create_app(settings)


def test_health_ready_and_system_info(tmp_path: Path) -> None:
    app = _make_migrated_app(tmp_path)
    with TestClient(app) as client:
        health = client.get("/health", headers={"X-Request-ID": "trace-abc-1"})
        assert health.status_code == 200
        assert health.headers["X-Request-ID"] == "trace-abc-1"
        assert health.headers["X-Content-Type-Options"] == "nosniff"
        assert health.json()["status"] == "ok"

        ready = client.get("/ready")
        assert ready.status_code == 200
        assert ready.json()["status"] == "ready"
        assert ready.json()["database_ready"] is True
        assert ready.json()["storage_ready"] is True

        info = client.get("/api/v1/system/info")
        assert info.status_code == 200
        body_text = info.text
        assert "sk-super-secret-should-never-leak" not in body_text
        assert info.json()["app_name"] == "AXIOM"
        assert info.json()["workspace_count"] == 0


def test_readiness_fails_when_schema_not_migrated(tmp_path: Path) -> None:
    db_path = tmp_path / "unmigrated.db"
    settings = Settings(
        _env_file=None,
        database_url=f"sqlite:///{db_path.as_posix()}",
        storage_location=tmp_path / "storage",
        cache_location=tmp_path / "cache",
        export_location=tmp_path / "exports",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        res = client.get("/ready")
        assert res.status_code == 503
        assert res.json()["status"] == "not_ready"
        assert res.json()["database_ready"] is False


def test_workspace_and_tender_crud_with_typed_errors(tmp_path: Path) -> None:
    app = _make_migrated_app(tmp_path)
    with TestClient(app) as client:
        empty = client.get("/api/v1/workspaces")
        assert empty.status_code == 200
        assert empty.json()["total"] == 0

        created = client.post(
            "/api/v1/workspaces",
            json={
                "slug": "industrial-pumps-eu",
                "name": "Industrial Pumps EU",
                "description": "Primary sales engineering workspace",
            },
        )
        assert created.status_code == 201
        ws_id = created.json()["id"]

        duplicate = client.post(
            "/api/v1/workspaces",
            json={"slug": "industrial-pumps-eu", "name": "Duplicate"},
        )
        assert duplicate.status_code == 409
        assert duplicate.json()["error_code"] == "conflict"
        assert "request_id" in duplicate.json()

        missing = client.get("/api/v1/workspaces/non-existent-id")
        assert missing.status_code == 404
        assert missing.json()["error_code"] == "not_found"

        tender_create = client.post(
            f"/api/v1/workspaces/{ws_id}/tenders",
            json={
                "title": "Refinery Process Pump Replacement Pack",
                "tender_reference": "RFQ-2026-884",
                "client_name": "NorthSea Refining",
                "currency": "EUR",
                "processing_profile": "balanced",
            },
        )
        assert tender_create.status_code == 201
        assert tender_create.json()["workspace_id"] == ws_id

        tender_list = client.get(f"/api/v1/workspaces/{ws_id}/tenders")
        assert tender_list.status_code == 200
        assert tender_list.json()["total"] == 1
        assert tender_list.json()["items"][0]["tender_reference"] == "RFQ-2026-884"
