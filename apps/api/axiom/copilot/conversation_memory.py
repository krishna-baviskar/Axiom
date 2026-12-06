"""Token-budgeted Copilot conversation memory with strict tender-boundary & revision warnings."""

from __future__ import annotations

from dataclasses import dataclass, field

from axiom.copilot.context_compression import compress_older_messages
from axiom.persistence.models import CopilotConversation, CopilotMessage


@dataclass(slots=True)
class PreparedMemoryContext:
    summary_text: str | None = None
    recent_messages: list[dict[str, str]] = field(default_factory=list)
    scope_change_warning: str | None = None
    revision_warning: str | None = None


def prepare_conversation_memory(
    *,
    conversation: CopilotConversation,
    messages: list[CopilotMessage],
    current_tender_id: str | None,
    current_revision_num: int,
    max_history_messages: int = 16,
    token_budget: int = 6000,
) -> PreparedMemoryContext:
    """Assemble strictly bounded conversation context without leaking prior tender facts or stale revisions."""
    scope_warning: str | None = None
    if conversation.tender_pack_id and current_tender_id and conversation.tender_pack_id != current_tender_id:
        scope_warning = (
            f"Tender scope switched from {conversation.tender_pack_id[:8]} to {current_tender_id[:8]}; "
            "prior tender facts are isolated and will not be reused as evidence for the active tender."
        )
        return PreparedMemoryContext(
            summary_text=None,
            recent_messages=[],
            scope_change_warning=scope_warning,
        )

    # Filter out cancelled/failed placeholder drafts and isolate strictly to active tender messages
    scoped_msgs = [
        {"role": m.role, "content": m.content}
        for m in messages[-max_history_messages:]
        if m.status == "completed"
        and m.content.strip()
        and (current_tender_id is None or m.tender_pack_id in {None, current_tender_id})
    ]

    revision_warning: str | None = None
    if current_tender_id and current_revision_num > 0:
        stale_msgs = [
            m
            for m in messages
            if m.role == "assistant"
            and m.status == "completed"
            and m.tender_pack_id == current_tender_id
            and m.applicable_revision is not None
            and m.applicable_revision < current_revision_num
        ]
        if stale_msgs:
            prev_rev = stale_msgs[-1].applicable_revision
            revision_warning = (
                f"Earlier answers in this session referenced Rev #{prev_rev}; "
                f"the active tender is now at effective Rev #{current_revision_num}."
            )

    summary, verbatim = compress_older_messages(
        scoped_msgs,
        existing_summary=conversation.summary_text,
        recent_verbatim_count=min(6, max_history_messages),
        max_total_tokens=token_budget,
    )
    return PreparedMemoryContext(
        summary_text=summary,
        recent_messages=verbatim,
        scope_change_warning=scope_warning,
        revision_warning=revision_warning,
    )
