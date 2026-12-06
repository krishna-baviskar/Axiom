"""Pump entity, quantity breakdown, requirement, comparison & finding tools."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from axiom.api.routes.tender_workspace import get_tender_pump_detail
from axiom.copilot.models import CopilotCitation, CopilotToolResult, CopilotToolSpec, CopilotUIAction
from axiom.copilot.structured_query import (
    build_citations_for_requirement_ids,
    query_pump_quantity_summary,
)
from axiom.copilot.tool_registry import CopilotToolRegistry, CopilotToolRuntime
from axiom.persistence.models import PumpEntity, Requirement, ValidationFinding


def _resolve_pump(runtime: CopilotToolRuntime, args: dict[str, Any]) -> PumpEntity | None:
    tid = runtime.tender_id
    if not tid:
        return None
    pid = str(args.get("pump_id") or runtime.context.page_context.selected_pump_id or "").strip()
    tag = str(args.get("pump_tag") or "").strip().lower()
    if pid:
        p = runtime.db.scalar(select(PumpEntity).where(PumpEntity.tender_pack_id == tid, PumpEntity.id == pid))
        if p:
            return p
    if tag:
        pumps = list(runtime.db.scalars(select(PumpEntity).where(PumpEntity.tender_pack_id == tid)).all())
        for p in pumps:
            if p.primary_tag.lower() == tag or (p.service_name and tag in p.service_name.lower()):
                return p
            if tag in p.primary_tag.lower():
                return p
    return runtime.db.scalar(
        select(PumpEntity)
        .where(PumpEntity.tender_pack_id == tid, PumpEntity.lifecycle_class == "new_equipment")
        .order_by(PumpEntity.primary_tag.asc())
    )


def _tool_list_requested_pumps(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(
            tool_name="list_requested_pumps",
            family="pump",
            success=False,
            summary="No active tender pack selected.",
            error="missing_tender_id",
        )
    include_non_supply = bool(args.get("include_non_supply", True))
    summary = query_pump_quantity_summary(runtime.db, tender_id=runtime.tender_id)
    pumps = list(summary["requested_pumps"])
    if include_non_supply:
        pumps.extend(summary["excluded_non_supply_assets"])
    return CopilotToolResult(
        tool_name="list_requested_pumps",
        family="pump",
        summary=(
            f"Found {summary['requested_tag_count']} requested new pump tag(s) totaling "
            f"{summary['total_requested_units']} supply unit(s); "
            f"{len(summary['excluded_non_supply_assets'])} existing/dismantle/service/spare asset(s) excluded from new supply."
        ),
        data={"pumps": pumps, "quantity_summary": {k: v for k, v in summary.items() if k != "citations"}},
        citations=summary["citations"],
        fact_kind="effective_requirement",
        record_count=len(pumps),
        actions=[
            CopilotUIAction(
                action_id="nav-pump-explorer",
                label="Open Pump Explorer",
                action_type="navigate",
                target_route=f"/tenders/{runtime.tender_id}/pumps",
            )
        ],
    )


def _tool_get_pump_details(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="get_pump_details", family="pump", success=False, summary="No tender selected.", error="missing_tender_id")
    pump = _resolve_pump(runtime, args)
    if pump is None:
        return CopilotToolResult(tool_name="get_pump_details", family="pump", success=False, summary="Pump not found in active tender.", error="pump_not_found")
    detail = get_tender_pump_detail(runtime.tender_id, pump.id, db=runtime.db)
    req_ids = [r.id for r in detail.requirements if r.effective_status == "effective"]
    cits = build_citations_for_requirement_ids(runtime.db, tender_id=runtime.tender_id, requirement_ids=req_ids, limit=8)
    return CopilotToolResult(
        tool_name="get_pump_details",
        family="pump",
        summary=f"{pump.primary_tag} ({pump.lifecycle_class}, qty={pump.quantity_requested}): {len(detail.requirements)} requirements, {len(detail.findings)} findings.",
        data=detail.model_dump(mode="json"),
        citations=cits,
        fact_kind="effective_requirement",
        record_count=len(detail.requirements),
        actions=[
            CopilotUIAction(
                action_id=f"open-pump-{pump.id[:8]}",
                label=f"View {pump.primary_tag}",
                action_type="navigate",
                target_route=f"/tenders/{runtime.tender_id}/pumps/{pump.id}",
            )
        ],
    )


def _tool_compare_pumps(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="compare_pumps", family="pump", success=False, summary="No tender selected.", error="missing_tender_id")
    all_pumps = list(
        runtime.db.scalars(
            select(PumpEntity)
            .where(PumpEntity.tender_pack_id == runtime.tender_id)
            .order_by(PumpEntity.primary_tag.asc())
        ).all()
    )
    query_names = [str(x).lower() for x in (args.get("pump_tags_or_ids") or []) if str(x).strip()]
    selected: list[PumpEntity] = []
    if query_names:
        for q in query_names:
            for p in all_pumps:
                if p.id.lower() == q or q in p.primary_tag.lower() or (p.service_name and q in p.service_name.lower()):
                    if p not in selected:
                        selected.append(p)
    else:
        selected = [p for p in all_pumps if p.lifecycle_class == "new_equipment"][:4] or all_pumps[:4]

    rows: list[dict[str, Any]] = []
    req_ids_for_cits: list[str] = []
    for p in selected:
        reqs = list(
            runtime.db.scalars(
                select(Requirement).where(
                    Requirement.tender_pack_id == runtime.tender_id,
                    Requirement.entity_id == p.id,
                    Requirement.effective_status == "effective",
                )
            ).all()
        )
        req_map = {
            r.parameter_key: {
                "requirement_id": r.id,
                "original": f"{r.original_value} {r.original_unit or ''}".strip(),
                "normalized": f"{r.normalized_value_decimal} {r.normalized_unit or ''}".strip() if r.normalized_value_decimal is not None else None,
                "status": r.resolution_status,
            }
            for r in reqs
        }
        req_ids_for_cits.extend(r.id for r in reqs[:6])
        rows.append(
            {
                "pump_id": p.id,
                "primary_tag": p.primary_tag,
                "service_name": p.service_name,
                "lifecycle_class": p.lifecycle_class,
                "quantity_requested": p.quantity_requested,
                "parameters": req_map,
            }
        )
    cits = build_citations_for_requirement_ids(runtime.db, tender_id=runtime.tender_id, requirement_ids=req_ids_for_cits, limit=10)
    return CopilotToolResult(
        tool_name="compare_pumps",
        family="pump",
        summary=f"Compared {len(rows)} pump entity/entities.",
        data={"compared_pumps": rows},
        citations=cits,
        fact_kind="effective_requirement",
        record_count=len(rows),
    )


def _tool_filter_pumps(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="filter_pumps", family="pump", success=False, summary="No tender selected.", error="missing_tender_id")
    lc = str(args.get("lifecycle_class") or "").strip() or None
    stmt = select(PumpEntity).where(PumpEntity.tender_pack_id == runtime.tender_id)
    if lc:
        stmt = stmt.where(PumpEntity.lifecycle_class == lc)
    pumps = list(runtime.db.scalars(stmt.order_by(PumpEntity.primary_tag.asc())).all())
    return CopilotToolResult(
        tool_name="filter_pumps",
        family="pump",
        summary=f"Matched {len(pumps)} pump entity/entities" + (f" with lifecycle={lc}." if lc else "."),
        data={
            "pumps": [
                {
                    "pump_id": p.id,
                    "primary_tag": p.primary_tag,
                    "service_name": p.service_name,
                    "lifecycle_class": p.lifecycle_class,
                    "quantity_requested": p.quantity_requested,
                }
                for p in pumps
            ]
        },
        fact_kind="extracted_fact",
        record_count=len(pumps),
    )


def _tool_calculate_total_quantity(runtime: CopilotToolRuntime, _args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="calculate_total_quantity", family="pump", success=False, summary="No tender selected.", error="missing_tender_id")
    summary = query_pump_quantity_summary(runtime.db, tender_id=runtime.tender_id)
    return CopilotToolResult(
        tool_name="calculate_total_quantity",
        family="pump",
        summary=(
            f"Total requested new pump supply = {summary['total_requested_units']} unit(s) across "
            f"{summary['requested_tag_count']} consolidated tag(s). "
            f"Excluded {len(summary['excluded_non_supply_assets'])} existing/dismantle/service/spare item(s)."
        ),
        data={k: v for k, v in summary.items() if k != "citations"},
        citations=summary["citations"],
        fact_kind="effective_requirement",
        record_count=summary["requested_tag_count"],
    )


def _tool_get_pump_requirement(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="get_pump_requirement", family="pump", success=False, summary="No tender selected.", error="missing_tender_id")
    req_id = str(args.get("requirement_id") or runtime.context.page_context.selected_requirement_id or "").strip()
    param_key = str(args.get("parameter_key") or "").strip().lower()
    pump = _resolve_pump(runtime, args)

    stmt = select(Requirement).where(Requirement.tender_pack_id == runtime.tender_id)
    if req_id:
        stmt = stmt.where(Requirement.id == req_id)
    else:
        if pump:
            stmt = stmt.where(Requirement.entity_id == pump.id)
        if param_key:
            stmt = stmt.where(Requirement.parameter_key == param_key)
    rows = list(runtime.db.scalars(stmt.order_by(Requirement.effective_status.asc())).all())
    cits = build_citations_for_requirement_ids(runtime.db, tender_id=runtime.tender_id, requirement_ids=[r.id for r in rows], limit=6)
    return CopilotToolResult(
        tool_name="get_pump_requirement",
        family="pump",
        summary=f"Retrieved {len(rows)} requirement record(s).",
        data={
            "requirements": [
                {
                    "requirement_id": r.id,
                    "entity_id": r.entity_id,
                    "parameter_key": r.parameter_key,
                    "domain": r.domain,
                    "original_wording": r.original_wording,
                    "original_value": r.original_value,
                    "original_unit": r.original_unit,
                    "normalized_value": r.normalized_value_decimal,
                    "normalized_unit": r.normalized_unit,
                    "effective_status": r.effective_status,
                    "resolution_status": r.resolution_status,
                }
                for r in rows
            ]
        },
        citations=cits,
        fact_kind="effective_requirement",
        record_count=len(rows),
    )


def _tool_list_pump_validation_findings(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="list_pump_validation_findings", family="pump", success=False, summary="No tender selected.", error="missing_tender_id")
    pump = _resolve_pump(runtime, args)
    stmt = select(ValidationFinding).where(ValidationFinding.tender_pack_id == runtime.tender_id)
    if pump and not args.get("all_pumps"):
        stmt = stmt.where((ValidationFinding.entity_id == pump.id) | (ValidationFinding.entity_id.is_(None)))
    findings = list(runtime.db.scalars(stmt.order_by(ValidationFinding.created_at.desc())).all())
    return CopilotToolResult(
        tool_name="list_pump_validation_findings",
        family="pump",
        summary=f"Found {len(findings)} validation finding(s).",
        data={
            "findings": [
                {
                    "finding_id": f.id,
                    "entity_id": f.entity_id,
                    "requirement_id": f.requirement_id,
                    "finding_type": f.finding_type,
                    "severity": f.severity,
                    "title": f.title,
                    "description": f.description,
                    "minimal_unsat_core": f.minimal_unsat_core_json,
                    "inputs": f.inputs_json,
                    "results": f.results_json,
                    "resolution_status": f.resolution_status,
                }
                for f in findings
            ]
        },
        fact_kind="derived_calculation",
        record_count=len(findings),
    )


def _tool_get_pump_quantity_breakdown(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    return _tool_calculate_total_quantity(runtime, args)


def _tool_get_pump_source_evidence(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="get_pump_source_evidence", family="pump", success=False, summary="No tender selected.", error="missing_tender_id")
    pump = _resolve_pump(runtime, args)
    if pump is None:
        return CopilotToolResult(tool_name="get_pump_source_evidence", family="pump", success=False, summary="No pump matched.", error="pump_not_found")
    req_ids = list(
        runtime.db.scalars(
            select(Requirement.id).where(Requirement.tender_pack_id == runtime.tender_id, Requirement.entity_id == pump.id)
        ).all()
    )
    cits = build_citations_for_requirement_ids(runtime.db, tender_id=runtime.tender_id, requirement_ids=req_ids, limit=12)
    return CopilotToolResult(
        tool_name="get_pump_source_evidence",
        family="pump",
        summary=f"Retrieved {len(cits)} source citation(s) backing {pump.primary_tag}.",
        data={"pump_id": pump.id, "primary_tag": pump.primary_tag, "evidence": [c.model_dump(mode="json") for c in cits]},
        citations=cits,
        fact_kind="extracted_fact",
        record_count=len(cits),
    )


def register_pump_tools(registry: CopilotToolRegistry) -> None:
    empty_obj = {"type": "object", "properties": {}}
    pump_sel = {"type": "object", "properties": {"pump_id": {"type": "string"}, "pump_tag": {"type": "string"}}}
    specs = [
        ("list_requested_pumps", "List consolidated pump entities separated by lifecycle class.", {"type": "object", "properties": {"include_non_supply": {"type": "boolean"}}}, _tool_list_requested_pumps),
        ("get_pump_details", "Fetch full pump datasheet parameters, evidence, revisions, and findings.", pump_sel, _tool_get_pump_details),
        ("compare_pumps", "Compare two or more pump tags side by side with normalized units and citations.", {"type": "object", "properties": {"pump_tags_or_ids": {"type": "array", "items": {"type": "string"}}}}, _tool_compare_pumps),
        ("filter_pumps", "Filter pumps by lifecycle_class (new_equipment, existing_equipment, dismantle, etc.).", {"type": "object", "properties": {"lifecycle_class": {"type": "string"}}}, _tool_filter_pumps),
        ("calculate_total_quantity", "Deterministically aggregate requested pump supply units excluding existing/installation mentions.", empty_obj, _tool_calculate_total_quantity),
        ("get_pump_requirement", "Get exact requirement details by ID, pump, or parameter key.", {"type": "object", "properties": {"requirement_id": {"type": "string"}, "pump_id": {"type": "string"}, "pump_tag": {"type": "string"}, "parameter_key": {"type": "string"}}}, _tool_get_pump_requirement),
        ("list_pump_validation_findings", "List physics contradictions, concerns, or missing-data findings for a pump.", {"type": "object", "properties": {"pump_id": {"type": "string"}, "pump_tag": {"type": "string"}, "all_pumps": {"type": "boolean"}}}, _tool_list_pump_validation_findings),
        ("get_pump_quantity_breakdown", "Return per-pump duty, standby, installation, and supply quantity breakdown.", empty_obj, _tool_get_pump_quantity_breakdown),
        ("get_pump_source_evidence", "Retrieve all verified source EvidenceRefs linked to a pump entity.", pump_sel, _tool_get_pump_source_evidence),
    ]
    for name, desc, schema, fn in specs:
        registry.register(
            CopilotToolSpec(
                name=name,
                family="pump",
                description=desc,
                input_schema=schema,
                output_schema=empty_obj,
                required_permissions=["viewer"],
                access_mode="read_only",
                estimated_cost="low_db",
            ),
            fn,
        )
