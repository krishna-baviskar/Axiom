"""OpenCode Zen gateway adapter routing each model family cleanly to its documented native protocol."""

from __future__ import annotations

import threading
import time
from typing import Any

import httpx
from pydantic import SecretStr

from axiom.providers.base import AIProvider, ProviderCancelledError
from axiom.providers.capability_registry import (
    OPENCODE_ZEN_PROTOCOL_CATALOG_VERSION,
    infer_reliability_tier,
    resolve_opencode_zen_protocol,
)
from axiom.providers.contracts import (
    DiscoveredModel,
    GenerationRequest,
    GenerationResult,
    ModelCapabilities,
    PricingInfo,
    ProviderProtocol,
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


class OpenCodeZenProvider(AIProvider):
    """OpenCode Zen adapter (https://opencode.ai/zen/v1) dispatching across OpenAI/Anthropic/Gemini protocols."""

    provider_name = "opencode_zen"

    def __init__(
        self,
        *,
        api_key: SecretStr,
        model_name: str = "big-pickle",
        base_url: str = "https://opencode.ai/zen/v1",
        retry_policy: RetryPolicy | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        super().__init__(transport=transport)
        self._api_key = api_key
        self._model_name = model_name.removeprefix("opencode/")
        self._base_url = base_url.rstrip("/")
        self._retry = retry_policy or RetryPolicy(max_attempts=2, base_delay_seconds=0.35)
        self._catalog: dict[str, DiscoveredModel] = {}

    def _endpoint_and_headers_for_protocol(
        self,
        *,
        protocol: ProviderProtocol,
        model_id: str,
        stream: bool = False,
    ) -> tuple[str, dict[str, str]]:
        key_val = self._api_key.get_secret_value().strip()
        clean_model = model_id.removeprefix("opencode/")
        common_headers = {"Content-Type": "application/json"}

        if protocol == "openai_responses":
            return (
                f"{self._base_url}/responses",
                {**common_headers, "Authorization": f"Bearer {key_val}"},
            )
        if protocol == "anthropic_messages":
            return (
                f"{self._base_url}/messages",
                {
                    **common_headers,
                    "x-api-key": key_val,
                    "Authorization": f"Bearer {key_val}",
                    "anthropic-version": "2023-06-01",
                },
            )
        if protocol == "gemini_generate":
            suffix = ":streamGenerateContent?alt=sse" if stream else ":generateContent"
            return (
                f"{self._base_url}/models/{clean_model}{suffix}",
                {
                    **common_headers,
                    "x-goog-api-key": key_val,
                    "Authorization": f"Bearer {key_val}",
                },
            )
        # openai_chat
        return (
            f"{self._base_url}/chat/completions",
            {**common_headers, "Authorization": f"Bearer {key_val}"},
        )

    def _parse_zen_pricing(self, entry: dict[str, Any]) -> PricingInfo:
        raw_p = entry.get("pricing")
        if not isinstance(raw_p, dict):
            # Never assume unpriced or previously free models remain free
            return PricingInfo(
                pricing_known=False,
                pricing_status="unknown",
                is_free=None,
                source="opencode_zen_api",
            )
        try:
            in_p = raw_p.get("input") or raw_p.get("prompt")
            out_p = raw_p.get("output") or raw_p.get("completion")
            if in_p is None or out_p is None:
                return PricingInfo(pricing_known=False, pricing_status="unknown", is_free=None, source="opencode_zen_api")
            in_f = float(in_p)
            out_f = float(out_p)
            is_free = (in_f == 0.0) and (out_f == 0.0)
            return PricingInfo(
                prompt_per_1m_usd=in_f,
                completion_per_1m_usd=out_f,
                is_free=is_free,
                pricing_known=True,
                pricing_status="free" if is_free else "paid",
                source="opencode_zen_api",
            )
        except (TypeError, ValueError):
            return PricingInfo(pricing_known=False, pricing_status="unknown", is_free=None, source="opencode_zen_api")

    def discover_capabilities(self, model_name: str | None = None) -> ModelCapabilities:
        target = (model_name or self._model_name).removeprefix("opencode/")
        cached = self._catalog.get(target)
        if cached is not None:
            return cached.capabilities
        proto, schema_ok, vision_ok, ctx = resolve_opencode_zen_protocol(target)
        return ModelCapabilities(
            provider_name=self.provider_name,
            model_name=target,
            locality="external_cloud",
            is_truly_local=False,
            supports_text=True,
            supports_vision=vision_ok,
            supports_json_schema=schema_ok,
            supports_streaming=True,
            context_window=ctx,
            protocol=proto,
            requires_external_authorization=True,
            data_sharing_notice=(
                f"Escalated document fragments transmitted to OpenCode Zen ({self._base_url}) via '{proto}' for '{target}'."
            ),
            reliability_tier=infer_reliability_tier(target),  # type: ignore[arg-type]
        )

    def check_available(self) -> tuple[bool, str]:
        if not self._api_key.get_secret_value().strip():
            return (False, "OpenCode Zen API key is not configured.")
        return (True, f"OpenCode Zen configured ({self._model_name}).")

    def list_models(self, *, refresh: bool = False) -> list[DiscoveredModel]:
        _ = refresh
        key_val = self._api_key.get_secret_value().strip()
        if not key_val:
            raise classify_http_error(
                provider_id=self.provider_name,
                model_id=None,
                response=httpx.Response(401, json={"error": "OpenCode Zen API key is missing."}),
            )
        client = self._get_http_client()
        try:
            resp = client.get(
                f"{self._base_url}/models",
                headers={"Authorization": f"Bearer {key_val}"},
                timeout=10.0,
            )
        except Exception as exc:
            raise classify_http_error(provider_id=self.provider_name, model_id=None, exc=exc) from exc
        if resp.status_code >= 400:
            raise classify_http_error(provider_id=self.provider_name, model_id=None, response=resp)

        raw_list = resp.json().get("data") or resp.json().get("models") or []
        models: list[DiscoveredModel] = []
        for entry in raw_list:
            if not isinstance(entry, dict):
                continue
            mid = str(entry.get("id") or "").removeprefix("opencode/").strip()
            if not mid:
                continue
            proto, schema_ok, vis_ok, ctx = resolve_opencode_zen_protocol(mid, entry)
            pricing = self._parse_zen_pricing(entry)
            caps = ModelCapabilities(
                provider_name=self.provider_name,
                model_name=mid,
                locality="external_cloud",
                is_truly_local=False,
                supports_text=True,
                supports_vision=vis_ok,
                supports_json_schema=schema_ok,
                supports_streaming=True,
                context_window=ctx,
                protocol=proto,
                requires_external_authorization=True,
                data_sharing_notice=f"Escalated excerpts sent via OpenCode Zen ({proto}) for model '{mid}'.",
                reliability_tier=infer_reliability_tier(mid),  # type: ignore[arg-type]
            )
            tags = [f"protocol:{proto}"]
            if pricing.pricing_status == "free":
                tags.append("free")
            elif pricing.pricing_status == "paid":
                tags.append("paid")
            if vis_ok:
                tags.append("vision")

            dm = DiscoveredModel(
                provider_id="opencode_zen",
                model_id=mid,
                display_name=str(entry.get("name") or mid),
                capabilities=caps,
                pricing=pricing,
                protocol=proto,
                model_revision=OPENCODE_ZEN_PROTOCOL_CATALOG_VERSION,
                is_truly_local=False,
                tags=tags,
                raw_metadata_summary={"protocol_catalog_version": OPENCODE_ZEN_PROTOCOL_CATALOG_VERSION},
            )
            models.append(dm)
            self._catalog[mid] = dm
        return models

    def test_connection(self, *, timeout_seconds: float = 8.0) -> ProviderTestResult:
        _ = timeout_seconds
        t0 = time.perf_counter()
        if not self._api_key.get_secret_value().strip():
            return ProviderTestResult(
                provider_id="opencode_zen",
                endpoint=self._base_url,
                reachable=False,
                authenticated=False,
                health_state="auth_failed",
                detail="OpenCode Zen API key is missing.",
            )
        try:
            models = self.list_models(refresh=True)
            latency = round((time.perf_counter() - t0) * 1000.0, 2)
            return ProviderTestResult(
                provider_id="opencode_zen",
                endpoint=self._base_url,
                reachable=True,
                authenticated=True,
                health_state="healthy",
                latency_ms=latency,
                detail=f"Authenticated to OpenCode Zen ({len(models)} model(s) across documented protocols).",
                discovered_models_count=len(models),
                sample_models=[f"{m.model_id} [{m.protocol}]" for m in models[:8]],
            )
        except Exception as exc:
            status_code = getattr(exc, "status_code", None)
            err_kind = getattr(exc, "error_kind", None)
            is_auth = err_kind == "auth_failed" or status_code in {401, 403}
            return ProviderTestResult(
                provider_id="opencode_zen",
                endpoint=self._base_url,
                reachable=is_auth,
                authenticated=False,
                health_state="auth_failed" if is_auth else "temporarily_unavailable",
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                detail=getattr(exc, "message", f"OpenCode Zen probe failed ({type(exc).__name__})."),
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
            raise ProviderCancelledError("OpenCode Zen request cancelled.")
        if not self._api_key.get_secret_value().strip():
            raise classify_http_error(
                provider_id=self.provider_name,
                model_id=model_name or self._model_name,
                response=httpx.Response(401, json={"error": "OpenCode Zen API key missing."}),
            )

        target_model = (model_name or request.preferred_model or self._model_name).removeprefix("opencode/")
        caps = self.discover_capabilities(target_model)
        protocol = caps.protocol
        url, headers = self._endpoint_and_headers_for_protocol(
            protocol=protocol, model_id=target_model, stream=request.stream
        )
        payload = build_protocol_payload(
            protocol=protocol,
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
        )

        resp, retries = self._execute_http_post(
            url=url,
            headers=headers,
            payload=payload,
            timeout_seconds=request.timeout_seconds,
            retry_policy=self._retry,
            model_id=target_model,
            cancel_event=cancel_event,
        )
        ctype = resp.headers.get("content-type", "").lower()
        if request.stream or "text/event-stream" in ctype:
            norm = parse_sse_or_ndjson_stream(protocol=protocol, raw_body=resp.text)
        else:
            norm = normalize_provider_json_response(
                protocol=protocol, data=dict(resp.json()), headers=resp.headers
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

        catalog_item = self._catalog.get(target_model)
        pricing_status = catalog_item.pricing.pricing_status if catalog_item else "unknown"
        return GenerationResult(
            provider=self.provider_name,
            model=target_model,
            protocol=protocol,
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
            model_revision=OPENCODE_ZEN_PROTOCOL_CATALOG_VERSION,
            request_id=norm.request_id,
            warnings=warnings,
        )
