"""Phase 19 Evaluation 10: Amendment Awareness, Original vs Superseded & Cache Invalidation."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from tests.copilot.conftest import make_pdf_bytes, make_test_app, wait_for_job


def test_corrigendum_amendment_overrides_base_value_and_preserves_original_history(tmp_path: Path) -> None:
    app, _ = make_test_app(tmp_path, db_name="amend.db")
    with TestClient(app) as client:
        t = client.post("/api/v1/tenders", json={"title": "Amendment Test Pack"}).json()
        tid, ws = t["id"], t["workspace_id"]
        base_pdf = make_pdf_bytes([
            "1.1 Raw Water Pump P-101: Quantity 2 units. Rated Flow 180 m3/h, Differential Head 60 m, Efficiency 78%, Motor Power 37 kW."
        ])
        client.post(f"/api/v1/tenders/{tid}/documents/batch", files=[("files", ("base_spec.pdf", base_pdf, "application/pdf"))])
        j1 = client.post(f"/api/v1/tenders/{tid}/jobs", json={"profile": "balanced", "trigger_type": "initial", "external_data_authorized": False}).json()
        wait_for_job(client, tid, j1["id"])

        corr_pdf = make_pdf_bytes([
            "CORRIGENDUM NO. 1",
            "1.1 For Raw Water Pump P-101: Differential Head is revised from 60 m to 75 m due to pipeline extension.",
        ])
        client.post(
            f"/api/v1/tenders/{tid}/documents/batch",
            data={"role": "corrigendum"},
            files=[("files", ("corrigendum_1.pdf", corr_pdf, "application/pdf"))],
        )
        inc = client.post(f"/api/v1/tenders/{tid}/hypercore/incremental-run", json={"profile": "balanced", "external_data_authorized": False})
        assert inc.status_code == 200

        conv_id = client.post("/api/v1/copilot/conversations", json={"workspace_id": ws, "tender_id": tid}).json()["id"]
        pumps = client.get(f"/api/v1/tenders/{tid}/pumps").json()["items"]
        p101 = next(p for p in pumps if "101" in p["primary_tag"])

        # Mandatory Scenario: "Why was the pump head changed?"
        r_chg = client.post(
            f"/api/v1/copilot/conversations/{conv_id}/messages",
            json={
                "question": "Why was the pump head changed?",
                "page_context": {"route": f"/tenders/{tid}/revisions", "page_type": "revisions", "tender_id": tid, "workspace_id": ws, "selected_pump_id": p101["id"]},
            },
        )
        assert r_chg.status_code == 200
        ans_chg = r_chg.json()["envelope"]["answer_text"]
        assert "75" in ans_chg
        assert "60" in ans_chg

        # Mandatory Scenario follow-up: "What is the original value?"
        r_orig = client.post(
            f"/api/v1/copilot/conversations/{conv_id}/messages",
            json={
                "question": "What is the original value?",
                "page_context": {"route": f"/tenders/{tid}/revisions", "page_type": "revisions", "tender_id": tid, "workspace_id": ws},
            },
        )
        assert r_orig.status_code == 200
        assert "60" in r_orig.json()["envelope"]["answer_text"]
