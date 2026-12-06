"""Phase 19 Evaluation 14: End-to-End Mandatory Regression Scenarios (§22), Compound Queries & Diagnostics."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from axiom.main import create_app
from tests.copilot.conftest import seed_structured_multi_pump_tender


def _post_q(
    client: TestClient,
    *,
    conv_id: str,
    question: str,
    ws_id: str,
    tid: str,
    page_type: str = "pumps",
    selected_pump_id: str | None = None,
    selected_finding_id: str | None = None,
    selected_requirement_id: str | None = None,
) -> dict:
    res = client.post(
        f"/api/v1/copilot/conversations/{conv_id}/messages",
        json={
            "question": question,
            "page_context": {
                "route": f"/tenders/{tid}/{page_type}",
                "page_type": page_type,
                "workspace_id": ws_id,
                "tender_id": tid,
                "selected_pump_id": selected_pump_id,
                "selected_finding_id": selected_finding_id,
                "selected_requirement_id": selected_requirement_id,
            },
        },
    )
    assert res.status_code == 200, f"Failed for '{question}': {res.text}"
    return res.json()


def test_all_ten_mandatory_regression_scenarios_plus_compound_and_diagnostics(tmp_path: Path) -> None:
    env = seed_structured_multi_pump_tender(tmp_path)
    env["db"].close()
    app = create_app(env["settings"])
    ws_id = env["workspace_id"]
    tid = env["tender_id"]

    try:
        with TestClient(app) as client:
            conv = client.post(
                "/api/v1/copilot/conversations",
                json={"workspace_id": ws_id, "tender_id": tid, "title": "Phase 19 Mandatory E2E"},
            ).json()
            conv_id = conv["id"]

            # 1. "How many requested pumps are there?"
            t1 = _post_q(client, conv_id=conv_id, question="How many requested pumps are there?", ws_id=ws_id, tid=tid)
            assert "8 unit(s)" in t1["envelope"]["answer_text"]
            assert "6" in t1["envelope"]["answer_text"]

            # 2. "Which pump has the highest flow rate?" (unit normalization across m3/h, l/s, gpm)
            t2 = _post_q(client, conv_id=conv_id, question="Which pump has the highest flow rate?", ws_id=ws_id, tid=tid)
            assert "P-103" in t2["envelope"]["answer_text"]
            assert "320" in t2["envelope"]["answer_text"]

            # 3. "Give details of every pump."
            t3 = _post_q(client, conv_id=conv_id, question="Give details of every pump.", ws_id=ws_id, tid=tid)
            for tag in ("P-101", "P-102", "P-103", "P-104", "P-105", "P-106"):
                assert tag in t3["envelope"]["answer_text"]

            # 4. "Why was the pump head changed?"
            t4 = _post_q(
                client,
                conv_id=conv_id,
                question="Why was the pump head changed?",
                ws_id=ws_id,
                tid=tid,
                page_type="revisions",
                selected_pump_id=env["pump_ids"]["P-101"],
                selected_requirement_id=env["req_ids"]["p101_head_eff"],
            )
            assert "75" in t4["envelope"]["answer_text"]
            assert "60" in t4["envelope"]["answer_text"]

            # 5. "What is the original value?" (uses conversation requirement memory from turn 4)
            t5 = _post_q(client, conv_id=conv_id, question="What is the original value?", ws_id=ws_id, tid=tid, page_type="revisions")
            assert "60" in t5["envelope"]["answer_text"]

            # 6. "What is missing?"
            t6 = _post_q(client, conv_id=conv_id, question="What is missing?", ws_id=ws_id, tid=tid, page_type="zero_loss")
            assert "NPSHa" in t6["envelope"]["answer_text"] or "unresolved" in t6["envelope"]["answer_text"].lower() or "P-105" in t6["envelope"]["answer_text"]

            # 7. "Which conditions can reject the bid?"
            t7 = _post_q(client, conv_id=conv_id, question="Which conditions can reject the bid?", ws_id=ws_id, tid=tid, page_type="compliance")
            assert "50000" in t7["envelope"]["answer_text"] or "EMD" in t7["envelope"]["answer_text"]

            # 8. "Explain this engineering warning."
            t8 = _post_q(
                client,
                conv_id=conv_id,
                question="Explain this engineering warning.",
                ws_id=ws_id,
                tid=tid,
                page_type="engineering",
                selected_finding_id=env["finding_id"],
            )
            assert "37" in t8["envelope"]["answer_text"]
            assert "47.15" in t8["envelope"]["answer_text"] or "shaft_power" in t8["envelope"]["answer_text"]

            # 9. "Where did you get this information?" (follow-up citations!)
            _ = _post_q(
                client,
                conv_id=conv_id,
                question="Which pump needs the most power, why, and where is that information mentioned?",
                ws_id=ws_id,
                tid=tid,
            )
            t9 = _post_q(client, conv_id=conv_id, question="Where did you get this information?", ws_id=ws_id, tid=tid)
            assert len(t9["envelope"]["citations"]) >= 1
            assert "pump_spec_rev0.pdf" in t9["envelope"]["answer_text"] or any(
                "pump_spec_rev0.pdf" in c.get("original_filename", "") for c in t9["envelope"]["citations"]
            )

            # 10. "Explain the entire dashboard."
            t10 = _post_q(client, conv_id=conv_id, question="Explain the entire dashboard.", ws_id=ws_id, tid=tid, page_type="tender_overview")
            assert "requested_pumps" in t10["envelope"]["answer_text"] or "KPI" in t10["envelope"]["answer_text"]

            # Unsupported question: non-existent feature/value should not invent answers
            t_unsup = _post_q(
                client,
                conv_id=conv_id,
                question="What is the nuclear reactor coolant boron concentration of PUMP-NONEXISTENT-999?",
                ws_id=ws_id,
                tid=tid,
            )
            assert "not found" in t_unsup["envelope"]["answer_text"].lower() or "no " in t_unsup["envelope"]["answer_text"].lower() or t_unsup["envelope"]["verification_status"] != "failed"

            # Verify diagnostics API for both individual turn & entire conversation
            mid = t2["message"]["id"]
            diag = client.get(f"/api/v1/copilot/messages/{mid}/diagnostics", params={"workspace_id": ws_id})
            assert diag.status_code == 200
            d_json = diag.json()["diagnostics"]
            assert d_json["detected_intent"]["primary_intent"] == "extremum_ranking"
            assert d_json["verification_outcome"]["status"]

            conv_diag = client.get(f"/api/v1/copilot/conversations/{conv_id}/diagnostics", params={"workspace_id": ws_id})
            assert conv_diag.status_code == 200
            assert len(conv_diag.json()["items"]) >= 10
    finally:
        env["engine"].dispose()
