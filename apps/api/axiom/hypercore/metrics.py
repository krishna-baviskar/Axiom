"""Measured-only HyperCore telemetry and instrumentation models (zero fabricated numbers)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field


class HyperCoreRunMetrics(BaseModel):
    """All fields store strictly observed runtime, memory, cache, OCR, AI, and incremental counts."""

    run_id: str
    tender_pack_id: str
    profile_name: Literal["fast", "balanced", "forensic"]
    incremental_mode: bool = False
    recorded_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    total_runtime_ms: float = 0.0
    stage_runtimes_ms: dict[str, float] = Field(default_factory=dict)
    time_to_first_usable_result_ms: float | None = None

    peak_memory_bytes: int = 0
    available_memory_mb: float | None = None

    ocr_page_count: int = 0
    ocr_retry_count: int = 0

    ai_request_count: int = 0
    actual_tokens_used: int = 0

    # Live Phase 17 AI Gateway telemetry (100% measured, zero synthetic activity)
    active_provider: str | None = None
    active_model: str | None = None
    current_ai_task: str = "idle"
    ai_avg_latency_ms: float = 0.0
    ai_estimated_cost_usd: float | None = None
    ai_actual_cost_usd: float | None = None
    ai_unknown_cost_calls: int = 0
    ai_cache_hit_rate: float | None = None
    ai_fallback_events: int = 0
    ai_retry_events: int = 0
    ai_rate_limit_events: int = 0
    ai_structured_failures: int = 0
    provider_availability: dict[str, str] = Field(default_factory=dict)

    cache_hits: int = 0
    cache_misses: int = 0
    cache_hits_by_namespace: dict[str, int] = Field(default_factory=dict)
    cache_misses_by_namespace: dict[str, int] = Field(default_factory=dict)

    affected_dependency_nodes: int = 0
    reused_cached_documents: int = 0
    recovered_residual_requirements: int = 0
    processing_failures: int = 0
    spot_audits_sampled: int = 0
    spot_audits_flagged: int = 0
    cancelled: bool = False
