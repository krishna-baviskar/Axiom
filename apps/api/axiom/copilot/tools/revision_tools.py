"""Amendment, timeline comparison, requirement history & supersession tools."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from axiom.api.routes.tenders import get_tender_timeline, list_requirement_revisions
from axiom.copilot.models import CopilotCitation, CopilotToolResult, CopilotToolSpec, CopilotUIAction
from axiom.copilot.structured_query import build_citations_for_requirement_ids
from axiom.copilot.tool_registry import CopilotToolRegistry, CopilotToolRuntime
from axiom.persistence.models import Document, Requirement, RequirementRevision


def _tool_list_amendments(runtime: CopilotToolRuntime, _args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="list_amendments", family="revision", success=False, summary="No tender selected.", error="missing_tender_id")
    tl = get_tender_timeline(runtime.tender_id, checkpoint_index=None, revision_num=None, db=runtime.db)
    deltas = [d.model_dump(mode="json") for cp in tl.checkpoints for d in cp.deltas if cp.revision_num > 1]
    return CopilotToolResult(
        tool_name="list_amendments",
        family="revision",
        summary=f"Found {len(deltas)} post-baseline amendment delta(s) across {len(tl.checkpoints)} timeline checkpoint(s).",
        data={"checkpoints": [cp.model_dump(mode="json") for cp in tl.checkpoints], "amendment_deltas": deltas},
        fact_kind="effective_requirement",
        record_count=len(deltas),
        actions=[
            CopilotUIAction(
                action_id="open-time-machine",
                label="Open Tender Time Machine",
                action_type="navigate",
                target_route=f"/tenders/{runtime.tender_id}/revisions",
            )
        ],
    )


def _tool_compare_revisions(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="compare_revisions", family="revision", success=False, summary="No tender selected.", error="missing_tender_id")
    tl = get_tender_timeline(runtime.tender_id, checkpoint_index=None, revision_num=args.get("revision_num"), db=runtime.db)
    req_ids = [d.target_id for cp in tl.checkpoints if cp.revision_num > 1 for d in cp.deltas]
    cits = build_citations_for_requirement_ids(runtime.db, tender_id=runtime.tender_id, requirement_ids=req_ids, limit=8)
    changed_rows = [
        {
            "requirement_id": d.target_id,
            "scope": d.affected_scope,
            "parameter": d.parameter_or_category,
            "previous_value": d.previous_value,
            "new_value": d.new_value,
            "source_document": d.supporting_document_name,
            "rationale": d.rationale,
            "revision_num": cp.revision_num,
        }
        for cp in tl.checkpoints
        if cp.revision_num > 1
        for d in cp.deltas
    ]
    return CopilotToolResult(
        tool_name="compare_revisions",
        family="revision",
        summary=f"Identified {len(changed_rows)} original-to-effective value change(s) ending at Rev #{tl.selected_revision_num}.",
        data={"selected_revision_num": tl.selected_revision_num, "changes": changed_rows},
        citations=cits,
        fact_kind="effective_requirement",
        record_count=len(changed_rows),
    )


def _tool_explain_effective_requirement(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="explain_effective_requirement", family="revision", success=False, summary="No tender selected.", error="missing_tender_id")
    req_id = str(args.get("requirement_id") or runtime.context.page_context.selected_requirement_id or "").strip()
    if not req_id:
        return _tool_compare_revisions(runtime, args)
    req = runtime.db.scalar(
        select(Requirement).where(Requirement.tender_pack_id == runtime.tender_id, Requirement.id == req_id)
    )
    if req is None:
        return CopilotToolResult(tool_name="explain_effective_requirement", family="revision", success=False, summary="Requirement not found.", error="requirement_not_found")
    revs = list_requirement_revisions(runtime.tender_id, req.id, db=runtime.db)
    cits = build_citations_for_requirement_ids(runtime.db, tender_id=runtime.tender_id, requirement_ids=[req.id], limit=6)
    return CopilotToolResult(
        tool_name="explain_effective_requirement",
        family="revision",
        summary=f"{req.parameter_key}: current='{req.original_value} {req.original_unit or ''}', status={req.effective_status}, {len(revs)} revision(s).",
        data={
            "requirement_id": req.id,
            "parameter_key": req.parameter_key,
            "effective_status": req.effective_status,
            "current_value": f"{req.original_value} {req.original_unit or ''}".strip(),
            "revisions": [r.model_dump(mode="json") for r in revs],
        },
        citations=cits,
        fact_kind="effective_requirement",
        record_count=len(revs),
    )


def _tool_get_requirement_history(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    return _tool_explain_effective_requirement(runtime, args)


def _tool_get_amendment_impact(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    return _tool_compare_revisions(runtime, args)


def _tool_list_superseded_requirements(runtime: CopilotToolRuntime, _args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="list_superseded_requirements", family="revision", success=False, summary="No tender selected.", error="missing_tender_id")
    rows = list(
        runtime.db.scalars(
            select(Requirement).where(
                Requirement.tender_pack_id == runtime.tender_id,
                Requirement.effective_status == "superseded",
            )
        ).all()
    )
    cits = build_citations_for_requirement_ids(runtime.db, tender_id=runtime.tender_id, requirement_ids=[r.id for r in rows], fact_kind="extracted_fact", limit=6)
    return CopilotToolResult(
        tool_name="list_superseded_requirements",
        family="revision",
        summary=f"Found {len(rows)} superseded historical requirement(s).",
        data={
            "superseded": [
                {
                    "requirement_id": r.id,
                    "parameter_key": r.parameter_key,
                    "original_value": f"{r.original_value} {r.original_unit or ''}".strip(),
                    "superseded_by_id": (r.logic_group_json or {}).get("superseded_by_id"),
                }
                for r in rows
            ]
        },
        citations=cits,
        fact_kind="extracted_fact",
        record_count=len(rows),
    )


def register_revision_tools(registry: CopilotToolRegistry) -> None:
    empty_obj = {"type": "object", "properties": {}}
    specs = [
        ("list_amendments", "List post-baseline tender amendment/corrigendum deltas and timeline checkpoints.", empty_obj, _tool_list_amendments),
        ("compare_revisions", "Compare original baseline requirements against effective post-amendment values.", {"type": "object", "properties": {"revision_num": {"type": "integer"}}}, _tool_compare_revisions),
        ("explain_effective_requirement", "Explain why an effective requirement holds its current value using precedence & revision history.", {"type": "object", "properties": {"requirement_id": {"type": "string"}}}, _tool_explain_effective_requirement),
        ("get_requirement_history", "Return immutable RequirementRevision timeline entries for a requirement.", {"type": "object", "properties": {"requirement_id": {"type": "string"}}}, _tool_get_requirement_history),
        ("get_amendment_impact", "Show requirements and values altered by amendments.", empty_obj, _tool_get_amendment_impact),
        ("list_superseded_requirements", "List superseded historical specifications replaced by later corrigenda.", empty_obj, _tool_list_superseded_requirements),
    ]
    for name, desc, schema, fn in specs:
        registry.register(
            CopilotToolSpec(
                name=name,
                family="revision",
                description=desc,
                input_schema=schema,
                output_schema=empty_obj,
                required_permissions=["viewer"],
                access_mode="read_only",
                estimated_cost="low_db",
            ),
            fn,
        )
