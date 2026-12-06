"""Thread-safe in-memory sliding-window rate limiter for API and authentication protection."""

from __future__ import annotations

import math
import threading
import time
from collections import deque


class SlidingWindowRateLimiter:
    """Bounded per-key sliding-window HTTP rate limiter."""

    def __init__(self, *, max_buckets: int = 10_000) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = {}
        self._max_buckets = max(256, max_buckets)

    def check(self, key: str, *, limit: int, window_seconds: int = 60) -> tuple[bool, int, int]:
        """Record a hit and return `(allowed, remaining, retry_after_seconds)`."""
        now = time.monotonic()
        cutoff = now - float(window_seconds)

        with self._lock:
            if len(self._buckets) > self._max_buckets:
                stale_keys = [
                    k for k, q in self._buckets.items() if not q or q[-1] < cutoff
                ]
                for sk in stale_keys[: len(self._buckets) // 2 + 1]:
                    self._buckets.pop(sk, None)

            queue = self._buckets.get(key)
            if queue is None:
                queue = deque()
                self._buckets[key] = queue

            while queue and queue[0] <= cutoff:
                queue.popleft()

            if len(queue) >= limit:
                retry_after = max(1, math.ceil((queue[0] + window_seconds) - now))
                return False, 0, retry_after

            queue.append(now)
            remaining = max(0, limit - len(queue))
            return True, remaining, 0

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()
