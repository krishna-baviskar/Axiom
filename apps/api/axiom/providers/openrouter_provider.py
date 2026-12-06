"""OpenRouter AI Gateway provider (https://openrouter.ai/api/v1) with dynamic catalog & pricing."""

from __future__ import annotations

import threading
import time
from typing import Any

import httpx
from pydantic import SecretStr

from axiom.providers.base import AIProvider, ProviderCancelledError
from axiom.providers.capability_registry import build_openrouter_discovered_model
from axiom.providers.contracts import (
    DiscoveredModel,
    GenerationRequest,
    GenerationResult,
    ModelCapabilities,
    ProviderTestResult,
)
from axiom.providers.response_normalizer import (
    build_protocol_payload,
    classify_http_error,
    normalize_provider_json_response,
    parse_sse_or_ndjson_stream,
)
from axiom.providers.retry_policy import RetryPolicy
from axiom.providers.structured_response import parse_json_payload_with_repair, validate_against_schema


class OpenRouterProvider(AIProvider):
    """OpenRouter provider querying dynamic /models metadata with Bearer authentication."""

    provider_name = "openrouter"

    def __init__(
        self,
        *,
        api_key: SecretStr,
        model_name: str = "openai/gpt-4o-mini",
        base_url: str = "https://openrouter.ai/api/v1",
        app_referer: str = "https://axiom-tender.local",
        app_title: str = "AXIOM Universal AI Gateway",
        retry_policy: RetryPolicy | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        super().__init__(transport=transport)
        self._api_key = api_key
        self._model_name = model_name
        self._base_url = base_url.rstrip("/")
        self._app_referer = app_referer
        self._app_title = app_title
        self._retry = retry_policy or RetryPolicy(max_attempts=2, base_delay_seconds=0.3)
        self._catalog_by_id: dict[str, DiscoveredModel] = {}

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._api_key.get_secret_value()}",
            "Content-Type": "application/json",
            "HTTP-Referer": self._app_referer,
            "X-Title": self._app_title,
        }

    def discover_capabilities(self, model_name: str | None = None) -> ModelCapabilities:
        target = model_name or self._model_name
        cached = self._catalog_by_id.get(target)
        if cached is not None:
            return cached.capabilities
        lowered = target.lower()
        return ModelCapabilities(
            provider_name=self.provider_name,
            model_name=target,
            locality="external_cloud",
            is_truly_local=False,
            supports_text=True,
            supports_vision=any(k in lowered for k in ("vision", "4o", "claude-3", "gemini", "vl")),
            supports_json_schema=any(k in lowered for k in ("openai/", "gpt-", "gemini", "claude", "qwen", "llama")),
            supports_streaming=True,
            context_window=128_000,
            protocol="openai_chat",
            requires_external_authorization=True,
            data_sharing_notice=f"Selected document fragments sent to OpenRouter ({target}); respects account retention controls.",
        )

    def check_available(self) -> tuple[bool, str]:
        if not self._api_key.get_secret_value().strip():
            return (False, "OpenRouter API key is not configured.")
        return (True, f"OpenRouter configured ({self._model_name}).")

    def list_models(self, *, refresh: bool = False) -> list[DiscoveredModel]:
        _ = refresh
        client = self._get_http_client()
        headers = {}
        key_val = self._api_key.get_secret_value().strip()
        if key_val:
            headers["Authorization"] = f"Bearer {key_val}"
        try:
            resp = client.get(f"{self._base_url}/models", headers=headers, timeout=12.0)
        except Exception as exc:
            raise classify_http_error(provider_id=self.provider_name, model_id=None, exc=exc) from exc
        if resp.status_code >= 400:
            raise classify_http_error(provider_id=self.provider_name, model_id=None, response=resp)

        raw_list = resp.json().get("data") or []
        models: list[DiscoveredModel] = []
        for entry in raw_list:
            if not isinstance(entry, dict) or not entry.get("id"):
                continue
            item = build_openrouter_discovered_model(entry)
            models.append(item)
            self._catalog_by_id[item.model_id] = item
        return models

    def test_connection(self, *, timeout_seconds: float = 8.0) -> ProviderTestResult:
        t0 = time.perf_counter()
        key_val = self._api_key.get_secret_value().strip()
        if not key_val:
            return ProviderTestResult(
                provider_id="openrouter",
                endpoint=self._base_url,
                reachable=False,
                authenticated=False,
                health_state="auth_failed",
                detail="OpenRouter API key is missing.",
            )

        client = self._get_http_client()
        try:
            # Verify actual API key validity first via /auth/key, falling back if endpoint unavailable
            auth_resp = client.get(
                f"{self._base_url}/auth/key",
                headers={"Authorization": f"Bearer {key_val}"},
                timeout=timeout_seconds,
            )
            if auth_resp.status_code in {401, 403}:
                return ProviderTestResult(
                    provider_id="openrouter",
                    endpoint=self._base_url,
                    reachable=True,
                    authenticated=False,
                    health_state="auth_failed",
                    latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                    detail=f"OpenRouter rejected API key (HTTP {auth_resp.status_code}).",
                )
            models_resp = client.get(
                f"{self._base_url}/models",
                headers={"Authorization": f"Bearer {key_val}"},
                timeout=timeout_seconds,
            )
            if models_resp.status_code in {401, 403}:
                return ProviderTestResult(
                    provider_id="openrouter",
                    endpoint=self._base_url,
                    reachable=True,
                    authenticated=False,
                    health_state="auth_failed",
                    latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                    detail="OpenRouter /models rejected API key.",
                )
            models_resp.raise_for_status()
            models = self.list_models(refresh=True)
            latency = round((time.perf_counter() - t0) * 1000.0, 2)
            return ProviderTestResult(
                provider_id="openrouter",
                endpoint=self._base_url,
                reachable=True,
                authenticated=True,
                health_state="healthy",
                latency_ms=latency,
                detail=f"Authenticated to OpenRouter ({len(models)} dynamic model(s) discovered).",
                discovered_models_count=len(models),
                sample_models=[m.model_id for m in models[:8]],
            )
        except Exception as exc:
            err = exc if isinstance(exc, Exception) else Exception(str(exc))
            return ProviderTestResult(
                provider_id="openrouter",
                endpoint=self._base_url,
                reachable=False,
                authenticated=False,
                health_state="temporarily_unavailable",
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                detail=f"OpenRouter connection failed ({type(err).__name__}).",
            )

    def generate(
        self,
        request: GenerationRequest,
        *,
        model_name: str | None = None,
        cancel_event: threading.Event | None = None,
    ) -> GenerationResult:
        t0 = time.perf_counter()
        if cancel_event and cancel_event.is_set():
            raise ProviderCancelledError("OpenRouter request cancelled.")
        if not self._api_key.get_secret_value().strip():
            raise classify_http_error(
                provider_id=self.provider_name,
                model_id=model_name or self._model_name,
                response=httpx.Response(401, json={"error": {"message": "OpenRouter API key is missing."}}),
            )

        target_model = model_name or request.preferred_model or self._model_name
        caps = self.discover_capabilities(target_model)
        extra_opts: dict[str, Any] = {}
        if request.response_schema and caps.supports_json_schema:
            extra_opts["provider"] = {"require_parameters": True}
        if request.stream:
            extra_opts["stream_options"] = {"include_usage": True}

        payload = build_protocol_payload(
            protocol="openai_chat",
            model_id=target_model,
            system_prompt=request.system_prompt,
            messages=request.messages,
            temperature=request.temperature,
            max_tokens=request.max_tokens,
            response_schema=request.response_schema,
            response_model_name=request.response_model_name,
            supports_json_schema=caps.supports_json_schema,
            supports_vision=caps.supports_vision,
            stream=request.stream,
            extra_options=extra_opts,
        )

        resp, retries = self._execute_http_post(
            url=f"{self._base_url}/chat/completions",
            headers=self._headers(),
            payload=payload,
            timeout_seconds=request.timeout_seconds,
            retry_policy=self._retry,
            model_id=target_model,
            cancel_event=cancel_event,
        )
        ctype = resp.headers.get("content-type", "").lower()
        if request.stream or "text/event-stream" in ctype:
            norm = parse_sse_or_ndjson_stream(protocol="openai_chat", raw_body=resp.text)
        else:
            norm = normalize_provider_json_response(
                protocol="openai_chat", data=dict(resp.json()), headers=resp.headers
            )

        structured_data = None
        validation_status = "unstructured"
        warnings: list[str] = []
        if request.response_schema is not None:
            parsed, status, warn = parse_json_payload_with_repair(norm.raw_text, allow_repair=True)
            warnings.extend(warn)
            if parsed is not None:
                ok_schema, schema_errs = validate_against_schema(parsed, request.response_schema)
                if ok_schema:
                    structured_data = parsed
                    validation_status = status
                else:
                    validation_status = "invalid_schema"
                    warnings.extend(schema_errs)
            else:
                validation_status = status

        catalog_item = self._catalog_by_id.get(target_model)
        pricing_status = catalog_item.pricing.pricing_status if catalog_item else "unknown"
        if norm.actual_cost_usd == 0.0 and pricing_status == "unknown":
            pricing_status = "free"

        return GenerationResult(
            provider=self.provider_name,
            model=target_model,
            protocol="openai_chat",
            content=norm.raw_text,
            structured_data=structured_data,
            input_tokens=norm.input_tokens,
            output_tokens=norm.output_tokens,
            total_tokens=norm.total_tokens,
            actual_cost=norm.actual_cost_usd,
            pricing_status=pricing_status,
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            validation_status=validation_status,  # type: ignore[arg-type]
            finish_reason=norm.finish_reason,
            retry_count=retries,
            model_revision=catalog_item.model_revision if catalog_item else None,
            request_id=norm.request_id,
            warnings=warnings,
        )
