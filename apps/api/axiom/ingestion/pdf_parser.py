"""Streaming PDF parser combining PyMuPDF, selective pdfplumber, layout analysis, and adaptive OCR."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pymupdf

from axiom.documents.coordinates import BoundingBox, TextSpanOffset
from axiom.documents.fragments import (
    CanonicalFragment,
    FragmentDisposition,
    FragmentType,
    NeighborReferences,
)
from axiom.documents.models import IngestionWarning, OcrQualityIndicators
from axiom.documents.table_models import CanonicalTable
from axiom.ingestion.layout_analyzer import RawTextBlock, order_and_classify_blocks
from axiom.ingestion.ocr_adapter import AdaptiveOcrRunner
from axiom.ingestion.quality_assessor import NativePageAssessment, assess_native_pdf_page
from axiom.ingestion.table_extractor import extract_tables_from_pdf_page
from axiom.security.prompt_guard import scan_untrusted_text_flags

PARSER_VERSION = "axiom-pdf-v2"


@dataclass(slots=True)
class PageCoverageRecord:
    page_number: int
    page_mode: str
    ocr_used: bool
    fragment_count: int
    table_count: int
    unreadable_region_count: int
    warnings: list[str] = field(default_factory=list)


@dataclass(slots=True)
class ParsedPdfOutput:
    page_count: int
    fragments: list[CanonicalFragment]
    tables: list[CanonicalTable]
    page_coverage: list[PageCoverageRecord]
    warnings: list[IngestionWarning]
    sample_text: str


def _render_fitz_page_bgr(page: pymupdf.Page, dpi: int) -> np.ndarray:
    """Render a PDF page to BGR numpy array and promptly release PyMuPDF Pixmap."""
    pix = page.get_pixmap(dpi=dpi, alpha=False)
    try:
        arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
        if pix.n == 3:
            return cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)
        return cv2.cvtColor(arr, cv2.COLOR_GRAY2BGR)
    finally:
        pix = None


def _compute_image_coverage_ratio(page: pymupdf.Page, page_area: float) -> float:
    if page_area <= 0:
        return 0.0
    covered = 0.0
    try:
        for img_info in page.get_image_info(xrefs=False):
            bbox = img_info.get("bbox")
            if not bbox or len(bbox) != 4:
                continue
            w = max(0.0, float(bbox[2]) - float(bbox[0]))
            h = max(0.0, float(bbox[3]) - float(bbox[1]))
            covered += w * h
    except Exception:
        return 0.0
    return min(1.0, covered / page_area)


def _extract_native_blocks_from_page(page: pymupdf.Page, page_number: int) -> tuple[list[RawTextBlock], str]:
    page_w = max(1.0, float(page.rect.width))
    page_h = max(1.0, float(page.rect.height))
    text_dict = page.get_text("dict")
    blocks: list[RawTextBlock] = []
    text_parts: list[str] = []

    for blk in text_dict.get("blocks", []):
        if blk.get("type", 0) != 0:
            continue
        lines_text: list[str] = []
        font_sizes: list[float] = []
        bold_hits = 0
        span_total = 0
        rotated_hits = 0

        for line in blk.get("lines", []):
            line_dir = line.get("dir", (1.0, 0.0))
            if abs(float(line_dir[0])) < 0.7:
                rotated_hits += 1
            spans_str: list[str] = []
            for span in line.get("spans", []):
                txt = str(span.get("text", ""))
                if not txt:
                    continue
                spans_str.append(txt)
                font_sizes.append(float(span.get("size", 10.0)))
                flags = int(span.get("flags", 0))
                font_name = str(span.get("font", "")).lower()
                if (flags & 16) or "bold" in font_name:
                    bold_hits += 1
                span_total += 1
            joined_line = "".join(spans_str).strip()
            if joined_line:
                lines_text.append(joined_line)

        block_text = "\n".join(lines_text).strip()
        if not block_text:
            continue

        bx0, by0, bx1, by1 = blk.get("bbox", (0.0, 0.0, page_w, page_h))
        bx0_c = max(0.0, float(bx0))
        by0_c = max(0.0, float(by0))
        bx1_c = max(bx0_c, min(page_w, float(bx1)))
        by1_c = max(by0_c, min(page_h, float(by1)))

        blocks.append(
            RawTextBlock(
                page_number=page_number,
                text=block_text,
                bbox=BoundingBox(
                    x0=round(bx0_c, 2),
                    y0=round(by0_c, 2),
                    x1=round(bx1_c, 2),
                    y1=round(by1_c, 2),
                    unit="pt",
                    page_width=page_w,
                    page_height=page_h,
                ),
                avg_font_size=(sum(font_sizes) / len(font_sizes)) if font_sizes else 10.0,
                is_bold=bool(span_total > 0 and bold_hits / span_total >= 0.5),
                is_rotated=(rotated_hits > 0),
            )
        )
        text_parts.append(block_text)

    return blocks, "\n".join(text_parts)


def parse_pdf_document(
    *,
    pdf_path: Path,
    document_id: str,
    tender_pack_id: str,
    workspace_id: str,
    max_pages: int = 500,
    ocr_enabled: bool = True,
    ocr_runner: AdaptiveOcrRunner | None = None,
    dpi_base: int = 150,
    dpi_forensic: int = 300,
    enable_escalation: bool = True,
    timeout_seconds: float | None = None,
) -> ParsedPdfOutput:
    """Stream and parse a digital, scanned, or mixed PDF into canonical fragments and tables."""
    started = time.monotonic()
    warnings: list[IngestionWarning] = []
    all_tables: list[CanonicalTable] = []
    page_assessments: dict[int, NativePageAssessment] = {}
    native_pages_blocks: dict[int, list[RawTextBlock]] = {}
    ocr_pages_lines: dict[int, tuple[OcrQualityIndicators, list[Any]]] = {}
    sample_chunks: list[str] = []

    runner = ocr_runner or AdaptiveOcrRunner(dpi_base=dpi_base, dpi_forensic=dpi_forensic)

    with pymupdf.open(str(pdf_path)) as doc:
        total_pages = len(doc)
        if total_pages > max_pages:
            warnings.append(
                IngestionWarning(
                    code="pdf_page_limit_truncated",
                    severity="warning",
                    message=f"PDF has {total_pages} pages; truncated at configured limit {max_pages}.",
                )
            )
        process_pages = min(total_pages, max_pages)

        for idx in range(process_pages):
            if timeout_seconds is not None and (time.monotonic() - started) > timeout_seconds:
                warnings.append(
                    IngestionWarning(
                        code="pdf_processing_timeout",
                        severity="warning",
                        message=f"PDF parsing aborted at page {idx + 1} after exceeding {timeout_seconds:.1f}s timeout.",
                        page_number=idx + 1,
                    )
                )
                break
            page_num = idx + 1
            page = doc[idx]
            page_area = max(1.0, float(page.rect.width) * float(page.rect.height))
            raw_blocks, plain_text = _extract_native_blocks_from_page(page, page_num)
            if plain_text and len(sample_chunks) < 8:
                sample_chunks.append(plain_text[:1500])

            img_ratio = _compute_image_coverage_ratio(page, page_area)
            has_vectors = bool(page.get_drawings())
            assessment = assess_native_pdf_page(
                page_number=page_num,
                text=plain_text,
                image_coverage_ratio=img_ratio,
                has_drawings_or_vectors=has_vectors,
            )
            page_assessments[page_num] = assessment
            native_pages_blocks[page_num] = raw_blocks

            # Extract digital tables when native text exists
            if assessment.word_count >= 4:
                page_tables = extract_tables_from_pdf_page(
                    fitz_page=page,
                    pdf_path=str(pdf_path),
                    document_id=document_id,
                    tender_pack_id=tender_pack_id,
                    page_number=page_num,
                )
                all_tables.extend(page_tables)

            # Adaptive OCR ONLY when native extraction is insufficient
            if assessment.needs_ocr:
                if not ocr_enabled:
                    warnings.append(
                        IngestionWarning(
                            code="ocr_disabled_for_scanned_page",
                            severity="warning",
                            message=f"Page {page_num} requires OCR ({assessment.page_mode}), but OCR is disabled.",
                            page_number=page_num,
                        )
                    )
                else:
                    render_dpi = dpi_forensic if assessment.page_mode == "scanned" and enable_escalation else dpi_base
                    img_bgr = _render_fitz_page_bgr(page, dpi=render_dpi)
                    try:
                        ocr_out = runner.process_image(
                            img_bgr,
                            page_number=page_num,
                            is_drawing=(img_ratio >= 0.7 and has_vectors),
                            enable_escalation=enable_escalation,
                            dpi_current=render_dpi,
                        )
                    finally:
                        del img_bgr

                    for w_msg in ocr_out.warnings:
                        warnings.append(
                            IngestionWarning(
                                code="ocr_degraded",
                                severity="warning",
                                message=w_msg,
                                page_number=page_num,
                            )
                        )
                    if ocr_out.unreadable_regions:
                        warnings.append(
                            IngestionWarning(
                                code="unreadable_page_regions",
                                severity="warning",
                                message=f"Page {page_num} has {len(ocr_out.unreadable_regions)} low-confidence/unreadable region(s).",
                                page_number=page_num,
                            )
                        )
                    ocr_pages_lines[page_num] = (ocr_out.quality, ocr_out.lines)
                    if ocr_out.lines and len(sample_chunks) < 8:
                        sample_chunks.append(" ".join(ln.text for ln in ocr_out.lines)[:1500])

    # Multi-column layout + repeated header/footer + heading hierarchy analysis
    analyzed_native = order_and_classify_blocks(native_pages_blocks)

    fragments: list[CanonicalFragment] = []
    page_coverage: list[PageCoverageRecord] = []

    tables_by_page: dict[int, list[CanonicalTable]] = {}
    for tbl in all_tables:
        tables_by_page.setdefault(tbl.page_number, []).append(tbl)

    for page_num in sorted(page_assessments):
        assessment = page_assessments[page_num]
        page_frags: list[CanonicalFragment] = []
        running_offset = 0
        reading_seq = 0

        for blk in analyzed_native.get(page_num, []):
            frag_id = str(uuid.uuid4())
            flags = scan_untrusted_text_flags(blk.text)
            frag = CanonicalFragment(
                fragment_id=frag_id,
                document_id=document_id,
                tender_pack_id=tender_pack_id,
                workspace_id=workspace_id,
                page_number=page_num,
                bbox=blk.bbox,
                text_offsets=TextSpanOffset(
                    char_start=running_offset,
                    char_end=running_offset + len(blk.text),
                ),
                original_text=blk.text,
                normalized_text=" ".join(blk.text.lower().split()),
                reading_order=reading_seq,
                heading_hierarchy=blk.heading_hierarchy,
                ocr_quality=OcrQualityIndicators(ocr_used=False, engine_name="pymupdf_native"),
                parser_version=PARSER_VERSION,
                disposition_status=FragmentDisposition.UNRESOLVED,
                fragment_type=blk.fragment_type,
                clause_ref=blk.clause_ref,
                security_flags=flags,
            )
            running_offset += len(blk.text) + 1
            reading_seq += 1
            page_frags.append(frag)

        # Emit table row fragments preserving associated column headers
        for tbl in tables_by_page.get(page_num, []):
            col_headers = [
                " / ".join(h.header_levels) for h in tbl.headers if h.header_levels
            ]
            for row in tbl.rows:
                row_pairs = [
                    f"{cell.header_path[0] if cell.header_path else f'Col{cell.col_index + 1}'}: {cell.raw_text}"
                    for cell in row.cells
                    if cell.raw_text
                ]
                if not row_pairs:
                    continue
                row_text = " | ".join(row_pairs)
                frag = CanonicalFragment(
                    fragment_id=str(uuid.uuid4()),
                    document_id=document_id,
                    tender_pack_id=tender_pack_id,
                    workspace_id=workspace_id,
                    page_number=page_num,
                    bbox=tbl.bbox,
                    text_offsets=TextSpanOffset(
                        char_start=running_offset,
                        char_end=running_offset + len(row_text),
                    ),
                    original_text=row_text,
                    normalized_text=" ".join(row_text.lower().split()),
                    reading_order=reading_seq,
                    associated_table_headers=col_headers,
                    ocr_quality=OcrQualityIndicators(ocr_used=False, engine_name=tbl.extraction_method),
                    parser_version=PARSER_VERSION,
                    disposition_status=FragmentDisposition.UNRESOLVED,
                    fragment_type=FragmentType.TABLE_ROW,
                    security_flags=scan_untrusted_text_flags(row_text),
                )
                running_offset += len(row_text) + 1
                reading_seq += 1
                page_frags.append(frag)

        # Append OCR lines for scanned / hybrid pages
        ocr_used = False
        unreadable_cnt = 0
        if page_num in ocr_pages_lines:
            quality, ocr_lines = ocr_pages_lines[page_num]
            ocr_used = quality.ocr_used
            if quality.is_unreadable_suspect and not ocr_lines:
                unreadable_cnt += 1
                sentinel_text = (
                    f"[UNREADABLE_SCAN_REGION page={page_num}: "
                    "Scanned or degraded page yielded zero OCR lines; manual review required.]"
                )
                page_frags.append(
                    CanonicalFragment(
                        fragment_id=str(uuid.uuid4()),
                        document_id=document_id,
                        tender_pack_id=tender_pack_id,
                        workspace_id=workspace_id,
                        page_number=page_num,
                        bbox=BoundingBox(
                            x0=0.0,
                            y0=0.0,
                            x1=595.0,
                            y1=842.0,
                            unit="pt",
                            page_width=595.0,
                            page_height=842.0,
                        ),
                        text_offsets=TextSpanOffset(char_start=0, char_end=len(sentinel_text)),
                        original_text=sentinel_text,
                        normalized_text="unreadable scan region manual review required",
                        reading_order=reading_seq,
                        heading_hierarchy=[],
                        ocr_quality=quality,
                        parser_version=PARSER_VERSION,
                        disposition_status=FragmentDisposition.UNRESOLVED,
                        fragment_type=FragmentType.PARAGRAPH,
                    )
                )
                reading_seq += 1
            for ln in ocr_lines:
                frag = CanonicalFragment(
                    fragment_id=str(uuid.uuid4()),
                    document_id=document_id,
                    tender_pack_id=tender_pack_id,
                    workspace_id=workspace_id,
                    page_number=page_num,
                    bbox=ln.original_bbox,
                    text_offsets=TextSpanOffset(
                        char_start=running_offset,
                        char_end=running_offset + len(ln.text),
                    ),
                    original_text=ln.text,
                    normalized_text=" ".join(ln.text.lower().split()),
                    reading_order=reading_seq,
                    ocr_quality=OcrQualityIndicators(
                        ocr_used=True,
                        engine_name=quality.engine_name,
                        dpi=ln.dpi_used,
                        mean_confidence=ln.confidence,
                        min_confidence=ln.confidence,
                        is_low_confidence=ln.confidence < 0.72,
                        is_unreadable_suspect=ln.confidence < 0.45,
                        skew_angle_deg=quality.skew_angle_deg,
                        preprocessing_steps=quality.preprocessing_steps,
                    ),
                    parser_version=PARSER_VERSION,
                    disposition_status=FragmentDisposition.UNRESOLVED,
                    fragment_type=FragmentType.PARAGRAPH,
                    security_flags=scan_untrusted_text_flags(ln.text),
                )
                if ln.confidence < 0.45:
                    unreadable_cnt += 1
                running_offset += len(ln.text) + 1
                reading_seq += 1
                page_frags.append(frag)

        # Wire neighbor prev/next links cleanly
        for i, frag in enumerate(page_frags):
            prev_id = page_frags[i - 1].fragment_id if i > 0 else None
            next_id = page_frags[i + 1].fragment_id if i + 1 < len(page_frags) else None
            object.__setattr__(
                frag,
                "neighbor_refs",
                NeighborReferences(prev_fragment_id=prev_id, next_fragment_id=next_id),
            )
        fragments.extend(page_frags)

        page_coverage.append(
            PageCoverageRecord(
                page_number=page_num,
                page_mode=assessment.page_mode,
                ocr_used=ocr_used,
                fragment_count=len(page_frags),
                table_count=len(tables_by_page.get(page_num, [])),
                unreadable_region_count=unreadable_cnt,
                warnings=list(assessment.reasons) if assessment.needs_ocr else [],
            )
        )

    return ParsedPdfOutput(
        page_count=process_pages,
        fragments=fragments,
        tables=all_tables,
        page_coverage=page_coverage,
        warnings=warnings,
        sample_text="\n".join(sample_chunks),
    )
