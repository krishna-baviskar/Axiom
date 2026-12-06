"""Phase 19 Intelligent Query Decomposition & Multi-Step Tool Execution Planner."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from axiom.copilot.intent_router import IntentClassification
from axiom.copilot.models import (
    ConversationFocusState,
    CopilotScopeMode,
    CopilotToolCallPlan,
    SemanticContextEnvelope,
    StructuredQuestionIntent,
    SubQueryStep,
)


@dataclass(slots=True)
class PlannedToolCall:
    tool_name: str
    arguments: dict[str, Any] = field(default_factory=dict)
    step_id: str = ""
    description: str = ""
    purpose: str = ""


@dataclass(slots=True)
class QueryPlan:
    intent: str
    scope_mode: CopilotScopeMode
    calls: list[PlannedToolCall] = field(default_factory=list)
    steps: list[SubQueryStep] = field(default_factory=list)
    use_llm_synthesis: bool = True
    preferred_task_type: str = "complex_clause_interpretation"
    structured_intent: StructuredQuestionIntent | None = None


def _add_step(
    plan: QueryPlan,
    *,
    step_id: str,
    tool_name: str,
    arguments: dict[str, Any],
    description: str,
    purpose: str = "",
    depends_on: list[str] | None = None,
) -> None:
    for existing in plan.calls:
        if existing.tool_name == tool_name and existing.arguments == arguments:
            return
    plan.calls.append(
        PlannedToolCall(
            tool_name=tool_name,
            arguments=arguments,
            step_id=step_id,
            description=description,
            purpose=purpose,
        )
    )
    plan.steps.append(
        SubQueryStep(
            step_id=step_id,
            description=description,
            tool_name=tool_name,
            arguments=arguments,
            purpose=purpose,
            depends_on=list(depends_on or []),
        )
    )


def build_query_plan(
    question: str,
    *,
    intent: IntentClassification,
    context: SemanticContextEnvelope,
    scope_mode: CopilotScopeMode,
    focus_state: ConversationFocusState | None = None,
) -> QueryPlan:
    """Decompose simple or compound natural-language questions into exact registered sub-queries."""
    st = intent.structured
    primary = st.primary_intent if st else intent.intent
    tender_id = context.tender_id
    sel_pump = (
        st.current_context_used.get("selected_pump_id")
        if st and st.current_context_used.get("selected_pump_id")
        else context.page_context.selected_pump_id or (focus_state.last_pump_id if focus_state else None)
    )
    sel_req = (
        st.current_context_used.get("selected_requirement_id")
        if st and st.current_context_used.get("selected_requirement_id")
        else context.page_context.selected_requirement_id or (focus_state.last_requirement_id if focus_state else None)
    )
    sel_doc = (
        st.current_context_used.get("selected_document_id")
        if st and st.current_context_used.get("selected_document_id")
        else context.page_context.selected_document_id or (focus_state.last_document_id if focus_state else None)
    )
    sel_finding = (
        st.current_context_used.get("selected_finding_id")
        if st and st.current_context_used.get("selected_finding_id")
        else context.page_context.selected_finding_id or (focus_state.last_finding_id if focus_state else None)
    )
    tags = [t for t in (st.referenced_entities if st else []) if not t.lower().endswith((".pdf", ".xlsx", ".docx", ".txt"))]
    params = list(st.requested_parameters if st else [])
    secondaries = set(st.secondary_intents if st else [])

    is_complex = bool(st and st.complexity in {"moderate", "complex"})
    task_type = "complex_clause_interpretation" if is_complex else "narrative_synthesis"

    plan = QueryPlan(
        intent=primary,
        scope_mode=scope_mode,
        use_llm_synthesis=True,
        preferred_task_type=task_type,
        structured_intent=st,
    )

    if st and st.user_objective == "greeting":
        if tender_id:
            _add_step(
                plan,
                step_id="greet_1",
                tool_name="get_tender_overview",
                arguments={},
                description="Fetch active tender title and revision cleanly for greeting.",
                purpose="Lightweight active tender context",
            )
        else:
            _add_step(
                plan,
                step_id="greet_1",
                tool_name="list_authorized_tenders",
                arguments={},
                description="List active workspace tenders cleanly for greeting.",
                purpose="Lightweight workspace context",
            )
        return plan

    if primary == "workspace_overview" or not tender_id:
        _add_step(
            plan,
            step_id="ws_1",
            tool_name="list_authorized_tenders",
            arguments={},
            description="List all authorized tender packs in active workspace.",
            purpose="Workspace scope inventory",
        )
        _add_step(
            plan,
            step_id="ws_2",
            tool_name="get_processing_metrics",
            arguments={},
            description="Inspect AI Gateway & HyperCore telemetry across workspace.",
            purpose="Workspace telemetry",
        )
        return plan

    if primary == "pump_quantity":
        _add_step(
            plan,
            step_id="qty_1",
            tool_name="calculate_total_quantity",
            arguments={},
            description="Deterministically sum requested supply units excluding existing/dismantle/spares.",
            purpose="Authoritative supply total",
        )
        _add_step(
            plan,
            step_id="qty_2",
            tool_name="list_requested_pumps",
            arguments={"include_non_supply": True},
            description="Retrieve all requested new pumps and separated non-supply items.",
            purpose="Complete lifecycle breakdown",
        )
        _add_step(
            plan,
            step_id="qty_3",
            tool_name="search_document_content",
            arguments={"query": "pump quantity schedule BOQ units supply", "limit": 8},
            description="Retrieve source schedule / BOQ clauses stating pump quantities.",
            purpose="Provenance citations",
        )

    elif primary == "extremum_ranking":
        comp_cond = st.comparison_condition if st else {}
        param = str(comp_cond.get("parameter") or (params[0] if params else "power"))
        direction = str(comp_cond.get("extremum") or "highest")
        _add_step(
            plan,
            step_id="ext_1",
            tool_name="list_requested_pumps",
            arguments={"include_non_supply": False},
            description="Enumerate every requested new_equipment pump so none are omitted before ranking.",
            purpose="Complete pump candidate set",
        )
        _add_step(
            plan,
            step_id="ext_2",
            tool_name="rank_pumps_by_parameter",
            arguments={"parameter": param, "direction": direction},
            description=f"Normalize units and deterministically rank all pumps by {direction} {param} (facts vs calculated).",
            purpose="Exact Pint/Decimal cross-pump ranking",
            depends_on=["ext_1"],
        )
        _add_step(
            plan,
            step_id="ext_3",
            tool_name="list_pump_validation_findings",
            arguments={"all_pumps": True},
            description="Inspect physics and motor validation findings explaining power demand and gaps.",
            purpose="Causal engineering rationale",
        )
        _add_step(
            plan,
            step_id="ext_4",
            tool_name="search_document_content",
            arguments={"query": f"{param} datasheet pump schedule rating", "limit": 8},
            description=f"Locate source pages and clauses specifying pump {param}.",
            purpose="Source citation backing",
        )

    elif primary == "pump_compare":
        target_tags = [t for t in tags if not t.lower().endswith((".pdf", ".xlsx", ".docx", ".txt"))][:12]
        _add_step(
            plan,
            step_id="cmp_1",
            tool_name="compare_pumps",
            arguments={
                "pump_tags_or_ids": target_tags,
                "include_all": bool(st and st.requires_complete_list) or len(target_tags) == 0,
            },
            description="Compare normalized effective parameters side-by-side across selected or all new pumps.",
            purpose="Normalized multi-pump comparison",
        )
        _add_step(
            plan,
            step_id="cmp_2",
            tool_name="list_pump_validation_findings",
            arguments={"all_pumps": True},
            description="Check engineering feasibility findings affecting compared pumps.",
            purpose="Feasibility delta context",
        )

    elif primary == "counterfactual":
        overrides = dict((st.comparison_condition if st else {}).get("overrides") or {})
        _add_step(
            plan,
            step_id="cf_1",
            tool_name="simulate_counterfactual",
            arguments={
                "pump_id": sel_pump,
                "pump_tag": tags[0] if tags else None,
                "flow_m3h": overrides.get("flow"),
                "head_m": overrides.get("head"),
                "efficiency_pct": overrides.get("efficiency"),
                "motor_power_kw": overrides.get("motor_power"),
            },
            description="Run isolated sandboxed physics/motor counterfactual recalculation without modifying tender facts.",
            purpose="Deterministic counterfactual proof",
        )

    elif primary == "mandatory_documents":
        _add_step(
            plan,
            step_id="doc_1",
            tool_name="get_required_documents",
            arguments={},
            description="Retrieve extracted mandatory documents, submittals, certificates, and forms.",
            purpose="Complete required documents list",
        )
        _add_step(
            plan,
            step_id="doc_2",
            tool_name="search_document_content",
            arguments={
                "query": "mandatory document submit annexure certificate checklist bid envelope",
                "limit": 10,
            },
            description="Search tender pack text for additional required bid documents and certificates.",
            purpose="Exhaustive document recovery",
        )
        _add_step(
            plan,
            step_id="doc_3",
            tool_name="get_document_manifest",
            arguments={"tender_id": tender_id},
            description="Check uploaded documents inventory in active tender.",
            purpose="Uploaded vs required clarity",
        )

    elif primary == "zero_loss_gaps":
        _add_step(
            plan,
            step_id="zl_1",
            tool_name="get_coverage_metrics",
            arguments={},
            description="Read Zero-Loss conservation coverage metrics.",
            purpose="Accounting overview",
        )
        _add_step(
            plan,
            step_id="zl_2",
            tool_name="list_residual_fragments",
            arguments={"only_uncovered": True},
            description="Inspect unresolved or partially covered source fragments and residual spans.",
            purpose="Explicit missing/unresolved inventory",
        )
        _add_step(
            plan,
            step_id="zl_3",
            tool_name="list_requested_pumps",
            arguments={"include_non_supply": True},
            description="Identify pumps with incomplete or not_stated technical specifications.",
            purpose="Missing pump parameter coverage",
        )
        _add_step(
            plan,
            step_id="zl_4",
            tool_name="investigate_missing_requirement",
            arguments={"query": question[:180]},
            description="Cross-check persisted requirements and fragments via Zero-Loss recovery.",
            purpose="Zero-loss gap diagnosis",
        )

    elif primary in {"revisions_diff", "value_explanation"}:
        if sel_req:
            _add_step(
                plan,
                step_id="rev_1",
                tool_name="get_requirement_evidence",
                arguments={"requirement_id": sel_req},
                description="Fetch exact source citations backing active requirement.",
                purpose="Requirement provenance",
            )
            _add_step(
                plan,
                step_id="rev_2",
                tool_name="explain_effective_requirement",
                arguments={"requirement_id": sel_req},
                description="Explain original vs superseded vs effective amendment chain.",
                purpose="Revision delta explanation",
            )
            _add_step(
                plan,
                step_id="rev_2b",
                tool_name="get_requirement_history",
                arguments={"requirement_id": sel_req},
                description="Inspect full revision history of active requirement.",
                purpose="Historical audit trail",
            )
        _add_step(
            plan,
            step_id="rev_3",
            tool_name="list_amendments",
            arguments={},
            description="Retrieve chronological tender revision and addendum timeline.",
            purpose="Corrigendum/addendum trace",
        )
        if sel_pump or tags:
            _add_step(
                plan,
                step_id="rev_4",
                tool_name="get_pump_details",
                arguments={"pump_id": sel_pump, "pump_tag": tags[0] if tags else None},
                description="Inspect pump's current effective and historical parameters.",
                purpose="Entity value verification",
            )
        if primary == "value_explanation" or "why_explanation" in secondaries:
            _add_step(
                plan,
                step_id="rev_5",
                tool_name="list_pump_validation_findings",
                arguments={"pump_id": sel_pump, "pump_tag": tags[0] if tags else None, "all_pumps": not bool(sel_pump or tags)},
                description="Check engineering calculations and conflicts related to this value.",
                purpose="Physics rationale",
            )
        _add_step(
            plan,
            step_id="rev_6",
            tool_name="search_original_clause" if (st and st.revision_scope in {"original", "diff", "historical"}) else "search_document_content",
            arguments={"query": question[:200]},
            description="Search effective and superseded document clauses for surrounding context.",
            purpose="Clause-level evidence",
        )

    elif primary == "provenance_trace":
        if sel_req:
            _add_step(
                plan,
                step_id="prov_1",
                tool_name="get_requirement_evidence",
                arguments={"requirement_id": sel_req},
                description="Trace active requirement back to exact document, page, clause, and cell.",
                purpose="Requirement citation",
            )
        if sel_pump or tags:
            _add_step(
                plan,
                step_id="prov_2",
                tool_name="get_pump_source_evidence",
                arguments={"pump_id": sel_pump, "pump_tag": tags[0] if tags else None},
                description="Fetch pump citations and linked document fragments.",
                purpose="Pump source citations",
            )
        search_q = " ".join(
            [t for t in tags]
            + [p for p in params]
            + ([str(focus_state.last_cited_sources[0].get("excerpt") or "")[:80]] if focus_state and focus_state.last_cited_sources else [])
        ).strip() or question[:160]
        _add_step(
            plan,
            step_id="prov_3",
            tool_name="search_document_content",
            arguments={"query": search_q, "limit": 8},
            description="Retrieve source fragments matching referenced value or claim.",
            purpose="Direct source verification",
        )

    elif primary == "commercial_compliance" and "financial eligibility" in question.casefold():
        _add_step(
            plan,
            step_id="financial_eligibility",
            tool_name="list_commercial_conditions",
            arguments={"category": "financial_eligibility"},
            description="Read all persisted financial eligibility clauses.",
            purpose="Financial eligibility requirements",
        )

    elif primary in {"important_conditions", "commercial_compliance"}:
        is_important = primary == "important_conditions" or bool((st.filters if st else {}).get("only_important"))
        _add_step(
            plan,
            step_id="com_1",
            tool_name="list_critical_conditions" if is_important else "list_commercial_conditions",
            arguments={},
            description="List effective commercial, eligibility, deadline, EMD, LD, and warranty terms.",
            purpose="Commercial & compliance terms",
        )
        _add_step(
            plan,
            step_id="com_2",
            tool_name="get_submission_deadlines",
            arguments={},
            description="Inspect bid submission deadlines and validity terms.",
            purpose="Key bid dates",
        )
        _add_step(
            plan,
            step_id="com_3",
            tool_name="list_amendments",
            arguments={},
            description="Check whether addenda modified commercial clauses or deadlines.",
            purpose="Latest effective amendments",
        )
        _add_step(
            plan,
            step_id="com_4",
            tool_name="search_document_content",
            arguments={"query": question[:180], "limit": 8},
            description="Search source documents for commercial exceptions and AND/OR conditions.",
            purpose="Supporting commercial evidence",
        )

    elif primary == "engineering_check":
        _add_step(
            plan,
            step_id="eng_1",
            tool_name="list_pump_validation_findings",
            arguments={"pump_id": sel_pump, "pump_tag": tags[0] if tags else None, "all_pumps": not bool(sel_pump or tags)},
            description="Inspect deterministic Pint/Decimal/Z3 engineering findings across pump entities.",
            purpose="Physics & feasibility findings",
        )
        if sel_pump or tags:
            _add_step(
                plan,
                step_id="eng_2",
                tool_name="validate_motor_requirement",
                arguments={"pump_id": sel_pump, "pump_tag": tags[0] if tags else None},
                description="Verify specified motor rating vs hydraulic shaft power calculation.",
                purpose="Motor adequacy check",
            )
            _add_step(
                plan,
                step_id="eng_3",
                tool_name="get_pump_details",
                arguments={"pump_id": sel_pump, "pump_tag": tags[0] if tags else None},
                description="Fetch complete hydraulic and mechanical attributes for the target pump.",
                purpose="Pump parameter backing",
            )
        else:
            _add_step(
                plan,
                step_id="eng_4",
                tool_name="rank_pumps_by_parameter",
                arguments={"parameter": params[0] if params else "power", "direction": "highest"},
                description="Cross-check hydraulic and motor metrics across all requested pumps.",
                purpose="Cross-pump validation summary",
            )
        if sel_finding or any(k in question.lower() for k in ("warning", "finding", "explain", "equation", "inputs", "unsat")):
            _add_step(
                plan,
                step_id="eng_5",
                tool_name="explain_engineering_finding",
                arguments={"finding_id": sel_finding},
                description="Explain engineering finding inputs, equation, assumptions, results, and Z3 unsat_core.",
                purpose="Finding detail",
            )

    elif primary in {"pump_query", "entity_profile"}:
        target_tag = tags[0] if tags else None
        if sel_pump or target_tag:
            _add_step(
                plan,
                step_id="pq_1",
                tool_name="get_pump_details",
                arguments={"pump_id": sel_pump, "pump_tag": target_tag},
                description="Retrieve complete profile, effective requirements, findings, and lifecycle classification for pump.",
                purpose="Full entity detail",
            )
            _add_step(
                plan,
                step_id="pq_2",
                tool_name="list_pump_validation_findings",
                arguments={"pump_id": sel_pump, "pump_tag": target_tag, "all_pumps": False},
                description="Check engineering warnings and proofs for the pump.",
                purpose="Entity validation status",
            )
            _add_step(
                plan,
                step_id="pq_3",
                tool_name="search_document_content",
                arguments={
                    "query": f"{target_tag or ''} {' '.join(params)}".strip() or question[:160],
                    "limit": 8,
                },
                description="Retrieve raw datasheet/specification clauses for the pump and requested parameters.",
                purpose="Direct clause citations",
            )
        else:
            _add_step(
                plan,
                step_id="pq_all_1",
                tool_name="list_requested_pumps",
                arguments={"include_non_supply": True},
                description="Retrieve full pump inventory and key duty parameters.",
                purpose="Pump inventory lookup",
            )
            if params:
                _add_step(
                    plan,
                    step_id="pq_all_2",
                    tool_name="rank_pumps_by_parameter",
                    arguments={"parameter": params[0], "direction": "highest"},
                    description=f"Summarize normalized values for requested parameter '{params[0]}' across pumps.",
                    purpose="Normalized parameter summary",
                )

    elif primary == "graph_explore":
        _add_step(
            plan,
            step_id="gr_1",
            tool_name="get_entity_neighbors",
            arguments={
                "node_id": sel_pump or sel_req or sel_doc or None,
                "pump_tag": tags[0] if tags else None,
                "query_label": sel_doc or (tags[0] if tags else None),
            },
            description="Traverse knowledge graph links between documents, requirements, pumps, findings, and revisions.",
            purpose="Relationship traversal",
        )

    elif primary == "dashboard_or_performance":
        _add_step(
            plan,
            step_id="perf_1",
            tool_name="get_tender_kpi_overview",
            arguments={"tender_id": tender_id},
            description="Inspect how all dashboard KPI metrics are deterministically calculated from persisted tables.",
            purpose="KPI metric breakdown",
        )
        _add_step(
            plan,
            step_id="perf_2",
            tool_name="list_pump_validation_findings",
            arguments={"all_pumps": True},
            description="Load open engineering findings reflected in dashboard metrics.",
            purpose="Dashboard findings summary",
        )
        _add_step(
            plan,
            step_id="perf_3",
            tool_name="get_coverage_metrics",
            arguments={},
            description="Load Zero-Loss coverage ratios summarized on the dashboard.",
            purpose="Zero-Loss dashboard coverage",
        )
        _add_step(
            plan,
            step_id="perf_4",
            tool_name="get_processing_metrics",
            arguments={},
            description="Retrieve HyperCore processing speed, cache hits, OCR escalation, and AI Gateway spend.",
            purpose="HyperCore telemetry",
        )

    else:
        _add_step(
            plan,
            step_id="gen_1",
            tool_name="search_document_content",
            arguments={"query": question[:200], "limit": 10},
            description="Perform hybrid full-text, synonym, and clause-hierarchy search across tender fragments.",
            purpose="Relevant clause retrieval",
        )
        _add_step(
            plan,
            step_id="gen_2",
            tool_name="get_tender_overview",
            arguments={"tender_id": tender_id},
            description="Load tender overview, document count, revision number, and pump/finding counts.",
            purpose="Tender baseline",
        )
        _add_step(
            plan,
            step_id="gen_3",
            tool_name="list_requested_pumps",
            arguments={"include_non_supply": False},
            description="Load active requested pump inventory.",
            purpose="Scope context",
        )

    if "provenance_citations" in secondaries and not any(c.tool_name in {"search_document_content", "search_original_clause"} for c in plan.calls):
        _add_step(
            plan,
            step_id="sec_prov",
            tool_name="search_document_content",
            arguments={"query": f"{' '.join(tags)} {' '.join(params)}".strip() or question[:160], "limit": 8},
            description="Fetch source clauses supporting the answer.",
            purpose="Compound provenance",
        )
    if "revision_history" in secondaries and not any(c.tool_name == "list_amendments" for c in plan.calls):
        _add_step(
            plan,
            step_id="sec_rev",
            tool_name="list_amendments",
            arguments={},
            description="Check tender revisions and addenda affecting the queried topic.",
            purpose="Compound revision audit",
        )
    if "engineering_validation" in secondaries and not any(c.tool_name == "validate_motor_requirement" for c in plan.calls):
        _add_step(
            plan,
            step_id="sec_eng",
            tool_name="validate_motor_requirement",
            arguments={"pump_id": sel_pump, "pump_tag": tags[0] if tags else None},
            description="Verify specified motor rating vs hydraulic/shaft power requirement cleanly.",
            purpose="Compound motor & physics validation",
        )
    if sel_doc and not any(c.tool_name == "get_document_page" for c in plan.calls) and primary in {"general_search", "provenance_trace", "entity_profile"}:
        _add_step(
            plan,
            step_id="sec_doc",
            tool_name="get_document_page",
            arguments={"document_id": sel_doc, "page_number": 1},
            description="Inspect clauses from the currently selected/referenced document.",
            purpose="Selected document grounding",
        )

    return plan


def build_deterministic_tool_plan(
    *,
    question: str,
    intent: str | IntentClassification,
    context: SemanticContextEnvelope,
    max_tools: int = 8,
    resolved_single_tender_id: str | None = None,
    focus_state: ConversationFocusState | None = None,
    scope_mode: CopilotScopeMode | None = None,
) -> tuple[list[CopilotToolCallPlan], bool]:
    """Decompose intent into ordered CopilotToolCallPlan steps plus needs_clarification flag."""
    eff_intent = (
        intent
        if isinstance(intent, IntentClassification)
        else IntentClassification(intent=str(intent))
    )
    eff_ctx = context
    if resolved_single_tender_id and not context.tender_id:
        eff_ctx = context.model_copy(
            update={"tender_id": resolved_single_tender_id, "scope_mode": "current_tender"}
        )
    eff_scope = scope_mode or eff_ctx.scope_mode
    plan = build_query_plan(
        question,
        intent=eff_intent,
        context=eff_ctx,
        scope_mode=eff_scope,
        focus_state=focus_state,
    )
    needs_clar = bool(eff_intent.structured and eff_intent.structured.needs_clarification)
    cap = max(2, min(int(max_tools or 8), 12))
    steps = [
        CopilotToolCallPlan(
            tool_name=c.tool_name,
            arguments=dict(c.arguments),
            rationale=c.description or c.purpose or "Phase 19 decomposed sub-query",
        )
        for c in plan.calls[:cap]
    ]
    return steps, needs_clar
