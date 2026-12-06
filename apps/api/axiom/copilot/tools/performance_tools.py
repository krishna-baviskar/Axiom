"""HyperCore execution performance, stage runtime, cache & AI Gateway telemetry tools."""

from __future__ import annotations

from typing import Any

from sqlalchemy import desc, select

from axiom.api.routes.tenders import get_hypercore_metrics
from axiom.copilot.models import CopilotToolResult, CopilotToolSpec, CopilotUIAction
from axiom.copilot.tool_registry import CopilotToolRegistry, CopilotToolRuntime
from axiom.persistence.models import AIUsageRecord, ProcessingJob


def _tool_get_processing_status(runtime: CopilotToolRuntime, _args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="get_processing_status", family="performance", success=False, summary="No tender selected.", error="missing_tender_id")
    job = runtime.db.scalar(
        select(ProcessingJob)
        .where(ProcessingJob.tender_pack_id == runtime.tender_id)
        .order_by(desc(ProcessingJob.created_at))
    )
    if job is None:
        return CopilotToolResult(tool_name="get_processing_status", family="performance", summary="No processing jobs have run yet.", data={"job": None}, fact_kind="extracted_fact", record_count=0)
    return CopilotToolResult(
        tool_name="get_processing_status",
        family="performance",
        summary=f"Latest job status={job.status}, stage={job.current_stage}, progress={round(job.progress_pct, 1)}%, profile={job.profile}.",
        data={
            "job_id": job.id,
            "status": job.status,
            "current_stage": job.current_stage,
            "progress_pct": job.progress_pct,
            "profile": job.profile,
            "trigger_type": job.trigger_type,
        },
        fact_kind="extracted_fact",
        record_count=1,
    )


def _tool_get_processing_metrics(runtime: CopilotToolRuntime, _args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="get_processing_metrics", family="performance", success=False, summary="No tender selected.", error="missing_tender_id")
    m = get_hypercore_metrics(runtime.tender_id, settings=runtime.settings, db=runtime.db)
    lm = dict(m.latest_run_metrics or {})
    return CopilotToolResult(
        tool_name="get_processing_metrics",
        family="performance",
        summary=(
            f"HyperCore ({m.profile_name}): latency={lm.get('total_runtime_ms', 0)} ms, "
            f"AI requests={lm.get('provider_request_count', 0)}, cache hits={lm.get('cache_hits', 0)}."
        ),
        data=m.model_dump(mode="json"),
        fact_kind="derived_calculation",
        record_count=1,
        actions=[
            CopilotUIAction(
                action_id="open-hypercore-perf",
                label="Open HyperCore Performance",
                action_type="navigate",
                target_route=f"/tenders/{runtime.tender_id}/performance",
            )
        ],
    )


def _tool_get_stage_runtime(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    res = _tool_get_processing_metrics(runtime, args)
    if not res.success:
        return res
    lm = res.data.get("latest_run_metrics", {})
    stages = lm.get("stage_latencies_ms") or {}
    sorted_stages = sorted(stages.items(), key=lambda kv: float(kv[1]), reverse=True)
    return CopilotToolResult(
        tool_name="get_stage_runtime",
        family="performance",
        summary=(
            f"Slowest stage: {sorted_stages[0][0]} ({round(float(sorted_stages[0][1]), 1)} ms)"
            if sorted_stages
            else "No per-stage timing breakdown recorded yet."
        ),
        data={"stage_latencies_ms": stages, "ranked_stages": [{"stage": k, "ms": v} for k, v in sorted_stages]},
        fact_kind="derived_calculation",
        record_count=len(stages),
    )


def _tool_get_cache_statistics(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    res = _tool_get_processing_metrics(runtime, args)
    if not res.success:
        return res
    lm = res.data.get("latest_run_metrics", {})
    return CopilotToolResult(
        tool_name="get_cache_statistics",
        family="performance",
        summary=f"Run cache hits={lm.get('cache_hits', 0)}, misses={lm.get('cache_misses', 0)}, reused docs={lm.get('reused_documents_count', 0)}.",
        data={
            "cache_hits": lm.get("cache_hits", 0),
            "cache_misses": lm.get("cache_misses", 0),
            "reused_documents_count": lm.get("reused_documents_count", 0),
            "cache_stats": res.data.get("cache_stats", {}),
        },
        fact_kind="derived_calculation",
        record_count=1,
    )


def _tool_get_provider_usage(runtime: CopilotToolRuntime, _args: dict[str, Any]) -> CopilotToolResult:
    stmt = select(AIUsageRecord).where(AIUsageRecord.workspace_id == runtime.workspace_id)
    if runtime.tender_id:
        stmt = stmt.where((AIUsageRecord.tender_pack_id == runtime.tender_id) | (AIUsageRecord.tender_pack_id.is_(None)))
    rows = list(runtime.db.scalars(stmt.order_by(desc(AIUsageRecord.created_at)).limit(50)).all())
    total_tokens = sum(int(r.total_tokens or 0) for r in rows)
    total_cost = sum(float(r.actual_cost_usd or r.estimated_cost_usd or 0.0) for r in rows)
    return CopilotToolResult(
        tool_name="get_provider_usage",
        family="performance",
        summary=f"Recorded {len(rows)} AI Gateway call(s), total_tokens={total_tokens}, est_cost=${total_cost:.4f}.",
        data={
            "requests": len(rows),
            "total_tokens": total_tokens,
            "total_cost_usd": round(total_cost, 6),
            "recent_calls": [
                {
                    "task_type": r.task_type,
                    "provider_id": r.provider_id,
                    "model_id": r.model_id,
                    "status": r.validation_status,
                    "cache_hit": r.cache_hit,
                    "fallback_from": r.fallback_from_provider,
                    "tokens": r.total_tokens,
                }
                for r in rows[:15]
            ],
        },
        fact_kind="extracted_fact",
        record_count=len(rows),
        actions=[
            CopilotUIAction(
                action_id="open-ai-usage",
                label="Open AI Usage Telemetry",
                action_type="navigate",
                target_route="/hypercore/ai-usage",
            )
        ],
    )


def _tool_get_fallback_history(runtime: CopilotToolRuntime, _args: dict[str, Any]) -> CopilotToolResult:
    rows = list(
        runtime.db.scalars(
            select(AIUsageRecord)
            .where(
                AIUsageRecord.workspace_id == runtime.workspace_id,
                AIUsageRecord.fallback_from_provider.is_not(None),
            )
            .order_by(desc(AIUsageRecord.created_at))
            .limit(25)
        ).all()
    )
    return CopilotToolResult(
        tool_name="get_fallback_history",
        family="performance",
        summary=f"Found {len(rows)} AI Gateway fallback event(s) in workspace.",
        data={
            "fallbacks": [
                {
                    "task_type": r.task_type,
                    "from_provider": r.fallback_from_provider,
                    "to_provider": r.provider_id,
                    "model_id": r.model_id,
                    "status": r.validation_status,
                }
                for r in rows
            ]
        },
        fact_kind="extracted_fact",
        record_count=len(rows),
    )


def _tool_explain_processing_bottleneck(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    return _tool_get_stage_runtime(runtime, args)


def register_performance_tools(registry: CopilotToolRegistry) -> None:
    empty_obj = {"type": "object", "properties": {}}
    specs = [
        ("get_processing_status", "Fetch status, progress, and current stage of the latest processing job.", empty_obj, _tool_get_processing_status),
        ("get_processing_metrics", "Retrieve HyperCore execution metrics, latency, resource, and provider stats.", empty_obj, _tool_get_processing_metrics),
        ("get_stage_runtime", "Rank pipeline stages by execution time to pinpoint bottlenecks.", empty_obj, _tool_get_stage_runtime),
        ("get_cache_statistics", "Inspect HyperCore cache hits, misses, and reused document count.", empty_obj, _tool_get_cache_statistics),
        ("get_provider_usage", "Summarize AI Gateway requests, tokens, costs, and active models.", empty_obj, _tool_get_provider_usage),
        ("get_fallback_history", "Inspect recorded provider fallback transitions.", empty_obj, _tool_get_fallback_history),
        ("explain_processing_bottleneck", "Identify which execution stage consumed the largest share of runtime.", empty_obj, _tool_explain_processing_bottleneck),
    ]
    for name, desc, schema, fn in specs:
        registry.register(
            CopilotToolSpec(
                name=name,
                family="performance",
                description=desc,
                input_schema=schema,
                output_schema=empty_obj,
                required_permissions=["viewer"],
                access_mode="read_only",
                estimated_cost="low_db",
            ),
            fn,
        )
