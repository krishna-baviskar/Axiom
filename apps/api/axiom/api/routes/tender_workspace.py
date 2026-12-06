"""Phase 11 SaaS workspace tender endpoints: content streaming, spreadsheets, jobs, overview, pump detail, graph summary, and exports."""

from __future__ import annotations

import hashlib
import json
import math
import threading
import uuid
from datetime import datetime, timezone
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Request, Response, status
from openpyxl import load_workbook
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from axiom.api.deps import get_app_settings, get_db
from axiom.api.routes.tenders import (
    _build_live_compliance_payload,
    _emit_stage_event,
    _run_async_analysis_worker,
    _to_job_response,
    _to_pack_response,
    _to_requirement_response,
    enforce_analysis_guards,
    get_engineering_report,
    get_tender_timeline,
    get_zero_loss_report,
)
from axiom.api.schemas import (
    DocumentDeleteResponse,
    DocumentSpreadsheetResponse,
    EvidenceReferenceResponse,
    ExportArtifactDeleteResponse,
    ExportArtifactListResponse,
    ExportArtifactResponse,
    GraphSummaryNode,
    GraphSummaryResponse,
    ProcessingJobListResponse,
    ProcessingJobResponse,
    PumpDetailResponse,
    PumpEntityResponse,
    RequirementResponse,
    RequirementRevisionResponse,
    SpreadsheetSheetData,
    TenderDeleteResponse,
    TenderOverviewResponse,
    ValidationFindingResponse,
)
from axiom.core.config import Settings
from axiom.core.errors import NotFoundError, ValidationError
from axiom.entities.relationship_graph import load_graph_from_db
from axiom.exports import (
    build_structured_json_export_dict,
    build_tender_excel_bytes,
    build_tender_pdf_bytes,
    build_tender_printable_html,
    export_clarifications_bytes,
    validate_excel_workbook_bytes,
    validate_json_export_payload,
    validate_report_outputs,
)
from axiom.persistence.models import (
    Document,
    DocumentFragment,
    EvidenceReference,
    ExportArtifact,
    ProcessingJob,
    PumpEntity,
    Requirement,
    RequirementRevision,
    TenderPack,
    ValidationFinding,
)
from axiom.persistence.repositories import TenderDataRepository
from axiom.security.audit import record_audit_event
from axiom.security.auth import AuthPrincipal, enforce_tender_scope_and_auth, require_tender_access
from axiom.security.files import resolve_confined_path, sanitize_filename
from axiom.security.maintenance import delete_tender_pack_and_assets

router = APIRouter(
    prefix="/api/v1/tenders",
    tags=["tenders-workspace"],
    dependencies=[Depends(enforce_tender_scope_and_auth)],
)


def _persist_export_artifact(
    db: Session,
    *,
    settings: Settings,
    principal: AuthPrincipal | None,
    pack: TenderPack,
    fmt: str,
    filename: str,
    content_bytes: bytes,
    request: Request | None = None,
) -> ExportArtifact:
    safe_name = sanitize_filename(filename)
    storage_key = f"{pack.workspace_id}/{pack.id}/{uuid.uuid4()}_{safe_name}"
    dest = resolve_confined_path(settings.export_location, storage_key)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(content_bytes)
    sha256 = hashlib.sha256(content_bytes).hexdigest()

    row = ExportArtifact(
        workspace_id=pack.workspace_id,
        tender_pack_id=pack.id,
        created_by_user_id=principal.user_id if principal else None,
        format=fmt,
        filename=safe_name,
        storage_key=storage_key,
        byte_size=len(content_bytes),
        sha256=sha256,
    )
    db.add(row)
    db.commit()
    db.refresh(row)

    record_audit_event(
        db,
        event_type="export.generated",
        outcome="success",
        workspace_id=pack.workspace_id,
        actor=principal,
        resource_type="export_artifact",
        resource_id=row.id,
        request=request,
        metadata={"format": fmt, "byte_size": len(content_bytes)},
    )
    return row


def _safe_header_filename(name: str) -> str:
    ascii_safe = "".join(ch if ch.isalnum() or ch in ("-", "_", ".") else "_" for ch in name)
    return ascii_safe[:120] or "axiom_document"


def _pump_to_response(p: PumpEntity) -> PumpEntityResponse:
    return PumpEntityResponse(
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


@router.delete(
    "/{tender_id}/documents/{document_id}",
    response_model=DocumentDeleteResponse,
    operation_id="deleteTenderDocument",
)
def delete_tender_document(
    tender_id: str,
    document_id: str,
    request: Request,
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> DocumentDeleteResponse:
    """Safely remove an uploaded document and delete unreferenced confined binary storage."""
    repo = TenderDataRepository(db)
    doc = repo.get_document(tender_id, document_id)
    workspace_id = doc.workspace_id
    storage_key = doc.storage_key
    db.delete(doc)
    db.commit()

    # Only delete blob on disk if no remaining DB document points to same storage_key
    remaining = int(
        db.scalar(
            select(func.count())
            .select_from(Document)
            .where(Document.storage_key == storage_key)
        )
        or 0
    )
    if remaining == 0:
        try:
            blob_path = resolve_confined_path(settings.storage_location, storage_key)
            if blob_path.exists() and blob_path.is_file():
                blob_path.unlink()
        except Exception:
            pass

    principal = getattr(request.state, "principal", None)
    record_audit_event(
        db,
        event_type="document.deleted",
        outcome="success",
        workspace_id=workspace_id,
        actor=principal,
        resource_type="document",
        resource_id=document_id,
        request=request,
        metadata={"tender_pack_id": tender_id},
    )

    return DocumentDeleteResponse(
        tender_pack_id=tender_id,
        document_id=document_id,
        deleted=True,
    )


@router.delete(
    "/{tender_id}",
    response_model=TenderDeleteResponse,
    operation_id="deleteTender",
)
def delete_tender_pack(
    tender_id: str,
    request: Request,
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> TenderDeleteResponse:
    """Delete an entire tender pack alongside its storage files, exports, and extracted facts."""
    principal: AuthPrincipal | None = getattr(request.state, "principal", None)
    if principal is not None:
        pack = require_tender_access(db, principal, tender_id, min_role="owner", request=request)
    else:
        pack = TenderDataRepository(db).get_tender(tender_id)

    ws_id = pack.workspace_id
    counts = delete_tender_pack_and_assets(db, settings=settings, pack=pack)
    record_audit_event(
        db,
        event_type="tender.deleted",
        outcome="success",
        workspace_id=ws_id,
        actor=principal,
        resource_type="tender_pack",
        resource_id=tender_id,
        request=request,
        metadata=counts,
    )
    return TenderDeleteResponse(
        tender_pack_id=tender_id,
        workspace_id=ws_id,
        deleted=True,
        **counts,
    )


@router.get(
    "/{tender_id}/documents/{document_id}/content",
    operation_id="getTenderDocumentContent",
)
def get_tender_document_content(
    tender_id: str,
    document_id: str,
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> Response:
    """Stream confined original uploaded file for authenticated PDF.js, image, or text viewing."""
    repo = TenderDataRepository(db)
    doc = repo.get_document(tender_id, document_id)
    file_path = resolve_confined_path(settings.storage_location, doc.storage_key)
    if not file_path.exists() or not file_path.is_file():
        raise NotFoundError(
            "Stored document binary is unavailable on disk.",
            details={"tender_id": tender_id, "document_id": document_id},
        )
    content = file_path.read_bytes()
    safe_name = _safe_header_filename(doc.original_filename)
    return Response(
        content=content,
        media_type=doc.mime_type or "application/octet-stream",
        headers={
            "Content-Disposition": f"inline; filename=\"{safe_name}\"; filename*=UTF-8''{quote(doc.original_filename)}",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox; default-src 'none'",
            "Cache-Control": "no-store",
        },
    )


@router.get(
    "/{tender_id}/documents/{document_id}/spreadsheet",
    response_model=DocumentSpreadsheetResponse,
    operation_id="getTenderDocumentSpreadsheet",
)
def get_tender_document_spreadsheet(
    tender_id: str,
    document_id: str,
    max_rows_per_sheet: int = Query(default=150, ge=10, le=500),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> DocumentSpreadsheetResponse:
    """Extract bounded spreadsheet cells and merged ranges for interactive evidence highlighting."""
    repo = TenderDataRepository(db)
    doc = repo.get_document(tender_id, document_id)
    if doc.detected_type != "xlsx":
        raise ValidationError(
            "Spreadsheet view is only available for XLSX workbook documents.",
            details={"document_id": document_id, "detected_type": doc.detected_type},
        )
    file_path = resolve_confined_path(settings.storage_location, doc.storage_key)
    if not file_path.exists():
        raise NotFoundError("Stored spreadsheet binary not found.")

    wb = load_workbook(filename=file_path, read_only=False, data_only=False)
    try:
        sheets: list[SpreadsheetSheetData] = []
        cell_budget = settings.max_xlsx_cells_per_sheet
        for ws in wb.worksheets[:24]:
            max_r = int(ws.max_row or 0)
            max_c = int(ws.max_column or 0)
            limit_r = min(max_r, max_rows_per_sheet)
            limit_c = min(max_c, 40)
            if limit_r * max(1, limit_c) > cell_budget:
                limit_r = max(1, cell_budget // max(1, limit_c))
            rows_out: list[list[str]] = []
            for r_idx in range(1, limit_r + 1):
                row_vals = [
                    str(ws.cell(row=r_idx, column=c_idx).value)
                    if ws.cell(row=r_idx, column=c_idx).value is not None
                    else ""
                    for c_idx in range(1, limit_c + 1)
                ]
                rows_out.append(row_vals)
            sheets.append(
                SpreadsheetSheetData(
                    sheet_name=ws.title,
                    max_row=max_r,
                    max_column=max_c,
                    truncated=(max_r > limit_r or max_c > limit_c),
                    merged_ranges=[str(mr) for mr in ws.merged_cells.ranges][:200],
                    rows=rows_out,
                )
            )
    finally:
        wb.close()

    return DocumentSpreadsheetResponse(
        tender_pack_id=tender_id,
        document_id=document_id,
        filename=doc.original_filename,
        sheets=sheets,
    )


@router.get(
    "/{tender_id}/jobs",
    response_model=ProcessingJobListResponse,
    operation_id="listProcessingJobs",
)
def list_processing_jobs(
    tender_id: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> ProcessingJobListResponse:
    """List processing jobs for a tender pack ordered newest first."""
    repo = TenderDataRepository(db)
    repo.get_tender(tender_id)
    stmt = (
        select(ProcessingJob)
        .where(ProcessingJob.tender_pack_id == tender_id)
        .order_by(ProcessingJob.created_at.desc())
    )
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = list(db.scalars(stmt.offset((page - 1) * page_size).limit(page_size)).all())
    return ProcessingJobListResponse(
        items=[_to_job_response(j) for j in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=math.ceil(total / page_size) if total else 0,
    )


@router.post(
    "/{tender_id}/jobs/{job_id}/retry",
    response_model=ProcessingJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    operation_id="retryProcessingJob",
)
def retry_processing_job(
    tender_id: str,
    job_id: str,
    request: Request,
    external_data_authorized: bool = Query(default=False),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> ProcessingJobResponse:
    """Create a fresh background recovery job matching a prior job profile."""
    repo = TenderDataRepository(db)
    pack = repo.get_tender(tender_id)
    prior_job = repo.get_job(tender_id, job_id)
    _, doc_count = repo.list_documents(tender_id, page=1, page_size=settings.max_files_per_pack)
    if doc_count == 0:
        raise ValidationError("Cannot retry analysis with zero documents uploaded.")

    principal = getattr(request.state, "principal", None)
    enforce_analysis_guards(
        db,
        principal=principal,
        settings=settings,
        workspace_id=pack.workspace_id,
        external_data_authorized=external_data_authorized,
        request=request,
    )

    new_job = repo.create_processing_job(
        workspace_id=pack.workspace_id,
        tender_pack_id=pack.id,
        profile=prior_job.profile,
        trigger_type="profile_rerun",
        doc_count=doc_count,
    )
    new_job.status = "running"
    new_job.current_stage = "ingestion"
    new_job.progress_pct = 5.0
    _emit_stage_event(
        db,
        workspace_id=pack.workspace_id,
        tender_pack_id=pack.id,
        job_id=new_job.id,
        stage="ingestion",
        event_type="job_retried",
        message=f"Retrying analysis after job {prior_job.id[:8]} with '{prior_job.profile}' profile.",
        payload={"retried_from_job_id": prior_job.id},
    )
    db.commit()
    db.refresh(new_job)
    record_audit_event(
        db,
        event_type="job.retried",
        outcome="success",
        workspace_id=pack.workspace_id,
        actor=principal,
        resource_type="processing_job",
        resource_id=new_job.id,
        request=request,
        metadata={"retried_from": prior_job.id, "profile": prior_job.profile},
    )

    worker = threading.Thread(
        target=_run_async_analysis_worker,
        kwargs={
            "session_factory": request.app.state.session_factory,
            "settings": settings,
            "tender_id": pack.id,
            "job_id": new_job.id,
            "profile": prior_job.profile,
            "trigger_type": "profile_rerun",
            "external_data_authorized": external_data_authorized,
        },
        daemon=True,
    )
    worker.start()
    return _to_job_response(new_job)


@router.get(
    "/{tender_id}/overview",
    response_model=TenderOverviewResponse,
    operation_id="getTenderOverview",
)
def get_tender_overview(
    tender_id: str,
    db: Session = Depends(get_db),
) -> TenderOverviewResponse:
    """Return Sales Engineer priority tender intelligence metrics."""
    repo = TenderDataRepository(db)
    pack = repo.get_tender(tender_id)
    doc_count = repo.count_pack_documents(tender_id)
    pumps, _ = repo.list_pumps(tender_id, page=1, page_size=500)
    new_pumps = [p for p in pumps if p.lifecycle_class == "new_equipment"]
    total_qty = sum(int(p.quantity_requested) for p in new_pumps if p.quantity_requested is not None)

    tech_count = int(
        db.scalar(
            select(func.count())
            .select_from(Requirement)
            .where(
                Requirement.tender_pack_id == tender_id,
                Requirement.domain.notin_(["commercial", "eligibility"]),
                Requirement.effective_status == "effective",
            )
        )
        or 0
    )
    comm_count = int(
        db.scalar(
            select(func.count())
            .select_from(Requirement)
            .where(
                Requirement.tender_pack_id == tender_id,
                Requirement.domain.in_(["commercial", "eligibility"]),
                Requirement.effective_status == "effective",
            )
        )
        or 0
    )
    active_amendments = int(
        db.scalar(
            select(func.count())
            .select_from(RequirementRevision)
            .where(
                RequirementRevision.requirement_id.in_(
                    select(Requirement.id).where(Requirement.tender_pack_id == tender_id)
                ),
                RequirementRevision.revision_num > 1,
            )
        )
        or 0
    )
    unresolved_refs = int(
        db.scalar(
            select(func.count())
            .select_from(ValidationFinding)
            .where(
                ValidationFinding.tender_pack_id == tender_id,
                ValidationFinding.finding_type.in_(
                    ["unresolved_cross_reference", "unresolved_authority_conflict"]
                ),
                ValidationFinding.resolution_status == "open",
            )
        )
        or 0
    )
    eng = get_engineering_report(tender_id, db=db)
    comp = _build_live_compliance_payload(db, tender_id)
    zl = get_zero_loss_report(tender_id, db=db)

    latest_job = db.scalar(
        select(ProcessingJob)
        .where(ProcessingJob.tender_pack_id == tender_id)
        .order_by(ProcessingJob.created_at.desc())
    )

    return TenderOverviewResponse(
        tender_pack=_to_pack_response(pack, doc_count),
        requested_pump_entities_count=len(new_pumps),
        all_equipment_mentions_count=len(pumps),
        total_requested_quantity=total_qty,
        technical_requirements_count=tech_count,
        commercial_conditions_count=comm_count,
        critical_deadlines=list(comp.deadlines.get("events", [])) if isinstance(comp.deadlines, dict) else [],
        engineering_contradictions_count=eng.definite_contradictions_count,
        engineering_concerns_count=eng.engineering_concerns_count,
        active_amendments_count=active_amendments,
        unresolved_references_count=unresolved_refs,
        open_clarifications_count=comp.open_clarifications_count,
        eligibility_status=comp.overall_eligibility_status,
        document_coverage_ratio=zl.coverage.fragment_accounting_coverage if zl.coverage.total_fragments else None,
        evidence_link_coverage_ratio=(
            zl.coverage.evidence_linked_requirement_coverage if zl.coverage.total_fragments else None
        ),
        latest_job=_to_job_response(latest_job) if latest_job else None,
    )


def _group_bucket_for_requirement(req: Requirement) -> str:
    domain = (req.domain or "").lower()
    key = (req.parameter_key or "").lower()
    if any(k in key for k in ("flow", "head", "npsh", "efficiency", "bep", "shutoff", "pressure")) or domain == "hydraulic":
        return "hydraulic"
    if any(k in key for k in ("fluid", "liquid", "viscosity", "density", "temp", "solids", "ph", "chloride")) or domain == "fluid":
        return "fluid"
    if any(k in key for k in ("motor", "volt", "freq", "phase", "ip_", "hazardous", "atex", "power", "speed", "rpm")) or domain == "electrical":
        return "electrical"
    if any(k in key for k in ("casing", "impeller", "seal", "bearing", "material", "flange", "nozzle")) or domain == "mechanical":
        return "mechanical"
    if any(k in key for k in ("install", "foundation", "baseplate", "piping", "commission", "elevation")):
        return "installation"
    if any(k in key for k in ("api", "iso", "test", "witness", "hydro", "inspect", "standard")) or domain in {"standards", "testing"}:
        return "standards_and_testing"
    if domain in {"special", "unusual_bespoke"}:
        return "special"
    return "general"


@router.get(
    "/{tender_id}/pumps/{pump_id}",
    response_model=PumpDetailResponse,
    operation_id="getTenderPumpDetail",
)
def get_tender_pump_detail(
    tender_id: str,
    pump_id: str,
    db: Session = Depends(get_db),
) -> PumpDetailResponse:
    """Return full Sales Engineer pump detail grouped by specification discipline with evidence and findings."""
    repo = TenderDataRepository(db)
    repo.get_tender(tender_id)
    pump = db.scalar(
        select(PumpEntity).where(
            PumpEntity.tender_pack_id == tender_id,
            PumpEntity.id == pump_id,
        )
    )
    if pump is None:
        raise NotFoundError(
            "Pump entity not found in tender pack.",
            details={"tender_id": tender_id, "pump_id": pump_id},
        )

    reqs = list(
        db.scalars(
            select(Requirement)
            .where(Requirement.tender_pack_id == tender_id, Requirement.entity_id == pump_id)
            .order_by(Requirement.parameter_key.asc())
        ).all()
    )
    req_ids = [r.id for r in reqs]
    grouped: dict[str, list[RequirementResponse]] = {
        "general": [],
        "hydraulic": [],
        "fluid": [],
        "mechanical": [],
        "electrical": [],
        "installation": [],
        "standards_and_testing": [],
        "special": [],
    }
    req_responses: list[RequirementResponse] = []
    for r in reqs:
        dto = _to_requirement_response(r)
        req_responses.append(dto)
        grouped[_group_bucket_for_requirement(r)].append(dto)

    ev_rows = (
        list(
            db.scalars(
                select(EvidenceReference)
                .where(
                    EvidenceReference.tender_pack_id == tender_id,
                    EvidenceReference.requirement_id.in_(req_ids),
                )
                .order_by(EvidenceReference.authority_rank.asc())
            ).all()
        )
        if req_ids
        else []
    )
    rev_rows = (
        list(
            db.scalars(
                select(RequirementRevision)
                .where(RequirementRevision.requirement_id.in_(req_ids))
                .order_by(RequirementRevision.revision_num.asc())
            ).all()
        )
        if req_ids
        else []
    )
    finding_rows = list(
        db.scalars(
            select(ValidationFinding)
            .where(
                ValidationFinding.tender_pack_id == tender_id,
                ValidationFinding.entity_id == pump_id,
            )
            .order_by(ValidationFinding.created_at.desc())
        ).all()
    )

    return PumpDetailResponse(
        tender_pack_id=tender_id,
        pump=_pump_to_response(pump),
        requirements=req_responses,
        grouped_requirements=grouped,
        evidence=[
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
            for e in ev_rows
        ],
        revisions=[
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
            for rev in rev_rows
        ],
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
            for f in finding_rows
        ],
    )


@router.get(
    "/{tender_id}/graph/summary",
    response_model=GraphSummaryResponse,
    operation_id="getGraphSummary",
)
def get_graph_summary(
    tender_id: str,
    node_type: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=128),
    limit: int = Query(default=40, ge=5, le=120),
    db: Session = Depends(get_db),
) -> GraphSummaryResponse:
    """Return bounded, labeled graph nodes and entity counts for lazy React Flow exploration."""
    repo = TenderDataRepository(db)
    repo.get_tender(tender_id)
    graph = load_graph_from_db(db, tender_id)

    degrees: dict[str, int] = {}
    for u, v in graph.nx_graph.edges():
        degrees[u] = degrees.get(u, 0) + 1
        degrees[v] = degrees.get(v, 0) + 1

    candidates: list[GraphSummaryNode] = []
    docs = list(db.scalars(select(Document).where(Document.tender_pack_id == tender_id)).all())
    for d in docs:
        ntype = "amendment" if d.document_role in {"corrigendum", "addendum", "clarification"} else "document"
        candidates.append(
            GraphSummaryNode(
                id=d.id,
                node_type=ntype,
                label=d.original_filename,
                subtitle=f"Role: {d.document_role} | Rev: {d.version_label}",
                degree=degrees.get(d.id, 0),
                metadata={"role": d.document_role, "status": d.status},
            )
        )

    pumps = list(db.scalars(select(PumpEntity).where(PumpEntity.tender_pack_id == tender_id)).all())
    for p in pumps:
        candidates.append(
            GraphSummaryNode(
                id=p.id,
                node_type="pump",
                label=p.primary_tag,
                subtitle=f"{p.service_name or 'Pump'} ({p.lifecycle_class})",
                degree=degrees.get(p.id, 0),
                metadata={"lifecycle_class": p.lifecycle_class, "quantity": p.quantity_requested},
            )
        )

    reqs = list(
        db.scalars(
            select(Requirement)
            .where(Requirement.tender_pack_id == tender_id)
            .limit(80)
        ).all()
    )
    for r in reqs:
        ntype = "commercial_obligation" if r.domain in {"commercial", "eligibility"} else "technical_requirement"
        candidates.append(
            GraphSummaryNode(
                id=r.id,
                node_type=ntype,
                label=f"{r.parameter_label}: {r.original_value}",
                subtitle=f"{r.domain} ({r.effective_status})",
                degree=degrees.get(r.id, 0),
                metadata={"domain": r.domain, "status": r.effective_status},
            )
        )

    findings = list(
        db.scalars(
            select(ValidationFinding).where(ValidationFinding.tender_pack_id == tender_id).limit(40)
        ).all()
    )
    for vf in findings:
        candidates.append(
            GraphSummaryNode(
                id=vf.id,
                node_type="finding",
                label=vf.title,
                subtitle=f"{vf.severity.upper()} | {vf.finding_type}",
                degree=degrees.get(vf.id, 0),
                metadata={"severity": vf.severity},
            )
        )

    frags = list(
        db.scalars(
            select(DocumentFragment).where(DocumentFragment.tender_pack_id == tender_id).limit(40)
        ).all()
    )
    for fr in frags:
        candidates.append(
            GraphSummaryNode(
                id=fr.id,
                node_type="evidence",
                label=f"{fr.clause_ref or f'Page {fr.page_number}'}",
                subtitle=fr.raw_text[:80],
                degree=degrees.get(fr.id, 0),
                metadata={"page_number": fr.page_number, "disposition": fr.disposition},
            )
        )

    type_counts: dict[str, int] = {}
    for c in candidates:
        type_counts[c.node_type] = type_counts.get(c.node_type, 0) + 1

    filtered = candidates
    if node_type:
        filtered = [c for c in filtered if c.node_type == node_type]
    if search and search.strip():
        q = search.strip().lower()
        filtered = [
            c
            for c in filtered
            if q in c.label.lower() or (c.subtitle and q in c.subtitle.lower()) or q in c.id.lower()
        ]
    filtered.sort(key=lambda item: (-item.degree, item.node_type, item.label))

    return GraphSummaryResponse(
        tender_pack_id=tender_id,
        total_nodes=len(candidates),
        total_edges=graph.nx_graph.number_of_edges(),
        type_counts=type_counts,
        nodes=filtered[:limit],
    )


@router.get(
    "/{tender_id}/exports",
    response_model=ExportArtifactListResponse,
    operation_id="listExportArtifacts",
)
def list_export_artifacts(
    tender_id: str,
    db: Session = Depends(get_db),
) -> ExportArtifactListResponse:
    """List persisted export artifacts generated for this tender pack."""
    TenderDataRepository(db).get_tender(tender_id)
    rows = list(
        db.scalars(
            select(ExportArtifact)
            .where(ExportArtifact.tender_pack_id == tender_id)
            .order_by(ExportArtifact.created_at.desc())
        ).all()
    )
    return ExportArtifactListResponse(
        tender_pack_id=tender_id,
        total=len(rows),
        items=[
            ExportArtifactResponse(
                id=r.id,
                workspace_id=r.workspace_id,
                tender_pack_id=r.tender_pack_id,
                format=r.format,
                filename=r.filename,
                byte_size=r.byte_size,
                sha256=r.sha256,
                created_at=r.created_at,
            )
            for r in rows
        ],
    )


@router.get(
    "/{tender_id}/exports/json/download",
    operation_id="downloadTenderJsonReport",
)
def download_tender_json_report(
    tender_id: str,
    request: Request,
    persist: bool = Query(default=True),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> Response:
    """Download schema-validated Phase 13 structured JSON export and record in Export History."""
    pack = TenderDataRepository(db).get_tender(tender_id)
    json_export = build_structured_json_export_dict(db, tender_id)
    effective_ids = {
        str(req.get("id"))
        for req in (json_export.get("effective_technical_requirements") or [])
        if req.get("id")
    }
    check = validate_json_export_payload(
        json_export,
        expected_effective_tech_ids=effective_ids,
    )
    if not check.valid:
        raise ValidationError(
            "Generated JSON export failed published Phase 13 schema validation.",
            details={"errors": check.errors, "warnings": check.warnings},
        )
    payload_bytes = json.dumps(json_export, indent=2, default=str).encode("utf-8")
    pack_title = _safe_header_filename((json_export.get("tender_pack") or {}).get("title") or "axiom_tender")
    filename = f"{pack_title}_axiom_v2.json"
    if persist:
        _persist_export_artifact(
            db,
            settings=settings,
            principal=getattr(request.state, "principal", None),
            pack=pack,
            fmt="json",
            filename=filename,
            content_bytes=payload_bytes,
            request=request,
        )
    return Response(
        content=payload_bytes,
        media_type="application/json; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox; default-src 'none'",
        },
    )


@router.get(
    "/{tender_id}/exports/{export_id}/download",
    operation_id="downloadExportArtifact",
)
def download_export_artifact(
    tender_id: str,
    export_id: str,
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> Response:
    """Safely download a confined persisted export artifact."""
    row = db.scalar(
        select(ExportArtifact).where(
            ExportArtifact.tender_pack_id == tender_id,
            ExportArtifact.id == export_id,
        )
    )
    if row is None:
        raise NotFoundError("Export artifact not found.", details={"export_id": export_id})

    dest = resolve_confined_path(settings.export_location, row.storage_key)
    if not dest.exists() or not dest.is_file():
        raise NotFoundError("Export file is missing on disk.", details={"export_id": export_id})

    media_map = {
        "excel": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "pdf": "application/pdf",
        "json": "application/json",
        "html": "text/html; charset=utf-8",
        "csv": "text/csv",
        "txt": "text/plain",
    }
    safe_name = _safe_header_filename(row.filename)
    return Response(
        content=dest.read_bytes(),
        media_type=media_map.get(row.format, "application/octet-stream"),
        headers={
            "Content-Disposition": f'attachment; filename="{safe_name}"',
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox; default-src 'none'",
        },
    )


@router.delete(
    "/{tender_id}/exports/{export_id}",
    response_model=ExportArtifactDeleteResponse,
    operation_id="deleteExportArtifact",
)
def delete_export_artifact(
    tender_id: str,
    export_id: str,
    request: Request,
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> ExportArtifactDeleteResponse:
    """Delete a persisted export artifact from database and confined disk storage."""
    row = db.scalar(
        select(ExportArtifact).where(
            ExportArtifact.tender_pack_id == tender_id,
            ExportArtifact.id == export_id,
        )
    )
    if row is None:
        raise NotFoundError("Export artifact not found.", details={"export_id": export_id})

    ws_id = row.workspace_id
    storage_key = row.storage_key
    db.delete(row)
    db.commit()

    try:
        dest = resolve_confined_path(settings.export_location, storage_key)
        if dest.exists() and dest.is_file():
            dest.unlink()
    except Exception:
        pass

    principal = getattr(request.state, "principal", None)
    record_audit_event(
        db,
        event_type="export.deleted",
        outcome="success",
        workspace_id=ws_id,
        actor=principal,
        resource_type="export_artifact",
        resource_id=export_id,
        request=request,
        metadata={"tender_pack_id": tender_id},
    )
    return ExportArtifactDeleteResponse(
        tender_pack_id=tender_id,
        export_id=export_id,
        deleted=True,
    )


@router.get(
    "/{tender_id}/exports/excel",
    operation_id="exportTenderExcel",
)
def export_tender_excel(
    tender_id: str,
    request: Request,
    persist: bool = Query(default=True),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> Response:
    """Generate, schema-validate, record, and download multi-sheet Sales Engineer Excel workbook."""
    pack = TenderDataRepository(db).get_tender(tender_id)
    comp = _build_live_compliance_payload(db, tender_id).model_dump(mode="json")
    eng = get_engineering_report(tender_id, db=db).model_dump(mode="json")
    zl = get_zero_loss_report(tender_id, db=db).model_dump(mode="json")
    timeline = get_tender_timeline(tender_id, checkpoint_index=None, revision_num=None, db=db)
    tl_dict = timeline.model_dump(mode="json")
    json_export = build_structured_json_export_dict(
        db,
        tender_id,
        compliance_payload=comp,
        engineering_payload=eng,
        zero_loss_payload=zl,
        timeline_payload=tl_dict,
    )
    revs = [
        d.model_dump(mode="json")
        for cp in timeline.checkpoints
        for d in cp.deltas
    ]

    xlsx_bytes = build_tender_excel_bytes(
        export_payload=json_export,
        compliance_payload=comp,
        engineering_payload=eng,
        zero_loss_payload=zl,
        revisions=revs,
    )
    wb_check = validate_excel_workbook_bytes(xlsx_bytes)
    if not wb_check.valid:
        raise ValidationError(
            "Generated Excel workbook failed Phase 13 integrity validation.",
            details={"errors": wb_check.errors, "warnings": wb_check.warnings},
        )
    pack_title = _safe_header_filename((json_export.get("tender_pack") or {}).get("title") or "axiom_tender")
    filename = f"{pack_title}_axiom.xlsx"
    if persist:
        _persist_export_artifact(
            db,
            settings=settings,
            principal=getattr(request.state, "principal", None),
            pack=pack,
            fmt="excel",
            filename=filename,
            content_bytes=xlsx_bytes,
            request=request,
        )
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox; default-src 'none'",
        },
    )


@router.get(
    "/{tender_id}/exports/pdf",
    operation_id="exportTenderPdf",
)
def export_tender_pdf(
    tender_id: str,
    request: Request,
    persist: bool = Query(default=True),
    executive_summary: bool = False,
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> Response:
    """Generate, verify, record, and download auditable Sales Engineer PDF report."""
    pack = TenderDataRepository(db).get_tender(tender_id)
    comp = _build_live_compliance_payload(db, tender_id).model_dump(mode="json")
    eng = get_engineering_report(tender_id, db=db).model_dump(mode="json")
    zl = get_zero_loss_report(tender_id, db=db).model_dump(mode="json")
    json_export = build_structured_json_export_dict(
        db,
        tender_id,
        compliance_payload=comp,
        engineering_payload=eng,
        zero_loss_payload=zl,
    )

    pdf_bytes = build_tender_pdf_bytes(
        export_payload=json_export,
        compliance_payload=comp,
        engineering_payload=eng,
        zero_loss_payload=zl,
        executive_summary=executive_summary,
    )
    html_text = build_tender_printable_html(
        export_payload=json_export,
        compliance_payload=comp,
        engineering_payload=eng,
        zero_loss_payload=zl,
    )
    rep_check = validate_report_outputs(
        pdf_bytes=pdf_bytes,
        html_text=html_text,
        unresolved_titles=[
            str(u.get("scope_label") or u.get("description") or "")
            for u in (json_export.get("missing_information") or [])
        ],
        clarification_questions=[
            str(c.get("question_text") or "")
            for c in (json_export.get("clarification_questions") or [])
        ],
    )
    if not rep_check.valid:
        raise ValidationError(
            "Generated PDF report failed integrity validation.",
            details={"errors": rep_check.errors, "warnings": rep_check.warnings},
        )
    pack_title = _safe_header_filename((json_export.get("tender_pack") or {}).get("title") or "axiom_tender")
    variant = "executive_summary" if executive_summary else "report"
    filename = f"{pack_title}_{variant}.pdf"
    if persist:
        _persist_export_artifact(
            db,
            settings=settings,
            principal=getattr(request.state, "principal", None),
            pack=pack,
            fmt="pdf",
            filename=filename,
            content_bytes=pdf_bytes,
            request=request,
        )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox; default-src 'none'",
        },
    )


@router.get(
    "/{tender_id}/exports/report",
    operation_id="exportTenderHtmlReport",
)
def export_tender_html_report(
    tender_id: str,
    request: Request,
    persist: bool = Query(default=True),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> Response:
    """Generate, verify, record, and return printable Sales Engineer HTML report."""
    pack = TenderDataRepository(db).get_tender(tender_id)
    comp = _build_live_compliance_payload(db, tender_id).model_dump(mode="json")
    eng = get_engineering_report(tender_id, db=db).model_dump(mode="json")
    zl = get_zero_loss_report(tender_id, db=db).model_dump(mode="json")
    json_export = build_structured_json_export_dict(
        db,
        tender_id,
        compliance_payload=comp,
        engineering_payload=eng,
        zero_loss_payload=zl,
    )
    html_text = build_tender_printable_html(
        export_payload=json_export,
        compliance_payload=comp,
        engineering_payload=eng,
        zero_loss_payload=zl,
    )
    html_bytes = html_text.encode("utf-8")
    pack_title = _safe_header_filename((json_export.get("tender_pack") or {}).get("title") or "axiom_tender")
    filename = f"{pack_title}_report.html"
    if persist:
        _persist_export_artifact(
            db,
            settings=settings,
            principal=getattr(request.state, "principal", None),
            pack=pack,
            fmt="html",
            filename=filename,
            content_bytes=html_bytes,
            request=request,
        )
    return Response(
        content=html_bytes,
        media_type="text/html; charset=utf-8",
        headers={
            "Content-Disposition": f'inline; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox; default-src 'none'",
        },
    )


@router.get(
    "/{tender_id}/clarifications/export",
    operation_id="exportPreBidClarifications",
)
def export_prebid_clarifications(
    tender_id: str,
    request: Request,
    format: str = Query(default="csv", pattern="^(csv|txt|json)$"),
    ids: str | None = Query(default=None),
    persist: bool = Query(default=True),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> Response:
    """Export selected or all pre-bid clarifications locally for manual buyer clarification submission."""
    repo = TenderDataRepository(db)
    pack = repo.get_tender(tender_id)
    comp = _build_live_compliance_payload(db, tender_id)
    clrs = [c.model_dump(mode="json") for c in comp.clarifications]
    if ids:
        wanted = {item.strip() for item in ids.split(",") if item.strip()}
        clrs = [c for c in clrs if c.get("clarification_id") in wanted]
    payload_bytes, media_type, default_filename = export_clarifications_bytes(
        clrs,
        fmt=format,
        tender_title=pack.title,
    )
    safe_prefix = _safe_header_filename(pack.title)
    filename = f"{safe_prefix}_{default_filename}"
    if persist:
        _persist_export_artifact(
            db,
            settings=settings,
            principal=getattr(request.state, "principal", None),
            pack=pack,
            fmt=format,
            filename=filename,
            content_bytes=payload_bytes,
            request=request,
        )
    return Response(
        content=payload_bytes,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox; default-src 'none'",
        },
    )
