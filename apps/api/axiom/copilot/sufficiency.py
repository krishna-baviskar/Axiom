"""Phase 19 Bounded Information Sufficiency Check Loop."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from axiom.copilot.intent_router import IntentClassification
from axiom.copilot.models import (
    ConversationFocusState,
    CopilotToolResult,
    SemanticContextEnvelope,
    SubQueryStep,
    SufficiencyCheckResult,
)


def evaluate_information_sufficiency(
    db: Session,
    *,
    question: str,
    intent: IntentClassification,
    context: SemanticContextEnvelope,
    focus_state: ConversationFocusState,
    tool_results: list[CopilotToolResult],
    iteration: int = 1,
    max_iterations: int = 3,
) -> SufficiencyCheckResult:
    """Verify retrieved evidence completeness and request bounded follow-up tool steps if gaps remain."""
    _ = db
    if iteration >= max_iterations or not context.tender_id:
        return SufficiencyCheckResult(
            is_sufficient=True,
            iteration=iteration,
            notes=["Reached bounded sufficiency evaluation ceiling or workspace-only scope."],
        )

    st = intent.structured
    primary = st.primary_intent if st else intent.intent
    tags = [t for t in (st.referenced_entities if st else []) if not t.lower().endswith((".pdf", ".xlsx", ".docx", ".txt"))]
    params = list(st.requested_parameters if st else [])
    sel_pump = (st.current_context_used.get("selected_pump_id") if st else None) or focus_state.last_pump_id

    ran_calls: set[tuple[str, str]] = {
        (tr.tool_name, str(sorted((tr.data or {}).keys()))) for tr in tool_results
    }
    ran_names = {tr.tool_name for tr in tool_results}
    total_cits = sum(len(tr.citations) for tr in tool_results)
    missing: list[str] = []
    follow_ups: list[SubQueryStep] = []
    notes: list[str] = []

    def _queue(step_id: str, tool_name: str, args: dict[str, Any], desc: str, purpose: str) -> None:
        if any(s.tool_name == tool_name and s.arguments == args for s in follow_ups):
            return
        if tool_name in ran_names and not args.get("query") and not args.get("pump_id") and not args.get("pump_tag"):
            return
        follow_ups.append(
            SubQueryStep(
                step_id=f"suff_{iteration}_{step_id}",
                description=desc,
                tool_name=tool_name,
                arguments=args,
                purpose=purpose,
            )
        )

    # 1. Target pump lookup failed -> search fragments / aliases + full list
    for tr in tool_results:
        if tr.tool_name == "get_pump_details" and (not tr.success or tr.error == "pump_not_found"):
            missing.append("Target pump entity was not directly matched by ID/tag.")
            q_tag = tags[0] if tags else question[:120]
            _queue("pump_list", "list_requested_pumps", {"include_non_supply": True}, "Load full pump inventory to check aliases or non-supply assets.", "Recover missing entity")
            _queue("pump_frag", "search_document_content", {"query": str(q_tag), "limit": 8}, "Search document fragments for mentioned tag/service name.", "Recover clause text")

    # 2. Extremum ranking -> ensure winning pump details & source citations exist
    if primary == "extremum_ranking":
        rank_res = next((tr for tr in tool_results if tr.tool_name == "rank_pumps_by_parameter"), None)
        if rank_res is None:
            missing.append("Deterministic cross-pump parameter ranking did not run.")
            param = str((st.comparison_condition if st else {}).get("parameter") or (params[0] if params else "power"))
            direction = str((st.comparison_condition if st else {}).get("extremum") or "highest")
            _queue("rank", "rank_pumps_by_parameter", {"parameter": param, "direction": direction}, "Run unit-normalized cross-pump ranking.", "Sufficiency recovery")
        else:
            winner = (rank_res.data or {}).get("winner") or {}
            w_tag = winner.get("primary_tag")
            w_id = winner.get("entity_id")
            if w_id and "get_pump_details" not in ran_names and not rank_res.citations:
                missing.append(f"Winning pump {w_tag or w_id} lacks source document citations.")
                _queue("winner_dtl", "get_pump_details", {"pump_id": w_id, "pump_tag": w_tag}, "Fetch full specs & citations for ranked winner.", "Winner provenance")
                _queue("winner_doc", "search_document_content", {"query": f"{w_tag or ''} {' '.join(params)}".strip(), "limit": 8}, "Search tender text for winning pump values.", "Direct clause citations")

    # 3. Comparison -> ensure complete comparison coverage when fewer than 2 rows or errors
    if primary == "pump_compare":
        cmp_res = next((tr for tr in tool_results if tr.tool_name == "compare_pumps"), None)
        compared = (cmp_res.data or {}).get("compared_pumps", []) if cmp_res else []
        if len(compared) < 2 and "list_requested_pumps" not in ran_names:
            missing.append("Fewer than 2 pumps returned in comparison result.")
            _queue("cmp_list", "list_requested_pumps", {"include_non_supply": True}, "Check all available pump entities in tender.", "Comparison recovery")

    # 4. Mandatory documents -> ensure text submittal clauses were searched if checklist is empty
    if primary == "mandatory_documents":
        req_doc_res = next((tr for tr in tool_results if tr.tool_name == "get_required_documents"), None)
        items = (req_doc_res.data or {}).get("items", []) if req_doc_res else []
        search_res = next((tr for tr in tool_results if tr.tool_name == "search_document_content"), None)
        hits = (search_res.data or {}).get("hits", []) if search_res else []
        if not items and not hits:
            missing.append("No structured checklist items or document hits found yet for required bid submittals.")
            _queue("doc_broad", "list_commercial_conditions", {}, "Inspect all commercial/eligibility requirements for submittal obligations.", "Commercial fallback")
            _queue("doc_orig", "search_original_clause", {"query": "submit certificate form annexure document bid"}, "Search all base & amended text for submittal obligations.", "Broad submittal scan")

    # 5. Value explanation / Revisions diff -> verify amendments + original wording checked
    if primary in {"value_explanation", "revisions_diff"}:
        if "search_original_clause" not in ran_names and "search_document_content" not in ran_names:
            missing.append("Missing clause text supporting original vs effective value.")
            _queue("orig_clause", "search_original_clause", {"query": question[:160]}, "Inspect original & superseded wording around questioned value.", "Revision comparison")
        if "list_amendments" not in ran_names:
            _queue("revs", "list_amendments", {}, "Load tender amendment checkpoints.", "Revision check")

    # 6. Provenance trace -> ensure at least 1 real citation retrieved
    if (primary == "provenance_trace" or (st and "provenance_citations" in st.secondary_intents)) and total_cits == 0:
        missing.append("Zero grounded document citations recovered yet.")
        broad_q = " ".join(
            [t for t in tags]
            + [p for p in params]
            + ([focus_state.last_pump_tag] if focus_state.last_pump_tag else [])
            + ([focus_state.last_requirement_label] if focus_state.last_requirement_label else [])
        ).strip() or question[:140]
        _queue("prov_broad", "search_original_clause", {"query": broad_q}, "Search both effective and superseded clauses for source citation.", "Provenance recovery")
        if sel_pump and "get_pump_source_evidence" not in ran_names:
            _queue("prov_pump", "get_pump_source_evidence", {"pump_id": sel_pump}, "Fetch evidence refs linked to active pump.", "Pump provenance")

    # 7. General search returned 0 hits -> broaden to tender overview + pump inventory + original clauses
    if primary in {"general_search", "tender_overview"} and total_cits == 0:
        search_res = next((tr for tr in tool_results if tr.tool_name == "search_document_content"), None)
        hits = (search_res.data or {}).get("hits", []) if search_res else []
        if not hits and "list_commercial_conditions" not in ran_names:
            missing.append("Full-text search returned 0 hits for user phrasing.")
            _queue("gen_comm", "list_commercial_conditions", {}, "Inspect persisted commercial conditions.", "Commercial fallback")
            _queue("gen_orig", "search_original_clause", {"query": question[:140]}, "Search raw & historical clauses with broader matching.", "Broad text fallback")

    is_sufficient = len(follow_ups) == 0
    if is_sufficient:
        notes.append(f"Sufficiency pass {iteration}: retrieved evidence satisfies query requirements ({total_cits} citation(s)).")
    else:
        notes.append(f"Sufficiency pass {iteration}: queued {len(follow_ups)} targeted follow-up retrieval step(s).")

    return SufficiencyCheckResult(
        is_sufficient=is_sufficient,
        iteration=iteration,
        missing_elements=missing,
        follow_up_steps=follow_ups[:4],
        notes=notes,
    )
