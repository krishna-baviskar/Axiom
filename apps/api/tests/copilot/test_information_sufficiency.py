"""Phase 19 Evaluation 8: Bounded Information Sufficiency Check Loop."""

from __future__ import annotations

from pathlib import Path

from axiom.copilot.intent_router import classify_question_intent
from axiom.copilot.models import (
    ConversationFocusState,
    CopilotToolResult,
    PageContext,
    SemanticContextEnvelope,
)
from axiom.copilot.sufficiency import evaluate_information_sufficiency
from tests.copilot.conftest import seed_structured_multi_pump_tender


def test_sufficiency_loop_recovers_missing_evidence_and_respects_max_bound(tmp_path: Path) -> None:
    env = seed_structured_multi_pump_tender(tmp_path)
    try:
        db = env["db"]
        ctx = SemanticContextEnvelope(
            workspace_id=env["workspace_id"],
            workspace_name="WS",
            tender_id=env["tender_id"],
            current_revision_num=2,
            page_context=PageContext(tender_id=env["tender_id"], workspace_id=env["workspace_id"]),
        )
        focus = ConversationFocusState(last_tender_id=env["tender_id"])
        intent = classify_question_intent("Which pump has highest head?", context=ctx, focus_state=focus, db=db)

        # Case 1: Rank winner exists without citations yet -> requests follow-up provenance steps
        rank_no_cit = CopilotToolResult(
            tool_name="rank_pumps_by_parameter",
            family="pump",
            summary="Highest head: P-103 (140 m)",
            data={"winner": {"entity_id": env["pump_ids"]["P-103"], "primary_tag": "P-103"}},
            citations=[],
        )
        suff1 = evaluate_information_sufficiency(
            db,
            question="Which pump has highest head?",
            intent=intent,
            context=ctx,
            focus_state=focus,
            tool_results=[rank_no_cit],
            iteration=1,
            max_iterations=3,
        )
        assert suff1.is_sufficient is False
        assert any(s.tool_name == "get_pump_details" for s in suff1.follow_up_steps)

        # Case 2: At iteration == max_iterations -> stops cleanly
        suff_max = evaluate_information_sufficiency(
            db,
            question="Which pump has highest head?",
            intent=intent,
            context=ctx,
            focus_state=focus,
            tool_results=[rank_no_cit],
            iteration=3,
            max_iterations=3,
        )
        assert suff_max.is_sufficient is True
        assert suff_max.follow_up_steps == []
    finally:
        db.close()
        env["engine"].dispose()
