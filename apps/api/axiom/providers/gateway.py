"""Unified Universal AI Gateway coordinating routing, privacy, fallback, caching, cost & telemetry."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel
from sqlalchemy.orm import Session

from axiom.core.config import Settings
from axiom.hypercore.cache_keys import build_cache_key, hash_canonical_json
from axiom.hypercore.cache_store import HyperCoreCacheStore
from axiom.hypercore.model_router import ModelRouter
from axiom.persistence.models import AIRoutingConfig
from axiom.providers.base import AIProvider, ProviderRequest, ProviderResponse, ProviderUsage
from axiom.providers.capability_registry import TASK_REQUIREMENTS
from axiom.providers.circuit_breaker import CircuitBreakerRegistry, get_global_circuit_registry
from axiom.providers.contracts import (
    ALL_AXIOM_TASKS,
    ALL_PROVIDER_IDS,
    AxiomTaskType,
    BudgetConfig,
    CloudConsentRecord,
    DiscoveredModel,
    FallbackTarget,
    GenerationMessage,
    GenerationRequest,
    GenerationResult,
    ProviderId,
    RoutingPolicyConfig,
    RoutingPresetProfile,
    TaskRoutingAssignment,
    canonicalize_provider_id,
    resolve_task_type,
)
from axiom.providers.credential_store import get_provider_credential_status
from axiom.providers.fallback_manager import FallbackCandidate, execute_with_fallback
from axiom.providers.model_discovery import ModelCatalogCache, get_global_catalog_cache
from axiom.providers.privacy_policy import build_default_consent_records, evaluate_privacy_authorization
from axiom.providers.rate_limiter import ProviderRateLimiter, get_global_rate_limiter
from axiom.providers.registry import ProviderRegistry
from axiom.providers.structured_response import parse_structured_response
from axiom.providers.usage_tracker import AIUsageTracker, get_global_usage_tracker

TModel = TypeVar("TModel", bound=BaseModel)


def build_preset_policy(
    *,
    workspace_id: str,
    preset: RoutingPresetProfile,
    settings: Settings,
    existing_consents: dict[str, CloudConsentRecord] | None = None,
) -> RoutingPolicyConfig:
    """Build deterministic, zero-hardcoding preset routing policies respecting local privacy by default."""
    consents = build_default_consent_records(existing_consents)
    local_default_model = settings.ai_model or "qwen2.5:7b-instruct"

    if preset == "local_private":
        budget = BudgetConfig(
            ai_mode="local_only",
            allow_paid_models=False,
            allow_paid_fallback=False,
            allow_cloud_processing=False,
            max_cost_per_tender_usd=0.0,
            max_token_budget=settings.ai_token_budget,
            max_ai_requests=250,
            max_retry_count=settings.ai_max_retries,
            max_concurrent_requests=settings.ai_max_concurrent_requests,
        )
        default_chain = [FallbackTarget(provider_id="ollama_local", model_id=local_default_model)]
        primary_prov: ProviderId = "ollama_local"
        primary_mod = local_default_model
    elif preset == "free_cloud":
        budget = BudgetConfig(
            ai_mode="free_only",
            allow_paid_models=False,
            allow_paid_fallback=False,
            allow_cloud_processing=settings.allow_cloud_processing,
            max_cost_per_tender_usd=0.0,
            max_token_budget=settings.ai_token_budget,
            max_ai_requests=250,
            max_retry_count=settings.ai_max_retries,
            max_concurrent_requests=settings.ai_max_concurrent_requests,
        )
        primary_prov = "openrouter"
        primary_mod = "auto:free"
        default_chain = [
            FallbackTarget(provider_id="openrouter", model_id="auto:free"),
            FallbackTarget(provider_id="ollama_local", model_id=local_default_model),
        ]
    elif preset == "balanced":
        budget = BudgetConfig(
            ai_mode="cost_aware",
            allow_paid_models=settings.allow_paid_models,
            allow_paid_fallback=False,
            allow_cloud_processing=settings.allow_cloud_processing,
            max_cost_per_tender_usd=settings.ai_max_cost_per_tender,
            max_token_budget=settings.ai_token_budget,
            max_ai_requests=300,
            max_retry_count=settings.ai_max_retries,
            max_concurrent_requests=settings.ai_max_concurrent_requests,
        )
        primary_prov = canonicalize_provider_id(settings.ai_provider) or "ollama_local"
        primary_mod = local_default_model if primary_prov == "ollama_local" else settings.ai_model
        default_chain = [
            FallbackTarget(provider_id="ollama_local", model_id=local_default_model),
            FallbackTarget(provider_id="openrouter", model_id="auto:free"),
        ]
    else:  # high_accuracy or custom
        budget = BudgetConfig(
            ai_mode="quality_first" if preset == "high_accuracy" else settings.ai_mode,
            allow_paid_models=True if preset == "high_accuracy" else settings.allow_paid_models,
            allow_paid_fallback=False,
            allow_cloud_processing=settings.allow_cloud_processing,
            max_cost_per_tender_usd=max(5.0, settings.ai_max_cost_per_tender) if preset == "high_accuracy" else settings.ai_max_cost_per_tender,
            max_token_budget=max(240_000, settings.ai_token_budget) if preset == "high_accuracy" else settings.ai_token_budget,
            max_ai_requests=400,
            max_retry_count=settings.ai_max_retries,
            max_concurrent_requests=settings.ai_max_concurrent_requests,
        )
        primary_prov = canonicalize_provider_id(settings.ai_provider) or "openrouter"
        primary_mod = "anthropic/claude-3.5-sonnet" if primary_prov == "openrouter" else settings.ai_model
        default_chain = [
            FallbackTarget(provider_id="gemini", model_id="gemini-2.5-flash"),
            FallbackTarget(provider_id="ollama_cloud", model_id="qwen3-coder:480b"),
            FallbackTarget(provider_id="ollama_local", model_id=local_default_model),
        ]

    assignments: dict[str, TaskRoutingAssignment] = {}
    for task in ALL_AXIOM_TASKS:
        req_meta = TASK_REQUIREMENTS[task]
        ver_policy = (
            "independent_challenger"
            if task == AxiomTaskType.COMPETING_EVIDENCE_VERIFICATION
            else ("deterministic_only" if req_meta.deterministic_bypass_eligible and task == AxiomTaskType.DOCUMENT_CLASSIFICATION else "escalate_on_uncertainty")
        )
        task_primary = primary_prov
        task_model = primary_mod
        if task == AxiomTaskType.IMAGE_AND_DRAWING_UNDERSTANDING and task_primary == "ollama_local":
            task_model = local_default_model
        assignments[task.value] = TaskRoutingAssignment(
            task_type=task,
            primary_provider=task_primary,
            primary_model=task_model,
            fallback_targets=list(default_chain),
            requires_vision=req_meta.requires_vision,
            requires_json_schema=req_meta.requires_json_schema,
            min_context_window=req_meta.min_context_window,
            verification_policy=ver_policy,  # type: ignore[arg-type]
            deterministic_bypass_allowed=req_meta.deterministic_bypass_eligible,
        )

    return RoutingPolicyConfig(
        workspace_id=workspace_id,
        preset_profile=preset,
        budget=budget,
        default_fallback_chain=default_chain,
        task_assignments=assignments,
        provider_consents=consents,
        enabled_providers={pid: True for pid in ALL_PROVIDER_IDS},
        provider_default_models={
            "ollama_local": local_default_model,
            "ollama_cloud": "qwen3-coder:480b",
            "openrouter": "auto:free",
            "opencode_zen": "big-pickle",
            "gemini": "gemini-2.5-flash",
            "openai_compatible": settings.ai_model or "gpt-4o-mini",
        },
    )


def load_saved_routing_policy(
    db: Session | None,
    *,
    workspace_id: str,
) -> RoutingPolicyConfig | None:
    """Return a valid persisted policy, or no explicit workspace configuration."""
    if db is None:
        return None
    from sqlalchemy import select

    row = db.scalar(select(AIRoutingConfig).where(AIRoutingConfig.workspace_id == workspace_id))
    if row is None or not isinstance(row.config_json, dict) or not row.config_json:
        return None
    try:
        return RoutingPolicyConfig.model_validate({
            **row.config_json,
            "workspace_id": workspace_id,
            "preset_profile": row.preset_profile,
        })
    except ValueError:
        return None


def load_routing_policy(
    settings: Settings,
    *,
    workspace_id: str,
    db: Session | None = None,
) -> RoutingPolicyConfig:
    """Load persisted workspace AI routing configuration or build strict local default."""
    saved = load_saved_routing_policy(db, workspace_id=workspace_id)
    if saved is not None:
        return saved
    default_preset: RoutingPresetProfile = (
        "local_private"
        if settings.ai_mode == "local_only"
        else ("free_cloud" if settings.ai_mode == "free_only" else ("high_accuracy" if settings.ai_mode == "quality_first" else "balanced"))
    )
    return build_preset_policy(workspace_id=workspace_id, preset=default_preset, settings=settings)


def save_routing_policy(
    db: Session,
    *,
    workspace_id: str,
    policy: RoutingPolicyConfig,
    updated_by_user_id: str | None = None,
) -> RoutingPolicyConfig:
    from sqlalchemy import select

    clean_policy = policy.model_copy(update={"workspace_id": workspace_id})
    row = db.scalar(select(AIRoutingConfig).where(AIRoutingConfig.workspace_id == workspace_id))
    dumped = clean_policy.model_dump(mode="json")
    consent_dumped = {k: v.model_dump(mode="json") for k, v in clean_policy.provider_consents.items()}
    if row is None:
        row = AIRoutingConfig(
            workspace_id=workspace_id,
            preset_profile=clean_policy.preset_profile,
            ai_mode=clean_policy.budget.ai_mode,
            allow_cloud_processing=clean_policy.budget.allow_cloud_processing,
            allow_paid_models=clean_policy.budget.allow_paid_models,
            allow_paid_fallback=clean_policy.budget.allow_paid_fallback,
            config_json=dumped,
            consent_json=consent_dumped,
            updated_by_user_id=updated_by_user_id,
        )
        db.add(row)
    else:
        row.preset_profile = clean_policy.preset_profile
        row.ai_mode = clean_policy.budget.ai_mode
        row.allow_cloud_processing = clean_policy.budget.allow_cloud_processing
        row.allow_paid_models = clean_policy.budget.allow_paid_models
        row.allow_paid_fallback = clean_policy.budget.allow_paid_fallback
        row.config_json = dumped
        row.consent_json = consent_dumped
        row.updated_by_user_id = updated_by_user_id
    db.flush()
    return clean_policy


def validate_routing_warnings(policy: RoutingPolicyConfig, settings: Settings) -> list[str]:
    """Identify incompatible task/model/privacy/credential assignments cleanly for UI & API."""
    warnings: list[str] = []
    adapters = ProviderRegistry.resolve_all_providers(settings, workspace_id=policy.workspace_id, policy=policy)
    for task_key, assign in policy.task_assignments.items():
        pid = assign.primary_provider
        mid = assign.primary_model or policy.provider_default_models.get(pid or "", "")
        if not pid or pid not in adapters:
            continue
        adapter = adapters[pid]
        caps = adapter.discover_capabilities(mid)
        if assign.requires_vision and not caps.supports_vision:
            warnings.append(
                f"Task '{task_key}' requires vision, but assigned '{pid}:{mid}' does not support vision."
            )
        if assign.min_context_window and caps.context_window and caps.context_window < assign.min_context_window:
            warnings.append(
                f"Task '{task_key}' recommends >= {assign.min_context_window} tokens, '{pid}:{mid}' has {caps.context_window}."
            )
        if caps.locality == "external_cloud" and policy.budget.ai_mode == "local_only":
            warnings.append(
                f"Task '{task_key}' assigns external cloud '{pid}:{mid}' while AI mode is 'local_only' (calls will be blocked or fall back locally)."
            )
        configured, _, _ = get_provider_credential_status(settings, pid, workspace_id=policy.workspace_id)
        if not configured and pid != "ollama_local":
            warnings.append(f"Task '{task_key}' points to '{pid}', which has no configured API key.")
    return warnings


class AIGateway:
    """Single shared AI Gateway orchestrating provider selection, caching, privacy, fallback, and metrics."""

    def __init__(
        self,
        settings: Settings,
        *,
        workspace_id: str = "default-workspace",
        policy: RoutingPolicyConfig | None = None,
        db: Session | None = None,
        cache_store: HyperCoreCacheStore | None = None,
        circuit_registry: CircuitBreakerRegistry | None = None,
        rate_limiter: ProviderRateLimiter | None = None,
        usage_tracker: AIUsageTracker | None = None,
        catalog_cache: ModelCatalogCache | None = None,
        model_router: ModelRouter | None = None,
        adapter_overrides: dict[ProviderId, AIProvider] | None = None,
    ) -> None:
        self._settings = settings
        self._workspace_id = workspace_id
        self._db = db
        self._policy = policy or load_routing_policy(settings, workspace_id=workspace_id, db=db)
        self._cache = cache_store or HyperCoreCacheStore(settings.cache_location)
        self._circuits = circuit_registry or get_global_circuit_registry()
        self._rate_limiter = rate_limiter or get_global_rate_limiter()
        self._rate_limiter.configure_concurrency(self._policy.budget.max_concurrent_requests)
        self._usage = usage_tracker or get_global_usage_tracker()
        self._catalog = catalog_cache or get_global_catalog_cache()
        self._router = model_router
        self._adapters: dict[ProviderId, AIProvider] = ProviderRegistry.resolve_all_providers(
            settings, workspace_id=workspace_id, policy=self._policy
        )
        if adapter_overrides:
            self._adapters.update(adapter_overrides)

        self._spend_lock = threading.Lock()
        self._spent_cost_usd = 0.0
        self._spent_tokens = 0
        self._requests_made = 0

    @property
    def policy(self) -> RoutingPolicyConfig:
        return self._policy

    def register_adapter(self, provider_id: ProviderId, adapter: AIProvider) -> None:
        self._adapters[provider_id] = adapter

    def _build_candidates_for_request(self, request: GenerationRequest) -> list[FallbackCandidate]:
        task = resolve_task_type(request.task_type)
        assignment = self._policy.task_assignments.get(task.value)

        targets: list[tuple[ProviderId, str, bool]] = []
        seen: set[tuple[str, str]] = set()

        def _push(raw_pid: str | None, raw_mid: str | None, is_prim: bool) -> None:
            pid = canonicalize_provider_id(raw_pid)
            if not pid or pid not in self._adapters:
                return
            if self._policy.enabled_providers.get(pid) is False:
                return
            mid = (raw_mid or self._policy.provider_default_models.get(pid) or "").strip()
            if not mid:
                mid = self._adapters[pid].discover_capabilities().model_name
            if (pid, mid) in seen:
                return
            seen.add((pid, mid))
            targets.append((pid, mid, is_prim))

        # Explicit request override takes highest precedence cleanly
        if request.preferred_provider:
            _push(request.preferred_provider, request.preferred_model, True)
        elif assignment and assignment.primary_provider:
            _push(assignment.primary_provider, assignment.primary_model, True)
        elif self._settings.ai_provider != "rules_only":
            _push(self._settings.ai_provider, self._settings.ai_model, True)

        if assignment:
            for fb in assignment.fallback_targets:
                _push(fb.provider_id, fb.model_id, False)

        for fb in self._policy.default_fallback_chain:
            _push(fb.provider_id, fb.model_id, False)

        candidates: list[FallbackCandidate] = []
        for pid, mid, is_prim in targets:
            adapter = self._adapters[pid]
            caps = adapter.discover_capabilities(mid)
            pricing = None
            # Check dynamic catalog cache without forcing network IO if already cached
            if pid == "openrouter" and mid == "auto:free":
                # Resolve highest-context verified free model dynamically via discovery cache if available!
                try:
                    free_models = [m for m in adapter.list_models(refresh=False) if m.pricing.is_free is True]
                    if free_models:
                        chosen = max(free_models, key=lambda m: (m.capabilities.supports_json_schema, m.capabilities.context_window or 0))
                        mid = chosen.model_id
                        caps = chosen.capabilities
                        pricing = chosen.pricing
                except Exception:
                    pass
            elif hasattr(adapter, "_catalog_by_id") and mid in getattr(adapter, "_catalog_by_id", {}):
                pricing = adapter._catalog_by_id[mid].pricing  # type: ignore[attr-defined]
            elif hasattr(adapter, "_catalog") and mid in getattr(adapter, "_catalog", {}):
                pricing = adapter._catalog[mid].pricing  # type: ignore[attr-defined]
            elif pid == "ollama_local" and caps.is_truly_local:
                from axiom.providers.contracts import PricingInfo
                pricing = PricingInfo(
                    prompt_per_1m_usd=0.0,
                    completion_per_1m_usd=0.0,
                    is_free=True,
                    pricing_known=True,
                    pricing_status="free",
                    source="local_ollama",
                )

            candidates.append(
                FallbackCandidate(
                    provider_id=pid,
                    model_id=mid,
                    adapter=adapter,
                    capabilities=caps,
                    pricing=pricing,
                    is_primary=is_prim,
                )
            )

        # Rank remaining non-primary fallbacks cleanly with ModelRouter if provided
        if self._router and len(candidates) > 1:
            hist = self._usage.get_model_performance_stats(self._workspace_id, db=self._db)
            primary = [c for c in candidates if c.is_primary]
            others = [c for c in candidates if not c.is_primary]
            others_ranked = self._router.rank_fallback_candidates(
                task_type=task,
                candidates=others,
                policy=self._policy,
                historical_stats=hist,
            )
            return primary + others_ranked
        return candidates

    def _compute_cache_key(self, request: GenerationRequest, cand: FallbackCandidate, privacy_scope: str) -> str:
        ws = request.workspace_id or self._workspace_id
        input_hash = hash_canonical_json(
            {
                "system_prompt": request.system_prompt,
                "messages": [m.model_dump(mode="json") for m in request.messages],
                "schema": request.response_schema or {},
            }
        )
        gen_params = {
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
            "protocol": cand.capabilities.protocol,
        }
        return build_cache_key(
            workspace_id=ws,
            namespace="ai_outputs",
            input_content_hash=input_hash,
            schema_version=request.schema_version,
            prompt_version=request.prompt_version,
            model_identifier=f"{cand.provider_id}:{cand.model_id}",
            processing_settings={
                "provider_id": cand.provider_id,
                "model_id": cand.model_id,
                "model_revision": "default",
                "privacy_scope": privacy_scope,
                **gen_params,
            },
        )

    def execute(
        self,
        request: GenerationRequest,
        *,
        cancel_event: threading.Event | None = None,
    ) -> GenerationResult:
        ws = request.workspace_id or self._workspace_id
        candidates = self._build_candidates_for_request(request)
        if not candidates:
            res = GenerationResult(
                provider="rules_only",
                model="deterministic",
                validation_status="unresolved",
                pricing_status="unknown",
                error_code="no_eligible_provider",
                error_message="No enabled AI providers configured; deterministic rules remain active.",
            )
            self._usage.record_result(
                workspace_id=ws,
                tender_id=request.tender_id,
                processing_job_id=request.processing_job_id,
                task_type=request.task_type,
                result=res,
                db=self._db,
            )
            return res

        # Check provider-aware cache for primary authorized candidate
        primary_cand = candidates[0]
        priv_primary = evaluate_privacy_authorization(
            provider_id=primary_cand.provider_id,
            capabilities=primary_cand.capabilities,
            policy=self._policy,
            settings=self._settings,
            request_external_authorized=request.external_data_authorized,
            request_privacy_mode=request.privacy_mode,
        )
        if not request.bypass_cache and priv_primary.allowed:
            ckey = self._compute_cache_key(request, primary_cand, priv_primary.privacy_scope)
            cached = self._cache.get(workspace_id=ws, namespace="ai_outputs", cache_key=ckey)
            if isinstance(cached, dict):
                try:
                    cached_res = GenerationResult.model_validate(cached).model_copy(
                        update={"cache_hit": True, "latency_ms": 0.0}
                    )
                    self._usage.record_result(
                        workspace_id=ws,
                        tender_id=request.tender_id,
                        processing_job_id=request.processing_job_id,
                        task_type=request.task_type,
                        result=cached_res,
                        db=self._db,
                    )
                    return cached_res
                except Exception:
                    pass

        with self._spend_lock:
            spent_cost = self._spent_cost_usd
            spent_tok = self._spent_tokens
            reqs = self._requests_made

        def _on_attempt(pid: str, mid: str) -> None:
            self._usage.mark_active_call(
                tender_id=request.tender_id,
                provider_id=pid,
                model_id=mid,
                task_type=request.task_type,
            )

        res = execute_with_fallback(
            request=request,
            candidates=candidates,
            policy=self._policy,
            settings=self._settings,
            circuit_registry=self._circuits,
            rate_limiter=self._rate_limiter,
            spent_cost_usd=spent_cost,
            spent_tokens=spent_tok,
            requests_made=reqs,
            cancel_event=cancel_event,
            on_attempt=_on_attempt,
        )
        self._usage.clear_active_call(request.tender_id)

        with self._spend_lock:
            self._requests_made += max(1, len(res.fallback_chain_tried))
            self._spent_tokens += int(res.total_tokens or ((res.input_tokens or 0) + (res.output_tokens or 0)))
            cost_val = res.actual_cost if res.actual_cost is not None else res.estimated_cost
            if cost_val is not None:
                self._spent_cost_usd += float(cost_val)

        # Persist successful valid output in provider/workspace/privacy-aware HyperCore cache
        if res.validation_status in {"valid", "repaired_valid", "unstructured"} and res.content and not request.bypass_cache:
            winning_cand = next((c for c in candidates if c.provider_id == res.provider and c.model_id == res.model), primary_cand)
            priv_win = evaluate_privacy_authorization(
                provider_id=winning_cand.provider_id,
                capabilities=winning_cand.capabilities,
                policy=self._policy,
                settings=self._settings,
                request_external_authorized=request.external_data_authorized,
                request_privacy_mode=request.privacy_mode,
            )
            if priv_win.allowed:
                ckey = self._compute_cache_key(request, winning_cand, priv_win.privacy_scope)
                self._cache.put(
                    workspace_id=ws,
                    namespace="ai_outputs",
                    cache_key=ckey,
                    payload=res.model_dump(mode="json"),
                    status="ok",
                )

        self._usage.record_result(
            workspace_id=ws,
            tender_id=request.tender_id,
            processing_job_id=request.processing_job_id,
            task_type=request.task_type,
            result=res,
            db=self._db,
        )
        return res

    def generate_structured(
        self,
        request: ProviderRequest[TModel] | GenerationRequest,
        *,
        response_model: type[TModel] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> ProviderResponse[TModel]:
        """Compatibility bridge allowing existing intelligence modules to run cleanly through AIGateway."""
        import base64

        if isinstance(request, ProviderRequest):
            target_cls = response_model or request.response_model
            schema = target_cls.model_json_schema() if target_cls else None
            imgs = [base64.b64encode(b).decode("ascii") for b in request.image_bytes_list]
            gen_req = GenerationRequest(
                task_type=resolve_task_type(request.prompt_id).value,
                system_prompt=request.system_instruction,
                messages=[GenerationMessage(role="user", content=request.untrusted_context_block, images_b64=imgs)],
                response_schema=schema,
                response_model_name=target_cls.__name__ if target_cls else None,
                temperature=request.temperature,
                max_tokens=request.max_tokens,
                timeout_seconds=request.timeout_seconds,
                privacy_mode="authorized_escalation" if request.external_data_authorized else "local_strict",
                external_data_authorized=request.external_data_authorized,
                requires_vision=bool(imgs),
                requires_json_schema=schema is not None,
                workspace_id=request.workspace_id or self._workspace_id,
                tender_id=request.tender_id,
                prompt_version=request.prompt_version,
            )
        else:
            target_cls = response_model
            gen_req = request.model_copy(update={"workspace_id": request.workspace_id or self._workspace_id})

        if target_cls is None:
            raise ValueError("response_model is required for structured generation.")

        res = self.execute(gen_req, cancel_event=cancel_event)
        if res.validation_status in {"blocked_privacy", "blocked_budget", "unresolved", "error"} and not res.content:
            from axiom.core.errors import ValidationError
            from axiom.providers.base import ProviderError

            if res.validation_status == "blocked_privacy":
                raise ValidationError(res.error_message or "Blocked by privacy policy.")
            raise ProviderError(
                res.error_message or "AI Gateway failed to produce a response.",
                error_kind=res.error_code if res.error_code in {"rate_limit", "timeout", "outage", "auth_failed", "unsupported_model"} else "other",  # type: ignore[arg-type]
                provider_id=res.provider,
                model_id=res.model,
            )

        parsed = parse_structured_response(res.content, target_cls, allow_bounded_repair=True)
        usage = ProviderUsage(
            prompt_tokens=res.input_tokens or 0,
            completion_tokens=res.output_tokens or 0,
            total_tokens=res.total_tokens or ((res.input_tokens or 0) + (res.output_tokens or 0)),
            latency_ms=res.latency_ms,
            estimated_cost_usd=res.estimated_cost,
            actual_cost_usd=res.actual_cost,
        )
        return ProviderResponse(
            parsed=parsed,
            raw_text=res.content,
            usage=usage,
            provider_name=res.provider,
            model_name=res.model,
            protocol=res.protocol,
            cache_hit=res.cache_hit,
            warnings=tuple(res.warnings),
        )
