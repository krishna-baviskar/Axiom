"""Phase 19 Two-Stage Grounded Answer Plan Builder & Strict Post-Verification Engine."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from axiom.copilot.intent_router import IntentClassification
from axiom.copilot.models import (
    AnswerPlan,
    CopilotAnswerEnvelope,
    CopilotCitation,
    CopilotToolResult,
    SemanticContextEnvelope,
)
from axiom.persistence.models import PumpEntity, Requirement

_NUMBER_RE = re.compile(r"\b\d+(?:\.\d+)?\b")
_SECRET_LEAK_RE = re.compile(
    r"(?:sk-[A-Za-z0-9_-]{12,}|AIza[A-Za-z0-9_-]{16,}|ghp_[A-Za-z0-9]{16,}|bearer\s+[A-Za-z0-9._-]{16,})",
    re.IGNORECASE,
)
_SPECULATIVE_LEAK_RE = re.compile(
    r"\b(?:typically|usually\s+in\s+industry|as\s+a\s+standard\s+default\s+we\s+can\s+assume)\b",
    re.IGNORECASE,
)


def is_safe_internal_route(route: str) -> bool:
    if not route or not isinstance(route, str):
        return False
    clean = route.strip()
    return clean.startswith("/") and not clean.startswith("//") and "://" not in clean


def sanitize_markdown_and_secrets(text: str) -> str:
    cleaned = _SECRET_LEAK_RE.sub("[REDACTED_SECRET]", text or "")
    cleaned = cleaned.replace("<script", "&lt;script").replace("</script>", "&lt;/script&gt;")
    return cleaned.strip()


def build_verified_answer_plan(
    *,
    intent: IntentClassification,
    context: SemanticContextEnvelope,
    tool_results: list[CopilotToolResult],
) -> AnswerPlan:
    """Extract deterministic Ground-Truth Plan (numbers, rankings, totals, logic, missing) before synthesis."""
    st = intent.structured
    primary = st.primary_intent if st else intent.intent
    plan = AnswerPlan(headline=f"Intent={primary} | Rev #{context.current_revision_num}")
    seen_nums: set[tuple[str, str]] = set()

    for tr in tool_results:
        data = tr.data or {}
        if tr.unresolved:
            for item in tr.unresolved[:10]:
                if item not in plan.missing_disclosures:
                    plan.missing_disclosures.append(str(item))
        if tr.assumptions:
            for a in tr.assumptions[:8]:
                if a not in plan.fact_vs_calc_notes:
                    plan.fact_vs_calc_notes.append(str(a))

        if tr.tool_name == "rank_pumps_by_parameter":
            ranked = data.get("ranked_pumps") or []
            param = data.get("parameter")
            direction = data.get("direction")
            for idx, r in enumerate(ranked[:20], start=1):
                tag = str(r.get("primary_tag") or "")
                plan.ordered_rankings.append(
                    {
                        "rank": idx,
                        "parameter": param,
                        "direction": direction,
                        "primary_tag": tag,
                        "sort_value": r.get("sort_value"),
                        "display_value": r.get("display_value"),
                        "value_source": r.get("value_source"),
                    }
                )
                for nkey in ("sort_value", "stated_motor_power_kw", "calculated_shaft_power_kw", "flow_m3h", "head_m"):
                    val = r.get(nkey)
                    if val is not None:
                        s_val = str(round(float(val), 4)).rstrip("0").rstrip(".") if isinstance(val, float) else str(val)
                        k = (tag, f"{nkey}={s_val}")
                        if k not in seen_nums:
                            seen_nums.add(k)
                            plan.verified_numbers.append(
                                {"entity": tag, "field": nkey, "value": s_val, "fact_kind": r.get("value_source") or tr.fact_kind}
                            )

        elif tr.tool_name == "calculate_total_quantity":
            tot = data.get("total_requested_units")
            tags_cnt = data.get("requested_tag_count")
            if tot is not None:
                plan.verified_numbers.append(
                    {"entity": "tender_supply_total", "field": "total_requested_units", "value": str(tot), "fact_kind": "effective_requirement"}
                )
            if tags_cnt is not None:
                plan.verified_numbers.append(
                    {"entity": "tender_supply_total", "field": "requested_tag_count", "value": str(tags_cnt), "fact_kind": "effective_requirement"}
                )

        elif tr.tool_name in {"list_commercial_conditions", "list_critical_conditions"}:
            conds = data.get("critical_conditions") or data.get("conditions") or []
            for c in conds:
                lex = c.get("logical_expression")
                exc = c.get("exceptions")
                if lex or exc:
                    label = str(c.get("parameter_key") or "condition")
                    note = f"{label}: logic={lex or 'none'}; exceptions={exc or 'none'}"
                    if note not in plan.logical_alternatives:
                        plan.logical_alternatives.append(note)

    return plan


def verify_copilot_answer(
    db: Session,
    *,
    envelope: CopilotAnswerEnvelope,
    citations: list[CopilotCitation],
    tool_results: list[CopilotToolResult],
    context: SemanticContextEnvelope,
    answer_plan: AnswerPlan | None = None,
    intent: IntentClassification | None = None,
) -> CopilotAnswerEnvelope:
    """Strictly verify text, rankings, quantities, citations, routes, and secrets before emission."""
    notes = list(envelope.verification_notes)
    status = envelope.verification_status
    text = sanitize_markdown_and_secrets(envelope.answer_text)

    # 1. Filter unsafe navigation routes
    safe_actions = [a for a in envelope.actions if is_safe_internal_route(a.target_route)]
    if len(safe_actions) != len(envelope.actions):
        notes.append("Filtered unsafe external or malformed navigation URL from assistant actions.")

    # 2. Verify numeric grounding
    evidence_corpus = " ".join(
        [
            " ".join(str(tr.summary) for tr in tool_results),
            " ".join(str(tr.data) for tr in tool_results),
            " ".join(c.excerpt for c in citations),
        ]
    )
    valid_nums = set(_NUMBER_RE.findall(evidence_corpus))
    for vn in _NUMBER_RE.findall(evidence_corpus):
        if "." in vn:
            valid_nums.add(vn.rstrip("0").rstrip("."))
            try:
                valid_nums.add(str(round(float(vn), 1)))
                valid_nums.add(str(round(float(vn), 2)))
            except Exception:
                pass

    if context.tender_id:
        for r in db.scalars(select(Requirement).where(Requirement.tender_pack_id == context.tender_id)).all():
            valid_nums.update(_NUMBER_RE.findall(r.original_value))
            if r.normalized_value_decimal:
                valid_nums.update(_NUMBER_RE.findall(str(r.normalized_value_decimal)))
        for p in db.scalars(select(PumpEntity).where(PumpEntity.tender_pack_id == context.tender_id)).all():
            if p.quantity_requested is not None:
                valid_nums.add(str(p.quantity_requested))

    if context.current_revision_num:
        valid_nums.add(str(context.current_revision_num))
    valid_nums.update({"1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "100"})

    cited_nums = set(_NUMBER_RE.findall(text))
    ungrounded = sorted(n for n in cited_nums if n not in valid_nums)
    if ungrounded and status == "verified_grounded":
        notes.append(f"Flagged numeric tokens not directly found in evidence corpus: {', '.join(ungrounded[:6])}.")
        status = "partially_verified"

    was_llm = envelope.verification_status in {"verified_grounded", "partially_verified"}

    # 3. Verify extremum winner alignment if ranking ran
    if answer_plan and answer_plan.ordered_rankings:
        winner = answer_plan.ordered_rankings[0]
        w_tag = str(winner.get("primary_tag") or "")
        if w_tag and was_llm:
            low_text = text.lower()
            if w_tag.lower() not in low_text:
                # Auto-repair: LLM omitted or substituted winning pump tag
                correction = (
                    f"**Verified Deterministic Check:** Top-ranked pump for "
                    f"`{winner.get('parameter')}` ({winner.get('direction')}) is "
                    f"**{w_tag}** (`{winner.get('display_value')}`, source: `{winner.get('value_source')}`)."
                )
                text = f"{correction}\n\n{text}"
                notes.append(f"Inserted missing deterministic ranking winner '{w_tag}' during post-verification.")
                status = "partially_verified"

    # 4. Verify supply quantity alignment
    if answer_plan:
        qty_items = [x for x in answer_plan.verified_numbers if x.get("field") == "total_requested_units"]
        if qty_items and was_llm:
            expected_qty = str(qty_items[0]["value"])
            if expected_qty not in text:
                text = f"**Verified Supply Quantity:** Total requested new units = **{expected_qty}**.\n\n{text}"
                notes.append("Appended exact verified requested pump quantity count.")
                status = "partially_verified"

    # 5. Flag speculative phrasing if LLM injected unverified assumptions
    if status == "verified_grounded" and _SPECULATIVE_LEAK_RE.search(text):
        notes.append("Notice: wording reviewed against strict Zero-Loss no-guessing policy; check fact vs assumption tags.")

    # 6. Check citation provenance when substantive tender answer was returned
    has_real_tools = any(tr.tool_name not in {"list_authorized_tenders", "get_processing_metrics"} and tr.success for tr in tool_results)
    if has_real_tools and not citations and intent and intent.intent not in {"clarification", "workspace_overview", "dashboard_or_performance"}:
        notes.append("Answer derived from structured repository records without direct document fragment citations.")

    return envelope.model_copy(
        update={
            "answer_text": text,
            "citations": citations,
            "actions": safe_actions,
            "verification_status": status,
            "verification_notes": list(dict.fromkeys(notes)),
        }
    )
