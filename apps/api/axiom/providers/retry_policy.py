"""Bounded exponential backoff + jitter retry policy honoring Retry-After and fail-fast rules."""

from __future__ import annotations

import random
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TypeVar

import httpx

from axiom.providers.base import ProviderCancelledError, ProviderError

T = TypeVar("T")

PERMANENT_HTTP_STATUSES = {400, 401, 402, 403, 404, 413, 422}
RETRYABLE_HTTP_STATUSES = {408, 429, 500, 502, 503, 504}


def parse_retry_after_seconds(headers: httpx.Headers | dict[str, str] | None) -> float | None:
    if not headers:
        return None
    raw = headers.get("retry-after") or headers.get("Retry-After")
    if not raw:
        return None
    try:
        sec = float(str(raw).strip())
        if sec >= 0:
            return min(sec, 60.0)
    except ValueError:
        pass
    return None


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    max_attempts: int = 3
    base_delay_seconds: float = 0.25
    max_delay_seconds: float = 4.0
    jitter_ratio: float = 0.20
    jitter_seed: int = 17
    last_attempt_count: int = field(default=0, init=False, compare=False)

    def _compute_delay(self, attempt: int, retry_after: float | None = None) -> float:
        exp_delay = min(self.max_delay_seconds, self.base_delay_seconds * (2 ** max(0, attempt - 1)))
        if retry_after is not None and retry_after > 0:
            # Cap explicit backoff synchronously to keep pipeline responsive while honoring server guidance
            exp_delay = max(exp_delay, min(retry_after, max(self.max_delay_seconds, 10.0)))
        rng = random.Random(self.jitter_seed + attempt)
        jitter = exp_delay * self.jitter_ratio * rng.random()
        return round(exp_delay + jitter, 4)

    def execute(
        self,
        fn: Callable[[], T],
        *,
        cancel_event: threading.Event | None = None,
        on_retry: Callable[[int, float, Exception], None] | None = None,
    ) -> T:
        last_exc: Exception | None = None
        attempts_limit = max(1, self.max_attempts)

        for attempt in range(1, attempts_limit + 1):
            if cancel_event and cancel_event.is_set():
                raise ProviderCancelledError("Operation cancelled prior to retry attempt.")
            try:
                return fn()
            except ProviderCancelledError:
                raise
            except ProviderError as exc:
                if not exc.retryable:
                    raise
                last_exc = exc
                retry_after = exc.retry_after_seconds
            except (httpx.TimeoutException, httpx.ConnectError, httpx.RemoteProtocolError) as exc:
                last_exc = exc
                retry_after = None
            except httpx.HTTPStatusError as exc:
                status_code = exc.response.status_code
                retry_after = parse_retry_after_seconds(exc.response.headers)
                if status_code in {401, 403}:
                    raise ProviderError(
                        f"AI provider authentication rejected (HTTP {status_code}). Check configured API key.",
                        status_code=status_code,
                        error_kind="auth_failed",
                        retryable=False,
                    ) from exc
                if status_code == 402:
                    raise ProviderError(
                        "AI provider quota or payment required (HTTP 402).",
                        status_code=402,
                        error_kind="budget_exceeded",
                        retryable=False,
                    ) from exc
                if status_code == 404:
                    raise ProviderError(
                        "Requested AI model or endpoint not found (HTTP 404).",
                        status_code=404,
                        error_kind="unsupported_model",
                        retryable=False,
                    ) from exc
                if status_code in PERMANENT_HTTP_STATUSES or status_code not in RETRYABLE_HTTP_STATUSES:
                    raise ProviderError(
                        f"AI provider returned non-retryable HTTP {status_code}.",
                        status_code=502,
                        error_kind="other",
                        retryable=False,
                    ) from exc
                last_exc = exc

            if attempt < attempts_limit:
                delay = self._compute_delay(attempt, retry_after=retry_after)
                if on_retry is not None:
                    on_retry(attempt, delay, last_exc)
                if cancel_event:
                    if cancel_event.wait(timeout=delay):
                        raise ProviderCancelledError("Operation cancelled during retry backoff.")
                else:
                    time.sleep(delay)

        if isinstance(last_exc, ProviderError):
            raise last_exc
        if isinstance(last_exc, httpx.HTTPStatusError) and last_exc.response.status_code == 429:
            raise ProviderError(
                "AI provider rate limit exceeded after retries.",
                status_code=429,
                error_kind="rate_limit",
                retryable=True,
                retry_after_seconds=parse_retry_after_seconds(last_exc.response.headers),
            ) from last_exc
        if isinstance(last_exc, httpx.TimeoutException):
            raise ProviderError(
                f"AI provider timed out after {attempts_limit} attempt(s).",
                status_code=504,
                error_kind="timeout",
                retryable=True,
            ) from last_exc
        raise ProviderError(
            f"AI provider failed after {attempts_limit} attempt(s): {type(last_exc).__name__ if last_exc else 'unknown'}.",
            status_code=503,
            error_kind="outage" if isinstance(last_exc, httpx.HTTPStatusError) else "network",
            retryable=True,
        ) from last_exc
