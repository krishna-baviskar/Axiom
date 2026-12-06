"""Phase 18 AXIOM Copilot REST and SSE streaming endpoints with RBAC & CSRF protection."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from axiom.api.deps import get_app_settings, get_db
from axiom.api.schemas import (
    CopilotCancelResponse,
    CopilotCapabilitiesResponse,
    CopilotContextResponse,
    CopilotConversationCreateRequest,
    CopilotConversationDetailResponse,
    CopilotConversationDiagnosticsResponse,
    CopilotConversationListResponse,
    CopilotConversationSummaryResponse,
    CopilotConversationUpdateRequest,
    CopilotDiagnosticsResponse,
    CopilotMessageCreateRequest,
    CopilotMessageResponse,
    CopilotMessageTurnResponse,
    CopilotSuggestionsRequest,
    CopilotSuggestionsResponse,
    CopilotUsageResponse,
)
from axiom.copilot.models import (
    CopilotCitation,
    CopilotPageType,
    CopilotScopeMode,
    CopilotToolExecutionSummary,
    CopilotUIAction,
    PageContext,
    ResponseBlock,
)
from axiom.copilot.service import CopilotService
from axiom.core.config import Settings
from axiom.persistence.models import CopilotConversation, CopilotMessage
from axiom.security.auth import (
    AuthPrincipal,
    get_current_principal,
    require_tender_access,
    require_workspace_access,
)

router = APIRouter(prefix="/api/v1/copilot", tags=["copilot"])


def _to_conv_summary(row: CopilotConversation) -> CopilotConversationSummaryResponse:
    return CopilotConversationSummaryResponse(
        id=row.id,
        workspace_id=row.workspace_id,
        tender_pack_id=row.tender_pack_id,
        title=row.title,
        scope_mode=row.scope_mode,
        revision_id=row.revision_id,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _to_msg_response(row: CopilotMessage) -> CopilotMessageResponse:
    return CopilotMessageResponse(
        id=row.id,
        conversation_id=row.conversation_id,
        workspace_id=row.workspace_id,
        tender_pack_id=row.tender_pack_id,
        role="assistant" if row.role == "assistant" else "user",
        content=row.content,
        status=row.status,
        intent=row.intent,
        scope_mode=row.scope_mode,
        applicable_revision=row.applicable_revision,
        revision_warning=row.revision_warning,
        verification_status=row.verification_status,
        blocks=[ResponseBlock.model_validate(b) for b in (row.response_blocks_json or [])],
        citations=[CopilotCitation.model_validate(c) for c in (row.citations_json or [])],
        tool_summaries=[CopilotToolExecutionSummary.model_validate(t) for t in (row.tool_summaries_json or [])],
        actions=[CopilotUIAction.model_validate(a) for a in (row.actions_json or [])],
        assumptions=list(row.assumptions_json or []),
        unresolved_information=list(row.unresolved_json or []),
        suggested_followups=list(row.followups_json or []),
        provider_id=row.provider_id,
        model_id=row.model_id,
        input_tokens=row.input_tokens,
        output_tokens=row.output_tokens,
        estimated_cost_usd=row.estimated_cost_usd,
        created_at=row.created_at,
        completed_at=row.completed_at,
    )


def _enforce_csrf_for_context(
    db: Session,
    principal: AuthPrincipal,
    request: Request,
    *,
    workspace_id: str | None,
    tender_id: str | None,
) -> None:
    if tender_id:
        require_tender_access(db, principal, tender_id, min_role="viewer", request=request)
    elif workspace_id:
        require_workspace_access(db, principal, workspace_id, min_role="viewer", request=request)
    else:
        from axiom.api.routes.ai_gateway import _resolve_authorized_workspace

        _resolve_authorized_workspace(db, principal, None, min_role="viewer", request=request)


@router.post(
    "/conversations",
    response_model=CopilotConversationSummaryResponse,
    operation_id="createCopilotConversation",
)
def create_copilot_conversation(
    body: CopilotConversationCreateRequest,
    request: Request,
    principal: AuthPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> CopilotConversationSummaryResponse:
    _enforce_csrf_for_context(
        db, principal, request, workspace_id=body.workspace_id, tender_id=body.tender_id
    )
    svc = CopilotService(settings, db)
    row = svc.create_conversation(
        principal=principal,
        workspace_id=body.workspace_id,
        tender_id=body.tender_id,
        title=body.title,
        scope_mode=body.scope_mode,
        page_context=body.page_context,
    )
    return _to_conv_summary(row)


@router.get(
    "/conversations",
    response_model=CopilotConversationListResponse,
    operation_id="listCopilotConversations",
)
def list_copilot_conversations(
    workspace_id: str | None = Query(default=None),
    tender_id: str | None = Query(default=None),
    principal: AuthPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> CopilotConversationListResponse:
    svc = CopilotService(settings, db)
    rows = svc.list_conversations(
        principal=principal, workspace_id=workspace_id, tender_id=tender_id
    )
    ws_id = rows[0].workspace_id if rows else (
        workspace_id
        or svc.resolve_context(principal=principal, page_context=PageContext(tender_id=tender_id)).workspace_id
    )
    return CopilotConversationListResponse(
        workspace_id=ws_id,
        items=[_to_conv_summary(r) for r in rows],
        total=len(rows),
    )


@router.get(
    "/conversations/{conversation_id}",
    response_model=CopilotConversationDetailResponse,
    operation_id="getCopilotConversation",
)
def get_copilot_conversation(
    conversation_id: str,
    workspace_id: str | None = Query(default=None),
    principal: AuthPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> CopilotConversationDetailResponse:
    svc = CopilotService(settings, db)
    conv, msgs = svc.get_conversation_detail(
        principal=principal, conversation_id=conversation_id, workspace_id=workspace_id
    )
    return CopilotConversationDetailResponse(
        conversation=_to_conv_summary(conv),
        messages=[_to_msg_response(m) for m in msgs],
    )


@router.patch(
    "/conversations/{conversation_id}",
    response_model=CopilotConversationSummaryResponse,
    operation_id="updateCopilotConversation",
)
def update_copilot_conversation(
    conversation_id: str,
    body: CopilotConversationUpdateRequest,
    request: Request,
    principal: AuthPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> CopilotConversationSummaryResponse:
    _enforce_csrf_for_context(
        db, principal, request, workspace_id=body.workspace_id, tender_id=None
    )
    svc = CopilotService(settings, db)
    conv = svc.update_conversation(
        principal=principal,
        conversation_id=conversation_id,
        workspace_id=body.workspace_id,
        title=body.title,
        scope_mode=body.scope_mode,
    )
    return _to_conv_summary(conv)


@router.delete(
    "/conversations/{conversation_id}",
    response_model=CopilotCancelResponse,
    operation_id="deleteCopilotConversation",
)
def delete_copilot_conversation(
    conversation_id: str,
    request: Request,
    workspace_id: str | None = Query(default=None),
    principal: AuthPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> CopilotCancelResponse:
    _enforce_csrf_for_context(db, principal, request, workspace_id=workspace_id, tender_id=None)
    svc = CopilotService(settings, db)
    svc.delete_conversation(
        principal=principal, conversation_id=conversation_id, workspace_id=workspace_id
    )
    return CopilotCancelResponse(message_id=conversation_id, status="deleted", cancelled=True)


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=CopilotMessageTurnResponse,
    operation_id="postCopilotMessage",
)
def post_copilot_message(
    conversation_id: str,
    body: CopilotMessageCreateRequest,
    request: Request,
    principal: AuthPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> CopilotMessageTurnResponse:
    _enforce_csrf_for_context(
        db,
        principal,
        request,
        workspace_id=body.page_context.workspace_id,
        tender_id=body.page_context.tender_id,
    )
    svc = CopilotService(settings, db)
    msg, env = svc.post_message(
        principal=principal,
        conversation_id=conversation_id,
        question=body.question,
        page_context=body.page_context,
        scope_mode=body.scope_mode,
        preferred_provider=body.preferred_provider,
        preferred_model=body.preferred_model,
        external_data_authorized=body.external_data_authorized,
    )
    return CopilotMessageTurnResponse(
        conversation_id=conversation_id,
        message=_to_msg_response(msg),
        envelope=env,
        stream_url=f"/api/v1/copilot/messages/{msg.id}/stream",
    )


@router.get(
    "/messages/{message_id}/stream",
    operation_id="streamCopilotMessage",
)
def stream_copilot_message(
    message_id: str,
    workspace_id: str | None = Query(default=None),
    after_seq: int = Query(default=0, ge=0),
    principal: AuthPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    svc = CopilotService(settings, db)
    gen = svc.stream_message_events(
        principal=principal,
        message_id=message_id,
        workspace_id=workspace_id,
        after_seq=after_seq,
    )
    return StreamingResponse(gen, media_type="text/event-stream")


@router.post(
    "/messages/{message_id}/cancel",
    response_model=CopilotCancelResponse,
    operation_id="cancelCopilotMessage",
)
def cancel_copilot_message(
    message_id: str,
    request: Request,
    workspace_id: str | None = Query(default=None),
    principal: AuthPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> CopilotCancelResponse:
    _enforce_csrf_for_context(db, principal, request, workspace_id=workspace_id, tender_id=None)
    svc = CopilotService(settings, db)
    msg = svc.cancel_message(principal=principal, message_id=message_id, workspace_id=workspace_id)
    return CopilotCancelResponse(message_id=msg.id, status=msg.status, cancelled=True)


@router.get(
    "/context",
    response_model=CopilotContextResponse,
    operation_id="getCopilotContext",
)
def get_copilot_context(
    route: str = Query(default="/dashboard"),
    page_type: CopilotPageType = Query(default="dashboard"),
    workspace_id: str | None = Query(default=None),
    tender_id: str | None = Query(default=None),
    selected_pump_id: str | None = Query(default=None),
    selected_requirement_id: str | None = Query(default=None),
    selected_evidence_id: str | None = Query(default=None),
    selected_document_id: str | None = Query(default=None),
    selected_finding_id: str | None = Query(default=None),
    scope_mode: CopilotScopeMode | None = Query(default=None),
    principal: AuthPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> CopilotContextResponse:
    svc = CopilotService(settings, db)
    pctx = PageContext(
        route=route,
        page_type=page_type,
        workspace_id=workspace_id,
        tender_id=tender_id,
        selected_pump_id=selected_pump_id,
        selected_requirement_id=selected_requirement_id,
        selected_evidence_id=selected_evidence_id,
        selected_document_id=selected_document_id,
        selected_finding_id=selected_finding_id,
        scope_mode=scope_mode,
    )
    return svc.resolve_context(principal=principal, page_context=pctx, scope_mode=scope_mode)


@router.post(
    "/suggestions",
    response_model=CopilotSuggestionsResponse,
    operation_id="getCopilotSuggestions",
)
def get_copilot_suggestions(
    body: CopilotSuggestionsRequest,
    request: Request,
    principal: AuthPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> CopilotSuggestionsResponse:
    _enforce_csrf_for_context(
        db,
        principal,
        request,
        workspace_id=body.page_context.workspace_id,
        tender_id=body.page_context.tender_id,
    )
    svc = CopilotService(settings, db)
    ctx = svc.resolve_context(
        principal=principal, page_context=body.page_context, scope_mode=body.scope_mode
    )
    sug = svc.suggest(
        principal=principal, page_context=body.page_context, scope_mode=body.scope_mode
    )
    return CopilotSuggestionsResponse(
        workspace_id=ctx.workspace_id, tender_id=ctx.tender_id, suggestions=sug
    )


@router.get(
    "/capabilities",
    response_model=CopilotCapabilitiesResponse,
    operation_id="getCopilotCapabilities",
)
def get_copilot_capabilities(
    workspace_id: str | None = Query(default=None),
    principal: AuthPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> CopilotCapabilitiesResponse:
    svc = CopilotService(settings, db)
    caps = svc.get_capabilities(principal=principal, workspace_id=workspace_id)
    return CopilotCapabilitiesResponse.model_validate(caps)


@router.get(
    "/usage",
    response_model=CopilotUsageResponse,
    operation_id="getCopilotUsage",
)
def get_copilot_usage(
    workspace_id: str | None = Query(default=None),
    tender_id: str | None = Query(default=None),
    principal: AuthPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> CopilotUsageResponse:
    svc = CopilotService(settings, db)
    usage = svc.get_usage(principal=principal, workspace_id=workspace_id, tender_id=tender_id)
    return CopilotUsageResponse.model_validate(usage)


@router.get(
    "/messages/{message_id}/diagnostics",
    response_model=CopilotDiagnosticsResponse,
    operation_id="getCopilotMessageDiagnostics",
)
def get_copilot_message_diagnostics(
    message_id: str,
    workspace_id: str | None = Query(default=None),
    principal: AuthPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> CopilotDiagnosticsResponse:
    svc = CopilotService(settings, db)
    out = svc.get_message_diagnostics(
        principal=principal, message_id=message_id, workspace_id=workspace_id
    )
    return CopilotDiagnosticsResponse.model_validate(out)


@router.get(
    "/conversations/{conversation_id}/diagnostics",
    response_model=CopilotConversationDiagnosticsResponse,
    operation_id="getCopilotConversationDiagnostics",
)
def get_copilot_conversation_diagnostics(
    conversation_id: str,
    workspace_id: str | None = Query(default=None),
    principal: AuthPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> CopilotConversationDiagnosticsResponse:
    svc = CopilotService(settings, db)
    out = svc.get_conversation_diagnostics(
        principal=principal, conversation_id=conversation_id, workspace_id=workspace_id
    )
    return CopilotConversationDiagnosticsResponse.model_validate(out)
