"""Red-team regression tests covering OCR unreadable accounting, Excel banners, BOQ qty, alloy/dim guards, and tabular corrigenda."""

from __future__ import annotations

import io
import uuid
from pathlib import Path

import cv2
import numpy as np
import openpyxl
import pymupdf
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from axiom.compliance.commercial_conflicts import detect_commercial_conflicts
from axiom.compliance.models import CommercialCategory, CommercialConditionModel, CommercialCriticality
from axiom.core.config import Settings
from axiom.documents.fragments import FragmentDisposition
from axiom.documents.models import DocumentRole
from axiom.entities.pump_registry import build_pump_registry
from axiom.ingestion.document_classifier import classify_document_role
from axiom.ingestion.ocr_adapter import AdaptiveOcrRunner, OcrEngineRunResult
from axiom.ingestion.pdf_parser import parse_pdf_document
from axiom.ingestion.pipeline import IngestionPipeline
from axiom.intelligence.candidate_discovery import discover_candidates
from axiom.main import create_app
from axiom.persistence.database import create_session_factory
from axiom.persistence.models import Document, TenderPack
from axiom.requirements.units import normalize_measurement


class _OfflineEmptyOcrEngine:
    engine_name = "offline_unavailable_ocr"

    def recognize(self, _image_bgr: np.ndarray) -> OcrEngineRunResult:
        return OcrEngineRunResult(
            detections=[],
            engine_name=self.engine_name,
            degraded_reason="Offline test OCR model registry unavailable.",
        )


def _make_migrated_app(tmp_path: Path):
    db_path = tmp_path / "redteam.db"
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
        ai_provider="rules_only",
    )
    return create_app(settings), settings


def test_redteam_unreadable_scanned_pdf_and_image_never_silently_dropped(tmp_path: Path) -> None:
    # Build an image-only scanned PDF with zero native text
    scan_img = np.full((600, 800, 3), 245, dtype=np.uint8)
    cv2.putText(scan_img, "SCANNED SCHEDULE", (60, 120), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (20, 20, 20), 2)
    img_path = tmp_path / "site_drawing.png"
    cv2.imwrite(str(img_path), scan_img)

    pdf_path = tmp_path / "scanned_annex.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_image(pymupdf.Rect(40, 40, 540, 740), filename=str(img_path))
    doc.save(str(pdf_path))
    doc.close()

    # 1. Direct PDF parser with empty/unavailable OCR must emit unreadable sentinel fragment
    runner = AdaptiveOcrRunner(engine=_OfflineEmptyOcrEngine())
    parsed = parse_pdf_document(
        pdf_path=pdf_path,
        document_id="doc-scan-1",
        tender_pack_id="pack-scan-1",
        workspace_id="ws-scan-1",
        ocr_enabled=True,
        ocr_runner=runner,
    )
    assert len(parsed.fragments) == 1
    assert parsed.fragments[0].ocr_quality.is_unreadable_suspect is True
    assert parsed.fragments[0].disposition_status == FragmentDisposition.UNRESOLVED
    assert "[UNREADABLE_SCAN_REGION" in parsed.fragments[0].original_text
    assert parsed.page_coverage[0].unreadable_region_count == 1
    assert parsed.page_coverage[0].fragment_count == 1

    # 2. Full IngestionPipeline on scanned PDF + drawing PNG marks both unreadable & non-empty
    app, settings = _make_migrated_app(tmp_path)
    with TestClient(app) as client:
        ws = client.post("/api/v1/workspaces", json={"slug": "ocr-ws", "name": "OCR Audit WS"}).json()
        tp = client.post(
            "/api/v1/tenders",
            json={"workspace_id": ws["id"], "title": "OCR Accounting Pack", "processing_profile": "balanced"},
        ).json()
        tid = tp["id"]
        assert (
            client.post(
                f"/api/v1/tenders/{tid}/documents",
                files={"file": ("scanned_annex.pdf", pdf_path.read_bytes(), "application/pdf")},
            ).status_code
            == 201
        )
        assert (
            client.post(
                f"/api/v1/tenders/{tid}/documents",
                files={"file": ("layout_HYD-09.png", img_path.read_bytes(), "image/png")},
            ).status_code
            == 201
        )

        with create_session_factory(app.state.db_engine)() as db:
            pack = db.get(TenderPack, tid)
            docs = list(db.query(Document).filter(Document.tender_pack_id == tid).all())
            assert pack is not None
            res = IngestionPipeline(settings, ocr_engine=_OfflineEmptyOcrEngine()).run_for_tender_pack(
                db, pack, docs, profile="balanced"
            )
            pdf_frags = res.document_index.fragments_for_document(
                next(d.document_id for d in res.document_index.list_documents() if d.original_filename.endswith(".pdf"))
            )
            img_frags = res.document_index.fragments_for_document(
                next(d.document_id for d in res.document_index.list_documents() if d.original_filename.endswith(".png"))
            )
            assert any(f.ocr_quality.is_unreadable_suspect for f in pdf_frags)
            assert any(f.ocr_quality.is_unreadable_suspect for f in img_frags)
            # Crucially, unreadable image sentinel must not embed filename tag like HYD-09 as a fake pump!
            reg = build_pump_registry(res.document_index, tender_id=tid)
            assert all("HYD-09" not in p.equipment_tags for p in reg.pumps)


def test_redteam_boq_merged_title_banners_and_unit_quantity_reconciliation(tmp_path: Path) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Schedule-B"
    # Merged 3-row banner header above actual BOQ headers
    ws.append(["Municipal Utility Authority - Pumping Package"] + [None] * 4)
    ws.merge_cells("A1:E1")
    ws.append(["Contract No. UTIL/2026/09 - Water Supply Works"] + [None] * 4)
    ws.merge_cells("A2:E2")
    ws.append([None] * 5)
    ws.append(["Item No.", "Description of item", "Unit", "Quantity", "Ref. DS"])
    ws.append(["A.1", "Supply of Centrifugal Transfer Pump Tag CTP-101, 220 m3/hr at 45 m head", "Nos", 3, "DS-01"])
    ws.append(["A.2", "Supply of DN 300 PN 16 double eccentric butterfly valve", "Nos", 4, None])
    ws.append(["A.3", "Supply and fabrication of DN 600 MS header pipe", "MT", 12.5, None])
    ws.append(["A.4", "Dismantling and removal of existing booster pump sets", "Lot", 1, None])

    xlsx_path = tmp_path / "boq_banner.xlsx"
    wb.save(str(xlsx_path))

    # Candidate discovery extracts table "Unit: Nos | Quantity: 3", rejects "Unit: MT | Quantity: 12.5"
    c_pump = discover_candidates("Item No.: A.1 | Description of item: Supply CTP-101 | Unit: Nos | Quantity: 3")
    assert c_pump.quantities and c_pump.quantities[0].total == 3
    c_pipe = discover_candidates("Item No.: A.3 | Description of item: Pipe | Unit: MT | Quantity: 12.5")
    assert c_pipe.quantities == []

    app, settings = _make_migrated_app(tmp_path)
    with TestClient(app) as client:
        w = client.post("/api/v1/workspaces", json={"slug": "boq-ws", "name": "BOQ WS"}).json()
        tp = client.post(
            "/api/v1/tenders",
            json={"workspace_id": w["id"], "title": "BOQ Banner Test", "processing_profile": "balanced"},
        ).json()
        tid = tp["id"]
        assert (
            client.post(
                f"/api/v1/tenders/{tid}/documents",
                files={
                    "file": (
                        "boq_banner.xlsx",
                        xlsx_path.read_bytes(),
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    )
                },
                data={"document_role": "boq_schedule"},
            ).status_code
            == 201
        )
        jr = client.post(f"/api/v1/tenders/{tid}/jobs", json={"profile": "balanced", "execution_mode": "run_extraction"})
        assert jr.status_code in (200, 201, 202)
        pumps = client.get(f"/api/v1/tenders/{tid}/pumps").json()["items"]
        ctp = [p for p in pumps if p["primary_tag"] == "CTP-101"]
        assert len(ctp) == 1
        assert ctp[0]["quantity_requested"] == 3
        assert ctp[0]["lifecycle_class"] == "new_equipment"
        # Butterfly valve / header pipe must NOT spawn "Unnamed Equipment"
        assert all(p["primary_tag"] != "Unnamed Equipment" for p in pumps)
        assert any(p["lifecycle_class"] == "dismantle" for p in pumps)


def test_redteam_role_classifier_alloy_cf8m_lph_and_unit_domain_guards() -> None:
    # 1. NIT body mentioning "Any corrigendum will be posted" must NOT become DocumentRole.CORRIGENDUM
    role, _ = classify_document_role(
        filename="Notice_Inviting_Tender_Vol1.pdf",
        detected_type="pdf",
        sample_text=(
            "NOTICE INVITING TENDER & TECHNICAL SPECIFICATION\n"
            "1.2 Bidders shall monitor the portal for any corrigendum prior to due date.\n"
            "3.1 Technical specification for API 610 centrifugal pumps and pump data sheets."
        ),
    )
    assert role != DocumentRole.CORRIGENDUM

    # 2. Alloy code "SS CF8M" must NOT extract "8 m" scalar
    alloy_sigs = discover_candidates("Sr.: 16 | Parameter: MOC - impeller | Requirement: SS CF8M (ASTM A743)")
    assert alloy_sigs.scalars == []

    # 3. LPH / L/h flow normalization works deterministically
    flow_cands = discover_candidates("Capacity: 0 - 300 LPH (adjustable)")
    assert flow_cands.ranges and flow_cands.ranges[0].raw_unit.upper() == "LPH"
    n_flow = normalize_measurement("300", "LPH", preferred_target_unit="m^3/h")
    assert n_flow.normalized_decimal is not None and float(n_flow.normalized_decimal) == 0.3

    # 4. EMD commercial conflict detector must ignore % and days clauses
    c1 = CommercialConditionModel(
        condition_id="c1",
        tender_id="t1",
        category=CommercialCategory.BID_BOND_EMD,
        criticality=CommercialCriticality.DEALBREAKER,
        criticality_reason="EMD",
        original_obligation="Additional security applies if bid is 15% below estimate; EMD is Rs. 12,00,000/-.",
        responsible_party="Bidder",
        required_action="Submit EMD",
        threshold=15,
        measurement_unit="%",
        normalized_threshold=15,
        normalized_unit="%",
    )
    c2 = CommercialConditionModel(
        condition_id="c2",
        tender_id="t1",
        category=CommercialCategory.BID_BOND_EMD,
        criticality=CommercialCriticality.HIGH,
        criticality_reason="EMD refund",
        original_obligation="Furnish EMD Rs. 12,00,000/-; unsuccessful EMD refunded within 30 days.",
        responsible_party="Authority",
        required_action="Refund EMD",
        threshold=30,
        measurement_unit="days",
        normalized_threshold=30,
        normalized_unit="days",
    )
    assert detect_commercial_conflicts([c1, c2]) == []


def test_redteam_tabular_corrigendum_and_driver_efficiency_isolation(tmp_path: Path) -> None:
    app, _settings = _make_migrated_app(tmp_path)

    # Synthetic Technical Spec + Data Sheets + Eligibility + Monthly Water pH table
    spec_doc = pymupdf.open()
    p1 = spec_doc.new_page()
    p1.insert_text(
        (50, 60),
        "TECHNICAL SPECIFICATION - PUMPING STATION PACKAGE\n"
        "Any corrigendum issued by the authority shall form part of the bid.\n\n"
        "Section 1.4 Critical Dates:\n"
        "Last date of bid submission: 10-08-2026, 15:00 hrs.\n\n"
        "Section 3.2 Technical capacity: Bidder shall have completed similar works during the last 7 years.\n\n"
        "Approved Makes: AlphaFlow Pumps / BetaMech Pumps.\n",
        fontsize=10,
    )
    p2 = spec_doc.new_page()
    p2.insert_text(
        (50, 60),
        "DATA SHEET DS-02: TRANSFER PUMP\n"
        "Tag Nos.: KWP-201, KWP-202\n"
        "Quantity: 2 Nos. (1 duty + 1 standby)\n"
        "Rated flow: 250 m3/h\n"
        "Rated head: 50 m\n"
        "Operating head range: 46 m to 54 m\n"
        "Minimum pump efficiency at rated duty: 82%\n"
        "Fluid handled: Filtered water, pH 7.2 (Month: Jan Lab Report) vs pH 7.4 (Month: Feb Lab Report)\n"
        "MOC - impeller: SS CF8M\n"
        "Motor efficiency: Not less than 95.0%\n\n"
        "DATA SHEET DS-04: CHEMICAL DOSING PUMP\n"
        "Tag Nos.: ADP-301\n"
        "Quantity: 1 No.\n"
        "Capacity: 0 - 200 LPH (adjustable)\n"
        "Differential head: 35 m\n",
        fontsize=10,
    )
    spec_bytes = spec_doc.tobytes()
    spec_doc.close()

    # Synthetic Corrigendum PDF containing tabular Original/Revised table
    corr_doc = pymupdf.open()
    cp = corr_doc.new_page()
    cp.insert_text((50, 50), "CORRIGENDUM NO. 1\nDate: 05-08-2026\n", fontsize=11)
    x0, y0, col_w = 40, 90, [40, 140, 160, 175]
    rows = [
        ["Sr.", "Reference", "Original provision", "Revised provision"],
        ["1", "Data Sheet DS-02 (KWP-201 to 202)", "Rated head: 50 m; Operating head range: 46 m to 54 m", "Rated head: 58 m; Operating head range: 54 m to 62 m"],
        ["2", "Data Sheet DS-04 (ADP-301)", "Capacity: 0 - 200 LPH", "Capacity: 0 - 300 LPH"],
        ["3", "Section 1.4 Critical Dates", "Last date of bid submission: 10-08-2026", "Last date of bid submission: 24-08-2026"],
    ]
    row_h = 40
    for r_i, row in enumerate(rows):
        cx = x0
        cy = y0 + r_i * row_h
        for c_i, cell in enumerate(row):
            rect = pymupdf.Rect(cx, cy, cx + col_w[c_i], cy + row_h)
            cp.draw_rect(rect, color=(0, 0, 0), width=0.5)
            cp.insert_textbox(pymupdf.Rect(rect.x0 + 3, rect.y0 + 3, rect.x1 - 3, rect.y1 - 3), cell, fontsize=8)
            cx += col_w[c_i]
    corr_bytes = corr_doc.tobytes()
    corr_doc.close()

    with TestClient(app) as client:
        w = client.post("/api/v1/workspaces", json={"slug": "corr-ws", "name": "Corrigendum WS"}).json()
        tp = client.post(
            "/api/v1/tenders",
            json={"workspace_id": w["id"], "title": "Tabular Corrigendum Audit", "processing_profile": "balanced"},
        ).json()
        tid = tp["id"]
        assert client.post(
            f"/api/v1/tenders/{tid}/documents",
            files={"file": ("Main_Spec.pdf", spec_bytes, "application/pdf")},
        ).status_code == 201
        assert client.post(
            f"/api/v1/tenders/{tid}/documents",
            files={"file": ("Corrigendum_01.pdf", corr_bytes, "application/pdf")},
        ).status_code == 201

        jr = client.post(f"/api/v1/tenders/{tid}/jobs", json={"profile": "balanced", "execution_mode": "run_extraction"})
        assert jr.status_code in (200, 201, 202)
        pumps = client.get(f"/api/v1/tenders/{tid}/pumps").json()["items"]
        tags = {p["primary_tag"] for p in pumps}
        assert {"KWP-201", "ADP-301"}.issubset(tags)
        assert "AlphaFlow Pumps" not in tags and "BetaMech Pumps" not in tags

        kwp = next(p for p in pumps if p["primary_tag"] == "KWP-201")
        assert kwp["quantity_requested"] == 2
        kwp_detail = client.get(f"/api/v1/tenders/{tid}/pumps/{kwp['id']}").json()
        kwp_reqs = {r["parameter_key"]: r for r in kwp_detail["requirements"] if r["effective_status"] == "effective"}
        assert kwp_reqs["differential_head"]["normalized_value_float"] == 58.0

        eng = client.get(f"/api/v1/tenders/{tid}/engineering/report")
        assert eng.status_code == 200
        eng_json = eng.json()
        assert eng_json["definite_contradictions_count"] == 0
        contradictions = [
            f
            for f in eng_json["findings"]
            if "contradiction" in str(f.get("finding_type", "")).lower() or f.get("severity") == "critical"
        ]
        assert contradictions == []

        zl = client.get(f"/api/v1/tenders/{tid}/zero-loss/report")
        assert zl.status_code == 200

        comp = client.get(f"/api/v1/tenders/{tid}/compliance/report")
        assert comp.status_code == 200
        assert comp.json()["commercial_conflicts"] == []
