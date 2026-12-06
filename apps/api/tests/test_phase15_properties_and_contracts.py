"""Phase 15 property-based invariants, malformed-input recovery, and full API lifecycle contracts."""

from __future__ import annotations

import io
import random
import zipfile
from decimal import Decimal
from itertools import product
from pathlib import Path

import pymupdf
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from openpyxl import Workbook
from pydantic import SecretStr

from axiom.compliance.condition_evaluator import _kleene_and, _kleene_not, _kleene_or
from axiom.compliance.logical_ast import TruthValue
from axiom.core.config import Settings
from axiom.engineering.hydraulic import validate_pump_hydraulics
from axiom.engineering.normalization import normalize_engineering_quantity, parse_decimal_safely
from axiom.exports import (
    EXPORT_SCHEMA_VERSION,
    validate_excel_workbook_bytes,
    validate_json_export_payload,
)
from axiom.main import create_app


# ---------------------------------------------------------------------------
# Property-based seeded invariants (deterministic offline execution)
# ---------------------------------------------------------------------------


def test_property_flow_unit_conversion_conservation() -> None:
    """Across 50 seeded magnitudes, Imperial gpm exceeds US gpm in m3/h and stays > 0."""
    rng = random.Random(2026)
    for _ in range(50):
        flow = rng.uniform(0.1, 50_000.0)
        raw = f"{flow:.4f}"
        m3h = normalize_engineering_quantity(raw, "m3/h", target_unit="m^3/h")
        usgpm = normalize_engineering_quantity(raw, "us_gpm", target_unit="m^3/h")
        igpm = normalize_engineering_quantity(raw, "igpm", target_unit="m^3/h")
        assert m3h.decimal_value is not None and m3h.decimal_value > 0
        assert usgpm.decimal_value is not None and igpm.decimal_value is not None
        assert igpm.decimal_value > usgpm.decimal_value


def test_property_locale_decimal_parsing_equivalence() -> None:
    """Across 50 seeded decimal trials, US dot and European comma formats normalize identically."""
    rng = random.Random(4096)
    for _ in range(50):
        whole = rng.randint(1, 999)
        frac = rng.randint(0, 99)
        us_str = f"{whole}.{frac:02d}"
        eu_str = f"{whole},{frac:02d}"
        assert parse_decimal_safely(us_str) == Decimal(us_str)
        assert parse_decimal_safely(eu_str) == Decimal(us_str)


def test_property_hydraulic_missing_density_never_guessed() -> None:
    """Across 40 duty cases, omitted density stays indeterminate; explicit density computes P_hyd > 0."""
    rng = random.Random(777)
    for _ in range(40):
        q = Decimal(f"{rng.uniform(1.0, 10_000.0):.2f}")
        h = Decimal(f"{rng.uniform(1.0, 1_000.0):.2f}")
        _, calcs, _ = validate_pump_hydraulics(
            tender_id="prop-tender",
            pump_id="prop-pump",
            pump_tag="P-PROP",
            requirements=[],
            rated_flow_m3h=q,
            rated_head_m=h,
            density_kg_m3=None,
            cases_compatible=True,
            cases_present=["rated"],
            case_req_ids=[],
        )
        assert len(calcs) == 1
        assert calcs[0].status == "indeterminate_missing_data"
        assert calcs[0].result_value is None

        _, calcs_ok, _ = validate_pump_hydraulics(
            tender_id="prop-tender",
            pump_id="prop-pump",
            pump_tag="P-PROP",
            requirements=[],
            rated_flow_m3h=q,
            rated_head_m=h,
            density_kg_m3=Decimal("1000"),
            cases_compatible=True,
            cases_present=["rated"],
            case_req_ids=[],
        )
        assert calcs_ok[0].result_value is not None and calcs_ok[0].result_value > 0


def test_property_kleene_three_valued_logic_laws() -> None:
    """Exhaustively prove Kleene 3-valued involution, commutativity, and domination laws."""
    for a, b in product(TruthValue, TruthValue):
        assert _kleene_not(_kleene_not(a)) == a
        assert _kleene_and([a, b]) == _kleene_and([b, a])
        assert _kleene_or([a, b]) == _kleene_or([b, a])
        if TruthValue.SATISFIED in (a, b):
            assert _kleene_or([a, b]) == TruthValue.SATISFIED
        if TruthValue.UNSATISFIED in (a, b):
            assert _kleene_and([a, b]) == TruthValue.UNSATISFIED


# ---------------------------------------------------------------------------
# End-to-End Integration, Failure Recovery & Delete Lifecycle Contract
# ---------------------------------------------------------------------------


def _upgrade_db(db_url: str) -> None:
    api_root = Path(__file__).resolve().parent.parent
    alembic_cfg = Config(str(api_root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(api_root / "migrations"))
    alembic_cfg.cmd_opts = type("CmdOpts", (), {"x": [f"db_url={db_url}"]})()
    command.upgrade(alembic_cfg, "head")


def _pdf_bytes(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 72), text, fontsize=10)
    data = doc.tobytes()
    doc.close()
    return data


def _xlsx_bytes() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "BOQ"
    ws.append(["Pump Tag", "Scope", "Qty", "Flow", "Head"])
    ws.append(["P-101A/B", "New Supply", "2", "120 m3/h", "50 m"])
    ws.append(["P-901", "Existing Transfer Pump (retain)", "3", "90 m3/h", "30 m"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _macro_xlsx_bytes() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("xl/vbaProject.bin", b"malicious-macro-payload")
    return buf.getvalue()


def test_end_to_end_failure_recovery_amendment_export_and_delete(tmp_path: Path) -> None:
    """Verify invalid upload rejection recovery, addendum increment, exports, and deletion."""
    db_path = tmp_path / "phase15_e2e.db"
    db_url = f"sqlite:///{db_path.as_posix()}"
    _upgrade_db(db_url)
    settings = Settings(
        _env_file=None,
        deployment_mode="local",
        bind_host="127.0.0.1",
        auth_mode="disabled",
        database_url=db_url,
        storage_location=tmp_path / "storage",
        cache_location=tmp_path / "cache",
        export_location=tmp_path / "exports",
        openai_api_key=SecretStr(""),
    )
    app = create_app(settings)

    with TestClient(app) as client:
        t_res = client.post(
            "/api/v1/tenders",
            json={"title": "Phase 15 E2E Verification Pack", "client_name": "Municipal Water"},
        )
        assert t_res.status_code == 201
        tender_id = t_res.json()["id"]

        bad_exe = client.post(
            f"/api/v1/tenders/{tender_id}/documents",
            files={"file": ("bad_spec.pdf", b"MZ\x90\x00\x03fake-binary", "application/pdf")},
        )
        assert bad_exe.status_code in (400, 422)

        bad_macro = client.post(
            f"/api/v1/tenders/{tender_id}/documents",
            files={
                "file": (
                    "boq_macro.xlsx",
                    _macro_xlsx_bytes(),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        assert bad_macro.status_code in (400, 422)

        spec_pdf = _pdf_bytes(
            "Clause 3.1: Supply 2 new centrifugal pumps Tag P-101A/B (1 duty + 1 standby).\n"
            "Rated flow 120 m3/h, differential head 50 m, fluid density 1000 kg/m3, motor power 15 kW, "
            "pump efficiency 76%.\n"
            "Clause 9.1: Bidder must submit 3 completed projects >= USD 300,000 OR 2 projects >= USD 600,000."
        )
        up_ok = client.post(
            f"/api/v1/tenders/{tender_id}/documents/batch",
            files=[
                ("files", ("main_spec.pdf", spec_pdf, "application/pdf")),
                (
                    "files",
                    (
                        "boq.xlsx",
                        _xlsx_bytes(),
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    ),
                ),
            ],
        )
        assert up_ok.status_code == 201
        assert len(up_ok.json()["created_documents"]) == 2

        job = client.post(
            f"/api/v1/tenders/{tender_id}/jobs",
            json={"profile": "balanced", "run_async": False},
        )
        assert job.status_code in (200, 201, 202)
        assert job.json()["status"] in {"completed", "succeeded"}

        # Confirm lifecycle separated existing vs new supply + hydraulic physics ran!
        pumps = {p["primary_tag"]: p for p in client.get(f"/api/v1/tenders/{tender_id}/pumps").json()["items"]}
        assert pumps["P-101A/B"]["lifecycle_class"] == "new_equipment"
        assert pumps["P-901"]["lifecycle_class"] == "existing_equipment"
        eng = client.get(f"/api/v1/tenders/{tender_id}/engineering/report").json()
        assert eng["definite_contradictions_count"] >= 1  # 15 kW motor < P_shaft (~21.5 kW)

        add_pdf = _pdf_bytes(
            "Corrigendum No. 1: For Tag P-101A/B, differential head is revised from 50 m to 68 m."
        )
        up_add = client.post(
            f"/api/v1/tenders/{tender_id}/documents",
            files={"file": ("corrigendum_1.pdf", add_pdf, "application/pdf")},
            data={"document_role": "corrigendum", "version_label": "corrigendum_1"},
        )
        assert up_add.status_code == 201

        inc = client.post(
            f"/api/v1/tenders/{tender_id}/hypercore/incremental-run",
            json={"profile": "balanced"},
        )
        assert inc.status_code == 200
        inc_body = inc.json()
        assert len(inc_body["changed_document_ids"]) >= 1
        assert len(inc_body["unchanged_document_ids"]) >= 1

        json_res = client.get(f"/api/v1/tenders/{tender_id}/exports/json")
        assert json_res.status_code == 200
        payload = json_res.json()
        assert payload["schema_version"] == EXPORT_SCHEMA_VERSION
        eff_ids = {str(r["id"]) for r in payload.get("effective_technical_requirements", []) if r.get("id")}
        chk = validate_json_export_payload(payload, expected_effective_tech_ids=eff_ids)
        assert chk.valid, chk.errors

        xlsx_res = client.get(f"/api/v1/tenders/{tender_id}/exports/excel")
        assert xlsx_res.status_code == 200
        xchk = validate_excel_workbook_bytes(xlsx_res.content)
        assert xchk.valid, xchk.errors

        pdf_res = client.get(f"/api/v1/tenders/{tender_id}/exports/pdf")
        assert pdf_res.status_code == 200
        assert pdf_res.content.startswith(b"%PDF-")

        del_res = client.delete(f"/api/v1/tenders/{tender_id}")
        assert del_res.status_code == 200
        assert del_res.json()["deleted_documents"] == 3

        refetch = client.get(f"/api/v1/tenders/{tender_id}")
        assert refetch.status_code == 404
