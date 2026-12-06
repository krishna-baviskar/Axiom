"""Google Gemini API provider (generativelanguage.googleapis.com) with dynamic discovery & schema enforcement."""

from __future__ import annotations

import threading
import time
from typing import Any

import httpx
from pydantic import SecretStr

from axiom.providers.base import AIProvider, ProviderCancelledError
from axiom.providers.capability_registry import infer_reliability_tier
from axiom.providers.contracts import (
    DiscoveredModel,
    GenerationRequest,
    GenerationResult,
    ModelCapabilities,
    PricingInfo,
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


class GeminiProvider(AIProvider):
    """External Google Gemini REST API provider with responseSchema, vision, and discovery."""

    provider_name = "gemini"

    def __init__(
        self,
        *,
        api_key: SecretStr,
        model_name: str = "gemini-2.5-flash",
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
        retry_policy: RetryPolicy | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        super().__init__(transport=transport)
        self._api_key = api_key
        self._model_name = model_name.removeprefix("models/")
        self._base_url = base_url.rstrip("/")
        self._retry = retry_policy or RetryPolicy(max_attempts=2, base_delay_seconds=0.3)
        self._catalog: dict[str, DiscoveredModel] = {}

    def _headers(self) -> dict[str, str]:
        return {
            "x-goog-api-key": self._api_key.get_secret_value(),
            "Content-Type": "application/json",
        }

    def discover_capabilities(self, model_name: str | None = None) -> ModelCapabilities:
        target = (model_name or self._model_name).removeprefix("models/")
        cached = self._catalog.get(target)
        if cached is not None:
            return cached.capabilities
        return ModelCapabilities(
            provider_name=self.provider_name,
            model_name=target,
            locality="external_cloud",
            is_truly_local=False,
            supports_text=True,
            supports_vision=True,
            supports_json_schema=True,
            supports_streaming=True,
            context_window=1_000_000,
            max_output_tokens=65_536,
            protocol="gemini_generate",
            requires_external_authorization=True,
            data_sharing_notice=f"Selected tender fragments will be transmitted to Google Gemini API ({target}).",
            reliability_tier=infer_reliability_tier(target),  # type: ignore[arg-type]
        )

    def check_available(self) -> tuple[bool, str]:
        if not self._api_key.get_secret_value().strip():
            return (False, "Gemini API key is not configured.")
        return (True, f"Gemini provider configured ({self._model_name}).")

    def list_models(self, *, refresh: bool = False) -> list[DiscoveredModel]:
        _ = refresh
        key_val = self._api_key.get_secret_value().strip()
        if not key_val:
            raise classify_http_error(
                provider_id=self.provider_name,
                model_id=None,
                response=httpx.Response(401, json={"error": {"message": "Gemini API key missing."}}),
            )
        client = self._get_http_client()
        try:
            resp = client.get(f"{self._base_url}/models", headers=self._headers(), timeout=10.0)
        except Exception as exc:
            raise classify_http_error(provider_id=self.provider_name, model_id=None, exc=exc) from exc
        if resp.status_code >= 400:
            raise classify_http_error(provider_id=self.provider_name, model_id=None, response=resp)

        items: list[DiscoveredModel] = []
        for entry in resp.json().get("models") or []:
            if not isinstance(entry, dict):
                continue
            methods = [str(m) for m in (entry.get("supportedGenerationMethods") or [])]
            if methods and "generateContent" not in methods:
                continue
            raw_name = str(entry.get("name") or "")
            mid = raw_name.removeprefix("models/").strip()
            if not mid:
                continue
            ctx = int(entry.get("inputTokenLimit") or 1_000_000)
            out_lim = int(entry.get("outputTokenLimit") or 8_192)
            caps = ModelCapabilities(
                provider_name=self.provider_name,
                model_name=mid,
                locality="external_cloud",
                is_truly_local=False,
                supports_text=True,
                supports_vision="embedding" not in mid.lower(),
                supports_json_schema=True,
                supports_streaming="streamGenerateContent" in methods or not methods,
                context_window=ctx,
                max_output_tokens=out_lim,
                protocol="gemini_generate",
                requires_external_authorization=True,
                data_sharing_notice=f"Escalated excerpts sent to Google Gemini API ({mid}).",
                reliability_tier=infer_reliability_tier(mid),  # type: ignore[arg-type]
            )
            dm = DiscoveredModel(
                provider_id="gemini",
                model_id=mid,
                display_name=str(entry.get("displayName") or mid),
                capabilities=caps,
                pricing=PricingInfo(pricing_known=False, pricing_status="unknown", is_free=None, source="gemini_api"),
                protocol="gemini_generate",
                model_revision=entry.get("version"),
                is_truly_local=False,
                tags=["vision", "json_schema"] if caps.supports_vision else ["json_schema"],
                raw_metadata_summary={"supportedGenerationMethods": methods},
            )
            items.append(dm)
            self._catalog[mid] = dm
        return items

    def test_connection(self, *, timeout_seconds: float = 8.0) -> ProviderTestResult:
        _ = timeout_seconds
        t0 = time.perf_counter()
        if not self._api_key.get_secret_value().strip():
            return ProviderTestResult(
                provider_id="gemini",
                endpoint=self._base_url,
                reachable=False,
                authenticated=False,
                health_state="auth_failed",
                detail="Gemini API key is missing.",
            )
        try:
            models = self.list_models(refresh=True)
            latency = round((time.perf_counter() - t0) * 1000.0, 2)
            return ProviderTestResult(
                provider_id="gemini",
                endpoint=self._base_url,
                reachable=True,
                authenticated=True,
                health_state="healthy",
                latency_ms=latency,
                detail=f"Authenticated to Google Gemini API ({len(models)} generateContent model(s)).",
                discovered_models_count=len(models),
                sample_models=[m.model_id for m in models[:8]],
            )
        except Exception as exc:
            status_code = getattr(exc, "status_code", None)
            err_kind = getattr(exc, "error_kind", None)
            is_auth = err_kind == "auth_failed" or status_code in {401, 403}
            return ProviderTestResult(
                provider_id="gemini",
                endpoint=self._base_url,
                reachable=is_auth,
                authenticated=False,
                health_state="auth_failed" if is_auth else "temporarily_unavailable",
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                detail=getattr(exc, "message", f"Gemini probe failed ({type(exc).__name__})."),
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
            raise ProviderCancelledError("Gemini request cancelled.")
        if not self._api_key.get_secret_value().strip():
            raise classify_http_error(
                provider_id=self.provider_name,
                model_id=model_name or self._model_name,
                response=httpx.Response(401, json={"error": {"message": "Gemini API key missing."}}),
            )

        target_model = (model_name or request.preferred_model or self._model_name).removeprefix("models/")
        caps = self.discover_capabilities(target_model)
        payload = build_protocol_payload(
            protocol="gemini_generate",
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
        suffix = ":streamGenerateContent?alt=sse" if request.stream else ":generateContent"
        url = f"{self._base_url}/models/{target_model}{suffix}"

        resp, retries = self._execute_http_post(
            url=url,
            headers=self._headers(),
            payload=payload,
            timeout_seconds=request.timeout_seconds,
            retry_policy=self._retry,
            model_id=target_model,
            cancel_event=cancel_event,
        )
        ctype = resp.headers.get("content-type", "").lower()
        if request.stream or "text/event-stream" in ctype:
            norm = parse_sse_or_ndjson_stream(protocol="gemini_generate", raw_body=resp.text)
        else:
            norm = normalize_provider_json_response(
                protocol="gemini_generate", data=dict(resp.json()), headers=resp.headers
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
        return GenerationResult(
            provider=self.provider_name,
            model=target_model,
            protocol="gemini_generate",
            content=norm.raw_text,
            structured_data=structured_data,
            input_tokens=norm.input_tokens,
            output_tokens=norm.output_tokens,
            total_tokens=norm.total_tokens,
            actual_cost=norm.actual_cost_usd,
            pricing_status="unknown",
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            validation_status=validation_status,  # type: ignore[arg-type]
            finish_reason=norm.finish_reason,
            retry_count=retries,
            model_revision=catalog_item.model_revision if catalog_item else None,
            request_id=norm.request_id,
            warnings=warnings,
        )
