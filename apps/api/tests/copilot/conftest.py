"""Shared realistic synthetic tender fixtures for Phase 19 AXIOM Copilot evaluation."""

from __future__ import annotations

import hashlib
import time
from io import BytesIO
from pathlib import Path
from typing import Any

import fitz
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from openpyxl import Workbook
from pydantic import SecretStr
from sqlalchemy.orm import Session

from axiom.core.config import Settings
from axiom.main import create_app
from axiom.persistence.database import create_db_engine, create_session_factory
from axiom.security.auth import AuthPrincipal
from axiom.persistence.models import (
    Document,
    DocumentFragment,
    EvidenceReference,
    LedgerEntry,
    PumpEntity,
    Relationship,
    Requirement,
    RequirementRevision,
    TenderPack,
    ValidationFinding,
    Workspace,
)

MIGRATIONS_INI = Path(__file__).resolve().parents[2] / "alembic.ini"


def make_test_principal(*, role: str = "owner") -> AuthPrincipal:
    return AuthPrincipal(
        is_authenticated=True,
        is_local_single_user=True,
        auth_mode="disabled",
        user_id=None,
        email=None,
        display_name="Test Sales Engineer",
        role=role,  # type: ignore[arg-type]
    )


def upgrade_test_db(db_url: str) -> None:
    cfg = Config(str(MIGRATIONS_INI))
    cfg.set_main_option("script_location", str((MIGRATIONS_INI.parent / "migrations").as_posix()))
    cfg.cmd_opts = type("CmdOpts", (), {"x": [f"db_url={db_url}"]})()
    command.upgrade(cfg, "head")


def make_test_app(
    tmp_path: Path,
    *,
    db_name: str = "phase19_copilot.db",
    deployment_mode: str = "local",
    auth_mode: str = "disabled",
):
    tmp_path.mkdir(parents=True, exist_ok=True)
    db_path = tmp_path / db_name
    db_url = f"sqlite:///{db_path.as_posix()}"
    upgrade_test_db(db_url)
    settings = Settings(
        _env_file=None,
        deployment_mode=deployment_mode,  # type: ignore[arg-type]
        bind_host="127.0.0.1",
        auth_mode=auth_mode,  # type: ignore[arg-type]
        auth_token_secret=SecretStr("phase19-copilot-test-secret-2026"),
        credential_encryption_key=SecretStr("phase19-fernet-cred-secret-2026"),
        database_url=db_url,
        storage_location=tmp_path / "storage",
        cache_location=tmp_path / "cache",
        export_location=tmp_path / "exports",
        openai_api_key=SecretStr(""),
    )
    return create_app(settings), settings


def make_pdf_bytes(lines: list[str]) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    y = 72
    for line in lines:
        page.insert_text((50, y), line, fontsize=10)
        y += 16
        if y > 760:
            page = doc.new_page()
            y = 72
    data = doc.tobytes()
    doc.close()
    return data


def make_multi_pump_xlsx_bytes() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Pump Schedule"
    ws.append(["Tag", "Service", "Flow", "Head", "Efficiency", "Motor Power", "Qty", "Lifecycle"])
    ws.append(["P-101", "Raw Water Duty", "180 m3/h", "60 m", "78%", "37 kW", "2", "New supply"])
    ws.append(["P-102", "Booster Service", "440 gpm", "45 m", "75%", "22 kW", "1", "New supply"])
    ws.append(["P-103", "High Head Boiler Feed", "120 m3/h", "110 m", "72%", "75 kW", "1", "New supply"])
    ws.append(["P-104", "Dosing Transfer", "15 l/s", "98.4 ft", "70%", "15 HP", "2", "New supply"])
    ws.append(["P-105", "Slurry Standby", "90 m3/h", "35 m", "", "", "1", "New supply"])
    ws.append(["P-106", "Fire Jockey", "60 m3/h", "85 m", "68%", "30 kW", "1", "New supply"])
    ws.append(["P-901", "Existing Sump Pump", "40 m3/h", "12 m", "65%", "5.5 kW", "1", "Existing asset retain"])
    ws.append(["SP-201", "Mechanical Seal Kit", "", "", "", "", "4", "Spare parts"])
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def wait_for_job(client: TestClient, tender_id: str, job_id: str, headers: dict | None = None) -> dict[str, Any]:
    for _ in range(90):
        res = client.get(f"/api/v1/tenders/{tender_id}/jobs/{job_id}", headers=headers or {})
        assert res.status_code == 200
        body = res.json()
        if body["status"] in {"completed", "completed_with_warnings", "failed"}:
            return body
        time.sleep(0.15)
    raise AssertionError("Processing job timed out.")


def seed_structured_multi_pump_tender(tmp_path: Path) -> dict[str, Any]:
    """Create a rich persisted SQLite database with 6 new pumps, mixed units, amendments, findings & Zero-Loss ledger."""
    db_path = tmp_path / "seeded_p19.db"
    db_url = f"sqlite:///{db_path.as_posix()}"
    upgrade_test_db(db_url)
    settings = Settings(
        _env_file=None,
        database_url=db_url,
        storage_location=tmp_path / "storage",
        cache_location=tmp_path / "cache",
        export_location=tmp_path / "exports",
        auth_mode="disabled",
    )
    engine = create_db_engine(settings)
    SessionLocal = create_session_factory(engine)
    db: Session = SessionLocal()

    ws = Workspace(id="ws-p19", name="Industrial Pump Tender WS", slug="p19-ws")
    db.add(ws)
    db.commit()

    pack = TenderPack(
        id="tp-p19",
        workspace_id=ws.id,
        title="Refinery Process & Cooling Water Pumping Package",
        tender_reference="REF-2026-88",
        status="extracted",
    )
    db.add(pack)
    db.commit()

    def _sha(s: str) -> str:
        return hashlib.sha256(s.encode("utf-8")).hexdigest()

    doc_spec = Document(
        id="doc-spec-1",
        workspace_id=ws.id,
        tender_pack_id=pack.id,
        original_filename="pump_spec_rev0.pdf",
        sanitized_filename="pump_spec_rev0.pdf",
        storage_key="spec0.pdf",
        sha256=_sha("spec0"),
        mime_type="application/pdf",
        detected_type="pdf",
        byte_size=1024,
        page_count=4,
        document_role="technical_spec",
        authority_rank=50,
        version_label="rev0",
        status="parsed",
    )
    doc_xlsx = Document(
        id="doc-boq-1",
        workspace_id=ws.id,
        tender_pack_id=pack.id,
        original_filename="pump_schedule_boq.xlsx",
        sanitized_filename="pump_schedule_boq.xlsx",
        storage_key="boq.xlsx",
        sha256=_sha("boq"),
        mime_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        detected_type="xlsx",
        byte_size=2048,
        page_count=1,
        document_role="boq",
        authority_rank=60,
        version_label="rev0",
        status="parsed",
    )
    doc_corr = Document(
        id="doc-corr-2",
        workspace_id=ws.id,
        tender_pack_id=pack.id,
        original_filename="corrigendum_01.pdf",
        sanitized_filename="corrigendum_01.pdf",
        storage_key="corr1.pdf",
        sha256=_sha("corr1"),
        mime_type="application/pdf",
        detected_type="pdf",
        byte_size=512,
        page_count=1,
        document_role="corrigendum",
        authority_rank=100,
        version_label="corrigendum_1",
        supersedes_document_id=doc_spec.id,
        status="parsed",
    )
    db.add_all([doc_spec, doc_xlsx, doc_corr])
    db.commit()

    frags = [
        DocumentFragment(
            id="frag-p101-spec",
            workspace_id=ws.id,
            tender_pack_id=pack.id,
            document_id=doc_spec.id,
            page_number=1,
            section_path="Section 1 > Pump Datasheets",
            clause_ref="1.1",
            raw_text="Pump P-101 Raw Water Transfer (2 units): Rated Flow 180 m3/h, Differential Head 60 m (TDH), Efficiency 78%, Motor Power 37 kW.",
            normalized_text="Pump P-101 Raw Water Transfer 2 units Rated Flow 180 m3/h Differential Head 60 m TDH Efficiency 78% Motor Power 37 kW",
            sha256=_sha("f1"),
            disposition="technical_requirement",
            coverage_ratio=1.0,
        ),
        DocumentFragment(
            id="frag-p102-xlsx",
            workspace_id=ws.id,
            tender_pack_id=pack.id,
            document_id=doc_xlsx.id,
            page_number=1,
            sheet_name="Schedule",
            cell_ref="B3",
            section_path="Pump Schedule > Row 3",
            raw_text="P-102 Booster Pump | Flow: 440 gpm (100 m3/h) | TDH: 45 m | Motor: 22 kW | Qty: 1",
            normalized_text="P-102 Booster Pump Flow 440 gpm 100 m3/h TDH 45 m Motor 22 kW Qty 1",
            sha256=_sha("f2"),
            fragment_type="table_row",
            disposition="technical_requirement",
            coverage_ratio=1.0,
        ),
        DocumentFragment(
            id="frag-p103-spec",
            workspace_id=ws.id,
            tender_pack_id=pack.id,
            document_id=doc_spec.id,
            page_number=2,
            section_path="Section 1 > High Head Pumps",
            clause_ref="1.3",
            raw_text="Pump P-103 Boiler Feed Unit (1 unit): Flow 320 m3/h, Differential Head 140 m, Efficiency 76%, Motor Power 200 kW.",
            normalized_text="Pump P-103 Boiler Feed Unit 1 unit Flow 320 m3/h Differential Head 140 m Efficiency 76% Motor Power 200 kW",
            sha256=_sha("f3"),
            disposition="technical_requirement",
            coverage_ratio=1.0,
        ),
        DocumentFragment(
            id="frag-p104-spec",
            workspace_id=ws.id,
            tender_pack_id=pack.id,
            document_id=doc_spec.id,
            page_number=2,
            section_path="Section 1 > Dosing",
            clause_ref="1.4",
            raw_text="Pump P-104 Chemical Dosing (2 units): Flow 50 l/s, Differential Head 100 ft, Motor Power 60 HP.",
            normalized_text="Pump P-104 Chemical Dosing 2 units Flow 50 l/s Differential Head 100 ft Motor Power 60 HP",
            sha256=_sha("f4"),
            disposition="technical_requirement",
            coverage_ratio=1.0,
        ),
        DocumentFragment(
            id="frag-p105-spec",
            workspace_id=ws.id,
            tender_pack_id=pack.id,
            document_id=doc_spec.id,
            page_number=3,
            section_path="Section 1 > Slurry",
            clause_ref="1.5",
            raw_text="Pump P-105 Backwash Pump (1 unit): Flow 90 m3/h, Differential Head 35 m, Motor Power not stated.",
            normalized_text="Pump P-105 Backwash Pump 1 unit Flow 90 m3/h Differential Head 35 m Motor Power not stated",
            sha256=_sha("f5"),
            disposition="technical_requirement",
            coverage_ratio=0.8,
        ),
        DocumentFragment(
            id="frag-p106-spec",
            workspace_id=ws.id,
            tender_pack_id=pack.id,
            document_id=doc_spec.id,
            page_number=3,
            section_path="Section 1 > Fire Water",
            clause_ref="1.6",
            raw_text="Pump P-106 Fire Jockey Pump (1 unit): Flow 60 m3/h, Head 85 m, Motor Power 30 kW.",
            normalized_text="Pump P-106 Fire Jockey Pump 1 unit Flow 60 m3/h Head 85 m Motor Power 30 kW",
            sha256=_sha("f6"),
            disposition="technical_requirement",
            coverage_ratio=1.0,
        ),
        DocumentFragment(
            id="frag-corr-1",
            workspace_id=ws.id,
            tender_pack_id=pack.id,
            document_id=doc_corr.id,
            page_number=1,
            section_path="Corrigendum No. 1",
            clause_ref="C1.1",
            raw_text="Corrigendum No. 1 Clause C1.1: For Pump P-101, Differential Head is revised from 60 m to 75 m due to pipeline extension.",
            normalized_text="Corrigendum No 1 Clause C1 1 For Pump P-101 Differential Head is revised from 60 m to 75 m due to pipeline extension",
            sha256=_sha("f7"),
            disposition="technical_requirement",
            coverage_ratio=1.0,
        ),
        DocumentFragment(
            id="frag-comm-1",
            workspace_id=ws.id,
            tender_pack_id=pack.id,
            document_id=doc_spec.id,
            page_number=4,
            section_path="Section 2 > Bidding Conditions",
            clause_ref="2.1",
            raw_text="Mandatory Condition 2.1: Bidder shall submit EMD Bid Security of USD 50000 OR valid MSME Exemption Certificate; failure will reject the bid summarily.",
            normalized_text="Mandatory Condition 2.1 Bidder shall submit EMD Bid Security of USD 50000 OR valid MSME Exemption Certificate failure will reject the bid summarily",
            sha256=_sha("f8"),
            disposition="commercial_requirement",
            coverage_ratio=1.0,
        ),
        DocumentFragment(
            id="frag-docs-1",
            workspace_id=ws.id,
            tender_pack_id=pack.id,
            document_id=doc_spec.id,
            page_number=4,
            section_path="Section 2 > Required Submittals",
            clause_ref="2.2",
            raw_text="Required Documents: Bidder must submit signed Form A Bid Form, ISO 9001 Certificate, Audited Balance Sheets (3 years), and Manufacturer Authorization Form.",
            normalized_text="Required Documents Bidder must submit signed Form A Bid Form ISO 9001 Certificate Audited Balance Sheets 3 years Manufacturer Authorization Form",
            sha256=_sha("f9"),
            disposition="commercial_requirement",
            coverage_ratio=1.0,
        ),
        DocumentFragment(
            id="frag-unres-1",
            workspace_id=ws.id,
            tender_pack_id=pack.id,
            document_id=doc_spec.id,
            page_number=4,
            section_path="Section 3 > Notes",
            clause_ref="3.1",
            raw_text="NPSHa curve at lowest sump level to be furnished separately at kick-off.",
            normalized_text="NPSHa curve at lowest sump level to be furnished separately at kick off",
            sha256=_sha("f10"),
            disposition="unresolved",
            coverage_ratio=0.0,
        ),
    ]
    db.add_all(frags)
    db.commit()

    pumps = [
        PumpEntity(id="pump-101", workspace_id=ws.id, tender_pack_id=pack.id, primary_tag="P-101", service_name="Raw Water Transfer", aliases_json=["P-101A/B"], pump_type="centrifugal", quantity_requested=2, lifecycle_class="new_equipment", completeness_status="complete"),
        PumpEntity(id="pump-102", workspace_id=ws.id, tender_pack_id=pack.id, primary_tag="P-102", service_name="Booster Service", aliases_json=["BOOSTER-1"], pump_type="centrifugal", quantity_requested=1, lifecycle_class="new_equipment", completeness_status="complete"),
        PumpEntity(id="pump-103", workspace_id=ws.id, tender_pack_id=pack.id, primary_tag="P-103", service_name="Boiler Feed", aliases_json=["BFW-1"], pump_type="multistage", quantity_requested=1, lifecycle_class="new_equipment", completeness_status="complete"),
        PumpEntity(id="pump-104", workspace_id=ws.id, tender_pack_id=pack.id, primary_tag="P-104", service_name="Chemical Dosing", aliases_json=[], pump_type="metering", quantity_requested=2, lifecycle_class="new_equipment", completeness_status="complete"),
        PumpEntity(id="pump-105", workspace_id=ws.id, tender_pack_id=pack.id, primary_tag="P-105", service_name="Backwash Pump", aliases_json=[], pump_type="slurry", quantity_requested=1, lifecycle_class="new_equipment", completeness_status="partial"),
        PumpEntity(id="pump-106", workspace_id=ws.id, tender_pack_id=pack.id, primary_tag="P-106", service_name="Fire Jockey Pump", aliases_json=[], pump_type="vertical", quantity_requested=1, lifecycle_class="new_equipment", completeness_status="complete"),
        PumpEntity(id="pump-901", workspace_id=ws.id, tender_pack_id=pack.id, primary_tag="P-901", service_name="Existing Sump Pump", aliases_json=[], pump_type="submersible", quantity_requested=1, lifecycle_class="existing_equipment", lifecycle_rationale="Marked existing asset retain"),
        PumpEntity(id="pump-dism", workspace_id=ws.id, tender_pack_id=pack.id, primary_tag="OLD-50", service_name="Obsolete Transfer", aliases_json=[], pump_type="centrifugal", quantity_requested=1, lifecycle_class="dismantle", lifecycle_rationale="Marked to be dismantled"),
        PumpEntity(id="pump-spare", workspace_id=ws.id, tender_pack_id=pack.id, primary_tag="SP-201", service_name="Spare Seal Kit", aliases_json=[], pump_type="spare", quantity_requested=4, lifecycle_class="spare_parts", lifecycle_rationale="Spare parts kit"),
    ]
    db.add_all(pumps)
    db.commit()

    reqs = [
        # P-101 (note head revised 60 -> 75 by Corrigendum)
        Requirement(id="req-101-flow", workspace_id=ws.id, tender_pack_id=pack.id, entity_id="pump-101", domain="hydraulic", parameter_key="rated_flow", parameter_label="Rated Flow", original_value="180", original_unit="m3/h", original_wording="Rated Flow 180 m3/h", normalized_value_decimal="180", normalized_value_float=180.0, normalized_unit="m^3/h", normalized_text="180 m3/h", semantic_fingerprint="fp-101-flow"),
        Requirement(id="req-101-head-orig", workspace_id=ws.id, tender_pack_id=pack.id, entity_id="pump-101", domain="hydraulic", parameter_key="differential_head", parameter_label="Differential Head", original_value="60", original_unit="m", original_wording="Differential Head 60 m", normalized_value_decimal="60", normalized_value_float=60.0, normalized_unit="m", normalized_text="60 m", effective_status="superseded", current_revision_num=1, semantic_fingerprint="fp-101-head0"),
        Requirement(id="req-101-head-eff", workspace_id=ws.id, tender_pack_id=pack.id, entity_id="pump-101", domain="hydraulic", parameter_key="differential_head", parameter_label="Differential Head", original_value="75", original_unit="m", original_wording="Differential Head is revised from 60 m to 75 m", normalized_value_decimal="75", normalized_value_float=75.0, normalized_unit="m", normalized_text="75 m", effective_status="effective", current_revision_num=2, semantic_fingerprint="fp-101-head1"),
        Requirement(id="req-101-eff", workspace_id=ws.id, tender_pack_id=pack.id, entity_id="pump-101", domain="hydraulic", parameter_key="efficiency", parameter_label="Efficiency", original_value="78", original_unit="%", original_wording="Efficiency 78%", normalized_value_decimal="78", normalized_value_float=78.0, normalized_unit="%", normalized_text="78%", semantic_fingerprint="fp-101-eff"),
        Requirement(id="req-101-motor", workspace_id=ws.id, tender_pack_id=pack.id, entity_id="pump-101", domain="driver_electrical", parameter_key="motor_power", parameter_label="Motor Power", original_value="37", original_unit="kW", original_wording="Motor Power 37 kW", normalized_value_decimal="37", normalized_value_float=37.0, normalized_unit="kW", normalized_text="37 kW", semantic_fingerprint="fp-101-motor"),
        Requirement(id="req-101-dens", workspace_id=ws.id, tender_pack_id=pack.id, entity_id="pump-101", domain="fluid_properties", parameter_key="fluid_density", parameter_label="Fluid Density", original_value="1000", original_unit="kg/m3", original_wording="Water 1000 kg/m3", normalized_value_decimal="1000", normalized_value_float=1000.0, normalized_unit="kg/m^3", normalized_text="1000 kg/m3", semantic_fingerprint="fp-101-dens"),
        # P-102 (gpm unit!)
        Requirement(id="req-102-flow", workspace_id=ws.id, tender_pack_id=pack.id, entity_id="pump-102", domain="hydraulic", parameter_key="rated_flow", parameter_label="Rated Flow", original_value="440", original_unit="gpm", original_wording="Flow: 440 gpm", normalized_value_decimal="99.93", normalized_value_float=99.93, normalized_unit="m^3/h", normalized_text="99.93 m3/h", semantic_fingerprint="fp-102-flow"),
        Requirement(id="req-102-head", workspace_id=ws.id, tender_pack_id=pack.id, entity_id="pump-102", domain="hydraulic", parameter_key="differential_head", parameter_label="Differential Head", original_value="45", original_unit="m", original_wording="TDH: 45 m", normalized_value_decimal="45", normalized_value_float=45.0, normalized_unit="m", normalized_text="45 m", semantic_fingerprint="fp-102-head"),
        Requirement(id="req-102-motor", workspace_id=ws.id, tender_pack_id=pack.id, entity_id="pump-102", domain="driver_electrical", parameter_key="motor_power", parameter_label="Motor Power", original_value="22", original_unit="kW", original_wording="Motor: 22 kW", normalized_value_decimal="22", normalized_value_float=22.0, normalized_unit="kW", normalized_text="22 kW", semantic_fingerprint="fp-102-motor"),
        # P-103 (Highest Flow 320 m3/h, Highest Head 140 m, Highest Power 200 kW)
        Requirement(id="req-103-flow", workspace_id=ws.id, tender_pack_id=pack.id, entity_id="pump-103", domain="hydraulic", parameter_key="rated_flow", parameter_label="Rated Flow", original_value="320", original_unit="m3/h", original_wording="Flow 320 m3/h", normalized_value_decimal="320", normalized_value_float=320.0, normalized_unit="m^3/h", normalized_text="320 m3/h", semantic_fingerprint="fp-103-flow"),
        Requirement(id="req-103-head", workspace_id=ws.id, tender_pack_id=pack.id, entity_id="pump-103", domain="hydraulic", parameter_key="differential_head", parameter_label="Differential Head", original_value="140", original_unit="m", original_wording="Differential Head 140 m", normalized_value_decimal="140", normalized_value_float=140.0, normalized_unit="m", normalized_text="140 m", semantic_fingerprint="fp-103-head"),
        Requirement(id="req-103-eff", workspace_id=ws.id, tender_pack_id=pack.id, entity_id="pump-103", domain="hydraulic", parameter_key="efficiency", parameter_label="Efficiency", original_value="76", original_unit="%", original_wording="Efficiency 76%", normalized_value_decimal="76", normalized_value_float=76.0, normalized_unit="%", normalized_text="76%", semantic_fingerprint="fp-103-eff"),
        Requirement(id="req-103-motor", workspace_id=ws.id, tender_pack_id=pack.id, entity_id="pump-103", domain="driver_electrical", parameter_key="motor_power", parameter_label="Motor Power", original_value="200", original_unit="kW", original_wording="Motor Power 200 kW", normalized_value_decimal="200", normalized_value_float=200.0, normalized_unit="kW", normalized_text="200 kW", semantic_fingerprint="fp-103-motor"),
        # P-104 (50 l/s = 180 m3/h, 100 ft = 30.48 m, 60 HP = 44.74 kW)
        Requirement(id="req-104-flow", workspace_id=ws.id, tender_pack_id=pack.id, entity_id="pump-104", domain="hydraulic", parameter_key="rated_flow", parameter_label="Rated Flow", original_value="50", original_unit="l/s", original_wording="Flow 50 l/s", normalized_value_decimal="180", normalized_value_float=180.0, normalized_unit="m^3/h", normalized_text="50 l/s", semantic_fingerprint="fp-104-flow"),
        Requirement(id="req-104-head", workspace_id=ws.id, tender_pack_id=pack.id, entity_id="pump-104", domain="hydraulic", parameter_key="differential_head", parameter_label="Differential Head", original_value="100", original_unit="ft", original_wording="Differential Head 100 ft", normalized_value_decimal="30.48", normalized_value_float=30.48, normalized_unit="m", normalized_text="100 ft", semantic_fingerprint="fp-104-head"),
        Requirement(id="req-104-motor", workspace_id=ws.id, tender_pack_id=pack.id, entity_id="pump-104", domain="driver_electrical", parameter_key="motor_power", parameter_label="Motor Power", original_value="60", original_unit="HP", original_wording="Motor Power 60 HP", normalized_value_decimal="44.74", normalized_value_float=44.74, normalized_unit="kW", normalized_text="60 HP", semantic_fingerprint="fp-104-motor"),
        # P-105 (motor missing!)
        Requirement(id="req-105-flow", workspace_id=ws.id, tender_pack_id=pack.id, entity_id="pump-105", domain="hydraulic", parameter_key="rated_flow", parameter_label="Rated Flow", original_value="90", original_unit="m3/h", original_wording="Flow 90 m3/h", normalized_value_decimal="90", normalized_value_float=90.0, normalized_unit="m^3/h", normalized_text="90 m3/h", semantic_fingerprint="fp-105-flow"),
        Requirement(id="req-105-head", workspace_id=ws.id, tender_pack_id=pack.id, entity_id="pump-105", domain="hydraulic", parameter_key="differential_head", parameter_label="Differential Head", original_value="35", original_unit="m", original_wording="Differential Head 35 m", normalized_value_decimal="35", normalized_value_float=35.0, normalized_unit="m", normalized_text="35 m", semantic_fingerprint="fp-105-head"),
        # P-106
        Requirement(id="req-106-flow", workspace_id=ws.id, tender_pack_id=pack.id, entity_id="pump-106", domain="hydraulic", parameter_key="rated_flow", parameter_label="Rated Flow", original_value="60", original_unit="m3/h", original_wording="Flow 60 m3/h", normalized_value_decimal="60", normalized_value_float=60.0, normalized_unit="m^3/h", normalized_text="60 m3/h", semantic_fingerprint="fp-106-flow"),
        Requirement(id="req-106-head", workspace_id=ws.id, tender_pack_id=pack.id, entity_id="pump-106", domain="hydraulic", parameter_key="differential_head", parameter_label="Differential Head", original_value="85", original_unit="m", original_wording="Head 85 m", normalized_value_decimal="85", normalized_value_float=85.0, normalized_unit="m", normalized_text="85 m", semantic_fingerprint="fp-106-head"),
        Requirement(id="req-106-motor", workspace_id=ws.id, tender_pack_id=pack.id, entity_id="pump-106", domain="driver_electrical", parameter_key="motor_power", parameter_label="Motor Power", original_value="30", original_unit="kW", original_wording="Motor Power 30 kW", normalized_value_decimal="30", normalized_value_float=30.0, normalized_unit="kW", normalized_text="30 kW", semantic_fingerprint="fp-106-motor"),
        # Commercial
        Requirement(id="req-comm-emd", workspace_id=ws.id, tender_pack_id=pack.id, domain="commercial", parameter_key="bid_bond_emd", parameter_label="EMD Bid Security", original_value="USD 50000", original_unit="USD", original_wording="Bidder shall submit EMD Bid Security of USD 50000 OR valid MSME Exemption Certificate; failure will reject the bid summarily.", normalized_value_decimal="50000", normalized_value_float=50000.0, normalized_unit="USD", normalized_text="EMD USD 50000 OR MSME Exemption", logic_group_json={"criticality": "dealbreaker", "logic_tree": "emd_50000 OR msme_certificate", "exceptions": ["msme_exemption"]}, semantic_fingerprint="fp-comm-emd"),
        Requirement(id="req-comm-docs", workspace_id=ws.id, tender_pack_id=pack.id, domain="commercial", parameter_key="mandatory_documents", parameter_label="Mandatory Bid Documents", original_value="Form A, ISO 9001, 3Y Balance Sheets, MAF", original_unit=None, original_wording="Bidder must submit signed Form A Bid Form, ISO 9001 Certificate, Audited Balance Sheets (3 years), and Manufacturer Authorization Form.", normalized_text="Form A ISO 9001 Audited Balance Sheets MAF", logic_group_json={"criticality": "critical"}, semantic_fingerprint="fp-comm-docs"),
    ]
    db.add_all(reqs)
    db.commit()

    evs = [
        EvidenceReference(id="ev-101-head0", workspace_id=ws.id, tender_pack_id=pack.id, requirement_id="req-101-head-orig", fragment_id="frag-p101-spec", document_id=doc_spec.id, quoted_excerpt="Differential Head 60 m"),
        EvidenceReference(id="ev-101-head1", workspace_id=ws.id, tender_pack_id=pack.id, requirement_id="req-101-head-eff", fragment_id="frag-corr-1", document_id=doc_corr.id, quoted_excerpt="Differential Head is revised from 60 m to 75 m", authority_rank=100),
        EvidenceReference(id="ev-101-flow", workspace_id=ws.id, tender_pack_id=pack.id, requirement_id="req-101-flow", fragment_id="frag-p101-spec", document_id=doc_spec.id, quoted_excerpt="Rated Flow 180 m3/h"),
        EvidenceReference(id="ev-101-motor", workspace_id=ws.id, tender_pack_id=pack.id, requirement_id="req-101-motor", fragment_id="frag-p101-spec", document_id=doc_spec.id, quoted_excerpt="Motor Power 37 kW"),
        EvidenceReference(id="ev-103-motor", workspace_id=ws.id, tender_pack_id=pack.id, requirement_id="req-103-motor", fragment_id="frag-p103-spec", document_id=doc_spec.id, quoted_excerpt="Motor Power 200 kW"),
        EvidenceReference(id="ev-103-flow", workspace_id=ws.id, tender_pack_id=pack.id, requirement_id="req-103-flow", fragment_id="frag-p103-spec", document_id=doc_spec.id, quoted_excerpt="Flow 320 m3/h"),
        EvidenceReference(id="ev-103-head", workspace_id=ws.id, tender_pack_id=pack.id, requirement_id="req-103-head", fragment_id="frag-p103-spec", document_id=doc_spec.id, quoted_excerpt="Differential Head 140 m"),
        EvidenceReference(id="ev-comm-emd", workspace_id=ws.id, tender_pack_id=pack.id, requirement_id="req-comm-emd", fragment_id="frag-comm-1", document_id=doc_spec.id, quoted_excerpt="submit EMD Bid Security of USD 50000 OR valid MSME Exemption Certificate"),
        EvidenceReference(id="ev-comm-docs", workspace_id=ws.id, tender_pack_id=pack.id, requirement_id="req-comm-docs", fragment_id="frag-docs-1", document_id=doc_spec.id, quoted_excerpt="submit signed Form A Bid Form, ISO 9001 Certificate, Audited Balance Sheets (3 years), and Manufacturer Authorization Form"),
    ]
    db.add_all(evs)
    db.commit()

    rev = RequirementRevision(
        id="rev-101-2",
        workspace_id=ws.id,
        requirement_id="req-101-head-eff",
        revision_num=2,
        source_document_id=doc_corr.id,
        source_fragment_id="frag-corr-1",
        change_type="corrigendum_override",
        previous_value="60 m",
        new_value="75 m",
        change_rationale="Pipeline length extended in Corrigendum No. 1 Clause C1.1.",
        effective_date_str="2026-12-01",
    )
    db.add(rev)

    finding = ValidationFinding(
        id="find-101-motor",
        workspace_id=ws.id,
        tender_pack_id=pack.id,
        entity_id="pump-101",
        requirement_id="req-101-motor",
        finding_type="motor_sizing_contradiction",
        severity="high",
        title="P-101 Motor Undersized After Corrigendum Head Increase (37 kW vs 47.1 kW)",
        description="With head revised from 60 m to 75 m at 180 m3/h and 78% efficiency, required shaft power rises to ~47.1 kW, exceeding 37 kW motor rating.",
        inputs_json={"flow_m3h": 180, "head_m": 75, "efficiency_pct": 78, "motor_kw": 37},
        assumptions_json={"fluid_density_kg_m3": 1000, "gravity": 9.80665},
        results_json={"shaft_power_kw": 47.15, "motor_sufficient": False},
        minimal_unsat_core_json=["req-101-head-eff", "req-101-motor", "req-101-flow"],
        resolution_status="open",
    )
    db.add(finding)

    ledger = LedgerEntry(
        id="led-1",
        workspace_id=ws.id,
        tender_pack_id=pack.id,
        entry_type="fragment_accounting",
        fragment_id="frag-unres-1",
        disposition="unresolved",
        debit_account="source_fragments",
        credit_account="unresolved_debt",
        status="open",
        notes="NPSHa curve referenced for kick-off submittal.",
    )
    db.add(ledger)

    rel = Relationship(
        id="rel-1",
        workspace_id=ws.id,
        tender_pack_id=pack.id,
        source_type="requirement",
        source_id="req-101-head-eff",
        target_type="pump",
        target_id="pump-101",
        relation_type="requirement_applies_to_pump",
        metadata_json={"clause": "C1.1"},
    )
    db.add(rel)
    db.commit()

    return {
        "db": db,
        "engine": engine,
        "settings": settings,
        "workspace_id": ws.id,
        "tender_id": pack.id,
        "pump_ids": {p.primary_tag: p.id for p in pumps},
        "req_ids": {
            "p101_head_eff": "req-101-head-eff",
            "p101_motor": "req-101-motor",
            "comm_emd": "req-comm-emd",
        },
        "finding_id": finding.id,
        "doc_ids": {"spec": doc_spec.id, "boq": doc_xlsx.id, "corr": doc_corr.id},
    }
