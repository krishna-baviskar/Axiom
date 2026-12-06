"""Local Ollama provider (http://localhost:11434) distinguishing truly local weights vs :cloud delegates."""

from __future__ import annotations

import threading
import time
from typing import Any

import httpx

from axiom.hypercore.profiler import measure_available_memory_mb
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


def is_cloud_delegated_ollama_model(model_name: str, metadata: dict[str, Any] | None = None) -> bool:
    """Detect whether an Ollama tag proxies remotely to Ollama Cloud instead of running on local weights."""
    lowered = model_name.strip().lower()
    if lowered.endswith(":cloud") or lowered.endswith("-cloud") or ":cloud" in lowered:
        return True
    meta = metadata or {}
    if meta.get("remote_host") or meta.get("remote_model"):
        return True
    details = meta.get("details") or {}
    if isinstance(details, dict) and (details.get("remote_host") or details.get("remote_model")):
        return True
    return False


class OllamaLocalProvider(AIProvider):
    """Calls local Ollama server (/api/tags, /api/show, /api/chat) without auto-pulling huge weights."""

    provider_name = "ollama_local"

    def __init__(
        self,
        *,
        base_url: str = "http://localhost:11434",
        model_name: str = "qwen2.5:7b-instruct",
        context_window: int = 32_768,
        retry_policy: RetryPolicy | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        super().__init__(transport=transport)
        self._base_url = base_url.rstrip("/")
        self._model_name = model_name
        self._context_window = context_window
        self._retry = retry_policy or RetryPolicy(max_attempts=2, base_delay_seconds=0.2)
        self._catalog: dict[str, DiscoveredModel] = {}

    def _inspect_show_metadata(self, model_name: str) -> dict[str, Any]:
        try:
            client = self._get_http_client()
            resp = client.post(
                f"{self._base_url}/api/show",
                json={"model": model_name},
                timeout=3.0,
            )
            if resp.status_code == 200:
                return dict(resp.json())
        except Exception:
            pass
        return {}

    def discover_capabilities(self, model_name: str | None = None) -> ModelCapabilities:
        target = model_name or self._model_name
        cached = self._catalog.get(target)
        if cached is not None:
            return cached.capabilities

        lowered = target.lower()
        delegates_cloud = is_cloud_delegated_ollama_model(target)
        supports_images = any(v in lowered for v in ("vl", "vision", "llava", "gemma3", "gemma4"))
        return ModelCapabilities(
            provider_name=self.provider_name,
            model_name=target,
            locality="external_cloud" if delegates_cloud else "local",
            is_truly_local=not delegates_cloud,
            supports_text=True,
            supports_vision=supports_images,
            supports_json_schema=True,
            supports_streaming=True,
            context_window=self._context_window,
            protocol="ollama_chat",
            requires_external_authorization=delegates_cloud,
            data_sharing_notice=(
                f"Ollama model '{target}' delegates to Ollama Cloud remote_host (:cloud)."
                if delegates_cloud
                else "Processed strictly locally via Ollama; zero external network transfer."
            ),
            reliability_tier=infer_reliability_tier(target),  # type: ignore[arg-type]
        )

    def check_available(self) -> tuple[bool, str]:
        try:
            models = self.list_models(refresh=True)
            names = [m.model_id for m in models]
            if names and not any(n.startswith(self._model_name.split(":")[0]) for n in names):
                return (
                    False,
                    f"Ollama reachable, but model '{self._model_name}' not pulled ({len(names)} installed model(s)). Auto-download disabled.",
                )
            return (True, f"Local Ollama reachable ({self._model_name}).")
        except Exception as exc:
            return (False, f"Local Ollama unreachable at {self._base_url} ({type(exc).__name__}).")

    def list_models(self, *, refresh: bool = False) -> list[DiscoveredModel]:
        _ = refresh
        client = self._get_http_client()
        try:
            resp = client.get(f"{self._base_url}/api/tags", timeout=3.5)
        except Exception as exc:
            raise classify_http_error(provider_id=self.provider_name, model_id=None, exc=exc) from exc
        if resp.status_code >= 400:
            raise classify_http_error(provider_id=self.provider_name, model_id=None, response=resp)

        raw_models = resp.json().get("models") or []
        avail_mb = measure_available_memory_mb()
        items: list[DiscoveredModel] = []
        for m in raw_models:
            if not isinstance(m, dict):
                continue
            name = str(m.get("name") or m.get("model") or "").strip()
            if not name:
                continue
            show_meta = self._inspect_show_metadata(name) if ":" in name else {}
            merged_meta = {**m, **show_meta}
            cloud_proxy = is_cloud_delegated_ollama_model(name, merged_meta)
            details = m.get("details") or show_meta.get("details") or {}
            param_size = details.get("parameter_size")
            quant = details.get("quantization_level")
            size_bytes = int(m.get("size") or 0)
            size_mb = size_bytes / (1024 * 1024) if size_bytes > 0 else 0.0
            ram_ok = True if (avail_mb is None or size_mb == 0.0) else size_mb <= (avail_mb * 0.85)
            lowered = name.lower()
            supports_vis = any(v in lowered for v in ("vl", "vision", "llava", "gemma3", "gemma4"))

            caps = ModelCapabilities(
                provider_name=self.provider_name,
                model_name=name,
                locality="external_cloud" if cloud_proxy else "local",
                is_truly_local=not cloud_proxy,
                supports_text=True,
                supports_vision=supports_vis,
                supports_json_schema=True,
                supports_streaming=True,
                context_window=self._context_window,
                protocol="ollama_chat",
                requires_external_authorization=cloud_proxy,
                data_sharing_notice=(
                    f"Ollama proxy '{name}' forwards inference to remote cloud host."
                    if cloud_proxy
                    else "Verified local Ollama weights (strict offline compatible)."
                ),
                reliability_tier=infer_reliability_tier(name, str(param_size) if param_size else None),  # type: ignore[arg-type]
            )
            tags = ["cloud_proxy"] if cloud_proxy else ["local_weights"]
            if not ram_ok:
                tags.append("exceeds_free_ram")
            if supports_vis:
                tags.append("vision")

            dm = DiscoveredModel(
                provider_id="ollama_local",
                model_id=name,
                display_name=name,
                capabilities=caps,
                pricing=PricingInfo(
                    prompt_per_1m_usd=0.0 if not cloud_proxy else None,
                    completion_per_1m_usd=0.0 if not cloud_proxy else None,
                    is_free=True if not cloud_proxy else None,
                    pricing_known=not cloud_proxy,
                    pricing_status="free" if not cloud_proxy else "unknown",
                    source="local_ollama_daemon",
                ),
                protocol="ollama_chat",
                model_revision=m.get("digest"),
                is_truly_local=not cloud_proxy,
                quantization=quant,
                parameter_size=param_size,
                tags=tags,
                available=ram_ok,
                raw_metadata_summary={
                    "size_bytes": size_bytes,
                    "remote_host": merged_meta.get("remote_host"),
                    "remote_model": merged_meta.get("remote_model"),
                },
            )
            items.append(dm)
            self._catalog[name] = dm
        return items

    def test_connection(self, *, timeout_seconds: float = 8.0) -> ProviderTestResult:
        _ = timeout_seconds
        t0 = time.perf_counter()
        try:
            models = self.list_models(refresh=True)
            local_only = [m for m in models if m.is_truly_local]
            cloud_proxies = [m for m in models if not m.is_truly_local]
            latency = round((time.perf_counter() - t0) * 1000.0, 2)
            return ProviderTestResult(
                provider_id="ollama_local",
                endpoint=self._base_url,
                reachable=True,
                authenticated=True,
                health_state="healthy",
                latency_ms=latency,
                detail=(
                    f"Local Ollama connected: {len(local_only)} local model(s)"
                    + (f", {len(cloud_proxies)} :cloud proxy model(s) blocked in local-only mode." if cloud_proxies else ".")
                ),
                discovered_models_count=len(models),
                sample_models=[m.model_id for m in models[:8]],
            )
        except Exception as exc:
            return ProviderTestResult(
                provider_id="ollama_local",
                endpoint=self._base_url,
                reachable=False,
                authenticated=False,
                health_state="temporarily_unavailable",
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                detail=f"Local Ollama unreachable at {self._base_url} ({type(exc).__name__}).",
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
            raise ProviderCancelledError("Local Ollama request cancelled.")

        target_model = model_name or request.preferred_model or self._model_name
        caps = self.discover_capabilities(target_model)
        if not caps.is_truly_local and request.privacy_mode in {"local_only", "local_strict"}:
            raise classify_http_error(
                provider_id=self.provider_name,
                model_id=target_model,
                response=httpx.Response(403, json={"error": "Cloud-proxied Ollama model blocked in local-only mode."}),
            )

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
            extra_options={"num_ctx": min(self._context_window, caps.max_context_tokens)},
        )

        resp, retries = self._execute_http_post(
            url=f"{self._base_url}/api/chat",
            headers={"Content-Type": "application/json"},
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

        catalog_item = self._catalog.get(target_model)
        return GenerationResult(
            provider=self.provider_name,
            model=target_model,
            protocol="ollama_chat",
            content=norm.raw_text,
            structured_data=structured_data,
            input_tokens=norm.input_tokens,
            output_tokens=norm.output_tokens,
            total_tokens=norm.total_tokens,
            estimated_cost=0.0 if caps.is_truly_local else None,
            actual_cost=0.0 if caps.is_truly_local else None,
            pricing_status="free" if caps.is_truly_local else "unknown",
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            validation_status=validation_status,  # type: ignore[arg-type]
            finish_reason=norm.finish_reason,
            retry_count=retries,
            model_revision=catalog_item.model_revision if catalog_item else None,
            request_id=norm.request_id,
            warnings=warnings,
        )
