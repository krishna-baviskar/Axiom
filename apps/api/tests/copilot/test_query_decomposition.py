"""Phase 19 Evaluation 6: Compound Multi-Part Query Decomposition."""

from __future__ import annotations

from pathlib import Path

from axiom.copilot.intent_router import classify_question_intent
from axiom.copilot.models import ConversationFocusState, PageContext, SemanticContextEnvelope
from axiom.copilot.query_planner import build_query_plan
from tests.copilot.conftest import seed_structured_multi_pump_tender


def test_compound_query_decomposes_into_ordered_subqueries(tmp_path: Path) -> None:
    env = seed_structured_multi_pump_tender(tmp_path)
    try:
        db = env["db"]
        ctx = SemanticContextEnvelope(
            workspace_id=env["workspace_id"],
            workspace_name="WS",
            tender_id=env["tender_id"],
            current_revision_num=2,
            page_context=PageContext(page_type="pumps", tender_id=env["tender_id"], workspace_id=env["workspace_id"]),
        )
        focus = ConversationFocusState(last_tender_id=env["tender_id"])

        q = "Which pump needs the most power, why, and where is that information mentioned?"
        it = classify_question_intent(q, context=ctx, focus_state=focus, db=db)
        assert it.primary_intent == "extremum_ranking"
        assert "provenance_citations" in it.sub_intents
        assert it.structured is not None
        assert it.structured.requires_calculation is True

        plan = build_query_plan(q, intent=it, context=ctx, scope_mode="current_tender", focus_state=focus)
        tool_names = [s.tool_name for s in plan.steps]
        assert "list_requested_pumps" in tool_names
        assert "rank_pumps_by_parameter" in tool_names
        assert "list_pump_validation_findings" in tool_names
        assert "search_document_content" in tool_names

        # Check engineering + compare compound query
        q2 = "Compare P-101 and P-102, check whether P-101 motor is sufficient, and cite where mentioned"
        it2 = classify_question_intent(q2, context=ctx, focus_state=focus, db=db)
        plan2 = build_query_plan(q2, intent=it2, context=ctx, scope_mode="current_tender", focus_state=focus)
        names2 = [c.tool_name for c in plan2.calls]
        assert "compare_pumps" in names2
        assert "validate_motor_requirement" in names2
        assert "search_document_content" in names2
    finally:
        db.close()
        env["engine"].dispose()
