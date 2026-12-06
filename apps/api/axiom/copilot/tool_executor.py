"""Bounded tool executor with permission enforcement, latency accounting & cancellation checks."""

from __future__ import annotations

import threading
import time
from typing import Any

from axiom.copilot.action_policy import can_execute_tool, sanitize_ui_actions
from axiom.copilot.models import (
    CopilotToolCallPlan,
    CopilotToolExecutionSummary,
    CopilotToolResult,
)
from axiom.copilot.tool_registry import CopilotToolRegistry, CopilotToolRuntime


class CopilotToolExecutor:
    """Executes allowlisted Copilot tools safely with cooperative cancellation & cost caps."""

    def __init__(self, registry: CopilotToolRegistry) -> None:
        self._registry = registry

    def execute_plan_step(
        self,
        *,
        runtime: CopilotToolRuntime,
        step: CopilotToolCallPlan,
        cancel_event: threading.Event | None = None,
    ) -> tuple[CopilotToolResult, CopilotToolExecutionSummary]:
        if cancel_event and cancel_event.is_set():
            res = CopilotToolResult(
                tool_name=step.tool_name,
                family="system",
                success=False,
                summary="Cancelled prior to tool execution.",
                error="cancelled",
            )
            return res, CopilotToolExecutionSummary(
                tool_name=step.tool_name,
                family="system",
                status="skipped",
                summary=res.summary,
                error="cancelled",
            )

        if not self._registry.has_tool(step.tool_name):
            res = CopilotToolResult(
                tool_name=step.tool_name,
                family="unknown",
                success=False,
                summary=f"Blocked disallowed or unknown tool '{step.tool_name}'.",
                error="unknown_or_disallowed_tool",
            )
            return res, CopilotToolExecutionSummary(
                tool_name=step.tool_name,
                family="unknown",
                status="denied",
                summary=res.summary,
                error="unknown_or_disallowed_tool",
            )

        reg = self._registry.get(step.tool_name)
        allowed, deny_reason = can_execute_tool(reg.spec, runtime.principal)
        if not allowed:
            res = CopilotToolResult(
                tool_name=step.tool_name,
                family=reg.spec.family,
                success=False,
                summary=deny_reason or "Permission denied.",
                error="permission_denied",
            )
            return res, CopilotToolExecutionSummary(
                tool_name=step.tool_name,
                family=reg.spec.family,
                status="denied",
                summary=res.summary,
                error="permission_denied",
            )

        t0 = time.perf_counter()
        try:
            raw_res = reg.handler(runtime, dict(step.arguments or {}))
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            raw_res.latency_ms = elapsed_ms
            raw_res.actions = sanitize_ui_actions(raw_res.actions)
            summary = CopilotToolExecutionSummary(
                tool_name=raw_res.tool_name,
                family=raw_res.family,
                status="completed" if raw_res.success else "failed",
                summary=raw_res.summary,
                latency_ms=elapsed_ms,
                cache_hit=raw_res.cache_hit,
                record_count=raw_res.record_count,
                error=raw_res.error,
            )
            return raw_res, summary
        except Exception as exc:
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            res = CopilotToolResult(
                tool_name=step.tool_name,
                family=reg.spec.family,
                success=False,
                summary=f"Tool '{step.tool_name}' failed: {type(exc).__name__}",
                error=str(exc),
                latency_ms=elapsed_ms,
            )
            return res, CopilotToolExecutionSummary(
                tool_name=step.tool_name,
                family=reg.spec.family,
                status="failed",
                summary=res.summary,
                latency_ms=elapsed_ms,
                error=str(exc),
            )
