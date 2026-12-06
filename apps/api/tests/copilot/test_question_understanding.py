"""Phase 19 Evaluation 1: Natural-language Question Understanding, Typo/Abbreviation & Unseen Entity Resilience."""

from __future__ import annotations

from pathlib import Path

from axiom.copilot.models import ConversationFocusState, PageContext, SemanticContextEnvelope
from axiom.copilot.question_understanding import normalize_user_question, understand_question
from tests.copilot.conftest import seed_structured_multi_pump_tender


def test_question_understanding_handles_informal_typos_and_abbreviations(tmp_path: Path) -> None:
    env = seed_structured_multi_pump_tender(tmp_path)
    try:
        db = env["db"]
        ctx = SemanticContextEnvelope(
            workspace_id=env["workspace_id"],
            workspace_name="WS",
            tender_id=env["tender_id"],
            tender_title="Refinery Package",
            current_revision_num=2,
            page_context=PageContext(page_type="pumps", tender_id=env["tender_id"], workspace_id=env["workspace_id"]),
        )
        focus = ConversationFocusState(last_tender_id=env["tender_id"])

        q1 = understand_question("how many pums reqd?", context=ctx, focus_state=focus, db=db)
        assert q1.primary_intent == "pump_quantity"
        assert "quantity" in q1.requested_parameters or q1.user_objective == "pump_quantity"

        q2 = understand_question("which hv highst TDH?", context=ctx, focus_state=focus, db=db)
        assert q2.primary_intent == "extremum_ranking"
        assert q2.comparison_condition["parameter"] == "head"
        assert q2.comparison_condition["extremum"] == "highest"

        q3 = understand_question("which documnts needed for bid?", context=ctx, focus_state=focus, db=db)
        assert q3.primary_intent == "mandatory_documents"

        q4 = understand_question("wht is missng?", context=ctx, focus_state=focus, db=db)
        assert q4.primary_intent == "zero_loss_gaps"

        q5 = understand_question("give only important conditions", context=ctx, focus_state=focus, db=db)
        assert q5.primary_intent == "important_conditions"
        assert q5.filters.get("only_important") is True

        q6 = understand_question("Which conditions can reject the bid?", context=ctx, focus_state=focus, db=db)
        assert q6.primary_intent == "important_conditions"

        q7 = understand_question("explain it simply", context=ctx, focus_state=focus, db=db)
        assert q7.expected_answer_format == "summary"

        norm = normalize_user_question("compair highst TDH & kW motr")
        assert "head" in norm and "power" in norm and "compare" in norm
    finally:
        db.close()
        env["engine"].dispose()


def test_paraphrases_and_arbitrary_unseen_tags(tmp_path: Path) -> None:
    env = seed_structured_multi_pump_tender(tmp_path)
    try:
        db = env["db"]
        ctx = SemanticContextEnvelope(
            workspace_id=env["workspace_id"],
            workspace_name="WS",
            tender_id=env["tender_id"],
            current_revision_num=2,
            page_context=PageContext(page_type="dashboard", tender_id=env["tender_id"], workspace_id=env["workspace_id"]),
        )
        focus = ConversationFocusState(last_tender_id=env["tender_id"])

        for phrase in [
            "How many requested pumps are there?",
            "Total number of new supply pump units needed?",
            "count of pumps to be supplied",
        ]:
            parsed = understand_question(phrase, context=ctx, focus_state=focus, db=db)
            assert parsed.primary_intent == "pump_quantity"

        unseen = understand_question("What is the head of ZETA-990X?", context=ctx, focus_state=focus, db=db)
        assert "ZETA-990X" in unseen.referenced_entities
        assert "head" in unseen.requested_parameters
        assert unseen.primary_intent == "pump_query"
    finally:
        db.close()
        env["engine"].dispose()
