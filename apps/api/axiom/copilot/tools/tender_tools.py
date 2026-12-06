"""Tender-level Copilot tools delegating to existing workspace & timeline services."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from axiom.api.routes.tender_workspace import get_tender_overview
from axiom.api.routes.tenders import get_tender_timeline
from axiom.copilot.context_registry import get_effective_revision_number
from axiom.copilot.models import CopilotCitation, CopilotToolResult, CopilotToolSpec, CopilotUIAction
from axiom.copilot.permission_guard import resolve_authorized_workspace_and_tender
from axiom.copilot.structured_query import query_authorized_tenders
from axiom.copilot.tool_registry import CopilotToolRegistry, CopilotToolRuntime
from axiom.persistence.models import Document
from axiom.persistence.repositories import TenderDataRepository


def _resolve_tid(runtime: CopilotToolRuntime, args: dict[str, Any]) -> str | None:
    req_tid = str(args.get("tender_id") or runtime.tender_id or "").strip() or None
    if req_tid is None:
        return None
    _, pack = resolve_authorized_workspace_and_tender(
        runtime.db,
        runtime.principal,
        workspace_id=runtime.workspace_id,
        tender_id=req_tid,
        min_role="viewer",
    )
    return pack.id if pack else None


def _tool_get_tender_overview(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    tid = _resolve_tid(runtime, args)
    if not tid:
        return CopilotToolResult(
            tool_name="get_tender_overview",
            family="tender",
            success=False,
            summary="No active tender pack selected.",
            error="missing_tender_id",
        )
    ov = get_tender_overview(tid, db=runtime.db)
    data = ov.model_dump(mode="json")
    return CopilotToolResult(
        tool_name="get_tender_overview",
        family="tender",
        summary=(
            f"{ov.requested_pump_entities_count} new pump tag(s) / {ov.total_requested_quantity} total units, "
            f"{ov.technical_requirements_count} technical + {ov.commercial_conditions_count} commercial effective requirements."
        ),
        data=data,
        fact_kind="effective_requirement",
        record_count=ov.requested_pump_entities_count,
        actions=[
            CopilotUIAction(
                action_id=f"open-overview-{tid[:8]}",
                label="Open Tender Overview",
                action_type="navigate",
                target_route=f"/tenders/{tid}",
            )
        ],
    )


def _tool_list_authorized_tenders(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    search = str(args.get("search") or "").strip() or None
    limit = min(max(int(args.get("limit") or 20), 1), 50)
    rows = query_authorized_tenders(
        runtime.db, workspace_id=runtime.workspace_id, search=search, limit=limit
    )
    return CopilotToolResult(
        tool_name="list_authorized_tenders",
        family="tender",
        summary=f"Found {len(rows)} authorized tender pack(s) in workspace.",
        data={"tenders": rows, "count": len(rows)},
        fact_kind="extracted_fact",
        record_count=len(rows),
    )


def _tool_compare_tenders(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    raw_ids = args.get("tender_ids") or []
    if not isinstance(raw_ids, list) or len(raw_ids) < 2:
        tenders = query_authorized_tenders(runtime.db, workspace_id=runtime.workspace_id, limit=3)
        raw_ids = [t["tender_id"] for t in tenders]
    comparisons: list[dict[str, Any]] = []
    for raw_id in raw_ids[:4]:
        tid = _resolve_tid(runtime, {"tender_id": str(raw_id)})
        if not tid:
            continue
        pack = TenderDataRepository(runtime.db).get_tender(tid)
        ov = get_tender_overview(tid, db=runtime.db)
        comparisons.append(
            {
                "tender_id": tid,
                "title": pack.title,
                "reference": pack.tender_reference,
                "status": pack.status,
                "requested_pump_tags": ov.requested_pump_entities_count,
                "total_requested_quantity": ov.total_requested_quantity,
                "engineering_contradictions": ov.engineering_contradictions_count,
                "eligibility_status": ov.eligibility_status,
                "active_amendments": ov.active_amendments_count,
            }
        )
    return CopilotToolResult(
        tool_name="compare_tenders",
        family="tender",
        summary=f"Compared {len(comparisons)} authorized tender pack(s).",
        data={"tenders": comparisons},
        fact_kind="effective_requirement",
        record_count=len(comparisons),
    )


def _tool_get_tender_metadata(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    tid = _resolve_tid(runtime, args)
    if not tid:
        return CopilotToolResult(
            tool_name="get_tender_metadata",
            family="tender",
            success=False,
            summary="No tender selected.",
            error="missing_tender_id",
        )
    pack = TenderDataRepository(runtime.db).get_tender(tid)
    rev = get_effective_revision_number(runtime.db, tid)
    return CopilotToolResult(
        tool_name="get_tender_metadata",
        family="tender",
        summary=f"{pack.title} ({pack.status}, Rev #{rev})",
        data={
            "tender_id": pack.id,
            "workspace_id": pack.workspace_id,
            "title": pack.title,
            "tender_reference": pack.tender_reference,
            "client_name": pack.client_name,
            "currency": pack.currency,
            "status": pack.status,
            "processing_profile": pack.processing_profile,
            "effective_revision": rev,
            "created_at": pack.created_at.isoformat() if pack.created_at else None,
            "updated_at": pack.updated_at.isoformat() if pack.updated_at else None,
        },
        fact_kind="extracted_fact",
        record_count=1,
    )


def _tool_get_document_manifest(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    tid = _resolve_tid(runtime, args)
    if not tid:
        return CopilotToolResult(
            tool_name="get_document_manifest",
            family="tender",
            success=False,
            summary="No tender selected.",
            error="missing_tender_id",
        )
    docs = list(
        runtime.db.scalars(
            select(Document)
            .where(Document.tender_pack_id == tid)
            .order_by(Document.authority_rank.asc(), Document.created_at.asc())
        ).all()
    )
    items = [
        {
            "document_id": d.id,
            "filename": d.original_filename,
            "detected_type": d.detected_type,
            "document_role": d.document_role,
            "authority_rank": d.authority_rank,
            "version_label": d.version_label,
            "page_count": d.page_count,
            "status": d.status,
            "sha256": d.sha256[:12],
        }
        for d in docs
    ]
    cits = [
        CopilotCitation(
            document_id=d.id,
            original_filename=d.original_filename,
            excerpt=f"{d.document_role} (authority rank {d.authority_rank}, {d.page_count} page/sheet(s))",
            fact_kind="extracted_fact",
        )
        for d in docs[:6]
    ]
    return CopilotToolResult(
        tool_name="get_document_manifest",
        family="tender",
        summary=f"Manifest contains {len(items)} uploaded document(s) sorted by authority precedence.",
        data={"documents": items},
        citations=cits,
        fact_kind="extracted_fact",
        record_count=len(items),
    )


def _tool_get_current_revision(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    tid = _resolve_tid(runtime, args)
    if not tid:
        return CopilotToolResult(
            tool_name="get_current_revision",
            family="tender",
            success=False,
            summary="No tender selected.",
            error="missing_tender_id",
        )
    tl = get_tender_timeline(tid, checkpoint_index=None, revision_num=None, db=runtime.db)
    return CopilotToolResult(
        tool_name="get_current_revision",
        family="tender",
        summary=f"Current effective revision is #{tl.selected_revision_num} ({tl.selected_label}).",
        data={
            "tender_id": tid,
            "selected_revision_num": tl.selected_revision_num,
            "selected_checkpoint_index": tl.selected_checkpoint_index,
            "selected_label": tl.selected_label,
            "checkpoints_count": len(tl.checkpoints),
        },
        fact_kind="effective_requirement",
        record_count=len(tl.checkpoints),
    )


def _tool_get_tender_kpi_overview(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    from axiom.persistence.models import DocumentFragment, ValidationFinding
    from sqlalchemy import func

    tid = _resolve_tid(runtime, args)
    if not tid:
        return CopilotToolResult(tool_name="get_tender_kpi_overview", family="tender", success=False, summary="No tender selected.", error="missing_tender_id")

    overview = _tool_get_tender_overview(runtime, {"tender_id": tid})
    if not overview.success:
        return overview
    frag_total = runtime.db.scalar(select(func.count(DocumentFragment.id)).where(DocumentFragment.tender_pack_id == tid)) or 0
    unresolved_frags = runtime.db.scalar(
        select(func.count(DocumentFragment.id)).where(
            DocumentFragment.tender_pack_id == tid,
            DocumentFragment.disposition.in_(["unresolved", "unreadable"]),
        )
    ) or 0
    open_findings = runtime.db.scalar(
        select(func.count(ValidationFinding.id)).where(
            ValidationFinding.tender_pack_id == tid,
            ValidationFinding.resolution_status == "open",
        )
    ) or 0
    return CopilotToolResult(
        tool_name="get_tender_kpi_overview",
        family="tender",
        summary=f"KPI overview: {overview.summary} Open findings={open_findings}, unresolved fragments={unresolved_frags}/{frag_total}.",
        data={
            **overview.data,
            "fragment_total": frag_total,
            "unresolved_fragments": unresolved_frags,
            "open_findings": open_findings,
            "kpi_definitions": {
                "requested_pumps": "Count of distinct PumpEntity rows classified as lifecycle_class='new_equipment'.",
                "total_requested_units": "Sum of quantity_requested across new_equipment pumps (excluding existing/dismantle/spare/unrelated).",
                "effective_requirements": "Count of Requirement rows with effective_status='effective' after applying superseding addenda.",
                "unresolved_fragments": "DocumentFragment rows with disposition in {'unresolved','unreadable'} tracked by Zero-Loss accounting.",
                "open_findings": "ValidationFinding rows with resolution_status='open' generated deterministically by Pint/Decimal/Z3 proofs.",
            },
        },
        fact_kind="extracted_fact",
        record_count=1,
    )


def register_tender_tools(registry: CopilotToolRegistry) -> None:
    empty_obj = {"type": "object", "properties": {}}
    tender_arg = {
        "type": "object",
        "properties": {"tender_id": {"type": "string", "description": "Optional authorized tender ID"}},
    }
    specs = [
        ("get_tender_overview", "Fetch Sales Engineer tender overview KPIs and counts.", tender_arg, _tool_get_tender_overview),
        ("get_tender_kpi_overview", "Explain exact dashboard KPI counts and calculation formulas for the tender.", tender_arg, _tool_get_tender_kpi_overview),
        ("list_authorized_tenders", "List tender packs accessible in the caller's workspace.", {"type": "object", "properties": {"search": {"type": "string"}, "limit": {"type": "integer"}}}, _tool_list_authorized_tenders),
        ("compare_tenders", "Compare key metrics across authorized tender packs.", {"type": "object", "properties": {"tender_ids": {"type": "array", "items": {"type": "string"}}}}, _tool_compare_tenders),
        ("get_tender_metadata", "Return tender pack title, reference, status, profile, and active revision.", tender_arg, _tool_get_tender_metadata),
        ("get_document_manifest", "Return uploaded document manifest ordered by authority precedence.", tender_arg, _tool_get_document_manifest),
        ("get_current_revision", "Return current effective revision checkpoint of the active tender.", tender_arg, _tool_get_current_revision),
    ]
    for name, desc, schema, fn in specs:
        registry.register(
            CopilotToolSpec(
                name=name,
                family="tender",
                description=desc,
                input_schema=schema,
                output_schema=empty_obj,
                required_permissions=["viewer"],
                access_mode="read_only",
                estimated_cost="low_db",
            ),
            fn,
        )
