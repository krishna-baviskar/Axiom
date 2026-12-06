"""Provider abstraction contracts and pooled HTTP base adapter for the Universal AI Gateway."""

from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Generic, Literal, TypeVar

import httpx
from pydantic import BaseModel

from axiom.core.errors import AxiomError, ValidationError
from axiom.providers.contracts import (
    DiscoveredModel,
    GenerationMessage,
    GenerationRequest,
    GenerationResult,
    ModelCapabilities,
    ProviderProtocol,
    ProviderTestResult,
)

TModel = TypeVar("TModel", bound=BaseModel)

ProviderErrorKind = Literal[
    "rate_limit",
    "timeout",
    "outage",
    "auth_failed",
    "unsupported_model",
    "invalid_structured",
    "network",
    "privacy_blocked",
    "budget_exceeded",
    "circuit_open",
    "other",
]


class ProviderError(AxiomError):
    error_code = "ai_provider_error"
    status_code = 502

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 502,
        error_kind: ProviderErrorKind = "other",
        retryable: bool = True,
        retry_after_seconds: float | None = None,
        provider_id: str | None = None,
        model_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        merged_details = dict(details or {})
        merged_details.setdefault("error_kind", error_kind)
        if provider_id:
            merged_details.setdefault("provider_id", provider_id)
        if model_id:
            merged_details.setdefault("model_id", model_id)
        if retry_after_seconds is not None:
            merged_details.setdefault("retry_after_seconds", retry_after_seconds)
        super().__init__(message, status_code=status_code, details=merged_details)
        self.error_kind: ProviderErrorKind = error_kind
        self.retryable = retryable
        self.retry_after_seconds = retry_after_seconds
        self.provider_id = provider_id
        self.model_id = model_id


class ProviderCancelledError(AxiomError):
    error_code = "ai_provider_cancelled"
    status_code = 499


class StructuredOutputValidationError(ValidationError):
    error_code = "ai_structured_output_invalid"


@dataclass(frozen=True, slots=True)
class ProviderUsage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    latency_ms: float = 0.0
    estimated_cost_usd: float | None = None
    actual_cost_usd: float | None = None


@dataclass(slots=True)
class ProviderRequest(Generic[TModel]):
    """Legacy typed request preserved for existing extraction callers and unit tests."""

    prompt_id: str = "hybrid_escalation"
    prompt_version: str = "v1.0"
    system_instruction: str = ""
    untrusted_context_block: str = ""
    response_model: type[TModel] | None = None
    image_bytes_list: list[bytes] = field(default_factory=list)
    timeout_seconds: float = 30.0
    max_tokens: int = 2048
    external_data_authorized: bool = False
    temperature: float = 0.0
    workspace_id: str | None = None
    tender_id: str | None = None


@dataclass(frozen=True, slots=True)
class ProviderResponse(Generic[TModel]):
    parsed: TModel
    raw_text: str
    usage: ProviderUsage
    provider_name: str
    model_name: str
    protocol: ProviderProtocol = "openai_chat"
    cache_hit: bool = False
    warnings: tuple[str, ...] = ()

    @property
    def parsed_payload(self) -> TModel:
        return self.parsed


class AIProvider(ABC):
    """Unified abstract adapter implemented by all six AXIOM AI Gateway providers."""

    provider_name: str

    def __init__(self, *, transport: httpx.BaseTransport | None = None) -> None:
        self._transport = transport
        self._pool_lock = threading.Lock()
        self._http_client: httpx.Client | None = None
        self._last_usage: ProviderUsage | None = None

    def _get_http_client(self) -> httpx.Client:
        """Return a reusable pooled HTTP client without redirects (SSRF-safe)."""
        with self._pool_lock:
            if self._http_client is None or self._http_client.is_closed:
                limits = httpx.Limits(max_connections=16, max_keepalive_connections=8)
                self._http_client = httpx.Client(
                    transport=self._transport,
                    follow_redirects=False,
                    limits=limits,
                )
            return self._http_client

    def close(self) -> None:
        with self._pool_lock:
            if self._http_client is not None and not self._http_client.is_closed:
                self._http_client.close()
                self._http_client = None

    def last_usage(self) -> ProviderUsage | None:
        return self._last_usage

    def _record_last_usage(self, usage: ProviderUsage) -> None:
        self._last_usage = usage

    def _execute_http_post(
        self,
        *,
        url: str,
        headers: dict[str, str],
        payload: dict[str, Any],
        timeout_seconds: float,
        retry_policy: Any,
        model_id: str | None = None,
        cancel_event: threading.Event | None = None,
    ) -> tuple[httpx.Response, int]:
        """Execute pooled HTTP POST with RetryPolicy and normalized error classification."""
        from axiom.providers.response_normalizer import classify_http_error

        attempts = 0

        def _do_post() -> httpx.Response:
            nonlocal attempts
            attempts += 1
            if cancel_event and cancel_event.is_set():
                raise ProviderCancelledError(f"Request to '{self.provider_name}' cancelled.")
            client = self._get_http_client()
            try:
                resp = client.post(url, headers=headers, json=payload, timeout=timeout_seconds)
            except Exception as exc:
                raise classify_http_error(
                    provider_id=self.provider_name,
                    model_id=model_id,
                    exc=exc,
                ) from exc
            if resp.status_code >= 400:
                raise classify_http_error(
                    provider_id=self.provider_name,
                    model_id=model_id,
                    response=resp,
                )
            return resp

        resp = retry_policy.execute(_do_post, cancel_event=cancel_event)
        return (resp, max(0, attempts - 1))

    @abstractmethod
    def discover_capabilities(self, model_name: str | None = None) -> ModelCapabilities: ...

    @abstractmethod
    def check_available(self) -> tuple[bool, str]: ...

    @abstractmethod
    def list_models(self, *, refresh: bool = False) -> list[DiscoveredModel]: ...

    @abstractmethod
    def test_connection(self, *, timeout_seconds: float = 8.0) -> ProviderTestResult: ...

    @abstractmethod
    def generate(
        self,
        request: GenerationRequest,
        *,
        model_name: str | None = None,
        cancel_event: threading.Event | None = None,
    ) -> GenerationResult: ...

    def ensure_authorized(self, request: ProviderRequest[Any] | GenerationRequest) -> None:
        preferred = getattr(request, "preferred_model", None)
        caps = self.discover_capabilities(preferred)
        requires_ext = caps.requires_external_authorization
        if not caps.is_truly_local and caps.locality == "external_cloud":
            requires_ext = True

        ext_auth = bool(getattr(request, "external_data_authorized", False))
        privacy_mode = str(getattr(request, "privacy_mode", "authorized_escalation"))
        if privacy_mode in {"local_only", "local_strict"} and not caps.is_truly_local:
            raise ValidationError(
                f"Provider '{caps.provider_name}' model '{caps.model_name}' is non-local and blocked under local-only privacy policy.",
                details={"provider": caps.provider_name, "model": caps.model_name, "privacy_mode": privacy_mode},
            )
        if requires_ext and not ext_auth:
            raise ValidationError(
                f"External AI provider '{caps.provider_name}' requires explicit user authorization "
                f"before sending confidential tender content. {caps.data_sharing_notice}",
                details={
                    "provider": caps.provider_name,
                    "locality": caps.locality,
                    "data_sharing_notice": caps.data_sharing_notice,
                },
            )

        has_images = False
        if isinstance(request, ProviderRequest):
            has_images = bool(request.image_bytes_list)
        elif isinstance(request, GenerationRequest):
            has_images = bool(request.requires_vision or any(m.images_b64 for m in request.messages))
        if has_images and not caps.supports_vision:
            raise ValidationError(
                f"Provider '{caps.provider_name}' model '{caps.model_name}' does not support image input."
            )

    def _to_generation_request(self, request: ProviderRequest[TModel]) -> GenerationRequest:
        import base64

        schema = request.response_model.model_json_schema() if request.response_model else None
        imgs = [base64.b64encode(raw).decode("ascii") for raw in request.image_bytes_list]
        return GenerationRequest(
            task_type=request.prompt_id,
            system_prompt=request.system_instruction,
            messages=[
                GenerationMessage(
                    role="user",
                    content=request.untrusted_context_block,
                    images_b64=imgs,
                )
            ],
            response_schema=schema,
            response_model_name=request.response_model.__name__ if request.response_model else None,
            temperature=request.temperature,
            max_tokens=request.max_tokens,
            timeout_seconds=request.timeout_seconds,
            privacy_mode="authorized_escalation" if request.external_data_authorized else "local_strict",
            external_data_authorized=request.external_data_authorized,
            requires_vision=bool(imgs),
            requires_json_schema=schema is not None,
            workspace_id=request.workspace_id,
            tender_id=request.tender_id,
            prompt_version=request.prompt_version,
        )

    def generate_structured(
        self,
        request: ProviderRequest[TModel] | GenerationRequest,
        *,
        response_model: type[TModel] | None = None,
        model_name: str | None = None,
        cancel_event: threading.Event | None = None,
    ) -> ProviderResponse[TModel]:
        """Execute structured generation cleanly for both legacy ProviderRequest and GenerationRequest."""
        from axiom.providers.structured_response import parse_structured_response

        if cancel_event and cancel_event.is_set():
            raise ProviderCancelledError("AI extraction request cancelled before execution.")

        self.ensure_authorized(request)
        if isinstance(request, ProviderRequest):
            target_model_cls = response_model or request.response_model
            gen_req = self._to_generation_request(request)
        else:
            target_model_cls = response_model
            gen_req = request

        if target_model_cls is None:
            raise StructuredOutputValidationError("A target Pydantic response_model is required for structured generation.")

        gen_res = self.generate(gen_req, model_name=model_name, cancel_event=cancel_event)
        if gen_res.validation_status in {"error", "blocked_privacy", "blocked_budget", "unresolved"} and not gen_res.content:
            raise ProviderError(
                gen_res.error_message or f"Provider '{self.provider_name}' returned {gen_res.validation_status}.",
                error_kind="other",
                provider_id=self.provider_name,
                model_id=gen_res.model,
            )
        parsed = parse_structured_response(gen_res.content, target_model_cls, allow_bounded_repair=True)
        usage = ProviderUsage(
            prompt_tokens=gen_res.input_tokens or 0,
            completion_tokens=gen_res.output_tokens or 0,
            total_tokens=gen_res.total_tokens or ((gen_res.input_tokens or 0) + (gen_res.output_tokens or 0)),
            latency_ms=gen_res.latency_ms,
            estimated_cost_usd=gen_res.estimated_cost,
            actual_cost_usd=gen_res.actual_cost,
        )
        self._record_last_usage(usage)
        return ProviderResponse(
            parsed=parsed,
            raw_text=gen_res.content,
            usage=usage,
            provider_name=gen_res.provider,
            model_name=gen_res.model,
            protocol=gen_res.protocol,
            cache_hit=gen_res.cache_hit,
            warnings=tuple(gen_res.warnings),
        )
