"""Phase 3 synthetic end-to-end ingestion tests across PDF, XLSX, PNG/JPG drawings, and ZIP packs."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import cv2
import numpy as np
import openpyxl
import pymupdf
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from axiom.core.config import Settings
from axiom.documents.fragments import FragmentDisposition, FragmentType
from axiom.ingestion.image_parser import parse_image_document
from axiom.ingestion.ocr_adapter import AdaptiveOcrRunner, OcrEngineRunResult, OcrTextDetection
from axiom.ingestion.pdf_parser import parse_pdf_document
from axiom.ingestion.pipeline import IngestionPipeline
from axiom.ingestion.spreadsheet_parser import parse_spreadsheet_document
from axiom.main import create_app
from axiom.persistence.database import create_session_factory
from axiom.persistence.models import Document, TenderPack


def _make_app(tmp_path: Path):
    db_path = tmp_path / "phase3.db"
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
        worker_concurrency=2,
    )
    return create_app(settings), settings


def _build_synthetic_multi_pdf(pdf_path: Path) -> None:
    """Create 3-page PDF: multi-column digital + mixed scan/header + pure scanned page."""
    doc = pymupdf.open()

    # Page 1: repeated header/footer + 2-column layout + bordered table
    p1 = doc.new_page(width=595, height=842)
    p1.insert_text((40, 35), "ACME REFINERY TENDER SPEC  Page 1 of 3", fontsize=9)
    p1.insert_text((40, 80), "1.0 GENERAL PUMP REQUIREMENTS", fontsize=14)
    p1.insert_text((40, 120), "Left column clause 1.1: API 610 heavy duty pumps.", fontsize=10)
    p1.insert_text((40, 150), "Left column clause 1.2: NPSHa shall exceed NPSHr.", fontsize=10)
    p1.insert_text((320, 120), "Right column clause 1.3: Motor IP55 TEFC.", fontsize=10)
    p1.insert_text((320, 150), "Right column clause 1.4: Hydrotest 1.5x MAWP.", fontsize=10)
    # Draw simple bordered table grid
    p1.draw_rect(pymupdf.Rect(40, 220, 520, 280))
    p1.draw_line((40, 250), (520, 250))
    p1.draw_line((220, 220), (220, 280))
    p1.insert_text((50, 240), "Pump Tag", fontsize=10)
    p1.insert_text((230, 240), "Rated Flow", fontsize=10)
    p1.insert_text((50, 270), "P-101A/B", fontsize=10)
    p1.insert_text((230, 270), "250 m3/h", fontsize=10)
    p1.insert_text((40, 810), "Confidential RFQ-990", fontsize=9)

    # Page 2: repeated header/footer + small native text + dominant embedded scan image (mixed!)
    p2 = doc.new_page(width=595, height=842)
    p2.insert_text((40, 35), "ACME REFINERY TENDER SPEC  Page 2 of 3", fontsize=9)
    scan_img = np.full((500, 450, 3), 240, dtype=np.uint8)
    cv2.putText(scan_img, "SCANNED PUMP CURVE NOTE", (20, 100), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (20, 20, 20), 2)
    _, png_bytes = cv2.imencode(".png", scan_img)
    p2.insert_image(pymupdf.Rect(40, 80, 550, 760), stream=png_bytes.tobytes())
    p2.insert_text((40, 810), "Confidential RFQ-990", fontsize=9)

    # Page 3: repeated header/footer + pure image scan (no native body text)
    p3 = doc.new_page(width=595, height=842)
    p3.insert_text((40, 35), "ACME REFINERY TENDER SPEC  Page 3 of 3", fontsize=9)
    p3.insert_image(pymupdf.Rect(40, 80, 550, 760), stream=png_bytes.tobytes())
    p3.insert_text((40, 810), "Confidential RFQ-990", fontsize=9)

    doc.save(str(pdf_path))
    doc.close()


def _build_synthetic_workbook(xlsx_path: Path) -> None:
    """Create multi-sheet XLSX with merged headers, formulas (cached & uncached), hidden & superseded sheets."""
    wb = openpyxl.Workbook()

    # Sheet 1: Active Equipment Schedule with 2-row merged header + formula without cached value + comment
    ws1 = wb.active
    ws1.title = "Pump Schedule"
    ws1["A1"] = "CORRIGENDUM REV 2 - PUMP SCHEDULE"
    ws1.merge_cells("B2:C2")
    ws1["A2"] = "Tag"
    ws1["B2"] = "Hydraulic Duty"
    ws1["A3"] = "Tag"
    ws1["B3"] = "Flow (m3/h)"
    ws1["C3"] = "Total Power (kW)"
    ws1["A4"] = "P-101A"
    ws1["B4"] = 250
    ws1["B4"].number_format = "#,##0.0"
    ws1["C4"] = "=B4*0.25"  # No cached value written by openpyxl -> must be marked unresolved!
    ws1["A4"].comment = openpyxl.comments.Comment("1 Duty + 1 Standby required", "ProcessEng")

    # Sheet 2: Superseded sheet detected via internal textual evidence (not sheet filename!)
    ws2 = wb.create_sheet("Sheet_Data_02")
    ws2["A1"] = "SUPERSEDED BY REV 2 - DO NOT USE FOR BIDDING"
    ws2["A2"] = "Tag"
    ws2["B2"] = "Flow (m3/h)"
    ws2["A3"] = "P-101A"
    ws2["B3"] = 180

    # Sheet 3: Hidden informational sheet
    ws3 = wb.create_sheet("Notes_Internal")
    ws3.sheet_state = "hidden"
    ws3["A1"] = "Reference Only Abbreviations"
    ws3["A2"] = "Term"
    ws3["B2"] = "Definition"
    ws3["A3"] = "TDH"
    ws3["B3"] = "Total Dynamic Head"

    wb.save(str(xlsx_path))
    wb.close()


class _DrawingAndScanOcrEngine:
    engine_name = "synthetic_drawing_ocr"

    def recognize(self, image_bgr: np.ndarray) -> OcrEngineRunResult:
        h, w = image_bgr.shape[:2]
        if w < 300:
            return OcrEngineRunResult(
                detections=[
                    OcrTextDetection(
                        text="BLURRY NOTE",
                        confidence=0.31,
                        bbox_px=(5.0, 5.0, float(max(10, w - 5)), float(max(10, h - 5))),
                    )
                ],
                engine_name=self.engine_name,
            )
        if w >= 900:  # Engineering drawing image
            return OcrEngineRunResult(
                detections=[
                    OcrTextDetection(text="P-101A", confidence=0.95, bbox_px=(200, 200, 310, 240)),
                    OcrTextDetection(text="150 mm ANSI 300#", confidence=0.92, bbox_px=(215, 250, 390, 285)),
                    OcrTextDetection(text="P-999B", confidence=0.94, bbox_px=(510, 200, 610, 240)),
                    OcrTextDetection(text="50 bar", confidence=0.90, bbox_px=(365, 205, 455, 240)),
                    OcrTextDetection(text="DWG-GA-001 REV B", confidence=0.88, bbox_px=(720, 620, 960, 670)),
                    OcrTextDetection(text="BLURRY NOTE", confidence=0.31, bbox_px=(100, 600, 260, 635)),
                ],
                engine_name=self.engine_name,
            )
        return OcrEngineRunResult(
            detections=[
                OcrTextDetection(
                    text="OCR EXTRACTED: MAX WORKING PRESSURE 25 BARG",
                    confidence=0.89,
                    bbox_px=(30, 50, max(120, w - 30), 110),
                )
            ],
            engine_name=self.engine_name,
        )


def test_pdf_parser_multicolumn_headers_tables_and_mixed_ocr(tmp_path: Path) -> None:
    pdf_path = tmp_path / "multi.pdf"
    _build_synthetic_multi_pdf(pdf_path)

    runner = AdaptiveOcrRunner(engine=_DrawingAndScanOcrEngine())
    parsed = parse_pdf_document(
        pdf_path=pdf_path,
        document_id="doc-pdf",
        tender_pack_id="pack-1",
        workspace_id="ws-1",
        ocr_enabled=True,
        ocr_runner=runner,
    )
    assert parsed.page_count == 3
    # Page 1 digital (no OCR), Pages 2 & 3 mixed/scanned (OCR triggered!)
    cov_by_page = {c.page_number: c for c in parsed.page_coverage}
    assert cov_by_page[1].page_mode == "digital"
    assert cov_by_page[1].ocr_used is False
    assert cov_by_page[2].needs_ocr if hasattr(cov_by_page[2], "needs_ocr") else cov_by_page[2].ocr_used is True
    assert cov_by_page[3].ocr_used is True

    # Verify multi-column order on Page 1: Left clauses come before Right clauses
    p1_texts = [f.original_text for f in parsed.fragments if f.page_number == 1]
    joined_p1 = "\n".join(p1_texts)
    assert joined_p1.index("Left column clause 1.2") < joined_p1.index("Right column clause 1.3")

    # Repeated headers/footers across all 3 pages classified as HEADER/FOOTER
    header_footer = [
        f for f in parsed.fragments if f.fragment_type in {FragmentType.HEADER, FragmentType.FOOTER}
    ]
    assert len(header_footer) >= 4
    # Table row extracted from Page 1
    assert any(f.fragment_type == FragmentType.TABLE_ROW and "P-101A/B" in f.original_text for f in parsed.fragments)
    # OCR text captured on Page 2 despite native header/footer
    assert any(f.page_number == 2 and "25 BARG" in f.original_text for f in parsed.fragments)


def test_spreadsheet_parser_preserves_merged_unresolved_formulas_and_superseded(tmp_path: Path) -> None:
    xlsx_path = tmp_path / "schedule.xlsx"
    _build_synthetic_workbook(xlsx_path)

    parsed = parse_spreadsheet_document(
        xlsx_path=xlsx_path,
        document_id="doc-xlsx",
        tender_pack_id="pack-1",
        workspace_id="ws-1",
    )
    assert parsed.sheet_count == 3
    cov_map = {c.sheet_name: c for c in parsed.sheet_coverage}

    assert cov_map["Pump Schedule"].sheet_status == "active"
    assert cov_map["Pump Schedule"].unresolved_formula_count == 1
    assert cov_map["Sheet_Data_02"].sheet_status == "superseded"
    assert cov_map["Notes_Internal"].is_hidden is True

    # Formula without cached value must be marked unresolved, never guessed
    p101_frags = [
        f for f in parsed.fragments if f.sheet_name == "Pump Schedule" and "P-101A" in f.original_text
    ]
    assert any("<UNRESOLVED_FORMULA: =B4*0.25>" in f.original_text for f in p101_frags)

    # Superseded sheet fragments must be marked SUPERSEDED
    sup_frags = [f for f in parsed.fragments if f.sheet_name == "Sheet_Data_02"]
    assert all(f.disposition_status == FragmentDisposition.SUPERSEDED for f in sup_frags)

    # Comment preserved as footnote
    assert any(f.fragment_type == FragmentType.FOOTNOTE and "1 Standby" in f.original_text for f in parsed.fragments)


def test_engineering_image_parser_spatial_association_and_ambiguity(tmp_path: Path) -> None:
    img_path = tmp_path / "ga_drawing.png"
    canvas = np.full((700, 1000, 3), 255, dtype=np.uint8)
    cv2.rectangle(canvas, (550, 500), (990, 690), (0, 0, 0), 2)
    cv2.imwrite(str(img_path), canvas)

    runner = AdaptiveOcrRunner(engine=_DrawingAndScanOcrEngine())
    parsed = parse_image_document(
        image_path=img_path,
        document_id="doc-img",
        tender_pack_id="pack-1",
        workspace_id="ws-1",
        ocr_runner=runner,
    )
    assert parsed.width == 1000 and parsed.height == 700
    assert parsed.drawing_coverage.spatial_node_count == 6
    # "150 mm ANSI 300#" is close & unambiguous to P-101A, while "50 bar" sits equidistantly between P-101A and P-999B
    all_rels = [rel for frag in parsed.fragments for rel in frag.drawing_spatial_relations]
    assert len(all_rels) >= 1
    assert any(w.code == "ambiguous_drawing_proximity" for w in parsed.warnings)
    assert any(w.code == "unreadable_drawing_regions" for w in parsed.warnings)
    assert any(f.fragment_type == FragmentType.TITLE_BLOCK for f in parsed.fragments)


def test_end_to_end_zip_dedup_pipeline_cache_and_api_exposure(tmp_path: Path) -> None:
    app, settings = _make_app(tmp_path)

    pdf_path = tmp_path / "spec.pdf"
    _build_synthetic_multi_pdf(pdf_path)
    xlsx_path = tmp_path / "boq.xlsx"
    _build_synthetic_workbook(xlsx_path)

    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w") as zf:
        zf.write(pdf_path, arcname="01_Technical_Spec.pdf")
        zf.write(xlsx_path, arcname="02_BOQ_Schedule.xlsx")
        zf.write(xlsx_path, arcname="duplicate_copy/02_BOQ_Schedule_Copy.xlsx")
        zf.writestr("03_Corrigendum.txt", b"Corrigendum No. 1: Rated speed 2950 RPM.")

    with TestClient(app) as client:
        tender = client.post(
            "/api/v1/tenders",
            json={"title": "Phase 3 Full Zip Pack", "processing_profile": "balanced"},
        ).json()
        tender_id = tender["id"]

        # Batch upload ZIP archive -> deduplicates duplicate XLSX inside ZIP!
        batch_res = client.post(
            f"/api/v1/tenders/{tender_id}/documents/batch",
            files=[("files", ("tender_pack.zip", zip_buf.getvalue(), "application/zip"))],
        )
        assert batch_res.status_code == 201
        body = batch_res.json()
        assert len(body["created_documents"]) == 3
        assert len(body["deduplicated_document_ids"]) == 1

        # Run ingestion pipeline directly via pipeline (with synthetic OCR engine for deterministic offline test)
        with create_session_factory(app.state.db_engine)() as db:
            pack = db.get(TenderPack, tender_id)
            assert pack is not None
            docs = list(db.query(Document).filter(Document.tender_pack_id == tender_id).all())

            pipeline = IngestionPipeline(settings, ocr_engine=_DrawingAndScanOcrEngine())
            res1 = pipeline.run_for_tender_pack(db, pack, docs, profile="balanced")
            assert res1.cache_misses == 3
            assert res1.cache_hits == 0
            assert res1.coverage_manifest["total_fragments"] > 5

            # Second run hits content-addressed cache for all 3 documents!
            res2 = pipeline.run_for_tender_pack(db, pack, docs, profile="balanced")
            assert res2.cache_hits == 3
            assert res2.cache_misses == 0

        # Verify persisted fragments and metrics via FastAPI endpoints
        docs_list = client.get(f"/api/v1/tenders/{tender_id}/documents").json()
        assert docs_list["total"] == 3
        txt_doc = next(d for d in docs_list["items"] if d["detected_type"] == "txt")
        assert txt_doc["document_role"] == "corrigendum"

        frags_res = client.get(f"/api/v1/tenders/{tender_id}/documents/{txt_doc['id']}/fragments")
        assert frags_res.status_code == 200
        assert "2950 RPM" in frags_res.json()["items"][0]["raw_text"]

        metrics_res = client.get(f"/api/v1/tenders/{tender_id}/metrics")
        assert metrics_res.status_code == 200
        assert len(metrics_res.json()["jobs"]) == 2


def test_api_jobs_endpoint_runs_ingestion_and_surfaces_status(tmp_path: Path) -> None:
    app, _ = _make_app(tmp_path)
    xlsx_path = tmp_path / "api_schedule.xlsx"
    _build_synthetic_workbook(xlsx_path)

    with TestClient(app) as client:
        tender = client.post(
            "/api/v1/tenders",
            json={"title": "API Sync Ingestion Pack", "processing_profile": "fast"},
        ).json()
        tender_id = tender["id"]

        up = client.post(
            f"/api/v1/tenders/{tender_id}/documents/batch",
            files=[
                ("files", ("schedule.xlsx", xlsx_path.read_bytes(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")),
                ("files", ("notes.txt", b"Technical Specification: Centrifugal Pump P-501", "text/plain")),
            ],
        )
        assert up.status_code == 201
        assert len(up.json()["created_documents"]) == 2

        job_res = client.post(
            f"/api/v1/tenders/{tender_id}/jobs",
            json={"profile": "fast", "trigger_type": "initial", "execution_mode": "run_ingestion"},
        )
        assert job_res.status_code == 202
        job_data = job_res.json()
        assert job_data["status"] in {"completed", "completed_with_warnings"}
        assert job_data["telemetry_json"]["coverage_manifest"]["total_documents"] == 2
        assert job_data["telemetry_json"]["coverage_manifest"]["total_fragments"] >= 4

        docs = client.get(f"/api/v1/tenders/{tender_id}/documents").json()["items"]
        assert all(d["status"] in {"canonicalized", "degraded"} for d in docs)
        assert all(d["metadata_json"]["fragment_count"] >= 1 for d in docs)

