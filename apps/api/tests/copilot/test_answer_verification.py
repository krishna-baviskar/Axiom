"""Phase 19 Evaluation 9: Two-Stage AnswerPlan Builder & Strict Post-Verification."""

from __future__ import annotations

from pathlib import Path

from axiom.copilot.answer_verifier import build_verified_answer_plan, verify_copilot_answer
from axiom.copilot.intent_router import classify_question_intent
from axiom.copilot.models import (
    ConversationFocusState,
    CopilotAnswerEnvelope,
    CopilotCitation,
    CopilotToolResult,
    CopilotUIAction,
    PageContext,
    SemanticContextEnvelope,
)
from tests.copilot.conftest import seed_structured_multi_pump_tender


def test_verifier_catches_contradicted_winner_hallucinated_numbers_and_unsafe_routes(tmp_path: Path) -> None:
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

        rank_tr = CopilotToolResult(
            tool_name="rank_pumps_by_parameter",
            family="pump",
            summary="Highest head: P-103 (140 m)",
            data={
                "parameter": "head",
                "direction": "highest",
                "ranked_pumps": [
                    {"entity_id": env["pump_ids"]["P-103"], "primary_tag": "P-103", "sort_value": 140.0, "display_value": "140 m", "value_source": "extracted_fact"},
                    {"entity_id": env["pump_ids"]["P-106"], "primary_tag": "P-106", "sort_value": 85.0, "display_value": "85 m", "value_source": "extracted_fact"},
                ],
                "winner": {"primary_tag": "P-103", "display_value": "140 m"},
            },
        )
        plan = build_verified_answer_plan(intent=intent, context=ctx, tool_results=[rank_tr])
        assert plan.ordered_rankings[0]["primary_tag"] == "P-103"

        # Simulate faulty LLM claiming wrong winner P-999, fabricated number 9999, leaked key, and external phishing route
        bad_env = CopilotAnswerEnvelope(
            answer_text="P-999 has highest head at 9999 m. key=sk-secretvalue1234567890",
            verification_status="verified_grounded",
            actions=[
                CopilotUIAction(action_id="a1", label="Phish", action_type="navigate", target_route="https://evil.test/x"),
                CopilotUIAction(action_id="a2", label="Valid", action_type="navigate", target_route="/tenders/tp-p19/pumps"),
            ],
        )
        verified = verify_copilot_answer(
            db,
            envelope=bad_env,
            citations=[CopilotCitation(original_filename="pump_spec_rev0.pdf", page_number=2, excerpt="Head 140 m")],
            tool_results=[rank_tr],
            context=ctx,
            answer_plan=plan,
            intent=intent,
        )
        assert "P-103" in verified.answer_text
        assert "sk-secretvalue" not in verified.answer_text
        assert "[REDACTED_SECRET]" in verified.answer_text
        assert verified.verification_status == "partially_verified"
        assert len(verified.actions) == 1
        assert verified.actions[0].target_route == "/tenders/tp-p19/pumps"
    finally:
        db.close()
        env["engine"].dispose()
