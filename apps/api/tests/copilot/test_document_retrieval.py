"""Phase 19 Evaluation 4: Hybrid Document Retrieval, Synonyms, Table Context & Superseded Awareness."""

from __future__ import annotations

from pathlib import Path

from axiom.copilot.retrieval import hybrid_search_tender, invalidate_retrieval_cache
from tests.copilot.conftest import seed_structured_multi_pump_tender


def test_hybrid_retrieval_synonyms_table_context_superseded_and_graph(tmp_path: Path) -> None:
    env = seed_structured_multi_pump_tender(tmp_path)
    try:
        db = env["db"]
        tid = env["tender_id"]
        invalidate_retrieval_cache(tid)

        # Synonym expansion: TDH -> Differential Head; returns effective Corrigendum head (75 m), suppressing superseded 60 m
        hits_eff, cits_eff = hybrid_search_tender(
            db,
            tender_id=tid,
            query="TDH pipeline extension",
            limit=8,
            include_superseded=False,
        )
        assert hits_eff
        assert any("75 m" in (h.excerpt + h.surrounding_context) for h in hits_eff)
        assert all(h.effective_status == "effective" for h in hits_eff)
        assert cits_eff

        # When include_superseded=True, original rev0 fragment with 60 m is also recoverable
        hits_hist, _ = hybrid_search_tender(
            db,
            tender_id=tid,
            query="P-101 Differential Head 60 m",
            limit=8,
            include_superseded=True,
        )
        assert any("60 m" in (h.excerpt + h.surrounding_context) for h in hits_hist)

        # Spreadsheet table fragment preserves sheet_name and cell_range
        hits_tbl, _ = hybrid_search_tender(
            db,
            tender_id=tid,
            query="440 gpm Booster",
            limit=6,
        )
        assert any(h.sheet_name == "Schedule" and h.cell_range == "B3" for h in hits_tbl)

        # Repeated search hits cached index cleanly
        hits_cached, _ = hybrid_search_tender(db, tender_id=tid, query="Form A ISO 9001 submittal", limit=6)
        assert any("Form A" in h.excerpt for h in hits_cached)
    finally:
        db.close()
        env["engine"].dispose()
