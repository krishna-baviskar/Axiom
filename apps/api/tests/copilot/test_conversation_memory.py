"""Phase 19 Evaluation 5: Persistent Focus State, Pronoun Coreference & Ambiguity Disambiguation."""

from __future__ import annotations

from pathlib import Path

from axiom.copilot.conversation_memory import (
    compute_updated_focus_state,
    prepare_conversation_memory,
    resolve_coreferences,
)
from axiom.copilot.models import (
    ConversationFocusState,
    CopilotCitation,
    CopilotToolResult,
    PageContext,
    SemanticContextEnvelope,
)
from axiom.persistence.models import CopilotConversation, CopilotMessage
from tests.copilot.conftest import seed_structured_multi_pump_tender


def test_coreference_resolution_and_ambiguity_detection(tmp_path: Path) -> None:
    env = seed_structured_multi_pump_tender(tmp_path)
    try:
        db = env["db"]
        tid = env["tender_id"]
        ws_id = env["workspace_id"]
        ctx = SemanticContextEnvelope(
            workspace_id=ws_id,
            workspace_name="WS",
            tender_id=tid,
            current_revision_num=2,
            page_context=PageContext(page_type="pumps", tender_id=tid, workspace_id=ws_id),
        )

        # Previous turn discussed P-101 & compared P-101, P-102
        prev_focus = ConversationFocusState(
            last_tender_id=tid,
            last_revision_num=2,
            last_pump_id=env["pump_ids"]["P-101"],
            last_pump_tag="P-101",
            last_requirement_id=env["req_ids"]["p101_head_eff"],
            last_requirement_label="Differential Head: 75 m",
            last_comparison_entities=[env["pump_ids"]["P-101"], env["pump_ids"]["P-102"]],
            last_comparison_tags=["P-101", "P-102"],
            last_cited_sources=[
                {
                    "document_id": env["doc_ids"]["corr"],
                    "original_filename": "corrigendum_01.pdf",
                    "page_number": 1,
                    "excerpt": "Differential Head is revised from 60 m to 75 m",
                }
            ],
            turn_count=2,
        )

        res_it = resolve_coreferences(db, question="What is its motor power?", context=ctx, focus_state=prev_focus)
        assert res_it["target_pump_id"] == env["pump_ids"]["P-101"]
        assert res_it["target_pump_tag"] == "P-101"

        res_pair = resolve_coreferences(db, question="compare these two", context=ctx, focus_state=prev_focus)
        assert set(res_pair["comparison_tags"]) == {"P-101", "P-102"}

        res_src = resolve_coreferences(db, question="Where did you get this information?", context=ctx, focus_state=prev_focus)
        assert "corrigendum_01.pdf" in res_src["resolved_references"]["previous_sources"]

        # Blank focus + ambiguous query must flag ambiguity instead of guessing from 6 pumps
        blank_focus = ConversationFocusState(last_tender_id=tid)
        res_amb = resolve_coreferences(db, question="compare these two", context=ctx, focus_state=blank_focus)
        assert res_amb["ambiguities"]

        # Tender scope change cleanly isolates prior entity state
        conv = CopilotConversation(
            id="conv-1",
            workspace_id=ws_id,
            tender_pack_id="old-tender-id",
            focus_state_json=prev_focus.model_dump(mode="json"),
        )
        mem = prepare_conversation_memory(
            conversation=conv,
            messages=[CopilotMessage(id="m1", conversation_id="conv-1", workspace_id=ws_id, tender_pack_id="old-tender-id", role="assistant", content="Old tender answer", status="completed")],
            current_tender_id=tid,
            current_revision_num=2,
        )
        assert mem.scope_change_warning is not None
        assert mem.focus_state.last_pump_id is None

        # Broad domain shift clears stale single-requirement focus
        updated = compute_updated_focus_state(
            previous=prev_focus,
            context=ctx,
            intent_name="zero_loss_gaps",
            requested_parameters=[],
            tool_results=[CopilotToolResult(tool_name="get_coverage_metrics", family="zero_loss", summary="ok")],
            citations=[CopilotCitation(original_filename="spec.pdf", excerpt="test")],
            resolved_coref={},
        )
        assert updated.last_requirement_id is None
    finally:
        db.close()
        env["engine"].dispose()
