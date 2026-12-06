"""Bounded provider concurrency semaphores, RPM window throttling, and Retry-After tracking."""

from __future__ import annotations

import threading
import time
from collections import deque
from contextlib import contextmanager
from typing import Iterator


class ProviderRateLimiter:
    """Thread-safe per-provider concurrency guard, RPM window, and Retry-After cooldown tracker."""

    def __init__(self, *, max_concurrent_per_provider: int = 2, default_rpm_limit: int = 120) -> None:
        self._max_concurrent = max(1, max_concurrent_per_provider)
        self._default_rpm = max(1, default_rpm_limit)
        self._lock = threading.Lock()
        self._semaphores: dict[str, threading.BoundedSemaphore] = {}
        self._request_windows: dict[str, deque[float]] = {}
        self._cooldowns: dict[str, float] = {}

    def configure_concurrency(self, max_concurrent: int) -> None:
        limit = max(1, max_concurrent)
        with self._lock:
            if limit != self._max_concurrent:
                self._max_concurrent = limit
                self._semaphores.clear()

    def _get_semaphore(self, provider_id: str) -> threading.BoundedSemaphore:
        with self._lock:
            sem = self._semaphores.get(provider_id)
            if sem is None:
                sem = threading.BoundedSemaphore(self._max_concurrent)
                self._semaphores[provider_id] = sem
            return sem

    def mark_rate_limited(self, provider_id: str, *, retry_after_seconds: float | None = None) -> float:
        cooldown = max(1.0, min(120.0, float(retry_after_seconds or 5.0)))
        until = time.monotonic() + cooldown
        with self._lock:
            existing = self._cooldowns.get(provider_id, 0.0)
            self._cooldowns[provider_id] = max(existing, until)
        return cooldown

    def cooldown_remaining(self, provider_id: str) -> float:
        with self._lock:
            until = self._cooldowns.get(provider_id, 0.0)
            rem = until - time.monotonic()
            if rem <= 0.0:
                self._cooldowns.pop(provider_id, None)
                return 0.0
            return round(rem, 3)

    def can_dispatch_now(self, provider_id: str) -> tuple[bool, float]:
        rem = self.cooldown_remaining(provider_id)
        if rem > 0.0:
            return (False, rem)
        now = time.monotonic()
        with self._lock:
            q = self._request_windows.setdefault(provider_id, deque())
            cutoff = now - 60.0
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= self._default_rpm:
                wait = max(0.5, 60.0 - (now - q[0]))
                return (False, round(wait, 3))
        return (True, 0.0)

    def record_request_start(self, provider_id: str) -> None:
        now = time.monotonic()
        with self._lock:
            q = self._request_windows.setdefault(provider_id, deque())
            cutoff = now - 60.0
            while q and q[0] < cutoff:
                q.popleft()
            q.append(now)

    @contextmanager
    def acquire(
        self,
        provider_id: str,
        *,
        acquire_timeout_seconds: float = 10.0,
        cancel_event: threading.Event | None = None,
    ) -> Iterator[None]:
        from axiom.providers.base import ProviderCancelledError, ProviderError

        if cancel_event and cancel_event.is_set():
            raise ProviderCancelledError("Request cancelled prior to rate-limit acquisition.")

        allowed, wait_sec = self.can_dispatch_now(provider_id)
        if not allowed:
            raise ProviderError(
                f"Provider '{provider_id}' is cooling down after rate limit ({wait_sec:.1f}s remaining).",
                status_code=429,
                error_kind="rate_limit",
                retryable=True,
                retry_after_seconds=wait_sec,
                provider_id=provider_id,
            )

        sem = self._get_semaphore(provider_id)
        acquired = sem.acquire(timeout=max(0.25, acquire_timeout_seconds))
        if not acquired:
            raise ProviderError(
                f"Provider '{provider_id}' concurrency limit reached ({self._max_concurrent} active calls).",
                status_code=429,
                error_kind="rate_limit",
                retryable=True,
                retry_after_seconds=1.0,
                provider_id=provider_id,
            )
        try:
            if cancel_event and cancel_event.is_set():
                raise ProviderCancelledError("Request cancelled while awaiting provider concurrency slot.")
            self.record_request_start(provider_id)
            yield
        finally:
            sem.release()


_GLOBAL_RATE_LIMITER = ProviderRateLimiter()


def get_global_rate_limiter() -> ProviderRateLimiter:
    return _GLOBAL_RATE_LIMITER
