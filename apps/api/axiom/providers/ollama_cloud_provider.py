"""Direct Ollama Cloud API provider (https://ollama.com/api/chat) — strictly separate from Local Ollama."""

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


class OllamaCloudProvider(AIProvider):
    """Direct Ollama Cloud HTTPS inference using Bearer API keys (no local daemon required)."""

    provider_name = "ollama_cloud"

    def __init__(
        self,
        *,
        api_key: SecretStr,
        model_name: str = "qwen3-coder:480b",
        base_url: str = "https://ollama.com",
        retry_policy: RetryPolicy | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        super().__init__(transport=transport)
        self._api_key = api_key
        self._model_name = model_name
        self._base_url = base_url.rstrip("/")
        self._retry = retry_policy or RetryPolicy(max_attempts=2, base_delay_seconds=0.35)
        self._catalog: dict[str, DiscoveredModel] = {}

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._api_key.get_secret_value()}",
            "Content-Type": "application/json",
        }

    def discover_capabilities(self, model_name: str | None = None) -> ModelCapabilities:
        target = (model_name or self._model_name).removesuffix(":cloud").removesuffix("-cloud")
        cached = self._catalog.get(target)
        if cached:
            return cached.capabilities
        lowered = target.lower()
        return ModelCapabilities(
            provider_name=self.provider_name,
            model_name=target,
            locality="external_cloud",
            is_truly_local=False,
            supports_text=True,
            supports_vision=any(v in lowered for v in ("vl", "vision", "gemma3", "gemma4")),
            # Cloud Ollama supports `format: json` universally, while strict JSON schema may vary by hosted runner
            supports_json_schema=False,
            supports_streaming=True,
            context_window=65_536,
            protocol="ollama_chat",
            requires_external_authorization=True,
            data_sharing_notice=f"Escalated tender excerpts transmitted directly to Ollama Cloud ({self._base_url}) for '{target}'.",
            reliability_tier=infer_reliability_tier(target),  # type: ignore[arg-type]
        )

    def check_available(self) -> tuple[bool, str]:
        if not self._api_key.get_secret_value().strip():
            return (False, "Ollama Cloud API key is not configured.")
        return (True, f"Ollama Cloud configured ({self._model_name}).")

    def list_models(self, *, refresh: bool = False) -> list[DiscoveredModel]:
        _ = refresh
        key_val = self._api_key.get_secret_value().strip()
        if not key_val:
            raise classify_http_error(
                provider_id=self.provider_name,
                model_id=None,
                response=httpx.Response(401, json={"error": "Ollama Cloud API key is missing."}),
            )
        client = self._get_http_client()
        try:
            resp = client.get(f"{self._base_url}/api/tags", headers=self._headers(), timeout=10.0)
        except Exception as exc:
            raise classify_http_error(provider_id=self.provider_name, model_id=None, exc=exc) from exc
        if resp.status_code >= 400:
            raise classify_http_error(provider_id=self.provider_name, model_id=None, response=resp)

        items: list[DiscoveredModel] = []
        for entry in resp.json().get("models") or []:
            if not isinstance(entry, dict):
                continue
            name = str(entry.get("name") or entry.get("model") or "").strip()
            if not name:
                continue
            details = entry.get("details") or {}
            lowered = name.lower()
            caps_list = [str(c).lower() for c in (entry.get("capabilities") or [])]
            supports_vis = "vision" in caps_list or any(v in lowered for v in ("vl", "vision", "gemma3", "gemma4"))
            supports_schema = "structured" in caps_list or "json_schema" in caps_list
            param_size = details.get("parameter_size")
            caps = ModelCapabilities(
                provider_name=self.provider_name,
                model_name=name,
                locality="external_cloud",
                is_truly_local=False,
                supports_text=True,
                supports_vision=supports_vis,
                supports_json_schema=supports_schema,
                supports_streaming=True,
                context_window=int(entry.get("context_length") or 65_536),
                protocol="ollama_chat",
                requires_external_authorization=True,
                data_sharing_notice=f"Escalated excerpts sent to Ollama Cloud ({self._base_url}) model '{name}'.",
                reliability_tier=infer_reliability_tier(name, str(param_size) if param_size else None),  # type: ignore[arg-type]
            )
            dm = DiscoveredModel(
                provider_id="ollama_cloud",
                model_id=name,
                display_name=name,
                capabilities=caps,
                pricing=PricingInfo(pricing_known=False, pricing_status="unknown", is_free=None, source="ollama_cloud_api"),
                protocol="ollama_chat",
                model_revision=entry.get("digest"),
                is_truly_local=False,
                quantization=details.get("quantization_level"),
                parameter_size=param_size,
                tags=["cloud"] + (["vision"] if supports_vis else []),
                raw_metadata_summary={"details": details, "remote_model": entry.get("remote_model")},
            )
            items.append(dm)
            self._catalog[name] = dm
        return items

    def test_connection(self, *, timeout_seconds: float = 8.0) -> ProviderTestResult:
        t0 = time.perf_counter()
        if not self._api_key.get_secret_value().strip():
            return ProviderTestResult(
                provider_id="ollama_cloud",
                endpoint=self._base_url,
                reachable=False,
                authenticated=False,
                health_state="auth_failed",
                detail="Ollama Cloud API key is missing.",
            )
        try:
            models = self.list_models(refresh=True)
            latency = round((time.perf_counter() - t0) * 1000.0, 2)
            return ProviderTestResult(
                provider_id="ollama_cloud",
                endpoint=self._base_url,
                reachable=True,
                authenticated=True,
                health_state="healthy",
                latency_ms=latency,
                detail=f"Connected to Ollama Cloud ({len(models)} cloud model(s) discovered).",
                discovered_models_count=len(models),
                sample_models=[m.model_id for m in models[:8]],
            )
        except Exception as exc:
            status_code = getattr(exc, "status_code", None)
            err_kind = getattr(exc, "error_kind", None)
            is_auth = err_kind == "auth_failed" or status_code in {401, 403}
            return ProviderTestResult(
                provider_id="ollama_cloud",
                endpoint=self._base_url,
                reachable=is_auth,
                authenticated=False,
                health_state="auth_failed" if is_auth else "temporarily_unavailable",
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                detail=getattr(exc, "message", f"Ollama Cloud probe failed ({type(exc).__name__})."),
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
            raise ProviderCancelledError("Ollama Cloud request cancelled.")
        if not self._api_key.get_secret_value().strip():
            raise classify_http_error(
                provider_id=self.provider_name,
                model_id=model_name or self._model_name,
                response=httpx.Response(401, json={"error": "Ollama Cloud API key missing."}),
            )

        target_model = (model_name or request.preferred_model or self._model_name).removesuffix(":cloud")
        caps = self.discover_capabilities(target_model)
        payload = build_protocol_payload(
            protocol="ollama_chat",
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
            url=f"{self._base_url}/api/chat",
            headers=self._headers(),
            payload=payload,
            timeout_seconds=request.timeout_seconds,
            retry_policy=self._retry,
            model_id=target_model,
            cancel_event=cancel_event,
        )
        ctype = resp.headers.get("content-type", "").lower()
        if request.stream or "application/x-ndjson" in ctype or "text/event-stream" in ctype:
            norm = parse_sse_or_ndjson_stream(protocol="ollama_chat", raw_body=resp.text)
        else:
            norm = normalize_provider_json_response(
                protocol="ollama_chat", data=dict(resp.json()), headers=resp.headers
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

        return GenerationResult(
            provider=self.provider_name,
            model=target_model,
            protocol="ollama_chat",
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
            request_id=norm.request_id,
            warnings=warnings,
        )
