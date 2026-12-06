"""Real-time & persisted usage, latency, cache hit, cost, and execution trace tracking."""

from __future__ import annotations

import threading
import uuid
from collections import deque
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from axiom.persistence.models import AIUsageRecord
from axiom.providers.contracts import ExecutionTraceEntry, GenerationResult, PricingStatus


class AIUsageTracker:
    """Thread-safe in-memory ring + SQLite persistence for genuine measured AI Gateway metrics."""

    def __init__(self, *, max_recent_entries: int = 500) -> None:
        self._lock = threading.Lock()
        self._recent: deque[ExecutionTraceEntry] = deque(maxlen=max_recent_entries)
        self._tender_totals: dict[str, dict[str, Any]] = {}
        self._active_task_by_tender: dict[str, dict[str, Any]] = {}

    def mark_active_call(
        self,
        *,
        tender_id: str | None,
        provider_id: str,
        model_id: str,
        task_type: str,
    ) -> None:
        if not tender_id:
            return
        with self._lock:
            self._active_task_by_tender[tender_id] = {
                "active_provider": provider_id,
                "active_model": model_id,
                "current_ai_task": task_type,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }

    def clear_active_call(self, tender_id: str | None) -> None:
        if not tender_id:
            return
        with self._lock:
            cur = self._active_task_by_tender.get(tender_id)
            if cur:
                cur["current_ai_task"] = "idle"
                cur["updated_at"] = datetime.now(timezone.utc).isoformat()

    def record_result(
        self,
        *,
        workspace_id: str,
        tender_id: str | None,
        processing_job_id: str | None,
        task_type: str,
        result: GenerationResult,
        db: Session | None = None,
    ) -> ExecutionTraceEntry:
        status_str = "succeeded"
        if result.validation_status in {"invalid_json", "invalid_schema"}:
            status_str = "rejected_invalid_json"
        elif result.validation_status == "blocked_privacy":
            status_str = "blocked_privacy"
        elif result.validation_status == "blocked_budget":
            status_str = "blocked_budget"
        elif result.error_code == "rate_limit":
            status_str = "rate_limited"
        elif result.validation_status in {"error", "unresolved"}:
            status_str = "failed"
        elif result.fallback_from_provider:
            status_str = "fallback"

        trace_id = f"aitr_{uuid.uuid4().hex[:14]}"
        now_iso = datetime.now(timezone.utc).isoformat()
        entry = ExecutionTraceEntry(
            trace_id=trace_id,
            workspace_id=workspace_id,
            tender_pack_id=tender_id,
            processing_job_id=processing_job_id,
            task_type=task_type,
            provider_id=result.provider,
            model_id=result.model,
            protocol=result.protocol,
            status=status_str,
            validation_status=result.validation_status,
            latency_ms=round(result.latency_ms, 2),
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            total_tokens=result.total_tokens,
            estimated_cost_usd=result.estimated_cost,
            actual_cost_usd=result.actual_cost,
            pricing_status=result.pricing_status,
            cache_hit=result.cache_hit,
            fallback_from_provider=result.fallback_from_provider,
            retry_count=result.retry_count,
            error_code=result.error_code,
            created_at=now_iso,
        )
        with self._lock:
            self._recent.appendleft(entry)
            if tender_id:
                agg = self._tender_totals.setdefault(
                    tender_id,
                    {
                        "active_provider": result.provider,
                        "active_model": result.model,
                        "current_ai_task": task_type,
                        "provider_request_count": 0,
                        "total_latency_ms": 0.0,
                        "input_tokens": 0,
                        "output_tokens": 0,
                        "total_tokens": 0,
                        "estimated_cost_usd": 0.0,
                        "actual_cost_usd": 0.0,
                        "unknown_cost_calls": 0,
                        "cache_hits": 0,
                        "cache_misses": 0,
                        "fallback_events": 0,
                        "retry_events": 0,
                        "rate_limit_events": 0,
                        "structured_response_failures": 0,
                    },
                )
                agg["active_provider"] = result.provider
                agg["active_model"] = result.model
                agg["provider_request_count"] += 1
                agg["total_latency_ms"] += float(result.latency_ms or 0.0)
                agg["input_tokens"] += int(result.input_tokens or 0)
                agg["output_tokens"] += int(result.output_tokens or 0)
                agg["total_tokens"] += int(result.total_tokens or 0)
                if result.estimated_cost is not None:
                    agg["estimated_cost_usd"] = round(agg["estimated_cost_usd"] + result.estimated_cost, 6)
                if result.actual_cost is not None:
                    agg["actual_cost_usd"] = round(agg["actual_cost_usd"] + result.actual_cost, 6)
                if result.pricing_status == "unknown":
                    agg["unknown_cost_calls"] += 1
                if result.cache_hit:
                    agg["cache_hits"] += 1
                else:
                    agg["cache_misses"] += 1
                if result.fallback_from_provider:
                    agg["fallback_events"] += 1
                agg["retry_events"] += int(result.retry_count or 0)
                if result.error_code == "rate_limit":
                    agg["rate_limit_events"] += 1
                if result.validation_status in {"invalid_json", "invalid_schema"}:
                    agg["structured_response_failures"] += 1

        if db is not None:
            row = AIUsageRecord(
                id=trace_id,
                workspace_id=workspace_id,
                tender_pack_id=tender_id,
                processing_job_id=processing_job_id,
                task_type=task_type,
                provider_id=result.provider,
                model_id=result.model,
                protocol=result.protocol,
                request_id=result.request_id,
                latency_ms=round(result.latency_ms, 2),
                input_tokens=result.input_tokens,
                output_tokens=result.output_tokens,
                total_tokens=result.total_tokens,
                estimated_cost_usd=result.estimated_cost,
                actual_cost_usd=result.actual_cost,
                pricing_status=result.pricing_status,
                status=status_str,
                validation_status=result.validation_status,
                cache_hit=result.cache_hit,
                fallback_from_provider=result.fallback_from_provider,
                retry_count=result.retry_count,
                error_code=result.error_code,
            )
            db.add(row)
            db.flush()

        return entry

    def get_tender_snapshot(self, tender_id: str) -> dict[str, Any]:
        with self._lock:
            agg = dict(self._tender_totals.get(tender_id) or {})
            active = dict(self._active_task_by_tender.get(tender_id) or {})
        req_count = int(agg.get("provider_request_count", 0))
        hits = int(agg.get("cache_hits", 0))
        misses = int(agg.get("cache_misses", 0))
        avg_latency = round(agg["total_latency_ms"] / req_count, 2) if req_count > 0 else 0.0
        cache_rate = round(hits / (hits + misses), 4) if (hits + misses) > 0 else None
        return {
            "active_provider": active.get("active_provider") or agg.get("active_provider"),
            "active_model": active.get("active_model") or agg.get("active_model"),
            "current_ai_task": active.get("current_ai_task") or "idle",
            "provider_request_count": req_count,
            "avg_response_latency_ms": avg_latency,
            "input_tokens": int(agg.get("input_tokens", 0)),
            "output_tokens": int(agg.get("output_tokens", 0)),
            "total_tokens": int(agg.get("total_tokens", 0)),
            "estimated_cost_usd": agg.get("estimated_cost_usd"),
            "actual_cost_usd": agg.get("actual_cost_usd"),
            "unknown_cost_calls": int(agg.get("unknown_cost_calls", 0)),
            "cache_hit_rate": cache_rate,
            "fallback_events": int(agg.get("fallback_events", 0)),
            "retry_events": int(agg.get("retry_events", 0)),
            "rate_limit_events": int(agg.get("rate_limit_events", 0)),
            "structured_response_failures": int(agg.get("structured_response_failures", 0)),
        }

    def get_model_performance_stats(self, workspace_id: str, *, db: Session | None = None) -> dict[tuple[str, str], dict[str, float]]:
        """Compute historical reliability & latency per (provider_id, model_id) for intelligent routing."""
        stats: dict[tuple[str, str], dict[str, float]] = {}
        rows: list[ExecutionTraceEntry] = []
        if db is not None:
            db_rows = list(
                db.scalars(
                    select(AIUsageRecord)
                    .where(AIUsageRecord.workspace_id == workspace_id)
                    .order_by(desc(AIUsageRecord.created_at))
                    .limit(300)
                ).all()
            )
            for r in db_rows:
                rows.append(
                    ExecutionTraceEntry(
                        trace_id=r.id,
                        workspace_id=r.workspace_id,
                        tender_pack_id=r.tender_pack_id,
                        processing_job_id=r.processing_job_id,
                        task_type=r.task_type,
                        provider_id=r.provider_id,
                        model_id=r.model_id,
                        protocol=r.protocol,
                        status=r.status,
                        validation_status=r.validation_status,
                        latency_ms=r.latency_ms,
                        input_tokens=r.input_tokens,
                        output_tokens=r.output_tokens,
                        total_tokens=r.total_tokens,
                        estimated_cost_usd=r.estimated_cost_usd,
                        actual_cost_usd=r.actual_cost_usd,
                        pricing_status=r.pricing_status,  # type: ignore[arg-type]
                        cache_hit=r.cache_hit,
                        fallback_from_provider=r.fallback_from_provider,
                        retry_count=r.retry_count,
                        error_code=r.error_code,
                        created_at=r.created_at.isoformat(),
                    )
                )
        else:
            with self._lock:
                rows = [r for r in self._recent if r.workspace_id == workspace_id]

        buckets: dict[tuple[str, str], list[ExecutionTraceEntry]] = {}
        for row in rows:
            buckets.setdefault((row.provider_id, row.model_id), []).append(row)

        for key, items in buckets.items():
            ok = sum(1 for i in items if i.status in {"succeeded", "fallback"} and i.validation_status in {"valid", "repaired_valid", "unstructured"})
            avg_lat = sum(i.latency_ms for i in items) / max(1, len(items))
            stats[key] = {
                "reliability": round(ok / max(1, len(items)), 4),
                "avg_latency_ms": round(avg_lat, 2),
                "sample_count": float(len(items)),
            }
        return stats


_GLOBAL_USAGE_TRACKER = AIUsageTracker()


def get_global_usage_tracker() -> AIUsageTracker:
    return _GLOBAL_USAGE_TRACKER
