"""Phase 17 Universal AI Gateway REST API routes with workspace RBAC, CSRF protection & secret masking."""

from __future__ import annotations

import math

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from axiom.api.deps import get_app_settings, get_db
from axiom.api.schemas import (
    AIBudgetResponse,
    AIBudgetUpdateRequest,
    AIExecutionTraceListResponse,
    AIProviderUsageBreakdown,
    AIRoutingResponse,
    AIRoutingUpdateRequest,
    AIUsageSummaryResponse,
    ProviderCredentialUpdateRequest,
    ProviderHealthDetailResponse,
    ProviderListResponse,
    ProviderModelsResponse,
    ProviderSummaryResponse,
    TaskCapabilityMetaResponse,
)
from axiom.core.config import Settings
from axiom.persistence.models import AIProviderHealthSnapshot, AIUsageRecord
from axiom.persistence.repositories import SqlAlchemyWorkspaceRepository
from axiom.providers.capability_registry import TASK_REQUIREMENTS
from axiom.providers.circuit_breaker import get_global_circuit_registry
from axiom.providers.connection_tester import run_provider_connection_test
from axiom.providers.contracts import (
    ALL_PROVIDER_IDS,
    ExecutionTraceEntry,
    ProviderHealthRecord,
    ProviderId,
    ProviderTestResult,
    RoutingPolicyConfig,
)
from axiom.providers.credential_store import (
    delete_provider_credential,
    get_provider_credential_status,
    set_provider_secret,
)
from axiom.providers.gateway import (
    build_preset_policy,
    load_routing_policy,
    save_routing_policy,
    validate_routing_warnings,
)
from axiom.providers.model_discovery import ModelFilter, get_global_catalog_cache
from axiom.providers.privacy_policy import PROVIDER_PRIVACY_DISCLOSURES, stamp_consent
from axiom.providers.provider_health import get_provider_health
from axiom.providers.registry import ProviderRegistry
from axiom.security.audit import record_audit_event
from axiom.security.auth import AuthPrincipal, accessible_workspace_ids, get_current_principal, require_workspace_access
from axiom.security.network import validate_provider_endpoint

router = APIRouter(prefix="/api/v1", tags=["ai-gateway"])

_PROVIDER_DISPLAY_NAMES: dict[ProviderId, str] = {
    "ollama_local": "Local Ollama",
    "ollama_cloud": "Ollama Cloud API",
    "openrouter": "OpenRouter",
    "opencode_zen": "OpenCode Zen",
    "gemini": "Google Gemini",
    "openai_compatible": "OpenAI-Compatible",
}


def _resolve_authorized_workspace(
    db: Session,
    principal: AuthPrincipal,
    requested_workspace_id: str | None,
    *,
    min_role: str = "viewer",
    request: Request | None = None,
) -> str:
    if requested_workspace_id:
        require_workspace_access(db, principal, requested_workspace_id, min_role=min_role, request=request)
        return requested_workspace_id

    allowed = accessible_workspace_ids(db, principal)
    if allowed:
        ws_id = allowed[0]
        require_workspace_access(db, principal, ws_id, min_role=min_role, request=request)
        return ws_id

    repo = SqlAlchemyWorkspaceRepository(db)
    existing = repo.list_workspaces()
    if existing:
        ws = existing[0]
    else:
        ws = repo.get_by_slug("default") or repo.create(
            slug="default",
            name="Default Engineering Workspace",
            description="Local AXIOM engineering workspace",
        )
    require_workspace_access(db, principal, ws.id, min_role=min_role, request=request)
    return ws.id


def _default_base_url(settings: Settings, pid: ProviderId, policy: RoutingPolicyConfig) -> str:
    override = policy.provider_base_urls.get(pid)
    if override:
        return override
    if pid == "ollama_local":
        return (
            settings.ollama_endpoint
            if settings.ollama_endpoint != "http://127.0.0.1:11434"
            else settings.ollama_local_base_url
        )
    if pid == "ollama_cloud":
        return settings.ollama_cloud_base_url
    if pid == "openrouter":
        return settings.openrouter_base_url
    if pid == "opencode_zen":
        return settings.opencode_zen_base_url
    if pid == "gemini":
        return "https://generativelanguage.googleapis.com/v1beta"
    return settings.custom_ai_base_url.strip() or settings.openai_base_url


def _build_provider_summary(
    db: Session,
    settings: Settings,
    *,
    workspace_id: str,
    pid: ProviderId,
    policy: RoutingPolicyConfig,
) -> ProviderSummaryResponse:
    configured, masked, source = get_provider_credential_status(settings, pid, workspace_id=workspace_id)
    base_url = _default_base_url(settings, pid, policy)
    default_model = policy.provider_default_models.get(pid) or (
        settings.ai_model if pid in {"ollama_local", "openai_compatible"} else ""
    )
    if not default_model:
        default_model = {
            "openrouter": "auto:free",
            "ollama_cloud": "qwen3-coder:480b",
            "opencode_zen": "big-pickle",
            "gemini": "gemini-2.5-flash",
            "ollama_local": settings.ai_model,
            "openai_compatible": "gpt-4o-mini",
        }[pid]

    health_rec = get_provider_health(pid)
    db_snap = db.scalar(
        select(AIProviderHealthSnapshot).where(
            AIProviderHealthSnapshot.workspace_id == workspace_id,
            AIProviderHealthSnapshot.provider_id == pid,
            AIProviderHealthSnapshot.model_id == "__provider__",
        )
    )
    if db_snap is not None and health_rec.last_checked_at is None:
        health_rec = ProviderHealthRecord(
            provider_id=pid,
            model_id="__provider__",
            health_state=db_snap.health_state,  # type: ignore[arg-type]
            consecutive_failures=db_snap.consecutive_failures,
            cooldown_seconds_remaining=0.0,
            last_latency_ms=db_snap.last_latency_ms,
            last_error_code=db_snap.last_error_code,
            last_checked_at=db_snap.last_checked_at.isoformat() if db_snap.last_checked_at else None,
        )

    connected_verified = bool(health_rec.last_checked_at is not None and health_rec.health_state == "healthy")
    disc_count = 0
    cache_key = (workspace_id, pid, base_url.rstrip("/"))
    catalog_cache = get_global_catalog_cache()
    if cache_key in catalog_cache._entries:
        disc_count = len(catalog_cache._entries[cache_key][1])

    consent_rec = policy.provider_consents.get(pid)
    privacy_info = PROVIDER_PRIVACY_DISCLOSURES[pid]
    return ProviderSummaryResponse(
        provider_id=pid,
        display_name=_PROVIDER_DISPLAY_NAMES[pid],
        locality="local" if pid == "ollama_local" else "external_cloud",
        is_truly_local=(pid == "ollama_local"),
        enabled=bool(policy.enabled_providers.get(pid, True)),
        base_url=base_url,
        default_model=default_model,
        configured=configured,
        masked_api_key=masked,
        credential_source=source,
        connected_verified=connected_verified,
        health_state=health_rec.health_state,
        consecutive_failures=health_rec.consecutive_failures,
        cooldown_seconds_remaining=health_rec.cooldown_seconds_remaining,
        last_latency_ms=health_rec.last_latency_ms,
        last_error_code=health_rec.last_error_code,
        last_checked_at=health_rec.last_checked_at,
        discovered_models_count=disc_count,
        requires_consent=(pid != "ollama_local"),
        consent_authorized=(pid == "ollama_local") or bool(consent_rec and consent_rec.authorized),
        privacy_notice=privacy_info["third_party_infrastructure_notice"],
    )


def _task_catalog_items() -> list[TaskCapabilityMetaResponse]:
    return [
        TaskCapabilityMetaResponse(
            task_type=t.value,
            description=meta.description,
            requires_json_schema=meta.requires_json_schema,
            requires_vision=meta.requires_vision,
            min_context_window=meta.min_context_window,
            deterministic_bypass_eligible=meta.deterministic_bypass_eligible,
            min_reliability_tier=meta.min_reliability_tier,
        )
        for t, meta in TASK_REQUIREMENTS.items()
    ]


@router.get("/providers", response_model=ProviderListResponse, operation_id="listAIProviders")
def list_ai_providers(
    request: Request,
    workspace_id: str | None = Query(default=None),
    principal: AuthPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> ProviderListResponse:
    """List all 6 mandatory AI Gateway providers with masked credential status and real health."""
    ws_id = _resolve_authorized_workspace(db, principal, workspace_id, min_role="viewer", request=request)
    policy = load_routing_policy(settings, workspace_id=ws_id, db=db)
    return ProviderListResponse(
        workspace_id=ws_id,
        providers=[
            _build_provider_summary(db, settings, workspace_id=ws_id, pid=pid, policy=policy)
            for pid in ALL_PROVIDER_IDS
        ],
    )


@router.get(
    "/providers/{provider_id}/models",
    response_model=ProviderModelsResponse,
    operation_id="discoverProviderModels",
)
def discover_provider_models(
    provider_id: ProviderId,
    request: Request,
    workspace_id: str | None = Query(default=None),
    free_only: bool = Query(default=False),
    paid_only: bool = Query(default=False),
    supports_vision: bool | None = Query(default=None),
    supports_json_schema: bool | None = Query(default=None),
    min_context_window: int | None = Query(default=None, ge=1),
    truly_local_only: bool = Query(default=False),
    search: str | None = Query(default=None, max_length=128),
    refresh: bool = Query(default=False),
    principal: AuthPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> ProviderModelsResponse:
    """Dynamically discover models & pricing/capabilities for a provider with filter flags."""
    ws_id = _resolve_authorized_workspace(db, principal, workspace_id, min_role="viewer", request=request)
    policy = load_routing_policy(settings, workspace_id=ws_id, db=db)
    base_url = _default_base_url(settings, provider_id, policy)
    flt = ModelFilter(
        free_only=free_only,
        paid_only=paid_only,
        supports_vision=supports_vision,
        supports_json_schema=supports_json_schema,
        min_context_window=min_context_window,
        truly_local_only=truly_local_only,
        search=search,
    )
    try:
        adapter = ProviderRegistry.resolve_adapter(settings, provider_id, workspace_id=ws_id, policy=policy)
        models = get_global_catalog_cache().discover(
            workspace_id=ws_id,
            provider_id=provider_id,
            base_url=base_url,
            adapter=adapter,
            refresh=refresh,
            flt=flt,
        )
        return ProviderModelsResponse(
            workspace_id=ws_id,
            provider_id=provider_id,
            models=models,
            total=len(models),
        )
    except Exception as exc:
        return ProviderModelsResponse(
            workspace_id=ws_id,
            provider_id=provider_id,
            models=[],
            total=0,
            warning=getattr(exc, "message", f"Discovery unavailable ({type(exc).__name__})."),
        )


@router.post(
    "/providers/{provider_id}/credentials",
    response_model=ProviderSummaryResponse,
    operation_id="updateProviderCredentials",
)
def update_provider_credentials(
    provider_id: ProviderId,
    body: ProviderCredentialUpdateRequest,
    request: Request,
    principal: AuthPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> ProviderSummaryResponse:
    """Save encrypted API key and SSRF-validated endpoint/model settings cleanly (never marks connected blindly)."""
    ws_id = _resolve_authorized_workspace(db, principal, body.workspace_id, min_role="editor", request=request)
    policy = load_routing_policy(settings, workspace_id=ws_id, db=db)

    if body.base_url is not None and body.base_url.strip():
        safe_url = validate_provider_endpoint(
            body.base_url.strip(),
            provider_kind=provider_id,
            settings=settings,
        )
        policy.provider_base_urls[provider_id] = safe_url

    if body.default_model is not None and body.default_model.strip():
        policy.provider_default_models[provider_id] = body.default_model.strip()

    if body.enabled is not None:
        policy.enabled_providers[provider_id] = body.enabled

    if body.consent_authorized is not None and provider_id != "ollama_local":
        rec = policy.provider_consents.get(provider_id)
        if rec is not None:
            actor = principal.email or principal.user_id or "local_operator"
            policy.provider_consents[provider_id] = stamp_consent(
                rec, actor=actor, authorized=body.consent_authorized
            )

    if body.api_key is not None and body.api_key.strip() and provider_id != "ollama_local":
        set_provider_secret(settings, provider_id, body.api_key.strip(), workspace_id=ws_id)
        get_global_circuit_registry().reset_provider(provider_id)
        db_snap = db.scalar(
            select(AIProviderHealthSnapshot).where(
                AIProviderHealthSnapshot.workspace_id == ws_id,
                AIProviderHealthSnapshot.provider_id == provider_id,
                AIProviderHealthSnapshot.model_id == "__provider__",
            )
        )
        if db_snap is not None:
            db_snap.last_checked_at = None
            db_snap.health_state = "healthy"
            db_snap.last_error_code = None

    get_global_catalog_cache().invalidate(workspace_id=ws_id, provider_id=provider_id)
    save_routing_policy(db, workspace_id=ws_id, policy=policy, updated_by_user_id=principal.user_id)
    record_audit_event(
        db,
        event_type="ai_gateway.provider_updated",
        outcome="success",
        workspace_id=ws_id,
        actor=principal,
        resource_type="ai_provider",
        resource_id=provider_id,
        request=request,
        metadata={"credential_updated": bool(body.api_key and body.api_key.strip())},
    )
    db.commit()
    return _build_provider_summary(db, settings, workspace_id=ws_id, pid=provider_id, policy=policy)


@router.delete(
    "/providers/{provider_id}/credentials",
    response_model=ProviderSummaryResponse,
    operation_id="deleteGatewayProviderCredential",
)
def delete_gateway_provider_credential(
    provider_id: ProviderId,
    request: Request,
    workspace_id: str | None = Query(default=None),
    principal: AuthPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> ProviderSummaryResponse:
    """Explicitly delete encrypted provider credentials cleanly."""
    ws_id = _resolve_authorized_workspace(db, principal, workspace_id, min_role="editor", request=request)
    delete_provider_credential(settings, provider_id, workspace_id=ws_id)
    get_global_circuit_registry().reset_provider(provider_id)
    get_global_catalog_cache().invalidate(workspace_id=ws_id, provider_id=provider_id)
    policy = load_routing_policy(settings, workspace_id=ws_id, db=db)
    record_audit_event(
        db,
        event_type="ai_gateway.credential_deleted",
        outcome="success",
        workspace_id=ws_id,
        actor=principal,
        resource_type="ai_provider",
        resource_id=provider_id,
        request=request,
    )
    db.commit()
    return _build_provider_summary(db, settings, workspace_id=ws_id, pid=provider_id, policy=policy)


@router.post(
    "/providers/{provider_id}/test",
    response_model=ProviderTestResult,
    operation_id="testProviderConnection",
)
def test_provider_connection_route(
    provider_id: ProviderId,
    request: Request,
    workspace_id: str | None = Query(default=None),
    principal: AuthPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> ProviderTestResult:
    """Run a real live probe against the selected provider endpoint using workspace credentials."""
    ws_id = _resolve_authorized_workspace(db, principal, workspace_id, min_role="editor", request=request)
    policy = load_routing_policy(settings, workspace_id=ws_id, db=db)
    adapter = ProviderRegistry.resolve_adapter(settings, provider_id, workspace_id=ws_id, policy=policy)
    result = run_provider_connection_test(
        provider_id=provider_id,
        adapter=adapter,
        workspace_id=ws_id,
        db=db,
    )
    record_audit_event(
        db,
        event_type="ai_gateway.provider_tested",
        outcome="success" if result.authenticated and result.reachable else "failure",
        workspace_id=ws_id,
        actor=principal,
        resource_type="ai_provider",
        resource_id=provider_id,
        request=request,
        metadata={"reachable": result.reachable, "authenticated": result.authenticated, "health_state": result.health_state},
    )
    db.commit()
    return result


@router.get(
    "/providers/{provider_id}/health",
    response_model=ProviderHealthDetailResponse,
    operation_id="getProviderHealthStatus",
)
def get_provider_health_status(
    provider_id: ProviderId,
    request: Request,
    workspace_id: str | None = Query(default=None),
    principal: AuthPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> ProviderHealthDetailResponse:
    """Inspect provider-level and model-level circuit breaker & failure states."""
    ws_id = _resolve_authorized_workspace(db, principal, workspace_id, min_role="viewer", request=request)
    reg = get_global_circuit_registry()
    prov_health = reg.get_health_record(provider_id)
    rows = list(
        db.scalars(
            select(AIProviderHealthSnapshot).where(
                AIProviderHealthSnapshot.workspace_id == ws_id,
                AIProviderHealthSnapshot.provider_id == provider_id,
                AIProviderHealthSnapshot.model_id != "__provider__",
            )
        ).all()
    )
    model_recs = [
        ProviderHealthRecord(
            provider_id=provider_id,
            model_id=r.model_id,
            health_state=r.health_state,  # type: ignore[arg-type]
            consecutive_failures=r.consecutive_failures,
            last_latency_ms=r.last_latency_ms,
            last_error_code=r.last_error_code,
            last_checked_at=r.last_checked_at.isoformat() if r.last_checked_at else None,
        )
        for r in rows
    ]
    return ProviderHealthDetailResponse(
        workspace_id=ws_id,
        provider_id=provider_id,
        provider_health=prov_health,
        model_health=model_recs,
    )


@router.get("/ai/routing", response_model=AIRoutingResponse, operation_id="getAIRoutingPolicy")
def get_ai_routing_policy(
    request: Request,
    workspace_id: str | None = Query(default=None),
    principal: AuthPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> AIRoutingResponse:
    """Return task-level routing table, ordered fallback chains, consents, and compatibility warnings."""
    ws_id = _resolve_authorized_workspace(db, principal, workspace_id, min_role="viewer", request=request)
    policy = load_routing_policy(settings, workspace_id=ws_id, db=db)
    warnings = validate_routing_warnings(policy, settings)
    return AIRoutingResponse(
        workspace_id=ws_id,
        policy=policy,
        warnings=warnings,
        task_catalog=_task_catalog_items(),
    )


@router.put("/ai/routing", response_model=AIRoutingResponse, operation_id="updateAIRoutingPolicy")
def update_ai_routing_policy(
    body: AIRoutingUpdateRequest,
    request: Request,
    principal: AuthPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> AIRoutingResponse:
    """Persist preset profile or custom per-task model assignments, fallback priorities & consents."""
    ws_id = _resolve_authorized_workspace(db, principal, body.workspace_id, min_role="editor", request=request)
    current = load_routing_policy(settings, workspace_id=ws_id, db=db)

    if body.apply_preset is not None:
        policy = build_preset_policy(
            workspace_id=ws_id,
            preset=body.apply_preset,
            settings=settings,
            existing_consents=current.provider_consents,
        )
        policy.provider_base_urls = dict(current.provider_base_urls)
        policy.enabled_providers = dict(current.enabled_providers)
    else:
        policy = current.model_copy(deep=True)
        if body.preset_profile is not None:
            policy.preset_profile = body.preset_profile
        if body.task_assignments is not None:
            policy.task_assignments.update(body.task_assignments)
            if body.preset_profile is None:
                policy.preset_profile = "custom"
        if body.default_fallback_chain is not None:
            policy.default_fallback_chain = body.default_fallback_chain
        if body.fallback_triggers is not None:
            policy.fallback_triggers = body.fallback_triggers
        if body.enabled_providers is not None:
            policy.enabled_providers.update(body.enabled_providers)
        if body.provider_default_models is not None:
            policy.provider_default_models.update(body.provider_default_models)

    if body.provider_consents is not None:
        actor = principal.email or principal.user_id or "local_operator"
        for raw_pid, auth_flag in body.provider_consents.items():
            if raw_pid == "ollama_local":
                continue
            rec = policy.provider_consents.get(raw_pid)
            if rec is not None:
                policy.provider_consents[raw_pid] = stamp_consent(rec, actor=actor, authorized=bool(auth_flag))

    saved = save_routing_policy(db, workspace_id=ws_id, policy=policy, updated_by_user_id=principal.user_id)
    warnings = validate_routing_warnings(saved, settings)
    record_audit_event(
        db,
        event_type="ai_gateway.routing_updated",
        outcome="success",
        workspace_id=ws_id,
        actor=principal,
        resource_type="ai_routing",
        resource_id=ws_id,
        request=request,
        metadata={"preset_profile": saved.preset_profile, "ai_mode": saved.budget.ai_mode},
    )
    db.commit()
    return AIRoutingResponse(
        workspace_id=ws_id,
        policy=saved,
        warnings=warnings,
        task_catalog=_task_catalog_items(),
    )


@router.get("/ai/usage", response_model=AIUsageSummaryResponse, operation_id="getAIUsageSummary")
def get_ai_usage_summary(
    request: Request,
    workspace_id: str | None = Query(default=None),
    tender_pack_id: str | None = Query(default=None),
    principal: AuthPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> AIUsageSummaryResponse:
    """Aggregate real tokens, costs (separating unknown), cache hit rate, fallbacks & latency."""
    ws_id = _resolve_authorized_workspace(db, principal, workspace_id, min_role="viewer", request=request)
    stmt = select(AIUsageRecord).where(AIUsageRecord.workspace_id == ws_id)
    if tender_pack_id:
        stmt = stmt.where(AIUsageRecord.tender_pack_id == tender_pack_id)
    rows = list(db.scalars(stmt).all())

    by_prov: dict[str, dict] = {}
    by_task: dict[str, int] = {}
    total_tokens = 0
    in_tokens = 0
    out_tokens = 0
    est_sum = 0.0
    has_est = False
    act_sum = 0.0
    has_act = False
    unknown_cost_count = 0
    cache_hits = 0
    total_lat = 0.0
    fallback_count = 0
    retry_count = 0
    rate_limit_count = 0
    invalid_struct_count = 0

    for r in rows:
        by_task[r.task_type] = by_task.get(r.task_type, 0) + 1
        in_t = int(r.input_tokens or 0)
        out_t = int(r.output_tokens or 0)
        tot_t = int(r.total_tokens or (in_t + out_t))
        in_tokens += in_t
        out_tokens += out_t
        total_tokens += tot_t
        total_lat += float(r.latency_ms or 0.0)
        if r.estimated_cost_usd is not None:
            est_sum += float(r.estimated_cost_usd)
            has_est = True
        if r.actual_cost_usd is not None:
            act_sum += float(r.actual_cost_usd)
            has_act = True
        if r.pricing_status == "unknown":
            unknown_cost_count += 1
        if r.cache_hit:
            cache_hits += 1
        if r.fallback_from_provider:
            fallback_count += 1
        retry_count += int(r.retry_count or 0)
        if r.error_code == "rate_limit" or r.status == "rate_limited":
            rate_limit_count += 1
        if r.validation_status in {"invalid_json", "invalid_schema"}:
            invalid_struct_count += 1

        pb = by_prov.setdefault(
            r.provider_id,
            {
                "requests": 0,
                "successes": 0,
                "failures": 0,
                "cache_hits": 0,
                "total_tokens": 0,
                "est": 0.0,
                "has_est": False,
                "act": 0.0,
                "has_act": False,
                "unknown_cost": 0,
                "lat_sum": 0.0,
            },
        )
        pb["requests"] += 1
        if r.status in {"succeeded", "fallback"}:
            pb["successes"] += 1
        else:
            pb["failures"] += 1
        if r.cache_hit:
            pb["cache_hits"] += 1
        pb["total_tokens"] += tot_t
        pb["lat_sum"] += float(r.latency_ms or 0.0)
        if r.estimated_cost_usd is not None:
            pb["est"] += float(r.estimated_cost_usd)
            pb["has_est"] = True
        if r.actual_cost_usd is not None:
            pb["act"] += float(r.actual_cost_usd)
            pb["has_act"] = True
        if r.pricing_status == "unknown":
            pb["unknown_cost"] += 1

    total_reqs = len(rows)
    return AIUsageSummaryResponse(
        workspace_id=ws_id,
        tender_pack_id=tender_pack_id,
        total_requests=total_reqs,
        total_tokens=total_tokens,
        input_tokens=in_tokens,
        output_tokens=out_tokens,
        estimated_cost_usd=round(est_sum, 6) if has_est else None,
        actual_cost_usd=round(act_sum, 6) if has_act else None,
        unknown_cost_requests=unknown_cost_count,
        cache_hits=cache_hits,
        cache_hit_rate=round(cache_hits / total_reqs, 4) if total_reqs > 0 else None,
        avg_latency_ms=round(total_lat / total_reqs, 2) if total_reqs > 0 else 0.0,
        fallback_count=fallback_count,
        retry_count=retry_count,
        rate_limit_count=rate_limit_count,
        invalid_structured_count=invalid_struct_count,
        by_provider=[
            AIProviderUsageBreakdown(
                provider_id=pid,
                requests=vals["requests"],
                successes=vals["successes"],
                failures=vals["failures"],
                cache_hits=vals["cache_hits"],
                total_tokens=vals["total_tokens"],
                estimated_cost_usd=round(vals["est"], 6) if vals["has_est"] else None,
                actual_cost_usd=round(vals["act"], 6) if vals["has_act"] else None,
                unknown_cost_requests=vals["unknown_cost"],
                avg_latency_ms=round(vals["lat_sum"] / vals["requests"], 2),
            )
            for pid, vals in sorted(by_prov.items())
        ],
        by_task=by_task,
    )


@router.get("/ai/budget", response_model=AIBudgetResponse, operation_id="getAIBudgetConfig")
def get_ai_budget_config(
    request: Request,
    workspace_id: str | None = Query(default=None),
    principal: AuthPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> AIBudgetResponse:
    ws_id = _resolve_authorized_workspace(db, principal, workspace_id, min_role="viewer", request=request)
    policy = load_routing_policy(settings, workspace_id=ws_id, db=db)
    rows = list(db.scalars(select(AIUsageRecord).where(AIUsageRecord.workspace_id == ws_id)).all())
    spent_cost = sum(
        float(r.actual_cost_usd if r.actual_cost_usd is not None else (r.estimated_cost_usd or 0.0))
        for r in rows
    )
    spent_tok = sum(int(r.total_tokens or 0) for r in rows)
    unknown_cnt = sum(1 for r in rows if r.pricing_status == "unknown")
    return AIBudgetResponse(
        workspace_id=ws_id,
        budget=policy.budget,
        spent_cost_usd=round(spent_cost, 6),
        spent_tokens=spent_tok,
        requests_made=len(rows),
        unknown_cost_requests=unknown_cnt,
    )


@router.put("/ai/budget", response_model=AIBudgetResponse, operation_id="updateAIBudgetConfig")
def update_ai_budget_config(
    body: AIBudgetUpdateRequest,
    request: Request,
    principal: AuthPrincipal = Depends(get_current_principal),
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> AIBudgetResponse:
    ws_id = _resolve_authorized_workspace(db, principal, body.workspace_id, min_role="editor", request=request)
    policy = load_routing_policy(settings, workspace_id=ws_id, db=db)
    b_data = policy.budget.model_dump()
    for field_name in (
        "ai_mode",
        "allow_paid_models",
        "allow_paid_fallback",
        "allow_cloud_processing",
        "max_cost_per_tender_usd",
        "max_token_budget",
        "max_ai_requests",
        "max_retry_count",
        "max_concurrent_requests",
    ):
        val = getattr(body, field_name)
        if val is not None:
            b_data[field_name] = val
    policy = policy.model_copy(update={"budget": policy.budget.model_validate(b_data), "preset_profile": "custom"})
    save_routing_policy(db, workspace_id=ws_id, policy=policy, updated_by_user_id=principal.user_id)
    record_audit_event(
        db,
        event_type="ai_gateway.budget_updated",
        outcome="success",
        workspace_id=ws_id,
        actor=principal,
        resource_type="ai_budget",
        resource_id=ws_id,
        request=request,
        metadata={"ai_mode": policy.budget.ai_mode, "allow_cloud_processing": policy.budget.allow_cloud_processing},
    )
    db.commit()
    return get_ai_budget_config(request=request, workspace_id=ws_id, principal=principal, settings=settings, db=db)


@router.get("/ai/execution-traces", response_model=AIExecutionTraceListResponse, operation_id="listAIExecutionTraces")
def list_ai_execution_traces(
    request: Request,
    workspace_id: str | None = Query(default=None),
    tender_pack_id: str | None = Query(default=None),
    provider_id: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    principal: AuthPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> AIExecutionTraceListResponse:
    """List workspace-scoped secret-free AI execution traces."""
    ws_id = _resolve_authorized_workspace(db, principal, workspace_id, min_role="viewer", request=request)
    stmt = select(AIUsageRecord).where(AIUsageRecord.workspace_id == ws_id)
    if tender_pack_id:
        stmt = stmt.where(AIUsageRecord.tender_pack_id == tender_pack_id)
    if provider_id:
        stmt = stmt.where(AIUsageRecord.provider_id == provider_id)
    if status_filter:
        stmt = stmt.where(AIUsageRecord.status == status_filter)

    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = list(
        db.scalars(
            stmt.order_by(desc(AIUsageRecord.created_at))
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
    )
    return AIExecutionTraceListResponse(
        workspace_id=ws_id,
        items=[
            ExecutionTraceEntry(
                trace_id=r.id,
                workspace_id=r.workspace_id,
                tender_pack_id=r.tender_pack_id,
                processing_job_id=r.processing_job_id,
                task_type=r.task_type,
                provider_id=r.provider_id,
                model_id=r.model_id,
                protocol=r.protocol,
                status=r.status,
                validation_status=r.validation_status,
                latency_ms=r.latency_ms,
                input_tokens=r.input_tokens,
                output_tokens=r.output_tokens,
                total_tokens=r.total_tokens,
                estimated_cost_usd=r.estimated_cost_usd,
                actual_cost_usd=r.actual_cost_usd,
                pricing_status=r.pricing_status,  # type: ignore[arg-type]
                cache_hit=r.cache_hit,
                fallback_from_provider=r.fallback_from_provider,
                retry_count=r.retry_count,
                error_code=r.error_code,
                created_at=r.created_at.isoformat(),
            )
            for r in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=max(0, math.ceil(total / page_size)) if total else 0,
    )
