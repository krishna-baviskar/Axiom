"""Laptop-aware resource governor (12 GB RAM / 4 GB VRAM target), bounded queues & non-blocking offload."""

from __future__ import annotations

import gc
import threading
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from typing import Iterator, TypeVar

import anyio

from axiom.core.errors import AxiomError
from axiom.hypercore.profiler import measure_available_memory_mb

T = TypeVar("T")


class ResourcePressureError(AxiomError):
    error_code = "resource_pressure_limit"
    status_code = 503


class ResourceController:
    """Enforces worker caps, memory head-room guards, heavy local model serialization, and buffer release."""

    def __init__(
        self,
        *,
        target_system_ram_gb: float = 12.0,
        target_vram_gb: float = 4.0,
        max_workers: int = 4,
        max_queued_tasks: int = 64,
        min_free_memory_mb: float = 256.0,
        max_concurrent_heavy_models: int = 1,
    ) -> None:
        self.target_system_ram_gb = target_system_ram_gb
        self.target_vram_gb = target_vram_gb
        self.max_workers = max(1, min(max_workers, 16))
        self.min_free_memory_mb = max(64.0, min_free_memory_mb)
        self._queue_semaphore = threading.BoundedSemaphore(max(1, max_queued_tasks))
        self._heavy_model_semaphore = threading.BoundedSemaphore(
            max(1, max_concurrent_heavy_models)
        )
        self._executor = ThreadPoolExecutor(
            max_workers=self.max_workers,
            thread_name_prefix="hypercore-worker",
        )
        self._lock = threading.Lock()
        self._dispatched_count = 0
        self._heavy_model_acquisitions = 0
        self._buffer_releases = 0

    def check_memory_for_heavy_task(self, estimated_memory_mb: float = 128.0) -> float | None:
        avail = measure_available_memory_mb()
        if avail is not None and avail < max(self.min_free_memory_mb, estimated_memory_mb):
            # Trigger buffer collection once before deciding memory pressure
            self.release_buffers()
            avail = measure_available_memory_mb()
            if avail is not None and avail < min(self.min_free_memory_mb, 128.0):
                raise ResourcePressureError(
                    f"Insufficient free RAM ({avail:.1f} MB) to dispatch heavy task "
                    f"(minimum reserve {self.min_free_memory_mb:.1f} MB)."
                )
        return avail

    def release_buffers(self, *objs: object) -> None:
        """Explicitly drop large temporary page/image arrays and run incremental garbage collection."""
        for obj in objs:
            if hasattr(obj, "clear") and callable(getattr(obj, "clear")):
                try:
                    obj.clear()  # type: ignore[misc]
                except Exception:
                    pass
            del obj
        gc.collect(0)
        with self._lock:
            self._buffer_releases += 1

    @contextmanager
    def heavy_local_model_slot(self, *, timeout_seconds: float = 120.0) -> Iterator[None]:
        """Serialize heavy local model loads (<= 1 active by default for ~4 GB VRAM safety)."""
        acquired = self._heavy_model_semaphore.acquire(timeout=max(0.5, timeout_seconds))
        if not acquired:
            raise ResourcePressureError("Timed out waiting for heavy local AI model slot.")
        try:
            with self._lock:
                self._heavy_model_acquisitions += 1
            yield
        finally:
            self._heavy_model_semaphore.release()

    def submit_bounded(
        self,
        fn: Callable[..., T],
        *args: object,
        is_heavy: bool = False,
        estimated_memory_mb: float = 32.0,
        queue_timeout_seconds: float = 30.0,
        **kwargs: object,
    ) -> Future[T]:
        if is_heavy:
            self.check_memory_for_heavy_task(estimated_memory_mb=estimated_memory_mb)
        acquired = self._queue_semaphore.acquire(timeout=max(0.5, queue_timeout_seconds))
        if not acquired:
            raise ResourcePressureError("HyperCore worker queue is full (backpressure active).")

        def _wrapped() -> T:
            try:
                return fn(*args, **kwargs)
            finally:
                self._queue_semaphore.release()

        with self._lock:
            self._dispatched_count += 1
        return self._executor.submit(_wrapped)

    async def run_off_event_loop(self, fn: Callable[..., T], *args: object) -> T:
        """Execute synchronous CPU-heavy HyperCore work outside FastAPI's async event loop."""
        return await anyio.to_thread.run_sync(lambda: fn(*args))

    def snapshot_stats(self) -> dict[str, object]:
        with self._lock:
            return {
                "max_workers": self.max_workers,
                "target_system_ram_gb": self.target_system_ram_gb,
                "target_vram_gb": self.target_vram_gb,
                "available_memory_mb": measure_available_memory_mb(),
                "dispatched_tasks": self._dispatched_count,
                "heavy_model_acquisitions": self._heavy_model_acquisitions,
                "buffer_releases": self._buffer_releases,
            }

    def shutdown(self, *, wait: bool = True) -> None:
        self._executor.shutdown(wait=wait)
