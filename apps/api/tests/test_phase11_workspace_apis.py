"""Phase 11 backend workspace APIs, async job stages, exports, settings, and benchmark tests."""

from __future__ import annotations

import io
import time
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook
from pydantic import SecretStr

from axiom.core.config import Settings
from axiom.main import create_app


def _make_migrated_app(tmp_path: Path):
    db_path = tmp_path / "phase11_test.db"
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
        openai_api_key=SecretStr(""),
    )
    return create_app(settings)


def _make_sample_xlsx_bytes() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Pump Schedule"
    ws.append(["Tag", "Service", "Rated Flow", "Head", "Motor Power", "Qty"])
    ws.append(["P-201A/B", "Boiler Feed Water", "120 m3/h", "85 m", "55 kW", "2"])
    ws.append(["P-209", "Existing Sump Pump", "25 m3/h", "12 m", "3 kW", "1 (Existing)"])
    ws.merge_cells("A4:F4")
    ws["A4"] = "Scope Note: Supply P-201A/B (1 duty + 1 standby). Existing P-209 remains untouched."
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_dashboard_empty_and_settings_secret_isolation(tmp_path: Path) -> None:
    app = _make_migrated_app(tmp_path)
    with TestClient(app) as client:
        dash = client.get("/api/v1/dashboard")
        assert dash.status_code == 200
        d = dash.json()
        assert d["tender_count"] == 0
        assert d["active_processing_jobs"] == 0
        assert d["mean_fragment_accounting_coverage"] is None

        s_get = client.get("/api/v1/settings")
        assert s_get.status_code == 200
        assert s_get.json()["openai_api_key_configured"] is False

        s_put = client.put(
            "/api/v1/settings",
            json={
                "ai_provider": "rules_only",
                "worker_concurrency": 2,
                "privacy_mode": "local_strict",
                "openai_api_key": "sk-secret-key-do-not-leak",
                "theme_preference": "light",
                "export_default_format": "pdf",
            },
        )
        assert s_put.status_code == 200
        assert "sk-secret-key-do-not-leak" not in s_put.text
        updated = s_put.json()
        assert updated["openai_api_key_configured"] is True
        assert updated["worker_concurrency"] == 2
        assert updated["theme_preference"] == "light"
        assert updated["export_default_format"] == "pdf"

        ollama = client.post(
            "/api/v1/settings/test-ollama",
            json={"endpoint": "http://127.0.0.1:59999"},
        )
        assert ollama.status_code == 200
        assert ollama.json()["reachable"] is False


def test_async_processing_content_spreadsheet_pumps_graph_and_exports(tmp_path: Path) -> None:
    app = _make_migrated_app(tmp_path)
    with TestClient(app) as client:
        ws = client.post(
            "/api/v1/workspaces",
            json={"slug": "pump-sales", "name": "Pump Sales Engineering"},
        ).json()
        pack = client.post(
            "/api/v1/tenders",
            json={
                "workspace_id": ws["id"],
                "title": "Refinery Cooling & Boiler Feed Package",
                "tender_reference": "REF-2026-11",
                "client_name": "Industrial Refinery Corp",
                "processing_profile": "balanced",
            },
        ).json()
        tender_id = pack["id"]

        spec_text = (
            "Section 3.1 Process Pumps:\n\n"
            "Supply 2 new centrifugal pumps Tag P-201A/B (1 duty + 1 standby) for Boiler Feed Water service. "
            "Rated flow 120 m3/h, differential head 85 m, fluid density 1000 kg/m3, motor power 55 kW, "
            "pump efficiency 80%, voltage 400 V / 50 Hz. Comply with API 610.\n\n"
            "Section 9.1 Bidder Qualification:\n\n"
            "Bidder shall have completed three projects of USD 500,000 OR two projects of USD 900,000. "
            "Performance bank guarantee of 10% due within 14 days of LOA."
        ).encode("utf-8")
        xlsx_bytes = _make_sample_xlsx_bytes()

        up_spec = client.post(
            f"/api/v1/tenders/{tender_id}/documents",
            files={"file": ("pump_spec.txt", spec_text, "text/plain")},
            data={"document_role": "technical_spec"},
        )
        assert up_spec.status_code == 201
        doc_spec = up_spec.json()

        up_boq = client.post(
            f"/api/v1/tenders/{tender_id}/documents",
            files={
                "file": (
                    "schedule.xlsx",
                    xlsx_bytes,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
            data={"document_role": "boq_schedule"},
        )
        assert up_boq.status_code == 201
        doc_boq = up_boq.json()

        # Upload and delete a sacrificial file
        up_tmp = client.post(
            f"/api/v1/tenders/{tender_id}/documents",
            files={"file": ("extra_note.txt", b"Temporary scratch attachment note.", "text/plain")},
        ).json()
        del_res = client.delete(f"/api/v1/tenders/{tender_id}/documents/{up_tmp['id']}")
        assert del_res.status_code == 200
        assert del_res.json()["deleted"] is True

        # Stream content & spreadsheet structure
        content_res = client.get(f"/api/v1/tenders/{tender_id}/documents/{doc_spec['id']}/content")
        assert content_res.status_code == 200
        assert content_res.headers["X-Content-Type-Options"] == "nosniff"
        assert b"Tag P-201A/B" in content_res.content

        sheet_res = client.get(f"/api/v1/tenders/{tender_id}/documents/{doc_boq['id']}/spreadsheet")
        assert sheet_res.status_code == 200
        sheets = sheet_res.json()["sheets"]
        assert sheets[0]["sheet_name"] == "Pump Schedule"
        assert "P-201A/B" in sheets[0]["rows"][1][0]
        assert "A4:F4" in sheets[0]["merged_ranges"]

        # Launch real async background job
        job_resp = client.post(
            f"/api/v1/tenders/{tender_id}/jobs",
            json={"profile": "balanced", "execution_mode": "run_async"},
        )
        assert job_resp.status_code == 202
        job_id = job_resp.json()["id"]

        final_job = None
        for _ in range(80):
            poll = client.get(f"/api/v1/tenders/{tender_id}/jobs/{job_id}")
            assert poll.status_code == 200
            final_job = poll.json()
            if final_job["status"] in {"completed", "completed_with_warnings", "failed", "cancelled"}:
                break
            time.sleep(0.1)
        assert final_job is not None
        assert final_job["status"] in {"completed", "completed_with_warnings"}, (
            f"status={final_job.get('status')} stage={final_job.get('current_stage')} "
            f"err={final_job.get('error_code')} msg={final_job.get('error_message')}"
        )
        assert final_job["progress_pct"] == 100.0

        jobs_list = client.get(f"/api/v1/tenders/{tender_id}/jobs")
        assert jobs_list.status_code == 200
        assert jobs_list.json()["total"] >= 1

        events_res = client.get(f"/api/v1/tenders/{tender_id}/jobs/{job_id}/events?page_size=100")
        assert events_res.status_code == 200
        stages = {ev["stage"] for ev in events_res.json()["items"]}
        assert {"ingestion", "ocr_and_parsing", "pump_discovery", "output_compilation"} <= stages

        # SSE stream terminates cleanly on terminal job
        sse_res = client.get(f"/api/v1/tenders/{tender_id}/jobs/{job_id}/events/stream")
        assert sse_res.status_code == 200
        assert "event: job_status" in sse_res.text

        # Overview + Dashboard live aggregation
        overview = client.get(f"/api/v1/tenders/{tender_id}/overview")
        assert overview.status_code == 200
        ov = overview.json()
        assert ov["requested_pump_entities_count"] >= 1
        assert ov["total_requested_quantity"] >= 2

        dash = client.get(f"/api/v1/dashboard?workspace_id={ws['id']}")
        assert dash.status_code == 200
        assert dash.json()["tender_count"] == 1
        assert dash.json()["completed_analyses"] >= 1
        assert dash.json()["requested_pumps_count"] >= 1

        # Pump detail page API
        pumps = client.get(f"/api/v1/tenders/{tender_id}/pumps").json()["items"]
        target_pump = next(p for p in pumps if "P-201" in p["primary_tag"])
        p_detail = client.get(f"/api/v1/tenders/{tender_id}/pumps/{target_pump['id']}")
        assert p_detail.status_code == 200
        pd_json = p_detail.json()
        assert pd_json["pump"]["primary_tag"] == target_pump["primary_tag"]
        assert len(pd_json["requirements"]) >= 1
        assert len(pd_json["grouped_requirements"]["hydraulic"]) >= 1

        # Graph summary & labeled neighborhood
        g_sum = client.get(f"/api/v1/tenders/{tender_id}/graph/summary")
        assert g_sum.status_code == 200
        assert g_sum.json()["total_nodes"] >= 2
        hood = client.get(
            f"/api/v1/tenders/{tender_id}/graph/neighborhood?node_id={target_pump['id']}&depth=1"
        )
        assert hood.status_code == 200
        assert any(n["label"] is not None for n in hood.json()["nodes"])

        # Zero-Loss residuals include supporting requirements + fragment review updates disposition
        zl_res = client.get(f"/api/v1/tenders/{tender_id}/zero-loss/residuals?page_size=25")
        assert zl_res.status_code == 200
        res_items = zl_res.json()["items"]
        assert len(res_items) >= 1
        first_frag = res_items[0]
        rev_post = client.post(
            f"/api/v1/tenders/{tender_id}/reviews",
            json={
                "target_type": "fragment",
                "target_id": first_frag["fragment_id"],
                "decision": "approve",
                "rationale": "Sales engineer verified fragment accounting.",
                "override_payload": {"new_disposition": "supporting_evidence"},
            },
        )
        assert rev_post.status_code == 201

        # Styled Excel, Executive PDF, and Clarifications export
        xlsx_dl = client.get(f"/api/v1/tenders/{tender_id}/exports/excel")
        assert xlsx_dl.status_code == 200
        wb = load_workbook(io.BytesIO(xlsx_dl.content))
        assert "Executive Summary" in wb.sheetnames
        assert "Pump Overview" in wb.sheetnames
        assert "Technical Requirements" in wb.sheetnames

        pdf_dl = client.get(f"/api/v1/tenders/{tender_id}/exports/pdf")
        assert pdf_dl.status_code == 200
        assert pdf_dl.content.startswith(b"%PDF-")

        clr_dl = client.get(f"/api/v1/tenders/{tender_id}/clarifications/export?format=csv")
        assert clr_dl.status_code == 200
        assert "Clarification ID" in clr_dl.text

        # Retry job endpoint spawns fresh run cleanly
        retry_res = client.post(f"/api/v1/tenders/{tender_id}/jobs/{job_id}/retry")
        assert retry_res.status_code == 202
        retry_id = retry_res.json()["id"]
        for _ in range(80):
            st = client.get(f"/api/v1/tenders/{tender_id}/jobs/{retry_id}").json()["status"]
            if st in {"completed", "completed_with_warnings", "failed"}:
                break
            time.sleep(0.1)


def test_synthetic_benchmark_harness_persists_measured_metrics(tmp_path: Path) -> None:
    app = _make_migrated_app(tmp_path)
    with TestClient(app) as client:
        ws = client.post(
            "/api/v1/workspaces",
            json={"slug": "bench-ws", "name": "Benchmark Workspace"},
        ).json()
        run_res = client.post(
            "/api/v1/benchmarks/run",
            json={
                "workspace_id": ws["id"],
                "fixture_name": "pump_pack_core_v1",
                "profiles": ["fast", "balanced"],
            },
        )
        assert run_res.status_code == 200
        runs = run_res.json()
        assert len(runs) == 2
        assert runs[0]["metrics_json"]["is_synthetic"] is True
        assert runs[0]["duration_ms"] >= 0.0

        listed = client.get(f"/api/v1/benchmarks?workspace_id={ws['id']}")
        assert listed.status_code == 200
        assert listed.json()["total"] == 2
        assert len(listed.json()["available_fixtures"]) >= 1
