"""Service layer connecting Copilot REST/SSE routes to conversation store, orchestrator & Gateway."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from axiom.copilot.context_builder import build_semantic_context
from axiom.copilot.conversation_store import CopilotConversationStore
from axiom.copilot.followup_generator import generate_contextual_suggestions
from axiom.copilot.models import CopilotAnswerEnvelope, CopilotScopeMode, PageContext
from axiom.copilot.orchestrator import CopilotOrchestrator
from axiom.copilot.permission_guard import resolve_authorized_workspace_and_tender
from axiom.copilot.streaming import format_sse_frame, get_copilot_cancel_registry
from axiom.core.config import Settings
from axiom.persistence.models import CopilotConversation, CopilotMessage
from axiom.providers.contracts import ALL_PROVIDER_IDS
from axiom.providers.gateway import load_routing_policy
from axiom.security.auth import AuthPrincipal


class CopilotService:
    """Thread-safe stateless facade over Copilot persistence, orchestration & Gateway config."""

    def __init__(self, settings: Settings, db: Session) -> None:
        self._settings = settings
        self._db = db
        self._store = CopilotConversationStore(db)
        self._orchestrator = CopilotOrchestrator()

    def create_conversation(
        self,
        *,
        principal: AuthPrincipal,
        workspace_id: str | None,
        tender_id: str | None,
        title: str | None = None,
        scope_mode: CopilotScopeMode | None = None,
        page_context: PageContext | None = None,
    ) -> CopilotConversation:
        ws_id, pack = resolve_authorized_workspace_and_tender(
            self._db,
            principal,
            workspace_id=workspace_id,
            tender_id=tender_id,
            min_role="viewer",
        )
        eff_scope: CopilotScopeMode = scope_mode or ("current_tender" if pack else "workspace_tenders")
        return self._store.create_conversation(
            workspace_id=ws_id,
            tender_pack_id=pack.id if pack else None,
            user_id=principal.user_id,
            title=title,
            scope_mode=eff_scope,
            context_snapshot=page_context.model_dump(mode="json") if page_context else {},
        )

    def list_conversations(
        self,
        *,
        principal: AuthPrincipal,
        workspace_id: str | None,
        tender_id: str | None = None,
    ) -> list[CopilotConversation]:
        ws_id, pack = resolve_authorized_workspace_and_tender(
            self._db,
            principal,
            workspace_id=workspace_id,
            tender_id=tender_id,
            min_role="viewer",
        )
        return self._store.list_conversations(
            workspace_id=ws_id,
            tender_pack_id=pack.id if pack else None,
        )

    def get_conversation_detail(
        self,
        *,
        principal: AuthPrincipal,
        conversation_id: str,
        workspace_id: str | None,
    ) -> tuple[CopilotConversation, list[CopilotMessage]]:
        ws_id, _ = resolve_authorized_workspace_and_tender(
            self._db, principal, workspace_id=workspace_id, tender_id=None, min_role="viewer"
        )
        conv = self._store.get_conversation(conversation_id, workspace_id=ws_id)
        msgs = self._store.list_messages(conversation_id)
        return conv, msgs

    def update_conversation(
        self,
        *,
        principal: AuthPrincipal,
        conversation_id: str,
        workspace_id: str | None,
        title: str | None = None,
        scope_mode: CopilotScopeMode | None = None,
    ) -> CopilotConversation:
        ws_id, _ = resolve_authorized_workspace_and_tender(
            self._db, principal, workspace_id=workspace_id, tender_id=None, min_role="viewer"
        )
        return self._store.update_conversation(
            conversation_id, workspace_id=ws_id, title=title, scope_mode=scope_mode
        )

    def delete_conversation(
        self,
        *,
        principal: AuthPrincipal,
        conversation_id: str,
        workspace_id: str | None,
    ) -> None:
        ws_id, _ = resolve_authorized_workspace_and_tender(
            self._db, principal, workspace_id=workspace_id, tender_id=None, min_role="viewer"
        )
        self._store.delete_conversation(conversation_id, workspace_id=ws_id)

    def post_message(
        self,
        *,
        principal: AuthPrincipal,
        conversation_id: str,
        question: str,
        page_context: PageContext,
        scope_mode: CopilotScopeMode | None = None,
        preferred_provider: str | None = None,
        preferred_model: str | None = None,
        external_data_authorized: bool = False,
    ) -> tuple[CopilotMessage, CopilotAnswerEnvelope]:
        msg_id, env = self._orchestrator.execute_turn(
            self._db,
            settings=self._settings,
            principal=principal,
            conversation_id=conversation_id,
            user_question=question,
            page_context=page_context,
            scope_mode=scope_mode,
            preferred_provider=preferred_provider,
            preferred_model=preferred_model,
            external_data_authorized=external_data_authorized,
        )
        ws_id, _ = resolve_authorized_workspace_and_tender(
            self._db,
            principal,
            workspace_id=page_context.workspace_id,
            tender_id=page_context.tender_id,
            min_role="viewer",
        )
        msg = self._store.get_message(msg_id, workspace_id=ws_id)
        return msg, env

    def cancel_message(
        self,
        *,
        principal: AuthPrincipal,
        message_id: str,
        workspace_id: str | None,
    ) -> CopilotMessage:
        ws_id, _ = resolve_authorized_workspace_and_tender(
            self._db, principal, workspace_id=workspace_id, tender_id=None, min_role="viewer"
        )
        msg = self._store.get_message(message_id, workspace_id=ws_id)
        get_copilot_cancel_registry().cancel(message_id)
        if msg.status in {"streaming", "pending"}:
            msg = self._store.finalize_assistant_message(
                message_id,
                workspace_id=ws_id,
                content=msg.content or "Generation cancelled by user.",
                status="cancelled",
                intent=msg.intent or "cancelled",
                applicable_revision=msg.applicable_revision,
                revision_warning=msg.revision_warning,
                verification_status="incomplete_cancelled",
                response_blocks=msg.response_blocks_json,
                citations=msg.citations_json,
                tool_summaries=msg.tool_summaries_json,
                actions=msg.actions_json,
                assumptions=msg.assumptions_json,
                unresolved=["Cancelled prior to completion."],
                followups=[],
                provider_id=msg.provider_id,
                model_id=msg.model_id,
                input_tokens=msg.input_tokens,
                output_tokens=msg.output_tokens,
                estimated_cost_usd=msg.estimated_cost_usd,
            )
            self._store.append_stream_event(
                message_id=message_id,
                conversation_id=msg.conversation_id,
                seq=999999,
                event_type="cancelled",
                payload={"message_id": message_id, "reason": "Cancelled via API endpoint."},
            )
        return msg

    def stream_message_events(
        self,
        *,
        principal: AuthPrincipal,
        message_id: str,
        workspace_id: str | None,
        after_seq: int = 0,
    ) -> Generator[str, None, None]:
        ws_id, _ = resolve_authorized_workspace_and_tender(
            self._db, principal, workspace_id=workspace_id, tender_id=None, min_role="viewer"
        )
        msg = self._store.get_message(message_id, workspace_id=ws_id)
        events = self._store.list_stream_events(msg.id, after_seq=after_seq)
        for ev in events:
            yield format_sse_frame(ev.event_type, ev.payload_json, event_id=ev.seq)

    def resolve_context(
        self,
        *,
        principal: AuthPrincipal,
        page_context: PageContext,
        scope_mode: CopilotScopeMode | None = None,
    ):
        env, _ = build_semantic_context(
            self._db,
            settings=self._settings,
            principal=principal,
            raw_context=page_context,
            scope_override=scope_mode,
        )
        return env

    def suggest(
        self,
        *,
        principal: AuthPrincipal,
        page_context: PageContext,
        scope_mode: CopilotScopeMode | None = None,
    ) -> list[str]:
        ctx = self.resolve_context(principal=principal, page_context=page_context, scope_mode=scope_mode)
        return generate_contextual_suggestions(self._db, context=ctx)

    def get_capabilities(self, *, principal: AuthPrincipal, workspace_id: str | None) -> dict[str, Any]:
        ws_id, _ = resolve_authorized_workspace_and_tender(
            self._db, principal, workspace_id=workspace_id, tender_id=None, min_role="viewer"
        )
        policy = load_routing_policy(self._settings, workspace_id=ws_id, db=self._db)
        specs = self._orchestrator.registry.list_specs()
        return {
            "workspace_id": ws_id,
            "ai_mode": policy.budget.ai_mode,
            "allow_cloud_processing": policy.budget.allow_cloud_processing,
            "allow_paid_models": policy.budget.allow_paid_models,
            "providers": list(ALL_PROVIDER_IDS),
            "tools_count": len(specs),
            "tools": [s.model_dump(mode="json") for s in specs],
        }

    def get_usage(
        self,
        *,
        principal: AuthPrincipal,
        workspace_id: str | None,
        tender_id: str | None = None,
    ) -> dict[str, Any]:
        ws_id, pack = resolve_authorized_workspace_and_tender(
            self._db, principal, workspace_id=workspace_id, tender_id=tender_id, min_role="viewer"
        )
        stmt = select(CopilotMessage).where(
            CopilotMessage.workspace_id == ws_id,
            CopilotMessage.role == "assistant",
        )
        if pack:
            stmt = stmt.where(CopilotMessage.tender_pack_id == pack.id)
        rows = list(self._db.scalars(stmt).all())
        total_in = sum(int(r.input_tokens or 0) for r in rows)
        total_out = sum(int(r.output_tokens or 0) for r in rows)
        total_cost = sum(float(r.estimated_cost_usd or 0.0) for r in rows)
        return {
            "workspace_id": ws_id,
            "tender_id": pack.id if pack else None,
            "assistant_messages": len(rows),
            "input_tokens": total_in,
            "output_tokens": total_out,
            "total_tokens": total_in + total_out,
            "estimated_cost_usd": round(total_cost, 6),
        }

    def get_message_diagnostics(
        self,
        *,
        principal: AuthPrincipal,
        message_id: str,
        workspace_id: str | None = None,
    ) -> dict[str, Any]:
        from axiom.copilot.models import CopilotTurnDiagnostics

        ws_id, _ = resolve_authorized_workspace_and_tender(
            self._db, principal, workspace_id=workspace_id, tender_id=None, min_role="viewer"
        )
        msg = self._store.get_message(message_id, workspace_id=ws_id)
        diag_raw = dict(msg.diagnostics_json or {})
        diag_raw.setdefault("message_id", msg.id)
        diag_raw.setdefault("conversation_id", msg.conversation_id)
        return {
            "workspace_id": ws_id,
            "conversation_id": msg.conversation_id,
            "message_id": msg.id,
            "diagnostics": CopilotTurnDiagnostics.model_validate(diag_raw),
        }

    def get_conversation_diagnostics(
        self,
        *,
        principal: AuthPrincipal,
        conversation_id: str,
        workspace_id: str | None = None,
    ) -> dict[str, Any]:
        from axiom.copilot.models import CopilotTurnDiagnostics

        ws_id, _ = resolve_authorized_workspace_and_tender(
            self._db, principal, workspace_id=workspace_id, tender_id=None, min_role="viewer"
        )
        conv = self._store.get_conversation(conversation_id, workspace_id=ws_id)
        msgs = [
            m
            for m in self._store.list_messages(conversation_id)
            if m.role == "assistant" and m.status == "completed"
        ]
        items: list[CopilotTurnDiagnostics] = []
        for m in msgs:
            raw = dict(m.diagnostics_json or {})
            raw.setdefault("message_id", m.id)
            raw.setdefault("conversation_id", conversation_id)
            items.append(CopilotTurnDiagnostics.model_validate(raw))
        return {
            "workspace_id": ws_id,
            "conversation_id": conversation_id,
            "focus_state": dict(conv.focus_state_json or {}),
            "items": items,
        }
