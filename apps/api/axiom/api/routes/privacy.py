"""Privacy controls, data boundary disclosures, retention cleanup, and security audit log routes."""

from __future__ import annotations

import math
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from axiom.api.deps import get_app_settings, get_db
from axiom.api.schemas import (
    AuditEventListResponse,
    AuditEventResponse,
    PrivacyCleanupRequest,
    PrivacyCleanupResponse,
    PrivacyDisclosureResponse,
)
from axiom.core.config import Settings
from axiom.core.runtime_settings import load_runtime_preferences
from axiom.persistence.models import AuditEvent
from axiom.security.audit import record_audit_event
from axiom.security.auth import (
    AuthPrincipal,
    accessible_workspace_ids,
    get_current_principal,
    require_workspace_access,
)
from axiom.security.maintenance import run_privacy_cleanup

router = APIRouter(prefix="/api/v1", tags=["privacy"])


@router.get(
    "/privacy/disclosure",
    response_model=PrivacyDisclosureResponse,
    operation_id="getPrivacyDisclosure",
)
def get_privacy_disclosure(
    principal: AuthPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
) -> PrivacyDisclosureResponse:
    """Document precisely what data remains strictly local vs what may leave the machine."""
    _ = principal
    prefs = load_runtime_preferences(settings)
    external_provider = settings.ai_provider in {
        "openai",
        "openai_compatible",
        "gemini",
        "openrouter",
        "ollama_cloud",
        "opencode_zen",
    }
    external_possible = external_provider and prefs.privacy_mode == "authorized_escalation"

    endpoint_host: str | None = None
    if settings.ai_provider in {"openai", "openai_compatible"}:
        endpoint_host = urlparse(settings.custom_ai_base_url or settings.openai_base_url).hostname
    elif settings.ai_provider == "gemini":
        endpoint_host = "generativelanguage.googleapis.com"
    elif settings.ai_provider == "openrouter":
        endpoint_host = urlparse(settings.openrouter_base_url).hostname
    elif settings.ai_provider == "ollama_cloud":
        endpoint_host = urlparse(settings.ollama_cloud_base_url).hostname
    elif settings.ai_provider == "opencode_zen":
        endpoint_host = urlparse(settings.opencode_zen_base_url).hostname
    elif settings.ai_provider in {"ollama", "ollama_local"}:
        endpoint_host = urlparse(settings.ollama_endpoint).hostname

    if settings.ai_provider == "rules_only":
        transfer_msg = (
            "Zero external transmission: rules_only mode executes all parsing, extraction, Zero-Loss reconciliation, "
            "and Pint/Z3 proofs locally inside the host process."
        )
    elif settings.ai_provider in {"ollama", "ollama_local"}:
        transfer_msg = (
            f"Local model inference via allowlisted Ollama endpoint ({endpoint_host}). "
            "Models tagged :cloud delegate externally and are blocked in local_only mode."
        )
    elif prefs.privacy_mode == "local_strict":
        transfer_msg = (
            f"External provider '{settings.ai_provider}' is BLOCKED by active privacy_mode='local_strict'. "
            "Switch privacy_mode to 'authorized_escalation' and supply per-run external_data_authorized=true to transmit excerpts."
        )
    else:
        transfer_msg = (
            f"Masked, untrusted-delimited context fragments (never raw PDFs or credentials) may be transmitted to "
            f"allowlisted host '{endpoint_host}' ONLY when external_data_authorized=true is explicitly passed per run."
        )

    return PrivacyDisclosureResponse(
        deployment_mode=settings.deployment_mode,
        auth_mode=settings.auth_mode,
        privacy_mode=prefs.privacy_mode,
        ai_provider=settings.ai_provider,
        ai_model=settings.ai_model,
        external_data_leaving_machine=external_possible,
        external_endpoint_host=endpoint_host,
        external_data_authorized_default=prefs.external_data_authorized_default,
        retention_days=prefs.retention_days,
        allowed_external_ai_hosts=list(settings.allowed_external_ai_hosts),
        allowed_ollama_hosts=list(settings.allowed_ollama_hosts),
        local_only_components=[
            "Uploaded binaries (confined storage_location UUID keys)",
            "Encrypted API credentials (_runtime/runtime_credentials.enc)",
            "Canonical fragments, entities, requirements, ledger & audit_events (DB)",
            "Deterministic Pint/Decimal/Z3 engineering proof checks",
            "Excel, PDF, JSON & clarification export generation",
        ],
        external_transfer_conditions=transfer_msg,
    )


@router.post(
    "/privacy/cleanup",
    response_model=PrivacyCleanupResponse,
    operation_id="runPrivacyCleanup",
)
def trigger_privacy_cleanup(
    request: Request,
    body: PrivacyCleanupRequest,
    principal: AuthPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> PrivacyCleanupResponse:
    """Clean caches, expired sessions, stale temp folders, abandoned uploads, or retention-expired packs."""
    prefs = load_runtime_preferences(settings)
    scope_ws_ids: list[str] | None
    if body.workspace_id:
        require_workspace_access(
            db, principal, body.workspace_id, min_role="owner", request=request
        )
        scope_ws_ids = [body.workspace_id]
    else:
        scope_ws_ids = accessible_workspace_ids(db, principal)

    summary = run_privacy_cleanup(
        db,
        settings=settings,
        workspace_ids=scope_ws_ids,
        retention_days=prefs.retention_days,
        purge_caches=body.purge_caches,
        purge_expired_sessions=(body.purge_expired_sessions and (principal.is_local_single_user or principal.role == "admin")),
        purge_abandoned_uploads=body.purge_abandoned_uploads,
        enforce_retention=body.enforce_retention,
        purge_quarantine=body.purge_quarantine,
        dry_run=body.dry_run,
    )

    record_audit_event(
        db,
        event_type="privacy.cleanup",
        outcome="success",
        workspace_id=body.workspace_id,
        actor=principal,
        resource_type="workspace" if body.workspace_id else "system",
        resource_id=body.workspace_id,
        request=request,
        metadata=summary,
    )
    return PrivacyCleanupResponse(**summary)


@router.get(
    "/audit-events",
    response_model=AuditEventListResponse,
    operation_id="listAuditEvents",
)
def list_audit_events(
    workspace_id: str | None = Query(default=None),
    event_type: str | None = Query(default=None, max_length=64),
    outcome: str | None = Query(default=None, max_length=24),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=30, ge=1, le=100),
    principal: AuthPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
    request: Request = None,  # type: ignore[assignment]
) -> AuditEventListResponse:
    """List workspace-scoped redacted security and privacy audit events."""
    stmt = select(AuditEvent)
    if workspace_id:
        require_workspace_access(db, principal, workspace_id, min_role="viewer", request=request)
        stmt = stmt.where(AuditEvent.workspace_id == workspace_id)
    elif not principal.is_local_single_user and principal.role != "admin":
        allowed = accessible_workspace_ids(db, principal) or []
        stmt = stmt.where(
            or_(
                AuditEvent.workspace_id.in_(allowed or ["__none__"]),
                AuditEvent.actor_user_id == principal.user_id,
            )
        )

    if event_type:
        stmt = stmt.where(AuditEvent.event_type == event_type)
    if outcome:
        stmt = stmt.where(AuditEvent.outcome == outcome)

    stmt = stmt.order_by(AuditEvent.created_at.desc())
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = list(db.scalars(stmt.offset((page - 1) * page_size).limit(page_size)).all())

    return AuditEventListResponse(
        items=[
            AuditEventResponse(
                id=row.id,
                workspace_id=row.workspace_id,
                actor_user_id=row.actor_user_id,
                actor_email=row.actor_email,
                event_type=row.event_type,
                resource_type=row.resource_type,
                resource_id=row.resource_id,
                outcome=row.outcome,
                ip_address=row.ip_address,
                request_id=row.request_id,
                metadata_json=row.metadata_json or {},
                created_at=row.created_at,
            )
            for row in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=math.ceil(total / page_size) if total > 0 else 0,
    )
