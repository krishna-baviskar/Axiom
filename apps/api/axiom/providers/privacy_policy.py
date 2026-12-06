"""Privacy enforcement, cloud consent disclosure, and local-vs-cloud verification."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from axiom.core.config import Settings
from axiom.core.errors import ValidationError
from axiom.providers.contracts import (
    CloudConsentRecord,
    ModelCapabilities,
    ProviderId,
    RoutingPolicyConfig,
)

PROVIDER_PRIVACY_DISCLOSURES: dict[ProviderId, dict[str, str]] = {
    "ollama_local": {
        "data_transmitted_summary": "None outside local host: only local loopback requests to installed local weights.",
        "third_party_infrastructure_notice": "Runs locally on host CPU/GPU via local Ollama (models tagged :cloud proxy externally and are blocked under strict local mode).",
        "retention_policy_summary": "Controlled solely by local host and AXIOM workspace retention settings.",
        "expected_cost_notice": "Local compute only ($0.00 API charge).",
    },
    "ollama_cloud": {
        "data_transmitted_summary": "Only untrusted-delimited excerpts/images required for the escalated clause or page (never full tender archives or credentials).",
        "third_party_infrastructure_notice": "Transmitted over HTTPS to Ollama Cloud (https://ollama.com) hosted infrastructure.",
        "retention_policy_summary": "Subject to your Ollama Cloud account retention and telemetry settings.",
        "expected_cost_notice": "Usage billed per Ollama Cloud tier/quota; unknown per-token pricing until reported unless verified.",
    },
    "openrouter": {
        "data_transmitted_summary": "Only untrusted-delimited excerpts/images for the escalated unit (never full archives or credentials).",
        "third_party_infrastructure_notice": "Transmitted via OpenRouter (https://openrouter.ai) to the selected upstream model provider; OpenRouter data-handling rules apply.",
        "retention_policy_summary": "Respects your OpenRouter account data/prompt logging settings.",
        "expected_cost_notice": "Dynamically priced per OpenRouter /models metadata (free models verified at $0 prompt/completion).",
    },
    "opencode_zen": {
        "data_transmitted_summary": "Only untrusted-delimited excerpts/images required for the escalated unit.",
        "third_party_infrastructure_notice": "Transmitted via OpenCode Zen (https://opencode.ai/zen/v1) to underlying OpenAI/Anthropic/Google/open-weight endpoints.",
        "retention_policy_summary": "Subject to OpenCode Zen console & upstream provider retention settings.",
        "expected_cost_notice": "Dynamic usage/cost per OpenCode Zen plan; unpriced models marked 'unknown' rather than assumed free.",
    },
    "gemini": {
        "data_transmitted_summary": "Only untrusted-delimited excerpts/images required for the escalated unit.",
        "third_party_infrastructure_notice": "Transmitted over HTTPS to Google Gemini API (generativelanguage.googleapis.com).",
        "retention_policy_summary": "Subject to Google Gemini API terms for your billing project/key.",
        "expected_cost_notice": "Metered per Google Gemini API tier pricing unless explicitly configured.",
    },
    "openai_compatible": {
        "data_transmitted_summary": "Only untrusted-delimited excerpts/images required for the escalated unit.",
        "third_party_infrastructure_notice": "Transmitted to the configured allowlisted OpenAI-compatible base URL.",
        "retention_policy_summary": "Controlled by your configured endpoint operator.",
        "expected_cost_notice": "Depends on endpoint operator; marked 'unknown' when pricing metadata is absent.",
    },
}


@dataclass(frozen=True, slots=True)
class PrivacyDecision:
    allowed: bool
    reason: str
    privacy_scope: str


def build_default_consent_records(existing: dict[str, CloudConsentRecord] | None = None) -> dict[str, CloudConsentRecord]:
    out: dict[str, CloudConsentRecord] = {}
    existing = existing or {}
    for pid, meta in PROVIDER_PRIVACY_DISCLOSURES.items():
        prev = existing.get(pid)
        out[pid] = CloudConsentRecord(
            provider_id=pid,
            authorized=(pid == "ollama_local") or bool(prev and prev.authorized),
            data_transmitted_summary=meta["data_transmitted_summary"],
            third_party_infrastructure_notice=meta["third_party_infrastructure_notice"],
            retention_policy_summary=meta["retention_policy_summary"],
            expected_cost_notice=meta["expected_cost_notice"],
            acknowledged_by=prev.acknowledged_by if prev else None,
            acknowledged_at=prev.acknowledged_at if prev else None,
        )
    return out


def evaluate_privacy_authorization(
    *,
    provider_id: ProviderId,
    capabilities: ModelCapabilities,
    policy: RoutingPolicyConfig | None,
    settings: Settings,
    request_external_authorized: bool,
    request_privacy_mode: str = "local_strict",
) -> PrivacyDecision:
    """Enforce zero unintended cloud transmission and true-local separation."""
    is_truly_local = provider_id == "ollama_local" and capabilities.is_truly_local and capabilities.locality == "local"
    if is_truly_local:
        return PrivacyDecision(
            allowed=True,
            reason="Verified truly local Ollama inference with zero external network transfer.",
            privacy_scope="local_strict",
        )

    effective_mode = policy.budget.ai_mode if policy else settings.ai_mode
    if effective_mode == "local_only" or request_privacy_mode in {"local_only", "local_strict"}:
        if provider_id == "ollama_local" and not capabilities.is_truly_local:
            return PrivacyDecision(
                allowed=False,
                reason=f"Ollama model '{capabilities.model_name}' delegates to a remote/cloud host (:cloud) and is disallowed under strict local-only mode.",
                privacy_scope="local_strict",
            )
        return PrivacyDecision(
            allowed=False,
            reason=f"Cloud provider '{provider_id}' blocked by local-only privacy policy.",
            privacy_scope="local_strict",
        )

    cloud_enabled = policy.budget.allow_cloud_processing if policy else settings.allow_cloud_processing
    if not cloud_enabled:
        return PrivacyDecision(
            allowed=False,
            reason=f"Cloud processing is disabled (AXIOM_ALLOW_CLOUD_PROCESSING=false); cannot send confidential fragments to '{provider_id}'.",
            privacy_scope="local_strict",
        )

    if not request_external_authorized:
        return PrivacyDecision(
            allowed=False,
            reason=f"Per-run external_data_authorized=true is required before transmitting fragments to '{provider_id}'.",
            privacy_scope="local_strict",
        )

    if policy and policy.provider_consents:
        consent = policy.provider_consents.get(provider_id)
        if consent is not None and not consent.authorized:
            return PrivacyDecision(
                allowed=False,
                reason=f"Provider '{provider_id}' does not have an acknowledged cloud consent record in this workspace.",
                privacy_scope="local_strict",
            )

    scope = "authorized_cloud_multimodal" if capabilities.supports_vision else "authorized_cloud_fragments"
    return PrivacyDecision(
        allowed=True,
        reason=f"Authorized external fragment transfer to '{provider_id}'.",
        privacy_scope=scope,
    )


def require_privacy_authorization(**kwargs) -> PrivacyDecision:
    decision = evaluate_privacy_authorization(**kwargs)
    if not decision.allowed:
        raise ValidationError(decision.reason, details={"privacy_scope": decision.privacy_scope})
    return decision


def stamp_consent(record: CloudConsentRecord, *, actor: str, authorized: bool) -> CloudConsentRecord:
    return record.model_copy(
        update={
            "authorized": authorized,
            "acknowledged_by": actor if authorized else None,
            "acknowledged_at": datetime.now(timezone.utc).isoformat() if authorized else None,
        }
    )
