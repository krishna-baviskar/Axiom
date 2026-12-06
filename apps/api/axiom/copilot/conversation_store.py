"""Persistent SQLAlchemy conversation, message, and stream-event repository for AXIOM Copilot."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from axiom.core.errors import NotFoundError
from axiom.persistence.models import CopilotConversation, CopilotMessage, CopilotStreamEvent


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class CopilotConversationStore:
    """Manages workspace- and tender-scoped Copilot sessions safely."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def create_conversation(
        self,
        *,
        workspace_id: str,
        tender_pack_id: str | None = None,
        user_id: str | None = None,
        title: str | None = None,
        scope_mode: str = "current_tender",
        revision_id: int | None = None,
        context_snapshot: dict[str, Any] | None = None,
    ) -> CopilotConversation:
        row = CopilotConversation(
            workspace_id=workspace_id,
            tender_pack_id=tender_pack_id,
            user_id=user_id,
            title=(title or "New Copilot Session").strip()[:200] or "New Copilot Session",
            scope_mode=scope_mode,
            revision_id=revision_id,
            context_snapshot_json=dict(context_snapshot or {}),
        )
        self._db.add(row)
        self._db.commit()
        self._db.refresh(row)
        return row

    def list_conversations(
        self,
        *,
        workspace_id: str,
        tender_pack_id: str | None = None,
        limit: int = 40,
    ) -> list[CopilotConversation]:
        stmt = select(CopilotConversation).where(CopilotConversation.workspace_id == workspace_id)
        if tender_pack_id:
            stmt = stmt.where(CopilotConversation.tender_pack_id == tender_pack_id)
        return list(
            self._db.scalars(stmt.order_by(desc(CopilotConversation.updated_at)).limit(limit)).all()
        )

    def get_conversation(self, conversation_id: str, *, workspace_id: str) -> CopilotConversation:
        row = self._db.scalar(
            select(CopilotConversation).where(
                CopilotConversation.id == conversation_id,
                CopilotConversation.workspace_id == workspace_id,
            )
        )
        if row is None:
            raise NotFoundError(f"Copilot conversation {conversation_id} not found in workspace.")
        return row

    def update_conversation(
        self,
        conversation_id: str,
        *,
        workspace_id: str,
        title: str | None = None,
        tender_pack_id: str | None = None,
        scope_mode: str | None = None,
        revision_id: int | None = None,
        summary_text: str | None = None,
        context_snapshot: dict[str, Any] | None = None,
        focus_state: dict[str, Any] | None = None,
    ) -> CopilotConversation:
        row = self.get_conversation(conversation_id, workspace_id=workspace_id)
        if title is not None and title.strip():
            row.title = title.strip()[:200]
        if tender_pack_id is not None:
            row.tender_pack_id = tender_pack_id
        if scope_mode is not None:
            row.scope_mode = scope_mode
        if revision_id is not None:
            row.revision_id = revision_id
        if summary_text is not None:
            row.summary_text = summary_text
        if context_snapshot is not None:
            row.context_snapshot_json = dict(context_snapshot)
        if focus_state is not None:
            row.focus_state_json = dict(focus_state)
        row.updated_at = _utcnow()
        self._db.commit()
        self._db.refresh(row)
        return row

    def delete_conversation(self, conversation_id: str, *, workspace_id: str) -> None:
        row = self.get_conversation(conversation_id, workspace_id=workspace_id)
        self._db.delete(row)
        self._db.commit()

    def list_messages(self, conversation_id: str, *, limit: int = 100) -> list[CopilotMessage]:
        return list(
            self._db.scalars(
                select(CopilotMessage)
                .where(CopilotMessage.conversation_id == conversation_id)
                .order_by(CopilotMessage.created_at.asc())
                .limit(limit)
            ).all()
        )

    def get_message(self, message_id: str, *, workspace_id: str) -> CopilotMessage:
        row = self._db.scalar(
            select(CopilotMessage).where(
                CopilotMessage.id == message_id,
                CopilotMessage.workspace_id == workspace_id,
            )
        )
        if row is None:
            raise NotFoundError(f"Copilot message {message_id} not found.")
        return row

    def add_message(
        self,
        *,
        conversation_id: str,
        workspace_id: str,
        tender_pack_id: str | None,
        role: str,
        content: str,
        status: str = "completed",
        intent: str | None = None,
        scope_mode: str = "current_tender",
        applicable_revision: int | None = None,
        revision_warning: str | None = None,
        verification_status: str = "verified_deterministic",
        context_json: dict[str, Any] | None = None,
    ) -> CopilotMessage:
        msg = CopilotMessage(
            conversation_id=conversation_id,
            workspace_id=workspace_id,
            tender_pack_id=tender_pack_id,
            role=role,
            content=content,
            status=status,
            intent=intent,
            scope_mode=scope_mode,
            applicable_revision=applicable_revision,
            revision_warning=revision_warning,
            verification_status=verification_status,
            context_json=dict(context_json or {}),
            completed_at=_utcnow() if status == "completed" else None,
        )
        self._db.add(msg)
        conv = self.get_conversation(conversation_id, workspace_id=workspace_id)
        conv.updated_at = _utcnow()
        if role == "user" and conv.title == "New Copilot Session" and content.strip():
            conv.title = " ".join(content.split())[:72]
        self._db.commit()
        self._db.refresh(msg)
        return msg

    def finalize_assistant_message(
        self,
        message_id: str,
        *,
        workspace_id: str,
        content: str,
        status: str,
        intent: str | None,
        applicable_revision: int | None,
        revision_warning: str | None,
        verification_status: str,
        response_blocks: list[dict[str, Any]],
        citations: list[dict[str, Any]],
        tool_summaries: list[dict[str, Any]],
        actions: list[dict[str, Any]],
        assumptions: list[str],
        unresolved: list[str],
        followups: list[str],
        provider_id: str | None,
        model_id: str | None,
        input_tokens: int | None,
        output_tokens: int | None,
        estimated_cost_usd: float | None,
        diagnostics: dict[str, Any] | None = None,
    ) -> CopilotMessage:
        msg = self.get_message(message_id, workspace_id=workspace_id)
        msg.content = content
        msg.status = status
        msg.intent = intent
        msg.applicable_revision = applicable_revision
        msg.revision_warning = revision_warning
        msg.verification_status = verification_status
        msg.response_blocks_json = list(response_blocks)
        msg.citations_json = list(citations)
        msg.tool_summaries_json = list(tool_summaries)
        msg.actions_json = list(actions)
        msg.assumptions_json = list(assumptions)
        msg.unresolved_json = list(unresolved)
        msg.followups_json = list(followups)
        msg.provider_id = provider_id
        msg.model_id = model_id
        msg.input_tokens = input_tokens
        msg.output_tokens = output_tokens
        msg.estimated_cost_usd = estimated_cost_usd
        if diagnostics is not None:
            msg.diagnostics_json = dict(diagnostics)
        msg.completed_at = _utcnow()
        self._db.commit()
        self._db.refresh(msg)
        return msg

    def append_stream_event(
        self,
        *,
        message_id: str,
        conversation_id: str,
        seq: int,
        event_type: str,
        payload: dict[str, Any],
    ) -> CopilotStreamEvent:
        ev = CopilotStreamEvent(
            message_id=message_id,
            conversation_id=conversation_id,
            seq=seq,
            event_type=event_type,
            payload_json=dict(payload),
        )
        self._db.add(ev)
        self._db.commit()
        self._db.refresh(ev)
        return ev

    def list_stream_events(self, message_id: str, *, after_seq: int = 0) -> list[CopilotStreamEvent]:
        return list(
            self._db.scalars(
                select(CopilotStreamEvent)
                .where(
                    CopilotStreamEvent.message_id == message_id,
                    CopilotStreamEvent.seq > after_seq,
                )
                .order_by(CopilotStreamEvent.seq.asc())
            ).all()
        )
