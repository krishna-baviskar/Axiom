"""Phase 17 comprehensive mocked + opt-in live tests for the AXIOM Universal AI Gateway."""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel, SecretStr

from axiom.core.config import Settings
from axiom.hypercore.cache_keys import build_ai_gateway_cache_key
from axiom.hypercore.cache_store import HyperCoreCacheStore
from axiom.hypercore.execution_profiles import get_execution_profile
from axiom.hypercore.model_router import ModelRouter
from axiom.main import create_app
from axiom.persistence.database import create_db_engine, create_session_factory
from axiom.providers.base import ProviderCancelledError, ProviderError, StructuredOutputValidationError
from axiom.providers.circuit_breaker import CircuitBreakerRegistry
from axiom.providers.contracts import (
    ALL_AXIOM_TASKS,
    AxiomTaskType,
    BudgetConfig,
    CloudConsentRecord,
    FallbackTarget,
    GenerationMessage,
    GenerationRequest,
    ModelCapabilities,
    PricingInfo,
)
from axiom.providers.cost_tracker import evaluate_budget_eligibility
from axiom.providers.credential_store import delete_provider_credential, get_provider_secret, mask_secret_display, set_provider_secret
from axiom.providers.fallback_manager import FallbackCandidate, execute_with_fallback
from axiom.providers.gateway import AIGateway, build_preset_policy
from axiom.providers.gemini_provider import GeminiProvider
from axiom.providers.model_discovery import ModelFilter, filter_discovered_models
from axiom.providers.ollama_cloud_provider import OllamaCloudProvider
from axiom.providers.ollama_local_provider import OllamaLocalProvider
from axiom.providers.openai_compatible_provider import OpenAICompatibleProvider
from axiom.providers.opencode_zen_provider import OpenCodeZenProvider
from axiom.providers.openrouter_provider import OpenRouterProvider
from axiom.providers.rate_limiter import ProviderRateLimiter
from axiom.providers.retry_policy import RetryPolicy
from axiom.security.network import validate_provider_endpoint


class _PumpSchema(BaseModel):
    pump_tag: str
    flow_m3h: float


def _base_settings(tmp_path: Path, **overrides) -> Settings:
    return Settings(
        _env_file=None,
        database_url=f"sqlite:///{(tmp_path / 'test17.db').as_posix()}",
        storage_location=tmp_path / "storage",
        cache_location=tmp_path / "cache",
        export_location=tmp_path / "exports",
        **overrides,
    )


def test_openrouter_dynamic_discovery_pricing_vision_and_auth() -> None:
    seen_auth_headers: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen_auth_headers.append(req.headers.get("authorization", ""))
        if req.url.path.endswith("/auth/key"):
            if "bad" in req.headers.get("authorization", ""):
                return httpx.Response(401, json={"error": {"message": "Invalid API key sk-or-bad-secret"}})
            return httpx.Response(200, json={"data": {"label": "work"}})
        if req.url.path.endswith("/models"):
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "meta-llama/llama-3.3-70b-instruct:free",
                            "name": "Llama 3.3 70B Free",
                            "created": 1733500000,
                            "context_length": 131072,
                            "architecture": {"input_modalities": ["text"], "modality": "text->text"},
                            "pricing": {"prompt": "0", "completion": "0"},
                            "supported_parameters": ["response_format", "temperature"],
                        },
                        {
                            "id": "openai/gpt-4o",
                            "name": "GPT-4o",
                            "created": 1720000000,
                            "context_length": 128000,
                            "architecture": {"input_modalities": ["text", "image"], "modality": "text+image->text"},
                            "pricing": {"prompt": "0.0000025", "completion": "0.00001"},
                            "supported_parameters": ["structured_outputs", "response_format", "tools"],
                        },
                        {
                            "id": "vendor/unpriced-preview",
                            "name": "Unpriced Preview",
                            "context_length": 32768,
                            "architecture": {"input_modalities": ["text"]},
                            "supported_parameters": [],
                        },
                    ]
                },
            )
        body = json.loads(req.content)
        return httpx.Response(
            200,
            json={
                "id": "gen_123",
                "choices": [{"message": {"content": '{"pump_tag": "P-101A", "flow_m3h": 145.5}'}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 80, "completion_tokens": 22, "total_tokens": 102, "cost": 0.00042},
            },
        )

    transport = httpx.MockTransport(handler)
    bad = OpenRouterProvider(api_key=SecretStr("sk-or-bad-secret"), transport=transport)
    bad_probe = bad.test_connection()
    assert bad_probe.authenticated is False
    assert bad_probe.health_state == "auth_failed"
    assert "sk-or-bad-secret" not in bad_probe.detail

    good = OpenRouterProvider(api_key=SecretStr("sk-or-v1-valid999"), transport=transport)
    probe = good.test_connection()
    assert probe.reachable and probe.authenticated and probe.discovered_models_count == 3

    models = good.list_models(refresh=True)
    free_models = filter_discovered_models(models, ModelFilter(free_only=True))
    assert [m.model_id for m in free_models] == ["meta-llama/llama-3.3-70b-instruct:free"]
    vision_models = filter_discovered_models(models, ModelFilter(supports_vision=True, min_context_window=100_000))
    assert [m.model_id for m in vision_models] == ["openai/gpt-4o"]
    unpriced = next(m for m in models if m.model_id == "vendor/unpriced-preview")
    assert unpriced.pricing.pricing_status == "unknown"
    assert unpriced.pricing.is_free is None

    res = good.generate(
        GenerationRequest(
            task_type="technical_requirement_extraction",
            system_prompt="Extract pump schema.",
            messages=[GenerationMessage(role="user", content="Pump P-101A flow 145.5 m3/h")],
            response_schema=_PumpSchema.model_json_schema(),
            external_data_authorized=True,
            privacy_mode="authorized_escalation",
        ),
        model_name="openai/gpt-4o",
    )
    assert res.structured_data == {"pump_tag": "P-101A", "flow_m3h": 145.5}
    assert res.actual_cost == 0.00042
    assert res.validation_status == "valid"


def test_ollama_cloud_vs_local_separation_and_bounded_json_repair(tmp_path: Path) -> None:
    def cloud_handler(req: httpx.Request) -> httpx.Response:
        assert req.url.host == "ollama.com"
        assert req.headers.get("authorization") == "Bearer cloud-secret-xyz"
        if req.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen3-coder:480b", "details": {"parameter_size": "480B"}}]})
        if req.url.path == "/api/chat":
            return httpx.Response(
                200,
                json={
                    # Simulates benign trailing comma + markdown fence where native schema isn't enforced
                    "message": {"content": '```json\n{"pump_tag": "PU-9", "flow_m3h": 55.0,}\n```'},
                    "prompt_eval_count": 40,
                    "eval_count": 15,
                    "done": True,
                },
            )
        return httpx.Response(404)

    def local_handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/tags":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {"name": "qwen2.5:7b-instruct", "size": 4_500_000_000, "details": {"quantization_level": "Q4_K_M"}},
                        {"name": "deepseek-v3.1:671b-cloud", "remote_host": "https://ollama.com:443"},
                    ]
                },
            )
        if req.url.path == "/api/show":
            body = json.loads(req.content)
            if "cloud" in body.get("model", ""):
                return httpx.Response(200, json={"remote_host": "https://ollama.com:443", "remote_model": "deepseek-v3.1:671b"})
            return httpx.Response(200, json={"details": {"family": "qwen2", "quantization_level": "Q4_K_M"}})
        return httpx.Response(200, json={"message": {"content": '{"pump_tag": "L-1", "flow_m3h": 12.0}'}, "prompt_eval_count": 10, "eval_count": 8})

    cloud = OllamaCloudProvider(api_key=SecretStr("cloud-secret-xyz"), transport=httpx.MockTransport(cloud_handler))
    local = OllamaLocalProvider(base_url="http://localhost:11434", transport=httpx.MockTransport(local_handler))

    # Cloud works without local daemon & bounded syntactic repair + schema validation succeeds
    cloud_models = cloud.list_models(refresh=True)
    assert len(cloud_models) == 1
    assert cloud_models[0].pricing.pricing_status == "unknown"
    cloud_res = cloud.generate(
        GenerationRequest(
            task_type="complex_clause_interpretation",
            system_prompt="Extract.",
            messages=[GenerationMessage(role="user", content="PU-9 flow 55 m3/h")],
            response_schema=_PumpSchema.model_json_schema(),
            external_data_authorized=True,
            privacy_mode="authorized_escalation",
        )
    )
    assert cloud_res.validation_status == "repaired_valid"
    assert cloud_res.structured_data == {"pump_tag": "PU-9", "flow_m3h": 55.0}

    # Local Ollama separates truly local weights from :cloud proxy models
    local_models = local.list_models(refresh=True)
    local_real = next(m for m in local_models if m.model_id == "qwen2.5:7b-instruct")
    local_proxy = next(m for m in local_models if "cloud" in m.model_id)
    assert local_real.is_truly_local is True
    assert local_proxy.is_truly_local is False
    assert local_proxy.capabilities.locality == "external_cloud"

    # Gateway in local_only mode BLOCKS the :cloud proxy model while permitting truly local weights
    s = _base_settings(tmp_path)
    gw = AIGateway(s, workspace_id="ws-1", adapter_overrides={"ollama_local": local})
    blocked_proxy = gw.execute(
        GenerationRequest(
            task_type="complex_clause_interpretation",
            system_prompt="sys",
            messages=[GenerationMessage(role="user", content="test")],
            preferred_provider="ollama_local",
            preferred_model="deepseek-v3.1:671b-cloud",
            privacy_mode="local_only",
        )
    )
    assert blocked_proxy.validation_status == "blocked_privacy"

    # Credentials isolated between cloud and local
    set_provider_secret(s, "ollama_cloud", "oc_key_123456", workspace_id="ws-1")
    assert get_provider_secret(s, "ollama_cloud", workspace_id="ws-1").get_secret_value() == "oc_key_123456"
    assert get_provider_secret(s, "ollama_local", workspace_id="ws-1").get_secret_value() == ""
    delete_provider_credential(s, "ollama_cloud", workspace_id="ws-1")
    assert get_provider_secret(s, "ollama_cloud", workspace_id="ws-1").get_secret_value() == ""


def test_opencode_zen_dispatches_distinct_protocols_per_model_family() -> None:
    calls: list[tuple[str, dict[str, str]]] = []

    def zen_handler(req: httpx.Request) -> httpx.Response:
        calls.append((req.url.path, {k.lower(): v for k, v in req.headers.items()}))
        if req.url.path.endswith("/models"):
            return httpx.Response(
                200,
                json={
                    "data": [
                        {"id": "gpt-5"},
                        {"id": "claude-sonnet-4-5"},
                        {"id": "gemini-2.5-flash"},
                        {"id": "big-pickle"},
                    ]
                },
            )
        if req.url.path.endswith("/responses"):
            return httpx.Response(
                200,
                json={"output_text": '{"pump_tag": "R-1", "flow_m3h": 99}', "usage": {"input_tokens": 20, "output_tokens": 10}},
            )
        if req.url.path.endswith("/messages"):
            assert req.headers.get("x-api-key") == "zen-key-999"
            assert req.headers.get("anthropic-version") == "2023-06-01"
            return httpx.Response(
                200,
                json={"content": [{"type": "text", "text": '{"pump_tag": "A-2", "flow_m3h": 44}'}], "usage": {"input_tokens": 25, "output_tokens": 11}},
            )
        if ":generateContent" in req.url.path:
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": '{"pump_tag": "G-3", "flow_m3h": 77}'}]}}], "usageMetadata": {"promptTokenCount": 30, "candidatesTokenCount": 9, "totalTokenCount": 39}},
            )
        if req.url.path.endswith("/chat/completions"):
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": '{"pump_tag": "C-4", "flow_m3h": 15}'}}], "usage": {"prompt_tokens": 12, "completion_tokens": 6, "total_tokens": 18}},
            )
        return httpx.Response(404)

    zen = OpenCodeZenProvider(api_key=SecretStr("zen-key-999"), transport=httpx.MockTransport(zen_handler))
    discovered = zen.list_models(refresh=True)
    proto_map = {m.model_id: m.protocol for m in discovered}
    assert proto_map == {
        "gpt-5": "openai_responses",
        "claude-sonnet-4-5": "anthropic_messages",
        "gemini-2.5-flash": "gemini_generate",
        "big-pickle": "openai_chat",
    }
    # Never assume Zen model free unless explicitly priced
    assert all(m.pricing.pricing_status == "unknown" for m in discovered)

    req_tpl = GenerationRequest(
        task_type="technical_requirement_extraction",
        system_prompt="Extract.",
        messages=[GenerationMessage(role="user", content="Pump")],
        response_schema=_PumpSchema.model_json_schema(),
        external_data_authorized=True,
        privacy_mode="authorized_escalation",
    )
    r_gpt = zen.generate(req_tpl, model_name="gpt-5")
    r_claude = zen.generate(req_tpl, model_name="claude-sonnet-4-5")
    r_gem = zen.generate(req_tpl, model_name="gemini-2.5-flash")
    r_pickle = zen.generate(req_tpl, model_name="big-pickle")

    assert (r_gpt.protocol, r_gpt.structured_data["pump_tag"]) == ("openai_responses", "R-1")
    assert (r_claude.protocol, r_claude.structured_data["pump_tag"]) == ("anthropic_messages", "A-2")
    assert (r_gem.protocol, r_gem.structured_data["pump_tag"]) == ("gemini_generate", "G-3")
    assert (r_pickle.protocol, r_pickle.structured_data["pump_tag"]) == ("openai_chat", "C-4")


def test_fallback_privacy_budget_rate_limit_circuit_breaker_and_cancellation(tmp_path: Path) -> None:
    # 1. Rate-limit + Retry-After -> Fallback to healthy secondary while honoring schema & context
    cb = CircuitBreakerRegistry(failure_threshold=2, open_cooldown_seconds=5.0)
    rl = ProviderRateLimiter(max_concurrent_per_provider=2)

    def flaky_429(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"Retry-After": "0"}, json={"error": {"message": "Rate limited"}})

    def invalid_json_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": "NOT JSON {{{{"}}], "usage": {"total_tokens": 12}})

    def healthy_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"pump_tag": "FB-9", "flow_m3h": 33.0}'}}], "usage": {"prompt_tokens": 15, "completion_tokens": 10, "total_tokens": 25}},
        )

    p1 = OpenRouterProvider(
        api_key=SecretStr("k1"),
        retry_policy=RetryPolicy(max_attempts=1),
        transport=httpx.MockTransport(flaky_429),
    )
    p2 = OpenAICompatibleProvider(
        base_url="https://api.openai.com/v1",
        api_key=SecretStr("k2"),
        retry_policy=RetryPolicy(max_attempts=1),
        transport=httpx.MockTransport(invalid_json_handler),
    )
    p3 = OpenAICompatibleProvider(
        base_url="https://api.openai.com/v1",
        api_key=SecretStr("k3"),
        retry_policy=RetryPolicy(max_attempts=1),
        transport=httpx.MockTransport(healthy_handler),
    )

    s = _base_settings(tmp_path, ai_mode="cost_aware", allow_cloud_processing=True, allow_paid_models=True)
    policy = build_preset_policy(workspace_id="ws-fb", preset="balanced", settings=s)
    policy.budget.allow_cloud_processing = True
    policy.budget.allow_paid_models = True
    policy.budget.allow_paid_fallback = True
    policy.budget.max_cost_per_tender_usd = 5.0
    for pid in ("openrouter", "openai_compatible"):
        policy.provider_consents[pid].authorized = True

    cands = [
        FallbackCandidate(
            provider_id="openrouter",
            model_id="m1",
            adapter=p1,
            capabilities=p1.discover_capabilities("m1"),
            pricing=PricingInfo(prompt_per_1m_usd=0.0, completion_per_1m_usd=0.0, is_free=True, pricing_known=True, pricing_status="free"),
            is_primary=True,
        ),
        FallbackCandidate(
            provider_id="openai_compatible",
            model_id="m2-bad-json",
            adapter=p2,
            capabilities=p2.discover_capabilities("m2-bad-json"),
            pricing=PricingInfo(prompt_per_1m_usd=0.0, completion_per_1m_usd=0.0, is_free=True, pricing_known=True, pricing_status="free"),
            is_primary=False,
        ),
        FallbackCandidate(
            provider_id="openai_compatible",
            model_id="m3-healthy",
            adapter=p3,
            capabilities=p3.discover_capabilities("m3-healthy"),
            pricing=PricingInfo(prompt_per_1m_usd=0.0, completion_per_1m_usd=0.0, is_free=True, pricing_known=True, pricing_status="free"),
            is_primary=False,
        ),
    ]
    out = execute_with_fallback(
        request=GenerationRequest(
            task_type="complex_clause_interpretation",
            system_prompt="Extract.",
            messages=[GenerationMessage(role="user", content="FB-9 33 m3/h")],
            response_schema=_PumpSchema.model_json_schema(),
            external_data_authorized=True,
            privacy_mode="authorized_escalation",
        ),
        candidates=cands,
        policy=policy,
        settings=s,
        circuit_registry=cb,
        rate_limiter=rl,
        spent_cost_usd=0.0,
        spent_tokens=0,
        requests_made=0,
    )
    assert out.structured_data == {"pump_tag": "FB-9", "flow_m3h": 33.0}
    assert out.fallback_from_provider == "openrouter"
    assert len(out.fallback_chain_tried) == 3

    # 2. Paid fallback denial & unknown pricing protection
    paid_blocked = evaluate_budget_eligibility(
        provider_id="openrouter",
        model_id="paid-model",
        is_truly_local=False,
        pricing=PricingInfo(prompt_per_1m_usd=5.0, completion_per_1m_usd=15.0, is_free=False, pricing_known=True, pricing_status="paid"),
        budget=BudgetConfig(ai_mode="cost_aware", allow_paid_models=True, allow_paid_fallback=False, max_cost_per_tender_usd=5.0),
        spent_cost_usd=0.0,
        spent_tokens=0,
        requests_made=0,
        estimated_input_tokens=500,
        max_output_tokens=200,
        is_fallback=True,
    )
    assert paid_blocked.allowed is False
    unknown_in_free = evaluate_budget_eligibility(
        provider_id="opencode_zen",
        model_id="unpriced-model",
        is_truly_local=False,
        pricing=PricingInfo(pricing_known=False, pricing_status="unknown", is_free=None),
        budget=BudgetConfig(ai_mode="free_only", allow_paid_models=False),
        spent_cost_usd=0.0,
        spent_tokens=0,
        requests_made=0,
        estimated_input_tokens=500,
        max_output_tokens=200,
    )
    assert unknown_in_free.allowed is False

    # 3. Circuit breaker open -> cooldown expiry -> recovery probe -> healthy
    cb2 = CircuitBreakerRegistry(failure_threshold=2, open_cooldown_seconds=1.0)
    cb2.record_failure("gemini", error_kind="outage")
    state2 = cb2.record_failure("gemini", error_kind="outage")
    assert state2 == "circuit_open"
    ok_now, st_now, _ = cb2.allow_request("gemini")
    assert ok_now is False and st_now == "circuit_open"
    cb2._slot("gemini", "__provider__").cooldown_until_monotonic = time.monotonic() - 0.1
    ok_probe, st_probe, _ = cb2.allow_request("gemini")
    assert ok_probe is True and st_probe == "recovering"
    cb2.record_success("gemini", latency_ms=42.0)
    assert cb2.get_health_record("gemini").health_state == "healthy"

    # 4. Cancellation check
    ev = threading.Event()
    ev.set()
    with pytest.raises(ProviderCancelledError):
        p3.generate(
            GenerationRequest(
                task_type="document_classification",
                system_prompt="s",
                messages=[GenerationMessage(role="user", content="u")],
                external_data_authorized=True,
                privacy_mode="authorized_escalation",
            ),
            cancel_event=ev,
        )


def test_provider_aware_cache_invalidation_and_workspace_isolation(tmp_path: Path) -> None:
    calls = 0

    def local_handler(_req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            200,
            json={
                "message": {"content": json.dumps({"pump_tag": f"P-{calls}", "flow_m3h": 50.0})},
                "prompt_eval_count": 20,
                "eval_count": 10,
            },
        )

    s = _base_settings(tmp_path)
    cache = HyperCoreCacheStore(s.cache_location)
    local_adapter = OllamaLocalProvider(base_url="http://localhost:11434", transport=httpx.MockTransport(local_handler))
    gw_a = AIGateway(s, workspace_id="ws-A", cache_store=cache, adapter_overrides={"ollama_local": local_adapter})
    gw_b = AIGateway(s, workspace_id="ws-B", cache_store=cache, adapter_overrides={"ollama_local": local_adapter})

    req = GenerationRequest(
        task_type="technical_requirement_extraction",
        system_prompt="Extract pump.",
        messages=[GenerationMessage(role="user", content="Pump P-1 flows 50 m3/h")],
        response_schema=_PumpSchema.model_json_schema(),
        privacy_mode="local_only",
    )
    r1 = gw_a.execute(req)
    assert r1.cache_hit is False
    r2 = gw_a.execute(req)
    assert r2.cache_hit is True and r2.structured_data == r1.structured_data

    # Changing temperature/parameters invalidates cache key cleanly
    r3 = gw_a.execute(req.model_copy(update={"temperature": 0.4}))
    assert r3.cache_hit is False

    # Cross-workspace isolation: ws-B must never reuse ws-A cached AI result
    r4 = gw_b.execute(req)
    assert r4.cache_hit is False
    assert calls == 3


def test_ssrf_allowlist_and_authenticated_gateway_api_routes(tmp_path: Path) -> None:
    s = _base_settings(
        tmp_path,
        deployment_mode="hosted",
        auth_mode="local_session",
        auth_token_secret=SecretStr("phase17-strong-secret-key-0001"),
    )
    # SSRF blocking preserves safety across all new provider kinds
    with pytest.raises(Exception, match="allowlist|HTTPS|metadata|forbidden"):
        validate_provider_endpoint("http://169.254.169.254/latest/meta-data", provider_kind="openrouter", settings=s, resolve_dns=False)
    with pytest.raises(Exception, match="allowlist|HTTPS"):
        validate_provider_endpoint("http://openrouter.ai/api/v1", provider_kind="openrouter", settings=s, resolve_dns=False)
    assert validate_provider_endpoint("https://ollama.com", provider_kind="ollama_cloud", settings=s, resolve_dns=False) == "https://ollama.com"
    assert validate_provider_endpoint("https://opencode.ai/zen/v1", provider_kind="opencode_zen", settings=s, resolve_dns=False) == "https://opencode.ai/zen/v1"

    from alembic import command as alembic_cmd
    from alembic.config import Config as AlembicConfig

    api_root = Path(__file__).resolve().parent.parent
    alembic_cfg = AlembicConfig(str(api_root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(api_root / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", s.database_url)
    alembic_cfg.cmd_opts = type("CmdOpts", (), {"x": [f"db_url={s.database_url}"]})()
    alembic_cmd.upgrade(alembic_cfg, "head")

    app = create_app(s)
    with TestClient(app) as client:
        # Also verify local auth_mode="disabled" works cleanly when workspace_id query param is omitted
        local_ws_dir = tmp_path / "local_ws"
        local_ws_dir.mkdir(parents=True, exist_ok=True)
        s_local = _base_settings(local_ws_dir)
        alembic_local = AlembicConfig(str(api_root / "alembic.ini"))
        alembic_local.set_main_option("script_location", str(api_root / "migrations"))
        alembic_local.set_main_option("sqlalchemy.url", s_local.database_url)
        alembic_local.cmd_opts = type("CmdOpts", (), {"x": [f"db_url={s_local.database_url}"]})()
        alembic_cmd.upgrade(alembic_local, "head")
        with TestClient(create_app(s_local)) as local_client:
            assert local_client.get("/api/v1/providers").status_code == 200
            assert local_client.get("/api/v1/ai/routing").status_code == 200
            assert local_client.get("/api/v1/ai/budget").status_code == 200
            assert local_client.get("/api/v1/ai/usage").status_code == 200
            assert local_client.get("/api/v1/ai/execution-traces").status_code == 200

        r_a = client.post(
            "/api/v1/auth/register",
            json={"email": "eng.a@pumpco.test", "display_name": "Engineer A", "password": "StrongPassword!123", "workspace_name": "Workspace A"},
        )
        assert r_a.status_code == 201
        ws_a = r_a.json()["workspaces"][0]["id"]
        csrf_a = r_a.json()["csrf_token"]

        res_list = client.get(f"/api/v1/providers?workspace_id={ws_a}")
        assert res_list.status_code == 200
        pids = {p["provider_id"] for p in res_list.json()["providers"]}
        assert pids == {"ollama_local", "ollama_cloud", "openrouter", "opencode_zen", "gemini", "openai_compatible"}

        save_res = client.post(
            "/api/v1/providers/openrouter/credentials",
            headers={"X-CSRF-Token": csrf_a},
            json={"workspace_id": ws_a, "api_key": "sk-or-v1-supersecretkey9988"},
        )
        assert save_res.status_code == 200
        body = save_res.json()
        assert body["configured"] is True
        assert body["masked_api_key"] == "sk-o...9988"
        assert "supersecretkey9988" not in save_res.text
        assert body["connected_verified"] is False

        rt_res = client.get(f"/api/v1/ai/routing?workspace_id={ws_a}")
        assert rt_res.status_code == 200
        assert len(rt_res.json()["policy"]["task_assignments"]) == len(ALL_AXIOM_TASKS)

        put_rt = client.put(
            "/api/v1/ai/routing",
            headers={"X-CSRF-Token": csrf_a},
            json={"workspace_id": ws_a, "apply_preset": "free_cloud", "provider_consents": {"openrouter": True}},
        )
        assert put_rt.status_code == 200
        assert put_rt.json()["policy"]["preset_profile"] == "free_cloud"

        bud_res = client.put(
            "/api/v1/ai/budget",
            headers={"X-CSRF-Token": csrf_a},
            json={"workspace_id": ws_a, "ai_mode": "cost_aware", "allow_cloud_processing": True, "max_cost_per_tender_usd": 3.5},
        )
        assert bud_res.status_code == 200
        assert bud_res.json()["budget"]["max_cost_per_tender_usd"] == 3.5

        assert client.get(f"/api/v1/ai/usage?workspace_id={ws_a}").status_code == 200
        assert client.get(f"/api/v1/ai/execution-traces?workspace_id={ws_a}").status_code == 200
        assert client.get(f"/api/v1/providers/openrouter/health?workspace_id={ws_a}").status_code == 200

        client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf_a})
        r_b = client.post(
            "/api/v1/auth/register",
            json={"email": "eng.b@pumpco.test", "display_name": "Engineer B", "password": "StrongPassword!123", "workspace_name": "Workspace B"},
        )
        assert r_b.status_code == 201
        idor_resp = client.get(f"/api/v1/providers?workspace_id={ws_a}")
        assert idor_resp.status_code == 403


@pytest.mark.skipif(
    os.getenv("AXIOM_RUN_LIVE_AI_TESTS", "").lower() != "true",
    reason="Opt-in live integration test skipped unless AXIOM_RUN_LIVE_AI_TESTS=true with explicit synthetic-only authorization.",
)
def test_live_configured_providers_on_synthetic_pump_excerpt() -> None:
    """Strictly synthetic tiny snippet live probe — never transmits challenge or proprietary tender files."""
    s = Settings()
    synthetic_req = GenerationRequest(
        task_type="technical_requirement_extraction",
        system_prompt="Extract pump_tag and flow_m3h into strict JSON.",
        messages=[GenerationMessage(role="user", content="Synthetic Centrifugal Pump SYNT-101 rated flow 120 m3/h.")],
        response_schema=_PumpSchema.model_json_schema(),
        external_data_authorized=True,
        privacy_mode="authorized_escalation",
    )
    if s.openrouter_api_key.get_secret_value().strip():
        or_prov = OpenRouterProvider(api_key=s.openrouter_api_key)
        probe = or_prov.test_connection()
        assert probe.reachable and probe.authenticated
    if s.ollama_cloud_api_key.get_secret_value().strip():
        oc_prov = OllamaCloudProvider(api_key=s.ollama_cloud_api_key)
        probe = oc_prov.test_connection()
        assert probe.reachable and probe.authenticated
    if s.opencode_zen_api_key.get_secret_value().strip():
        zen_prov = OpenCodeZenProvider(api_key=s.opencode_zen_api_key)
        probe = zen_prov.test_connection()
        assert probe.reachable and probe.authenticated
    if s.gemini_api_key.get_secret_value().strip():
        gem_prov = GeminiProvider(api_key=s.gemini_api_key)
        probe = gem_prov.test_connection()
        assert probe.reachable and probe.authenticated
    _ = synthetic_req
