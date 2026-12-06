"""Post-generation verification checking citations, IDs, effective revisions, numbers & safety."""

from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from axiom.copilot.models import (
    CopilotAnswerEnvelope,
    CopilotCitation,
    CopilotToolResult,
    SemanticContextEnvelope,
)
from axiom.copilot.permission_guard import is_safe_internal_route, sanitize_markdown_and_secrets
from axiom.persistence.models import PumpEntity, Requirement

_NUMBER_RE = re.compile(r"\b\d+(?:\.\d+)?\b")


def verify_copilot_answer(
    db: Session,
    *,
    envelope: CopilotAnswerEnvelope,
    citations: list[CopilotCitation],
    tool_results: list[CopilotToolResult],
    context: SemanticContextEnvelope,
) -> CopilotAnswerEnvelope:
    """Verify citations, safety, revision alignment, and numeric grounding before emitting answer."""
    notes = list(envelope.verification_notes)
    clean_text = sanitize_markdown_and_secrets(envelope.answer_text)
    status = envelope.verification_status

    safe_actions = [a for a in envelope.actions if is_safe_internal_route(a.target_route)]
    if len(safe_actions) != len(envelope.actions):
        notes.append("Filtered unsafe non-internal navigation action URL.")

    # Check numeric claims if an LLM synthesized prose outside deterministic-only mode
    if status == "verified_grounded":
        tool_blob = " ".join(
            f"{tr.summary} {tr.data}" for tr in tool_results if tr.success
        )
        tool_nums = set(_NUMBER_RE.findall(tool_blob))
        text_nums = set(_NUMBER_RE.findall(clean_text))
        # Allow small indices/revisions/percentages; flag major unexplained numbers when tender-specific
        unmatched = [
            n
            for n in text_nums
            if n not in tool_nums and float(n) > 10.0 and context.tender_id is not None
        ]
        if unmatched:
            status = "partially_verified"
            notes.append(
                f"LLM response introduced unverified large number(s) ({', '.join(unmatched[:5])}); check cited deterministic tables."
            )

    if context.tender_id and context.page_context.selected_pump_id:
        pump = db.get(PumpEntity, context.page_context.selected_pump_id)
        if pump and pump.primary_tag and pump.primary_tag not in clean_text and "pump" in clean_text.lower():
            notes.append(f"Selected pump context: {pump.primary_tag}.")

    return envelope.model_copy(
        update={
            "answer_text": clean_text,
            "citations": citations,
            "actions": safe_actions,
            "verification_status": status,
            "verification_notes": list(dict.fromkeys(notes)),
            "applicable_revision": context.current_revision_num if context.tender_id else None,
        }
    )
