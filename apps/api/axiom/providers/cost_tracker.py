"""Pre-request cost estimation, unknown-pricing safety, and tender budget enforcement."""

from __future__ import annotations

from dataclasses import dataclass

from axiom.core.errors import AxiomError
from axiom.providers.contracts import BudgetConfig, PricingInfo, PricingStatus, ProviderId


class CostBudgetExceededError(AxiomError):
    error_code = "ai_cost_budget_exceeded"
    status_code = 429


@dataclass(frozen=True, slots=True)
class CostCheckDecision:
    allowed: bool
    estimated_cost_usd: float | None
    pricing_status: PricingStatus
    reason: str


def estimate_request_cost(
    *,
    provider_id: ProviderId,
    pricing: PricingInfo | None,
    estimated_input_tokens: int,
    max_output_tokens: int,
) -> tuple[float | None, PricingStatus]:
    """Estimate USD cost strictly from known pricing; unknown pricing stays None (never assumed free)."""
    if provider_id == "ollama_local":
        # Strictly local inference has zero external API cost
        return (0.0, "free")

    if pricing is None or not pricing.pricing_known:
        return (None, "unknown")

    if pricing.is_free is True or (
        pricing.prompt_per_1m_usd == 0.0 and pricing.completion_per_1m_usd == 0.0
    ):
        return (0.0, "free")

    p_rate = pricing.prompt_per_1m_usd or 0.0
    c_rate = pricing.completion_per_1m_usd or 0.0
    est = ((estimated_input_tokens / 1_000_000.0) * p_rate) + ((max_output_tokens / 1_000_000.0) * c_rate)
    return (round(est, 8), "paid")


def evaluate_budget_eligibility(
    *,
    provider_id: ProviderId,
    model_id: str,
    is_truly_local: bool,
    pricing: PricingInfo | None,
    budget: BudgetConfig,
    spent_cost_usd: float,
    spent_tokens: int,
    requests_made: int,
    estimated_input_tokens: int,
    max_output_tokens: int,
    is_fallback: bool = False,
) -> CostCheckDecision:
    """Validate whether a candidate call complies with cost mode, paid rules, and tender caps."""
    if requests_made >= budget.max_ai_requests:
        return CostCheckDecision(
            allowed=False,
            estimated_cost_usd=None,
            pricing_status="unknown",
            reason=f"Tender AI request cap exhausted ({requests_made}/{budget.max_ai_requests}).",
        )

    if spent_tokens + estimated_input_tokens > budget.max_token_budget:
        return CostCheckDecision(
            allowed=False,
            estimated_cost_usd=None,
            pricing_status="unknown",
            reason=f"Tender AI token budget exhausted ({spent_tokens}/{budget.max_token_budget}).",
        )

    est_cost, status = estimate_request_cost(
        provider_id=provider_id,
        pricing=pricing,
        estimated_input_tokens=estimated_input_tokens,
        max_output_tokens=max_output_tokens,
    )
    # Local Ollama :cloud delegates aren't free local!
    if provider_id == "ollama_local" and not is_truly_local:
        est_cost, status = (None, "unknown")

    if budget.ai_mode == "local_only" and not is_truly_local:
        return CostCheckDecision(
            allowed=False,
            estimated_cost_usd=est_cost,
            pricing_status=status,
            reason=f"Model '{provider_id}:{model_id}' rejected in 'local_only' mode.",
        )

    if budget.ai_mode == "free_only":
        if status == "paid":
            return CostCheckDecision(
                allowed=False,
                estimated_cost_usd=est_cost,
                pricing_status=status,
                reason=f"Paid model '{provider_id}:{model_id}' blocked by 'free_only' mode.",
            )
        if status == "unknown" and not budget.allow_paid_models:
            return CostCheckDecision(
                allowed=False,
                estimated_cost_usd=None,
                pricing_status="unknown",
                reason=f"Model '{provider_id}:{model_id}' has unknown pricing; never assumed free in 'free_only' mode.",
            )

    if status == "paid" and not budget.allow_paid_models:
        return CostCheckDecision(
            allowed=False,
            estimated_cost_usd=est_cost,
            pricing_status=status,
            reason=f"Paid model '{provider_id}:{model_id}' requires AXIOM_ALLOW_PAID_MODELS=true.",
        )

    if is_fallback and status == "paid" and not budget.allow_paid_fallback:
        return CostCheckDecision(
            allowed=False,
            estimated_cost_usd=est_cost,
            pricing_status=status,
            reason=f"Paid fallback to '{provider_id}:{model_id}' prohibited by allow_paid_fallback=false.",
        )

    if est_cost is not None and est_cost > 0 and budget.max_cost_per_tender_usd >= 0:
        if budget.max_cost_per_tender_usd == 0 and status == "paid":
            return CostCheckDecision(
                allowed=False,
                estimated_cost_usd=est_cost,
                pricing_status=status,
                reason="max_cost_per_tender_usd is 0; paid model call blocked.",
            )
        if budget.max_cost_per_tender_usd > 0 and (spent_cost_usd + est_cost) > budget.max_cost_per_tender_usd:
            return CostCheckDecision(
                allowed=False,
                estimated_cost_usd=est_cost,
                pricing_status=status,
                reason=f"Tender cost cap exceeded (${spent_cost_usd:.4f} + ~${est_cost:.4f} > ${budget.max_cost_per_tender_usd:.4f}).",
            )

    return CostCheckDecision(
        allowed=True,
        estimated_cost_usd=est_cost,
        pricing_status=status,
        reason="Within budget and cost mode constraints.",
    )
