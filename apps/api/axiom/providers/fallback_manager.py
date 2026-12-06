"""Capability-, privacy-, budget-, and circuit-preserving ordered fallback executor."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass

from axiom.core.config import Settings
from axiom.core.errors import ValidationError
from axiom.providers.base import AIProvider, ProviderCancelledError, ProviderError, StructuredOutputValidationError
from axiom.providers.circuit_breaker import CircuitBreakerRegistry
from axiom.providers.contracts import (
    DiscoveredModel,
    FallbackTarget,
    GenerationRequest,
    GenerationResult,
    ModelCapabilities,
    PricingInfo,
    ProviderId,
    RoutingPolicyConfig,
)
from axiom.providers.cost_tracker import evaluate_budget_eligibility
from axiom.providers.privacy_policy import evaluate_privacy_authorization
from axiom.providers.rate_limiter import ProviderRateLimiter

_NON_FALLBACK_ERROR_KINDS = {"auth_failed", "privacy_blocked"}


@dataclass(slots=True)
class FallbackCandidate:
    provider_id: ProviderId
    model_id: str
    adapter: AIProvider
    capabilities: ModelCapabilities
    pricing: PricingInfo | None
    is_primary: bool


def execute_with_fallback(
    *,
    request: GenerationRequest,
    candidates: list[FallbackCandidate],
    policy: RoutingPolicyConfig,
    settings: Settings,
    circuit_registry: CircuitBreakerRegistry,
    rate_limiter: ProviderRateLimiter,
    spent_cost_usd: float,
    spent_tokens: int,
    requests_made: int,
    cancel_event: threading.Event | None = None,
    on_attempt: Callable[[str, str], None] | None = None,
) -> GenerationResult:
    """Try ordered candidates strictly within privacy, capability, budget, and trigger policies."""
    tried: list[str] = []
    rejection_notes: list[str] = []
    primary_provider: str | None = candidates[0].provider_id if candidates else None
    est_in_tokens = max(128, (len(request.system_prompt) + sum(len(m.content) for m in request.messages)) // 4)
    has_images = bool(request.requires_vision or any(m.images_b64 for m in request.messages))

    last_error_code: str | None = None
    last_error_msg: str | None = None
    last_validation_status = "unresolved"
    total_retries = 0
    saw_privacy_block = False
    saw_budget_block = False

    for idx, cand in enumerate(candidates):
        if cancel_event and cancel_event.is_set():
            raise ProviderCancelledError("AI gateway execution cancelled prior to fallback candidate.")

        tag = f"{cand.provider_id}:{cand.model_id}"
        is_fallback = idx > 0

        # 1. Privacy & consent check — NEVER leak confidential content to an unauthorized fallback!
        priv = evaluate_privacy_authorization(
            provider_id=cand.provider_id,
            capabilities=cand.capabilities,
            policy=policy,
            settings=settings,
            request_external_authorized=request.external_data_authorized,
            request_privacy_mode=request.privacy_mode,
        )
        if not priv.allowed:
            saw_privacy_block = True
            last_error_code = "privacy_blocked"
            last_error_msg = priv.reason
            rejection_notes.append(f"{tag} skipped (privacy): {priv.reason}")
            if cand.is_primary and request.preferred_model:
                # Explicit model/provider request denied by privacy must never silently run another model
                break
            continue

        # 2. Required capability preservation across fallback
        if has_images and not cand.capabilities.supports_vision:
            rejection_notes.append(f"{tag} skipped: vision required.")
            continue
        if cand.capabilities.context_window and est_in_tokens > cand.capabilities.context_window:
            rejection_notes.append(f"{tag} skipped: context window {cand.capabilities.context_window} < ~{est_in_tokens} tokens.")
            continue

        # 3. Budget & paid-fallback guard
        cost_dec = evaluate_budget_eligibility(
            provider_id=cand.provider_id,
            model_id=cand.model_id,
            is_truly_local=cand.capabilities.is_truly_local,
            pricing=cand.pricing,
            budget=policy.budget,
            spent_cost_usd=spent_cost_usd,
            spent_tokens=spent_tokens,
            requests_made=requests_made,
            estimated_input_tokens=est_in_tokens,
            max_output_tokens=request.max_tokens,
            is_fallback=is_fallback,
        )
        if not cost_dec.allowed:
            saw_budget_block = True
            last_error_code = "budget_exceeded"
            last_error_msg = cost_dec.reason
            rejection_notes.append(f"{tag} skipped (budget): {cost_dec.reason}")
            continue

        # 4. Circuit breaker check
        cb_allowed, cb_state, cb_reason = circuit_registry.allow_request(cand.provider_id, cand.model_id)
        if not cb_allowed:
            last_error_code = cb_state
            last_error_msg = cb_reason
            rejection_notes.append(f"{tag} circuit {cb_state}: {cb_reason}")
            continue

        tried.append(tag)
        if on_attempt is not None:
            on_attempt(cand.provider_id, cand.model_id)

        try:
            with rate_limiter.acquire(
                cand.provider_id,
                acquire_timeout_seconds=min(10.0, request.timeout_seconds),
                cancel_event=cancel_event,
            ):
                res = cand.adapter.generate(
                    request,
                    model_name=cand.model_id,
                    cancel_event=cancel_event,
                )
        except ProviderCancelledError:
            raise
        except ValidationError as exc:
            saw_privacy_block = True
            last_error_code = "privacy_blocked"
            last_error_msg = exc.message
            rejection_notes.append(f"{tag} authorization failed: {exc.message}")
            continue
        except StructuredOutputValidationError as exc:
            circuit_registry.record_failure(
                cand.provider_id,
                cand.model_id,
                error_kind="invalid_structured",
                error_code="invalid_structured_output",
            )
            last_error_code = "invalid_structured_output"
            last_error_msg = exc.message
            last_validation_status = "invalid_schema"
            rejection_notes.append(f"{tag} invalid structured output: {exc.message}")
            if "invalid_structured_output" not in policy.fallback_triggers:
                break
            continue
        except ProviderError as exc:
            total_retries += getattr(exc, "retry_count", 0) or 0
            if exc.error_kind == "rate_limit":
                rate_limiter.mark_rate_limited(cand.provider_id, retry_after_seconds=exc.retry_after_seconds)
            circuit_registry.record_failure(
                cand.provider_id,
                cand.model_id,
                error_kind=exc.error_kind,
                error_code=exc.error_kind,
                retry_after_seconds=exc.retry_after_seconds,
            )
            last_error_code = exc.error_kind
            last_error_msg = exc.message
            rejection_notes.append(f"{tag} failed ({exc.error_kind}): {exc.message}")

            # Never retry/circumvent wrong credentials endlessly
            if exc.error_kind in _NON_FALLBACK_ERROR_KINDS:
                break
            trigger_map = {
                "rate_limit": "rate_limit",
                "timeout": "timeout",
                "outage": "outage",
                "unsupported_model": "unsupported_model",
                "network": "network_error",
            }
            mapped_trigger = trigger_map.get(exc.error_kind)
            if mapped_trigger and mapped_trigger not in policy.fallback_triggers:
                break
            continue

        total_retries += res.retry_count
        # Validate structured result if schema requested: repeated invalid JSON triggers fallback cleanly!
        if request.response_schema is not None and res.validation_status in {"invalid_json", "invalid_schema"}:
            circuit_registry.record_failure(
                cand.provider_id,
                cand.model_id,
                error_kind="invalid_structured",
                error_code=res.validation_status,
            )
            last_error_code = res.validation_status
            last_error_msg = "; ".join(res.warnings) or f"Provider '{tag}' failed structured schema validation."
            last_validation_status = res.validation_status
            rejection_notes.append(f"{tag} schema error: {last_error_msg}")
            if "invalid_structured_output" in policy.fallback_triggers:
                continue
            return res.model_copy(
                update={
                    "fallback_chain_tried": tried,
                    "fallback_from_provider": primary_provider if is_fallback else None,
                    "retry_count": total_retries,
                    "error_code": last_error_code,
                    "error_message": last_error_msg,
                    "warnings": res.warnings + rejection_notes,
                }
            )

        circuit_registry.record_success(cand.provider_id, cand.model_id, latency_ms=res.latency_ms)
        est_cost = res.estimated_cost if res.estimated_cost is not None else cost_dec.estimated_cost_usd
        pricing_status = res.pricing_status if res.pricing_status != "unknown" else cost_dec.pricing_status
        return res.model_copy(
            update={
                "estimated_cost": est_cost,
                "pricing_status": pricing_status,
                "fallback_chain_tried": tried,
                "fallback_from_provider": primary_provider if is_fallback else None,
                "retry_count": total_retries,
                "warnings": res.warnings + rejection_notes,
            }
        )

    final_status = "unresolved"
    if saw_privacy_block and not tried:
        final_status = "blocked_privacy"
    elif saw_budget_block and not tried:
        final_status = "blocked_budget"
    elif last_validation_status in {"invalid_json", "invalid_schema"}:
        final_status = last_validation_status

    return GenerationResult(
        provider=candidates[0].provider_id if candidates else "rules_only",
        model=candidates[0].model_id if candidates else "deterministic",
        content="",
        structured_data=None,
        latency_ms=0.0,
        validation_status=final_status,  # type: ignore[arg-type]
        pricing_status="unknown",
        fallback_chain_tried=tried,
        retry_count=total_retries,
        error_code=last_error_code or final_status,
        error_message=last_error_msg or "No authorized, healthy AI provider candidate was able to fulfill the request.",
        warnings=rejection_notes,
    )
