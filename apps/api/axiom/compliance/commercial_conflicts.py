"""Cross-document and intra-tender commercial contradiction detector."""

from __future__ import annotations

import hashlib
import re
from typing import Literal

from pydantic import BaseModel, Field

from axiom.compliance.models import CommercialCategory, CommercialConditionModel
from axiom.requirements.statuses import EffectiveState

_PCT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%")
_MONEY_RE = re.compile(
    r"(?:usd|\$|eur|gbp|inr|rs\.?)\s*([0-9][0-9,]*(?:\.[0-9]+)?)/?-?\s*(million|mn|m|lakh|lakhs|crore|crores|k|thousand)?\b",
    re.IGNORECASE,
)


class CommercialConflictItem(BaseModel):
    conflict_id: str
    category: str
    severity: Literal["critical", "high", "medium"]
    title: str
    description: str
    involved_condition_ids: list[str] = Field(default_factory=list)
    involved_document_ids: list[str] = Field(default_factory=list)
    clause_refs: list[str] = Field(default_factory=list)


def _extract_money_value(text: str) -> float | None:
    m = _MONEY_RE.search(text)
    if not m:
        return None
    raw = float(m.group(1).replace(",", ""))
    suffix = (m.group(2) or "").lower()
    if suffix in {"million", "mn", "m"}:
        raw *= 1_000_000.0
    elif suffix in {"k", "thousand"}:
        raw *= 1_000.0
    elif suffix in {"lakh", "lakhs"}:
        raw *= 100_000.0
    elif suffix in {"crore", "crores"}:
        raw *= 10_000_000.0
    return raw


def _extract_pct(text: str) -> float | None:
    m = _PCT_RE.search(text)
    if not m:
        return None
    return float(m.group(1))


def _doc_and_clause_lists(items: list[CommercialConditionModel]) -> tuple[list[str], list[str], list[str]]:
    cond_ids = [c.condition_id for c in items]
    doc_ids = list(
        dict.fromkeys(ev.document_id for c in items for ev in c.evidence if ev.document_id)
    )
    clauses = list(
        dict.fromkeys(
            ref
            for c in items
            for ev in c.evidence
            for ref in [
                ev.coordinate.clause_ref
                or ev.coordinate.sheet_name
                or f"p.{ev.coordinate.page_number or '?'}"
            ]
            if ref
        )
    )
    return cond_ids, doc_ids, clauses


def detect_commercial_conflicts(
    conditions: list[CommercialConditionModel],
) -> list[CommercialConflictItem]:
    """Identify contradictory effective commercial terms across tender documents."""
    effective = [c for c in conditions if c.effective_state == EffectiveState.EFFECTIVE]
    conflicts: list[CommercialConflictItem] = []

    # 1. EMD / Bid Security conflicts (amount differences or exemption vs no-exemption contradiction)
    emd_conds = [c for c in effective if c.category == CommercialCategory.BID_BOND_EMD]
    emd_amounts: dict[float, list[CommercialConditionModel]] = {}
    emd_exempt_allowed: list[CommercialConditionModel] = []
    emd_exempt_denied: list[CommercialConditionModel] = []
    for cond in emd_conds:
        text = cond.original_obligation
        # Only compare genuine monetary EMD amounts; ignore percentages ("15% below estimated cost")
        # and refund/validity durations ("30 days") extracted as non-currency thresholds.
        val = _extract_money_value(text)
        if (
            val is None
            and cond.normalized_threshold is not None
            and (cond.normalized_unit or cond.measurement_unit or "").upper() in {"USD", "INR", "EUR", "GBP", "$", "RS"}
        ):
            val = float(cond.normalized_threshold)
        if val is not None:
            emd_amounts.setdefault(round(val, 2), []).append(cond)
        low = text.lower()
        if any(p in low for p in ("no emd exemption", "no exemption", "without any exemption", "exemptions not applicable")):
            emd_exempt_denied.append(cond)
        elif "exempt" in low or "exemption" in low or "waived" in low:
            emd_exempt_allowed.append(cond)

    if len(emd_amounts) > 1:
        involved = [c for grp in emd_amounts.values() for c in grp]
        cond_ids, doc_ids, clauses = _doc_and_clause_lists(involved)
        vals_str = ", ".join(f"{amt:,.2f}" for amt in sorted(emd_amounts))
        digest = hashlib.sha256("|".join(sorted(cond_ids)).encode()).hexdigest()[:10]
        conflicts.append(
            CommercialConflictItem(
                conflict_id=f"com_emd_amount_{digest}",
                category=CommercialCategory.BID_BOND_EMD.value,
                severity="critical",
                title="Conflicting EMD / Bid Security Amounts",
                description=f"Effective clauses specify conflicting bid security values ({vals_str}).",
                involved_condition_ids=cond_ids,
                involved_document_ids=doc_ids,
                clause_refs=clauses,
            )
        )

    if emd_exempt_allowed and emd_exempt_denied:
        involved = [*emd_exempt_allowed, *emd_exempt_denied]
        cond_ids, doc_ids, clauses = _doc_and_clause_lists(involved)
        digest = hashlib.sha256("|".join(sorted(cond_ids)).encode()).hexdigest()[:10]
        conflicts.append(
            CommercialConflictItem(
                conflict_id=f"com_emd_exempt_{digest}",
                category=CommercialCategory.BID_BOND_EMD.value,
                severity="critical",
                title="Contradictory EMD Exemption Rules",
                description="One clause grants EMD exemption while another explicitly prohibits any EMD exemption.",
                involved_condition_ids=cond_ids,
                involved_document_ids=doc_ids,
                clause_refs=clauses,
            )
        )

    # 2. Performance Security (PBG) percentage conflict
    pbg_conds = [c for c in effective if c.category == CommercialCategory.PERFORMANCE_SECURITY]
    pbg_pcts: dict[float, list[CommercialConditionModel]] = {}
    for cond in pbg_conds:
        pct = _extract_pct(cond.original_obligation)
        if pct is not None:
            pbg_pcts.setdefault(round(pct, 2), []).append(cond)
    if len(pbg_pcts) > 1:
        involved = [c for grp in pbg_pcts.values() for c in grp]
        cond_ids, doc_ids, clauses = _doc_and_clause_lists(involved)
        pct_str = ", ".join(f"{p:g}%" for p in sorted(pbg_pcts))
        digest = hashlib.sha256("|".join(sorted(cond_ids)).encode()).hexdigest()[:10]
        conflicts.append(
            CommercialConflictItem(
                conflict_id=f"com_pbg_pct_{digest}",
                category=CommercialCategory.PERFORMANCE_SECURITY.value,
                severity="high",
                title="Conflicting Performance Security Percentage",
                description=f"Effective documents specify different PBG percentages ({pct_str}).",
                involved_condition_ids=cond_ids,
                involved_document_ids=doc_ids,
                clause_refs=clauses,
            )
        )

    # 3. Liquidated Damages rate / cap conflict
    ld_conds = [c for c in effective if c.category == CommercialCategory.LIQUIDATED_DAMAGES]
    ld_caps: dict[float, list[CommercialConditionModel]] = {}
    for cond in ld_conds:
        m_cap = re.search(r"(?:max(?:imum)?|cap(?:ped)?\s+(?:at|to)|limit(?:ed)?\s+to)[^\d]{0,16}(\d+(?:\.\d+)?)\s*%", cond.original_obligation, re.IGNORECASE)
        if m_cap:
            ld_caps.setdefault(round(float(m_cap.group(1)), 2), []).append(cond)
    if len(ld_caps) > 1:
        involved = [c for grp in ld_caps.values() for c in grp]
        cond_ids, doc_ids, clauses = _doc_and_clause_lists(involved)
        caps_str = ", ".join(f"{p:g}%" for p in sorted(ld_caps))
        digest = hashlib.sha256("|".join(sorted(cond_ids)).encode()).hexdigest()[:10]
        conflicts.append(
            CommercialConflictItem(
                conflict_id=f"com_ld_cap_{digest}",
                category=CommercialCategory.LIQUIDATED_DAMAGES.value,
                severity="high",
                title="Conflicting Liquidated Damages Cap",
                description=f"Effective clauses specify conflicting maximum LD caps ({caps_str}).",
                involved_condition_ids=cond_ids,
                involved_document_ids=doc_ids,
                clause_refs=clauses,
            )
        )

    # 4. Joint Venture / Consortium eligibility contradiction
    jv_conds = [
        c
        for c in effective
        if c.category == CommercialCategory.JOINT_VENTURE_CONSORTIUM
        or any(tok in c.original_obligation.lower() for tok in ("joint venture", "consortium"))
    ]
    jv_allowed: list[CommercialConditionModel] = []
    jv_prohibited: list[CommercialConditionModel] = []
    for cond in jv_conds:
        low = cond.original_obligation.lower()
        if any(tok in low for tok in ("not permitted", "not allowed", "prohibited", "ineligible")):
            jv_prohibited.append(cond)
        elif any(tok in low for tok in ("permitted", "allowed", "eligible")):
            jv_allowed.append(cond)
    if jv_allowed and jv_prohibited:
        involved = [*jv_allowed, *jv_prohibited]
        cond_ids, doc_ids, clauses = _doc_and_clause_lists(involved)
        digest = hashlib.sha256("|".join(sorted(cond_ids)).encode()).hexdigest()[:10]
        conflicts.append(
            CommercialConflictItem(
                conflict_id=f"com_jv_rule_{digest}",
                category=CommercialCategory.JOINT_VENTURE_CONSORTIUM.value,
                severity="critical",
                title="Contradictory Joint Venture / Consortium Eligibility",
                description="Effective clauses disagree on whether Joint Ventures or consortia are permitted to bid.",
                involved_condition_ids=cond_ids,
                involved_document_ids=doc_ids,
                clause_refs=clauses,
            )
        )

    return conflicts
