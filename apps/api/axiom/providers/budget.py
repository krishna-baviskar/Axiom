"""Thread-safe AI token budget accounting for bounded semantic escalation."""

from __future__ import annotations

import threading

from axiom.core.errors import AxiomError
from axiom.providers.base import ProviderUsage


class TokenBudgetExceededError(AxiomError):
    error_code = "ai_token_budget_exceeded"
    status_code = 429


class TokenBudgetTracker:
    """Tracks estimated reservations and actual token usage against configured limit."""

    def __init__(self, max_tokens: int) -> None:
        self._max_tokens = max(0, max_tokens)
        self._used_tokens = 0
        self._calls_made = 0
        self._lock = threading.Lock()

    @property
    def max_tokens(self) -> int:
        return self._max_tokens

    @property
    def used_tokens(self) -> int:
        with self._lock:
            return self._used_tokens

    @property
    def remaining_tokens(self) -> int:
        with self._lock:
            return max(0, self._max_tokens - self._used_tokens)

    @property
    def calls_made(self) -> int:
        with self._lock:
            return self._calls_made

    def ensure_can_spend(self, estimated_tokens: int) -> None:
        with self._lock:
            if self._used_tokens + estimated_tokens > self._max_tokens:
                raise TokenBudgetExceededError(
                    f"AI token budget exhausted ({self._used_tokens}/{self._max_tokens} used, "
                    f"requested ~{estimated_tokens})."
                )

    def record_usage(self, usage: ProviderUsage) -> None:
        with self._lock:
            delta = usage.total_tokens or (usage.prompt_tokens + usage.completion_tokens)
            self._used_tokens += max(0, delta)
            self._calls_made += 1
