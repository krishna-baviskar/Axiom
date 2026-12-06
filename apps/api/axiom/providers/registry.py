"""Workspace-aware ProviderRegistry resolving all 6 Phase 17 providers with SSRF enforcement."""

from __future__ import annotations

import httpx
from pydantic import SecretStr

from axiom.core.config import Settings
from axiom.core.errors import ValidationError
from axiom.providers.base import AIProvider
from axiom.providers.contracts import (
    ALL_PROVIDER_IDS,
    ProviderId,
    RoutingPolicyConfig,
    canonicalize_provider_id,
)
from axiom.providers.credential_store import get_provider_secret
from axiom.providers.gemini_provider import GeminiProvider
from axiom.providers.ollama_cloud_provider import OllamaCloudProvider
from axiom.providers.ollama_local_provider import OllamaLocalProvider
from axiom.providers.openai_compatible_provider import OpenAICompatibleProvider
from axiom.providers.opencode_zen_provider import OpenCodeZenProvider
from axiom.providers.openrouter_provider import OpenRouterProvider
from axiom.providers.retry_policy import RetryPolicy
from axiom.security.network import validate_provider_endpoint


class ProviderRegistry:
    """Resolves configured AI adapters safely, keeping local and cloud credentials strictly isolated."""

    @staticmethod
    def resolve_adapter(
        settings: Settings,
        provider_id: ProviderId,
        *,
        workspace_id: str | None = None,
        policy: RoutingPolicyConfig | None = None,
        model_override: str | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> AIProvider:
        retry_policy = RetryPolicy(
            max_attempts=1 + (policy.budget.max_retry_count if policy else settings.ai_max_retries),
            base_delay_seconds=0.25,
        )
        overrides = (policy.provider_base_urls if policy else {}) or {}
        default_models = (policy.provider_default_models if policy else {}) or {}

        if provider_id == "ollama_local":
            raw_url = (
                overrides.get("ollama_local")
                or (
                    settings.ollama_endpoint
                    if settings.ollama_endpoint != "http://127.0.0.1:11434"
                    else settings.ollama_local_base_url
                )
            )
            safe_url = validate_provider_endpoint(raw_url, provider_kind="ollama_local", settings=settings)
            return OllamaLocalProvider(
                base_url=safe_url,
                model_name=model_override or default_models.get("ollama_local") or settings.ai_model,
                retry_policy=retry_policy,
                transport=transport,
            )

        if provider_id == "ollama_cloud":
            raw_url = overrides.get("ollama_cloud") or settings.ollama_cloud_base_url
            safe_url = validate_provider_endpoint(raw_url, provider_kind="ollama_cloud", settings=settings)
            secret = get_provider_secret(settings, "ollama_cloud", workspace_id=workspace_id)
            return OllamaCloudProvider(
                base_url=safe_url,
                api_key=secret,
                model_name=model_override or default_models.get("ollama_cloud") or "qwen3-coder:480b",
                retry_policy=retry_policy,
                transport=transport,
            )

        if provider_id == "openrouter":
            raw_url = overrides.get("openrouter") or settings.openrouter_base_url
            safe_url = validate_provider_endpoint(raw_url, provider_kind="openrouter", settings=settings)
            secret = get_provider_secret(settings, "openrouter", workspace_id=workspace_id)
            return OpenRouterProvider(
                base_url=safe_url,
                api_key=secret,
                model_name=model_override or default_models.get("openrouter") or "openai/gpt-4o-mini",
                retry_policy=retry_policy,
                transport=transport,
            )

        if provider_id == "opencode_zen":
            raw_url = overrides.get("opencode_zen") or settings.opencode_zen_base_url
            safe_url = validate_provider_endpoint(raw_url, provider_kind="opencode_zen", settings=settings)
            secret = get_provider_secret(settings, "opencode_zen", workspace_id=workspace_id)
            return OpenCodeZenProvider(
                base_url=safe_url,
                api_key=secret,
                model_name=model_override or default_models.get("opencode_zen") or "big-pickle",
                retry_policy=retry_policy,
                transport=transport,
            )

        if provider_id == "gemini":
            secret = get_provider_secret(settings, "gemini", workspace_id=workspace_id)
            raw_url = overrides.get("gemini") or "https://generativelanguage.googleapis.com/v1beta"
            safe_url = validate_provider_endpoint(raw_url, provider_kind="gemini", settings=settings)
            return GeminiProvider(
                api_key=secret,
                model_name=model_override or default_models.get("gemini") or "gemini-2.5-flash",
                base_url=safe_url,
                retry_policy=retry_policy,
                transport=transport,
            )

        if provider_id == "openai_compatible":
            raw_url = (
                overrides.get("openai_compatible")
                or settings.custom_ai_base_url.strip()
                or settings.openai_base_url
            )
            safe_url = validate_provider_endpoint(raw_url, provider_kind="openai_compatible", settings=settings)
            secret = get_provider_secret(settings, "openai_compatible", workspace_id=workspace_id)
            return OpenAICompatibleProvider(
                base_url=safe_url,
                api_key=secret,
                model_name=model_override or default_models.get("openai_compatible") or settings.ai_model,
                retry_policy=retry_policy,
                transport=transport,
            )

        raise ValidationError(f"Unsupported provider_id '{provider_id}'.")

    @staticmethod
    def resolve_all_providers(
        settings: Settings,
        *,
        workspace_id: str | None = None,
        policy: RoutingPolicyConfig | None = None,
    ) -> dict[ProviderId, AIProvider]:
        out: dict[ProviderId, AIProvider] = {}
        for pid in ALL_PROVIDER_IDS:
            try:
                out[pid] = ProviderRegistry.resolve_adapter(
                    settings, pid, workspace_id=workspace_id, policy=policy
                )
            except ValidationError:
                # If an environment has invalid/unallowlisted override URL, skip auto-registering safely
                continue
        return out

    @staticmethod
    def resolve(settings: Settings) -> AIProvider | None:
        """Backward-compatible single active provider resolver."""
        if settings.ai_provider == "rules_only":
            return None
        pid = canonicalize_provider_id(settings.ai_provider)
        if pid is None:
            return None
        return ProviderRegistry.resolve_adapter(settings, pid)

    @staticmethod
    def describe_active(settings: Settings) -> dict[str, object]:
        provider = ProviderRegistry.resolve(settings)
        if provider is None:
            return {
                "provider_name": "rules_only",
                "available": True,
                "detail": "Deterministic rules-only extraction (zero external data sharing).",
                "capabilities": None,
            }
        caps = provider.discover_capabilities()
        available, detail = provider.check_available()
        return {
            "provider_name": caps.provider_name,
            "available": available,
            "detail": detail,
            "capabilities": {
                "model_name": caps.model_name,
                "locality": caps.locality,
                "is_truly_local": caps.is_truly_local,
                "supports_json_schema": caps.supports_json_schema,
                "supports_images": caps.supports_vision,
                "supports_vision": caps.supports_vision,
                "protocol": caps.protocol,
                "requires_external_authorization": caps.requires_external_authorization,
                "data_sharing_notice": caps.data_sharing_notice,
            },
        }
