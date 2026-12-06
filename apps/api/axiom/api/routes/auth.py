"""Authentication, secure session cookie, CSRF, and registration routes."""

from __future__ import annotations

import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from axiom.api.deps import get_app_settings, get_db
from axiom.api.schemas import (
    AuthLoginRequest,
    AuthLogoutResponse,
    AuthRegisterRequest,
    AuthSessionResponse,
    AuthenticatedUserResponse,
    WorkspaceResponse,
)
from axiom.core.config import Settings
from axiom.core.errors import (
    AuthenticationError,
    AuthorizationError,
    ConflictError,
    RateLimitError,
    ValidationError,
)
from axiom.persistence.models import User, UserSession, Workspace, WorkspaceMembership
from axiom.security.audit import record_audit_event
from axiom.security.auth import (
    AuthPrincipal,
    accessible_workspace_ids,
    create_signed_bearer_token,
    create_user_session,
    get_current_principal,
    resolve_optional_principal,
)
from axiom.security.passwords import (
    hash_password,
    validate_password_strength,
    verify_password,
)

router = APIRouter(prefix="/api/v1/auth", tags=["authentication"])

_SLUG_CLEAN_RE = re.compile(r"[^a-z0-9]+")


def _slugify(value: str, fallback: str) -> str:
    cleaned = _SLUG_CLEAN_RE.sub("-", value.lower()).strip("-")
    return cleaned[:64] or fallback


def _list_accessible_workspace_responses(db: Session, principal: AuthPrincipal) -> list[WorkspaceResponse]:
    allowed = accessible_workspace_ids(db, principal)
    stmt = select(Workspace).order_by(Workspace.created_at.asc())
    if allowed is not None:
        if not allowed:
            return []
        stmt = stmt.where(Workspace.id.in_(allowed))
    rows = list(db.scalars(stmt).all())
    return [
        WorkspaceResponse(
            id=row.id,
            slug=row.slug,
            name=row.name,
            description=row.description,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )
        for row in rows
    ]


def _set_session_cookie(response: Response, *, request: Request, settings: Settings, raw_token: str) -> None:
    is_https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "").lower() == "https"
    secure_flag = bool(settings.session_cookie_secure or is_https)
    response.set_cookie(
        key=settings.session_cookie_name,
        value=raw_token,
        max_age=settings.session_ttl_minutes * 60,
        httponly=True,
        samesite="lax",
        secure=secure_flag,
        path="/",
    )


def _clear_session_cookie(response: Response, *, request: Request, settings: Settings) -> None:
    is_https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "").lower() == "https"
    secure_flag = bool(settings.session_cookie_secure or is_https)
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        httponly=True,
        samesite="lax",
        secure=secure_flag,
    )


def _enforce_auth_rate_limit(request: Request, settings: Settings, scope: str) -> None:
    limiter = getattr(request.app.state, "auth_rate_limiter", None)
    if limiter is None:
        return
    ip = request.client.host if (request.client and request.client.host) else "unknown"
    allowed, _rem, retry_after = limiter.check(
        f"auth:{scope}:{ip}",
        limit=settings.auth_rate_limit_per_minute,
        window_seconds=60,
    )
    if not allowed:
        raise RateLimitError(
            "Too many authentication attempts. Please retry shortly.",
            details={"retry_after_seconds": retry_after},
        )


@router.get("/session", response_model=AuthSessionResponse, operation_id="getAuthSession")
def get_auth_session(
    request: Request,
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> AuthSessionResponse:
    """Inspect current authentication state without failing unauthenticated SPA boot checks."""
    principal = resolve_optional_principal(request, settings, db, enforce_csrf=False)
    if principal is None:
        return AuthSessionResponse(
            authenticated=False,
            auth_mode=settings.auth_mode,
            deployment_mode=settings.deployment_mode,
            is_local_single_user=False,
            allow_self_registration=settings.allow_self_registration,
            user=None,
            workspaces=[],
        )

    workspaces = _list_accessible_workspace_responses(db, principal)
    return AuthSessionResponse(
        authenticated=True,
        auth_mode=settings.auth_mode,
        deployment_mode=settings.deployment_mode,
        is_local_single_user=principal.is_local_single_user,
        allow_self_registration=settings.allow_self_registration,
        csrf_token=principal.csrf_token,
        user=AuthenticatedUserResponse(
            id=principal.user_id,
            email=principal.email,
            display_name=principal.display_name,
            role=principal.role,
            is_local_single_user=principal.is_local_single_user,
        ),
        workspaces=workspaces,
    )


@router.get("/me", response_model=AuthSessionResponse, operation_id="getCurrentUser")
def get_current_user(
    request: Request,
    principal: AuthPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> AuthSessionResponse:
    """Strictly verified current authenticated session endpoint (401 when unauthenticated)."""
    workspaces = _list_accessible_workspace_responses(db, principal)
    return AuthSessionResponse(
        authenticated=True,
        auth_mode=settings.auth_mode,
        deployment_mode=settings.deployment_mode,
        is_local_single_user=principal.is_local_single_user,
        allow_self_registration=settings.allow_self_registration,
        csrf_token=principal.csrf_token,
        user=AuthenticatedUserResponse(
            id=principal.user_id,
            email=principal.email,
            display_name=principal.display_name,
            role=principal.role,
            is_local_single_user=principal.is_local_single_user,
        ),
        workspaces=workspaces,
    )


@router.post(
    "/register",
    response_model=AuthSessionResponse,
    status_code=status.HTTP_201_CREATED,
    operation_id="registerUser",
)
def register_user(
    request: Request,
    response: Response,
    body: AuthRegisterRequest,
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> AuthSessionResponse:
    """Register a user with scrypt-hashed password, personal isolated workspace, and HttpOnly session."""
    if not settings.allow_self_registration:
        raise AuthorizationError("Self-registration is disabled in this deployment.")

    _enforce_auth_rate_limit(request, settings, "register")
    normalized_email = body.email.strip().lower()
    if "@" not in normalized_email or "." not in normalized_email.split("@", 1)[-1]:
        raise ValidationError("Provide a valid email address.")

    pw_err = validate_password_strength(body.password)
    if pw_err:
        raise ValidationError(pw_err)

    existing = db.scalar(select(User).where(User.email == normalized_email))
    if existing is not None:
        raise ConflictError("An account with this email already exists.")

    existing_count = int(db.scalar(select(func.count()).select_from(User)) or 0)
    assigned_role = "admin" if existing_count == 0 else "sales_engineer"

    user = User(
        email=normalized_email,
        display_name=body.display_name.strip(),
        role=assigned_role,
        is_active=True,
        password_hash=hash_password(body.password),
    )
    db.add(user)
    db.flush()

    ws_label = (body.workspace_name or f"{body.display_name.strip()} Workspace").strip()
    base_slug = _slugify(ws_label, f"ws-{user.id[:8]}")
    slug_candidate = base_slug
    idx = 1
    while db.scalar(select(Workspace).where(Workspace.slug == slug_candidate)) is not None:
        idx += 1
        slug_candidate = f"{base_slug[:56]}-{idx}"

    ws = Workspace(
        slug=slug_candidate,
        name=ws_label[:160],
        description="Isolated user sales engineering workspace",
        owner_user_id=user.id,
    )
    db.add(ws)
    db.flush()

    db.add(WorkspaceMembership(workspace_id=ws.id, user_id=user.id, role="owner"))
    db.commit()
    db.refresh(user)
    db.refresh(ws)

    raw_token, sess = create_user_session(db, user=user, settings=settings, request=request)
    if settings.auth_mode == "local_session":
        _set_session_cookie(response, request=request, settings=settings, raw_token=raw_token)

    access_token = (
        create_signed_bearer_token(user=user, settings=settings)
        if settings.auth_mode == "bearer_token"
        else None
    )

    principal = AuthPrincipal(
        is_authenticated=True,
        is_local_single_user=False,
        auth_mode=settings.auth_mode,
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        role=user.role,
        csrf_token=sess.csrf_token,
        session_id=sess.id,
        via_cookie=(settings.auth_mode == "local_session"),
    )
    record_audit_event(
        db,
        event_type="auth.register",
        outcome="success",
        workspace_id=ws.id,
        actor=principal,
        resource_type="user",
        resource_id=user.id,
        request=request,
        metadata={"role": user.role},
    )

    return AuthSessionResponse(
        authenticated=True,
        auth_mode=settings.auth_mode,
        deployment_mode=settings.deployment_mode,
        is_local_single_user=False,
        allow_self_registration=settings.allow_self_registration,
        csrf_token=sess.csrf_token if settings.auth_mode != "bearer_token" else None,
        access_token=access_token,
        expires_at=sess.expires_at,
        user=AuthenticatedUserResponse(
            id=user.id,
            email=user.email,
            display_name=user.display_name,
            role=user.role,
            is_local_single_user=False,
        ),
        workspaces=[
            WorkspaceResponse(
                id=ws.id,
                slug=ws.slug,
                name=ws.name,
                description=ws.description,
                created_at=ws.created_at,
                updated_at=ws.updated_at,
            )
        ],
    )


@router.post("/login", response_model=AuthSessionResponse, operation_id="loginUser")
def login_user(
    request: Request,
    response: Response,
    body: AuthLoginRequest,
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> AuthSessionResponse:
    """Authenticate with email + password and issue an HttpOnly session cookie or bearer token."""
    _enforce_auth_rate_limit(request, settings, "login")
    normalized_email = body.email.strip().lower()
    user = db.scalar(select(User).where(User.email == normalized_email))
    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        record_audit_event(
            db,
            event_type="auth.login_failed",
            outcome="denied",
            actor_email=normalized_email,
            resource_type="user",
            resource_id=user.id if user else None,
            request=request,
        )
        raise AuthenticationError("Invalid email or password.")

    raw_token, sess = create_user_session(db, user=user, settings=settings, request=request)
    if settings.auth_mode != "bearer_token":
        _set_session_cookie(response, request=request, settings=settings, raw_token=raw_token)

    access_token = (
        create_signed_bearer_token(user=user, settings=settings)
        if settings.auth_mode == "bearer_token"
        else None
    )

    principal = AuthPrincipal(
        is_authenticated=True,
        is_local_single_user=False,
        auth_mode=settings.auth_mode,
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        role=user.role,
        csrf_token=sess.csrf_token,
        session_id=sess.id,
        via_cookie=(settings.auth_mode != "bearer_token"),
    )
    record_audit_event(
        db,
        event_type="auth.login",
        outcome="success",
        actor=principal,
        resource_type="user_session",
        resource_id=sess.id,
        request=request,
    )

    return AuthSessionResponse(
        authenticated=True,
        auth_mode=settings.auth_mode,
        deployment_mode=settings.deployment_mode,
        is_local_single_user=False,
        allow_self_registration=settings.allow_self_registration,
        csrf_token=sess.csrf_token if settings.auth_mode != "bearer_token" else None,
        access_token=access_token,
        expires_at=sess.expires_at,
        user=AuthenticatedUserResponse(
            id=user.id,
            email=user.email,
            display_name=user.display_name,
            role=user.role,
            is_local_single_user=False,
        ),
        workspaces=_list_accessible_workspace_responses(db, principal),
    )


@router.post("/logout", response_model=AuthLogoutResponse, operation_id="logoutUser")
def logout_user(
    request: Request,
    response: Response,
    principal: AuthPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> AuthLogoutResponse:
    """Revoke active session token in DB and clear HttpOnly session cookie."""
    if principal.session_id:
        sess = db.get(UserSession, principal.session_id)
        if sess is not None and sess.revoked_at is None:
            sess.revoked_at = datetime.now(timezone.utc)
            db.commit()

    _clear_session_cookie(response, request=request, settings=settings)
    if not principal.is_local_single_user:
        record_audit_event(
            db,
            event_type="auth.logout",
            outcome="success",
            actor=principal,
            resource_type="user_session",
            resource_id=principal.session_id,
            request=request,
        )
    return AuthLogoutResponse(logged_out=True)
