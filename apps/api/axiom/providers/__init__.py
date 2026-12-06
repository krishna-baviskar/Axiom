"""Unified AXIOM Universal AI Gateway package exporting all 6 providers and gateway components."""

from axiom.providers.base import (
    AIProvider,
    ProviderCancelledError,
    ProviderError,
    ProviderRequest,
    ProviderResponse,
    ProviderUsage,
    StructuredOutputValidationError,
)
from axiom.providers.budget import TokenBudgetExceededError, TokenBudgetTracker
from axiom.providers.circuit_breaker import CircuitBreakerRegistry, get_global_circuit_registry
from axiom.providers.connection_tester import run_provider_connection_test
from axiom.providers.contracts import (
    ALL_AXIOM_TASKS,
    ALL_PROVIDER_IDS,
    AxiomTaskType,
    BudgetConfig,
    CloudConsentRecord,
    DiscoveredModel,
    ExecutionTraceEntry,
    FallbackTarget,
    GenerationMessage,
    GenerationRequest,
    GenerationResult,
    ModelCapabilities,
    PricingInfo,
    ProviderHealthRecord,
    ProviderId,
    ProviderTestResult,
    RoutingPolicyConfig,
    TaskRoutingAssignment,
    canonicalize_provider_id,
)
from axiom.providers.cost_tracker import CostBudgetExceededError, evaluate_budget_eligibility
from axiom.providers.gateway import AIGateway, build_preset_policy, load_routing_policy, save_routing_policy
from axiom.providers.gemini_provider import GeminiProvider
from axiom.providers.model_discovery import ModelCatalogCache, ModelFilter, get_global_catalog_cache
from axiom.providers.ollama_cloud_provider import OllamaCloudProvider
from axiom.providers.ollama_local_provider import OllamaLocalProvider
from axiom.providers.ollama_provider import OllamaProvider
from axiom.providers.openai_compatible_provider import OpenAICompatibleProvider
from axiom.providers.opencode_zen_provider import OpenCodeZenProvider
from axiom.providers.openrouter_provider import OpenRouterProvider
from axiom.providers.rate_limiter import ProviderRateLimiter, get_global_rate_limiter
from axiom.providers.provider_health import get_provider_health, list_all_provider_health
from axiom.providers.registry import ProviderRegistry
from axiom.providers.retry_policy import RetryPolicy
from axiom.providers.structured_response import parse_structured_response
from axiom.providers.usage_tracker import AIUsageTracker, get_global_usage_tracker

SUPPORTED_PROVIDERS = ("rules_only", "ollama", "openai", "gemini", *ALL_PROVIDER_IDS)

__all__ = [
    "ALL_AXIOM_TASKS",
    "ALL_PROVIDER_IDS",
    "AIGateway",
    "AIProvider",
    "AIUsageTracker",
    "AxiomTaskType",
    "BudgetConfig",
    "CircuitBreakerRegistry",
    "CloudConsentRecord",
    "CostBudgetExceededError",
    "DiscoveredModel",
    "ExecutionTraceEntry",
    "FallbackTarget",
    "GeminiProvider",
    "GenerationMessage",
    "GenerationRequest",
    "GenerationResult",
    "ModelCapabilities",
    "ModelCatalogCache",
    "ModelFilter",
    "OllamaCloudProvider",
    "OllamaLocalProvider",
    "OllamaProvider",
    "OpenAICompatibleProvider",
    "OpenCodeZenProvider",
    "OpenRouterProvider",
    "PricingInfo",
    "ProviderCancelledError",
    "ProviderError",
    "ProviderHealthRecord",
    "ProviderId",
    "ProviderRateLimiter",
    "ProviderRegistry",
    "ProviderRequest",
    "ProviderResponse",
    "ProviderTestResult",
    "ProviderUsage",
    "RetryPolicy",
    "RoutingPolicyConfig",
    "SUPPORTED_PROVIDERS",
    "StructuredOutputValidationError",
    "TaskRoutingAssignment",
    "TokenBudgetExceededError",
    "TokenBudgetTracker",
    "build_preset_policy",
    "canonicalize_provider_id",
    "evaluate_budget_eligibility",
    "get_global_catalog_cache",
    "get_global_circuit_registry",
    "get_global_rate_limiter",
    "get_global_usage_tracker",
    "get_provider_health",
    "list_all_provider_health",
    "load_routing_policy",
    "parse_structured_response",
    "run_provider_connection_test",
    "save_routing_policy",
]
