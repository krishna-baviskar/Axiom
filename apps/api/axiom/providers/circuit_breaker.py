"""Provider and model-level circuit breakers with all 7 operational health states and recovery probes."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass

from axiom.providers.contracts import ProviderHealthRecord, ProviderHealthState, ProviderId


@dataclass(slots=True)
class _CircuitSlot:
    state: ProviderHealthState = "healthy"
    consecutive_failures: int = 0
    cooldown_until_monotonic: float = 0.0
    last_latency_ms: float | None = None
    last_error_code: str | None = None
    last_checked_epoch: float | None = None
    probe_in_flight: bool = False


class CircuitBreakerRegistry:
    """Thread-safe provider + model circuit state tracker with controlled single recovery probes."""

    def __init__(
        self,
        *,
        failure_threshold: int = 3,
        open_cooldown_seconds: float = 30.0,
        rate_limit_default_cooldown: float = 10.0,
    ) -> None:
        self._failure_threshold = max(2, failure_threshold)
        self._open_cooldown = max(1.0, open_cooldown_seconds)
        self._rate_limit_cooldown = max(1.0, rate_limit_default_cooldown)
        self._lock = threading.Lock()
        self._slots: dict[tuple[str, str], _CircuitSlot] = {}

    def _slot(self, provider_id: str, model_id: str = "__provider__") -> _CircuitSlot:
        key = (provider_id, model_id or "__provider__")
        slot = self._slots.get(key)
        if slot is None:
            slot = _CircuitSlot()
            self._slots[key] = slot
        return slot

    def allow_request(self, provider_id: str, model_id: str = "__provider__") -> tuple[bool, ProviderHealthState, str | None]:
        """Check whether a provider (and optional model) can serve traffic or a recovery probe."""
        now = time.monotonic()
        with self._lock:
            for check_model in ("__provider__", model_id or "__provider__"):
                slot = self._slot(provider_id, check_model)
                if slot.state == "auth_failed":
                    return (False, "auth_failed", f"Credentials rejected for '{provider_id}'. Re-save and re-test credentials.")
                if slot.state in {"circuit_open", "rate_limited", "temporarily_unavailable"}:
                    if now < slot.cooldown_until_monotonic:
                        rem = slot.cooldown_until_monotonic - now
                        return (False, slot.state, f"Provider '{provider_id}' in '{slot.state}' cooldown ({rem:.1f}s left).")
                    if slot.probe_in_flight:
                        return (False, "recovering", f"Recovery probe already running for '{provider_id}'.")
                    slot.state = "recovering"
                    slot.probe_in_flight = True
                    return (True, "recovering", None)
            return (True, self._slot(provider_id, "__provider__").state, None)

    def record_success(self, provider_id: str, model_id: str = "__provider__", *, latency_ms: float | None = None) -> None:
        now_epoch = time.time()
        with self._lock:
            for key_model in ("__provider__", model_id or "__provider__"):
                slot = self._slot(provider_id, key_model)
                slot.state = "healthy"
                slot.consecutive_failures = 0
                slot.cooldown_until_monotonic = 0.0
                slot.probe_in_flight = False
                slot.last_error_code = None
                slot.last_checked_epoch = now_epoch
                if latency_ms is not None:
                    slot.last_latency_ms = round(float(latency_ms), 2)

    def record_failure(
        self,
        provider_id: str,
        model_id: str = "__provider__",
        *,
        error_kind: str,
        error_code: str | None = None,
        retry_after_seconds: float | None = None,
    ) -> ProviderHealthState:
        now = time.monotonic()
        now_epoch = time.time()
        with self._lock:
            new_state: ProviderHealthState = "degraded"
            for key_model in ("__provider__", model_id or "__provider__"):
                slot = self._slot(provider_id, key_model)
                slot.probe_in_flight = False
                slot.consecutive_failures += 1
                slot.last_checked_epoch = now_epoch
                slot.last_error_code = error_code or error_kind

                if error_kind == "auth_failed":
                    slot.state = "auth_failed"
                    slot.cooldown_until_monotonic = 0.0
                elif error_kind == "rate_limit":
                    cooldown = float(retry_after_seconds or self._rate_limit_cooldown)
                    slot.state = "rate_limited"
                    slot.cooldown_until_monotonic = now + min(120.0, max(1.0, cooldown))
                elif slot.consecutive_failures >= self._failure_threshold:
                    slot.state = "circuit_open"
                    slot.cooldown_until_monotonic = now + self._open_cooldown
                elif error_kind in {"outage", "timeout", "network"}:
                    slot.state = "temporarily_unavailable" if slot.consecutive_failures >= 2 else "degraded"
                    if slot.state == "temporarily_unavailable":
                        slot.cooldown_until_monotonic = now + min(15.0, self._open_cooldown / 2.0)
                else:
                    slot.state = "degraded"
                if key_model == "__provider__":
                    new_state = slot.state
            return new_state

    def reset_provider(self, provider_id: str) -> None:
        with self._lock:
            keys = [k for k in self._slots if k[0] == provider_id]
            for k in keys:
                # Clear circuit state without falsely marking verified by live probe
                self._slots[k] = _CircuitSlot(state="healthy", last_checked_epoch=None)

    def get_health_record(self, provider_id: ProviderId, model_id: str = "__provider__") -> ProviderHealthRecord:
        from datetime import datetime, timezone

        now = time.monotonic()
        with self._lock:
            slot = self._slot(provider_id, model_id)
            rem = max(0.0, slot.cooldown_until_monotonic - now)
            if slot.state in {"circuit_open", "rate_limited", "temporarily_unavailable"} and rem == 0.0:
                effective_state: ProviderHealthState = "recovering"
            else:
                effective_state = slot.state
            checked_iso = (
                datetime.fromtimestamp(slot.last_checked_epoch, tz=timezone.utc).isoformat()
                if slot.last_checked_epoch is not None
                else None
            )
            return ProviderHealthRecord(
                provider_id=provider_id,
                model_id=model_id,
                health_state=effective_state,
                consecutive_failures=slot.consecutive_failures,
                cooldown_seconds_remaining=round(rem, 2),
                last_latency_ms=slot.last_latency_ms,
                last_error_code=slot.last_error_code,
                last_checked_at=checked_iso,
            )


_GLOBAL_CIRCUIT_REGISTRY = CircuitBreakerRegistry()


def get_global_circuit_registry() -> CircuitBreakerRegistry:
    return _GLOBAL_CIRCUIT_REGISTRY
