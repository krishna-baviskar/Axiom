"""Canonical multi-modal ingestion pipeline with bounded workers, caching, and full coverage manifest."""

from __future__ import annotations

import hashlib
import time
import tracemalloc
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import delete
from sqlalchemy.orm import Session

from axiom.core.config import Settings
from axiom.hypercore.execution_profiles import get_execution_profile
from axiom.documents.coordinates import TextSpanOffset
from axiom.documents.document_index import DocumentIndex
from axiom.documents.fragments import (
    CanonicalFragment,
    FragmentDisposition,
    FragmentType,
    NeighborReferences,
)
from axiom.documents.models import (
    CanonicalDocument,
    DocumentProcessingStatus,
    DocumentRevisionMetadata,
    DocumentRole,
    IngestionWarning,
    OcrQualityIndicators,
)
from axiom.documents.table_models import CanonicalTable
from axiom.ingestion.cache import IngestionCache
from axiom.ingestion.document_classifier import classify_document_role
from axiom.ingestion.image_parser import PARSER_VERSION as IMAGE_PARSER_VERSION
from axiom.ingestion.image_parser import parse_image_document
from axiom.ingestion.ocr_adapter import AdaptiveOcrRunner, OcrEngineProtocol
from axiom.ingestion.pdf_parser import PARSER_VERSION as PDF_PARSER_VERSION
from axiom.ingestion.pdf_parser import parse_pdf_document
from axiom.ingestion.spreadsheet_parser import PARSER_VERSION as XLSX_PARSER_VERSION
from axiom.ingestion.spreadsheet_parser import parse_spreadsheet_document
from axiom.persistence.models import (
    Document,
    DocumentFragment,
    ProcessingEvent,
    ProcessingJob,
    TenderPack,
)
from axiom.security.files import resolve_confined_path
from axiom.security.prompt_guard import scan_untrusted_text_flags

TXT_PARSER_VERSION = "axiom-txt-v1"


@dataclass(slots=True)
class DocumentIngestionResult:
    canonical_document: CanonicalDocument
    fragments: list[CanonicalFragment]
    tables: list[CanonicalTable]
    coverage_records: list[dict[str, Any]]
    cache_hit: bool
    duration_ms: float
    error_message: str | None = None


@dataclass(slots=True)
class PackIngestionResult:
    job: ProcessingJob
    document_index: DocumentIndex
    document_results: list[DocumentIngestionResult]
    coverage_manifest: dict[str, Any]
    duration_ms: float
    peak_memory_bytes: int
    cache_hits: int
    cache_misses: int
    warnings: list[str] = field(default_factory=list)


def _parse_plain_text_file(
    *,
    txt_path: Path,
    document_id: str,
    tender_pack_id: str,
    workspace_id: str,
) -> tuple[list[CanonicalFragment], str]:
    raw_text = txt_path.read_text(encoding="utf-8", errors="replace")
    paragraphs = [p.strip() for p in raw_text.split("\n\n") if p.strip()]
    if not paragraphs and raw_text.strip():
        paragraphs = [raw_text.strip()]

    frags: list[CanonicalFragment] = []
    running_offset = 0
    for idx, para in enumerate(paragraphs):
        frags.append(
            CanonicalFragment(
                fragment_id=str(uuid.uuid4()),
                document_id=document_id,
                tender_pack_id=tender_pack_id,
                workspace_id=workspace_id,
                page_number=1,
                text_offsets=TextSpanOffset(
                    char_start=running_offset, char_end=running_offset + len(para)
                ),
                original_text=para,
                normalized_text=" ".join(para.lower().split()),
                reading_order=idx,
                ocr_quality=OcrQualityIndicators(ocr_used=False, engine_name="utf8_text"),
                parser_version=TXT_PARSER_VERSION,
                disposition_status=FragmentDisposition.UNRESOLVED,
                fragment_type=FragmentType.PARAGRAPH,
                security_flags=scan_untrusted_text_flags(para),
            )
        )
        running_offset += len(para) + 2

    for i, frag in enumerate(frags):
        prev_id = frags[i - 1].fragment_id if i > 0 else None
        next_id = frags[i + 1].fragment_id if i + 1 < len(frags) else None
        object.__setattr__(
            frag,
            "neighbor_refs",
            NeighborReferences(prev_fragment_id=prev_id, next_fragment_id=next_id),
        )
    return frags, raw_text[:4000]


def _parser_version_for_type(detected_type: str) -> str:
    return {
        "pdf": PDF_PARSER_VERSION,
        "xlsx": XLSX_PARSER_VERSION,
        "png": IMAGE_PARSER_VERSION,
        "jpg": IMAGE_PARSER_VERSION,
        "txt": TXT_PARSER_VERSION,
    }.get(detected_type, "axiom-unknown-v1")


def _build_ocr_runner(settings: Settings, profile: str, ocr_engine: OcrEngineProtocol | None) -> AdaptiveOcrRunner:
    dpi_base = settings.ocr_dpi_base
    dpi_forensic = settings.ocr_dpi_forensic if profile != "fast" else settings.ocr_dpi_base
    return AdaptiveOcrRunner(
        engine=ocr_engine,
        dpi_base=dpi_base,
        dpi_forensic=dpi_forensic,
        lang=settings.ocr_languages,
    )


class IngestionPipeline:
    """Universal multi-modal ingestion pipeline producing canonical documents, fragments, and coverage."""

    def __init__(
        self,
        settings: Settings,
        *,
        ocr_engine: OcrEngineProtocol | None = None,
    ) -> None:
        self._settings = settings
        self._ocr_engine = ocr_engine
        self._cache = IngestionCache(settings.cache_location)

    def _process_single_document(
        self,
        doc_snapshot: dict[str, Any],
        *,
        profile: str,
    ) -> DocumentIngestionResult:
        t0 = time.perf_counter()
        doc_id = doc_snapshot["id"]
        tender_pack_id = doc_snapshot["tender_pack_id"]
        workspace_id = doc_snapshot["workspace_id"]
        detected_type = doc_snapshot["detected_type"]
        sha256 = doc_snapshot["sha256"]
        parser_version = _parser_version_for_type(detected_type)
        prof_cfg = get_execution_profile(profile)
        enable_escalation = prof_cfg.ocr_retry_low_confidence_regions

        cfg_params = {
            "profile": prof_cfg.profile_name,
            "config_version": prof_cfg.config_version,
            "ocr_enabled": self._settings.ocr_enabled,
            "dpi_base": prof_cfg.ocr_dpi_base,
            "dpi_forensic": prof_cfg.ocr_dpi_escalated,
            "skip_native_ocr": prof_cfg.ocr_skip_native_text_pages,
            "max_pdf_pages": self._settings.max_pdf_pages,
            "max_xlsx_cells": self._settings.max_xlsx_cells_per_sheet,
            "ocr_engine": getattr(self._ocr_engine, "engine_name", "rapidocr-onnxruntime"),
        }
        cache_key = self._cache.compute_cache_key(
            file_sha256=sha256,
            parser_version=parser_version,
            config_params=cfg_params,
            workspace_id=workspace_id,
        )

        cached = self._cache.get(
            cache_key,
            target_document_id=doc_id,
            target_tender_pack_id=tender_pack_id,
            target_workspace_id=workspace_id,
        )
        if cached is not None:
            role_enum = DocumentRole(cached["detected_role"])
            canonical_doc = CanonicalDocument(
                document_id=doc_id,
                workspace_id=workspace_id,
                tender_pack_id=tender_pack_id,
                original_filename=doc_snapshot["original_filename"],
                sanitized_filename=doc_snapshot["sanitized_filename"],
                content_hash=sha256,
                mime_type=doc_snapshot["mime_type"],
                detected_type=detected_type,
                byte_size=doc_snapshot["byte_size"],
                document_role=role_enum,
                revision_metadata=DocumentRevisionMetadata(
                    version_label=doc_snapshot["version_label"],
                    authority_rank=cached["authority_rank"],
                ),
                processing_status=(
                    DocumentProcessingStatus.DEGRADED
                    if cached["warnings"]
                    else DocumentProcessingStatus.CANONICALIZED
                ),
                page_or_sheet_count=cached["page_or_sheet_count"],
                sheet_names=cached["sheet_names"],
                ingestion_warnings=cached["warnings"],
                parser_version=parser_version,
            )
            return DocumentIngestionResult(
                canonical_document=canonical_doc,
                fragments=cached["fragments"],
                tables=cached["tables"],
                coverage_records=cached["coverage"],
                cache_hit=True,
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        file_path = resolve_confined_path(
            self._settings.storage_location, doc_snapshot["storage_key"]
        )
        runner = _build_ocr_runner(self._settings, profile, self._ocr_engine)

        fragments: list[CanonicalFragment] = []
        tables: list[CanonicalTable] = []
        coverage_records: list[dict[str, Any]] = []
        warnings: list[IngestionWarning] = []
        page_or_sheet_count = 0
        sheet_names: list[str] = []
        sample_text = ""

        try:
            if detected_type == "pdf":
                parsed_pdf = parse_pdf_document(
                    pdf_path=file_path,
                    document_id=doc_id,
                    tender_pack_id=tender_pack_id,
                    workspace_id=workspace_id,
                    max_pages=self._settings.max_pdf_pages,
                    ocr_enabled=self._settings.ocr_enabled,
                    ocr_runner=runner,
                    dpi_base=self._settings.ocr_dpi_base,
                    dpi_forensic=self._settings.ocr_dpi_forensic,
                    enable_escalation=enable_escalation,
                    timeout_seconds=float(self._settings.processing_timeout_seconds),
                )
                page_or_sheet_count = parsed_pdf.page_count
                fragments = parsed_pdf.fragments
                tables = parsed_pdf.tables
                coverage_records = [asdict(c) for c in parsed_pdf.page_coverage]
                warnings = parsed_pdf.warnings
                sample_text = parsed_pdf.sample_text

                # Suppress raw native text blocks that duplicate already-structured TABLE_ROW fragments
                tbl_boxes_by_page: dict[int, list[tuple[float, float, float, float]]] = {}
                tbl_text_by_page: dict[int, str] = {}
                for tf in fragments:
                    if tf.fragment_type == FragmentType.TABLE_ROW and tf.page_number is not None:
                        if tf.bbox is not None:
                            tbl_boxes_by_page.setdefault(tf.page_number, []).append(
                                (tf.bbox.x0 - 3.0, tf.bbox.y0 - 3.0, tf.bbox.x1 + 3.0, tf.bbox.y1 + 3.0)
                            )
                        tbl_text_by_page[tf.page_number] = (
                            tbl_text_by_page.get(tf.page_number, "") + " " + tf.normalized_text
                        )
                for f_idx, fr in enumerate(fragments):
                    if (
                        fr.fragment_type != FragmentType.TABLE_ROW
                        and fr.page_number in tbl_boxes_by_page
                        and fr.bbox is not None
                    ):
                        cx = 0.5 * (fr.bbox.x0 + fr.bbox.x1)
                        cy = 0.5 * (fr.bbox.y0 + fr.bbox.y1)
                        if any(bx0 <= cx <= bx1 and by0 <= cy <= by1 for bx0, by0, bx1, by1 in tbl_boxes_by_page[fr.page_number]):
                            page_tbl_txt = tbl_text_by_page.get(fr.page_number, "")
                            norm_fr = fr.normalized_text.strip()
                            toks = [t for t in norm_fr.split() if len(t) >= 2]
                            covered = (
                                norm_fr in page_tbl_txt
                                or (len(toks) > 0 and sum(1 for t in toks if t in page_tbl_txt) / len(toks) >= 0.7)
                            )
                            if covered:
                                fragments[f_idx] = fr.model_copy(
                                    update={"disposition_status": FragmentDisposition.DUPLICATE}
                                )

                # Guarantee unreadable/disabled scanned PDF pages remain explicitly accounted in fragments
                frags_by_pg: dict[int, int] = {}
                for fr in fragments:
                    if fr.page_number is not None:
                        frags_by_pg[fr.page_number] = frags_by_pg.get(fr.page_number, 0) + 1
                for cov in coverage_records:
                    pg = int(cov.get("page_number") or 1)
                    if frags_by_pg.get(pg, 0) == 0 and cov.get("page_mode") in {"scanned", "hybrid"}:
                        sentinel_txt = (
                            f"[UNREADABLE_SCAN_REGION page={pg}: "
                            "Scanned PDF page produced zero text fragments under current OCR state.]"
                        )
                        fragments.append(
                            CanonicalFragment(
                                fragment_id=str(uuid.uuid4()),
                                document_id=doc_id,
                                tender_pack_id=tender_pack_id,
                                workspace_id=workspace_id,
                                page_number=pg,
                                text_offsets=TextSpanOffset(char_start=0, char_end=len(sentinel_txt)),
                                original_text=sentinel_txt,
                                normalized_text="unreadable scan region zero fragments",
                                reading_order=0,
                                ocr_quality=OcrQualityIndicators(
                                    ocr_used=False,
                                    engine_name=getattr(self._ocr_engine, "engine_name", "rapidocr-onnxruntime"),
                                    is_unreadable_suspect=True,
                                ),
                                parser_version=parser_version,
                                disposition_status=FragmentDisposition.UNRESOLVED,
                                fragment_type=FragmentType.PARAGRAPH,
                            )
                        )
                        cov["fragment_count"] = 1
                        cov["unreadable_region_count"] = max(1, int(cov.get("unreadable_region_count") or 0))

            elif detected_type == "xlsx":
                parsed_xlsx = parse_spreadsheet_document(
                    xlsx_path=file_path,
                    document_id=doc_id,
                    tender_pack_id=tender_pack_id,
                    workspace_id=workspace_id,
                    max_cells_per_sheet=self._settings.max_xlsx_cells_per_sheet,
                )
                page_or_sheet_count = parsed_xlsx.sheet_count
                sheet_names = parsed_xlsx.sheet_names
                fragments = parsed_xlsx.fragments
                tables = parsed_xlsx.tables
                coverage_records = [asdict(c) for c in parsed_xlsx.sheet_coverage]
                warnings = parsed_xlsx.warnings
                sample_text = parsed_xlsx.sample_text

            elif detected_type in {"png", "jpg"}:
                parsed_img = parse_image_document(
                    image_path=file_path,
                    document_id=doc_id,
                    tender_pack_id=tender_pack_id,
                    workspace_id=workspace_id,
                    ocr_enabled=self._settings.ocr_enabled,
                    ocr_runner=runner,
                    dpi_base=self._settings.ocr_dpi_base,
                    dpi_forensic=self._settings.ocr_dpi_forensic,
                )
                page_or_sheet_count = 1
                fragments = parsed_img.fragments
                coverage_records = [asdict(parsed_img.drawing_coverage)]
                warnings = parsed_img.warnings
                sample_text = parsed_img.sample_text

                if not fragments:
                    sentinel_img_txt = (
                        "[UNREADABLE_IMAGE_REGION]: Engineering image or scan yielded zero OCR text; manual inspection required."
                    )
                    fragments.append(
                        CanonicalFragment(
                            fragment_id=str(uuid.uuid4()),
                            document_id=doc_id,
                            tender_pack_id=tender_pack_id,
                            workspace_id=workspace_id,
                            page_number=1,
                            text_offsets=TextSpanOffset(char_start=0, char_end=len(sentinel_img_txt)),
                            original_text=sentinel_img_txt,
                            normalized_text="unreadable image region manual inspection required",
                            reading_order=0,
                            ocr_quality=OcrQualityIndicators(
                                ocr_used=False,
                                engine_name=getattr(self._ocr_engine, "engine_name", "rapidocr-onnxruntime"),
                                is_unreadable_suspect=True,
                            ),
                            parser_version=parser_version,
                            disposition_status=FragmentDisposition.UNRESOLVED,
                            fragment_type=FragmentType.DRAWING_NOTE,
                        )
                    )
                    if coverage_records:
                        coverage_records[0]["fragment_count"] = 1
                        coverage_records[0]["unreadable_regions"] = max(
                            1, int(coverage_records[0].get("unreadable_regions") or 0)
                        )

            elif detected_type == "txt":
                fragments, sample_text = _parse_plain_text_file(
                    txt_path=file_path,
                    document_id=doc_id,
                    tender_pack_id=tender_pack_id,
                    workspace_id=workspace_id,
                )
                page_or_sheet_count = 1
                coverage_records = [{"page_number": 1, "page_mode": "utf8_text", "fragment_count": len(fragments)}]
            else:
                raise ValueError(f"Unsupported document type '{detected_type}' for ingestion pipeline.")

            role_enum, authority_rank = classify_document_role(
                filename=doc_snapshot["original_filename"],
                detected_type=detected_type,
                sample_text=sample_text,
                user_hint=doc_snapshot["document_role"],
            )

            if not any(warning.code == "ocr_degraded" for warning in warnings):
                self._cache.put(
                    cache_key,
                    page_or_sheet_count=page_or_sheet_count,
                    sheet_names=sheet_names,
                    fragments=fragments,
                    tables=tables,
                    coverage=coverage_records,
                    warnings=warnings,
                    sample_text=sample_text,
                    detected_role=role_enum.value,
                    authority_rank=authority_rank,
                    workspace_id=workspace_id,
                    status="ok",
                )

            proc_status = (
                DocumentProcessingStatus.DEGRADED
                if warnings
                else DocumentProcessingStatus.CANONICALIZED
            )
            canonical_doc = CanonicalDocument(
                document_id=doc_id,
                workspace_id=workspace_id,
                tender_pack_id=tender_pack_id,
                original_filename=doc_snapshot["original_filename"],
                sanitized_filename=doc_snapshot["sanitized_filename"],
                content_hash=sha256,
                mime_type=doc_snapshot["mime_type"],
                detected_type=detected_type,
                byte_size=doc_snapshot["byte_size"],
                document_role=role_enum,
                revision_metadata=DocumentRevisionMetadata(
                    version_label=doc_snapshot["version_label"],
                    authority_rank=authority_rank,
                ),
                processing_status=proc_status,
                page_or_sheet_count=page_or_sheet_count,
                sheet_names=sheet_names,
                ingestion_warnings=warnings,
                parser_version=parser_version,
            )
            return DocumentIngestionResult(
                canonical_document=canonical_doc,
                fragments=fragments,
                tables=tables,
                coverage_records=coverage_records,
                cache_hit=False,
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )
        except Exception as exc:
            err_msg = f"{type(exc).__name__}: {exc}"
            err_warn = IngestionWarning(
                code="ingestion_parser_failure",
                severity="error",
                message=err_msg,
                recoverable=False,
            )
            canonical_doc = CanonicalDocument(
                document_id=doc_id,
                workspace_id=workspace_id,
                tender_pack_id=tender_pack_id,
                original_filename=doc_snapshot["original_filename"],
                sanitized_filename=doc_snapshot["sanitized_filename"],
                content_hash=sha256,
                mime_type=doc_snapshot["mime_type"],
                detected_type=detected_type,
                byte_size=doc_snapshot["byte_size"],
                document_role=DocumentRole.UNKNOWN,
                processing_status=DocumentProcessingStatus.FAILED,
                page_or_sheet_count=0,
                ingestion_warnings=[err_warn],
                parser_version=parser_version,
            )
            return DocumentIngestionResult(
                canonical_document=canonical_doc,
                fragments=[],
                tables=[],
                coverage_records=[],
                cache_hit=False,
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                error_message=err_msg,
            )

    def run_for_tender_pack(
        self,
        session: Session,
        pack: TenderPack,
        documents: list[Document],
        *,
        profile: str = "balanced",
        trigger_type: str = "initial",
        existing_job: ProcessingJob | None = None,
    ) -> PackIngestionResult:
        """Execute bounded-parallel document ingestion and persist fragments, status, and manifest."""
        t_start = time.perf_counter()
        tracemalloc.start()
        now = datetime.now(timezone.utc)

        if existing_job is not None:
            job = existing_job
            job.status = "running"
            job.current_stage = "ingestion"
            job.progress_pct = max(float(job.progress_pct or 0.0), 10.0)
            telem = dict(job.telemetry_json or {})
            telem["document_count"] = len(documents)
            job.telemetry_json = telem
        else:
            job = ProcessingJob(
                workspace_id=pack.workspace_id,
                tender_pack_id=pack.id,
                profile=profile,
                trigger_type=trigger_type,
                status="running",
                current_stage="ingestion",
                progress_pct=5.0,
                started_at=now,
                telemetry_json={"document_count": len(documents)},
            )
            session.add(job)
        session.flush()

        session.add(
            ProcessingEvent(
                workspace_id=pack.workspace_id,
                tender_pack_id=pack.id,
                job_id=job.id,
                stage="ingestion",
                event_type="ingestion_started",
                severity="info",
                message=f"Started universal ingestion for {len(documents)} document(s) under '{profile}' profile.",
                payload_json={"profile": profile, "document_count": len(documents)},
            )
        )
        session.flush()

        snapshots = [
            {
                "id": d.id,
                "tender_pack_id": d.tender_pack_id,
                "workspace_id": d.workspace_id,
                "original_filename": d.original_filename,
                "sanitized_filename": d.sanitized_filename,
                "storage_key": d.storage_key,
                "sha256": d.sha256,
                "mime_type": d.mime_type,
                "detected_type": d.detected_type,
                "byte_size": d.byte_size,
                "document_role": d.document_role,
                "version_label": d.version_label,
            }
            for d in documents
        ]

        prof_cfg = get_execution_profile(profile)
        worker_count = max(
            1,
            min(self._settings.worker_concurrency, prof_cfg.max_workers, len(snapshots)),
        )
        results_by_id: dict[str, DocumentIngestionResult] = {}

        with ThreadPoolExecutor(max_workers=worker_count) as pool:
            future_map = {
                pool.submit(self._process_single_document, snap, profile=profile): snap["id"]
                for snap in snapshots
            }
            for fut in as_completed(future_map):
                doc_id = future_map[fut]
                results_by_id[doc_id] = fut.result()

        ordered_results = [results_by_id[s["id"]] for s in snapshots]
        doc_index = DocumentIndex()

        cache_hits = 0
        cache_misses = 0
        all_warnings: list[str] = []
        failed_count = 0
        degraded_count = 0

        doc_map = {d.id: d for d in documents}
        for res in ordered_results:
            cdoc = res.canonical_document
            doc_index.add_document(cdoc)
            for frag in res.fragments:
                doc_index.add_fragment(frag)

            if res.cache_hit:
                cache_hits += 1
            else:
                cache_misses += 1

            if res.error_message:
                failed_count += 1
                all_warnings.append(f"{cdoc.original_filename}: {res.error_message}")
            elif cdoc.ingestion_warnings:
                degraded_count += 1
                for w in cdoc.ingestion_warnings:
                    all_warnings.append(f"{cdoc.original_filename}: {w.message}")

            db_doc = doc_map[cdoc.document_id]
            db_doc.page_count = cdoc.page_or_sheet_count
            db_doc.document_role = cdoc.document_role.value
            db_doc.authority_rank = cdoc.revision_metadata.authority_rank
            db_doc.status = cdoc.processing_status.value
            existing_meta = dict(db_doc.metadata_json or {})
            existing_meta.update(
                {
                    "parser_version": cdoc.parser_version,
                    "sheet_names": cdoc.sheet_names,
                    "coverage_records": res.coverage_records,
                    "table_count": len(res.tables),
                    "fragment_count": len(res.fragments),
                    "cache_hit": res.cache_hit,
                    "ingestion_duration_ms": res.duration_ms,
                    "ingestion_warnings": [w.model_dump(mode="json") for w in cdoc.ingestion_warnings],
                    "error_message": res.error_message,
                }
            )
            db_doc.metadata_json = existing_meta

            # Replace prior fragments cleanly for this document on re-ingestion
            session.execute(
                delete(DocumentFragment).where(DocumentFragment.document_id == db_doc.id)
            )
            for frag in res.fragments:
                frag_digest = frag.content_hash or hashlib.sha256(frag.original_text.encode("utf-8")).hexdigest()
                session.add(
                    DocumentFragment(
                        id=frag.fragment_id,
                        workspace_id=frag.workspace_id,
                        tender_pack_id=frag.tender_pack_id,
                        document_id=frag.document_id,
                        page_number=frag.page_number,
                        sheet_name=frag.sheet_name,
                        section_path=" > ".join(frag.heading_hierarchy) if frag.heading_hierarchy else None,
                        clause_ref=frag.clause_ref,
                        cell_ref=frag.cell_range.a1_notation if frag.cell_range else None,
                        fragment_type=frag.fragment_type.value,
                        bbox_json=frag.bbox.model_dump(mode="json") if frag.bbox else None,
                        raw_text=frag.original_text,
                        normalized_text=frag.normalized_text,
                        sha256=frag_digest,
                        disposition=frag.disposition_status.value,
                        coverage_ratio=0.0,
                        uncovered_spans_json=[],
                        security_flags_json=frag.security_flags,
                    )
                )

            session.add(
                ProcessingEvent(
                    workspace_id=pack.workspace_id,
                    tender_pack_id=pack.id,
                    job_id=job.id,
                    stage="canonicalization",
                    event_type="document_ingested" if not res.error_message else "document_failed",
                    severity="error" if res.error_message else ("warning" if cdoc.ingestion_warnings else "info"),
                    message=(
                        f"{cdoc.original_filename}: {len(res.fragments)} fragment(s), "
                        f"{len(res.tables)} table(s), status={cdoc.processing_status.value}"
                    ),
                    payload_json={
                        "document_id": cdoc.document_id,
                        "status": cdoc.processing_status.value,
                        "fragment_count": len(res.fragments),
                        "table_count": len(res.tables),
                        "cache_hit": res.cache_hit,
                    },
                )
            )

        _, peak_mem = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        duration_ms = round((time.perf_counter() - t_start) * 1000.0, 2)

        coverage_manifest = {
            "tender_pack_id": pack.id,
            "profile": profile,
            "total_documents": len(ordered_results),
            "failed_documents": failed_count,
            "degraded_documents": degraded_count,
            "total_fragments": sum(len(r.fragments) for r in ordered_results),
            "total_tables": sum(len(r.tables) for r in ordered_results),
            "cache_hits": cache_hits,
            "cache_misses": cache_misses,
            "worker_count": worker_count,
            "duration_ms": duration_ms,
            "peak_memory_bytes": peak_mem,
            "documents": [
                {
                    "document_id": r.canonical_document.document_id,
                    "filename": r.canonical_document.original_filename,
                    "status": r.canonical_document.processing_status.value,
                    "role": r.canonical_document.document_role.value,
                    "page_or_sheet_count": r.canonical_document.page_or_sheet_count,
                    "fragment_count": len(r.fragments),
                    "table_count": len(r.tables),
                    "cache_hit": r.cache_hit,
                    "coverage_records": r.coverage_records,
                    "warnings": [w.model_dump(mode="json") for w in r.canonical_document.ingestion_warnings],
                }
                for r in ordered_results
            ],
        }

        if failed_count == len(ordered_results) and len(ordered_results) > 0:
            final_status = "failed"
            pack.status = "ingestion_failed"
        elif failed_count > 0 or degraded_count > 0:
            final_status = "completed_with_warnings"
            pack.status = "ingested_with_warnings"
        else:
            final_status = "completed"
            pack.status = "ingested"

        if existing_job is not None and final_status != "failed":
            job.status = "running"
            job.current_stage = "ocr_and_parsing"
            job.progress_pct = 35.0
        else:
            job.status = final_status
            job.current_stage = "canonicalization"
            job.progress_pct = 100.0
            job.completed_at = datetime.now(timezone.utc)
        job.duration_ms = duration_ms
        job.telemetry_json = {
            "duration_ms": duration_ms,
            "peak_memory_bytes": peak_mem,
            "cache_hits": cache_hits,
            "cache_misses": cache_misses,
            "worker_count": worker_count,
            "coverage_manifest": coverage_manifest,
        }

        session.add(
            ProcessingEvent(
                workspace_id=pack.workspace_id,
                tender_pack_id=pack.id,
                job_id=job.id,
                stage="canonicalization",
                event_type="ingestion_completed",
                severity="warning" if (failed_count or degraded_count) else "info",
                message=(
                    f"Ingestion {final_status}: {coverage_manifest['total_fragments']} fragments across "
                    f"{len(ordered_results)} documents in {duration_ms} ms "
                    f"(cache hits={cache_hits}, misses={cache_misses})."
                ),
                payload_json={
                    "duration_ms": duration_ms,
                    "peak_memory_bytes": peak_mem,
                    "cache_hits": cache_hits,
                    "cache_misses": cache_misses,
                },
            )
        )
        session.commit()
        session.refresh(job)

        return PackIngestionResult(
            job=job,
            document_index=doc_index,
            document_results=ordered_results,
            coverage_manifest=coverage_manifest,
            duration_ms=duration_ms,
            peak_memory_bytes=peak_mem,
            cache_hits=cache_hits,
            cache_misses=cache_misses,
            warnings=all_warnings,
        )
