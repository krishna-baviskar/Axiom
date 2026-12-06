"""Phase 19 Evaluation 7: Tool Accuracy, Full Comparison, Motor Tag Lookup & Security Allowlist."""

from __future__ import annotations

from pathlib import Path

from axiom.copilot.models import CopilotToolCallPlan, PageContext, SemanticContextEnvelope
from axiom.copilot.tool_executor import CopilotToolExecutor
from axiom.copilot.tool_registry import CopilotToolRuntime
from axiom.copilot.tools import build_default_tool_registry
from tests.copilot.conftest import make_test_principal, seed_structured_multi_pump_tender


def test_repaired_tools_compare_motor_zero_loss_graph_and_deny_unknown(tmp_path: Path) -> None:
    env = seed_structured_multi_pump_tender(tmp_path)
    try:
        db = env["db"]
        reg = build_default_tool_registry()
        ex = CopilotToolExecutor(reg)
        rt = CopilotToolRuntime(
            db=db,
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

        # 1. compare_pumps no longer crashes with AttributeError and no longer truncates at [:4]!
        cmp_res, _ = ex.execute_plan_step(runtime=rt, step=CopilotToolCallPlan(tool_name="compare_pumps", arguments={"include_all": True}))
        assert cmp_res.success is True
        assert cmp_res.data["total_compared"] == 6

        # 2. validate_motor_requirement supports pump_tag directly
        mot_res, _ = ex.execute_plan_step(runtime=rt, step=CopilotToolCallPlan(tool_name="validate_motor_requirement", arguments={"pump_tag": "P-101"}))
        assert mot_res.success is True
        assert mot_res.data["motor_sufficient"] is False
        assert mot_res.fact_kind == "derived_calculation"

        # 3. simulate_counterfactual is strictly marked hypothetical_scenario
        cf_res, _ = ex.execute_plan_step(
            runtime=rt,
            step=CopilotToolCallPlan(
                tool_name="simulate_counterfactual",
                arguments={"pump_tag": "P-101", "head_m": 55, "motor_power_kw": 55},
            ),
        )
        assert cf_res.success is True
        assert cf_res.fact_kind == "hypothetical_scenario"

        # 4. get_entity_neighbors resolves pump_tag cleanly without requiring UUID node_id
        gr_res, _ = ex.execute_plan_step(runtime=rt, step=CopilotToolCallPlan(tool_name="get_entity_neighbors", arguments={"pump_tag": "P-101"}))
        assert gr_res.success is True
        assert gr_res.record_count >= 1

        # 5. investigate_missing_requirement runs cleanly with non-empty persisted domain bundle
        zl_res, _ = ex.execute_plan_step(runtime=rt, step=CopilotToolCallPlan(tool_name="investigate_missing_requirement", arguments={"query": "NPSHa"}))
        assert zl_res.success is True

        # 6. Unknown/shell tools blocked cleanly by executor allowlist
        bad_res, bad_sum = ex.execute_plan_step(runtime=rt, step=CopilotToolCallPlan(tool_name="run_shell_command", arguments={}))
        assert bad_res.success is False
        assert bad_sum.status == "denied"
    finally:
        db.close()
        env["engine"].dispose()
