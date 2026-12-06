"""Versioned protocol/capability metadata and dynamic OpenRouter/Ollama/Zen parsers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from axiom.providers.contracts import (
    AxiomTaskType,
    DiscoveredModel,
    ModelCapabilities,
    PricingInfo,
    PricingStatus,
    ProviderId,
    ProviderProtocol,
)

# Documented OpenCode Zen protocol mapping version — NEVER hardcoded as OpenRouter free models.
OPENCODE_ZEN_PROTOCOL_CATALOG_VERSION = "2026-12-zen-v1"

OPENCODE_ZEN_FAMILY_PROTOCOLS: tuple[tuple[tuple[str, ...], ProviderProtocol, bool, bool, int], ...] = (
    # (prefix patterns, protocol, supports_json_schema, supports_vision, default_context_window)
    (("gpt-", "o1", "o3", "o4"), "openai_responses", True, True, 200_000),
    (("claude-",), "anthropic_messages", True, True, 200_000),
    (("gemini-",), "gemini_generate", True, True, 1_000_000),
    (("glm-", "kimi-", "qwen", "deepseek", "big-pickle", "minimax", "llama", "mistral", "grok"), "openai_chat", True, False, 128_000),
)

# Documented fallback catalog used ONLY when discovery returns minimal fields for OpenCode Zen
OPENCODE_ZEN_DOCUMENTED_MODELS: dict[str, dict[str, Any]] = {
    "big-pickle": {"protocol": "openai_chat", "context_window": 128_000, "supports_vision": False, "supports_json_schema": True},
    "glm-4.6": {"protocol": "openai_chat", "context_window": 128_000, "supports_vision": False, "supports_json_schema": True},
    "kimi-k2": {"protocol": "openai_chat", "context_window": 128_000, "supports_vision": False, "supports_json_schema": True},
    "qwen3-coder": {"protocol": "openai_chat", "context_window": 128_000, "supports_vision": False, "supports_json_schema": True},
    "gpt-5": {"protocol": "openai_responses", "context_window": 200_000, "supports_vision": True, "supports_json_schema": True},
    "gpt-5.2-codex": {"protocol": "openai_responses", "context_window": 200_000, "supports_vision": True, "supports_json_schema": True},
    "claude-sonnet-4-5": {"protocol": "anthropic_messages", "context_window": 200_000, "supports_vision": True, "supports_json_schema": True},
    "gemini-2.5-flash": {"protocol": "gemini_generate", "context_window": 1_000_000, "supports_vision": True, "supports_json_schema": True},
}


@dataclass(frozen=True, slots=True)
class TaskCapabilityRequirement:
    task_type: AxiomTaskType
    requires_json_schema: bool
    requires_vision: bool
    min_context_window: int
    deterministic_bypass_eligible: bool
    min_reliability_tier: str
    description: str


TASK_REQUIREMENTS: dict[AxiomTaskType, TaskCapabilityRequirement] = {
    AxiomTaskType.DOCUMENT_CLASSIFICATION: TaskCapabilityRequirement(
        task_type=AxiomTaskType.DOCUMENT_CLASSIFICATION,
        requires_json_schema=True,
        requires_vision=False,
        min_context_window=8_192,
        deterministic_bypass_eligible=True,
        min_reliability_tier="compact",
        description="Classify tender pack documents when heuristic MIME/header signals are inconclusive.",
    ),
    AxiomTaskType.TECHNICAL_REQUIREMENT_EXTRACTION: TaskCapabilityRequirement(
        task_type=AxiomTaskType.TECHNICAL_REQUIREMENT_EXTRACTION,
        requires_json_schema=True,
        requires_vision=False,
        min_context_window=16_384,
        deterministic_bypass_eligible=True,
        min_reliability_tier="standard",
        description="Extract pump duty points, pressures, materials, motors, and exceptions from narrative clauses.",
    ),
    AxiomTaskType.COMMERCIAL_REQUIREMENT_EXTRACTION: TaskCapabilityRequirement(
        task_type=AxiomTaskType.COMMERCIAL_REQUIREMENT_EXTRACTION,
        requires_json_schema=True,
        requires_vision=False,
        min_context_window=16_384,
        deterministic_bypass_eligible=True,
        min_reliability_tier="standard",
        description="Extract payment, warranty, LD, bid bond, and eligibility obligations with deadlines.",
    ),
    AxiomTaskType.PUMP_IDENTITY_RESOLUTION: TaskCapabilityRequirement(
        task_type=AxiomTaskType.PUMP_IDENTITY_RESOLUTION,
        requires_json_schema=True,
        requires_vision=False,
        min_context_window=16_384,
        deterministic_bypass_eligible=True,
        min_reliability_tier="standard",
        description="Disambiguate equipment tags, aliases, and lifecycle classes across BOQ and narrative sheets.",
    ),
    AxiomTaskType.COMPLEX_CLAUSE_INTERPRETATION: TaskCapabilityRequirement(
        task_type=AxiomTaskType.COMPLEX_CLAUSE_INTERPRETATION,
        requires_json_schema=True,
        requires_vision=False,
        min_context_window=24_576,
        deterministic_bypass_eligible=False,
        min_reliability_tier="standard",
        description="Interpret multi-conditional, OR-branched, or unusual bespoke tender specifications.",
    ),
    AxiomTaskType.CORRIGENDUM_RESOLUTION: TaskCapabilityRequirement(
        task_type=AxiomTaskType.CORRIGENDUM_RESOLUTION,
        requires_json_schema=True,
        requires_vision=False,
        min_context_window=32_768,
        deterministic_bypass_eligible=False,
        min_reliability_tier="frontier",
        description="Resolve surgical addendum precedence and scope overrides without altering unrelated obligations.",
    ),
    AxiomTaskType.RESIDUAL_SEMANTIC_EXTRACTION: TaskCapabilityRequirement(
        task_type=AxiomTaskType.RESIDUAL_SEMANTIC_EXTRACTION,
        requires_json_schema=True,
        requires_vision=False,
        min_context_window=16_384,
        deterministic_bypass_eligible=True,
        min_reliability_tier="standard",
        description="Recover latent requirements inside partially covered text spans detected by Zero-Loss.",
    ),
    AxiomTaskType.REVERSE_TENDER_RECONSTRUCTION: TaskCapabilityRequirement(
        task_type=AxiomTaskType.REVERSE_TENDER_RECONSTRUCTION,
        requires_json_schema=True,
        requires_vision=False,
        min_context_window=16_384,
        deterministic_bypass_eligible=True,
        min_reliability_tier="standard",
        description="Advisory semantic equivalence verification against reverse-compiled obligations.",
    ),
    AxiomTaskType.COMPETING_EVIDENCE_VERIFICATION: TaskCapabilityRequirement(
        task_type=AxiomTaskType.COMPETING_EVIDENCE_VERIFICATION,
        requires_json_schema=True,
        requires_vision=False,
        min_context_window=24_576,
        deterministic_bypass_eligible=True,
        min_reliability_tier="frontier",
        description="Independent challenger audit verifying high-risk obligations against contradictory spans.",
    ),
    AxiomTaskType.CLARIFICATION_GENERATION: TaskCapabilityRequirement(
        task_type=AxiomTaskType.CLARIFICATION_GENERATION,
        requires_json_schema=True,
        requires_vision=False,
        min_context_window=16_384,
        deterministic_bypass_eligible=True,
        min_reliability_tier="standard",
        description="Draft concise, evidence-cited pre-bid clarification questions for unresolved gaps.",
    ),
    AxiomTaskType.IMAGE_AND_DRAWING_UNDERSTANDING: TaskCapabilityRequirement(
        task_type=AxiomTaskType.IMAGE_AND_DRAWING_UNDERSTANDING,
        requires_json_schema=True,
        requires_vision=True,
        min_context_window=16_384,
        deterministic_bypass_eligible=False,
        min_reliability_tier="standard",
        description="Analyze scanned pump datasheets, curve images, and annotated engineering drawings.",
    ),
    AxiomTaskType.COPILOT_REASONING: TaskCapabilityRequirement(
        task_type=AxiomTaskType.COPILOT_REASONING,
        requires_json_schema=False,
        requires_vision=False,
        min_context_window=16_384,
        deterministic_bypass_eligible=True,
        min_reliability_tier="standard",
        description="Context-aware AXIOM Copilot agentic planning, tool synthesis, and engineering explanation.",
    ),
    AxiomTaskType.COPILOT_SUMMARIZATION: TaskCapabilityRequirement(
        task_type=AxiomTaskType.COPILOT_SUMMARIZATION,
        requires_json_schema=False,
        requires_vision=False,
        min_context_window=8_192,
        deterministic_bypass_eligible=True,
        min_reliability_tier="compact",
        description="Budgeted conversation history compression and context summarization for AXIOM Copilot.",
    ),
}


def resolve_opencode_zen_protocol(model_id: str, metadata: dict[str, Any] | None = None) -> tuple[ProviderProtocol, bool, bool, int]:
    """Map an OpenCode Zen model ID cleanly to its documented API protocol and capabilities."""
    clean = model_id.removeprefix("opencode/").strip().lower()
    meta = metadata or {}

    explicit_format = str(meta.get("api_format") or meta.get("protocol") or meta.get("endpoint_type") or "").lower()
    if explicit_format in {"responses", "openai_responses"}:
        return ("openai_responses", True, any(k in clean for k in ("gpt-5", "gpt-4o", "vision")), int(meta.get("context_length") or 200_000))
    if explicit_format in {"messages", "anthropic", "anthropic_messages"}:
        return ("anthropic_messages", True, True, int(meta.get("context_length") or 200_000))
    if explicit_format in {"gemini", "gemini_generate", "google"}:
        return ("gemini_generate", True, True, int(meta.get("context_length") or 1_000_000))
    if explicit_format in {"chat", "chat_completions", "openai_chat", "openai-compatible"}:
        return ("openai_chat", True, bool(meta.get("supports_vision", False)), int(meta.get("context_length") or 128_000))

    if clean in OPENCODE_ZEN_DOCUMENTED_MODELS:
        doc = OPENCODE_ZEN_DOCUMENTED_MODELS[clean]
        return (
            doc["protocol"],
            bool(doc.get("supports_json_schema", True)),
            bool(doc.get("supports_vision", False)),
            int(doc.get("context_window") or 128_000),
        )

    for prefixes, proto, schema_ok, vis_ok, ctx in OPENCODE_ZEN_FAMILY_PROTOCOLS:
        if any(clean.startswith(p) or f"/{p}" in clean for p in prefixes):
            return (proto, schema_ok, vis_ok, ctx)

    return ("openai_chat", True, False, 128_000)


def parse_openrouter_pricing(raw_pricing: dict[str, Any] | None) -> PricingInfo:
    """Dynamically parse OpenRouter per-token strings; unknown pricing stays 'unknown' (never assumed free)."""
    if not isinstance(raw_pricing, dict) or not raw_pricing:
        return PricingInfo(pricing_known=False, pricing_status="unknown", is_free=None, source="openrouter_api")

    prompt_raw = raw_pricing.get("prompt")
    comp_raw = raw_pricing.get("completion")
    img_raw = raw_pricing.get("image")

    try:
        prompt_val = float(prompt_raw) if prompt_raw is not None else None
        comp_val = float(comp_raw) if comp_raw is not None else None
        img_val = float(img_raw) if img_raw is not None else None
    except (TypeError, ValueError):
        return PricingInfo(pricing_known=False, pricing_status="unknown", is_free=None, source="openrouter_api")

    if prompt_val is None or comp_val is None or prompt_val < 0 or comp_val < 0:
        return PricingInfo(pricing_known=False, pricing_status="unknown", is_free=None, source="openrouter_api")

    is_free = (prompt_val == 0.0) and (comp_val == 0.0) and (img_val in (None, 0.0))
    status: PricingStatus = "free" if is_free else "paid"
    return PricingInfo(
        prompt_per_1m_usd=round(prompt_val * 1_000_000.0, 6),
        completion_per_1m_usd=round(comp_val * 1_000_000.0, 6),
        image_per_unit_usd=img_val,
        is_free=is_free,
        pricing_known=True,
        pricing_status=status,
        source="openrouter_api",
    )


def build_openrouter_discovered_model(entry: dict[str, Any]) -> DiscoveredModel:
    """Convert one OpenRouter /models JSON record into normalized DiscoveredModel."""
    model_id = str(entry.get("id") or "")
    display_name = str(entry.get("name") or model_id)
    arch = entry.get("architecture") or {}
    input_mods = [str(m).lower() for m in (arch.get("input_modalities") or [])]
    modality_str = str(arch.get("modality") or "").lower()
    supported_params = {str(p).lower() for p in (entry.get("supported_parameters") or [])}
    supports_vision = "image" in input_mods or "image" in modality_str.split("->")[0]
    supports_schema = bool(
        {"structured_outputs", "response_format", "json_schema"} & supported_params
    )
    top_prov = entry.get("top_provider") or {}
    context_len = entry.get("context_length") or top_prov.get("context_length")
    max_completion = top_prov.get("max_completion_tokens")
    pricing = parse_openrouter_pricing(entry.get("pricing"))

    tier = "frontier" if any(k in model_id.lower() for k in ("opus", "sonnet", "gpt-4o", "gpt-5", "pro", "405b", "72b", "70b")) else "standard"
    if any(k in model_id.lower() for k in ("mini", "flash", "7b", "8b", "3b", "nano")):
        tier = "compact"

    caps = ModelCapabilities(
        provider_name="openrouter",
        model_name=model_id,
        locality="external_cloud",
        is_truly_local=False,
        supports_text=True,
        supports_vision=supports_vision,
        supports_json_schema=supports_schema,
        supports_streaming=True,
        supports_tools="tools" in supported_params,
        context_window=int(context_len) if context_len else None,
        max_output_tokens=int(max_completion) if max_completion else None,
        protocol="openai_chat",
        requires_external_authorization=True,
        data_sharing_notice=f"Selected excerpts sent to OpenRouter API routing to model '{model_id}'.",
        reliability_tier=tier,  # type: ignore[arg-type]
    )
    tags = []
    if pricing.is_free:
        tags.append("free")
    elif pricing.pricing_status == "paid":
        tags.append("paid")
    if supports_vision:
        tags.append("vision")
    if supports_schema:
        tags.append("json_schema")

    return DiscoveredModel(
        provider_id="openrouter",
        model_id=model_id,
        display_name=display_name,
        capabilities=caps,
        pricing=pricing,
        protocol="openai_chat",
        model_revision=str(entry.get("created")) if entry.get("created") is not None else None,
        is_truly_local=False,
        tags=tags,
        available=True,
        raw_metadata_summary={
            "supported_parameters": sorted(supported_params),
            "modality": arch.get("modality"),
            "per_request_limits": entry.get("per_request_limits"),
        },
    )


def infer_reliability_tier(model_name: str, parameter_size: str | None = None) -> str:
    lowered = f"{model_name} {parameter_size or ''}".lower()
    if any(k in lowered for k in ("70b", "72b", "120b", "405b", "671b", "pro", "opus", "sonnet", "gpt-4o", "gpt-5", "32b")):
        return "frontier"
    if any(k in lowered for k in ("1b", "3b", "4b", "7b", "8b", "mini", "nano", "flash", "haiku", "micro")):
        return "compact"
    return "standard"
