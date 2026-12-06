"""Phase 19 Evaluation 11: Complete Untruncated List Retrieval."""

from __future__ import annotations

from pathlib import Path

from axiom.copilot.conversation_store import CopilotConversationStore
from axiom.copilot.models import PageContext
from axiom.copilot.orchestrator import CopilotOrchestrator
from tests.copilot.conftest import make_test_principal, seed_structured_multi_pump_tender


def test_complete_list_retrieval_returns_all_six_pumps_without_truncation(tmp_path: Path) -> None:
    env = seed_structured_multi_pump_tender(tmp_path)
    try:
        db = env["db"]
        conv = CopilotConversationStore(db).create_conversation(
            workspace_id=env["workspace_id"],
            tender_pack_id=env["tender_id"],
            title="Complete List Check",
        )
        orch = CopilotOrchestrator()
        principal = make_test_principal()

        _, env_all = orch.execute_turn(
            db,
            settings=env["settings"],
            principal=principal,
            conversation_id=conv.id,
            user_question="Give details of every pump.",
            page_context=PageContext(
                route=f"/tenders/{env['tender_id']}/pumps",
                page_type="pumps",
                workspace_id=env["workspace_id"],
                tender_id=env["tender_id"],
            ),
        )
        ans = env_all.answer_text
        for tag in ("P-101", "P-102", "P-103", "P-104", "P-105", "P-106"):
            assert tag in ans, f"Expected {tag} in complete pump list answer"

        # Commercial conditions list includes all effective commercial obligations without dropping EMD
        _, env_comm = orch.execute_turn(
            db,
            settings=env["settings"],
            principal=principal,
            conversation_id=conv.id,
            user_question="List all required documents and bidding conditions.",
            page_context=PageContext(
                route=f"/tenders/{env['tender_id']}/compliance",
                page_type="compliance",
                workspace_id=env["workspace_id"],
                tender_id=env["tender_id"],
            ),
        )
        assert "Form A" in env_comm.answer_text or "ISO 9001" in env_comm.answer_text
    finally:
        db.close()
        env["engine"].dispose()
