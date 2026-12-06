"""Provider & model health aggregation backed by CircuitBreakerRegistry and SQLite persistence."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from axiom.persistence.models import AIProviderHealthSnapshot
from axiom.providers.circuit_breaker import CircuitBreakerRegistry, get_global_circuit_registry
from axiom.providers.contracts import ALL_PROVIDER_IDS, ProviderHealthRecord, ProviderId


def get_provider_health(
    provider_id: ProviderId,
    *,
    registry: CircuitBreakerRegistry | None = None,
    model_id: str = "__provider__",
) -> ProviderHealthRecord:
    reg = registry or get_global_circuit_registry()
    return reg.get_health_record(provider_id, model_id=model_id)


def list_all_provider_health(
    *,
    registry: CircuitBreakerRegistry | None = None,
) -> dict[ProviderId, ProviderHealthRecord]:
    reg = registry or get_global_circuit_registry()
    return {pid: reg.get_health_record(pid) for pid in ALL_PROVIDER_IDS}


def persist_health_snapshot(
    db: Session,
    *,
    workspace_id: str,
    record: ProviderHealthRecord,
) -> None:
    """Persist non-secret provider health snapshot scoped cleanly to workspace."""
    row = db.scalar(
        select(AIProviderHealthSnapshot).where(
            AIProviderHealthSnapshot.workspace_id == workspace_id,
            AIProviderHealthSnapshot.provider_id == record.provider_id,
            AIProviderHealthSnapshot.model_id == record.model_id,
        )
    )
    now = datetime.now(timezone.utc)
    cooldown_dt = (
        now + timedelta(seconds=record.cooldown_seconds_remaining)
        if record.cooldown_seconds_remaining > 0
        else None
    )
    if row is None:
        row = AIProviderHealthSnapshot(
            workspace_id=workspace_id,
            provider_id=record.provider_id,
            model_id=record.model_id,
            health_state=record.health_state,
            consecutive_failures=record.consecutive_failures,
            cooldown_until=cooldown_dt,
            last_latency_ms=record.last_latency_ms,
            last_error_code=record.last_error_code,
            last_checked_at=now,
        )
        db.add(row)
    else:
        row.health_state = record.health_state
        row.consecutive_failures = record.consecutive_failures
        row.cooldown_until = cooldown_dt
        row.last_latency_ms = record.last_latency_ms
        row.last_error_code = record.last_error_code
        row.last_checked_at = now
    db.flush()
