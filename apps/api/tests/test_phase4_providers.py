"""Phase 4 provider tests: local Ollama, external auth guard, schema validation, retries, budgets."""

from __future__ import annotations

import json
import threading

import httpx
import pytest
from pydantic import BaseModel, SecretStr

from axiom.core.errors import ValidationError
from axiom.intelligence.extraction_contracts import SemanticExtractionResponse
from axiom.providers import (
    GeminiProvider,
    OllamaProvider,
    OpenAICompatibleProvider,
    ProviderCancelledError,
    ProviderError,
    ProviderRequest,
    RetryPolicy,
    StructuredOutputValidationError,
    TokenBudgetExceededError,
    TokenBudgetTracker,
    parse_structured_response,
)


class _DummySchema(BaseModel):
    pump_name: str
    flow_m3h: float


def test_structured_response_parser_rejects_invalid_or_fabricated_json() -> None:
    ok = parse_structured_response('```json\n{"pump_name": "CryoPump", "flow_m3h": 42.5}\n```', _DummySchema)
    assert ok.pump_name == "CryoPump"

    with pytest.raises(StructuredOutputValidationError):
        parse_structured_response("not json at all", _DummySchema)

    with pytest.raises(StructuredOutputValidationError):
        parse_structured_response('{"pump_name": "MissingField"}', _DummySchema)


def test_ollama_provider_structured_generation_and_usage() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/api/tags"):
            return httpx.Response(200, json={"models": [{"name": "qwen2.5:7b-instruct"}]})
        return httpx.Response(
            200,
            json={
                "message": {
                    "content": json.dumps(
                        {
                            "pump_names_discovered": ["Cryogenic Booster Pump"],
                            "technical_claims": [],
                            "commercial_claims": [],
                        }
                    )
                },
                "prompt_eval_count": 120,
                "eval_count": 45,
            },
        )

    provider = OllamaProvider(transport=httpx.MockTransport(handler))
    caps = provider.discover_capabilities()
    assert caps.locality == "local"
    assert caps.requires_external_authorization is False
    avail, _ = provider.check_available()
    assert avail is True

    resp = provider.generate_structured(
        ProviderRequest(
            prompt_id="hybrid_escalation",
            prompt_version="v1.0",
            system_instruction="Extract strictly.",
            untrusted_context_block="Cryogenic Booster Pump",
            response_model=SemanticExtractionResponse,
        )
    )
    assert resp.parsed.pump_names_discovered == ["Cryogenic Booster Pump"]
    assert resp.usage.total_tokens == 165


def test_external_providers_require_explicit_authorization_and_retry_safely() -> None:
    def openai_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": '{"pump_name": "Sludge Pump", "flow_m3h": 18.0}'}}],
                "usage": {"prompt_tokens": 50, "completion_tokens": 20, "total_tokens": 70},
            },
        )

    openai_prov = OpenAICompatibleProvider(
        base_url="https://api.openai.com/v1",
        api_key=SecretStr("sk-test-key"),
        transport=httpx.MockTransport(openai_handler),
    )
    req_unauth = ProviderRequest(
        prompt_id="test",
        prompt_version="v1",
        system_instruction="sys",
        untrusted_context_block="confidential tender",
        response_model=_DummySchema,
        external_data_authorized=False,
    )
    with pytest.raises(ValidationError, match="explicit user authorization"):
        openai_prov.generate_structured(req_unauth)

    req_unauth.external_data_authorized = True
    resp = openai_prov.generate_structured(req_unauth)
    assert resp.parsed.pump_name == "Sludge Pump"

    # Gemini provider outage triggers bounded retries then raises ProviderError
    attempts = 0

    def failing_gemini(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(503, json={"error": "service unavailable"})

    gemini_prov = GeminiProvider(
        api_key=SecretStr("AIzaFakeTestKey1234567890"),
        retry_policy=RetryPolicy(max_attempts=2, base_delay_seconds=0.01),
        transport=httpx.MockTransport(failing_gemini),
    )
    req_gem = ProviderRequest(
        prompt_id="test",
        prompt_version="v1",
        system_instruction="sys",
        untrusted_context_block="text",
        response_model=_DummySchema,
        external_data_authorized=True,
    )
    with pytest.raises(ProviderError):
        gemini_prov.generate_structured(req_gem)
    assert attempts == 2


def test_cancellation_and_token_budget_enforcement() -> None:
    cancel_ev = threading.Event()
    cancel_ev.set()
    provider = OllamaProvider(
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={}))
    )
    with pytest.raises(ProviderCancelledError):
        provider.generate_structured(
            ProviderRequest(
                prompt_id="test",
                prompt_version="v1",
                system_instruction="sys",
                untrusted_context_block="txt",
                response_model=_DummySchema,
            ),
            cancel_event=cancel_ev,
        )

    budget = TokenBudgetTracker(max_tokens=500)
    budget.ensure_can_spend(300)
    from axiom.providers.base import ProviderUsage

    budget.record_usage(ProviderUsage(prompt_tokens=200, completion_tokens=150, total_tokens=350))
    assert budget.remaining_tokens == 150
    with pytest.raises(TokenBudgetExceededError):
        budget.ensure_can_spend(200)
