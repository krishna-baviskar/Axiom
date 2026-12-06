"""Typed Pydantic contracts for the AXIOM Universal AI Gateway across all providers."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ProviderId = Literal[
    "openrouter",
    "ollama_cloud",
    "opencode_zen",
    "ollama_local",
    "gemini",
    "openai_compatible",
]

ALL_PROVIDER_IDS: tuple[ProviderId, ...] = (
    "ollama_local",
    "ollama_cloud",
    "openrouter",
    "opencode_zen",
    "gemini",
    "openai_compatible",
)

ProviderProtocol = Literal[
    "openai_chat",
    "openai_responses",
    "anthropic_messages",
    "gemini_generate",
    "ollama_chat",
]

AICostMode = Literal["local_only", "free_only", "cost_aware", "quality_first", "manual"]
RoutingPresetProfile = Literal["local_private", "free_cloud", "balanced", "high_accuracy", "custom"]
ProviderHealthState = Literal[
    "healthy",
    "degraded",
    "rate_limited",
    "temporarily_unavailable",
    "auth_failed",
    "circuit_open",
    "recovering",
]
PricingStatus = Literal["free", "paid", "unknown"]
ValidationStatus = Literal[
    "valid",
    "repaired_valid",
    "invalid_schema",
    "invalid_json",
    "unstructured",
    "error",
    "blocked_privacy",
    "blocked_budget",
    "unresolved",
]


class AxiomTaskType(str, Enum):
    DOCUMENT_CLASSIFICATION = "document_classification"
    TECHNICAL_REQUIREMENT_EXTRACTION = "technical_requirement_extraction"
    COMMERCIAL_REQUIREMENT_EXTRACTION = "commercial_requirement_extraction"
    PUMP_IDENTITY_RESOLUTION = "pump_identity_resolution"
    COMPLEX_CLAUSE_INTERPRETATION = "complex_clause_interpretation"
    CORRIGENDUM_RESOLUTION = "corrigendum_resolution"
    RESIDUAL_SEMANTIC_EXTRACTION = "residual_semantic_extraction"
    REVERSE_TENDER_RECONSTRUCTION = "reverse_tender_reconstruction"
    COMPETING_EVIDENCE_VERIFICATION = "competing_evidence_verification"
    CLARIFICATION_GENERATION = "clarification_generation"
    IMAGE_AND_DRAWING_UNDERSTANDING = "image_and_drawing_understanding"
    COPILOT_REASONING = "copilot_reasoning"
    COPILOT_SUMMARIZATION = "copilot_summarization"


ALL_AXIOM_TASKS: tuple[AxiomTaskType, ...] = tuple(AxiomTaskType)

_LEGACY_PROMPT_TO_TASK: dict[str, AxiomTaskType] = {
    "hybrid_escalation": AxiomTaskType.COMPLEX_CLAUSE_INTERPRETATION,
    "document_classification": AxiomTaskType.DOCUMENT_CLASSIFICATION,
    "technical_extraction": AxiomTaskType.TECHNICAL_REQUIREMENT_EXTRACTION,
    "commercial_extraction": AxiomTaskType.COMMERCIAL_REQUIREMENT_EXTRACTION,
    "pump_identity": AxiomTaskType.PUMP_IDENTITY_RESOLUTION,
    "corrigendum_resolution": AxiomTaskType.CORRIGENDUM_RESOLUTION,
    "residual_recovery": AxiomTaskType.RESIDUAL_SEMANTIC_EXTRACTION,
    "zero_loss_semantic_equivalence_advisory": AxiomTaskType.REVERSE_TENDER_RECONSTRUCTION,
    "independent_challenger": AxiomTaskType.COMPETING_EVIDENCE_VERIFICATION,
    "clarification_generation": AxiomTaskType.CLARIFICATION_GENERATION,
    "vision_ocr": AxiomTaskType.IMAGE_AND_DRAWING_UNDERSTANDING,
    "copilot": AxiomTaskType.COPILOT_REASONING,
    "copilot_chat": AxiomTaskType.COPILOT_REASONING,
    "copilot_summary": AxiomTaskType.COPILOT_SUMMARIZATION,
}


def canonicalize_provider_id(raw: str | None) -> ProviderId | None:
    """Map legacy provider strings ('ollama', 'openai') to canonical Phase 17 ProviderId."""
    if not raw or raw == "rules_only":
        return None
    mapping: dict[str, ProviderId] = {
        "ollama": "ollama_local",
        "ollama_local": "ollama_local",
        "ollama_cloud": "ollama_cloud",
        "openrouter": "openrouter",
        "opencode_zen": "opencode_zen",
        "gemini": "gemini",
        "openai": "openai_compatible",
        "openai_compatible": "openai_compatible",
        "custom": "openai_compatible",
    }
    return mapping.get(raw.strip().lower())


def resolve_task_type(raw: str) -> AxiomTaskType:
    """Resolve raw task identifier or legacy prompt ID into canonical AxiomTaskType."""
    clean = raw.strip().lower()
    if clean in _LEGACY_PROMPT_TO_TASK:
        return _LEGACY_PROMPT_TO_TASK[clean]
    for task in ALL_AXIOM_TASKS:
        if task.value == clean:
            return task
    return AxiomTaskType.COMPLEX_CLAUSE_INTERPRETATION


class PricingInfo(BaseModel):
    """Explicit pricing metadata; unknown pricing is never silently treated as free."""

    prompt_per_1m_usd: float | None = Field(default=None, ge=0.0)
    completion_per_1m_usd: float | None = Field(default=None, ge=0.0)
    image_per_unit_usd: float | None = Field(default=None, ge=0.0)
    is_free: bool | None = None
    pricing_known: bool = False
    pricing_status: PricingStatus = "unknown"
    currency: str = "USD"
    source: str = "provider_discovery"
    retrieved_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class ModelCapabilities(BaseModel):
    """Normalized model capability declaration supporting both Gateway and legacy callers."""

    model_config = ConfigDict(extra="ignore")

    provider_name: str
    model_name: str
    locality: Literal["local", "external_cloud"] = "local"
    is_truly_local: bool = False
    supports_text: bool = True
    supports_vision: bool = False
    supports_json_schema: bool = False
    supports_streaming: bool = False
    supports_tools: bool = False
    context_window: int | None = None
    max_output_tokens: int | None = None
    protocol: ProviderProtocol = "openai_chat"
    requires_external_authorization: bool = True
    data_sharing_notice: str = ""
    reliability_tier: Literal["compact", "standard", "frontier"] = "standard"

    @property
    def supports_images(self) -> bool:
        return self.supports_vision

    @property
    def max_context_tokens(self) -> int:
        return self.context_window or 32_768


class DiscoveredModel(BaseModel):
    """Unified model descriptor returned by dynamic discovery."""

    provider_id: ProviderId
    model_id: str
    display_name: str
    capabilities: ModelCapabilities
    pricing: PricingInfo = Field(default_factory=PricingInfo)
    protocol: ProviderProtocol
    model_revision: str | None = None
    is_truly_local: bool = False
    quantization: str | None = None
    parameter_size: str | None = None
    tags: list[str] = Field(default_factory=list)
    available: bool = True
    raw_metadata_summary: dict[str, Any] = Field(default_factory=dict)


class GenerationMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str
    images_b64: list[str] = Field(default_factory=list)


class GenerationRequest(BaseModel):
    """Unified gateway request contract."""

    task_type: str = AxiomTaskType.COMPLEX_CLAUSE_INTERPRETATION.value
    system_prompt: str
    messages: list[GenerationMessage] = Field(default_factory=list)
    response_schema: dict[str, Any] | None = None
    response_model_name: str | None = None
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    max_tokens: int = Field(default=2048, ge=1, le=65_536)
    timeout_seconds: float = Field(default=120.0, ge=1.0, le=600.0)
    privacy_mode: str = "local_strict"
    external_data_authorized: bool = False
    requires_vision: bool = False
    requires_json_schema: bool = False
    stream: bool = False
    preferred_provider: str | None = None
    preferred_model: str | None = None
    workspace_id: str | None = None
    tender_id: str | None = None
    processing_job_id: str | None = None
    prompt_version: str = "v1.0"
    schema_version: str = "axiom-schema-v2"
    bypass_cache: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


class GenerationResult(BaseModel):
    """Unified gateway generation result contract."""

    provider: str
    model: str
    protocol: ProviderProtocol = "openai_chat"
    content: str = ""
    structured_data: dict[str, Any] | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    estimated_cost: float | None = None
    actual_cost: float | None = None
    pricing_status: PricingStatus = "unknown"
    latency_ms: float = 0.0
    validation_status: ValidationStatus = "valid"
    finish_reason: str | None = None
    cache_hit: bool = False
    fallback_chain_tried: list[str] = Field(default_factory=list)
    fallback_from_provider: str | None = None
    retry_count: int = 0
    model_revision: str | None = None
    request_id: str | None = None
    warnings: list[str] = Field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None


class ProviderTestResult(BaseModel):
    provider_id: ProviderId
    endpoint: str
    reachable: bool
    authenticated: bool
    health_state: ProviderHealthState
    latency_ms: float = 0.0
    detail: str
    discovered_models_count: int = 0
    sample_models: list[str] = Field(default_factory=list)
    checked_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class ProviderHealthRecord(BaseModel):
    provider_id: ProviderId
    model_id: str = "__provider__"
    health_state: ProviderHealthState = "healthy"
    consecutive_failures: int = 0
    cooldown_seconds_remaining: float = 0.0
    last_latency_ms: float | None = None
    last_error_code: str | None = None
    last_checked_at: str | None = None


class CloudConsentRecord(BaseModel):
    provider_id: ProviderId
    authorized: bool = False
    data_transmitted_summary: str
    third_party_infrastructure_notice: str
    retention_policy_summary: str
    expected_cost_notice: str
    acknowledged_by: str | None = None
    acknowledged_at: str | None = None


class FallbackTarget(BaseModel):
    provider_id: ProviderId
    model_id: str


class TaskRoutingAssignment(BaseModel):
    task_type: AxiomTaskType
    primary_provider: ProviderId | None = None
    primary_model: str | None = None
    fallback_targets: list[FallbackTarget] = Field(default_factory=list)
    requires_vision: bool = False
    requires_json_schema: bool = False
    min_context_window: int = 8_192
    max_task_cost_usd: float | None = None
    verification_policy: Literal[
        "deterministic_only",
        "single_pass_verified",
        "escalate_on_uncertainty",
        "independent_challenger",
        "human_review_mandatory",
    ] = "escalate_on_uncertainty"
    deterministic_bypass_allowed: bool = True
    warnings: list[str] = Field(default_factory=list)


class BudgetConfig(BaseModel):
    ai_mode: AICostMode = "local_only"
    allow_paid_models: bool = False
    allow_paid_fallback: bool = False
    allow_cloud_processing: bool = False
    max_cost_per_tender_usd: float = Field(default=0.0, ge=0.0, le=10_000.0)
    max_token_budget: int = Field(default=120_000, ge=1000, le=10_000_000)
    max_ai_requests: int = Field(default=250, ge=1, le=50_000)
    max_retry_count: int = Field(default=2, ge=0, le=8)
    max_concurrent_requests: int = Field(default=2, ge=1, le=32)


class RoutingPolicyConfig(BaseModel):
    workspace_id: str
    preset_profile: RoutingPresetProfile = "local_private"
    budget: BudgetConfig = Field(default_factory=BudgetConfig)
    fallback_triggers: list[
        Literal[
            "rate_limit",
            "timeout",
            "outage",
            "unsupported_model",
            "invalid_structured_output",
            "network_error",
        ]
    ] = Field(
        default_factory=lambda: [
            "rate_limit",
            "timeout",
            "outage",
            "unsupported_model",
            "invalid_structured_output",
            "network_error",
        ]
    )
    default_fallback_chain: list[FallbackTarget] = Field(default_factory=list)
    task_assignments: dict[str, TaskRoutingAssignment] = Field(default_factory=dict)
    provider_consents: dict[str, CloudConsentRecord] = Field(default_factory=dict)
    enabled_providers: dict[str, bool] = Field(default_factory=dict)
    provider_base_urls: dict[str, str] = Field(default_factory=dict)
    provider_default_models: dict[str, str] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


class ExecutionTraceEntry(BaseModel):
    trace_id: str
    workspace_id: str
    tender_pack_id: str | None = None
    processing_job_id: str | None = None
    task_type: str
    provider_id: str
    model_id: str
    protocol: str
    status: str
    validation_status: str
    latency_ms: float
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    estimated_cost_usd: float | None = None
    actual_cost_usd: float | None = None
    pricing_status: PricingStatus = "unknown"
    cache_hit: bool = False
    fallback_from_provider: str | None = None
    retry_count: int = 0
    error_code: str | None = None
    created_at: str
