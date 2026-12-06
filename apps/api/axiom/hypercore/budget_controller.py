"""Unified HyperCore budget controller enforcing token, timeout, retry, and cancellation bounds."""

from __future__ import annotations

import threading
import time

from axiom.core.errors import AxiomError
from axiom.providers.base import ProviderUsage
from axiom.providers.budget import TokenBudgetTracker


class ExecutionCancelledError(AxiomError):
    error_code = "execution_cancelled"
    status_code = 499


class ExecutionTimeoutError(AxiomError):
    error_code = "execution_timeout"
    status_code = 504


class HyperCoreBudgetController:
    """Thread-safe controller coordinating token budget, wall-clock deadline, retries, and cancellation."""

    def __init__(
        self,
        *,
        max_tokens: int = 120_000,
        timeout_seconds: float = 300.0,
        max_retries_per_task: int = 2,
        cancel_event: threading.Event | None = None,
    ) -> None:
        self.token_tracker = TokenBudgetTracker(max_tokens)
        self.timeout_seconds = max(1.0, float(timeout_seconds))
        self.max_retries_per_task = max(0, max_retries_per_task)
        self.cancel_event = cancel_event or threading.Event()
        self._start_ts = time.monotonic()

    @property
    def elapsed_seconds(self) -> float:
        return max(0.0, time.monotonic() - self._start_ts)

    @property
    def remaining_seconds(self) -> float:
        return max(0.0, self.timeout_seconds - self.elapsed_seconds)

    def check_active(self, *, stage_name: str = "") -> None:
        if self.cancel_event.is_set():
            raise ExecutionCancelledError(
                f"HyperCore job cancelled during stage '{stage_name or 'execution'}'."
            )
        if self.elapsed_seconds > self.timeout_seconds:
            raise ExecutionTimeoutError(
                f"HyperCore timeout ({self.timeout_seconds:.1f}s) exceeded during '{stage_name or 'execution'}'."
            )

    def can_escalate_ai(self, *, estimated_tokens: int = 1500, is_mandatory_gate: bool = False) -> bool:
        if self.cancel_event.is_set() or self.remaining_seconds <= 0.5:
            return False
        if self.token_tracker.remaining_tokens >= estimated_tokens:
            return True
        # Never skip mandatory critical risk verification solely for optional reserve if any budget remains
        return is_mandatory_gate and self.token_tracker.remaining_tokens > 0

    def record_ai_usage(self, usage: ProviderUsage) -> None:
        self.token_tracker.record_usage(usage)
