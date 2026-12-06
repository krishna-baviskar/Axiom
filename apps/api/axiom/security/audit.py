"""Redacted security and privacy audit logging persisted to audit_events."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import Request
from sqlalchemy.orm import Session

from axiom.core.logging import request_id_ctx
from axiom.persistence.models import AuditEvent
from axiom.security.redaction import redact_mapping

if TYPE_CHECKING:
    from axiom.security.auth import AuthPrincipal


def client_ip_from_request(request: Request | None) -> str | None:
    if request is None or request.client is None:
        return None
    return (request.client.host or "")[:64] or None


def record_audit_event(
    db: Session,
    *,
    event_type: str,
    outcome: str = "success",
    workspace_id: str | None = None,
    actor: "AuthPrincipal | None" = None,
    actor_user_id: str | None = None,
    actor_email: str | None = None,
    resource_type: str | None = None,
    resource_id: str | None = None,
    request: Request | None = None,
    metadata: dict[str, Any] | None = None,
    commit: bool = True,
) -> AuditEvent:
    """Persist an immutable, secret-redacted security/privacy audit entry."""
    uid = actor.user_id if actor is not None else actor_user_id
    email = actor.email if actor is not None else actor_email
    safe_meta = redact_mapping(metadata or {})

    entry = AuditEvent(
        workspace_id=workspace_id,
        actor_user_id=uid,
        actor_email=email,
        event_type=event_type[:64],
        resource_type=resource_type[:48] if resource_type else None,
        resource_id=resource_id[:64] if resource_id else None,
        outcome=outcome[:24],
        ip_address=client_ip_from_request(request),
        request_id=request_id_ctx.get()[:64],
        metadata_json=safe_meta,
    )
    db.add(entry)
    if commit:
        db.commit()
        db.refresh(entry)
    return entry
