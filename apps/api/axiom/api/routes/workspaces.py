"""Workspace and tender pack management routes with strict server-side authorization."""

from __future__ import annotations

import math

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from axiom.api.deps import get_db
from axiom.api.schemas import (
    TenderPackCreateRequest,
    TenderPackListResponse,
    TenderPackResponse,
    WorkspaceCreateRequest,
    WorkspaceListResponse,
    WorkspaceMemberAddRequest,
    WorkspaceMemberListResponse,
    WorkspaceMemberResponse,
    WorkspaceResponse,
)
from axiom.core.errors import NotFoundError
from axiom.persistence.models import User, Workspace, WorkspaceMembership
from axiom.persistence.repositories import (
    SqlAlchemyTenderPackRepository,
    SqlAlchemyWorkspaceRepository,
    TenderDataRepository,
)
from axiom.security.audit import record_audit_event
from axiom.security.auth import (
    AuthPrincipal,
    accessible_workspace_ids,
    ensure_workspace_membership,
    get_current_principal,
    require_workspace_access,
)

router = APIRouter(prefix="/api/v1/workspaces", tags=["workspaces"])


@router.get("", response_model=WorkspaceListResponse, operation_id="listWorkspaces")
def list_workspaces(
    principal: AuthPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> WorkspaceListResponse:
    repo = SqlAlchemyWorkspaceRepository(db)
    allowed = accessible_workspace_ids(db, principal)
    rows = repo.list_workspaces()
    if allowed is not None:
        allowed_set = set(allowed)
        rows = [row for row in rows if row.id in allowed_set]
    return WorkspaceListResponse(
        items=[
            WorkspaceResponse(
                id=row.id,
                slug=row.slug,
                name=row.name,
                description=row.description,
                created_at=row.created_at,
                updated_at=row.updated_at,
            )
            for row in rows
        ],
        total=len(rows),
    )


@router.post(
    "",
    response_model=WorkspaceResponse,
    status_code=status.HTTP_201_CREATED,
    operation_id="createWorkspace",
)
def create_workspace(
    request: Request,
    body: WorkspaceCreateRequest,
    principal: AuthPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> WorkspaceResponse:
    repo = SqlAlchemyWorkspaceRepository(db)
    row = repo.create(slug=body.slug, name=body.name, description=body.description)
    if principal.user_id:
        row.owner_user_id = principal.user_id
        db.commit()
        db.refresh(row)
        ensure_workspace_membership(db, workspace_id=row.id, user_id=principal.user_id, role="owner")

    record_audit_event(
        db,
        event_type="workspace.created",
        outcome="success",
        workspace_id=row.id,
        actor=principal,
        resource_type="workspace",
        resource_id=row.id,
        request=request,
        metadata={"slug": row.slug},
    )
    return WorkspaceResponse(
        id=row.id,
        slug=row.slug,
        name=row.name,
        description=row.description,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.get("/{workspace_id}", response_model=WorkspaceResponse, operation_id="getWorkspace")
def get_workspace(
    workspace_id: str,
    request: Request,
    principal: AuthPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> WorkspaceResponse:
    row: Workspace = require_workspace_access(
        db, principal, workspace_id, min_role="viewer", request=request
    )
    return WorkspaceResponse(
        id=row.id,
        slug=row.slug,
        name=row.name,
        description=row.description,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.get(
    "/{workspace_id}/members",
    response_model=WorkspaceMemberListResponse,
    operation_id="listWorkspaceMembers",
)
def list_workspace_members(
    workspace_id: str,
    request: Request,
    principal: AuthPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> WorkspaceMemberListResponse:
    require_workspace_access(db, principal, workspace_id, min_role="viewer", request=request)
    rows = list(
        db.scalars(
            select(WorkspaceMembership)
            .where(WorkspaceMembership.workspace_id == workspace_id)
            .order_by(WorkspaceMembership.created_at.asc())
        ).all()
    )
    user_map = {
        u.id: u
        for u in db.scalars(select(User).where(User.id.in_([r.user_id for r in rows] or ["__none__"]))).all()
    }
    return WorkspaceMemberListResponse(
        workspace_id=workspace_id,
        items=[
            WorkspaceMemberResponse(
                id=r.id,
                workspace_id=r.workspace_id,
                user_id=r.user_id,
                email=user_map[r.user_id].email if r.user_id in user_map else "",
                display_name=user_map[r.user_id].display_name if r.user_id in user_map else r.user_id,
                role=r.role,
                created_at=r.created_at,
            )
            for r in rows
        ],
    )


@router.post(
    "/{workspace_id}/members",
    response_model=WorkspaceMemberResponse,
    status_code=status.HTTP_201_CREATED,
    operation_id="addWorkspaceMember",
)
def add_workspace_member(
    workspace_id: str,
    request: Request,
    body: WorkspaceMemberAddRequest,
    principal: AuthPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> WorkspaceMemberResponse:
    require_workspace_access(db, principal, workspace_id, min_role="owner", request=request)
    target_user = db.scalar(select(User).where(User.email == body.email.strip().lower()))
    if target_user is None:
        raise NotFoundError("Target user email was not found.", details={"email": body.email.strip().lower()})

    existing = db.scalar(
        select(WorkspaceMembership).where(
            WorkspaceMembership.workspace_id == workspace_id,
            WorkspaceMembership.user_id == target_user.id,
        )
    )
    if existing is None:
        existing = WorkspaceMembership(
            workspace_id=workspace_id,
            user_id=target_user.id,
            role=body.role,
        )
        db.add(existing)
    else:
        existing.role = body.role
    db.commit()
    db.refresh(existing)

    record_audit_event(
        db,
        event_type="workspace.member_updated",
        outcome="success",
        workspace_id=workspace_id,
        actor=principal,
        resource_type="user",
        resource_id=target_user.id,
        request=request,
        metadata={"role": body.role},
    )
    return WorkspaceMemberResponse(
        id=existing.id,
        workspace_id=existing.workspace_id,
        user_id=existing.user_id,
        email=target_user.email,
        display_name=target_user.display_name,
        role=existing.role,
        created_at=existing.created_at,
    )


@router.get(
    "/{workspace_id}/tenders",
    response_model=TenderPackListResponse,
    operation_id="listWorkspaceTenders",
)
def list_workspace_tenders(
    workspace_id: str,
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    principal: AuthPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> TenderPackListResponse:
    require_workspace_access(db, principal, workspace_id, min_role="viewer", request=request)
    data_repo = TenderDataRepository(db)
    rows, total = data_repo.list_tenders(workspace_id=workspace_id, page=page, page_size=page_size)
    return TenderPackListResponse(
        items=[
            TenderPackResponse(
                id=row.id,
                workspace_id=row.workspace_id,
                title=row.title,
                tender_reference=row.tender_reference,
                client_name=row.client_name,
                currency=row.currency,
                status=row.status,
                processing_profile=row.processing_profile,
                document_count=data_repo.count_pack_documents(row.id),
                created_at=row.created_at,
                updated_at=row.updated_at,
            )
            for row in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=math.ceil(total / page_size) if total > 0 else 0,
    )


@router.post(
    "/{workspace_id}/tenders",
    response_model=TenderPackResponse,
    status_code=status.HTTP_201_CREATED,
    operation_id="createWorkspaceTender",
)
def create_workspace_tender(
    workspace_id: str,
    request: Request,
    body: TenderPackCreateRequest,
    principal: AuthPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> TenderPackResponse:
    require_workspace_access(db, principal, workspace_id, min_role="editor", request=request)
    pack_repo = SqlAlchemyTenderPackRepository(db)
    row = pack_repo.create(
        workspace_id=workspace_id,
        title=body.title,
        tender_reference=body.tender_reference,
        client_name=body.client_name,
        currency=body.currency,
        processing_profile=body.processing_profile,
    )
    if principal.user_id:
        row.created_by_user_id = principal.user_id
        db.commit()
        db.refresh(row)
    record_audit_event(
        db,
        event_type="tender.created",
        outcome="success",
        workspace_id=workspace_id,
        actor=principal,
        resource_type="tender_pack",
        resource_id=row.id,
        request=request,
        metadata={"profile": row.processing_profile},
    )
    return TenderPackResponse(
        id=row.id,
        workspace_id=row.workspace_id,
        title=row.title,
        tender_reference=row.tender_reference,
        client_name=row.client_name,
        currency=row.currency,
        status=row.status,
        processing_profile=row.processing_profile,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )
