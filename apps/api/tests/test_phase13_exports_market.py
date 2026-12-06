"""Phase 13 Structured Exports, Schema Validation, Formula Safety & Market Intelligence Tests."""

from __future__ import annotations

import io
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook
from pydantic import SecretStr
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from axiom.core.config import Settings
from axiom.exports import (
    EXPORT_SCHEMA_VERSION,
    REQUIRED_EXCEL_WORKSHEETS,
    build_structured_json_export_dict,
    build_tender_excel_bytes,
    build_tender_pdf_bytes,
    build_tender_printable_html,
    safe_excel_cell,
    validate_excel_workbook_bytes,
    validate_json_export_payload,
    validate_report_outputs,
)
from axiom.main import create_app
from axiom.persistence.models import (
    Document,
    DocumentFragment,
    EvidenceReference,
    HumanReviewDecision,
    PumpEntity,
    Requirement,
    RequirementRevision,
    TenderPack,
    Workspace,
)


def _upgrade_db(db_url: str) -> None:
    api_root = Path(__file__).resolve().parent.parent
    alembic_cfg = Config(str(api_root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(api_root / "migrations"))
    alembic_cfg.cmd_opts = type("CmdOpts", (), {"x": [f"db_url={db_url}"]})()
    command.upgrade(alembic_cfg, "head")


def _make_app(
    tmp_path: Path,
    *,
    db_name: str = "phase13.db",
    deployment_mode: str = "local",
    auth_mode: str = "disabled",
):
    db_path = tmp_path / db_name
    db_url = f"sqlite:///{db_path.as_posix()}"
    _upgrade_db(db_url)
    settings = Settings(
        _env_file=None,
        deployment_mode=deployment_mode,  # type: ignore[arg-type]
        bind_host="127.0.0.1",
        auth_mode=auth_mode,  # type: ignore[arg-type]
        auth_token_secret=SecretStr("phase13-session-secret-key-2026"),
        credential_encryption_key=SecretStr("phase13-fernet-cred-secret-2026"),
        database_url=db_url,
        storage_location=tmp_path / "storage",
        cache_location=tmp_path / "cache",
        export_location=tmp_path / "exports",
        openai_api_key=SecretStr(""),
    )
    return create_app(settings), settings, db_url


def _make_sample_tender_xlsx_bytes() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Pump Schedule"
    ws.append(["Tag", "Service", "Rated Flow", "Head", "Material", "Standard", "Qty"])
    ws.append(["P-101A/B", "Boiler Feed Water", "120 m3/h", "85 m", "SS 316L", "API 610", "2"])
    ws.append(["P-901", "Existing Sump Pump", "30 m3/h", "15 m", "Cast Iron", "ISO 5199", "1 (Existing)"])
    ws.merge_cells("A4:G4")
    ws["A4"] = (
        "Mandatory scope: Supply 2 centrifugal pumps P-101A/B at 120 m3/h, 85 m head per API 610, SS 316L casing. "
        "Commercial: Bid Security EMD 2% and Performance Guarantee PBG 10% required. Existing P-901 remains outside supply."
    )
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_phase13_json_export_schema_13_tables_and_fact_calc_separation(tmp_path: Path) -> None:
    app, _settings, _db_url = _make_app(tmp_path, db_name="p13_json.db")
    with TestClient(app) as client:
        schema_res = client.get("/api/v1/exports/schema")
        assert schema_res.status_code == 200
        schema_body = schema_res.json()
        assert schema_body["schema_version"] == EXPORT_SCHEMA_VERSION
        assert "$schema" in schema_body
        catalog = schema_body["database_ready_table_catalog"]
        expected_tables = {
            "tenders",
            "pump_types",
            "pump_applications",
            "requested_quantities",
            "technical_parameters",
            "measurement_dimensions",
            "normalized_values",
            "operating_conditions",
            "materials",
            "standards",
            "commercial_conditions",
            "evidence",
            "revisions",
        }
        assert set(catalog.keys()) == expected_tables
        assert set(schema_body["required_excel_worksheets"]) == set(REQUIRED_EXCEL_WORKSHEETS)

        create_res = client.post(
            "/api/v1/tenders",
            json={"title": "Phase 13 Chemical Plant Pump Tender", "client_name": "Acme Chem", "processing_profile": "balanced"},
        )
        assert create_res.status_code == 201
        tender_id = create_res.json()["id"]

        up_res = client.post(
            f"/api/v1/tenders/{tender_id}/documents",
            files={
                "file": (
                    "chem_schedule.xlsx",
                    _make_sample_tender_xlsx_bytes(),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
            data={"document_role": "datasheet"},
        )
        assert up_res.status_code == 201

        run_res = client.post(
            f"/api/v1/tenders/{tender_id}/jobs",
            json={"profile": "balanced", "execution_mode": "run_async"},
        )
        assert run_res.status_code == 202
        job_id = run_res.json()["id"]
        final_job = None
        for _ in range(80):
            poll = client.get(f"/api/v1/tenders/{tender_id}/jobs/{job_id}")
            assert poll.status_code == 200
            final_job = poll.json()
            if final_job["status"] in {"completed", "completed_with_warnings", "failed", "cancelled"}:
                break
            time.sleep(0.1)
        assert final_job is not None
        assert final_job["status"] in {"completed", "completed_with_warnings"}

        tech_list = client.get(f"/api/v1/tenders/{tender_id}/requirements?page_size=200").json()["items"]
        if tech_list:
            rev_post = client.post(
                f"/api/v1/tenders/{tender_id}/reviews",
                json={
                    "target_type": "requirement",
                    "target_id": tech_list[0]["id"],
                    "decision": "approve",
                    "rationale": "Verified datasheet requirement against client schedule.",
                },
            )
            assert rev_post.status_code == 201

        json_res = client.get(f"/api/v1/tenders/{tender_id}/exports/json")
        assert json_res.status_code == 200
        payload = json_res.json()

        for section in (
            "schema_version",
            "schema_id",
            "tender_metadata",
            "document_manifest",
            "requested_pump_entities",
            "effective_technical_requirements",
            "superseded_and_historical_requirements",
            "commercial_conditions",
            "source_evidence",
            "amendment_history",
            "conflicts",
            "engineering_findings",
            "derived_calculations",
            "hypothetical_scenarios",
            "fact_vs_calculation_partition",
            "missing_information",
            "unresolved_references",
            "coverage_audit",
            "processing_metrics",
            "human_review_decisions",
            "clarification_questions",
            "database_ready_tables",
            "market_projection_snapshot",
        ):
            assert section in payload, f"Missing Phase 13 JSON section: {section}"

        assert payload["schema_version"] == EXPORT_SCHEMA_VERSION
        assert payload["fact_vs_calculation_partition"]["separation_verified"] is True

        eff_ids = {r["id"] for r in payload["effective_technical_requirements"]}
        val_check = validate_json_export_payload(payload, expected_effective_tech_ids=eff_ids)
        assert val_check.valid, val_check.errors

        db_tables = payload["database_ready_tables"]
        assert set(db_tables.keys()) == expected_tables
        assert len(db_tables["tenders"]) == 1
        assert db_tables["tenders"][0]["tender_id"] == tender_id
        for nv in db_tables["normalized_values"]:
            assert nv["normalization_preserved_source"] is True

        dl_json = client.get(f"/api/v1/tenders/{tender_id}/exports/json/download")
        assert dl_json.status_code == 200
        assert json.loads(dl_json.content)["schema_version"] == EXPORT_SCHEMA_VERSION

        artifacts = client.get(f"/api/v1/tenders/{tender_id}/exports").json()["items"]
        assert any(a["format"] == "json" for a in artifacts)


def test_phase13_excel_10_sheets_autofilter_freeze_and_formula_defense(tmp_path: Path) -> None:
    app, _settings, db_url = _make_app(tmp_path, db_name="p13_xlsx.db")
    with TestClient(app) as client:
        ws_resp = client.post(
            "/api/v1/workspaces",
            json={"slug": "p13-xlsx-ws", "name": "Phase 13 Formula Safety WS"},
        )
        assert ws_resp.status_code == 201
        ws_id = ws_resp.json()["id"]

        engine = create_engine(db_url)
        SessionLocal = sessionmaker(bind=engine)
        with SessionLocal() as db:
            pack = TenderPack(
                workspace_id=ws_id,
                title="=CMD|' /C calc'!A0 Injection Tender",
                client_name="+1+1 Evil Client",
                processing_profile="balanced",
                status="extracted",
            )
            db.add(pack)
            db.flush()

            doc = Document(
                workspace_id=ws_id,
                tender_pack_id=pack.id,
                original_filename="=HYPERLINK(\"http://bad\")spec.pdf",
                sanitized_filename="spec.pdf",
                mime_type="application/pdf",
                detected_type="pdf",
                document_role="technical_spec",
                byte_size=128,
                sha256="a" * 64,
                storage_key=f"{ws_id}/{pack.id}/spec.pdf",
                status="parsed",
            )
            db.add(doc)
            db.flush()

            frag = DocumentFragment(
                workspace_id=ws_id,
                tender_pack_id=pack.id,
                document_id=doc.id,
                fragment_type="paragraph",
                page_number=2,
                clause_ref="Clause 4.2",
                raw_text="  -2+3 Rated flow 100 m3/h and head 60 m with <script>alert(1)</script>.",
                normalized_text="Rated flow 100 m3/h and head 60 m",
                sha256="b" * 64,
                disposition="technical_requirement",
            )
            db.add(frag)
            db.flush()

            pump = PumpEntity(
                workspace_id=ws_id,
                tender_pack_id=pack.id,
                primary_tag="@P-101A/B",
                service_name="Process Transfer",
                pump_type="Centrifugal Process Pump",
                quantity_requested=2,
                lifecycle_class="new_equipment",
                lifecycle_rationale="New supply item.",
                completeness_status="partial",
                attributes_summary_json={"missing_fields": ["npsh_available"]},
            )
            db.add(pump)
            db.flush()

            req = Requirement(
                workspace_id=ws_id,
                tender_pack_id=pack.id,
                entity_id=pump.id,
                domain="hydraulic",
                parameter_key="rated_flow",
                parameter_label="Rated Flow",
                original_value="=100 m3/h",
                original_unit="m3/h",
                original_wording="@Mandatory flow =100 m3/h under normal duty",
                normalized_value_float=100.0,
                normalized_value_decimal="100",
                normalized_unit="m^3/h",
                normalized_text="Rated flow 100 m^3/h",
                modality="mandatory",
                effective_status="effective",
                current_revision_num=1,
                semantic_fingerprint="fp-xlsx-req-1",
                source_kind="extracted_fact",
            )
            db.add(req)
            db.flush()

            ev = EvidenceReference(
                workspace_id=ws_id,
                tender_pack_id=pack.id,
                requirement_id=req.id,
                fragment_id=frag.id,
                document_id=doc.id,
                link_role="primary_source",
                quoted_excerpt="=100 m3/h",
                authority_rank=1,
                weight=1.0,
            )
            rev = RequirementRevision(
                workspace_id=ws_id,
                requirement_id=req.id,
                revision_num=2,
                change_type="modified",
                previous_value="80 m3/h",
                new_value="=100 m3/h",
                source_document_id=doc.id,
                source_fragment_id=frag.id,
                change_rationale="Addendum 1 flow increase.",
                created_at=datetime.now(timezone.utc),
            )
            hr = HumanReviewDecision(
                workspace_id=ws_id,
                tender_pack_id=pack.id,
                target_type="requirement",
                target_id=req.id,
                decision="confirm",
                rationale="Confirmed engineering sign-off",
            )
            db.add_all([ev, rev, hr])
            db.commit()
            tender_id = pack.id

        assert safe_excel_cell("=CMD|calc").startswith("'=")
        assert safe_excel_cell("  -2+3").startswith("'  -")
        assert safe_excel_cell("\t@SUM").startswith("'\t@")

        xlsx_res = client.get(f"/api/v1/tenders/{tender_id}/exports/excel")
        assert xlsx_res.status_code == 200
        wb_check = validate_excel_workbook_bytes(xlsx_res.content)
        assert wb_check.valid, wb_check.errors

        wb = load_workbook(io.BytesIO(xlsx_res.content))
        for sheet_name in REQUIRED_EXCEL_WORKSHEETS:
            assert sheet_name in wb.sheetnames
            ws = wb[sheet_name]
            assert ws.freeze_panes == "A2"
            assert ws.auto_filter.ref is not None

        pdf_res = client.get(f"/api/v1/tenders/{tender_id}/exports/pdf")
        assert pdf_res.status_code == 200
        assert pdf_res.content.startswith(b"%PDF-")

        html_res = client.get(f"/api/v1/tenders/{tender_id}/exports/report")
        assert html_res.status_code == 200
        assert "text/html" in html_res.headers["content-type"]
        assert "sandbox" in html_res.headers["content-security-policy"]
        html_body = html_res.text
        assert "<script>alert(1)</script>" not in html_body
        for heading in (
            "1. Tender Overview",
            "2. Key Deadlines",
            "3. Requested Pumps",
            "4. Effective Requirements",
            "5. Critical Conditions",
            "6. Engineering Concerns &amp; Unresolved Findings",
            "7. Source References",
            "8. Outstanding Questions",
            "9. Unresolved Information",
            "10. Processing Limitations",
        ):
            assert heading in html_body
        assert "npsh_available" in html_body

        rep_val = validate_report_outputs(
            pdf_bytes=pdf_res.content,
            html_text=html_body,
            unresolved_titles=["@P-101A/B"],
            clarification_questions=[],
        )
        assert rep_val.valid, rep_val.errors


def test_phase13_market_intelligence_excludes_synthetic_separates_observations_and_isolates_workspaces(
    tmp_path: Path,
) -> None:
    app, _settings, db_url = _make_app(
        tmp_path,
        db_name="p13_market.db",
        deployment_mode="hosted",
        auth_mode="local_session",
    )

    with TestClient(app) as client:
        reg_a = client.post(
            "/api/v1/auth/register",
            json={
                "email": "eng.a@pumpco.test",
                "display_name": "Engineer A",
                "password": "StrongPassword!123",
                "workspace_name": "Alpha Pumps WS",
            },
        )
        assert reg_a.status_code == 201
        ws_a = reg_a.json()["workspaces"][0]["id"]
        csrf_a = reg_a.json()["csrf_token"]
        headers_a = {"X-CSRF-Token": csrf_a}

        empty_m = client.get("/api/v1/market-intelligence")
        assert empty_m.status_code == 200
        empty_data = empty_m.json()
        assert empty_data["authorized_tender_count"] == 0
        assert empty_data["real_pumps_requested_total"] == 0
        assert empty_data["flow_range"]["design_min"] is None
        assert empty_data["flow_range"]["observed_field_readings_count"] == 0

        # Run synthetic benchmark in ws_a; must NEVER pollute market intelligence
        bench_res = client.post(
            "/api/v1/benchmarks/run",
            headers=headers_a,
            json={"workspace_id": ws_a, "fixture_name": "pump_pack_core_v1", "profiles": ["fast"]},
        )
        assert bench_res.status_code == 200

        after_bench = client.get("/api/v1/market-intelligence").json()
        assert after_bench["authorized_tender_count"] == 0
        assert after_bench["synthetic_records_excluded"] >= 1

        # Create real tender in ws_a
        t_res = client.post(
            "/api/v1/tenders",
            headers=headers_a,
            json={"workspace_id": ws_a, "title": "Offshore Water Injection Package"},
        )
        assert t_res.status_code == 201
        t_id = t_res.json()["id"]

        # Inject controlled DB rows: 2 new requested units + 1 existing pump + design flow vs observed reading
        engine = create_engine(db_url)
        SessionLocal = sessionmaker(bind=engine)
        with SessionLocal() as db:
            db.add_all(
                [
                    PumpEntity(
                        workspace_id=ws_a,
                        tender_pack_id=t_id,
                        primary_tag="P-501A/B",
                        pump_type="Multistage Centrifugal Pump",
                        quantity_requested=2,
                        lifecycle_class="new_equipment",
                    ),
                    PumpEntity(
                        workspace_id=ws_a,
                        tender_pack_id=t_id,
                        primary_tag="P-OLD-9",
                        pump_type="Legacy Slurry Pump",
                        quantity_requested=4,
                        lifecycle_class="existing_equipment",
                    ),
                    Requirement(
                        workspace_id=ws_a,
                        tender_pack_id=t_id,
                        domain="hydraulic",
                        parameter_key="rated_flow",
                        parameter_label="Rated Flow",
                        original_value="200 m3/h",
                        original_unit="m3/h",
                        original_wording="Design rated flow 200 m3/h per API 610 with SS 316L metallurgy.",
                        normalized_value_float=200.0,
                        normalized_value_decimal="200",
                        normalized_unit="m^3/h",
                        normalized_text="Design rated flow 200 m^3/h per API 610 SS 316L",
                        modality="mandatory",
                        effective_status="effective",
                        semantic_fingerprint="fp-market-flow-1",
                        source_kind="extracted_fact",
                    ),
                    Requirement(
                        workspace_id=ws_a,
                        tender_pack_id=t_id,
                        domain="hydraulic",
                        parameter_key="observed_field_flow",
                        parameter_label="Observed Field Flow",
                        original_value="9999 m3/h",
                        original_unit="m3/h",
                        original_wording="Historical observed plant header flow was 9999 m3/h.",
                        normalized_value_float=9999.0,
                        normalized_value_decimal="9999",
                        normalized_unit="m^3/h",
                        normalized_text="Observed flow 9999 m^3/h",
                        modality="informational",
                        logic_group_json={"observation_only": True},
                        effective_status="effective",
                        semantic_fingerprint="fp-market-obs-1",
                        source_kind="extracted_fact",
                    ),
                    Requirement(
                        workspace_id=ws_a,
                        tender_pack_id=t_id,
                        domain="hydraulic",
                        parameter_key="differential_head",
                        parameter_label="Differential Head",
                        original_value="140 m",
                        original_unit="m",
                        original_wording="Total dynamic head 140 m.",
                        normalized_value_float=140.0,
                        normalized_value_decimal="140",
                        normalized_unit="m",
                        normalized_text="Differential head 140 m",
                        modality="mandatory",
                        effective_status="effective",
                        semantic_fingerprint="fp-market-head-1",
                        source_kind="extracted_fact",
                    ),
                    Requirement(
                        workspace_id=ws_a,
                        tender_pack_id=t_id,
                        domain="commercial",
                        parameter_key="emd",
                        parameter_label="Bid Security / EMD",
                        original_value="2%",
                        original_wording="EMD bid bond of 2% required.",
                        normalized_text="EMD bid bond 2% required",
                        modality="mandatory",
                        effective_status="effective",
                        semantic_fingerprint="fp-market-emd-1",
                        source_kind="extracted_fact",
                    ),
                ]
            )
            db.commit()

        m_a = client.get("/api/v1/market-intelligence")
        assert m_a.status_code == 200
        body_a = m_a.json()
        assert body_a["authorized_tender_count"] == 1
        assert body_a["real_pumps_requested_total"] == 2
        assert body_a["flow_range"]["design_min"] == 200.0
        assert body_a["flow_range"]["design_max"] == 200.0
        assert body_a["flow_range"]["observed_field_readings_count"] == 1
        assert body_a["head_range"]["design_min"] == 140.0
        assert any(m["term"] == "SS 316L" for m in body_a["material_frequency"])
        assert any(s["term"] == "API 610" for s in body_a["common_standards"])
        assert any("EMD" in c["term"] for c in body_a["recurring_commercial_conditions"])

        # Register separate user B in separate workspace -> zero visibility into ws_a
        client.post("/api/v1/auth/logout", headers=headers_a)
        reg_b = client.post(
            "/api/v1/auth/register",
            json={
                "email": "eng.b@rival.test",
                "display_name": "Engineer B",
                "password": "StrongPassword!123",
                "workspace_name": "Rival Pumps WS",
            },
        )
        assert reg_b.status_code == 201

        m_b = client.get("/api/v1/market-intelligence")
        assert m_b.status_code == 200
        assert m_b.json()["authorized_tender_count"] == 0

        m_b_cross = client.get(f"/api/v1/market-intelligence?workspace_id={ws_a}")
        assert m_b_cross.status_code == 403


def test_pdf_preserves_late_records_and_reads_live_compliance_fields() -> None:
    import pymupdf

    obligations = [
        {"id": f"internal-{i}", "parameter_label": "Contract clause", "original_wording": f"Bidder obligation {i}"}
        for i in range(40)
    ]
    payload = {
        "tender_pack": {"title": "Verification tender"},
        "commercial_conditions": obligations,
        "effective_technical_requirements": [
            {"parameter_label": f"Hydraulic field {i}", "original_value": str(i)}
            for i in range(40)
        ],
    }
    compliance = {
        "deadlines": {"items": [{"title": "Online bid", "raw_value": "11 March 2031 at 14:45"}]},
        "eligibility_items": [
            {"condition_id": "internal-39", "evaluation": {"truth_value": "unknown"}}
        ],
    }
    with pymupdf.open(stream=build_tender_pdf_bytes(export_payload=payload, compliance_payload=compliance)) as report:
        text = "\n".join(page.get_text() for page in report)
    assert "Bidder obligation 39" in text
    assert "Hydraulic field 39" in text
    assert "11 March 2031 at 14:45" in text
    assert "internal-39" not in text
