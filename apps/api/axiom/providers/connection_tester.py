"""Real live connectivity & auth probes for all 6 AI Gateway providers."""

from __future__ import annotations

from sqlalchemy.orm import Session

from axiom.providers.base import AIProvider
from axiom.providers.circuit_breaker import CircuitBreakerRegistry, get_global_circuit_registry
from axiom.providers.contracts import ProviderHealthRecord, ProviderId, ProviderTestResult
from axiom.providers.provider_health import persist_health_snapshot


def run_provider_connection_test(
    *,
    provider_id: ProviderId,
    adapter: AIProvider,
    workspace_id: str | None = None,
    db: Session | None = None,
    circuit_registry: CircuitBreakerRegistry | None = None,
    timeout_seconds: float = 8.0,
) -> ProviderTestResult:
    """Execute a real network probe against the provider, update circuit health, never fake connectivity."""
    reg = circuit_registry or get_global_circuit_registry()
    res = adapter.test_connection(timeout_seconds=timeout_seconds)

    if res.reachable and res.authenticated:
        reg.record_success(provider_id, latency_ms=res.latency_ms)
        health_state = "healthy"
    elif res.reachable and not res.authenticated:
        health_state = reg.record_failure(
            provider_id,
            error_kind="auth_failed",
            error_code="auth_failed",
        )
    else:
        health_state = reg.record_failure(
            provider_id,
            error_kind="outage",
            error_code="connection_unreachable",
        )

    final = res.model_copy(update={"health_state": health_state})
    if db is not None and workspace_id:
        persist_health_snapshot(
            db,
            workspace_id=workspace_id,
            record=ProviderHealthRecord(
                provider_id=provider_id,
                health_state=health_state,
                consecutive_failures=0 if final.reachable and final.authenticated else 1,
                last_latency_ms=final.latency_ms,
                last_error_code=None if final.reachable and final.authenticated else final.health_state,
                last_checked_at=final.checked_at,
            ),
        )
    return final
