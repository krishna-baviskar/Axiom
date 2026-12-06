"""Phase 19 Evaluation 12: Provider Fallback, Privacy Attribution & Complexity Routing."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
from pydantic import SecretStr

from axiom.copilot.conversation_store import CopilotConversationStore
from axiom.copilot.models import PageContext
from axiom.copilot.orchestrator import CopilotOrchestrator
from axiom.providers.contracts import FallbackTarget
from axiom.providers.gateway import AIGateway, build_preset_policy
from axiom.providers.ollama_local_provider import OllamaLocalProvider
from axiom.providers.openrouter_provider import OpenRouterProvider
from axiom.providers.privacy_policy import stamp_consent
from tests.copilot.conftest import make_test_principal, seed_structured_multi_pump_tender


def test_provider_privacy_block_fallback_and_cloud_synthesis(tmp_path: Path) -> None:
    env = seed_structured_multi_pump_tender(tmp_path)
    try:
        db = env["db"]
        conv = CopilotConversationStore(db).create_conversation(
            workspace_id=env["workspace_id"],
            tender_pack_id=env["tender_id"],
            title="Provider Routing",
        )
        orch = CopilotOrchestrator()
        principal = make_test_principal()
        pctx = PageContext(
            route=f"/tenders/{env['tender_id']}/pumps",
            page_type="pumps",
            workspace_id=env["workspace_id"],
            tender_id=env["tender_id"],
        )

        # 1. Privacy policy blocks unauthorized cloud call explicitly without hiding deterministic result
        _, blocked_env = orch.execute_turn(
            db,
            settings=env["settings"],
            principal=principal,
            conversation_id=conv.id,
            user_question="How many requested pumps are there?",
            page_context=pctx,
            preferred_provider="openrouter",
            preferred_model="auto:free",
            external_data_authorized=False,
        )
        assert "8 unit(s)" in blocked_env.answer_text
        assert any(b.title == "External AI Model Blocked by Privacy Mode" for b in blocked_env.blocks)

        # 2. Authorized OpenRouter fails 503 -> falls back cleanly to Local Ollama and preserves exact winner P-103
        def openrouter_fail(_req: httpx.Request) -> httpx.Response:
            return httpx.Response(503, json={"error": {"message": "Upstream overloaded"}})

        def local_ok(_req: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "model": "qwen2.5:7b-instruct",
                    "message": {
                        "role": "assistant",
                        "content": "P-103 has the highest Differential Head at 140 m (extracted from pump_spec_rev0.pdf p.2). P-105 has missing motor rating.",
                    },
                    "done": True,
                    "prompt_eval_count": 120,
                    "eval_count": 32,
                },
            )

        policy = build_preset_policy(workspace_id=env["workspace_id"], preset="balanced", settings=env["settings"])
        policy.budget.allow_cloud_processing = True
        policy.provider_consents["openrouter"] = stamp_consent(
            policy.provider_consents["openrouter"], actor="tester", authorized=True
        )
        policy.task_assignments["copilot_reasoning"].primary_provider = "openrouter"
        policy.task_assignments["copilot_reasoning"].primary_model = "meta-llama/llama-3.3-70b-instruct:free"
        policy.task_assignments["copilot_reasoning"].fallback_targets = [
            FallbackTarget(provider_id="ollama_local", model_id="qwen2.5:7b-instruct")
        ]

        gw = AIGateway(
            env["settings"],
            workspace_id=env["workspace_id"],
            policy=policy,
            db=db,
            adapter_overrides={
                "openrouter": OpenRouterProvider(api_key=SecretStr("sk-or-test"), transport=httpx.MockTransport(openrouter_fail)),
                "ollama_local": OllamaLocalProvider(base_url="http://localhost:11434", transport=httpx.MockTransport(local_ok)),
            },
        )

        mid, fb_env = orch.execute_turn(
            db,
            settings=env["settings"],
            principal=principal,
            conversation_id=conv.id,
            user_question="Which pump has the highest differential head?",
            page_context=pctx,
            preferred_provider="openrouter",
            external_data_authorized=True,
            gateway_override=gw,
        )
        assert "P-103" in fb_env.answer_text
        msg = CopilotConversationStore(db).get_message(mid, workspace_id=env["workspace_id"])
        assert msg.provider_id == "ollama_local"
        assert msg.diagnostics_json["model_route"]["provider_id"] == "ollama_local"
    finally:
        db.close()
        env["engine"].dispose()
