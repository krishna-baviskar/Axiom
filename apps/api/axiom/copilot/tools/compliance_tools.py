"""Commercial conditions, Kleene eligibility, deadlines & checklist tools."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from axiom.api.routes.tenders import _build_live_compliance_payload
from axiom.copilot.models import CopilotToolResult, CopilotToolSpec, CopilotUIAction
from axiom.copilot.structured_query import build_citations_for_requirement_ids
from axiom.copilot.tool_registry import CopilotToolRegistry, CopilotToolRuntime
from axiom.persistence.models import Requirement


def _tool_list_commercial_conditions(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="list_commercial_conditions", family="compliance", success=False, summary="No tender selected.", error="missing_tender_id")
    query = select(Requirement).where(
        Requirement.tender_pack_id == runtime.tender_id,
        Requirement.domain.in_(["commercial", "eligibility"]),
        Requirement.effective_status == "effective",
    )
    if category := args.get("category"):
        query = query.where(Requirement.parameter_key == category)
    rows = list(runtime.db.scalars(query).all())
    cits = build_citations_for_requirement_ids(runtime.db, tender_id=runtime.tender_id, requirement_ids=[r.id for r in rows], limit=40)
    return CopilotToolResult(
        tool_name="list_commercial_conditions",
        family="compliance",
        summary=f"Retrieved {len(rows)} effective commercial / eligibility condition(s).",
        data={
            "conditions": [
                {
                    "condition_id": r.id,
                    "parameter_key": r.parameter_key,
                    "title": r.parameter_label,
                    "original_wording": r.original_wording,
                    "threshold": f"{r.original_value} {r.original_unit or ''}".strip(),
                    "normalized_threshold": f"{r.normalized_value_decimal} {r.normalized_unit or ''}".strip() if r.normalized_value_decimal else None,
                    "criticality": (r.logic_group_json or {}).get("criticality", "medium"),
                    "exceptions": (r.logic_group_json or {}).get("exceptions", []),
                    "logical_expression": (r.logic_group_json or {}).get("executable_ast") or (r.logic_group_json or {}).get("logic_tree"),
                }
                for r in rows
            ]
        },
        citations=cits,
        fact_kind="effective_requirement",
        record_count=len(rows),
        actions=[
            CopilotUIAction(
                action_id="open-compliance-center",
                label="Open Compliance Center",
                action_type="navigate",
                target_route=f"/tenders/{runtime.tender_id}/compliance",
            )
        ],
    )


def _tool_list_critical_conditions(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    res = _tool_list_commercial_conditions(runtime, args)
    if not res.success:
        return res
    all_conds = res.data.get("conditions", [])
    critical = [
        c for c in all_conds if str(c.get("criticality", "")).lower() in {"dealbreaker", "critical", "high"}
    ] or all_conds
    return CopilotToolResult(
        tool_name="list_critical_conditions",
        family="compliance",
        summary=f"Found {len(critical)} mandatory/high-criticality commercial condition(s) (logical OR/exceptions preserved).",
        data={"critical_conditions": critical, "total_conditions": len(all_conds)},
        citations=res.citations,
        fact_kind="effective_requirement",
        record_count=len(critical),
        actions=res.actions,
    )


def _tool_get_submission_deadlines(runtime: CopilotToolRuntime, _args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="get_submission_deadlines", family="compliance", success=False, summary="No tender selected.", error="missing_tender_id")
    rep = _build_live_compliance_payload(runtime.db, runtime.tender_id)
    dls = rep.deadlines
    return CopilotToolResult(
        tool_name="get_submission_deadlines",
        family="compliance",
        summary=f"Extracted {len(dls.get('items', []))} deadline / validity item(s).",
        data=dls,
        fact_kind="effective_requirement",
        record_count=len(dls.get("items", [])),
    )


def _tool_get_required_documents(runtime: CopilotToolRuntime, _args: dict[str, Any]) -> CopilotToolResult:
    from axiom.copilot.retrieval import search_tender_clauses_and_fragments

    if not runtime.tender_id:
        return CopilotToolResult(tool_name="get_required_documents", family="compliance", success=False, summary="No tender selected.", error="missing_tender_id")
    rep = _build_live_compliance_payload(runtime.db, runtime.tender_id)
    items = list(rep.checklist.get("items", []))
    req_cits = build_citations_for_requirement_ids(
        runtime.db,
        tender_id=runtime.tender_id,
        requirement_ids=[str(it.get("condition_id")) for it in items if it.get("condition_id")],
        limit=24,
    )
    hits, frag_cits = search_tender_clauses_and_fragments(
        runtime.db,
        tender_id=runtime.tender_id,
        query="mandatory document checklist annexure certificate enclosure bid submittal required",
        limit=8,
    )
    return CopilotToolResult(
        tool_name="get_required_documents",
        family="compliance",
        summary=f"Submission checklist contains {len(items)} required document item(s) plus {len(hits)} supporting clause hit(s).",
        data={**rep.checklist, "supporting_document_clauses": hits},
        citations=(req_cits + frag_cits)[:24],
        fact_kind="effective_requirement",
        record_count=len(items),
    )


def _tool_evaluate_eligibility(runtime: CopilotToolRuntime, _args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="evaluate_eligibility", family="compliance", success=False, summary="No tender selected.", error="missing_tender_id")
    rep = _build_live_compliance_payload(runtime.db, runtime.tender_id)
    return CopilotToolResult(
        tool_name="evaluate_eligibility",
        family="compliance",
        summary=(
            f"Overall eligibility={rep.overall_eligibility_status}: "
            f"{rep.satisfied_count} satisfied, {rep.unsatisfied_count} unsatisfied, {rep.unknown_count} unknown."
        ),
        data={
            "overall_status": rep.overall_eligibility_status,
            "profile_present": rep.profile_present,
            "satisfied_count": rep.satisfied_count,
            "unsatisfied_count": rep.unsatisfied_count,
            "unknown_count": rep.unknown_count,
            "missing_profile_inputs": rep.missing_profile_inputs,
            "blocking_condition_ids": rep.blocking_condition_ids,
            "items": rep.eligibility_items,
            "disclaimer": rep.disclaimer,
        },
        fact_kind="derived_calculation",
        unresolved=list(rep.missing_profile_inputs),
        record_count=len(rep.eligibility_items),
        actions=[
            CopilotUIAction(
                action_id="open-eligibility",
                label="Open Compliance & Profile",
                action_type="navigate",
                target_route=f"/tenders/{runtime.tender_id}/compliance",
            )
        ],
    )


def _tool_explain_eligibility_condition(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    res = _tool_evaluate_eligibility(runtime, args)
    if not res.success:
        return res
    cid = str(args.get("condition_id") or runtime.context.page_context.selected_condition_id or "").strip()
    items = res.data.get("items", [])
    if cid:
        matched = [it for it in items if it.get("condition_id") == cid]
        return CopilotToolResult(
            tool_name="explain_eligibility_condition",
            family="compliance",
            summary=f"Evaluated Kleene AST for condition {cid[:8]}." if matched else f"Condition {cid} not found.",
            data={"items": matched},
            fact_kind="derived_calculation",
            record_count=len(matched),
        )
    return res


def _tool_get_unresolved_compliance_conditions(runtime: CopilotToolRuntime, _args: dict[str, Any]) -> CopilotToolResult:
    res = _tool_evaluate_eligibility(runtime, {})
    if not res.success:
        return res
    unknown_items = [
        it for it in res.data.get("items", []) if (it.get("evaluation") or {}).get("truth_value") == "unknown"
    ]
    return CopilotToolResult(
        tool_name="get_unresolved_compliance_conditions",
        family="compliance",
        summary=f"{len(unknown_items)} eligibility condition(s) remain UNKNOWN due to missing manufacturer profile inputs.",
        data={"unresolved_conditions": unknown_items, "missing_profile_inputs": res.data.get("missing_profile_inputs", [])},
        fact_kind="unresolved",
        unresolved=list(res.data.get("missing_profile_inputs", [])),
        record_count=len(unknown_items),
    )


def register_compliance_tools(registry: CopilotToolRegistry) -> None:
    empty_obj = {"type": "object", "properties": {}}
    condition_filter = {"type": "object", "properties": {"category": {"type": "string"}}}
    specs = [
        ("list_commercial_conditions", "List all effective commercial and bidding requirements.", condition_filter, _tool_list_commercial_conditions),
        ("list_critical_conditions", "List dealbreaker, critical, and high-risk bidding obligations.", condition_filter, _tool_list_critical_conditions),
        ("get_submission_deadlines", "Retrieve bid submission deadlines, validity periods, and schedule windows.", empty_obj, _tool_get_submission_deadlines),
        ("get_required_documents", "Return required tender submission checklist documents.", empty_obj, _tool_get_required_documents),
        ("evaluate_eligibility", "Evaluate three-valued Kleene eligibility (SATISFIED/UNSATISFIED/UNKNOWN) against manufacturer profile.", empty_obj, _tool_evaluate_eligibility),
        ("explain_eligibility_condition", "Explain a specific eligibility AST node and its Kleene truth verdict.", {"type": "object", "properties": {"condition_id": {"type": "string"}}}, _tool_explain_eligibility_condition),
        ("get_unresolved_compliance_conditions", "List commercial eligibility gates currently UNKNOWN.", empty_obj, _tool_get_unresolved_compliance_conditions),
    ]
    for name, desc, schema, fn in specs:
        registry.register(
            CopilotToolSpec(
                name=name,
                family="compliance",
                description=desc,
                input_schema=schema,
                output_schema=empty_obj,
                required_permissions=["viewer"],
                access_mode="read_only",
                estimated_cost="low_db",
            ),
            fn,
        )
