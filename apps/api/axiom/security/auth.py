"""Authentication, HttpOnly session management, CSRF checks, and workspace authorization."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from axiom.api.deps import get_app_settings, get_db
from axiom.core.config import Settings
from axiom.core.errors import AuthenticationError, AuthorizationError, CsrfError, NotFoundError
from axiom.persistence.models import (
    TenderPack,
    User,
    UserSession,
    Workspace,
    WorkspaceMembership,
)
from axiom.security.audit import record_audit_event
from axiom.security.passwords import (
    derive_csrf_token,
    generate_opaque_token,
    hash_session_token,
)

_ROLE_RANK = {"viewer": 1, "editor": 2, "owner": 3}
_STATE_CHANGING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


@dataclass(frozen=True, slots=True)
class AuthPrincipal:
    """Resolved request identity carrying workspace scope boundaries."""

    is_authenticated: bool
    is_local_single_user: bool
    auth_mode: str
    user_id: str | None
    email: str | None
    display_name: str
    role: str
    csrf_token: str | None = None
    session_id: str | None = None
    via_cookie: bool = False


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def create_user_session(
    db: Session,
    *,
    user: User,
    settings: Settings,
    request: Request | None = None,
) -> tuple[str, UserSession]:
    """Create a database-backed opaque session and return `(raw_cookie_token, UserSession)`."""
    raw_token = generate_opaque_token(32)
    token_hash = hash_session_token(raw_token)
    csrf_token = derive_csrf_token(token_hash, settings.auth_token_secret.get_secret_value())
    now = _utcnow()
    expires_at = now + timedelta(minutes=settings.session_ttl_minutes)
    ua = request.headers.get("User-Agent", "")[:255] if request else None
    ip = request.client.host[:64] if (request and request.client and request.client.host) else None

    session_row = UserSession(
        user_id=user.id,
        token_hash=token_hash,
        csrf_token=csrf_token,
        expires_at=expires_at,
        last_seen_at=now,
        ip_hint=ip,
        user_agent_hint=ua,
    )
    db.add(session_row)
    db.commit()
    db.refresh(session_row)
    return raw_token, session_row


def create_signed_bearer_token(*, user: User, settings: Settings, ttl_minutes: int | None = None) -> str:
    """Create a short-lived HMAC-SHA256 bearer token for CLI / programmatic integration."""
    exp_dt = _utcnow() + timedelta(minutes=ttl_minutes or settings.session_ttl_minutes)
    payload = {
        "sub": user.id,
        "email": user.email,
        "exp": int(exp_dt.timestamp()),
    }
    raw_payload = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8")).decode("ascii").rstrip("=")
    secret = settings.auth_token_secret.get_secret_value().encode("utf-8")
    sig = base64.urlsafe_b64encode(
        hmac.new(secret, raw_payload.encode("ascii"), hashlib.sha256).digest()
    ).decode("ascii").rstrip("=")
    return f"axm1.{raw_payload}.{sig}"


def _verify_signed_bearer_token(token: str, settings: Settings) -> str | None:
    parts = token.split(".")
    if len(parts) != 3 or parts[0] != "axm1":
        return None
    raw_payload, provided_sig = parts[1], parts[2]
    secret = settings.auth_token_secret.get_secret_value().encode("utf-8")
    if not secret:
        return None
    expected_sig = base64.urlsafe_b64encode(
        hmac.new(secret, raw_payload.encode("ascii"), hashlib.sha256).digest()
    ).decode("ascii").rstrip("=")
    if not hmac.compare_digest(provided_sig, expected_sig):
        return None
    try:
        padded = raw_payload + ("=" * ((4 - len(raw_payload) % 4) % 4))
        decoded = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        exp = int(decoded.get("exp") or 0)
        if exp <= int(_utcnow().timestamp()):
            return None
        return str(decoded.get("sub") or "") or None
    except Exception:
        return None


def resolve_optional_principal(
    request: Request,
    settings: Settings,
    db: Session,
    *,
    enforce_csrf: bool = True,
) -> AuthPrincipal | None:
    """Resolve authenticated principal from cookie/bearer header, or local single-user mode."""
    if settings.auth_mode == "disabled":
        return AuthPrincipal(
            is_authenticated=True,
            is_local_single_user=True,
            auth_mode="disabled",
            user_id=None,
            email=None,
            display_name="Local Sales Engineer",
            role="admin",
            csrf_token=None,
            session_id=None,
            via_cookie=False,
        )

    auth_header = request.headers.get("Authorization", "").strip()
    bearer_token = ""
    if auth_header.lower().startswith("bearer "):
        bearer_token = auth_header[7:].strip()

    if bearer_token:
        # Either DB-backed opaque session token or signed axm1 bearer token
        sub_id = _verify_signed_bearer_token(bearer_token, settings)
        if sub_id:
            user = db.get(User, sub_id)
            if user and user.is_active:
                return AuthPrincipal(
                    is_authenticated=True,
                    is_local_single_user=False,
                    auth_mode=settings.auth_mode,
                    user_id=user.id,
                    email=user.email,
                    display_name=user.display_name,
                    role=user.role,
                    csrf_token=None,
                    session_id=None,
                    via_cookie=False,
                )
            return None

        token_hash = hash_session_token(bearer_token)
        sess = db.scalar(select(UserSession).where(UserSession.token_hash == token_hash))
        if sess and sess.revoked_at is None and _as_utc(sess.expires_at) > _utcnow():
            user = db.get(User, sess.user_id)
            if user and user.is_active:
                return AuthPrincipal(
                    is_authenticated=True,
                    is_local_single_user=False,
                    auth_mode=settings.auth_mode,
                    user_id=user.id,
                    email=user.email,
                    display_name=user.display_name,
                    role=user.role,
                    csrf_token=sess.csrf_token,
                    session_id=sess.id,
                    via_cookie=False,
                )
        return None

    cookie_val = (request.cookies.get(settings.session_cookie_name) or "").strip()
    if not cookie_val or settings.auth_mode == "bearer_token":
        return None

    token_hash = hash_session_token(cookie_val)
    sess = db.scalar(select(UserSession).where(UserSession.token_hash == token_hash))
    if sess is None or sess.revoked_at is not None or _as_utc(sess.expires_at) <= _utcnow():
        return None

    user = db.get(User, sess.user_id)
    if user is None or not user.is_active:
        return None

    if enforce_csrf and request.method.upper() in _STATE_CHANGING_METHODS:
        header_csrf = (request.headers.get("X-CSRF-Token") or "").strip()
        if not header_csrf or not hmac.compare_digest(header_csrf, sess.csrf_token):
            record_audit_event(
                db,
                event_type="auth.csrf_denied",
                outcome="denied",
                actor_user_id=user.id,
                actor_email=user.email,
                resource_type="http_request",
                resource_id=request.url.path,
                request=request,
                metadata={"method": request.method},
            )
            raise CsrfError(
                "Missing or invalid X-CSRF-Token header for cookie-authenticated mutation.",
                details={"method": request.method},
            )

    now = _utcnow()
    if (now - _as_utc(sess.last_seen_at)).total_seconds() >= 60:
        sess.last_seen_at = now
        db.commit()

    return AuthPrincipal(
        is_authenticated=True,
        is_local_single_user=False,
        auth_mode=settings.auth_mode,
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        role=user.role,
        csrf_token=sess.csrf_token,
        session_id=sess.id,
        via_cookie=True,
    )


def get_current_principal(
    request: Request,
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> AuthPrincipal:
    """Enforce active authentication unless running in explicit local single-user mode."""
    principal = resolve_optional_principal(request, settings, db, enforce_csrf=True)
    if principal is None:
        raise AuthenticationError(
            "Authentication required. Sign in to obtain a session or provide a bearer token."
        )
    return principal


def require_admin_or_local(
    request: Request,
    principal: AuthPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> AuthPrincipal:
    """Restrict system-wide provider configuration and secret management to admins or local single-user mode."""
    if principal.is_local_single_user or principal.role == "admin":
        return principal
    record_audit_event(
        db,
        event_type="authz.admin_denied",
        outcome="denied",
        actor=principal,
        resource_type="settings",
        resource_id=request.url.path,
        request=request,
    )
    raise AuthorizationError("Administrator role is required to inspect or modify system settings.")


def accessible_workspace_ids(db: Session, principal: AuthPrincipal) -> list[str] | None:
    """Return authorized workspace IDs for `principal`, or `None` for unrestricted local single-user mode."""
    if principal.is_local_single_user:
        return None
    if not principal.user_id:
        return []
    member_ids = set(
        db.scalars(
            select(WorkspaceMembership.workspace_id).where(
                WorkspaceMembership.user_id == principal.user_id
            )
        ).all()
    )
    owned_ids = set(
        db.scalars(
            select(Workspace.id).where(Workspace.owner_user_id == principal.user_id)
        ).all()
    )
    return sorted(member_ids | owned_ids)


def ensure_workspace_membership(
    db: Session,
    *,
    workspace_id: str,
    user_id: str,
    role: Literal["viewer", "editor", "owner"] = "owner",
) -> None:
    """Ensure a user membership row exists cleanly for the target workspace."""
    existing = db.scalar(
        select(WorkspaceMembership).where(
            WorkspaceMembership.workspace_id == workspace_id,
            WorkspaceMembership.user_id == user_id,
        )
    )
    if existing is None:
        db.add(WorkspaceMembership(workspace_id=workspace_id, user_id=user_id, role=role))
        db.commit()


def require_workspace_access(
    db: Session,
    principal: AuthPrincipal,
    workspace_id: str,
    *,
    min_role: Literal["viewer", "editor", "owner"] = "viewer",
    request: Request | None = None,
) -> Workspace:
    """Verify workspace existence and caller membership/role boundary."""
    ws = db.get(Workspace, workspace_id)
    if ws is None:
        raise NotFoundError("Workspace not found.", details={"workspace_id": workspace_id})
    if principal.is_local_single_user:
        return ws

    membership = (
        db.scalar(
            select(WorkspaceMembership).where(
                WorkspaceMembership.workspace_id == workspace_id,
                WorkspaceMembership.user_id == principal.user_id,
            )
        )
        if principal.user_id
        else None
    )
    effective_role: str | None = None
    if membership is not None:
        effective_role = membership.role
    elif principal.user_id and ws.owner_user_id == principal.user_id:
        effective_role = "owner"

    if effective_role is None or _ROLE_RANK.get(effective_role, 0) < _ROLE_RANK.get(min_role, 1):
        record_audit_event(
            db,
            event_type="authz.workspace_denied",
            outcome="denied",
            workspace_id=workspace_id,
            actor=principal,
            resource_type="workspace",
            resource_id=workspace_id,
            request=request,
            metadata={"required_role": min_role, "caller_role": effective_role or "none"},
        )
        raise AuthorizationError(
            "Access denied for target workspace.",
            details={"workspace_id": workspace_id},
        )
    return ws


def require_tender_access(
    db: Session,
    principal: AuthPrincipal,
    tender_id: str,
    *,
    min_role: Literal["viewer", "editor", "owner"] = "viewer",
    request: Request | None = None,
) -> TenderPack:
    """Enforce workspace ownership authorization for every tender-scoped endpoint."""
    pack = db.get(TenderPack, tender_id)
    if pack is None:
        raise NotFoundError("Tender pack not found.", details={"tender_id": tender_id})
    require_workspace_access(
        db,
        principal,
        pack.workspace_id,
        min_role=min_role,
        request=request,
    )
    return pack


def enforce_tender_scope_and_auth(
    request: Request,
    principal: AuthPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> AuthPrincipal:
    """Router dependency enforcing auth, CSRF, and workspace ownership across all tender endpoints."""
    request.state.principal = principal
    tender_id = request.path_params.get("tender_id")
    if isinstance(tender_id, str) and tender_id:
        min_role: Literal["viewer", "editor", "owner"] = (
            "editor" if request.method.upper() in _STATE_CHANGING_METHODS else "viewer"
        )
        require_tender_access(db, principal, tender_id, min_role=min_role, request=request)
    return principal
