"""Versioned /api/v1/ tender intelligence endpoints with ingestion, pagination, filtering, and SSE."""

from __future__ import annotations

import json
import math
import threading
import time
from collections.abc import Iterator
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from axiom.api.deps import get_app_settings, get_db
from axiom.api.schemas import (
    BatchDocumentUploadResponse,
    BenchmarkMetricResponse,
    CancelJobRequest,
    ClarificationListResponse,
    ClarificationResolutionRequest,
    ComplianceReportResponse,
    CounterfactualScenarioRequest,
    DocumentListResponse,
    DocumentUploadResponse,
    EngineeringCounterfactualResponse,
    EngineeringReportResponse,
    EvidenceListResponse,
    EvidenceReferenceResponse,
    FragmentListResponse,
    FragmentResponse,
    GraphNeighborhoodEdge,
    GraphNeighborhoodNode,
    GraphNeighborhoodResponse,
    HumanReviewCreateRequest,
    HumanReviewListResponse,
    HumanReviewResponse,
    HyperCoreCacheInvalidateRequest,
    HyperCoreCacheInvalidateResponse,
    HyperCoreIncrementalRunRequest,
    HyperCoreIncrementalRunResponse,
    HyperCoreMetricsResponse,
    HyperCoreSearchHitResponse,
    HyperCoreSearchResponse,
    LedgerEntryListResponse,
    LedgerEntryResponse,
    ManufacturerProfileRequest,
    ManufacturerProfileResponse,
    PreBidClarificationResponse,
    ProcessingEventListResponse,
    ProcessingEventResponse,
    ProcessingJobResponse,
    PumpEntityListResponse,
    PumpEntityResponse,
    RelationshipEdgeResponse,
    RelationshipListResponse,
    RequirementListResponse,
    RequirementResponse,
    RequirementRevisionResponse,
    ResidualMaskItemResponse,
    ResidualMaskListResponse,
    ResidualSupportingRequirement,
    RevisionCheckpointResponse,
    RevisionDeltaResponse,
    StartAnalysisRequest,
    TenderJsonExportResponse,
    TenderMetricsResponse,
    TenderPackCreateRequest,
    TenderPackListResponse,
    TenderPackResponse,
    TenderTimelineResponse,
    TimeMachineItemResponse,
    ValidationFindingListResponse,
    ValidationFindingResponse,
    ZeroLossCoverageResponse,
    ZeroLossReportResponse,
)
from axiom.authority.impact_analyzer import analyze_requirement_impact
from axiom.core.config import Settings
from axiom.core.errors import (
    AuthorizationError,
    JobConcurrencyLimitError,
    NotFoundError,
    PayloadTooLargeError,
    StorageSecurityError,
    ValidationError,
)
from axiom.core.runtime_settings import load_runtime_preferences
from axiom.entities.relationship_graph import load_graph_from_db, query_persisted_edges_paginated
from axiom.exports import build_structured_json_export_dict, validate_json_export_payload
from axiom.ingestion import IngestionPipeline, UploadManager
from axiom.intelligence import HybridExtractionPipeline
from axiom.persistence.models import (
    Document,
    DocumentFragment,
    EvidenceReference,
    HumanReviewDecision,
    LedgerEntry,
    ProcessingEvent,
    ProcessingJob,
    PumpEntity,
    Requirement,
    RequirementRevision,
    TenderPack,
    ValidationFinding,
)
from axiom.persistence.repositories import (
    SqlAlchemyTenderPackRepository,
    SqlAlchemyWorkspaceRepository,
    TenderDataRepository,
)
from axiom.security.audit import record_audit_event
from axiom.security.auth import (
    AuthPrincipal,
    accessible_workspace_ids,
    enforce_tender_scope_and_auth,
    ensure_workspace_membership,
    get_current_principal,
    require_workspace_access,
)

router = APIRouter(
    prefix="/api/v1/tenders",
    tags=["tenders"],
    dependencies=[Depends(enforce_tender_scope_and_auth)],
)


async def _read_upload_bounded(file: UploadFile, max_bytes: int) -> bytes:
    """Stream upload in chunks rejecting payloads exceeding `max_bytes` before buffering huge bodies."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise PayloadTooLargeError(
                f"Uploaded payload exceeds configured limit ({max_bytes // (1024 * 1024)} MB).",
                details={"max_bytes": max_bytes},
            )
        chunks.append(chunk)
    return b"".join(chunks)


def enforce_analysis_guards(
    db: Session,
    *,
    principal: AuthPrincipal | None,
    settings: Settings,
    workspace_id: str,
    external_data_authorized: bool,
    request: Request | None = None,
) -> None:
    """Enforce max concurrent processing jobs and privacy_mode lock against external transmission."""
    if external_data_authorized and settings.ai_provider in {"openai", "gemini"}:
        prefs = load_runtime_preferences(settings)
        if prefs.privacy_mode == "local_strict":
            record_audit_event(
                db,
                event_type="privacy.external_blocked",
                outcome="denied",
                workspace_id=workspace_id,
                actor=principal,
                resource_type="ai_provider",
                resource_id=settings.ai_provider,
                request=request,
            )
            raise AuthorizationError(
                "External AI transmission blocked by active privacy_mode='local_strict'. "
                "Switch privacy_mode to 'authorized_escalation' in Settings to allow external escalation."
            )

    active_jobs = int(
        db.scalar(
            select(func.count())
            .select_from(ProcessingJob)
            .where(ProcessingJob.status.in_(["pending", "running"]))
        )
        or 0
    )
    if active_jobs >= settings.max_concurrent_jobs:
        record_audit_event(
            db,
            event_type="job.concurrency_denied",
            outcome="denied",
            workspace_id=workspace_id,
            actor=principal,
            resource_type="processing_job",
            request=request,
            metadata={"active_jobs": active_jobs, "max_concurrent_jobs": settings.max_concurrent_jobs},
        )
        raise JobConcurrencyLimitError(
            f"Server concurrent job limit reached ({active_jobs}/{settings.max_concurrent_jobs}). Retry after active jobs finish.",
            details={"active_jobs": active_jobs, "max_concurrent_jobs": settings.max_concurrent_jobs},
        )


def _total_pages(total: int, page_size: int) -> int:
    return math.ceil(total / page_size) if total > 0 else 0


def _to_pack_response(pack, doc_count: int) -> TenderPackResponse:
    return TenderPackResponse(
        id=pack.id,
        workspace_id=pack.workspace_id,
        title=pack.title,
        tender_reference=pack.tender_reference,
        client_name=pack.client_name,
        currency=pack.currency,
        status=pack.status,
        processing_profile=pack.processing_profile,
        document_count=doc_count,
        created_at=pack.created_at,
        updated_at=pack.updated_at,
    )


def _to_document_response(doc) -> DocumentUploadResponse:
    return DocumentUploadResponse(
        id=doc.id,
        workspace_id=doc.workspace_id,
        tender_pack_id=doc.tender_pack_id,
        original_filename=doc.original_filename,
        sanitized_filename=doc.sanitized_filename,
        sha256=doc.sha256,
        mime_type=doc.mime_type,
        detected_type=doc.detected_type,
        byte_size=doc.byte_size,
        page_count=doc.page_count,
        document_role=doc.document_role,
        authority_rank=doc.authority_rank,
        version_label=doc.version_label,
        status=doc.status,
        metadata_json=doc.metadata_json or {},
        created_at=doc.created_at,
    )


@router.get("", response_model=TenderPackListResponse, operation_id="listTenders")
def list_tenders(
    request: Request,
    workspace_id: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None, max_length=128),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    principal: AuthPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> TenderPackListResponse:
    repo = TenderDataRepository(db)
    allowed_ws: list[str] | None = None
    if workspace_id:
        require_workspace_access(db, principal, workspace_id, min_role="viewer", request=request)
    else:
        allowed_ws = accessible_workspace_ids(db, principal)
    rows, total = repo.list_tenders(
        workspace_id=workspace_id,
        workspace_ids=allowed_ws,
        status=status_filter,
        search=search,
        page=page,
        page_size=page_size,
    )
    items = [_to_pack_response(row, repo.count_pack_documents(row.id)) for row in rows]
    return TenderPackListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=_total_pages(total, page_size),
    )


@router.post(
    "",
    response_model=TenderPackResponse,
    status_code=status.HTTP_201_CREATED,
    operation_id="createTender",
)
def create_tender(
    request: Request,
    body: TenderPackCreateRequest,
    principal: AuthPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> TenderPackResponse:
    ws_repo = SqlAlchemyWorkspaceRepository(db)
    workspace_id = body.workspace_id
    if workspace_id:
        require_workspace_access(db, principal, workspace_id, min_role="editor", request=request)
    else:
        allowed = accessible_workspace_ids(db, principal)
        if allowed is not None:
            if allowed:
                workspace_id = allowed[0]
            else:
                slug = f"user-{(principal.user_id or 'local')[:8]}"
                ws_obj = ws_repo.get_or_create(
                    slug=slug,
                    name=f"{principal.display_name} Workspace",
                    description="Auto-initialized authenticated user workspace",
                )
                if principal.user_id and not ws_obj.owner_user_id:
                    ws_obj.owner_user_id = principal.user_id
                    db.commit()
                if principal.user_id:
                    ensure_workspace_membership(db, workspace_id=ws_obj.id, user_id=principal.user_id, role="owner")
                workspace_id = ws_obj.id
        else:
            existing = ws_repo.list_workspaces()
            if existing:
                workspace_id = existing[0].id
            else:
                workspace_id = ws_repo.get_or_create(
                    slug="default-engineering",
                    name="Default Engineering Workspace",
                    description="Auto-initialized local sales engineering workspace",
                ).id

    pack_repo = SqlAlchemyTenderPackRepository(db)
    row = pack_repo.create(
        workspace_id=workspace_id,
        title=body.title,
        tender_reference=body.tender_reference,
        client_name=body.client_name,
        currency=body.currency,
        processing_profile=body.processing_profile,
    )
    if principal.user_id:
        row.created_by_user_id = principal.user_id
        db.commit()
        db.refresh(row)
    record_audit_event(
        db,
        event_type="tender.created",
        outcome="success",
        workspace_id=workspace_id,
        actor=principal,
        resource_type="tender_pack",
        resource_id=row.id,
        request=request,
        metadata={"profile": row.processing_profile},
    )
    return _to_pack_response(row, 0)


@router.get("/{tender_id}", response_model=TenderPackResponse, operation_id="getTender")
def get_tender(tender_id: str, db: Session = Depends(get_db)) -> TenderPackResponse:
    repo = TenderDataRepository(db)
    pack = repo.get_tender(tender_id)
    return _to_pack_response(pack, repo.count_pack_documents(pack.id))


@router.post(
    "/{tender_id}/documents",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_201_CREATED,
    operation_id="uploadTenderDocument",
)
async def upload_tender_document(
    tender_id: str,
    request: Request,
    file: UploadFile = File(...),
    document_role: str = Form(default="unknown"),
    version_label: str = Form(default="base"),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> DocumentUploadResponse:
    repo = TenderDataRepository(db)
    pack = repo.get_tender(tender_id)
    content = await _read_upload_bounded(file, settings.max_upload_mb * 1024 * 1024)
    principal = getattr(request.state, "principal", None)

    manager = UploadManager(db, settings)
    try:
        outcome = manager.ingest_upload(
            pack,
            filename=file.filename or "document",
            content=content,
            document_role=document_role,
            version_label=version_label,
        )
    except StorageSecurityError as exc:
        record_audit_event(
            db,
            event_type="document.quarantined",
            outcome="denied",
            workspace_id=pack.workspace_id,
            actor=principal,
            resource_type="tender_pack",
            resource_id=pack.id,
            request=request,
            metadata={"reason": exc.message},
        )
        raise

    if outcome.created_documents:
        doc = outcome.created_documents[0]
        record_audit_event(
            db,
            event_type="document.uploaded",
            outcome="success",
            workspace_id=pack.workspace_id,
            actor=principal,
            resource_type="document",
            resource_id=doc.id,
            request=request,
            metadata={"detected_type": doc.detected_type, "byte_size": doc.byte_size},
        )
        return _to_document_response(doc)
    if outcome.deduplicated_document_ids:
        existing_doc = repo.get_document(pack.id, outcome.deduplicated_document_ids[0])
        return _to_document_response(existing_doc)
    raise ValidationError(
        "No valid document could be extracted from the uploaded payload.",
        details={"skipped_entries": outcome.skipped_entries},
    )


@router.post(
    "/{tender_id}/documents/batch",
    response_model=BatchDocumentUploadResponse,
    status_code=status.HTTP_201_CREATED,
    operation_id="uploadTenderDocumentsBatch",
)
async def upload_tender_documents_batch(
    tender_id: str,
    request: Request,
    files: list[UploadFile] = File(...),
    document_role: str = Form(default="unknown"),
    version_label: str = Form(default="base"),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> BatchDocumentUploadResponse:
    repo = TenderDataRepository(db)
    pack = repo.get_tender(tender_id)
    manager = UploadManager(db, settings)
    principal = getattr(request.state, "principal", None)
    max_file_bytes = settings.max_upload_mb * 1024 * 1024

    created_all = []
    dedup_all: list[str] = []
    skipped_all: list[dict[str, str]] = []
    warnings_all: list[str] = []

    for up_file in files:
        content = await _read_upload_bounded(up_file, max_file_bytes)
        try:
            outcome = manager.ingest_upload(
                pack,
                filename=up_file.filename or "document",
                content=content,
                document_role=document_role,
                version_label=version_label,
            )
        except StorageSecurityError as exc:
            record_audit_event(
                db,
                event_type="document.quarantined",
                outcome="denied",
                workspace_id=pack.workspace_id,
                actor=principal,
                resource_type="tender_pack",
                resource_id=pack.id,
                request=request,
                metadata={"reason": exc.message},
            )
            raise
        created_all.extend(outcome.created_documents)
        dedup_all.extend(outcome.deduplicated_document_ids)
        skipped_all.extend(outcome.skipped_entries)
        warnings_all.extend(outcome.warnings)

    if created_all:
        record_audit_event(
            db,
            event_type="document.batch_uploaded",
            outcome="success",
            workspace_id=pack.workspace_id,
            actor=principal,
            resource_type="tender_pack",
            resource_id=pack.id,
            request=request,
            metadata={"created_count": len(created_all)},
        )

    return BatchDocumentUploadResponse(
        created_documents=[_to_document_response(d) for d in created_all],
        deduplicated_document_ids=dedup_all,
        skipped_entries=skipped_all,
        warnings=warnings_all,
    )


@router.get(
    "/{tender_id}/documents",
    response_model=DocumentListResponse,
    operation_id="listTenderDocuments",
)
def list_tender_documents(
    tender_id: str,
    role: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
) -> DocumentListResponse:
    repo = TenderDataRepository(db)
    repo.get_tender(tender_id)
    rows, total = repo.list_documents(
        tender_id, role=role, status=status_filter, page=page, page_size=page_size
    )
    return DocumentListResponse(
        items=[_to_document_response(d) for d in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=_total_pages(total, page_size),
    )


@router.get(
    "/{tender_id}/documents/{document_id}/fragments",
    response_model=FragmentListResponse,
    operation_id="listDocumentFragments",
)
def list_document_fragments(
    tender_id: str,
    document_id: str,
    page_number: int | None = Query(default=None, ge=1),
    disposition: str | None = Query(default=None),
    fragment_type: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=128),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> FragmentListResponse:
    repo = TenderDataRepository(db)
    repo.get_document(tender_id, document_id)
    rows, total = repo.list_fragments(
        tender_id,
        document_id,
        page_number=page_number,
        disposition=disposition,
        fragment_type=fragment_type,
        search=search,
        page=page,
        page_size=page_size,
    )
    return FragmentListResponse(
        items=[
            FragmentResponse(
                id=f.id,
                document_id=f.document_id,
                tender_pack_id=f.tender_pack_id,
                page_number=f.page_number,
                sheet_name=f.sheet_name,
                section_path=f.section_path,
                clause_ref=f.clause_ref,
                cell_ref=f.cell_ref,
                fragment_type=f.fragment_type,
                bbox_json=f.bbox_json,
                raw_text=f.raw_text,
                normalized_text=f.normalized_text,
                sha256=f.sha256,
                disposition=f.disposition,
                coverage_ratio=f.coverage_ratio,
                uncovered_spans_json=f.uncovered_spans_json,
                security_flags_json=f.security_flags_json,
                created_at=f.created_at,
            )
            for f in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=_total_pages(total, page_size),
    )


def _emit_stage_event(
    db: Session,
    *,
    workspace_id: str,
    tender_pack_id: str,
    job_id: str,
    stage: str,
    event_type: str,
    message: str,
    severity: str = "info",
    payload: dict | None = None,
) -> None:
    db.add(
        ProcessingEvent(
            workspace_id=workspace_id,
            tender_pack_id=tender_pack_id,
            job_id=job_id,
            stage=stage,
            event_type=event_type,
            severity=severity,
            message=message,
            payload_json=payload or {},
        )
    )


def _record_extraction_milestones(
    db: Session,
    *,
    pack: TenderPack,
    job: ProcessingJob,
    extraction,
) -> None:
    """Persist structured ProcessingEvent milestones reflecting real extracted metrics."""
    rel_edges = (
        len(extraction.relationship_graph.edges)
        if extraction.relationship_graph is not None
        else 0
    )
    stage_messages = [
        (
            "pump_discovery",
            "stage_completed",
            f"Discovered {len(extraction.pumps)} pump/equipment entities across lifecycle classes.",
            {"pump_count": len(extraction.pumps)},
        ),
        (
            "requirement_extraction",
            "stage_completed",
            f"Extracted {len(extraction.technical_requirements)} technical and {len(extraction.commercial_conditions)} commercial obligations.",
            {
                "technical_requirements": len(extraction.technical_requirements),
                "commercial_conditions": len(extraction.commercial_conditions),
            },
        ),
        (
            "cross_document_resolution",
            "stage_completed",
            f"Resolved {rel_edges} cross-document graph relationship(s).",
            {"relationships": rel_edges},
        ),
        (
            "amendment_compilation",
            "stage_completed",
            f"Compiled authority precedence with {len(extraction.authority_findings)} authority conflict notice(s).",
            {"authority_findings": len(extraction.authority_findings)},
        ),
    ]
    if extraction.zero_loss_audit is not None:
        cov = extraction.zero_loss_audit.coverage
        stage_messages.extend(
            [
                (
                    "zero_loss_reconciliation",
                    "stage_completed",
                    f"Zero-Loss reconciled {cov.accounted_fragments}/{cov.total_fragments} fragments ({round(cov.fragment_accounting_coverage * 100, 1)}% accounting).",
                    {"accounted_fragments": cov.accounted_fragments, "total_fragments": cov.total_fragments},
                ),
                (
                    "residual_investigation",
                    "stage_completed",
                    f"Residual investigation recovered {cov.residual_obligations_recovered} obligation(s); {cov.unresolved_fragment_count} fragment(s) unresolved.",
                    {"residuals_recovered": cov.residual_obligations_recovered, "unresolved": cov.unresolved_fragment_count},
                ),
            ]
        )
    if extraction.engineering_report is not None:
        er = extraction.engineering_report
        stage_messages.append(
            (
                "engineering_validation",
                "stage_completed",
                f"Engineering proofs finished: {er.definite_contradictions_count} definite contradiction(s), {er.engineering_concerns_count} concern(s).",
                {
                    "definite_contradictions": er.definite_contradictions_count,
                    "engineering_concerns": er.engineering_concerns_count,
                },
            )
        )
    stage_messages.append(
        (
            "output_compilation",
            "stage_completed",
            "Outputs compiled into SQLite persistence store and ready for explorer & export views.",
            {"pack_status": pack.status},
        )
    )
    for stg, ev_type, msg, pl in stage_messages:
        _emit_stage_event(
            db,
            workspace_id=pack.workspace_id,
            tender_pack_id=pack.id,
            job_id=job.id,
            stage=stg,
            event_type=ev_type,
            message=msg,
            payload=pl,
        )


def _run_async_analysis_worker(
    session_factory: sessionmaker[Session],
    settings: Settings,
    *,
    tender_id: str,
    job_id: str,
    profile: str,
    trigger_type: str,
    external_data_authorized: bool,
) -> None:
    """Execute full ingestion -> HyperCore -> extraction -> persistence cleanly with cooperative cancel checks."""
    t0 = time.perf_counter()
    with session_factory() as bg_db:
        try:
            pack = bg_db.get(TenderPack, tender_id)
            job = bg_db.get(ProcessingJob, job_id)
            if pack is None or job is None:
                return
            if job.status == "cancelled":
                return

            docs = list(
                bg_db.scalars(
                    select(Document)
                    .where(Document.tender_pack_id == tender_id)
                    .order_by(Document.authority_rank.asc(), Document.created_at.asc())
                ).all()
            )

            job.status = "running"
            job.current_stage = "ocr_and_parsing"
            job.progress_pct = 15.0
            _emit_stage_event(
                bg_db,
                workspace_id=pack.workspace_id,
                tender_pack_id=pack.id,
                job_id=job.id,
                stage="ocr_and_parsing",
                event_type="stage_started",
                message=f"Parsing and running OCR across {len(docs)} uploaded document(s).",
                payload={"document_count": len(docs), "profile": profile},
            )
            bg_db.commit()

            pipeline = IngestionPipeline(settings)
            ing_res = pipeline.run_for_tender_pack(
                bg_db,
                pack,
                docs,
                profile=profile,
                trigger_type=trigger_type,
                existing_job=job,
            )

            bg_db.refresh(job)
            if job.status in {"cancelled", "failed"}:
                return

            job.current_stage = "pump_discovery"
            job.progress_pct = 45.0
            _emit_stage_event(
                bg_db,
                workspace_id=pack.workspace_id,
                tender_pack_id=pack.id,
                job_id=job.id,
                stage="ocr_and_parsing",
                event_type="stage_completed",
                message=f"Canonicalized {len(ing_res.document_index.list_documents())} documents into structured fragments.",
                payload={"cache_hits": ing_res.cache_hits, "cache_misses": ing_res.cache_misses},
            )
            _emit_stage_event(
                bg_db,
                workspace_id=pack.workspace_id,
                tender_pack_id=pack.id,
                job_id=job.id,
                stage="pump_discovery",
                event_type="stage_started",
                message="Discovering pump tags, aliases, lifecycle classes, and executing HyperCore extraction DAG.",
                payload={"profile": profile},
            )
            bg_db.commit()

            from axiom.core.runtime_settings import apply_runtime_overrides
            from axiom.hypercore import HyperCoreExecutionEngine
            from axiom.providers.gateway import load_saved_routing_policy

            eff_settings = apply_runtime_overrides(settings)
            hc_engine = HyperCoreExecutionEngine(
                eff_settings,
                profile_name=profile,
                external_data_authorized=external_data_authorized,
            )
            hc_res = hc_engine.run_extraction_dag(
                doc_index=ing_res.document_index,
                tender_id=pack.id,
                workspace_id=pack.workspace_id,
                job_id=job.id,
                recover_if_present=False,
                routing_policy=load_saved_routing_policy(bg_db, workspace_id=pack.workspace_id),
            )

            bg_db.refresh(job)
            if job.status == "cancelled":
                return

            job.current_stage = "output_compilation"
            job.progress_pct = 90.0
            bg_db.commit()

            extractor = HybridExtractionPipeline(
                eff_settings,
                external_data_authorized=external_data_authorized,
            )
            if hc_res.extraction is not None:
                extractor.persist_extraction_result(
                    bg_db,
                    pack=pack,
                    job=job,
                    extraction=hc_res.extraction,
                )
                _record_extraction_milestones(
                    bg_db,
                    pack=pack,
                    job=job,
                    extraction=hc_res.extraction,
                )

            bg_db.refresh(job)
            if job.status != "cancelled":
                job.status = "completed_with_warnings" if ing_res.warnings else "completed"
                job.current_stage = "output_compilation"
                job.progress_pct = 100.0
                job.completed_at = datetime.now(timezone.utc)
                job.duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                bg_db.commit()
        except Exception as exc:
            bg_db.rollback()
            job = bg_db.get(ProcessingJob, job_id)
            if job is not None and job.status != "cancelled":
                job.status = "failed"
                job.error_code = type(exc).__name__
                job.error_message = f"Processing terminated with {type(exc).__name__}: {str(exc)[:240]}"
                job.completed_at = datetime.now(timezone.utc)
                job.duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                _emit_stage_event(
                    bg_db,
                    workspace_id=job.workspace_id,
                    tender_pack_id=job.tender_pack_id,
                    job_id=job.id,
                    stage=job.current_stage,
                    event_type="job_failed",
                    severity="error",
                    message=job.error_message,
                    payload={"error_code": job.error_code},
                )
                bg_db.commit()


@router.post(
    "/{tender_id}/jobs",
    response_model=ProcessingJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    operation_id="startAnalysisJob",
)
def start_analysis_job(
    tender_id: str,
    body: StartAnalysisRequest,
    request: Request,
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> ProcessingJobResponse:
    repo = TenderDataRepository(db)
    pack = repo.get_tender(tender_id)
    docs, doc_count = repo.list_documents(tender_id, page=1, page_size=settings.max_files_per_pack)
    if doc_count == 0:
        raise ValidationError(
            "Cannot start analysis before uploading at least one tender document.",
            details={"tender_id": tender_id},
        )
    principal = getattr(request.state, "principal", None)
    enforce_analysis_guards(
        db,
        principal=principal,
        settings=settings,
        workspace_id=pack.workspace_id,
        external_data_authorized=body.external_data_authorized,
        request=request,
    )
    record_audit_event(
        db,
        event_type="job.started",
        outcome="success",
        workspace_id=pack.workspace_id,
        actor=principal,
        resource_type="tender_pack",
        resource_id=pack.id,
        request=request,
        metadata={"profile": body.profile, "execution_mode": body.execution_mode},
    )
    if body.execution_mode == "queue_only":
        job = repo.create_processing_job(
            workspace_id=pack.workspace_id,
            tender_pack_id=pack.id,
            profile=body.profile,
            trigger_type=body.trigger_type,
            doc_count=doc_count,
        )
        return _to_job_response(job)

    if body.execution_mode == "run_async":
        job = repo.create_processing_job(
            workspace_id=pack.workspace_id,
            tender_pack_id=pack.id,
            profile=body.profile,
            trigger_type=body.trigger_type,
            doc_count=doc_count,
        )
        job.status = "running"
        job.current_stage = "ingestion"
        job.progress_pct = 5.0
        _emit_stage_event(
            db,
            workspace_id=pack.workspace_id,
            tender_pack_id=pack.id,
            job_id=job.id,
            stage="ingestion",
            event_type="stage_completed",
            message=f"Validated {doc_count} uploaded document(s); launching background compilation.",
            payload={"document_count": doc_count, "profile": body.profile},
        )
        db.commit()
        db.refresh(job)
        worker = threading.Thread(
            target=_run_async_analysis_worker,
            kwargs={
                "session_factory": request.app.state.session_factory,
                "settings": settings,
                "tender_id": pack.id,
                "job_id": job.id,
                "profile": body.profile,
                "trigger_type": body.trigger_type,
                "external_data_authorized": body.external_data_authorized,
            },
            daemon=True,
        )
        worker.start()
        return _to_job_response(job)

    pipeline = IngestionPipeline(settings)
    result = pipeline.run_for_tender_pack(
        db,
        pack,
        docs,
        profile=body.profile,
        trigger_type=body.trigger_type,
    )
    if body.execution_mode == "run_extraction":
        from axiom.core.runtime_settings import apply_runtime_overrides
        from axiom.hypercore import HyperCoreExecutionEngine
        from axiom.providers.gateway import load_saved_routing_policy

        hc_engine = HyperCoreExecutionEngine(
            apply_runtime_overrides(settings),
            profile_name=body.profile,
            external_data_authorized=body.external_data_authorized,
        )
        hc_res = hc_engine.run_extraction_dag(
            doc_index=result.document_index,
            tender_id=pack.id,
            workspace_id=pack.workspace_id,
            job_id=result.job.id,
            recover_if_present=False,
            routing_policy=load_saved_routing_policy(db, workspace_id=pack.workspace_id),
        )
        extractor = HybridExtractionPipeline(
            settings,
            external_data_authorized=body.external_data_authorized,
        )
        if hc_res.extraction is not None:
            extractor.persist_extraction_result(
                db,
                pack=pack,
                job=result.job,
                extraction=hc_res.extraction,
            )
            _record_extraction_milestones(
                db,
                pack=pack,
                job=result.job,
                extraction=hc_res.extraction,
            )
            result.job.current_stage = "output_compilation"
            db.commit()
            db.refresh(result.job)
    return _to_job_response(result.job)


def _to_job_response(job) -> ProcessingJobResponse:
    return ProcessingJobResponse(
        id=job.id,
        workspace_id=job.workspace_id,
        tender_pack_id=job.tender_pack_id,
        profile=job.profile,
        trigger_type=job.trigger_type,
        status=job.status,
        current_stage=job.current_stage,
        progress_pct=job.progress_pct,
        duration_ms=job.duration_ms,
        error_code=job.error_code,
        error_message=job.error_message,
        telemetry_json=job.telemetry_json,
        started_at=job.started_at,
        completed_at=job.completed_at,
        created_at=job.created_at,
    )


@router.get(
    "/{tender_id}/jobs/{job_id}",
    response_model=ProcessingJobResponse,
    operation_id="getProcessingJob",
)
def get_processing_job(
    tender_id: str,
    job_id: str,
    db: Session = Depends(get_db),
) -> ProcessingJobResponse:
    repo = TenderDataRepository(db)
    return _to_job_response(repo.get_job(tender_id, job_id))


@router.post(
    "/{tender_id}/jobs/{job_id}/cancel",
    response_model=ProcessingJobResponse,
    operation_id="cancelProcessingJob",
)
def cancel_processing_job(
    tender_id: str,
    job_id: str,
    body: CancelJobRequest | None = None,
    db: Session = Depends(get_db),
) -> ProcessingJobResponse:
    repo = TenderDataRepository(db)
    job = repo.cancel_job(tender_id, job_id, reason=body.reason if body else None)
    return _to_job_response(job)


@router.get(
    "/{tender_id}/jobs/{job_id}/events",
    response_model=ProcessingEventListResponse,
    operation_id="listJobEvents",
)
def list_job_events(
    tender_id: str,
    job_id: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> ProcessingEventListResponse:
    repo = TenderDataRepository(db)
    rows, total = repo.list_job_events(tender_id, job_id, page=page, page_size=page_size)
    return ProcessingEventListResponse(
        items=[
            ProcessingEventResponse(
                id=ev.id,
                job_id=ev.job_id,
                stage=ev.stage,
                event_type=ev.event_type,
                severity=ev.severity,
                message=ev.message,
                payload_json=ev.payload_json,
                created_at=ev.created_at,
            )
            for ev in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=_total_pages(total, page_size),
    )


@router.get(
    "/{tender_id}/jobs/{job_id}/events/stream",
    operation_id="streamJobEvents",
    responses={200: {"content": {"text/event-stream": {}}}},
)
def stream_job_events(
    tender_id: str,
    job_id: str,
    db: Session = Depends(get_db),
) -> StreamingResponse:
    repo = TenderDataRepository(db)
    repo.get_job(tender_id, job_id)

    def _event_iter() -> Iterator[str]:
        sent_ids: set[str] = set()
        deadline = time.monotonic() + 300.0
        while time.monotonic() < deadline:
            db.expire_all()
            job = repo.get_job(tender_id, job_id)
            events, _ = repo.list_job_events(tender_id, job_id, page=1, page_size=200)
            for ev in events:
                if ev.id in sent_ids:
                    continue
                sent_ids.add(ev.id)
                payload = ProcessingEventResponse(
                    id=ev.id,
                    job_id=ev.job_id,
                    stage=ev.stage,
                    event_type=ev.event_type,
                    severity=ev.severity,
                    message=ev.message,
                    payload_json=ev.payload_json,
                    created_at=ev.created_at,
                ).model_dump(mode="json")
                yield f"id: {ev.id}\nevent: {ev.event_type}\ndata: {json.dumps(payload)}\n\n"
            if job.status != "running":
                if job.status in {"completed", "completed_with_warnings", "failed", "cancelled"}:
                    job_payload = _to_job_response(job).model_dump(mode="json")
                    yield f"event: job_status\ndata: {json.dumps(job_payload)}\n\n"
                break
            time.sleep(0.2)

    return StreamingResponse(_event_iter(), media_type="text/event-stream")


@router.get(
    "/{tender_id}/pumps",
    response_model=PumpEntityListResponse,
    operation_id="listTenderPumps",
)
def list_tender_pumps(
    tender_id: str,
    lifecycle_class: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=128),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
) -> PumpEntityListResponse:
    repo = TenderDataRepository(db)
    repo.get_tender(tender_id)
    rows, total = repo.list_pumps(
        tender_id, lifecycle_class=lifecycle_class, search=search, page=page, page_size=page_size
    )
    return PumpEntityListResponse(
        items=[
            PumpEntityResponse(
                id=p.id,
                tender_pack_id=p.tender_pack_id,
                primary_tag=p.primary_tag,
                service_name=p.service_name,
                aliases_json=p.aliases_json,
                pump_type=p.pump_type,
                quantity_requested=p.quantity_requested,
                quantity_raw=p.quantity_raw,
                lifecycle_class=p.lifecycle_class,
                lifecycle_rationale=p.lifecycle_rationale,
                completeness_status=p.completeness_status,
                attributes_summary_json=p.attributes_summary_json,
                created_at=p.created_at,
                updated_at=p.updated_at,
            )
            for p in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=_total_pages(total, page_size),
    )


def _to_requirement_response(r) -> RequirementResponse:
    return RequirementResponse(
        id=r.id,
        tender_pack_id=r.tender_pack_id,
        entity_id=r.entity_id,
        domain=r.domain,
        parameter_key=r.parameter_key,
        parameter_label=r.parameter_label,
        original_value=r.original_value,
        original_unit=r.original_unit,
        original_wording=r.original_wording,
        normalized_value_decimal=r.normalized_value_decimal,
        normalized_value_float=r.normalized_value_float,
        normalized_unit=r.normalized_unit,
        normalized_text=r.normalized_text,
        comparator=r.comparator,
        modality=r.modality,
        logic_group_json=r.logic_group_json,
        effective_status=r.effective_status,
        current_revision_num=r.current_revision_num,
        semantic_fingerprint=r.semantic_fingerprint,
        source_kind=r.source_kind,
        extraction_method=r.extraction_method,
        confidence=r.confidence,
        created_at=r.created_at,
        updated_at=r.updated_at,
    )


@router.get(
    "/{tender_id}/requirements",
    response_model=RequirementListResponse,
    operation_id="listTechnicalRequirements",
)
def list_technical_requirements(
    tender_id: str,
    pump_id: str | None = Query(default=None),
    domain: str | None = Query(default=None),
    effective_status: str | None = Query(default=None),
    parameter_key: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=128),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> RequirementListResponse:
    repo = TenderDataRepository(db)
    repo.get_tender(tender_id)
    rows, total = repo.list_requirements(
        tender_id,
        pump_id=pump_id,
        domain=domain,
        domains_exclude=("commercial", "eligibility") if domain is None else (),
        effective_status=effective_status,
        parameter_key=parameter_key,
        search=search,
        page=page,
        page_size=page_size,
    )
    return RequirementListResponse(
        items=[_to_requirement_response(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=_total_pages(total, page_size),
    )


@router.get(
    "/{tender_id}/commercial-conditions",
    response_model=RequirementListResponse,
    operation_id="listCommercialConditions",
)
def list_commercial_conditions(
    tender_id: str,
    domain: str | None = Query(default="commercial"),
    effective_status: str | None = Query(default=None),
    parameter_key: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=128),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> RequirementListResponse:
    repo = TenderDataRepository(db)
    repo.get_tender(tender_id)
    rows, total = repo.list_requirements(
        tender_id,
        domain=domain,
        effective_status=effective_status,
        parameter_key=parameter_key,
        search=search,
        page=page,
        page_size=page_size,
    )
    return RequirementListResponse(
        items=[_to_requirement_response(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=_total_pages(total, page_size),
    )


@router.get(
    "/{tender_id}/evidence",
    response_model=EvidenceListResponse,
    operation_id="listTenderEvidence",
)
def list_tender_evidence(
    tender_id: str,
    requirement_id: str | None = Query(default=None),
    fragment_id: str | None = Query(default=None),
    document_id: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> EvidenceListResponse:
    repo = TenderDataRepository(db)
    repo.get_tender(tender_id)
    rows, total = repo.list_evidence(
        tender_id,
        requirement_id=requirement_id,
        fragment_id=fragment_id,
        document_id=document_id,
        page=page,
        page_size=page_size,
    )
    return EvidenceListResponse(
        items=[
            EvidenceReferenceResponse(
                id=e.id,
                tender_pack_id=e.tender_pack_id,
                requirement_id=e.requirement_id,
                fragment_id=e.fragment_id,
                document_id=e.document_id,
                link_role=e.link_role,
                span_start=e.span_start,
                span_end=e.span_end,
                quoted_excerpt=e.quoted_excerpt,
                authority_rank=e.authority_rank,
                weight=e.weight,
                created_at=e.created_at,
            )
            for e in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=_total_pages(total, page_size),
    )


@router.get(
    "/{tender_id}/requirements/{requirement_id}/revisions",
    response_model=list[RequirementRevisionResponse],
    operation_id="listRequirementRevisions",
)
def list_requirement_revisions(
    tender_id: str,
    requirement_id: str,
    db: Session = Depends(get_db),
) -> list[RequirementRevisionResponse]:
    repo = TenderDataRepository(db)
    rows = repo.list_revisions(tender_id, requirement_id)
    return [
        RequirementRevisionResponse(
            id=rev.id,
            requirement_id=rev.requirement_id,
            revision_num=rev.revision_num,
            source_document_id=rev.source_document_id,
            source_fragment_id=rev.source_fragment_id,
            change_type=rev.change_type,
            previous_value=rev.previous_value,
            new_value=rev.new_value,
            change_rationale=rev.change_rationale,
            effective_date_str=rev.effective_date_str,
            created_at=rev.created_at,
        )
        for rev in rows
    ]


@router.get(
    "/{tender_id}/findings",
    response_model=ValidationFindingListResponse,
    operation_id="listValidationFindings",
)
def list_validation_findings(
    tender_id: str,
    finding_type: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    source_kind: str | None = Query(default=None),
    resolution_status: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> ValidationFindingListResponse:
    repo = TenderDataRepository(db)
    repo.get_tender(tender_id)
    rows, total = repo.list_findings(
        tender_id,
        finding_type=finding_type,
        severity=severity,
        source_kind=source_kind,
        resolution_status=resolution_status,
        page=page,
        page_size=page_size,
    )
    return ValidationFindingListResponse(
        items=[
            ValidationFindingResponse(
                id=f.id,
                tender_pack_id=f.tender_pack_id,
                entity_id=f.entity_id,
                requirement_id=f.requirement_id,
                finding_type=f.finding_type,
                severity=f.severity,
                title=f.title,
                description=f.description,
                source_kind=f.source_kind,
                involved_ids_json=f.involved_ids_json,
                minimal_unsat_core_json=f.minimal_unsat_core_json,
                inputs_json=f.inputs_json,
                assumptions_json=f.assumptions_json,
                results_json=f.results_json,
                resolution_status=f.resolution_status,
                created_at=f.created_at,
            )
            for f in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=_total_pages(total, page_size),
    )


@router.get(
    "/{tender_id}/ledger",
    response_model=LedgerEntryListResponse,
    operation_id="listLedgerEntries",
)
def list_ledger_entries(
    tender_id: str,
    entry_type: str | None = Query(default=None),
    disposition: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> LedgerEntryListResponse:
    repo = TenderDataRepository(db)
    repo.get_tender(tender_id)
    rows, total = repo.list_ledger_entries(
        tender_id,
        entry_type=entry_type,
        disposition=disposition,
        status=status_filter,
        page=page,
        page_size=page_size,
    )
    return LedgerEntryListResponse(
        items=[
            LedgerEntryResponse(
                id=entry.id,
                tender_pack_id=entry.tender_pack_id,
                entry_type=entry.entry_type,
                fragment_id=entry.fragment_id,
                requirement_id=entry.requirement_id,
                disposition=entry.disposition,
                debit_account=entry.debit_account,
                credit_account=entry.credit_account,
                amount_units=entry.amount_units,
                status=entry.status,
                notes=entry.notes,
                created_at=entry.created_at,
            )
            for entry in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=_total_pages(total, page_size),
    )


@router.post(
    "/{tender_id}/reviews",
    response_model=HumanReviewResponse,
    status_code=status.HTTP_201_CREATED,
    operation_id="submitHumanReview",
)
def submit_human_review(
    tender_id: str,
    body: HumanReviewCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> HumanReviewResponse:
    repo = TenderDataRepository(db)
    pack = repo.get_tender(tender_id)
    principal = getattr(request.state, "principal", None)
    row = repo.create_review_decision(
        workspace_id=pack.workspace_id,
        tender_pack_id=pack.id,
        reviewer_user_id=principal.user_id if principal else None,
        target_type=body.target_type,
        target_id=body.target_id,
        decision=body.decision,
        rationale=body.rationale,
        override_payload=body.override_payload,
    )
    record_audit_event(
        db,
        event_type="review.submitted",
        outcome="success",
        workspace_id=pack.workspace_id,
        actor=principal,
        resource_type=body.target_type,
        resource_id=body.target_id,
        request=request,
        metadata={"decision": body.decision},
    )
    if body.target_type == "fragment":
        frag = db.scalar(
            select(DocumentFragment).where(
                DocumentFragment.tender_pack_id == pack.id,
                DocumentFragment.id == body.target_id,
            )
        )
        if frag is not None:
            requested_disp = body.override_payload.get("new_disposition")
            if body.decision == "mark_unreadable" and not requested_disp:
                requested_disp = "unreadable"
            elif body.decision == "approve" and not requested_disp:
                requested_disp = "supporting_evidence"
            allowed_disps = {
                "technical_requirement",
                "commercial_requirement",
                "supporting_evidence",
                "duplicate",
                "superseded",
                "justified_exclusion",
                "unreadable",
                "unresolved",
            }
            if isinstance(requested_disp, str) and requested_disp in allowed_disps:
                prev_disp = frag.disposition
                frag.disposition = requested_disp
                db.add(
                    LedgerEntry(
                        workspace_id=pack.workspace_id,
                        tender_pack_id=pack.id,
                        entry_type="source_disposition",
                        fragment_id=frag.id,
                        disposition=requested_disp,
                        debit_account=f"source:{prev_disp}",
                        credit_account=f"human_review:{requested_disp}",
                        amount_units=1.0,
                        status="reconciled",
                        notes=f"Authorized human review ({body.decision}): {body.rationale[:180]}",
                    )
                )
                db.commit()
    return HumanReviewResponse(
        id=row.id,
        workspace_id=row.workspace_id,
        tender_pack_id=row.tender_pack_id,
        target_type=row.target_type,
        target_id=row.target_id,
        decision=row.decision,
        rationale=row.rationale,
        override_payload_json=row.override_payload_json,
        created_at=row.created_at,
    )


@router.get(
    "/{tender_id}/reviews",
    response_model=HumanReviewListResponse,
    operation_id="listHumanReviews",
)
def list_human_reviews(
    tender_id: str,
    target_type: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> HumanReviewListResponse:
    repo = TenderDataRepository(db)
    repo.get_tender(tender_id)
    rows, total = repo.list_review_decisions(
        tender_id, target_type=target_type, page=page, page_size=page_size
    )
    return HumanReviewListResponse(
        items=[
            HumanReviewResponse(
                id=row.id,
                workspace_id=row.workspace_id,
                tender_pack_id=row.tender_pack_id,
                target_type=row.target_type,
                target_id=row.target_id,
                decision=row.decision,
                rationale=row.rationale,
                override_payload_json=row.override_payload_json,
                created_at=row.created_at,
            )
            for row in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=_total_pages(total, page_size),
    )


@router.get(
    "/{tender_id}/exports/json",
    response_model=TenderJsonExportResponse,
    operation_id="exportTenderJson",
)
def export_tender_json(
    tender_id: str,
    db: Session = Depends(get_db),
) -> TenderJsonExportResponse:
    """Build and schema-validate versioned Phase 13 JSON export with 13 normalized warehouse tables."""
    payload = build_structured_json_export_dict(db, tender_id)
    effective_ids = {
        str(req.get("id"))
        for req in (payload.get("effective_technical_requirements") or [])
        if req.get("id")
    }
    check = validate_json_export_payload(
        payload,
        model_cls=TenderJsonExportResponse,
        expected_effective_tech_ids=effective_ids,
    )
    if not check.valid:
        raise ValidationError(
            "Generated JSON export failed published Phase 13 schema validation.",
            details={"errors": check.errors, "warnings": check.warnings},
        )
    return TenderJsonExportResponse.model_validate(payload)


@router.get(
    "/{tender_id}/metrics",
    response_model=TenderMetricsResponse,
    operation_id="getTenderMetrics",
)
def get_tender_metrics(
    tender_id: str,
    db: Session = Depends(get_db),
) -> TenderMetricsResponse:
    repo = TenderDataRepository(db)
    repo.get_tender(tender_id)
    jobs, benchmarks = repo.get_pack_metrics(tender_id)
    return TenderMetricsResponse(
        tender_pack_id=tender_id,
        total_documents=repo.count_pack_documents(tender_id),
        jobs=[_to_job_response(j) for j in jobs],
        benchmarks=[
            BenchmarkMetricResponse(
                id=b.id,
                benchmark_name=b.benchmark_name,
                profile=b.profile,
                metrics_json=b.metrics_json,
                duration_ms=b.duration_ms,
                status=b.status,
                created_at=b.created_at,
            )
            for b in benchmarks
        ],
    )


@router.get(
    "/{tender_id}/relationships",
    response_model=RelationshipListResponse,
    operation_id="listTenderRelationships",
)
def list_tender_relationships(
    tender_id: str,
    node_id: str | None = Query(None),
    relation_type: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> RelationshipListResponse:
    repo = TenderDataRepository(db)
    repo.get_tender(tender_id)
    rows, total = query_persisted_edges_paginated(
        db,
        tender_id,
        node_id=node_id,
        relation_type=relation_type,
        page=page,
        page_size=page_size,
    )
    return RelationshipListResponse(
        items=[
            RelationshipEdgeResponse(
                id=r.id,
                tender_pack_id=r.tender_pack_id,
                source_type=r.source_type,
                source_id=r.source_id,
                target_type=r.target_type,
                target_id=r.target_id,
                relation_type=r.relation_type,
                confidence=r.confidence,
                metadata_json=r.metadata_json or {},
                created_at=r.created_at,
            )
            for r in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=_total_pages(total, page_size),
    )


@router.get(
    "/{tender_id}/graph/neighborhood",
    response_model=GraphNeighborhoodResponse,
    operation_id="getGraphNeighborhood",
)
def get_graph_neighborhood(
    tender_id: str,
    node_id: str = Query(..., min_length=1),
    depth: int = Query(1, ge=1, le=4),
    db: Session = Depends(get_db),
) -> GraphNeighborhoodResponse:
    repo = TenderDataRepository(db)
    repo.get_tender(tender_id)
    graph = load_graph_from_db(db, tender_id)
    hood = graph.neighborhood(node_id, depth=depth)

    node_ids = [n["id"] for n in hood["nodes"]]
    doc_map = {
        d.id: d
        for d in db.scalars(select(Document).where(Document.tender_pack_id == tender_id, Document.id.in_(node_ids))).all()
    }
    pump_map = {
        p.id: p
        for p in db.scalars(select(PumpEntity).where(PumpEntity.tender_pack_id == tender_id, PumpEntity.id.in_(node_ids))).all()
    }
    req_map = {
        r.id: r
        for r in db.scalars(select(Requirement).where(Requirement.tender_pack_id == tender_id, Requirement.id.in_(node_ids))).all()
    }
    finding_map = {
        vf.id: vf
        for vf in db.scalars(select(ValidationFinding).where(ValidationFinding.tender_pack_id == tender_id, ValidationFinding.id.in_(node_ids))).all()
    }
    frag_map = {
        fr.id: fr
        for fr in db.scalars(select(DocumentFragment).where(DocumentFragment.tender_pack_id == tender_id, DocumentFragment.id.in_(node_ids))).all()
    }

    enriched_nodes: list[GraphNeighborhoodNode] = []
    for n in hood["nodes"]:
        nid = n["id"]
        label = nid[:12]
        category = n.get("node_type", "entity")
        meta: dict = {}
        if nid in doc_map:
            d = doc_map[nid]
            label = d.original_filename
            category = "amendment" if d.document_role in {"corrigendum", "addendum", "clarification"} else "document"
            meta = {"role": d.document_role, "version": d.version_label, "status": d.status}
        elif nid in pump_map:
            p = pump_map[nid]
            label = f"{p.primary_tag} — {p.service_name or p.lifecycle_class}"
            category = "pump"
            meta = {"lifecycle": p.lifecycle_class, "quantity": p.quantity_requested}
        elif nid in req_map:
            r = req_map[nid]
            label = f"{r.parameter_label}: {r.original_value} {r.original_unit or ''}".strip()
            category = "commercial_obligation" if r.domain in {"commercial", "eligibility"} else "technical_requirement"
            meta = {"domain": r.domain, "status": r.effective_status, "revision": r.current_revision_num}
        elif nid in finding_map:
            vf = finding_map[nid]
            label = vf.title
            category = "finding"
            meta = {"severity": vf.severity, "finding_type": vf.finding_type}
        elif nid in frag_map:
            fr = frag_map[nid]
            label = f"{fr.clause_ref or f'P.{fr.page_number}'}: {fr.raw_text[:48]}..."
            category = "evidence"
            meta = {"page": fr.page_number, "disposition": fr.disposition}

        enriched_nodes.append(
            GraphNeighborhoodNode(
                id=nid,
                node_type=n["node_type"],
                distance=n["distance"],
                label=label,
                category=category,
                metadata=meta,
            )
        )

    return GraphNeighborhoodResponse(
        center=hood["center"],
        depth=depth,
        nodes=enriched_nodes,
        edges=[GraphNeighborhoodEdge(**e) for e in hood["edges"]],
    )


@router.get(
    "/{tender_id}/timeline",
    response_model=TenderTimelineResponse,
    operation_id="getTenderTimeline",
)
def get_tender_timeline(
    tender_id: str,
    checkpoint_index: int | None = Query(None, ge=0),
    revision_num: int | None = Query(None, ge=1),
    db: Session = Depends(get_db),
) -> TenderTimelineResponse:
    repo = TenderDataRepository(db)
    repo.get_tender(tender_id)

    docs = list(db.scalars(select(Document).where(Document.tender_pack_id == tender_id)).all())
    doc_name_by_id = {d.id: d.original_filename for d in docs}

    pumps = list(db.scalars(select(PumpEntity).where(PumpEntity.tender_pack_id == tender_id)).all())
    pump_label_by_id = {p.id: p.primary_tag for p in pumps}

    reqs = list(
        db.scalars(
            select(Requirement)
            .where(Requirement.tender_pack_id == tender_id)
            .order_by(Requirement.parameter_key.asc(), Requirement.id.asc())
        ).all()
    )
    req_by_id = {r.id: r for r in reqs}

    if not reqs:
        return TenderTimelineResponse(
            tender_pack_id=tender_id,
            selected_checkpoint_index=0,
            selected_revision_num=1,
            selected_label="No revisions extracted yet",
            checkpoints=[],
            effective_items=[],
        )

    revisions = list(
        db.scalars(
            select(RequirementRevision)
            .where(RequirementRevision.requirement_id.in_(list(req_by_id.keys())))
            .order_by(RequirementRevision.revision_num.asc(), RequirementRevision.created_at.asc())
        ).all()
    )

    if not revisions:
        return TenderTimelineResponse(
            tender_pack_id=tender_id,
            selected_checkpoint_index=0,
            selected_revision_num=1,
            selected_label="No revisions extracted yet",
            checkpoints=[],
            effective_items=[],
        )

    deltas_by_rev: dict[int, list[RevisionDeltaResponse]] = {}
    doc_by_rev: dict[int, tuple[str | None, str | None]] = {}
    revs_by_req: dict[str, list[RequirementRevision]] = {}

    for rev in revisions:
        req = req_by_id.get(rev.requirement_id)
        if req is None:
            continue
        revs_by_req.setdefault(req.id, []).append(rev)
        target_kind = "commercial" if req.domain in {"commercial", "eligibility"} else "technical"
        scope = (
            pump_label_by_id.get(req.entity_id, req.entity_id)
            if req.entity_id
            else ("commercial" if target_kind == "commercial" else "tender")
        )
        doc_name = (
            doc_name_by_id.get(rev.source_document_id, rev.source_document_id)
            if rev.source_document_id
            else "Unknown source"
        )
        deltas_by_rev.setdefault(rev.revision_num, []).append(
            RevisionDeltaResponse(
                target_id=req.id,
                target_kind=target_kind,
                parameter_or_category=req.parameter_key,
                affected_scope=scope,
                revision_num=rev.revision_num,
                change_type=rev.change_type,
                previous_value=rev.previous_value,
                new_value=rev.new_value or "",
                supporting_document_id=rev.source_document_id,
                supporting_document_name=doc_name,
                rationale=rev.change_rationale or "",
            )
        )
        if rev.revision_num not in doc_by_rev and rev.revision_num > 1 and rev.source_document_id:
            doc_by_rev[rev.revision_num] = (rev.source_document_id, rev.effective_date_str)

    sorted_rev_nums = sorted(deltas_by_rev.keys())
    checkpoints: list[RevisionCheckpointResponse] = []
    for idx, rnum in enumerate(sorted_rev_nums):
        src_doc_id, eff_date = doc_by_rev.get(rnum, (None, None))
        label = "Base Tender Specification" if rnum == 1 else f"Revision {rnum}"
        if src_doc_id and src_doc_id in doc_name_by_id:
            label = f"Rev {rnum} ({doc_name_by_id[src_doc_id]})"
        deltas = sorted(
            deltas_by_rev[rnum],
            key=lambda d: (d.target_kind, d.parameter_or_category, d.target_id),
        )
        checkpoints.append(
            RevisionCheckpointResponse(
                checkpoint_index=idx,
                revision_num=rnum,
                label=label,
                source_document_id=src_doc_id,
                effective_date_str=eff_date,
                delta_count=len(deltas),
                deltas=deltas,
            )
        )

    chosen_idx = len(checkpoints) - 1
    if revision_num is not None:
        for cp in checkpoints:
            if cp.revision_num == revision_num:
                chosen_idx = cp.checkpoint_index
                break
    elif checkpoint_index is not None:
        chosen_idx = max(0, min(len(checkpoints) - 1, checkpoint_index))

    chosen_cp = checkpoints[chosen_idx]
    target_rev_num = chosen_cp.revision_num
    graph = load_graph_from_db(db, tender_id)

    effective_items: list[TimeMachineItemResponse] = []
    for req in reqs:
        req_revs = [r for r in revs_by_req.get(req.id, []) if r.revision_num <= target_rev_num]
        if not req_revs:
            continue
        latest = max(req_revs, key=lambda r: r.revision_num)
        target_kind = "commercial" if req.domain in {"commercial", "eligibility"} else "technical"
        scope = (
            pump_label_by_id.get(req.entity_id, req.entity_id)
            if req.entity_id
            else ("commercial" if target_kind == "commercial" else "tender")
        )
        doc_name = (
            doc_name_by_id.get(latest.source_document_id, latest.source_document_id)
            if latest.source_document_id
            else "Unknown source"
        )
        impact = analyze_requirement_impact(
            requirement_id=req.id,
            parameter_key=req.parameter_key,
            pump_id=req.entity_id,
            graph=graph,
        )
        effective_items.append(
            TimeMachineItemResponse(
                target_id=req.id,
                target_kind=target_kind,
                parameter_or_category=req.parameter_key,
                affected_scope=scope,
                effective_value_at_revision=latest.new_value or (req.original_value or req.original_wording[:120]),
                previous_value=latest.previous_value,
                change_type=latest.change_type,
                supporting_amendment=doc_name,
                revision_num=latest.revision_num,
                impacted_calculations=impact.impacted_calculations,
                downstream_node_ids=impact.downstream_node_ids,
            )
        )

    effective_items.sort(key=lambda item: (item.target_kind, item.parameter_or_category, item.target_id))
    return TenderTimelineResponse(
        tender_pack_id=tender_id,
        selected_checkpoint_index=chosen_cp.checkpoint_index,
        selected_revision_num=target_rev_num,
        selected_label=chosen_cp.label,
        checkpoints=checkpoints,
        effective_items=effective_items,
    )


def _render_masked_from_uncovered(raw_text: str, uncovered_spans: list[dict], coverage_ratio: float) -> str:
    if not raw_text or coverage_ratio <= 0.0:
        return raw_text
    if not uncovered_spans:
        return "«COVERED:full_fragment»"
    spans = sorted(
        (
            (max(0, int(s.get("start", 0))), min(len(raw_text), int(s.get("end", 0))))
            for s in uncovered_spans
            if int(s.get("end", 0)) > int(s.get("start", 0))
        ),
        key=lambda x: (x[0], x[1]),
    )
    parts: list[str] = []
    cursor = 0
    for ust, uen in spans:
        if ust > cursor:
            parts.append("«COVERED:extracted_claim»")
        parts.append(raw_text[ust:uen])
        cursor = max(cursor, uen)
    if cursor < len(raw_text):
        parts.append("«COVERED:extracted_claim»")
    return "".join(parts)


@router.get(
    "/{tender_id}/zero-loss/report",
    response_model=ZeroLossReportResponse,
    operation_id="getZeroLossReport",
)
def get_zero_loss_report(
    tender_id: str,
    db: Session = Depends(get_db),
) -> ZeroLossReportResponse:
    repo = TenderDataRepository(db)
    repo.get_tender(tender_id)

    latest_job = db.scalar(
        select(ProcessingJob)
        .where(ProcessingJob.tender_pack_id == tender_id)
        .order_by(ProcessingJob.created_at.desc())
    )
    zl_meta = (latest_job.telemetry_json or {}).get("zero_loss", {}) if latest_job else {}
    cov_raw = zl_meta.get("coverage", {})

    total_frags = int(
        db.scalar(
            select(func.count())
            .select_from(DocumentFragment)
            .where(DocumentFragment.tender_pack_id == tender_id)
        )
        or 0
    )
    unresolved_frags = int(
        db.scalar(
            select(func.count())
            .select_from(DocumentFragment)
            .where(
                DocumentFragment.tender_pack_id == tender_id,
                DocumentFragment.disposition == "unresolved",
            )
        )
        or 0
    )
    ledger_src = int(
        db.scalar(
            select(func.count())
            .select_from(LedgerEntry)
            .where(
                LedgerEntry.tender_pack_id == tender_id,
                LedgerEntry.entry_type == "source_disposition",
            )
        )
        or 0
    )
    ledger_req = int(
        db.scalar(
            select(func.count())
            .select_from(LedgerEntry)
            .where(
                LedgerEntry.tender_pack_id == tender_id,
                LedgerEntry.entry_type == "requirement_evidence",
            )
        )
        or 0
    )

    coverage = ZeroLossCoverageResponse(
        file_ingestion_coverage=float(cov_raw.get("file_ingestion_coverage", 0.0)),
        page_and_sheet_coverage=float(cov_raw.get("page_and_sheet_coverage", 0.0)),
        fragment_accounting_coverage=float(
            cov_raw.get(
                "fragment_accounting_coverage",
                round((total_frags - unresolved_frags) / total_frags, 4) if total_frags else 0.0,
            )
        ),
        evidence_linked_requirement_coverage=float(cov_raw.get("evidence_linked_requirement_coverage", 1.0)),
        total_documents=int(cov_raw.get("total_documents", repo.count_pack_documents(tender_id))),
        succeeded_documents=int(cov_raw.get("succeeded_documents", 0)),
        total_fragments=int(cov_raw.get("total_fragments", total_frags)),
        accounted_fragments=int(cov_raw.get("accounted_fragments", max(0, total_frags - unresolved_frags))),
        unresolved_fragment_count=int(cov_raw.get("unresolved_fragment_count", unresolved_frags)),
        unreadable_region_count=int(cov_raw.get("unreadable_region_count", 0)),
        residual_obligations_recovered=int(cov_raw.get("residual_obligations_recovered", 0)),
        unsupported_claims_rejected=int(cov_raw.get("unsupported_claims_rejected", 0)),
        document_completion_blocked=bool(cov_raw.get("document_completion_blocked", total_frags == 0)),
        completion_block_reasons=list(cov_raw.get("completion_block_reasons", [])),
        disclaimer=str(
            cov_raw.get(
                "disclaimer",
                "Measured source accounting and evidence-link coverage only; not a measure of unlabelled extraction recall or accuracy.",
            )
        ),
    )

    return ZeroLossReportResponse(
        tender_pack_id=tender_id,
        termination_reason=str(zl_meta.get("termination_reason", "not_executed")),
        coverage=coverage,
        reconstructions_total=int(zl_meta.get("reconstructions_total", 0)),
        reconstructions_passed=int(zl_meta.get("reconstructions_passed", 0)),
        challenges_total=int(zl_meta.get("challenges_total", 0)),
        reconciliation_issues_total=int(zl_meta.get("reconciliation_issues_total", 0)),
        debt_tasks_total=int(zl_meta.get("debt_tasks_total", 0)),
        ledger_source_count=ledger_src,
        ledger_requirement_count=ledger_req,
        loop_trace=list(zl_meta.get("loop_trace", [])),
    )


@router.get(
    "/{tender_id}/zero-loss/residuals",
    response_model=ResidualMaskListResponse,
    operation_id="listZeroLossResiduals",
)
def list_zero_loss_residuals(
    tender_id: str,
    only_uncovered: bool = Query(default=False),
    disposition: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
) -> ResidualMaskListResponse:
    repo = TenderDataRepository(db)
    repo.get_tender(tender_id)

    stmt = select(DocumentFragment).where(DocumentFragment.tender_pack_id == tender_id)
    if disposition:
        stmt = stmt.where(DocumentFragment.disposition == disposition)
    if only_uncovered:
        stmt = stmt.where(
            (DocumentFragment.disposition == "unresolved") | (DocumentFragment.coverage_ratio < 0.99)
        )
    stmt = stmt.order_by(DocumentFragment.page_number.asc(), DocumentFragment.created_at.asc())

    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = list(db.scalars(stmt.offset((page - 1) * page_size).limit(page_size)).all())

    frag_ids = [f.id for f in rows]
    ev_by_frag: dict[str, list[EvidenceReference]] = {}
    req_by_id: dict[str, Requirement] = {}
    if frag_ids:
        ev_rows = list(
            db.scalars(
                select(EvidenceReference).where(
                    EvidenceReference.tender_pack_id == tender_id,
                    EvidenceReference.fragment_id.in_(frag_ids),
                )
            ).all()
        )
        req_ids = list({e.requirement_id for e in ev_rows})
        if req_ids:
            req_by_id = {
                r.id: r
                for r in db.scalars(select(Requirement).where(Requirement.id.in_(req_ids))).all()
            }
        for e in ev_rows:
            ev_by_frag.setdefault(e.fragment_id, []).append(e)

    def _compute_covered_spans(raw_text: str, uncovered: list[dict], cov_ratio: float) -> list[dict]:
        if not raw_text or cov_ratio <= 0.0:
            return []
        if not uncovered:
            return [{"start": 0, "end": len(raw_text), "text": raw_text}]
        spans = sorted(
            (
                (max(0, int(s.get("start", 0))), min(len(raw_text), int(s.get("end", 0))))
                for s in uncovered
                if int(s.get("end", 0)) > int(s.get("start", 0))
            ),
            key=lambda x: (x[0], x[1]),
        )
        covered: list[dict] = []
        cursor = 0
        for ust, uen in spans:
            if ust > cursor:
                covered.append({"start": cursor, "end": ust, "text": raw_text[cursor:ust]})
            cursor = max(cursor, uen)
        if cursor < len(raw_text):
            covered.append({"start": cursor, "end": len(raw_text), "text": raw_text[cursor:]})
        return covered

    items: list[ResidualMaskItemResponse] = []
    for f in rows:
        uncovered_list = list(f.uncovered_spans_json or [])
        supporting = []
        for ev in ev_by_frag.get(f.id, []):
            req = req_by_id.get(ev.requirement_id)
            if req is None:
                continue
            supporting.append(
                ResidualSupportingRequirement(
                    requirement_id=req.id,
                    parameter_key=req.parameter_key,
                    parameter_label=req.parameter_label,
                    original_value=f"{req.original_value} {req.original_unit or ''}".strip(),
                    link_role=ev.link_role,
                    span_start=ev.span_start,
                    span_end=ev.span_end,
                    quoted_excerpt=ev.quoted_excerpt,
                )
            )
        items.append(
            ResidualMaskItemResponse(
                fragment_id=f.id,
                document_id=f.document_id,
                page_number=f.page_number,
                sheet_name=f.sheet_name,
                clause_ref=f.clause_ref,
                disposition=f.disposition,
                coverage_ratio=f.coverage_ratio,
                original_text=f.raw_text,
                masked_preview=_render_masked_from_uncovered(
                    f.raw_text,
                    uncovered_list,
                    f.coverage_ratio,
                ),
                uncovered_spans=uncovered_list,
                covered_spans=_compute_covered_spans(f.raw_text, uncovered_list, f.coverage_ratio),
                supporting_requirements=supporting,
            )
        )

    return ResidualMaskListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=_total_pages(total, page_size),
    )


@router.get(
    "/{tender_id}/engineering/report",
    response_model=EngineeringReportResponse,
    operation_id="getEngineeringReport",
)
def get_engineering_report(
    tender_id: str,
    db: Session = Depends(get_db),
) -> EngineeringReportResponse:
    repo = TenderDataRepository(db)
    repo.get_tender(tender_id)

    latest_job = db.scalar(
        select(ProcessingJob)
        .where(ProcessingJob.tender_pack_id == tender_id)
        .order_by(ProcessingJob.created_at.desc())
    )
    eng_meta = (latest_job.telemetry_json or {}).get("engineering", {}) if latest_job else {}
    rows = list(
        db.scalars(
            select(ValidationFinding)
            .where(
                ValidationFinding.tender_pack_id == tender_id,
                ValidationFinding.finding_type.in_(
                    [
                        "engineering_contradiction",
                        "engineering_concern",
                        "engineering_advisory",
                        "engineering_missing_data",
                    ]
                ),
            )
            .order_by(ValidationFinding.created_at.desc())
        ).all()
    )

    return EngineeringReportResponse(
        tender_pack_id=tender_id,
        definite_contradictions_count=int(eng_meta.get("definite_contradictions_count", 0)),
        engineering_concerns_count=int(eng_meta.get("engineering_concerns_count", 0)),
        advisories_count=int(eng_meta.get("advisories_count", 0)),
        indeterminate_missing_count=int(eng_meta.get("indeterminate_missing_count", 0)),
        requires_pump_curve_and_oem_data=bool(eng_meta.get("requires_pump_curve_and_oem_data", True)),
        operating_points=list(eng_meta.get("operating_points", [])),
        calculations=list(eng_meta.get("calculations", [])),
        conflict_cores=list(eng_meta.get("conflict_cores", [])),
        findings=[
            ValidationFindingResponse(
                id=f.id,
                tender_pack_id=f.tender_pack_id,
                entity_id=f.entity_id,
                requirement_id=f.requirement_id,
                finding_type=f.finding_type,
                severity=f.severity,
                title=f.title,
                description=f.description,
                source_kind=f.source_kind,
                involved_ids_json=f.involved_ids_json,
                minimal_unsat_core_json=f.minimal_unsat_core_json,
                inputs_json=f.inputs_json,
                assumptions_json=f.assumptions_json,
                results_json=f.results_json,
                resolution_status=f.resolution_status,
                created_at=f.created_at,
            )
            for f in rows
        ],
    )


@router.post(
    "/{tender_id}/engineering/counterfactual",
    response_model=EngineeringCounterfactualResponse,
    operation_id="runEngineeringCounterfactual",
)
def run_engineering_counterfactual(
    tender_id: str,
    body: CounterfactualScenarioRequest,
    db: Session = Depends(get_db),
) -> EngineeringCounterfactualResponse:
    from decimal import Decimal

    from axiom.engineering.counterfactual import simulate_counterfactual_scenario
    from axiom.engineering.engineering_models import CounterfactualRequest
    from axiom.entities.models import PumpEntityModel, PumpLifecycleClass
    from axiom.entities.quantity_resolver import ReconciledQuantities
    from axiom.requirements.models import (
        ComparisonOperator,
        ParameterValueType,
        RequirementCategory,
        TechnicalRequirementIR,
    )
    from axiom.requirements.statuses import EffectiveState

    repo = TenderDataRepository(db)
    repo.get_tender(tender_id)

    db_pump = (
        db.scalar(
            select(PumpEntity).where(PumpEntity.tender_pack_id == tender_id, PumpEntity.id == body.pump_id)
        )
        if body.pump_id
        else db.scalar(
            select(PumpEntity)
            .where(PumpEntity.tender_pack_id == tender_id, PumpEntity.lifecycle_class == "new_equipment")
            .order_by(PumpEntity.primary_tag.asc())
        )
    )

    pump_model: PumpEntityModel | None = None
    reconciled_qty: ReconciledQuantities | None = None
    if db_pump is not None:
        tags = list((db_pump.attributes_summary_json or {}).get("equipment_tags") or [db_pump.primary_tag])
        pump_model = PumpEntityModel(
            pump_id=db_pump.id,
            tender_id=tender_id,
            equipment_tags=tags,
            original_names=[db_pump.service_name] if db_pump.service_name else [],
            lifecycle_classification=PumpLifecycleClass(db_pump.lifecycle_class),
            duty_quantity=(db_pump.attributes_summary_json or {}).get("duty_quantity"),
            standby_quantity=(db_pump.attributes_summary_json or {}).get("standby_quantity"),
        )
        rq = (db_pump.attributes_summary_json or {}).get("reconciled_quantities", {})
        reconciled_qty = ReconciledQuantities(
            pump_id=db_pump.id,
            total_supply_quantity=rq.get("total_supply_quantity", db_pump.quantity_requested),
            operating_quantity=rq.get("operating_quantity"),
            standby_quantity=rq.get("standby_quantity"),
        )

    db_reqs = list(
        db.scalars(
            select(Requirement).where(
                Requirement.tender_pack_id == tender_id,
                Requirement.domain.notin_(["commercial", "eligibility"]),
                Requirement.effective_status == "effective",
            )
        ).all()
    )

    ir_reqs: list[TechnicalRequirementIR] = []
    for row in db_reqs:
        if db_pump is not None and row.entity_id is not None and row.entity_id != db_pump.id:
            continue
        try:
            cat = RequirementCategory(row.domain)
        except ValueError:
            cat = RequirementCategory.UNUSUAL_BESPOKE
        try:
            op = ComparisonOperator(row.comparator)
        except ValueError:
            op = ComparisonOperator.EQ
        norm_val: Decimal | str | None = None
        if row.normalized_value_decimal is not None:
            try:
                norm_val = Decimal(row.normalized_value_decimal)
            except Exception:
                norm_val = row.normalized_value_decimal
        ir_reqs.append(
            TechnicalRequirementIR(
                requirement_id=row.id,
                tender_id=tender_id,
                associated_pump_id=row.entity_id,
                project_scope="pump" if row.entity_id else "project_wide",
                category=cat,
                canonical_parameter_name=row.parameter_key,
                original_wording=row.original_wording,
                original_value=row.original_value,
                original_unit=row.original_unit,
                normalized_value=norm_val,
                normalized_unit=row.normalized_unit,
                value_type=ParameterValueType.SCALAR,
                comparison_operator=op,
                effective_state=EffectiveState.EFFECTIVE,
            )
        )

    cf_req = CounterfactualRequest(
        pump_id=pump_model.pump_id if pump_model else body.pump_id,
        scenario_name=body.scenario_name,
        flow_m3h=Decimal(str(body.flow_m3h)) if body.flow_m3h is not None else None,
        head_m=Decimal(str(body.head_m)) if body.head_m is not None else None,
        motor_power_kw=Decimal(str(body.motor_power_kw)) if body.motor_power_kw is not None else None,
        efficiency_pct=Decimal(str(body.efficiency_pct)) if body.efficiency_pct is not None else None,
        density_kg_m3=Decimal(str(body.density_kg_m3)) if body.density_kg_m3 is not None else None,
        duty_quantity=body.duty_quantity,
        standby_quantity=body.standby_quantity,
        total_supply_quantity=body.total_supply_quantity,
    )

    outcome = simulate_counterfactual_scenario(
        tender_id=tender_id,
        pump=pump_model,
        base_requirements=ir_reqs,
        base_reconciled_qty=reconciled_qty,
        base_findings=[],
        request=cf_req,
    )
    sim = outcome.simulation
    return EngineeringCounterfactualResponse(
        simulation_id=sim.simulation_id,
        tender_pack_id=tender_id,
        pump_id=sim.pump_id,
        scenario_name=sim.scenario_name,
        overrides=sim.overrides,
        max_flow_at_fixed_head_and_power_m3h=str(outcome.max_flow_at_fixed_head_and_power_m3h)
        if outcome.max_flow_at_fixed_head_and_power_m3h is not None
        else None,
        max_head_at_fixed_flow_and_power_m=str(outcome.max_head_at_fixed_flow_and_power_m)
        if outcome.max_head_at_fixed_flow_and_power_m is not None
        else None,
        required_hydraulic_power_kw=str(outcome.required_hydraulic_power_kw)
        if outcome.required_hydraulic_power_kw is not None
        else None,
        required_shaft_power_kw=str(outcome.required_shaft_power_kw)
        if outcome.required_shaft_power_kw is not None
        else None,
        solver_satisfiable=outcome.solver_satisfiable,
        conflicts_resolved=sim.conflicts_resolved,
        conflicts_introduced=sim.conflicts_introduced,
        derived_calculations=[c.model_dump(mode="json") for c in sim.derived_calculations],
        remaining_findings=[f.model_dump(mode="json") for f in outcome.remaining_findings],
        disclaimer=outcome.disclaimer,
    )


def _load_commercial_conditions_from_db(db: Session, tender_id: str):
    import hashlib
    from decimal import Decimal
    from axiom.compliance.models import CommercialCategory, CommercialConditionModel, CommercialCriticality
    from axiom.documents.coordinates import DocumentCoordinate, TextSpanOffset
    from axiom.requirements.evidence import EvidenceRef, EvidenceSupportKind, ExtractionMethod
    from axiom.requirements.models import ComparisonOperator
    from axiom.requirements.statuses import EffectiveState

    rows = list(
        db.scalars(
            select(Requirement).where(
                Requirement.tender_pack_id == tender_id,
                Requirement.domain.in_(["commercial", "eligibility"]),
            )
        ).all()
    )
    ev_rows = list(
        db.scalars(
            select(EvidenceReference).where(
                EvidenceReference.tender_pack_id == tender_id,
            )
        ).all()
    )
    frag_clause_by_id = {
        row.id: (row.clause_ref, row.sheet_name, row.page_number)
        for row in db.scalars(select(DocumentFragment).where(DocumentFragment.tender_pack_id == tender_id)).all()
    }
    ev_by_req: dict[str, list[EvidenceRef]] = {}
    for ev in ev_rows:
        clause_ref, sheet_name, page_num = frag_clause_by_id.get(ev.fragment_id, (None, None, None))
        try:
            sk = EvidenceSupportKind(ev.link_role)
        except ValueError:
            sk = EvidenceSupportKind.EXACT_SOURCE_MATCH
        excerpt = ev.quoted_excerpt or "Commercial clause"
        ev_by_req.setdefault(ev.requirement_id, []).append(
            EvidenceRef(
                evidence_id=ev.id,
                document_id=ev.document_id,
                source_fragment_id=ev.fragment_id,
                coordinate=DocumentCoordinate(
                    document_id=ev.document_id,
                    page_number=page_num or 1,
                    sheet_name=sheet_name,
                    clause_ref=clause_ref,
                ),
                text_span=TextSpanOffset(
                    char_start=ev.span_start or 0,
                    char_end=max(ev.span_end or len(excerpt), (ev.span_start or 0) + 1),
                ),
                exact_supporting_text=excerpt,
                support_kind=sk,
                source_content_hash=hashlib.sha256(excerpt.encode("utf-8")).hexdigest(),
                authority_rank=ev.authority_rank,
                extraction_method=ExtractionMethod.RULES_DETERMINISTIC,
                weight=ev.weight,
            )
        )

    out: list[CommercialConditionModel] = []
    for row in rows:
        lg = row.logic_group_json or {}
        try:
            cat = CommercialCategory(row.parameter_key)
        except ValueError:
            cat = CommercialCategory.ARBITRARY_CUSTOM
        try:
            crit = CommercialCriticality(str(lg.get("criticality", "medium")))
        except ValueError:
            crit = CommercialCriticality.MEDIUM
        try:
            op = ComparisonOperator(row.comparator)
        except ValueError:
            op = ComparisonOperator.NONE
        try:
            eff_state = EffectiveState(row.effective_status)
        except ValueError:
            eff_state = EffectiveState.EFFECTIVE
        norm_dec = None
        if row.normalized_value_decimal is not None:
            try:
                norm_dec = Decimal(row.normalized_value_decimal)
            except Exception:
                norm_dec = None
        out.append(
            CommercialConditionModel(
                condition_id=row.id,
                tender_id=tender_id,
                category=cat,
                custom_category_label=row.parameter_label,
                original_obligation=row.original_wording,
                responsible_party=str(lg.get("responsible_party") or "Bidder"),
                required_action=row.normalized_text or row.original_wording[:160],
                threshold=row.original_value,
                operator=op,
                measurement_unit=row.original_unit,
                normalized_threshold=norm_dec,
                normalized_unit=row.normalized_unit,
                deadline=lg.get("deadline"),
                required_document=lg.get("required_document"),
                exceptions=list(lg.get("exceptions") or []),
                consequence_of_noncompliance=lg.get("consequence"),
                criticality=crit,
                criticality_reason=str(lg.get("criticality_reason") or "Extracted commercial condition"),
                evidence=ev_by_req.get(row.id, []),
                effective_version=row.current_revision_num,
                effective_state=eff_state,
            )
        )
    return out


def _load_clarification_resolutions_map(
    db: Session, tender_id: str
) -> dict[str, tuple[str, str | None, str | None]]:
    decisions = list(
        db.scalars(
            select(HumanReviewDecision)
            .where(
                HumanReviewDecision.tender_pack_id == tender_id,
                HumanReviewDecision.target_type == "clarification",
                HumanReviewDecision.decision == "resolved",
            )
            .order_by(HumanReviewDecision.created_at.asc())
        ).all()
    )
    res: dict[str, tuple[str, str | None, str | None]] = {}
    for dec in decisions:
        ts = dec.created_at.isoformat() if dec.created_at else None
        payload = dec.override_payload_json or {}
        actor = str(payload.get("resolved_by")) if payload.get("resolved_by") else None
        res[dec.target_id] = (dec.rationale or "Resolved by user.", actor, ts)
    return res


def _build_live_compliance_payload(db: Session, tender_id: str):
    from axiom.compliance import (
        CRITICALITY_DISCLAIMER,
        PreBidClarification,
        build_compliance_report,
        load_manufacturer_profile,
    )

    repo = TenderDataRepository(db)
    pack = repo.get_tender(tender_id)
    profile = load_manufacturer_profile(
        db, workspace_id=pack.workspace_id, tender_pack_id=pack.id
    )
    resolutions = _load_clarification_resolutions_map(db, tender_id)
    conditions = _load_commercial_conditions_from_db(db, tender_id)

    live_report = build_compliance_report(
        tender_id=tender_id,
        conditions=conditions,
        requirements=[],
        documents_by_id={},
        fragments=[],
        profile=profile,
        existing_resolutions=resolutions,
    )

    latest_job = db.scalar(
        select(ProcessingJob)
        .where(ProcessingJob.tender_pack_id == tender_id)
        .order_by(ProcessingJob.created_at.desc())
    )
    stored_comp = (latest_job.telemetry_json or {}).get("compliance", {}) if latest_job else {}
    stored_clarifications_raw = list(stored_comp.get("clarifications") or [])

    merged_clarifications: list[PreBidClarification] = []
    seen_clr_ids: set[str] = set()
    for raw_clr in [*stored_clarifications_raw, *(c.model_dump(mode="json") for c in live_report.clarifications)]:
        item = PreBidClarification.model_validate(raw_clr)
        if item.clarification_id in seen_clr_ids:
            continue
        seen_clr_ids.add(item.clarification_id)
        if item.clarification_id in resolutions:
            notes, actor, ts = resolutions[item.clarification_id]
            item = item.model_copy(
                update={
                    "status": "resolved",
                    "resolution_notes": notes,
                    "resolved_by": actor,
                    "resolved_at": ts,
                    "requires_user_action": False,
                }
            )
        merged_clarifications.append(item)

    merged_clarifications.sort(
        key=lambda c: (
            0 if c.status == "open" else 1,
            {"critical": 0, "high": 1, "medium": 2, "low": 3}.get(c.severity, 9),
            c.clarification_id,
        )
    )

    deadlines_payload = (
        live_report.deadlines.model_dump(mode="json")
        if live_report.deadlines.items
        else dict(stored_comp.get("deadlines") or live_report.deadlines.model_dump(mode="json"))
    )
    comm_conflicts_payload = (
        [c.model_dump(mode="json") for c in live_report.commercial_conflicts]
        if live_report.commercial_conflicts
        else list(stored_comp.get("commercial_conflicts") or [])
    )

    clr_responses = [PreBidClarificationResponse.model_validate(c.model_dump(mode="json")) for c in merged_clarifications]
    open_count = sum(1 for c in clr_responses if c.status == "open")
    resolved_count = sum(1 for c in clr_responses if c.status == "resolved")

    return ComplianceReportResponse(
        tender_pack_id=tender_id,
        evaluated_at=live_report.evaluated_at,
        profile_present=profile is not None,
        overall_eligibility_status=live_report.eligibility.overall_status,
        satisfied_count=live_report.eligibility.satisfied_count,
        unsatisfied_count=live_report.eligibility.unsatisfied_count,
        unknown_count=live_report.eligibility.unknown_count,
        exemptions_applied_count=live_report.eligibility.exemptions_applied_count,
        missing_profile_inputs=live_report.eligibility.missing_profile_inputs,
        blocking_condition_ids=live_report.eligibility.blocking_condition_ids,
        dealbreaker_count=live_report.dealbreaker_count,
        eligibility_items=[item.model_dump(mode="json") for item in live_report.eligibility.items],
        deadlines=deadlines_payload,
        checklist=live_report.checklist.model_dump(mode="json"),
        commercial_conflicts=comm_conflicts_payload,
        clarifications=clr_responses,
        open_clarifications_count=open_count,
        resolved_clarifications_count=resolved_count,
        disclaimer=CRITICALITY_DISCLAIMER,
    )


def _to_profile_response(tender_id: str, profile) -> ManufacturerProfileResponse:
    from axiom.api.schemas import CompletedProjectInput

    if profile is None:
        return ManufacturerProfileResponse(
            profile_id=None,
            tender_pack_id=tender_id,
            profile_present=False,
        )
    return ManufacturerProfileResponse(
        profile_id=profile.profile_id,
        tender_pack_id=tender_id,
        profile_present=True,
        origin_kind=profile.origin_kind,
        company_name=profile.company_name,
        average_annual_turnover_usd=(
            float(profile.average_annual_turnover_usd)
            if profile.average_annual_turnover_usd is not None
            else None
        ),
        net_worth_usd=(
            float(profile.net_worth_usd)
            if profile.net_worth_usd is not None
            else None
        ),
        certifications=list(profile.certifications),
        completed_projects=[
            CompletedProjectInput(
                project_name=p.project_name,
                value_usd=float(p.value_usd),
                completion_year=p.completion_year,
                pump_family=p.pump_family,
                scope_summary=p.scope_summary,
            )
            for p in profile.completed_projects
        ],
        approved_manufacturer_status=profile.approved_manufacturer_status,
        approved_authorities=list(profile.approved_authorities),
        available_documents=list(profile.available_documents),
        bid_security_ready=profile.bid_security_ready,
        msme_or_exempt_status=profile.msme_or_exempt_status,
        is_joint_venture=profile.is_joint_venture,
        max_delivery_lead_time_days=profile.max_delivery_lead_time_days,
        custom_qualifications=dict(profile.custom_qualifications),
        updated_at=profile.updated_at.isoformat() if profile.updated_at else None,
    )


@router.get(
    "/{tender_id}/compliance/report",
    response_model=ComplianceReportResponse,
    operation_id="getComplianceReport",
)
def get_compliance_report(
    tender_id: str,
    db: Session = Depends(get_db),
) -> ComplianceReportResponse:
    return _build_live_compliance_payload(db, tender_id)


@router.get(
    "/{tender_id}/compliance/profile",
    response_model=ManufacturerProfileResponse,
    operation_id="getManufacturerProfile",
)
def get_manufacturer_profile(
    tender_id: str,
    db: Session = Depends(get_db),
) -> ManufacturerProfileResponse:
    from axiom.compliance import load_manufacturer_profile

    repo = TenderDataRepository(db)
    pack = repo.get_tender(tender_id)
    profile = load_manufacturer_profile(
        db, workspace_id=pack.workspace_id, tender_pack_id=pack.id
    )
    return _to_profile_response(tender_id, profile)


@router.put(
    "/{tender_id}/compliance/profile",
    response_model=ManufacturerProfileResponse,
    operation_id="upsertManufacturerProfile",
)
def upsert_manufacturer_profile(
    tender_id: str,
    body: ManufacturerProfileRequest,
    db: Session = Depends(get_db),
) -> ManufacturerProfileResponse:
    from decimal import Decimal
    from axiom.compliance import (
        CompletedProjectRecord,
        ManufacturerProfile,
        save_manufacturer_profile,
    )

    repo = TenderDataRepository(db)
    pack = repo.get_tender(tender_id)
    profile = ManufacturerProfile(
        workspace_id=pack.workspace_id,
        tender_pack_id=pack.id,
        company_name=body.company_name,
        average_annual_turnover_usd=(
            Decimal(str(body.average_annual_turnover_usd))
            if body.average_annual_turnover_usd is not None
            else None
        ),
        net_worth_usd=(
            Decimal(str(body.net_worth_usd))
            if body.net_worth_usd is not None
            else None
        ),
        certifications=list(body.certifications),
        completed_projects=[
            CompletedProjectRecord(
                project_name=p.project_name,
                value_usd=Decimal(str(p.value_usd)),
                completion_year=p.completion_year,
                pump_family=p.pump_family,
                scope_summary=p.scope_summary,
            )
            for p in body.completed_projects
        ],
        approved_manufacturer_status=body.approved_manufacturer_status,
        approved_authorities=list(body.approved_authorities),
        available_documents=list(body.available_documents),
        bid_security_ready=body.bid_security_ready,
        msme_or_exempt_status=body.msme_or_exempt_status,
        is_joint_venture=body.is_joint_venture,
        max_delivery_lead_time_days=body.max_delivery_lead_time_days,
        custom_qualifications=dict(body.custom_qualifications),
    )
    saved = save_manufacturer_profile(
        db,
        profile=profile,
        rationale=body.rationale or "Isolated manufacturer capability profile saved by Sales Engineer.",
    )
    db.commit()
    return _to_profile_response(tender_id, saved)


@router.get(
    "/{tender_id}/clarifications",
    response_model=ClarificationListResponse,
    operation_id="listPreBidClarifications",
)
def list_prebid_clarifications(
    tender_id: str,
    status_filter: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> ClarificationListResponse:
    report = _build_live_compliance_payload(db, tender_id)
    items = report.clarifications
    if status_filter in {"open", "resolved"}:
        items = [c for c in items if c.status == status_filter]
    return ClarificationListResponse(
        tender_pack_id=tender_id,
        open_count=report.open_clarifications_count,
        resolved_count=report.resolved_clarifications_count,
        items=items,
    )


@router.post(
    "/{tender_id}/clarifications/{clarification_id}/resolve",
    response_model=PreBidClarificationResponse,
    operation_id="resolvePreBidClarification",
)
def resolve_prebid_clarification(
    tender_id: str,
    clarification_id: str,
    body: ClarificationResolutionRequest,
    db: Session = Depends(get_db),
) -> PreBidClarificationResponse:
    repo = TenderDataRepository(db)
    pack = repo.get_tender(tender_id)
    report_before = _build_live_compliance_payload(db, tender_id)
    target = next(
        (c for c in report_before.clarifications if c.clarification_id == clarification_id),
        None,
    )
    if target is None:
        raise NotFoundError(f"Pre-bid clarification '{clarification_id}' not found for tender {tender_id}.")

    db.add(
        HumanReviewDecision(
            workspace_id=pack.workspace_id,
            tender_pack_id=pack.id,
            target_type="clarification",
            target_id=clarification_id,
            decision="resolved",
            rationale=body.resolution_notes,
            override_payload_json={
                "resolved_by": body.resolved_by,
                "previous_status": target.status,
            },
        )
    )
    for vf in db.scalars(
        select(ValidationFinding).where(
            ValidationFinding.tender_pack_id == pack.id,
            ValidationFinding.finding_type == "prebid_clarification",
        )
    ).all():
        if (vf.results_json or {}).get("clarification_id") == clarification_id:
            vf.resolution_status = "resolved"
            updated_json = dict(vf.results_json or {})
            updated_json["status"] = "resolved"
            updated_json["resolution_notes"] = body.resolution_notes
            updated_json["resolved_by"] = body.resolved_by
            vf.results_json = updated_json
    db.commit()

    report_after = _build_live_compliance_payload(db, tender_id)
    updated = next(
        c for c in report_after.clarifications if c.clarification_id == clarification_id
    )
    return updated


def _build_index_from_persisted_pack(db: Session, tender_id: str, workspace_id: str):
    from axiom.documents.coordinates import TextSpanOffset
    from axiom.documents.document_index import DocumentIndex
    from axiom.documents.fragments import CanonicalFragment, FragmentDisposition, FragmentType
    from axiom.documents.models import (
        CanonicalDocument,
        DocumentProcessingStatus,
        DocumentRevisionMetadata,
        DocumentRole,
    )

    doc_rows = list(
        db.scalars(select(Document).where(Document.tender_pack_id == tender_id)).all()
    )
    frag_rows = list(
        db.scalars(
            select(DocumentFragment)
            .where(DocumentFragment.tender_pack_id == tender_id)
            .order_by(DocumentFragment.page_number.asc(), DocumentFragment.created_at.asc())
        ).all()
    )
    frags_by_doc: dict[str, list[CanonicalFragment]] = {}
    for idx, fr in enumerate(frag_rows):
        try:
            disp = FragmentDisposition(fr.disposition)
        except ValueError:
            disp = FragmentDisposition.UNRESOLVED
        try:
            ftype = FragmentType(fr.fragment_type)
        except ValueError:
            ftype = FragmentType.PARAGRAPH
        cfrag = CanonicalFragment(
            fragment_id=fr.id,
            document_id=fr.document_id,
            tender_pack_id=fr.tender_pack_id,
            workspace_id=fr.workspace_id,
            page_number=fr.page_number,
            sheet_name=fr.sheet_name,
            clause_ref=fr.clause_ref,
            text_offsets=TextSpanOffset(char_start=0, char_end=max(len(fr.raw_text), 1)),
            original_text=fr.raw_text,
            normalized_text=fr.normalized_text,
            reading_order=idx,
            disposition_status=disp,
            fragment_type=ftype,
            content_hash=fr.sha256,
        )
        frags_by_doc.setdefault(fr.document_id, []).append(cfrag)

    dindex = DocumentIndex()
    for d in doc_rows:
        try:
            role = DocumentRole(d.document_role)
        except ValueError:
            role = DocumentRole.UNKNOWN
        try:
            st = DocumentProcessingStatus(d.status)
        except ValueError:
            st = DocumentProcessingStatus.CANONICALIZED
        cdoc = CanonicalDocument(
            document_id=d.id,
            workspace_id=d.workspace_id,
            tender_pack_id=d.tender_pack_id,
            original_filename=d.original_filename,
            sanitized_filename=d.sanitized_filename,
            content_hash=d.sha256,
            mime_type=d.mime_type,
            detected_type=d.detected_type,
            byte_size=d.byte_size,
            document_role=role,
            revision_metadata=DocumentRevisionMetadata(
                version_label=d.version_label,
                authority_rank=d.authority_rank,
                supersedes_document_id=d.supersedes_document_id,
            ),
            processing_status=st,
            page_or_sheet_count=d.page_count,
        )
        dindex.add_document(cdoc)
        for cfrag in frags_by_doc.get(d.id, []):
            dindex.add_fragment(cfrag)
    return dindex, doc_rows


@router.get(
    "/{tender_id}/hypercore/metrics",
    response_model=HyperCoreMetricsResponse,
    operation_id="getHyperCoreMetrics",
)
def get_hypercore_metrics(
    tender_id: str,
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> HyperCoreMetricsResponse:
    from axiom.hypercore import HyperCoreCacheStore, ResourceController
    from axiom.providers.provider_health import list_all_provider_health
    from axiom.providers.usage_tracker import get_global_usage_tracker

    repo = TenderDataRepository(db)
    pack = repo.get_tender(tender_id)
    latest_job = db.scalar(
        select(ProcessingJob)
        .where(ProcessingJob.tender_pack_id == tender_id)
        .order_by(ProcessingJob.created_at.desc())
    )
    telem = dict(latest_job.telemetry_json or {}) if latest_job else {}
    ext_meta = dict(telem.get("extraction") or {})
    run_metrics = dict(telem.get("hypercore") or ext_meta.get("hypercore") or {})
    live_ai = get_global_usage_tracker().get_tender_snapshot(tender_id)
    if live_ai.get("provider_request_count", 0) > 0 or not run_metrics.get("active_provider"):
        for k, v in live_ai.items():
            run_metrics.setdefault(k, v)
    run_metrics["provider_availability"] = {
        pid: rec.health_state for pid, rec in list_all_provider_health().items()
    }
    cstore = HyperCoreCacheStore(settings.cache_location)
    rc = ResourceController(max_workers=settings.worker_concurrency)
    res_stats = rc.snapshot_stats()
    rc.shutdown(wait=False)

    return HyperCoreMetricsResponse(
        tender_pack_id=tender_id,
        profile_name=str(
            ext_meta.get("hypercore_profile")
            or (latest_job.profile if latest_job else settings.default_profile)
        ),
        latest_run_metrics=run_metrics,
        dag_summary=dict(telem.get("hypercore_dag") or {}),
        working_memory_summary=dict(telem.get("working_memory") or ext_meta.get("working_memory") or {}),
        cache_stats=cstore.stats(workspace_id=pack.workspace_id),
        resource_stats=res_stats,
    )


@router.get(
    "/{tender_id}/hypercore/search",
    response_model=HyperCoreSearchResponse,
    operation_id="searchHyperCoreIndex",
)
def search_hypercore_index(
    tender_id: str,
    q: str = Query(..., min_length=1, max_length=200),
    limit: int = Query(default=15, ge=1, le=50),
    item_kind: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> HyperCoreSearchResponse:
    from axiom.hypercore import HyperCoreDependencyIndex
    from axiom.requirements.models import ParameterValueType, RequirementCategory, TechnicalRequirementIR

    repo = TenderDataRepository(db)
    pack = repo.get_tender(tender_id)
    dindex, _ = _build_index_from_persisted_pack(db, tender_id, pack.workspace_id)
    frags = [
        f
        for d in dindex.list_documents()
        for f in dindex.fragments_for_document(d.document_id)
    ]
    req_rows = list(
        db.scalars(
            select(Requirement).where(
                Requirement.tender_pack_id == tender_id,
                Requirement.effective_status == "effective",
            )
        ).all()
    )
    ir_reqs: list[TechnicalRequirementIR] = []
    for row in req_rows:
        try:
            cat = RequirementCategory(row.domain)
        except ValueError:
            cat = RequirementCategory.UNUSUAL_BESPOKE
        ir_reqs.append(
            TechnicalRequirementIR(
                requirement_id=row.id,
                tender_id=tender_id,
                associated_pump_id=row.entity_id,
                category=cat,
                canonical_parameter_name=row.parameter_key,
                original_wording=row.original_wording,
                original_value=row.original_value,
                original_unit=row.original_unit,
                value_type=ParameterValueType.SCALAR,
                semantic_fingerprint=row.semantic_fingerprint,
            )
        )

    dep_idx = HyperCoreDependencyIndex(tender_pack_id=tender_id)
    dep_idx.build_index(
        fragments=frags,
        pumps=[],
        technical_requirements=ir_reqs,
        commercial_conditions=[],
    )
    hits = dep_idx.search_fts(q, limit=limit, item_kind=item_kind)
    dep_idx.close()

    return HyperCoreSearchResponse(
        tender_pack_id=tender_id,
        query=q,
        total=len(hits),
        hits=[
            HyperCoreSearchHitResponse(
                item_id=h.item_id,
                item_kind=h.item_kind,
                document_id=h.document_id,
                title_or_param=h.title_or_param,
                snippet=h.snippet,
                bm25_score=h.bm25_score,
            )
            for h in hits
        ],
    )


@router.post(
    "/{tender_id}/hypercore/incremental-run",
    response_model=HyperCoreIncrementalRunResponse,
    operation_id="runHyperCoreIncremental",
)
def run_hypercore_incremental(
    tender_id: str,
    body: HyperCoreIncrementalRunRequest,
    request: Request,
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> HyperCoreIncrementalRunResponse:
    from axiom.hypercore import HyperCoreCacheStore, compile_incremental_tender

    repo = TenderDataRepository(db)
    pack = repo.get_tender(tender_id)
    principal = getattr(request.state, "principal", None)
    enforce_analysis_guards(
        db,
        principal=principal,
        settings=settings,
        workspace_id=pack.workspace_id,
        external_data_authorized=body.external_data_authorized,
        request=request,
    )
    all_docs, doc_count = repo.list_documents(tender_id, page=1, page_size=settings.max_files_per_pack)
    if doc_count == 0:
        raise ValidationError(
            "Cannot run incremental compilation before uploading tender documents.",
            details={"tender_id": tender_id},
        )

    latest_job = db.scalar(
        select(ProcessingJob)
        .where(ProcessingJob.tender_pack_id == tender_id)
        .order_by(ProcessingJob.created_at.desc())
    )
    cstore = HyperCoreCacheStore(settings.cache_location)
    prior_hashes = (
        dict(((latest_job.telemetry_json or {}).get("extraction") or {}).get("hypercore_doc_hashes") or {})
        if latest_job
        else {}
    )
    if not prior_hashes:
        prior_doc_index_arg = None
    else:
        from axiom.documents.document_index import DocumentIndex

        full_persisted_idx, _ = _build_index_from_persisted_pack(db, tender_id, pack.workspace_id)
        prior_doc_index_arg = DocumentIndex()
        for pdoc in full_persisted_idx.list_documents():
            if pdoc.document_id in prior_hashes and pdoc.content_hash == prior_hashes[pdoc.document_id]:
                prior_doc_index_arg.add_document(pdoc)
                for pfrag in full_persisted_idx.fragments_for_document(pdoc.document_id):
                    prior_doc_index_arg.add_fragment(pfrag)

    inc_res = compile_incremental_tender(
        settings=settings,
        session=db,
        pack=pack,
        all_db_documents=all_docs,
        prior_doc_index=prior_doc_index_arg,
        tender_id=pack.id,
        workspace_id=pack.workspace_id,
        profile_name=body.profile,
        external_data_authorized=body.external_data_authorized,
        cache_store=cstore,
    )

    job = repo.create_processing_job(
        workspace_id=pack.workspace_id,
        tender_pack_id=pack.id,
        profile=body.profile,
        trigger_type="amendment",
        doc_count=len(all_docs),
    )
    job.status = "completed"
    extractor = HybridExtractionPipeline(
        settings,
        external_data_authorized=body.external_data_authorized,
    )
    extractor.persist_extraction_result(
        db,
        pack=pack,
        job=job,
        extraction=inc_res.extraction,
    )

    return HyperCoreIncrementalRunResponse(
        tender_pack_id=tender_id,
        profile_name=body.profile,
        changed_document_ids=inc_res.changed_document_ids,
        unchanged_document_ids=inc_res.unchanged_document_ids,
        global_invalidation=inc_res.invalidation.global_invalidation,
        invalidation_reasons=inc_res.invalidation.reasons,
        affected_dependency_nodes=inc_res.metrics.affected_dependency_nodes,
        added_fingerprints_count=len(inc_res.fingerprint_diffs.added_fingerprints),
        removed_fingerprints_count=len(inc_res.fingerprint_diffs.removed_fingerprints),
        unchanged_fingerprints_count=len(inc_res.fingerprint_diffs.unchanged_fingerprints),
        metrics=inc_res.metrics.model_dump(mode="json"),
    )


@router.post(
    "/{tender_id}/hypercore/cache/invalidate",
    response_model=HyperCoreCacheInvalidateResponse,
    operation_id="invalidateHyperCoreCache",
)
def invalidate_hypercore_cache(
    tender_id: str,
    body: HyperCoreCacheInvalidateRequest | None = None,
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> HyperCoreCacheInvalidateResponse:
    from axiom.hypercore import ALL_CACHE_NAMESPACES, HyperCoreCacheStore

    repo = TenderDataRepository(db)
    pack = repo.get_tender(tender_id)
    cstore = HyperCoreCacheStore(settings.cache_location)
    ns_arg = None
    if body and body.namespace:
        if body.namespace not in ALL_CACHE_NAMESPACES:
            raise ValidationError(
                f"Unknown cache namespace '{body.namespace}'.",
                details={"allowed": list(ALL_CACHE_NAMESPACES)},
            )
        ns_arg = body.namespace  # type: ignore[assignment]
    removed = cstore.invalidate_namespace(workspace_id=pack.workspace_id, namespace=ns_arg)
    return HyperCoreCacheInvalidateResponse(
        tender_pack_id=tender_id,
        workspace_id=pack.workspace_id,
        removed_entries=removed,
        cache_stats=cstore.stats(workspace_id=pack.workspace_id),
    )
