"""Real wall-clock, time-to-first-result, and peak-memory instrumentation profiler."""

from __future__ import annotations

import threading
import time
import tracemalloc
import uuid
from contextlib import contextmanager
from typing import Iterator, Literal

from axiom.hypercore.metrics import HyperCoreRunMetrics


def measure_available_memory_mb() -> float | None:
    """Measure live host available RAM in MB using psutil or Windows GlobalMemoryStatusEx fallback."""
    try:
        import psutil  # type: ignore[import-untyped]

        return round(psutil.virtual_memory().available / (1024 * 1024), 2)
    except Exception:
        pass
    try:
        import ctypes

        class _MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        stat = _MEMORYSTATUSEX()
        stat.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):  # type: ignore[attr-defined]
            return round(stat.ullAvailPhys / (1024 * 1024), 2)
    except Exception:
        pass
    return None


class HyperCoreProfiler:
    """Thread-safe instrumentation collector emitting measured-only HyperCoreRunMetrics."""

    def __init__(
        self,
        *,
        tender_pack_id: str,
        profile_name: Literal["fast", "balanced", "forensic"],
        incremental_mode: bool = False,
        run_id: str | None = None,
    ) -> None:
        self._run_id = run_id or f"hcrun_{uuid.uuid4().hex[:12]}"
        self._tender_pack_id = tender_pack_id
        self._profile_name: Literal["fast", "balanced", "forensic"] = profile_name
        self._incremental_mode = incremental_mode
        self._lock = threading.Lock()
        self._t0 = time.perf_counter()
        self._ttfr_ms: float | None = None
        self._stage_runtimes_ms: dict[str, float] = {}
        self._peak_memory_bytes = 0
        self._tracemalloc_started_here = False
        if not tracemalloc.is_tracing():
            tracemalloc.start()
            self._tracemalloc_started_here = True

        self._ocr_page_count = 0
        self._ocr_retry_count = 0
        self._ai_request_count = 0
        self._actual_tokens_used = 0
        self._cache_hits = 0
        self._cache_misses = 0
        self._ns_hits: dict[str, int] = {}
        self._ns_misses: dict[str, int] = {}
        self._affected_nodes = 0
        self._reused_docs = 0
        self._recovered_residuals = 0
        self._failures = 0
        self._spot_sampled = 0
        self._spot_flagged = 0
        self._cancelled = False

    def mark_first_usable_result(self) -> None:
        with self._lock:
            if self._ttfr_ms is None:
                self._ttfr_ms = round((time.perf_counter() - self._t0) * 1000.0, 2)

    @contextmanager
    def measure_stage(self, stage_name: str) -> Iterator[None]:
        start = time.perf_counter()
        try:
            yield
        finally:
            elapsed = (time.perf_counter() - start) * 1000.0
            with self._lock:
                prev = self._stage_runtimes_ms.get(stage_name, 0.0)
                self._stage_runtimes_ms[stage_name] = round(prev + elapsed, 2)
                if tracemalloc.is_tracing():
                    _, peak = tracemalloc.get_traced_memory()
                    if peak > self._peak_memory_bytes:
                        self._peak_memory_bytes = int(peak)

    def record_stage_ms(self, stage_name: str, duration_ms: float) -> None:
        with self._lock:
            prev = self._stage_runtimes_ms.get(stage_name, 0.0)
            self._stage_runtimes_ms[stage_name] = round(prev + max(0.0, duration_ms), 2)

    def record_ocr(self, *, pages: int = 0, retries: int = 0) -> None:
        with self._lock:
            self._ocr_page_count += max(0, pages)
            self._ocr_retry_count += max(0, retries)

    def record_ai_usage(self, *, requests: int = 0, tokens: int = 0) -> None:
        with self._lock:
            self._ai_request_count += max(0, requests)
            self._actual_tokens_used += max(0, tokens)

    def record_cache_hit(self, namespace: str, count: int = 1) -> None:
        with self._lock:
            self._cache_hits += count
            self._ns_hits[namespace] = self._ns_hits.get(namespace, 0) + count

    def record_cache_miss(self, namespace: str, count: int = 1) -> None:
        with self._lock:
            self._cache_misses += count
            self._ns_misses[namespace] = self._ns_misses.get(namespace, 0) + count

    def record_affected_nodes(self, count: int) -> None:
        with self._lock:
            self._affected_nodes += max(0, count)

    def record_reused_docs(self, count: int) -> None:
        with self._lock:
            self._reused_docs += max(0, count)

    def record_recovered_residuals(self, count: int) -> None:
        with self._lock:
            self._recovered_residuals += max(0, count)

    def record_failure(self, count: int = 1) -> None:
        with self._lock:
            self._failures += max(0, count)

    def record_spot_audit(self, *, sampled: int = 0, flagged: int = 0) -> None:
        with self._lock:
            self._spot_sampled += max(0, sampled)
            self._spot_flagged += max(0, flagged)

    def mark_cancelled(self) -> None:
        with self._lock:
            self._cancelled = True

    def finish(self) -> HyperCoreRunMetrics:
        from axiom.providers.provider_health import list_all_provider_health
        from axiom.providers.usage_tracker import get_global_usage_tracker

        total_ms = round((time.perf_counter() - self._t0) * 1000.0, 2)
        gw_snap = get_global_usage_tracker().get_tender_snapshot(self._tender_pack_id)
        gw_requests = int(gw_snap.get("provider_request_count") or 0)
        gw_tokens = int(gw_snap.get("total_tokens") or 0)
        with self._lock:
            if tracemalloc.is_tracing():
                _, peak = tracemalloc.get_traced_memory()
                if peak > self._peak_memory_bytes:
                    self._peak_memory_bytes = int(peak)
                if self._tracemalloc_started_here:
                    tracemalloc.stop()
                    self._tracemalloc_started_here = False
            return HyperCoreRunMetrics(
                run_id=self._run_id,
                tender_pack_id=self._tender_pack_id,
                profile_name=self._profile_name,
                incremental_mode=self._incremental_mode,
                total_runtime_ms=total_ms,
                stage_runtimes_ms=dict(self._stage_runtimes_ms),
                time_to_first_usable_result_ms=self._ttfr_ms,
                peak_memory_bytes=self._peak_memory_bytes,
                available_memory_mb=measure_available_memory_mb(),
                ocr_page_count=self._ocr_page_count,
                ocr_retry_count=self._ocr_retry_count,
                ai_request_count=max(self._ai_request_count, gw_requests),
                actual_tokens_used=max(self._actual_tokens_used, gw_tokens),
                active_provider=gw_snap.get("active_provider"),
                active_model=gw_snap.get("active_model"),
                current_ai_task=str(gw_snap.get("current_ai_task") or "idle"),
                ai_avg_latency_ms=float(gw_snap.get("avg_response_latency_ms") or 0.0),
                ai_estimated_cost_usd=gw_snap.get("estimated_cost_usd"),
                ai_actual_cost_usd=gw_snap.get("actual_cost_usd"),
                ai_unknown_cost_calls=int(gw_snap.get("unknown_cost_calls") or 0),
                ai_cache_hit_rate=gw_snap.get("cache_hit_rate"),
                ai_fallback_events=int(gw_snap.get("fallback_events") or 0),
                ai_retry_events=int(gw_snap.get("retry_events") or 0),
                ai_rate_limit_events=int(gw_snap.get("rate_limit_events") or 0),
                ai_structured_failures=int(gw_snap.get("structured_response_failures") or 0),
                provider_availability={
                    pid: rec.health_state for pid, rec in list_all_provider_health().items()
                },
                cache_hits=self._cache_hits,
                cache_misses=self._cache_misses,
                cache_hits_by_namespace=dict(self._ns_hits),
                cache_misses_by_namespace=dict(self._ns_misses),
                affected_dependency_nodes=self._affected_nodes,
                reused_cached_documents=self._reused_docs,
                recovered_residual_requirements=self._recovered_residuals,
                processing_failures=self._failures,
                spot_audits_sampled=self._spot_sampled,
                spot_audits_flagged=self._spot_flagged,
                cancelled=self._cancelled,
            )
