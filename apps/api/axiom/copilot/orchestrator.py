"""Bounded agentic Copilot orchestrator driving context -> intent -> tools -> verification -> SSE stream."""

from __future__ import annotations

import threading
from collections.abc import Generator
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from axiom.copilot.action_policy import sanitize_ui_actions
from axiom.copilot.answer_composer import compose_copilot_answer
from axiom.copilot.answer_verifier import verify_copilot_answer
from axiom.copilot.cache import CopilotAnswerCache, compute_tender_state_digest
from axiom.copilot.citation_resolver import resolve_and_filter_citations
from axiom.copilot.context_builder import build_semantic_context
from axiom.copilot.conversation_memory import prepare_conversation_memory
from axiom.copilot.conversation_store import CopilotConversationStore
from axiom.copilot.followup_generator import generate_contextual_suggestions
from axiom.copilot.intent_router import classify_question_intent
from axiom.copilot.models import (
    CopilotAnswerEnvelope,
    CopilotCitation,
    CopilotScopeMode,
    CopilotToolExecutionSummary,
    CopilotToolResult,
    CopilotUIAction,
    PageContext,
)
from axiom.copilot.permission_guard import sanitize_user_question
from axiom.copilot.query_planner import build_deterministic_tool_plan
from axiom.copilot.streaming import format_sse_frame, get_copilot_cancel_registry
from axiom.copilot.tool_executor import CopilotToolExecutor
from axiom.copilot.tool_registry import CopilotToolRegistry, CopilotToolRuntime
from axiom.copilot.tools import build_default_tool_registry
from axiom.core.config import Settings
from axiom.persistence.models import Document, Requirement, ValidationFinding
from axiom.providers.base import ProviderCancelledError
from axiom.providers.contracts import canonicalize_provider_id
from axiom.providers.gateway import AIGateway
from axiom.security.auth import AuthPrincipal


class CopilotOrchestrator:
    """Runs bounded, deterministic-first, Gateway-integrated Copilot turns with SSE persistence."""

    def __init__(
        self,
        *,
        registry: CopilotToolRegistry | None = None,
    ) -> None:
        self._registry = registry or build_default_tool_registry()
        self._executor = CopilotToolExecutor(self._registry)

    @property
    def registry(self) -> CopilotToolRegistry:
        return self._registry

    def _tender_state_digest(self, db: Session, tender_id: str | None, revision_num: int, updated_at: Any) -> str:
        if not tender_id:
            return "workspace-only"
        doc_hashes = list(
            db.scalars(select(Document.sha256).where(Document.tender_pack_id == tender_id)).all()
        )
        req_count = int(db.scalar(select(func.count()).select_from(Requirement).where(Requirement.tender_pack_id == tender_id)) or 0)
        find_count = int(db.scalar(select(func.count()).select_from(ValidationFinding).where(ValidationFinding.tender_pack_id == tender_id)) or 0)
        return compute_tender_state_digest(
            tender_updated_at=updated_at,
            revision_num=revision_num,
            doc_hashes=doc_hashes,
            req_count=req_count,
            finding_count=find_count,
        )

    def execute_turn(
        self,
        db: Session,
        *,
        settings: Settings,
        principal: AuthPrincipal,
        conversation_id: str,
        user_question: str,
        page_context: PageContext,
        scope_mode: CopilotScopeMode | None = None,
        preferred_provider: str | None = None,
        preferred_model: str | None = None,
        external_data_authorized: bool = False,
        gateway_override: AIGateway | None = None,
        assistant_message_id: str | None = None,
    ) -> tuple[str, CopilotAnswerEnvelope]:
        store = CopilotConversationStore(db)
        cleaned_q, sec_flags = sanitize_user_question(user_question)
        sem_ctx, _notes = build_semantic_context(
            db,
            settings=settings,
            principal=principal,
            raw_context=page_context,
            scope_override=scope_mode,
        )
        conv = store.get_conversation(conversation_id, workspace_id=sem_ctx.workspace_id)
        prior_msgs = store.list_messages(conversation_id, limit=settings.copilot_max_history_messages)

        user_msg = store.add_message(
            conversation_id=conversation_id,
            workspace_id=sem_ctx.workspace_id,
            tender_pack_id=sem_ctx.tender_id,
            role="user",
            content=cleaned_q or user_question,
            scope_mode=sem_ctx.scope_mode,
            applicable_revision=sem_ctx.current_revision_num if sem_ctx.tender_id else None,
            context_json=sem_ctx.page_context.model_dump(mode="json"),
        )
        _ = user_msg

        assistant_msg = (
            store.get_message(assistant_message_id, workspace_id=sem_ctx.workspace_id)
            if assistant_message_id
            else store.add_message(
                conversation_id=conversation_id,
                workspace_id=sem_ctx.workspace_id,
                tender_pack_id=sem_ctx.tender_id,
                role="assistant",
                content="",
                status="streaming",
                scope_mode=sem_ctx.scope_mode,
                applicable_revision=sem_ctx.current_revision_num if sem_ctx.tender_id else None,
            )
        )
        msg_id = assistant_msg.id
        cancel_reg = get_copilot_cancel_registry()
        cancel_ev = cancel_reg.register(msg_id)
        seq = 0

        def _emit(event_type: str, payload: dict[str, Any]) -> None:
            nonlocal seq
            seq += 1
            store.append_stream_event(
                message_id=msg_id,
                conversation_id=conversation_id,
                seq=seq,
                event_type=event_type,
                payload=payload,
            )

        _emit("message_started", {"message_id": msg_id, "conversation_id": conversation_id})
        _emit(
            "context_resolved",
            {
                "workspace_id": sem_ctx.workspace_id,
                "tender_id": sem_ctx.tender_id,
                "tender_title": sem_ctx.tender_title,
                "page_type": sem_ctx.page_context.page_type,
                "scope_mode": sem_ctx.scope_mode,
                "revision_num": sem_ctx.current_revision_num,
                "privacy_mode": sem_ctx.privacy_mode,
            },
        )

        memory = prepare_conversation_memory(
            conversation=conv,
            messages=prior_msgs,
            current_tender_id=sem_ctx.tender_id,
            current_revision_num=sem_ctx.current_revision_num,
            max_history_messages=settings.copilot_max_history_messages,
            token_budget=settings.copilot_history_token_budget,
        )
        if conv.tender_pack_id != sem_ctx.tender_id or conv.revision_id != sem_ctx.current_revision_num:
            store.update_conversation(
                conversation_id,
                workspace_id=sem_ctx.workspace_id,
                tender_pack_id=sem_ctx.tender_id,
                scope_mode=sem_ctx.scope_mode,
                revision_id=sem_ctx.current_revision_num if sem_ctx.tender_id else None,
                summary_text=memory.summary_text,
                context_snapshot=sem_ctx.page_context.model_dump(mode="json"),
            )

        try:
            intent = classify_question_intent(cleaned_q, page_type=sem_ctx.page_context.page_type)
            _emit("warning", {"message": intent.operation_summary, "kind": "operation_status"})

            # Revision- and privacy-aware cache lookup
            tender_row = None
            if sem_ctx.tender_id:
                from axiom.persistence.models import TenderPack
                tender_row = db.get(TenderPack, sem_ctx.tender_id)
            state_digest = self._tender_state_digest(
                db, sem_ctx.tender_id, sem_ctx.current_revision_num, tender_row.updated_at if tender_row else None
            )
            eff_prov = canonicalize_provider_id(preferred_provider) or settings.ai_provider
            eff_model = preferred_model or settings.ai_model
            priv_scope = "external_authorized" if (external_data_authorized or sem_ctx.cloud_processing_allowed) else "local_strict"
            cache = CopilotAnswerCache(settings.cache_location)
            cached_env = cache.get(
                workspace_id=sem_ctx.workspace_id,
                tender_id=sem_ctx.tender_id,
                tender_state_digest=state_digest,
                revision_num=sem_ctx.current_revision_num,
                scope_mode=sem_ctx.scope_mode,
                question=cleaned_q,
                page_context=sem_ctx.page_context,
                provider_id=eff_prov,
                model_id=eff_model,
                privacy_scope=priv_scope,
            )

            if cached_env is not None and not sec_flags:
                rev_warn = memory.revision_warning or memory.scope_change_warning
                final_env = cached_env.model_copy(update={"revision_warning": rev_warn})
                if rev_warn:
                    _emit("warning", {"message": rev_warn, "kind": "revision_warning"})
                for cit in final_env.citations:
                    _emit("evidence_found", cit.model_dump(mode="json"))
                for chunk_i in range(0, max(1, len(final_env.answer_text)), 180):
                    _emit("text_delta", {"delta": final_env.answer_text[chunk_i : chunk_i + 180]})
                for blk in final_env.blocks:
                    _emit("response_block", blk.model_dump(mode="json"))
                _emit("usage_update", {"cache_hit": True, "provider_id": eff_prov, "model_id": eff_model})
                store.finalize_assistant_message(
                    msg_id,
                    workspace_id=sem_ctx.workspace_id,
                    content=final_env.answer_text,
                    status="completed",
                    intent=intent.primary_intent,
                    applicable_revision=final_env.applicable_revision,
                    revision_warning=final_env.revision_warning,
                    verification_status=final_env.verification_status,
                    response_blocks=[b.model_dump(mode="json") for b in final_env.blocks],
                    citations=[c.model_dump(mode="json") for c in final_env.citations],
                    tool_summaries=[t.model_dump(mode="json") for t in final_env.tool_summaries],
                    actions=[a.model_dump(mode="json") for a in final_env.actions],
                    assumptions=final_env.assumptions,
                    unresolved=final_env.unresolved_information,
                    followups=final_env.suggested_followups,
                    provider_id=eff_prov,
                    model_id=eff_model,
                    input_tokens=0,
                    output_tokens=0,
                    estimated_cost_usd=0.0,
                )
                _emit("message_completed", {"message_id": msg_id, "verification_status": final_env.verification_status, "cache_hit": True})
                cancel_reg.release(msg_id)
                return msg_id, final_env

            # Execute bounded deterministic tool plan
            plans, needs_clar = build_deterministic_tool_plan(
                question=cleaned_q,
                intent=intent,
                context=sem_ctx,
                max_tools=settings.copilot_max_tool_calls,
            )
            runtime = CopilotToolRuntime(
                db=db,
                settings=settings,
                principal=principal,
                workspace_id=sem_ctx.workspace_id,
                tender_id=sem_ctx.tender_id,
                context=sem_ctx,
            )
            tool_results: list[CopilotToolResult] = []
            tool_summaries: list[CopilotToolExecutionSummary] = []
            raw_citations: list[CopilotCitation] = []
            raw_actions: list[CopilotUIAction] = []

            for step in plans:
                if cancel_ev.is_set():
                    raise ProviderCancelledError("Copilot request cancelled by user.")
                _emit("tool_started", {"tool_name": step.tool_name, "rationale": step.rationale})
                res, sum_row = self._executor.execute_plan_step(runtime=runtime, step=step, cancel_event=cancel_ev)
                tool_results.append(res)
                tool_summaries.append(sum_row)
                raw_citations.extend(res.citations)
                raw_actions.extend(res.actions)
                _emit("tool_completed", sum_row.model_dump(mode="json"))

            verified_cits = resolve_and_filter_citations(
                db,
                tender_id=sem_ctx.tender_id,
                workspace_id=sem_ctx.workspace_id,
                raw_citations=raw_citations,
            )
            for cit in verified_cits:
                _emit("evidence_found", cit.model_dump(mode="json"))

            gw = gateway_override or AIGateway(settings, workspace_id=sem_ctx.workspace_id, db=db)
            composed, gen_res = compose_copilot_answer(
                question=cleaned_q,
                intent=intent,
                context=sem_ctx,
                memory_summary=memory.summary_text,
                recent_messages=memory.recent_messages,
                tool_results=tool_results,
                tool_summaries=tool_summaries,
                actions=sanitize_ui_actions(raw_actions),
                needs_clarification=needs_clar,
                security_flags=sec_flags,
                settings=settings,
                gateway=gw,
                preferred_provider=preferred_provider,
                preferred_model=preferred_model,
                external_data_authorized=external_data_authorized,
                cancel_event=cancel_ev,
            )

            rev_warn = memory.revision_warning or memory.scope_change_warning
            followups = generate_contextual_suggestions(db, context=sem_ctx)
            verified_env = verify_copilot_answer(
                db,
                envelope=composed.model_copy(
                    update={
                        "revision_warning": rev_warn,
                        "suggested_followups": followups,
                    }
                ),
                citations=verified_cits,
                tool_results=tool_results,
                context=sem_ctx,
            )
            if rev_warn:
                _emit("warning", {"message": rev_warn, "kind": "revision_warning"})

            # Stream text chunks & typed response blocks cleanly
            for chunk_i in range(0, max(1, len(verified_env.answer_text)), 160):
                if cancel_ev.is_set():
                    raise ProviderCancelledError("Copilot stream cancelled mid-output.")
                _emit("text_delta", {"delta": verified_env.answer_text[chunk_i : chunk_i + 160]})
            for blk in verified_env.blocks:
                _emit("response_block", blk.model_dump(mode="json"))

            used_prov = gen_res.provider if gen_res else "rules_only"
            used_mod = gen_res.model if gen_res else "deterministic"
            in_tok = gen_res.input_tokens if gen_res else 0
            out_tok = gen_res.output_tokens if gen_res else 0
            est_cost = gen_res.actual_cost or gen_res.estimated_cost if gen_res else 0.0
            _emit(
                "usage_update",
                {
                    "provider_id": used_prov,
                    "model_id": used_mod,
                    "input_tokens": in_tok,
                    "output_tokens": out_tok,
                    "estimated_cost_usd": est_cost,
                    "cache_hit": False,
                },
            )

            store.finalize_assistant_message(
                msg_id,
                workspace_id=sem_ctx.workspace_id,
                content=verified_env.answer_text,
                status="completed",
                intent=intent.primary_intent,
                applicable_revision=verified_env.applicable_revision,
                revision_warning=verified_env.revision_warning,
                verification_status=verified_env.verification_status,
                response_blocks=[b.model_dump(mode="json") for b in verified_env.blocks],
                citations=[c.model_dump(mode="json") for c in verified_env.citations],
                tool_summaries=[t.model_dump(mode="json") for t in verified_env.tool_summaries],
                actions=[a.model_dump(mode="json") for a in verified_env.actions],
                assumptions=verified_env.assumptions,
                unresolved=verified_env.unresolved_information,
                followups=verified_env.suggested_followups,
                provider_id=used_prov,
                model_id=used_mod,
                input_tokens=in_tok,
                output_tokens=out_tok,
                estimated_cost_usd=est_cost,
            )

            if not needs_clar and not sec_flags:
                cache.put(
                    workspace_id=sem_ctx.workspace_id,
                    tender_id=sem_ctx.tender_id,
                    tender_state_digest=state_digest,
                    revision_num=sem_ctx.current_revision_num,
                    scope_mode=sem_ctx.scope_mode,
                    question=cleaned_q,
                    page_context=sem_ctx.page_context,
                    provider_id=eff_prov,
                    model_id=eff_model,
                    privacy_scope=priv_scope,
                    envelope=verified_env,
                )

            _emit("message_completed", {"message_id": msg_id, "verification_status": verified_env.verification_status})
            cancel_reg.release(msg_id)
            return msg_id, verified_env

        except ProviderCancelledError as exc:
            _emit("cancelled", {"message_id": msg_id, "reason": str(exc)})
            store.finalize_assistant_message(
                msg_id,
                workspace_id=sem_ctx.workspace_id,
                content="Generation cancelled before completion. Partial results are marked incomplete.",
                status="cancelled",
                intent="cancelled",
                applicable_revision=sem_ctx.current_revision_num if sem_ctx.tender_id else None,
                revision_warning=None,
                verification_status="incomplete_cancelled",
                response_blocks=[],
                citations=[],
                tool_summaries=[],
                actions=[],
                assumptions=[],
                unresolved=["Response cancelled before verification completed."],
                followups=[],
                provider_id=preferred_provider or settings.ai_provider,
                model_id=preferred_model or settings.ai_model,
                input_tokens=0,
                output_tokens=0,
                estimated_cost_usd=0.0,
            )
            cancel_reg.release(msg_id)
            return msg_id, CopilotAnswerEnvelope(
                answer_text="Generation cancelled before completion. Partial results are marked incomplete.",
                verification_status="incomplete_cancelled",
                unresolved_information=["Response cancelled before verification completed."],
            )
        except Exception as exc:
            _emit("message_failed", {"message_id": msg_id, "error": str(exc)})
            store.finalize_assistant_message(
                msg_id,
                workspace_id=sem_ctx.workspace_id,
                content=f"AXIOM Copilot encountered an error: {type(exc).__name__}",
                status="failed",
                intent="error",
                applicable_revision=sem_ctx.current_revision_num if sem_ctx.tender_id else None,
                revision_warning=None,
                verification_status="failed",
                response_blocks=[],
                citations=[],
                tool_summaries=[],
                actions=[],
                assumptions=[],
                unresolved=[str(exc)],
                followups=[],
                provider_id=preferred_provider or settings.ai_provider,
                model_id=preferred_model or settings.ai_model,
                input_tokens=0,
                output_tokens=0,
                estimated_cost_usd=0.0,
            )
            cancel_reg.release(msg_id)
            raise
