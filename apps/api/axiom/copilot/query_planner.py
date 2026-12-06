"""Context-aware bounded query planner translating intent + page context into allowlisted tool plans."""

from __future__ import annotations

import re

from axiom.copilot.intent_router import IntentClassification
from axiom.copilot.models import CopilotToolCallPlan, SemanticContextEnvelope


def build_deterministic_tool_plan(
    *,
    question: str,
    intent: IntentClassification,
    context: SemanticContextEnvelope,
    max_tools: int = 8,
) -> tuple[list[CopilotToolCallPlan], bool]:
    """Build an ordered, deduplicated tool execution plan grounded in active scope and page selection."""
    plans: list[CopilotToolCallPlan] = []
    seen: set[str] = set()
    pctx = context.page_context
    has_tender = context.tender_id is not None
    needs_clarification = False

    def _add(name: str, args: dict | None = None, rationale: str = "") -> None:
        if len(plans) >= max_tools:
            return
        sig = f"{name}:{sorted((args or {}).items())}"
        if sig in seen:
            return
        seen.add(sig)
        plans.append(CopilotToolCallPlan(tool_name=name, arguments=args or {}, rationale=rationale))

    if context.scope_mode == "workspace_tenders" or not has_tender:
        _add("list_authorized_tenders", {"limit": 15}, "Enumerate authorized workspace tender packs")
        if "compare" in question.lower():
            _add("compare_tenders", {}, "Compare key counts across authorized workspace tenders")
        if intent.primary_intent == "performance_analysis":
            _add("get_provider_usage", {}, "Inspect AI Gateway telemetry")
            _add("list_benchmark_runs", {}, "Inspect synthetic benchmarks")
        return plans, needs_clarification

    all_intents = [intent.primary_intent, *intent.secondary_intents]

    # Ambiguity guard: user asks "Why is this value wrong?" with no specific item selected
    if intent.is_ambiguous_reference and not (
        pctx.selected_requirement_id or pctx.selected_finding_id or pctx.selected_pump_id or pctx.selected_fragment_id
    ):
        needs_clarification = True
        _add("list_pump_validation_findings", {"all_pumps": True}, "Locate candidate findings for clarification")
        _add("compare_revisions", {}, "Check recent value changes for clarification")
        return plans, needs_clarification

    for it in all_intents:
        if it == "exact_factual":
            _add("calculate_total_quantity", {}, "Exact deterministic quantity reconciliation")
            _add("list_requested_pumps", {"include_non_supply": True}, "Consolidated requested vs non-supply assets")
        elif it == "technical_comparison":
            _add("compare_pumps", {}, "Side-by-side pump duty and normalized spec comparison")
            _add("compare_operating_points", {}, "Operating point calculation comparison")
        elif it == "engineering_calculation":
            if "counterfactual" in question.lower() or "what if" in question.lower():
                _add("simulate_counterfactual", {}, "Run hypothetical boundary simulation")
            if pctx.selected_finding_id:
                _add("explain_engineering_finding", {"finding_id": pctx.selected_finding_id}, "Inspect selected finding")
            _add("validate_motor_requirement", {"pump_id": pctx.selected_pump_id}, "Deterministic hydraulic/shaft/motor adequacy check")
            _add("run_supported_constraint_check", {}, "Full deterministic physics + Z3 findings report")
        elif it == "amendment_investigation":
            if pctx.selected_requirement_id:
                _add("explain_effective_requirement", {"requirement_id": pctx.selected_requirement_id}, "Inspect selected requirement history")
            _add("compare_revisions", {"revision_num": context.requested_revision_num}, "Compare baseline vs effective revisions")
            _add("list_superseded_requirements", {}, "Check superseded specs")
        elif it == "commercial_condition":
            _add("list_critical_conditions", {}, "Mandatory and critical bidding obligations")
            _add("get_submission_deadlines", {}, "Submission and bid validity deadlines")
            _add("get_required_documents", {}, "Submission document checklist")
        elif it == "eligibility_evaluation":
            _add("evaluate_eligibility", {}, "Three-valued Kleene eligibility evaluation")
            _add("list_critical_conditions", {}, "Eligibility thresholds and OR branches")
        elif it == "missing_information_investigation":
            _add("get_conservation_ledger", {}, "Zero-Loss conservation ledger & coverage")
            _add("list_residual_fragments", {"only_uncovered": True}, "Uncovered/residual text spans")
            if "investigat" in question.lower() or "missing" in question.lower():
                _add("investigate_missing_requirement", {"query": question}, "Read-only Zero-Loss residual scan")
            _add("list_recovered_requirements", {}, "Zero-Loss recovered requirements")
            _add("list_unsupported_claims", {}, "Rejected unsupported claims")
        elif it == "source_evidence_request":
            if pctx.selected_requirement_id:
                _add("get_requirement_evidence", {"requirement_id": pctx.selected_requirement_id}, "Selected requirement source evidence")
            elif pctx.selected_pump_id:
                _add("get_pump_source_evidence", {"pump_id": pctx.selected_pump_id}, "Selected pump source evidence")
            else:
                _add("search_document_content", {"query": question, "limit": 8}, "Search FTS5 indexed clauses")
        elif it == "performance_analysis":
            _add("get_processing_metrics", {}, "HyperCore run metrics")
            _add("get_stage_runtime", {}, "Stage runtime ranking")
            _add("get_cache_statistics", {}, "Cache hit/miss statistics")
            _add("get_provider_usage", {}, "AI Gateway usage & fallback telemetry")
            if pctx.page_type == "benchmarks" or "benchmark" in question.lower():
                _add("list_benchmark_runs", {}, "Synthetic benchmark profile comparisons")
        elif it == "dashboard_explanation":
            _add("get_tender_overview", {}, "Overview KPI metrics & methodology")
            if pctx.page_type == "pump_detail" and pctx.selected_pump_id:
                _add("get_pump_details", {"pump_id": pctx.selected_pump_id}, "Selected pump detail")
        elif it == "export_request":
            if "excel" in question.lower() or "xlsx" in question.lower():
                _add("prepare_filtered_excel_export", {}, "Prepare Excel export action")
            elif "clarification" in question.lower():
                _add("prepare_clarification_report", {}, "Prepare clarification report")
            elif "checklist" in question.lower():
                _add("prepare_compliance_checklist", {}, "Prepare compliance checklist")
            else:
                _add("prepare_filtered_json_export", {}, "Prepare JSON v2 export preview")
        elif it == "navigation_request":
            if pctx.selected_pump_id:
                _add("open_pump_details", {"pump_id": pctx.selected_pump_id}, "Jump to pump datasheet")
            elif "evidence" in question.lower():
                _add("open_evidence", {}, "Jump to Evidence Explorer")
            elif "engineering" in question.lower():
                _add("open_engineering_finding", {}, "Jump to Engineering Lab")
            elif "revision" in question.lower():
                _add("open_revision", {}, "Jump to Time Machine")
            else:
                _add("open_zero_loss_fragment", {}, "Jump to Zero-Loss Auditor")
        else:  # document_question / general
            keywords = re.sub(r"[^a-zA-Z0-9\s/-]", " ", question).strip()
            _add("search_document_content", {"query": keywords or question, "limit": 8}, "Search document content")
            if pctx.selected_pump_id:
                _add("get_pump_details", {"pump_id": pctx.selected_pump_id}, "Selected pump specifications")

    if not plans:
        _add("get_tender_overview", {}, "Default active tender context check")
    return plans[:max_tools], needs_clarification
