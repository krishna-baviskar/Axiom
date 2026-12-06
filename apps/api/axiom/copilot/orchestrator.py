"""Bounded agentic Copilot orchestrator driving context -> intent -> tools -> verification -> SSE stream."""

from __future__ import annotations

import threading
import time
from collections.abc import Generator
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from axiom.copilot.action_policy import sanitize_ui_actions
from axiom.copilot.answer_composer import (
    compose_copilot_answer,
    select_additional_tools_via_gateway,
)
from axiom.copilot.answer_verifier import (
    build_verified_answer_plan,
    verify_copilot_answer,
)
from axiom.copilot.cache import CopilotAnswerCache, compute_tender_state_digest
from axiom.copilot.citation_resolver import resolve_and_filter_citations
from axiom.copilot.context_builder import build_semantic_context
from axiom.copilot.conversation_memory import (
    compute_updated_focus_state,
    prepare_conversation_memory,
)
from axiom.copilot.conversation_store import CopilotConversationStore
from axiom.copilot.followup_generator import generate_contextual_suggestions
from axiom.copilot.intent_router import classify_question_intent
from axiom.copilot.models import (
    CopilotAnswerEnvelope,
    CopilotCitation,
    CopilotScopeMode,
    CopilotToolCallPlan,
    CopilotToolExecutionSummary,
    CopilotToolResult,
    CopilotTurnDiagnostics,
    CopilotUIAction,
    PageContext,
)
from axiom.copilot.permission_guard import sanitize_user_question
from axiom.copilot.query_planner import build_deterministic_tool_plan
from axiom.copilot.streaming import format_sse_frame, get_copilot_cancel_registry
from axiom.copilot.structured_query import query_authorized_tenders
from axiom.copilot.sufficiency import evaluate_information_sufficiency
from axiom.copilot.tool_executor import CopilotToolExecutor
from axiom.copilot.tool_registry import CopilotToolRegistry, CopilotToolRuntime
from axiom.copilot.tools import build_default_tool_registry
from axiom.core.config import Settings
from axiom.hypercore.cache_keys import hash_canonical_json
from axiom.persistence.models import Document, Requirement, TenderPack, ValidationFinding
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

    def _tender_state_digest(
        self,
        db: Session,
        *,
        workspace_id: str,
        tender_id: str | None,
        revision_num: int,
        updated_at: Any,
    ) -> str:
        if not tender_id:
            ws_rows = list(
                db.execute(
                    select(TenderPack.id, TenderPack.status, TenderPack.updated_at).where(
                        TenderPack.workspace_id == workspace_id
                    )
                ).all()
            )
            return hash_canonical_json(
                {
                    "workspace_id": workspace_id,
                    "tenders": sorted(
                        [r[0], r[1], r[2].isoformat() if r[2] else ""]
                        for r in ws_rows
                    ),
                }
            )[:20]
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
            turn_t0 = time.perf_counter()
            intent = classify_question_intent(
                cleaned_q,
                page_type=sem_ctx.page_context.page_type,
                context=sem_ctx,
                focus_state=memory.focus_state,
                scope_mode=scope_mode,
                db=db,
            )
            _emit("warning", {"message": intent.operation_summary, "kind": "operation_status"})
            _emit(
                "retrieval_progress",
                {
                    "stage": "question_understanding",
                    "intent": intent.primary_intent,
                    "resolved_references": intent.structured.resolved_references if intent.structured else {},
                },
            )

            # Revision- and privacy-aware cache lookup (including coreference/focus signature when applicable)
            tender_row = None
            if sem_ctx.tender_id:
                tender_row = db.get(TenderPack, sem_ctx.tender_id)
            state_digest = self._tender_state_digest(
                db,
                workspace_id=sem_ctx.workspace_id,
                tender_id=sem_ctx.tender_id,
                revision_num=sem_ctx.current_revision_num,
                updated_at=tender_row.updated_at if tender_row else None,
            )
            has_coref = bool(intent.structured and intent.structured.resolved_references)
            if has_coref or memory.focus_state.last_pump_id:
                state_digest = hash_canonical_json(
                    {"base": state_digest, "focus": memory.focus_state.model_dump(mode="json")}
                )
            eff_prov = canonicalize_provider_id(preferred_provider) or settings.ai_provider
            eff_model = preferred_model or settings.ai_model
            priv_scope = (
                f"{'external_authorized' if (external_data_authorized or sem_ctx.cloud_processing_allowed) else 'local_strict'}"
                f":{sem_ctx.privacy_mode}"
            )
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
                blocked_or_degraded = any(
                    b.title in {"External AI Model Blocked by Privacy Mode", "AI Provider Fallback to Deterministic Engine"}
                    for b in final_env.blocks
                )
                cached_prov = "rules_only" if blocked_or_degraded else eff_prov
                cached_mod = "deterministic" if blocked_or_degraded else eff_model
                cached_diag = CopilotTurnDiagnostics(
                    message_id=msg_id,
                    conversation_id=conversation_id,
                    detected_intent=intent.structured.model_dump(mode="json") if intent.structured else {"intent": intent.primary_intent},
                    model_route={"provider_id": cached_prov, "model_id": cached_mod, "cache_hit": True},
                    verification_outcome={"status": final_env.verification_status, "notes": final_env.verification_notes},
                    focus_state_after=memory.focus_state.model_dump(mode="json"),
                    total_latency_ms=round((time.perf_counter() - turn_t0) * 1000.0, 2),
                )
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
                    provider_id=cached_prov,
                    model_id=cached_mod,
                    input_tokens=0,
                    output_tokens=0,
                    estimated_cost_usd=0.0,
                    diagnostics=cached_diag.model_dump(mode="json"),
                )
                _emit("message_completed", {"message_id": msg_id, "verification_status": final_env.verification_status, "cache_hit": True})
                cancel_reg.release(msg_id)
                return msg_id, final_env

            # Auto-resolve single/named workspace tender for tender-domain questions asked on workspace pages
            auto_tender_id: str | None = None
            _tender_domain_intents = {
                "exact_factual",
                "technical_comparison",
                "engineering_calculation",
                "amendment_investigation",
                "commercial_condition",
                "eligibility_evaluation",
                "missing_information_investigation",
                "source_evidence_request",
                "document_question",
                "export_request",
                "pump_quantity",
                "extremum_ranking",
                "pump_compare",
                "counterfactual",
                "mandatory_documents",
                "zero_loss_gaps",
                "revisions_diff",
                "value_explanation",
                "provenance_trace",
                "important_conditions",
                "commercial_compliance",
                "engineering_check",
                "pump_query",
                "entity_profile",
                "graph_explore",
                "dashboard_or_performance",
                "general_search",
            }
            if sem_ctx.tender_id is None and intent.primary_intent in _tender_domain_intents:
                ws_tenders = query_authorized_tenders(db, workspace_id=sem_ctx.workspace_id, limit=10)
                q_low = cleaned_q.lower()
                named_matches = [
                    t["tender_id"]
                    for t in ws_tenders
                    if (t.get("title") and str(t["title"]).lower() in q_low)
                    or (t.get("tender_reference") and str(t["tender_reference"]).lower() in q_low)
                ]
                if len(named_matches) == 1:
                    auto_tender_id = named_matches[0]
                elif len(ws_tenders) == 1:
                    auto_tender_id = ws_tenders[0]["tender_id"]

            # Execute decomposed deterministic tool plan + bounded AI tool selection + sufficiency loop
            plans, needs_clar = build_deterministic_tool_plan(
                question=cleaned_q,
                intent=intent,
                context=sem_ctx,
                max_tools=settings.copilot_max_tool_calls,
                resolved_single_tender_id=auto_tender_id,
                focus_state=memory.focus_state,
                scope_mode=scope_mode,
            )
            effective_tid = sem_ctx.tender_id or auto_tender_id
            runtime = CopilotToolRuntime(
                db=db,
                settings=settings,
                principal=principal,
                workspace_id=sem_ctx.workspace_id,
                tender_id=effective_tid,
                context=sem_ctx,
            )
            gw = gateway_override or AIGateway(settings, workspace_id=sem_ctx.workspace_id, db=db)

            if not needs_clar and effective_tid:
                extra_ai_steps = select_additional_tools_via_gateway(
                    question=cleaned_q,
                    intent=intent,
                    context=sem_ctx,
                    tool_specs=self.registry.list_specs(),
                    planned_tool_names={p.tool_name for p in plans},
                    settings=settings,
                    gateway=gw,
                    preferred_provider=preferred_provider,
                    preferred_model=preferred_model,
                    external_data_authorized=external_data_authorized,
                )
                for ex in extra_ai_steps:
                    if len(plans) < max(8, settings.copilot_max_tool_calls):
                        plans.append(
                            CopilotToolCallPlan(
                                tool_name=ex.tool_name,
                                arguments=ex.arguments,
                                rationale=ex.description,
                            )
                        )

            tool_results: list[CopilotToolResult] = []
            tool_summaries: list[CopilotToolExecutionSummary] = []
            raw_citations: list[CopilotCitation] = []
            raw_actions: list[CopilotUIAction] = []
            executed_step_records: list[dict[str, Any]] = []
            sufficiency_history: list[dict[str, Any]] = []

            if not needs_clar:
                for step in plans:
                    if cancel_ev.is_set():
                        raise ProviderCancelledError("Copilot request cancelled by user.")
                    _emit("tool_started", {"tool_name": step.tool_name, "rationale": step.rationale})
                    res, sum_row = self._executor.execute_plan_step(runtime=runtime, step=step, cancel_event=cancel_ev)
                    tool_results.append(res)
                    tool_summaries.append(sum_row)
                    raw_citations.extend(res.citations)
                    raw_actions.extend(res.actions)
                    executed_step_records.append(
                        {"tool_name": step.tool_name, "arguments": step.arguments, "rationale": step.rationale}
                    )
                    _emit("tool_completed", sum_row.model_dump(mode="json"))

                # Bounded Sufficiency Check Loop (max 2 follow-up passes -> max 3 iterations total)
                for suff_iter in (1, 2):
                    if cancel_ev.is_set():
                        raise ProviderCancelledError("Copilot request cancelled during sufficiency check.")
                    suff_res = evaluate_information_sufficiency(
                        db,
                        question=cleaned_q,
                        intent=intent,
                        context=sem_ctx if effective_tid == sem_ctx.tender_id else sem_ctx.model_copy(update={"tender_id": effective_tid}),
                        focus_state=memory.focus_state,
                        tool_results=tool_results,
                        iteration=suff_iter,
                        max_iterations=3,
                    )
                    sufficiency_history.append(suff_res.model_dump(mode="json"))
                    _emit("retrieval_progress", {"stage": "sufficiency_check", "iteration": suff_iter, "is_sufficient": suff_res.is_sufficient, "notes": suff_res.notes})
                    if suff_res.is_sufficient or not suff_res.follow_up_steps:
                        break
                    for fstep in suff_res.follow_up_steps:
                        if cancel_ev.is_set():
                            raise ProviderCancelledError("Copilot request cancelled during follow-up retrieval.")
                        plan_step = CopilotToolCallPlan(
                            tool_name=fstep.tool_name,
                            arguments=fstep.arguments,
                            rationale=fstep.description or fstep.purpose,
                        )
                        _emit("tool_started", {"tool_name": plan_step.tool_name, "rationale": plan_step.rationale})
                        res, sum_row = self._executor.execute_plan_step(runtime=runtime, step=plan_step, cancel_event=cancel_ev)
                        tool_results.append(res)
                        tool_summaries.append(sum_row)
                        raw_citations.extend(res.citations)
                        raw_actions.extend(res.actions)
                        executed_step_records.append(
                            {"tool_name": plan_step.tool_name, "arguments": plan_step.arguments, "rationale": plan_step.rationale, "sufficiency_pass": suff_iter}
                        )
                        _emit("tool_completed", sum_row.model_dump(mode="json"))

            if intent.primary_intent == "provenance_trace" and memory.focus_state.last_cited_sources:
                prior_cits: list[CopilotCitation] = []
                for raw_c in memory.focus_state.last_cited_sources:
                    try:
                        c_obj = CopilotCitation.model_validate(raw_c)
                        prior_cits.append(c_obj)
                        raw_citations.append(c_obj)
                    except Exception:
                        pass
                if prior_cits:
                    prior_res = CopilotToolResult(
                        tool_name="prior_turn_citations",
                        family="evidence",
                        summary=f"Recovered {len(prior_cits)} source citation(s) from the previous answer.",
                        data={"citations": [c.model_dump(mode="json") for c in prior_cits]},
                        citations=prior_cits,
                        fact_kind="effective_requirement",
                        record_count=len(prior_cits),
                    )
                    tool_results.append(prior_res)
                    tool_summaries.append(
                        CopilotToolExecutionSummary(
                            tool_name="prior_turn_citations",
                            family="evidence",
                            status="completed",
                            summary=prior_res.summary,
                            record_count=len(prior_cits),
                        )
                    )

            verified_cits = resolve_and_filter_citations(
                db,
                tender_id=effective_tid,
                workspace_id=sem_ctx.workspace_id,
                raw_citations=raw_citations,
            )
            for cit in verified_cits:
                _emit("evidence_found", cit.model_dump(mode="json"))

            eff_compose_ctx = (
                sem_ctx
                if effective_tid == sem_ctx.tender_id
                else sem_ctx.model_copy(update={"tender_id": effective_tid, "scope_mode": "current_tender"})
            )
            answer_plan = build_verified_answer_plan(
                intent=intent,
                context=eff_compose_ctx,
                tool_results=tool_results,
            )
            composed, gen_res = compose_copilot_answer(
                question=cleaned_q,
                intent=intent,
                context=eff_compose_ctx,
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
                answer_plan=answer_plan,
            )

            rev_warn = memory.revision_warning or memory.scope_change_warning
            is_greeting_turn = bool(intent.structured and intent.structured.user_objective == "greeting")
            followups = [] if is_greeting_turn else generate_contextual_suggestions(
                db, context=sem_ctx, exclude_question=cleaned_q
            )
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
                context=eff_compose_ctx,
                answer_plan=answer_plan,
                intent=intent,
            )
            _emit(
                "verification_completed",
                {
                    "verification_status": verified_env.verification_status,
                    "notes": verified_env.verification_notes,
                },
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

            llm_succeeded = bool(
                gen_res is not None
                and gen_res.validation_status in {"valid", "repaired_valid", "unstructured"}
                and gen_res.content.strip()
            )
            used_prov = gen_res.provider if (llm_succeeded and gen_res) else "rules_only"
            used_mod = gen_res.model if (llm_succeeded and gen_res) else "deterministic"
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

            new_focus = compute_updated_focus_state(
                previous=memory.focus_state,
                context=eff_compose_ctx,
                intent_name=intent.primary_intent,
                requested_parameters=list(intent.structured.requested_parameters) if intent.structured else [],
                tool_results=tool_results,
                citations=verified_cits,
                resolved_coref={
                    "target_pump_id": intent.structured.current_context_used.get("selected_pump_id") if intent.structured else None,
                    "target_requirement_id": intent.structured.current_context_used.get("selected_requirement_id") if intent.structured else None,
                    "target_document_id": intent.structured.current_context_used.get("selected_document_id") if intent.structured else None,
                    "target_finding_id": intent.structured.current_context_used.get("selected_finding_id") if intent.structured else None,
                },
            )
            store.update_conversation(
                conversation_id,
                workspace_id=sem_ctx.workspace_id,
                focus_state=new_focus.model_dump(mode="json"),
            )

            ret_queries = [
                str(s["arguments"].get("query") or "")
                for s in executed_step_records
                if s.get("tool_name") in {"search_document_content", "search_original_clause"}
            ]
            ret_hits_preview: list[dict[str, Any]] = []
            ret_hits_cnt = 0
            for tr in tool_results:
                if tr.tool_name in {"search_document_content", "search_original_clause"}:
                    hits_l = (tr.data or {}).get("hits") or []
                    ret_hits_cnt += len(hits_l)
                    for hl in hits_l[:6]:
                        ret_hits_preview.append(
                            {
                                "file": hl.get("original_filename"),
                                "page": hl.get("page_number"),
                                "status": hl.get("effective_status"),
                                "score": hl.get("score"),
                                "excerpt": str(hl.get("excerpt") or "")[:140],
                            }
                        )

            diag = CopilotTurnDiagnostics(
                message_id=msg_id,
                conversation_id=conversation_id,
                detected_intent=intent.structured.model_dump(mode="json") if intent.structured else {"intent": intent.primary_intent},
                subqueries=executed_step_records,
                tools_executed=[t.model_dump(mode="json") for t in verified_env.tool_summaries],
                retrieval_queries=[q for q in ret_queries if q],
                retrieval_hits_count=ret_hits_cnt,
                retrieval_hits_preview=ret_hits_preview,
                sufficiency_checks=sufficiency_history,
                answer_plan=answer_plan.model_dump(mode="json"),
                verification_outcome={
                    "status": verified_env.verification_status,
                    "notes": verified_env.verification_notes,
                    "citations_count": len(verified_env.citations),
                },
                model_route={
                    "provider_id": used_prov,
                    "model_id": used_mod,
                    "input_tokens": in_tok,
                    "output_tokens": out_tok,
                    "estimated_cost_usd": est_cost,
                    "cache_hit": False,
                },
                focus_state_after=new_focus.model_dump(mode="json"),
                total_latency_ms=round((time.perf_counter() - turn_t0) * 1000.0, 2),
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
                diagnostics=diag.model_dump(mode="json"),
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
