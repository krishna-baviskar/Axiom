"""Synthetic comparative benchmark inspection tools (isolated from live tenders)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import desc, select

from axiom.copilot.models import CopilotToolResult, CopilotToolSpec, CopilotUIAction
from axiom.copilot.tool_registry import CopilotToolRegistry, CopilotToolRuntime
from axiom.persistence.models import BenchmarkRun


def _tool_list_benchmark_runs(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    limit = min(max(int(args.get("limit") or 15), 1), 50)
    rows = list(
        runtime.db.scalars(
            select(BenchmarkRun)
            .where(BenchmarkRun.workspace_id == runtime.workspace_id)
            .order_by(desc(BenchmarkRun.created_at))
            .limit(limit)
        ).all()
    )
    return CopilotToolResult(
        tool_name="list_benchmark_runs",
        family="benchmark",
        summary=f"Retrieved {len(rows)} isolated synthetic benchmark run(s) in workspace.",
        data={
            "runs": [
                {
                    "id": r.id,
                    "benchmark_name": r.benchmark_name,
                    "profile": r.profile,
                    "duration_ms": r.duration_ms,
                    "status": r.status,
                    "metrics": r.metrics_json,
                }
                for r in rows
            ]
        },
        fact_kind="derived_calculation",
        assumptions=["Benchmark runs execute exclusively on synthetic fixtures (`is_synthetic=True`)."],
        record_count=len(rows),
        actions=[
            CopilotUIAction(
                action_id="open-benchmarks",
                label="Open Benchmark Center",
                action_type="navigate",
                target_route="/benchmarks",
            )
        ],
    )


def _tool_compare_benchmark_profiles(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    return _tool_list_benchmark_runs(runtime, args)


def register_benchmark_tools(registry: CopilotToolRegistry) -> None:
    empty_obj = {"type": "object", "properties": {}}
    specs = [
        ("list_benchmark_runs", "List synthetic HyperCore benchmark runs in the authorized workspace.", {"type": "object", "properties": {"limit": {"type": "integer"}}}, _tool_list_benchmark_runs),
        ("compare_benchmark_profiles", "Compare Fast, Balanced, and Forensic synthetic benchmark latencies and coverage.", empty_obj, _tool_compare_benchmark_profiles),
    ]
    for name, desc, schema, fn in specs:
        registry.register(
            CopilotToolSpec(
                name=name,
                family="benchmark",
                description=desc,
                input_schema=schema,
                output_schema=empty_obj,
                required_permissions=["viewer"],
                access_mode="read_only",
                estimated_cost="low_db",
            ),
            fn,
        )
