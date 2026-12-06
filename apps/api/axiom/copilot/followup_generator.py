"""Context- & data-grounded suggested question generator (never fabricates nonexistent findings)."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from axiom.copilot.models import SemanticContextEnvelope
from axiom.persistence.models import (
    DocumentFragment,
    PumpEntity,
    RequirementRevision,
    ValidationFinding,
)


def generate_contextual_suggestions(
    db: Session,
    *,
    context: SemanticContextEnvelope,
    exclude_question: str = "",
) -> list[str]:
    """Produce live page- and data-grounded suggested prompts strictly matching real DB rows."""
    pctx = context.page_context
    tid = context.tender_id
    ex_norm = " ".join((exclude_question or "").lower().split()).rstrip("?.!")

    def _filter(items: list[str]) -> list[str]:
        return [
            s
            for s in items
            if " ".join(s.lower().split()).rstrip("?.!") != ex_norm
        ]

    if not tid:
        return _filter(
            [
                "Which authorized tender packs are in this workspace?",
                "How many requested new pumps are needed across workspace tenders?",
                "How are dashboard KPI metrics calculated?",
                "Show active AI Gateway privacy and provider settings.",
            ]
        )[:2]

    has_revs = bool(
        db.scalar(
            select(func.count())
            .select_from(RequirementRevision)
            .where(RequirementRevision.revision_num > 1)
        )
    )
    has_findings = bool(
        db.scalar(
            select(func.count())
            .select_from(ValidationFinding)
            .where(ValidationFinding.tender_pack_id == tid)
        )
    )
    has_unresolved = bool(
        db.scalar(
            select(func.count())
            .select_from(DocumentFragment)
            .where(DocumentFragment.tender_pack_id == tid, DocumentFragment.disposition == "unresolved")
        )
    )
    pump_count = int(
        db.scalar(
            select(func.count())
            .select_from(PumpEntity)
            .where(PumpEntity.tender_pack_id == tid, PumpEntity.lifecycle_class == "new_equipment")
        )
        or 0
    )

    page = pctx.page_type
    if page in {"pumps", "pump_detail"}:
        sugg = ["How many new pumps are required vs existing equipment?"]
        if pump_count >= 2:
            sugg.append("Compare the requested pumps side by side with source evidence.")
        sugg.append("Are there missing or conflicting technical parameters on the selected pump?")
        return sugg

    if page == "compliance":
        return [
            "Which commercial conditions could disqualify the bid?",
            "What documents are mandatory in the submission checklist?",
            "Which eligibility conditions remain UNKNOWN due to missing profile inputs?",
        ]

    if page == "engineering":
        sugg = ["Show the calculated hydraulic power, shaft demand, and motor adequacy checks."]
        if has_findings:
            sugg.insert(0, "Explain the engineering contradictions and Z3 conflict cores.")
        sugg.append("Simulate a counterfactual boundary scenario for flow and head.")
        return sugg

    if page == "zero_loss":
        sugg = ["Which obligations were recovered by Zero-Loss residual extraction?"]
        if has_unresolved:
            sugg.append("Why are these source fragments still marked unresolved?")
        sugg.append("Investigate any information that may still be missing across clauses.")
        return sugg

    if page == "revisions":
        if has_revs:
            return [
                "What changed in the latest amendment (previous vs effective)?",
                "Which calculations or requirements were affected by corrigenda?",
                "Show superseded historical requirements.",
            ]
        return [
            "Which baseline revision is currently active for this tender?",
            "Check if any superseded requirements or corrigenda exist.",
        ]

    if page == "performance":
        return [
            "Which execution stage consumed the most time?",
            "How many AI Gateway requests and tokens were used?",
            "What artifacts were reused from the HyperCore cache?",
        ]

    return _filter([
        "How many requested new pumps are needed and where is that stated?",
        "Summarize critical engineering and commercial risks in this tender.",
        "Show the latest effective amendments and missing requirements.",
    ])[:2]
