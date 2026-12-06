"""Phase 3 tests: security guards (ZIP traversal/symlinks/bombs/MZ), adaptive preprocessing, and OCR."""

from __future__ import annotations

import io
import stat
import zipfile
from pathlib import Path

import cv2
import numpy as np
import pytest

from axiom.core.config import Settings
from axiom.core.errors import StorageSecurityError
from axiom.ingestion.archive_handler import extract_safe_tender_archive
from axiom.ingestion.mime_detector import inspect_magic_and_mime
from axiom.ingestion.ocr_adapter import (
    AdaptiveOcrRunner,
    OcrEngineRunResult,
    OcrTextDetection,
    RapidOcrEngine,
)
from axiom.ingestion.preprocessing import inspect_image_profile, preprocess_region
from axiom.ingestion.quality_assessor import assess_native_pdf_page


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        database_url=f"sqlite:///{(tmp_path / 'sec.db').as_posix()}",
        storage_location=tmp_path / "storage",
        cache_location=tmp_path / "cache",
        export_location=tmp_path / "exports",
    )


def test_magic_detector_blocks_spoofed_executables() -> None:
    with pytest.raises(StorageSecurityError):
        inspect_magic_and_mime("innocent_datasheet.pdf", b"MZ\x90\x00\x03\x00\x00\x00")

    with pytest.raises(StorageSecurityError):
        inspect_magic_and_mime("script.txt", b"#!/bin/sh\nrm -rf /\n")


def test_archive_handler_blocks_traversal_symlinks_nesting_and_bombs(tmp_path: Path) -> None:
    cfg = _settings(tmp_path)

    # 1. Path traversal inside ZIP
    buf_trav = io.BytesIO()
    with zipfile.ZipFile(buf_trav, "w") as zf:
        zf.writestr("../../outside.txt", b"escape")
    with pytest.raises(StorageSecurityError, match="traversal"):
        extract_safe_tender_archive(buf_trav.getvalue(), settings=cfg)

    # 2. Symlink entry inside ZIP
    buf_sym = io.BytesIO()
    with zipfile.ZipFile(buf_sym, "w") as zf:
        zi = zipfile.ZipInfo("spec_link.pdf")
        zi.external_attr = (stat.S_IFLNK | 0o777) << 16
        zf.writestr(zi, b"/etc/passwd")
    with pytest.raises(StorageSecurityError, match="Symbolic link"):
        extract_safe_tender_archive(buf_sym.getvalue(), settings=cfg)

    # 3. Excessive nested ZIP depth
    def _wrap_zip(inner: bytes, name: str) -> bytes:
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as zf:
            zf.writestr(name, inner)
        return b.getvalue()

    nested = _wrap_zip(_wrap_zip(_wrap_zip(b"hello", "a.txt"), "l2.zip"), "l1.zip")
    with pytest.raises(StorageSecurityError, match="nesting depth"):
        extract_safe_tender_archive(nested, settings=cfg, max_depth=1)

    # 4. High compression ratio ZIP bomb (>100x on >1MB payload)
    buf_bomb = io.BytesIO()
    with zipfile.ZipFile(buf_bomb, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("huge.txt", b"A" * 2_500_000)
    with pytest.raises(StorageSecurityError, match="ZIP bomb"):
        extract_safe_tender_archive(buf_bomb.getvalue(), settings=cfg, max_compression_ratio=50.0)


def test_quality_assessor_handles_mixed_and_corrupted_pages() -> None:
    # Small native header/footer + 80% raster scan MUST require OCR
    mixed = assess_native_pdf_page(
        page_number=1,
        text="Confidential Tender Spec\nPage 1 of 12",
        image_coverage_ratio=0.82,
    )
    assert mixed.page_mode == "hybrid_needs_ocr"
    assert mixed.needs_ocr is True

    # Corrupted CID font tokens must trigger OCR
    cid = assess_native_pdf_page(
        page_number=2,
        text="(cid:12)(cid:44)(cid:19) (cid:8) (cid:9)",
        image_coverage_ratio=0.0,
        has_drawings_or_vectors=True,
    )
    assert cid.needs_ocr is True

    # Full digital page without dominant scan skips OCR
    digital = assess_native_pdf_page(
        page_number=3,
        text=" ".join(["centrifugal pump discharge flange rating ANSI 300"] * 25),
        image_coverage_ratio=0.05,
    )
    assert digital.page_mode == "digital"
    assert digital.needs_ocr is False


class _EscalationTestOcrEngine:
    engine_name = "synthetic_test_ocr"

    def recognize(self, image_bgr: np.ndarray) -> OcrEngineRunResult:
        h, w = image_bgr.shape[:2]
        # Narrow smudged crop stays unreadable; medium upscaled line recovers high confidence
        if w < 300 and h < 200:
            return OcrEngineRunResult(
                detections=[
                    OcrTextDetection(
                        text="???",
                        confidence=0.28,
                        bbox_px=(2.0, 2.0, float(max(8, w - 2)), float(max(8, h - 2))),
                    )
                ],
                engine_name=self.engine_name,
            )
        if w < 600 and h < 250:
            return OcrEngineRunResult(
                detections=[
                    OcrTextDetection(
                        text="TAG P-101 FLOW 125.5 m3/h",
                        confidence=0.91,
                        bbox_px=(5.0, 5.0, float(max(10, w - 5)), float(max(10, h - 5))),
                    )
                ],
                engine_name=self.engine_name,
            )
        return OcrEngineRunResult(
            detections=[
                OcrTextDetection(
                    text="TAG P-101 FLOW 125 5 m3/h",
                    confidence=0.58,
                    bbox_px=(40.0, 60.0, 240.0, 95.0),
                ),
                OcrTextDetection(
                    text="???",
                    confidence=0.25,
                    bbox_px=(40.0, 120.0, 140.0, 145.0),
                ),
            ],
            engine_name=self.engine_name,
        )


def test_adaptive_preprocessing_coordinate_inversion_and_escalation() -> None:
    # Low-contrast synthetic scan vs engineering drawing choose distinct profiles
    low_contrast = np.full((600, 800, 3), 130, dtype=np.uint8)
    cv2.putText(low_contrast, "P-101 125.5 m3/h", (50, 100), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (95, 95, 95), 2)
    prof_scan = inspect_image_profile(low_contrast, is_drawing_hint=False)
    assert prof_scan.recommended_profile == "low_contrast_scan"

    drawing = np.full((800, 1200, 3), 255, dtype=np.uint8)
    cv2.line(drawing, (100, 100), (1100, 100), (0, 0, 0), 1)
    cv2.line(drawing, (100, 100), (100, 700), (0, 0, 0), 1)
    prof_draw = inspect_image_profile(drawing, is_drawing_hint=True)
    assert prof_draw.recommended_profile == "engineering_drawing"

    # Rotation + crop inverse mapping returns exact pixel bounds inside original image
    prep = preprocess_region(
        drawing,
        profile="engineering_drawing",
        crop_bbox=(100, 50, 700, 450),
        rotation_ccw_deg=90,
        upscale_factor=2.0,
    )
    assert prep.coord_map is not None
    mapped = prep.coord_map.map_bbox_to_original(20.0, 20.0, 120.0, 80.0)
    assert 100.0 <= mapped.x0 < mapped.x1 <= 700.0
    assert 50.0 <= mapped.y0 < mapped.y1 <= 450.0

    # Progressive escalation retries low-confidence line & tracks unreadable regions
    runner = AdaptiveOcrRunner(engine=_EscalationTestOcrEngine(), dpi_base=150, dpi_forensic=300)
    out = runner.process_image(low_contrast, page_number=1, is_drawing=False, enable_escalation=True)
    assert out.escalations_performed >= 1
    assert any(ln.retry_escalated and "125.5" in ln.text for ln in out.lines)
    assert len(out.unreadable_regions) >= 1


def test_rapidocr_reads_real_decimal_label() -> None:
    import cv2
    import pytest

    pytest.importorskip("rapidocr")
    pytest.importorskip("onnxruntime")
    image = np.full((160, 600, 3), 255, dtype=np.uint8)
    cv2.putText(image, "Rated head 42.7 m", (15, 105), 0, 1.7, (0, 0, 0), 3)
    result = RapidOcrEngine().recognize(image)
    assert result.degraded_reason is None
    assert any("42.7" in detection.text for detection in result.detections)
    for detection in result.detections:
        x0, y0, x1, y1 = detection.bbox_px
        assert 0 <= x0 < x1 <= 600
        assert 0 <= y0 < y1 <= 160
