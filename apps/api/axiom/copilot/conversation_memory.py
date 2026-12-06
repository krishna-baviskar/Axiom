"""Token-budgeted Copilot conversation memory, structured focus state & coreference resolution."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from axiom.copilot.context_compression import compress_older_messages
from axiom.copilot.models import (
    ConversationFocusState,
    CopilotCitation,
    CopilotToolResult,
    PageContext,
    SemanticContextEnvelope,
)
from axiom.persistence.models import CopilotConversation, CopilotMessage, Document, PumpEntity, Requirement

_PRONOUN_SINGLE_PUMP_RE = re.compile(
    r"\b(?:it|its|it's|this\s+(?:pump|unit|tag|equipment)|that\s+(?:pump|unit|one)|this\s+one|same\s+pump)\b",
    re.IGNORECASE,
)
_PRONOUN_PAIR_RE = re.compile(
    r"\b(?:these\s+two|both(?:\s+of\s+them|\s+pumps)?|compare\s+them|those\s+(?:two|pumps))\b",
    re.IGNORECASE,
)
_PRONOUN_VALUE_RE = re.compile(
    r"\b(?:why\s+this\s+value|this\s+value|that\s+value|original\s+value|previous\s+value|what\s+was\s+it\s+before|why\s+(?:was|is)\s+(?:it|this|that)\s+(?:changed|updated|different))\b",
    re.IGNORECASE,
)
_PRONOUN_SOURCE_RE = re.compile(
    r"\b(?:where\s+did\s+you\s+get\s+(?:this|that|it)?(?:\s+\w+)?|where\s+is\s+(?:this|that|it)\s+(?:mentioned|stated|from|written)|which\s+(?:page|clause|document|sheet|cell)\s+(?:is|was)\s+(?:this|that)|show\s+(?:the\s+)?source|prove\s+(?:it|that)|citation\s+for\s+(?:this|that))\b",
    re.IGNORECASE,
)
_PRONOUN_GENERIC_THIS_RE = re.compile(
    r"\b(?:tell\s+(?:me\s+)?everything\s+about\s+(?:this|that)|explain\s+(?:this|that)|what\s+about\s+(?:this|it)|about\s+this)\b",
    re.IGNORECASE,
)
_PRONOUN_DOC_RE = re.compile(
    r"\b(?:this\s+(?:document|doc|file|pdf|sheet|spec)|that\s+(?:document|file|pdf|spec)|same\s+document)\b",
    re.IGNORECASE,
)


@dataclass(slots=True)
class PreparedMemoryContext:
    summary_text: str | None = None
    recent_messages: list[dict[str, str]] = field(default_factory=list)
    scope_change_warning: str | None = None
    revision_warning: str | None = None
    focus_state: ConversationFocusState = field(default_factory=ConversationFocusState)


def _load_focus_state(
    *,
    conversation: CopilotConversation,
    messages: list[CopilotMessage],
    current_tender_id: str | None,
) -> ConversationFocusState:
    raw = dict(conversation.focus_state_json or {})
    state = ConversationFocusState()
    if raw:
        try:
            state = ConversationFocusState.model_validate(raw)
        except Exception:
            state = ConversationFocusState()

    # Strictly clear entity state if tender switched
    if current_tender_id and state.last_tender_id and state.last_tender_id != current_tender_id:
        return ConversationFocusState(last_tender_id=current_tender_id)

    if current_tender_id and not state.last_tender_id:
        state.last_tender_id = current_tender_id

    # Backfill from most recent completed assistant message if focus_state_json was empty
    if state.turn_count == 0 and messages:
        for m in reversed(messages):
            if m.status != "completed" or m.role != "assistant":
                continue
            if current_tender_id and m.tender_pack_id and m.tender_pack_id != current_tender_id:
                continue
            cites = list(m.citations_json or [])
            if cites and not state.last_cited_sources:
                state.last_cited_sources = cites[:5]
                for c in cites:
                    if not state.last_document_id and c.get("document_id"):
                        state.last_document_id = str(c["document_id"])
                        state.last_document_name = str(c.get("original_filename") or "") or None
                    if not state.last_pump_id and c.get("entity_id"):
                        state.last_pump_id = str(c["entity_id"])
                    if not state.last_requirement_id and c.get("requirement_id"):
                        state.last_requirement_id = str(c["requirement_id"])
            ctx_snap = dict(m.context_json or {})
            if not state.last_pump_id and ctx_snap.get("selected_pump_id"):
                state.last_pump_id = str(ctx_snap["selected_pump_id"])
            if not state.last_requirement_id and ctx_snap.get("selected_requirement_id"):
                state.last_requirement_id = str(ctx_snap["selected_requirement_id"])
            if m.intent and not state.last_intent:
                state.last_intent = m.intent
            state.turn_count = sum(1 for item in messages if item.role == "user" and item.status == "completed")
            break
    return state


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
            focus_state=ConversationFocusState(last_tender_id=current_tender_id),
        )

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
    focus_state = _load_focus_state(
        conversation=conversation,
        messages=messages,
        current_tender_id=current_tender_id,
    )
    return PreparedMemoryContext(
        summary_text=summary,
        recent_messages=verbatim,
        scope_change_warning=scope_warning,
        revision_warning=revision_warning,
        focus_state=focus_state,
    )


def resolve_coreferences(
    db: Session,
    *,
    question: str,
    context: SemanticContextEnvelope,
    focus_state: ConversationFocusState,
    explicit_entities: list[str] | None = None,
) -> dict[str, Any]:
    """Resolve pronouns and demonstratives against UI selection first, then conversation focus state."""
    resolved: dict[str, str] = {}
    ambiguities: list[str] = []
    target_pump_id: str | None = context.page_context.selected_pump_id
    target_pump_tag: str | None = None
    target_req_id: str | None = context.page_context.selected_requirement_id
    target_doc_id: str | None = context.page_context.selected_document_id
    target_finding_id: str | None = context.page_context.selected_finding_id
    comparison_tags: list[str] = []
    comparison_ids: list[str] = []
    has_explicit = bool(explicit_entities)

    # Resolve selected labels if present
    if target_pump_id:
        p = db.get(PumpEntity, target_pump_id)
        if p is not None and (context.tender_id is None or p.tender_pack_id == context.tender_id):
            target_pump_tag = p.primary_tag
            resolved["selected_pump"] = p.primary_tag
        else:
            target_pump_id = None

    if target_req_id:
        r = db.get(Requirement, target_req_id)
        if r is not None and (context.tender_id is None or r.tender_pack_id == context.tender_id):
            resolved["selected_requirement"] = f"{r.parameter_label}: {r.original_value}"
        else:
            target_req_id = None

    if target_doc_id:
        d = db.get(Document, target_doc_id)
        if d is not None and (context.tender_id is None or d.tender_pack_id == context.tender_id):
            resolved["selected_document"] = d.original_filename
        else:
            target_doc_id = None

    # Handle pair references ("these two", "compare them", "both")
    if _PRONOUN_PAIR_RE.search(question) and not (explicit_entities and len(explicit_entities) >= 2):
        if len(focus_state.last_comparison_entities) >= 2 or len(focus_state.last_comparison_tags) >= 2:
            comparison_ids = list(focus_state.last_comparison_entities[:6])
            comparison_tags = list(focus_state.last_comparison_tags[:6])
            resolved["these_two"] = ", ".join(comparison_tags or comparison_ids)
        elif context.tender_id:
            new_pumps = list(
                db.scalars(
                    select(PumpEntity)
                    .where(
                        PumpEntity.tender_pack_id == context.tender_id,
                        PumpEntity.lifecycle_class == "new_equipment",
                    )
                    .order_by(PumpEntity.primary_tag.asc())
                ).all()
            )
            if len(new_pumps) == 2:
                comparison_ids = [p.id for p in new_pumps]
                comparison_tags = [p.primary_tag for p in new_pumps]
                resolved["these_two"] = ", ".join(comparison_tags)
            elif len(new_pumps) > 2:
                tags_preview = ", ".join(p.primary_tag for p in new_pumps[:6])
                ambiguities.append(
                    f"Unclear which two pumps to compare (no prior pair in conversation; tender has {len(new_pumps)} new pumps: {tags_preview})."
                )
            elif len(new_pumps) == 1:
                ambiguities.append("Only one requested new pump exists in this tender, so two pumps cannot be compared.")

    # Handle single pump / "it" / "this one"
    if not has_explicit and _PRONOUN_SINGLE_PUMP_RE.search(question):
        if target_pump_id:
            resolved["it"] = target_pump_tag or target_pump_id
        elif focus_state.last_pump_id or focus_state.last_pump_tag:
            target_pump_id = focus_state.last_pump_id
            target_pump_tag = focus_state.last_pump_tag
            resolved["it"] = target_pump_tag or str(target_pump_id)
        if _PRONOUN_SOURCE_RE.search(question) and focus_state.last_cited_sources:
            resolved["it"] = str(focus_state.last_cited_sources[0].get("original_filename") or "previous answer")
        elif context.tender_id:
            pumps = list(
                db.scalars(
                    select(PumpEntity).where(
                        PumpEntity.tender_pack_id == context.tender_id,
                        PumpEntity.lifecycle_class == "new_equipment",
                    )
                ).all()
            )
            if len(pumps) == 1:
                target_pump_id = pumps[0].id
                target_pump_tag = pumps[0].primary_tag
                resolved["it"] = target_pump_tag
            elif len(pumps) > 1 and not target_req_id and not focus_state.last_requirement_id:
                ambiguities.append(
                    f"Unclear which pump is referenced by 'it'/'this pump' ({len(pumps)} requested pumps exist)."
                )

    # Handle "why this value" / change follow-ups
    if _PRONOUN_VALUE_RE.search(question):
        asks_wrong = bool(re.search(r"\b(?:wrong|incorrect|error|invalid|conflict|fail)\b", question, re.IGNORECASE))
        if target_req_id:
            resolved["this_value"] = target_req_id
        elif focus_state.last_requirement_id and not (asks_wrong and not context.page_context.selected_requirement_id):
            target_req_id = focus_state.last_requirement_id
            resolved["this_value"] = focus_state.last_requirement_label or target_req_id
        elif (focus_state.last_pump_tag or target_pump_tag) and not (asks_wrong and not context.page_context.selected_pump_id):
            resolved["this_value"] = f"{focus_state.last_pump_tag or target_pump_tag}:{focus_state.last_parameter or 'parameter'}"
        elif context.tender_id and not has_explicit:
            ambiguities.append(
                "Which specific pump tag, parameter, requirement, or finding value are you asking about? Please select an item or name the pump/parameter."
            )

    # Handle provenance follow-up ("where did you get this")
    if _PRONOUN_SOURCE_RE.search(question):
        if focus_state.last_cited_sources:
            src_labels = [
                f"{c.get('original_filename', 'doc')} p.{c.get('page_number', '?')}"
                for c in focus_state.last_cited_sources[:3]
            ]
            resolved["previous_sources"] = "; ".join(src_labels)
        if not target_pump_id and focus_state.last_pump_id:
            target_pump_id = focus_state.last_pump_id
            target_pump_tag = focus_state.last_pump_tag
        if not target_req_id and focus_state.last_requirement_id:
            target_req_id = focus_state.last_requirement_id
        if not target_doc_id and focus_state.last_document_id:
            target_doc_id = focus_state.last_document_id

    # Handle document demonstrative ("this document", "that pdf")
    if _PRONOUN_DOC_RE.search(question) and not target_doc_id:
        if focus_state.last_document_id:
            target_doc_id = focus_state.last_document_id
            resolved["this_document"] = focus_state.last_document_name or target_doc_id
        elif context.tender_id:
            ambiguities.append("Unclear which document is meant (no document selected or referenced previously).")

    # Handle open "tell everything about this" when no target exists anywhere
    if not has_explicit and _PRONOUN_GENERIC_THIS_RE.search(question):
        if target_pump_id:
            resolved["this"] = target_pump_tag or target_pump_id
        elif target_finding_id:
            resolved["this"] = target_finding_id
        elif target_req_id:
            resolved["this"] = target_req_id
        elif target_doc_id:
            resolved["this"] = target_doc_id
        elif focus_state.last_pump_id:
            target_pump_id = focus_state.last_pump_id
            target_pump_tag = focus_state.last_pump_tag
            resolved["this"] = target_pump_tag or target_pump_id
        elif focus_state.last_requirement_id:
            target_req_id = focus_state.last_requirement_id
            resolved["this"] = focus_state.last_requirement_label or target_req_id
        elif focus_state.last_finding_id:
            target_finding_id = focus_state.last_finding_id
            resolved["this"] = focus_state.last_finding_id
        elif context.tender_id:
            # If on a single-pump detail route or 1-pump tender, resolve cleanly; else clarify
            pumps = list(
                db.scalars(
                    select(PumpEntity).where(
                        PumpEntity.tender_pack_id == context.tender_id,
                        PumpEntity.lifecycle_class == "new_equipment",
                    )
                ).all()
            )
            if len(pumps) == 1:
                target_pump_id = pumps[0].id
                target_pump_tag = pumps[0].primary_tag
                resolved["this"] = target_pump_tag
            elif context.page_context.page_type not in {"tender_overview", "dashboard", "compliance", "zero_loss"}:
                ambiguities.append(
                    "Unclear which item 'this' refers to—please select a pump/requirement/finding or name its tag."
                )

    return {
        "resolved_references": resolved,
        "ambiguities": ambiguities,
        "target_pump_id": target_pump_id,
        "target_pump_tag": target_pump_tag,
        "target_requirement_id": target_req_id,
        "target_document_id": target_doc_id,
        "target_finding_id": target_finding_id,
        "comparison_ids": comparison_ids,
        "comparison_tags": comparison_tags,
    }


def compute_updated_focus_state(
    *,
    previous: ConversationFocusState,
    context: SemanticContextEnvelope,
    intent_name: str,
    requested_parameters: list[str],
    tool_results: list[CopilotToolResult],
    citations: list[CopilotCitation],
    resolved_coref: dict[str, Any],
) -> ConversationFocusState:
    """Update structured conversation focus state after a turn completes."""
    state = previous.model_copy(deep=True)
    state.last_tender_id = context.tender_id
    state.last_revision_num = context.current_revision_num
    state.last_intent = intent_name
    state.turn_count = previous.turn_count + 1

    if requested_parameters:
        state.last_parameter = requested_parameters[0]

    # Update active selection cleanly; clear stale single-entity focus when shifting to broad unrelated domains
    broad_non_entity_intents = {
        "zero_loss_gaps",
        "commercial_compliance",
        "important_conditions",
        "mandatory_documents",
        "workspace_overview",
        "dashboard_or_performance",
    }
    if intent_name in broad_non_entity_intents and not context.page_context.selected_pump_id and not context.page_context.selected_requirement_id:
        state.last_pump_id = None
        state.last_pump_tag = None
        state.last_requirement_id = None
        state.last_requirement_label = None
        state.last_parameter = None

    if context.page_context.selected_pump_id:
        state.last_pump_id = context.page_context.selected_pump_id
    elif resolved_coref.get("target_pump_id"):
        state.last_pump_id = str(resolved_coref["target_pump_id"])
    if resolved_coref.get("target_pump_tag"):
        state.last_pump_tag = str(resolved_coref["target_pump_tag"])

    if context.page_context.selected_requirement_id:
        state.last_requirement_id = context.page_context.selected_requirement_id
    elif resolved_coref.get("target_requirement_id"):
        state.last_requirement_id = str(resolved_coref["target_requirement_id"])

    if context.page_context.selected_document_id:
        state.last_document_id = context.page_context.selected_document_id
    elif resolved_coref.get("target_document_id"):
        state.last_document_id = str(resolved_coref["target_document_id"])

    if context.page_context.selected_finding_id:
        state.last_finding_id = context.page_context.selected_finding_id
    elif resolved_coref.get("target_finding_id"):
        state.last_finding_id = str(resolved_coref["target_finding_id"])

    # Update from deterministic tool outputs
    discovered_pump_ids: list[str] = []
    discovered_pump_tags: list[str] = []
    for tr in tool_results:
        data = tr.data or {}
        if data.get("entity_id") and data.get("primary_tag"):
            state.last_pump_id = str(data["entity_id"])
            state.last_pump_tag = str(data["primary_tag"])
        pump_obj = data.get("pump")
        if isinstance(pump_obj, dict) and pump_obj.get("entity_id"):
            state.last_pump_id = str(pump_obj["entity_id"])
            state.last_pump_tag = str(pump_obj.get("primary_tag") or state.last_pump_tag or "") or None
        ranked = data.get("ranked_pumps")
        if isinstance(ranked, list) and ranked:
            top = ranked[0]
            if isinstance(top, dict) and top.get("entity_id"):
                state.last_pump_id = str(top["entity_id"])
                state.last_pump_tag = str(top.get("primary_tag") or "") or None
            for item in ranked[:4]:
                if isinstance(item, dict) and item.get("entity_id"):
                    discovered_pump_ids.append(str(item["entity_id"]))
                    discovered_pump_tags.append(str(item.get("primary_tag") or item["entity_id"]))
        comp = data.get("comparison")
        if isinstance(comp, list) and comp:
            for item in comp[:6]:
                if isinstance(item, dict) and item.get("entity_id"):
                    discovered_pump_ids.append(str(item["entity_id"]))
                    discovered_pump_tags.append(str(item.get("primary_tag") or item["entity_id"]))
        revs = data.get("revisions") or data.get("changes")
        if isinstance(revs, list) and revs:
            first_rev = revs[0]
            if isinstance(first_rev, dict):
                if first_rev.get("revision_id") or first_rev.get("id"):
                    state.last_amendment_id = str(first_rev.get("revision_id") or first_rev.get("id"))
                if first_rev.get("requirement_id"):
                    state.last_requirement_id = str(first_rev["requirement_id"])
                    state.last_requirement_label = str(first_rev.get("parameter_label") or "") or None

    if len(discovered_pump_ids) >= 2:
        state.last_comparison_entities = list(dict.fromkeys(discovered_pump_ids))[:6]
        state.last_comparison_tags = list(dict.fromkeys(discovered_pump_tags))[:6]
    elif resolved_coref.get("comparison_ids"):
        state.last_comparison_entities = list(resolved_coref["comparison_ids"])[:6]
        state.last_comparison_tags = list(resolved_coref.get("comparison_tags") or [])[:6]

    # Update citations from this turn's citations cleanly (never retain citations from unrelated older turns)
    state.last_cited_sources = [c.model_dump(mode="json") for c in citations[:6]] if citations else []
    if citations:
        first_c = citations[0]
        if first_c.document_id and not state.last_document_id:
            state.last_document_id = first_c.document_id
            state.last_document_name = first_c.original_filename
        if first_c.requirement_id and not state.last_requirement_id and intent_name not in broad_non_entity_intents:
            state.last_requirement_id = first_c.requirement_id

    return state
