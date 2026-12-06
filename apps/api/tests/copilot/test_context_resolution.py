"""Phase 19 Evaluation 2: Workspace, Tender, Page & Selection Context Resolution."""

from __future__ import annotations

from pathlib import Path

from axiom.copilot.context_builder import build_semantic_context
from axiom.copilot.models import PageContext
from axiom.core.errors import AuthorizationError
from axiom.persistence.models import TenderPack, Workspace
from tests.copilot.conftest import make_test_principal, seed_structured_multi_pump_tender


def test_context_resolution_across_workspace_pages_and_invalid_selection_rejection(tmp_path: Path) -> None:
    env = seed_structured_multi_pump_tender(tmp_path)
    try:
        db = env["db"]
        principal = make_test_principal()

        for ptype in ("tender_overview", "pumps", "pump_detail", "compliance", "zero_loss", "revisions", "graph", "performance", "export", "benchmarks", "settings"):
            sem, _ = build_semantic_context(
                db,
                settings=env["settings"],
                principal=principal,
                raw_context=PageContext(
                    route=f"/tenders/{env['tender_id']}/{ptype}",
                    page_type=ptype,  # type: ignore[arg-type]
                    workspace_id=env["workspace_id"],
                    tender_id=env["tender_id"],
                    selected_pump_id=env["pump_ids"]["P-101"],
                ),
            )
            assert sem.workspace_id == env["workspace_id"]
            assert sem.tender_id == env["tender_id"]
            assert sem.current_revision_num == 2

        # Create foreign workspace + tender and confirm forged IDs are blocked / stripped
        other_ws = Workspace(id="ws-other", name="Foreign WS", slug="foreign-ws")
        other_tp = TenderPack(id="tp-other", workspace_id=other_ws.id, title="Secret Tender", status="extracted")
        db.add_all([other_ws, other_tp])
        db.commit()

        sem_forged, notes = build_semantic_context(
            db,
            settings=env["settings"],
            principal=principal,
            raw_context=PageContext(
                route="/tenders/x/pumps",
                page_type="pumps",
                workspace_id=env["workspace_id"],
                tender_id=env["tender_id"],
                selected_pump_id="forged-pump-id-999",
                selected_requirement_id="forged-req-id-999",
            ),
        )
        assert sem_forged.page_context.selected_pump_id is None
        assert sem_forged.page_context.selected_requirement_id is None
        assert any("ignored" in n.lower() or "invalid" in n.lower() for n in notes)
    finally:
        db.close()
        env["engine"].dispose()
