"""Resolves frontend PageContext against authorized backend database state."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from axiom.copilot.context_registry import (
    build_semantic_dashboard_metrics,
    get_effective_revision_number,
)
from axiom.copilot.models import (
    CopilotScopeMode,
    PageContext,
    SemanticContextEnvelope,
)
from axiom.copilot.permission_guard import (
    resolve_authorized_workspace_and_tender,
    validate_page_context_ids,
)
from axiom.core.config import Settings
from axiom.persistence.models import (
    Document,
    DocumentFragment,
    PumpEntity,
    Requirement,
    ValidationFinding,
    Workspace,
)
from axiom.providers.gateway import load_routing_policy
from axiom.security.auth import AuthPrincipal


def build_semantic_context(
    db: Session,
    *,
    settings: Settings,
    principal: AuthPrincipal,
    raw_context: PageContext,
    scope_override: CopilotScopeMode | None = None,
) -> tuple[SemanticContextEnvelope, list[str]]:
    """Build a verified semantic workspace + tender + selection context envelope."""
    ws_id, tender = resolve_authorized_workspace_and_tender(
        db,
        principal,
        workspace_id=raw_context.workspace_id,
        tender_id=raw_context.tender_id,
        min_role="viewer",
    )
    ws_row = db.get(Workspace, ws_id)
    cleaned_dict, validation_notes = validate_page_context_ids(
        db,
        workspace_id=ws_id,
        tender_id=tender.id if tender else None,
        context_dict=raw_context.model_dump(),
    )
    page_ctx = PageContext.model_validate(
        {**cleaned_dict, "workspace_id": ws_id, "tender_id": tender.id if tender else None}
    )

    effective_rev = get_effective_revision_number(db, tender.id if tender else None)
    scope_mode: CopilotScopeMode = (
        scope_override
        or page_ctx.scope_mode
        or ("current_tender" if tender is not None else "workspace_tenders")
    )
    if tender is None and scope_mode in {"current_tender", "selected_documents", "current_selection"}:
        scope_mode = "workspace_tenders"

    active_entity: dict[str, Any] = {}
    if tender is not None:
        if page_ctx.selected_pump_id:
            pump = db.get(PumpEntity, page_ctx.selected_pump_id)
            if pump:
                active_entity["selected_pump"] = {
                    "pump_id": pump.id,
                    "primary_tag": pump.primary_tag,
                    "service_name": pump.service_name,
                    "lifecycle_class": pump.lifecycle_class,
                    "quantity_requested": pump.quantity_requested,
                }
        if page_ctx.selected_requirement_id:
            req = db.get(Requirement, page_ctx.selected_requirement_id)
            if req:
                active_entity["selected_requirement"] = {
                    "requirement_id": req.id,
                    "parameter_key": req.parameter_key,
                    "domain": req.domain,
                    "original_value": req.original_value,
                    "original_unit": req.original_unit,
                    "normalized_value": req.normalized_value_decimal,
                    "normalized_unit": req.normalized_unit,
                    "effective_status": req.effective_status,
                }
        if page_ctx.selected_document_id:
            doc = db.get(Document, page_ctx.selected_document_id)
            if doc:
                active_entity["selected_document"] = {
                    "document_id": doc.id,
                    "original_filename": doc.original_filename,
                    "document_role": doc.document_role,
                    "authority_rank": doc.authority_rank,
                    "page_count": doc.page_count,
                }
        if page_ctx.selected_fragment_id:
            frag = db.get(DocumentFragment, page_ctx.selected_fragment_id)
            if frag:
                active_entity["selected_fragment"] = {
                    "fragment_id": frag.id,
                    "document_id": frag.document_id,
                    "page_number": frag.page_number,
                    "clause_ref": frag.clause_ref,
                    "disposition": frag.disposition,
                }
        if page_ctx.selected_finding_id:
            finding = db.get(ValidationFinding, page_ctx.selected_finding_id)
            if finding:
                active_entity["selected_finding"] = {
                    "finding_id": finding.id,
                    "finding_type": finding.finding_type,
                    "severity": finding.severity,
                    "title": finding.title,
                    "entity_id": finding.entity_id,
                    "requirement_id": finding.requirement_id,
                }

    metrics, charts, tables = build_semantic_dashboard_metrics(
        db,
        workspace_id=ws_id,
        tender=tender,
        page_context=page_ctx,
        revision_num=effective_rev,
    )

    policy = load_routing_policy(settings, workspace_id=ws_id, db=db)
    privacy_mode = policy.budget.ai_mode
    cloud_allowed = bool(policy.budget.allow_cloud_processing)
    security_notes = list(validation_notes)
    if privacy_mode == "local_only" or not cloud_allowed:
        security_notes.append(
            f"Privacy mode '{privacy_mode}' (cloud={cloud_allowed}): tender contents stay strictly on host."
        )

    envelope = SemanticContextEnvelope(
        workspace_id=ws_id,
        workspace_name=ws_row.name if ws_row else "Workspace",
        tender_id=tender.id if tender else None,
        tender_title=tender.title if tender else None,
        tender_reference=tender.tender_reference if tender else None,
        current_revision_num=effective_rev,
        requested_revision_num=page_ctx.revision_id,
        scope_mode=scope_mode,
        page_context=page_ctx,
        active_entity_summary=active_entity,
        dashboard_metrics=metrics,
        charts=charts,
        tables=tables,
        privacy_mode=privacy_mode,
        cloud_processing_allowed=cloud_allowed,
        ai_provider_active=settings.ai_provider,
        security_notes=security_notes,
    )
    return envelope, validation_notes
