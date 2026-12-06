"""Workspace-wide aggregated dashboard endpoints (strictly computed from live DB rows)."""

from __future__ import annotations

from statistics import mean

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from axiom.api.deps import get_db
from axiom.api.routes.tenders import _to_pack_response
from axiom.security.auth import (
    AuthPrincipal,
    accessible_workspace_ids,
    get_current_principal,
    require_workspace_access,
)
from axiom.api.schemas import (
    DashboardActivityItem,
    DashboardAmendmentItem,
    DashboardSummaryResponse,
)
from axiom.persistence.models import (
    Document,
    ProcessingJob,
    PumpEntity,
    Requirement,
    RequirementRevision,
    TenderPack,
    ValidationFinding,
)
from axiom.persistence.repositories import TenderDataRepository

router = APIRouter(prefix="/api/v1/dashboard", tags=["dashboard"])


@router.get("", response_model=DashboardSummaryResponse, operation_id="getDashboardSummary")
def get_dashboard_summary(
    request: Request,
    workspace_id: str | None = Query(default=None),
    principal: AuthPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> DashboardSummaryResponse:
    """Return live aggregated metrics strictly within caller's authorized workspaces."""
    repo = TenderDataRepository(db)

    pack_stmt = select(TenderPack)
    if workspace_id:
        require_workspace_access(db, principal, workspace_id, min_role="viewer", request=request)
        pack_stmt = pack_stmt.where(TenderPack.workspace_id == workspace_id)
    else:
        allowed = accessible_workspace_ids(db, principal)
        if allowed is not None:
            if not allowed:
                return DashboardSummaryResponse(
                    workspace_id=workspace_id,
                    tender_count=0,
                    active_processing_jobs=0,
                    completed_analyses=0,
                    unresolved_critical_conditions=0,
                    requested_pumps_count=0,
                    total_requested_pump_quantity=0,
                    technical_requirements_count=0,
                    commercial_conditions_count=0,
                    mean_fragment_accounting_coverage=None,
                    mean_evidence_link_coverage=None,
                    recent_tenders=[],
                    recent_activity=[],
                    recent_amendments=[],
                )
            pack_stmt = pack_stmt.where(TenderPack.workspace_id.in_(allowed))
    packs = list(db.scalars(pack_stmt.order_by(TenderPack.updated_at.desc())).all())
    pack_by_id = {p.id: p for p in packs}
    pack_ids = list(pack_by_id.keys())

    if not pack_ids:
        return DashboardSummaryResponse(
            workspace_id=workspace_id,
            tender_count=0,
            active_processing_jobs=0,
            completed_analyses=0,
            unresolved_critical_conditions=0,
            requested_pumps_count=0,
            total_requested_pump_quantity=0,
            technical_requirements_count=0,
            commercial_conditions_count=0,
            mean_fragment_accounting_coverage=None,
            mean_evidence_link_coverage=None,
            recent_tenders=[],
            recent_activity=[],
            recent_amendments=[],
        )

    active_jobs = int(
        db.scalar(
            select(func.count())
            .select_from(ProcessingJob)
            .where(
                ProcessingJob.tender_pack_id.in_(pack_ids),
                ProcessingJob.status.in_(["pending", "running"]),
            )
        )
        or 0
    )

    completed_jobs = int(
        db.scalar(
            select(func.count())
            .select_from(ProcessingJob)
            .where(
                ProcessingJob.tender_pack_id.in_(pack_ids),
                ProcessingJob.status.in_(["completed", "completed_with_warnings"]),
            )
        )
        or 0
    )

    unresolved_critical = int(
        db.scalar(
            select(func.count())
            .select_from(ValidationFinding)
            .where(
                ValidationFinding.tender_pack_id.in_(pack_ids),
                ValidationFinding.severity.in_(["critical", "high"]),
                ValidationFinding.resolution_status == "open",
            )
        )
        or 0
    )

    new_pumps = list(
        db.scalars(
            select(PumpEntity).where(
                PumpEntity.tender_pack_id.in_(pack_ids),
                PumpEntity.lifecycle_class == "new_equipment",
            )
        ).all()
    )
    total_qty = sum(int(p.quantity_requested) for p in new_pumps if p.quantity_requested is not None)

    tech_req_count = int(
        db.scalar(
            select(func.count())
            .select_from(Requirement)
            .where(
                Requirement.tender_pack_id.in_(pack_ids),
                Requirement.domain.notin_(["commercial", "eligibility"]),
                Requirement.effective_status == "effective",
            )
        )
        or 0
    )
    comm_req_count = int(
        db.scalar(
            select(func.count())
            .select_from(Requirement)
            .where(
                Requirement.tender_pack_id.in_(pack_ids),
                Requirement.domain.in_(["commercial", "eligibility"]),
                Requirement.effective_status == "effective",
            )
        )
        or 0
    )

    recent_jobs = list(
        db.scalars(
            select(ProcessingJob)
            .where(ProcessingJob.tender_pack_id.in_(pack_ids))
            .order_by(ProcessingJob.created_at.desc())
            .limit(10)
        ).all()
    )

    # Aggregate coverage across latest jobs per tender
    latest_cov_frag: list[float] = []
    latest_cov_ev: list[float] = []
    seen_packs: set[str] = set()
    for job in recent_jobs:
        if job.tender_pack_id in seen_packs:
            continue
        seen_packs.add(job.tender_pack_id)
        zl = (job.telemetry_json or {}).get("zero_loss", {})
        cov = zl.get("coverage", {})
        if isinstance(cov, dict) and "fragment_accounting_coverage" in cov:
            latest_cov_frag.append(float(cov["fragment_accounting_coverage"]))
            latest_cov_ev.append(float(cov.get("evidence_linked_requirement_coverage", 1.0)))

    recent_activity = [
        DashboardActivityItem(
            tender_pack_id=j.tender_pack_id,
            tender_title=pack_by_id[j.tender_pack_id].title if j.tender_pack_id in pack_by_id else j.tender_pack_id,
            job_id=j.id,
            profile=j.profile,
            status=j.status,
            current_stage=j.current_stage,
            progress_pct=j.progress_pct,
            duration_ms=j.duration_ms,
            created_at=j.created_at,
        )
        for j in recent_jobs[:8]
    ]

    # Recent amendments (revision_num > 1)
    docs_map = {
        d.id: d.original_filename
        for d in db.scalars(select(Document).where(Document.tender_pack_id.in_(pack_ids))).all()
    }
    req_map = {
        r.id: r
        for r in db.scalars(select(Requirement).where(Requirement.tender_pack_id.in_(pack_ids))).all()
    }
    rev_rows = (
        list(
            db.scalars(
                select(RequirementRevision)
                .where(
                    RequirementRevision.requirement_id.in_(list(req_map.keys())),
                    RequirementRevision.revision_num > 1,
                )
                .order_by(RequirementRevision.created_at.desc())
                .limit(8)
            ).all()
        )
        if req_map
        else []
    )
    recent_amendments = []
    for rev in rev_rows:
        req = req_map.get(rev.requirement_id)
        if req is None:
            continue
        pack = pack_by_id.get(req.tender_pack_id)
        recent_amendments.append(
            DashboardAmendmentItem(
                revision_id=rev.id,
                tender_pack_id=req.tender_pack_id,
                tender_title=pack.title if pack else req.tender_pack_id,
                requirement_id=req.id,
                parameter_label=req.parameter_label,
                revision_num=rev.revision_num,
                change_type=rev.change_type,
                previous_value=rev.previous_value,
                new_value=rev.new_value,
                supporting_document_name=docs_map.get(rev.source_document_id, rev.source_document_id),
                created_at=rev.created_at,
            )
        )

    return DashboardSummaryResponse(
        workspace_id=workspace_id,
        tender_count=len(packs),
        active_processing_jobs=active_jobs,
        completed_analyses=completed_jobs,
        unresolved_critical_conditions=unresolved_critical,
        requested_pumps_count=len(new_pumps),
        total_requested_pump_quantity=total_qty,
        technical_requirements_count=tech_req_count,
        commercial_conditions_count=comm_req_count,
        mean_fragment_accounting_coverage=round(mean(latest_cov_frag), 4) if latest_cov_frag else None,
        mean_evidence_link_coverage=round(mean(latest_cov_ev), 4) if latest_cov_ev else None,
        recent_tenders=[_to_pack_response(p, repo.count_pack_documents(p.id)) for p in packs[:6]],
        recent_activity=recent_activity,
        recent_amendments=recent_amendments,
    )
