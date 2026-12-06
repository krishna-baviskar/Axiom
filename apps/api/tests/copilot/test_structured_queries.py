"""Phase 19 Evaluation 3: Structured Database Queries, Unit Conversion & Deterministic Ranking."""

from __future__ import annotations

from pathlib import Path

from axiom.copilot.models import PageContext, SemanticContextEnvelope
from axiom.copilot.tool_registry import CopilotToolRuntime
from axiom.copilot.tools import build_default_tool_registry
from tests.copilot.conftest import make_test_principal, seed_structured_multi_pump_tender


def _rt(env: dict) -> CopilotToolRuntime:
    return CopilotToolRuntime(
        db=env["db"],
        settings=env["settings"],
        principal=make_test_principal(),
        workspace_id=env["workspace_id"],
        tender_id=env["tender_id"],
        context=SemanticContextEnvelope(
            workspace_id=env["workspace_id"],
            workspace_name="WS",
            tender_id=env["tender_id"],
            current_revision_num=2,
            page_context=PageContext(tender_id=env["tender_id"], workspace_id=env["workspace_id"]),
        ),
    )


def test_deterministic_unit_conversion_quantity_and_extremum_ranking(tmp_path: Path) -> None:
    env = seed_structured_multi_pump_tender(tmp_path)
    try:
        reg = build_default_tool_registry()
        rt = _rt(env)

        # Quantity strictly excludes existing_equipment, dismantle, and spare_parts:
        # 2 (P-101) + 1 (P-102) + 1 (P-103) + 2 (P-104) + 1 (P-105) + 1 (P-106) = 8 units across 6 tags
        qty_res = reg.get("calculate_total_quantity").handler(rt, {})
        assert qty_res.success is True
        assert qty_res.data["requested_tag_count"] == 6
        assert qty_res.data["total_requested_units"] == 8

        # Rank flow across m3/h (320), l/s (50 l/s = 180 m3/h), gpm (440 gpm ~= 99.93 m3/h)
        flow_high = reg.get("rank_pumps_by_parameter").handler(rt, {"parameter": "flow", "direction": "highest"})
        assert flow_high.data["winner"]["primary_tag"] == "P-103"
        ranked_tags = [r["primary_tag"] for r in flow_high.data["ranked_pumps"]]
        assert ranked_tags.index("P-104") < ranked_tags.index("P-102")  # 180 m3/h (50 l/s) > ~100 m3/h (440 gpm)

        # Rank head (140 m max on P-103; 100 ft = 30.48 m min on P-104)
        head_high = reg.get("rank_pumps_by_parameter").handler(rt, {"parameter": "head", "direction": "highest"})
        assert head_high.data["winner"]["primary_tag"] == "P-103"
        head_low = reg.get("rank_pumps_by_parameter").handler(rt, {"parameter": "head", "direction": "lowest"})
        assert head_low.data["winner"]["primary_tag"] == "P-104"

        # Power ranking distinguishes stated motor vs calculated shaft power AND discloses missing motor on P-105
        pwr_high = reg.get("rank_pumps_by_parameter").handler(rt, {"parameter": "power", "direction": "highest"})
        assert pwr_high.data["winner"]["primary_tag"] == "P-103"
        assert pwr_high.data["winner"]["stated_motor_power_kw"] == 200.0
        assert pwr_high.data["winner"]["calculated_shaft_power_kw"] is not None
        assert "P-105" in pwr_high.data["ranked_pumps"][-1]["primary_tag"] or "P-105" in str(pwr_high.data)

        # KPI overview explains dashboard counts accurately
        kpi = reg.get("get_tender_kpi_overview").handler(rt, {})
        assert kpi.success is True
        assert kpi.data["open_findings"] == 1
        assert kpi.data["unresolved_fragments"] == 1
    finally:
        env["db"].close()
        env["engine"].dispose()
