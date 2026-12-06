"""Commercial criticality classification with explicit non-legal rationale."""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from axiom.compliance.models import (
    CommercialCategory,
    CommercialConditionModel,
    CommercialCriticality,
)

CRITICALITY_DISCLAIMER = (
    "Heuristic bid-risk assessment derived from extracted clause wording and tender "
    "category; not a legal interpretation or formal compliance sign-off."
)

_DEALBREAKER_PATTERNS = (
    re.compile(r"\b(?:summarily\s+rejected|liable\s+to\s+be\s+rejected|shall\s+be\s+rejected)\b", re.IGNORECASE),
    re.compile(r"\b(?:disqualif(?:y|ied|ication)|non[-\s]*responsive|ineligible)\b", re.IGNORECASE),
    re.compile(r"\b(?:forfeit(?:ure)?\s+of\s+emd|debar(?:red|ment)?|blacklist(?:ed|ing)?)\b", re.IGNORECASE),
    re.compile(r"\b(?:pre[-\s]*qualification\s+(?:criteria|mandatory)|eligibility\s+criteria)\b", re.IGNORECASE),
    re.compile(r"\b(?:joint\s+venture\s+not\s+permitted|consortium\s+not\s+allowed|jv\s+prohibited)\b", re.IGNORECASE),
    re.compile(r"\b(?:approved\s+manufacturer\s+only|oem\s+only|approved\s+vendor\s+list)\b", re.IGNORECASE),
    re.compile(r"\b(?:mandatory\s+submission|integrity\s+pact|bid\s+closing)\b", re.IGNORECASE),
)

_HIGH_RISK_PATTERNS = (
    re.compile(r"\b(?:earnest\s+money|emd|bid\s+security|performance\s+bank\s+guarantee|pbg|security\s+deposit)\b", re.IGNORECASE),
    re.compile(r"\b(?:liquidated\s+damages|penalty|penal\s+deduction|delay\s+charges)\b", re.IGNORECASE),
    re.compile(r"\b(?:average\s+annual\s+turnover|net\s+worth|similar\s+(?:work|project|experience))\b", re.IGNORECASE),
    re.compile(r"\b(?:delivery\s+period|completion\s+period|schedule|milestone|warranty|defect\s+liability)\b", re.IGNORECASE),
    re.compile(r"\b(?:bid\s+validity|valid\s+for\s+\d+\s+days|maf|manufacturer\s+authorization)\b", re.IGNORECASE),
    re.compile(r"\b(?:iso\s*9001|atex|iecex|api\s*610)\b", re.IGNORECASE),
)

_MEDIUM_RISK_PATTERNS = (
    re.compile(r"\b(?:payment\s+terms|invoic(?:e|ing)|tax|gst|vat|insurance|freight|incoterm|cif|fob|ddp)\b", re.IGNORECASE),
    re.compile(r"\b(?:documentation|manual|drawing|data\s*sheet|deviation\s+schedule)\b", re.IGNORECASE),
    re.compile(r"\b(?:commissioning|installation|training|spare\s+parts)\b", re.IGNORECASE),
)


class CriticalityExplanation(BaseModel):
    condition_id: str
    category: str
    criticality: CommercialCriticality
    criticality_basis: str
    risk_signals: list[str] = Field(default_factory=list)
    rationale: str
    disclaimer: str = CRITICALITY_DISCLAIMER


def classify_compliance_criticality(condition: CommercialConditionModel) -> CriticalityExplanation:
    """Classify bid risk tier (dealbreaker/high/medium/low) with transparent non-legal basis."""
    combined = " ".join(
        part
        for part in (
            condition.original_obligation,
            condition.required_action or "",
            condition.required_document or "",
            condition.consequence_of_noncompliance or "",
            condition.deadline or "",
        )
        if part
    )
    risk_signals: list[str] = []

    if condition.consequence_of_noncompliance:
        risk_signals.append(f"stated_consequence:{condition.consequence_of_noncompliance[:80]}")
    if condition.required_document:
        risk_signals.append(f"required_document:{condition.required_document}")
    if condition.deadline:
        risk_signals.append(f"deadline:{condition.deadline}")

    dealbreaker_cats = {
        CommercialCategory.FINANCIAL_ELIGIBILITY,
        CommercialCategory.TECHNICAL_EXPERIENCE,
        CommercialCategory.PENALTIES_TERMINATION,
        CommercialCategory.JOINT_VENTURE_CONSORTIUM,
    }
    matched_dealbreaker = [p.pattern for p in _DEALBREAKER_PATTERNS if p.search(combined)]
    if matched_dealbreaker or condition.category in dealbreaker_cats:
        if condition.category in dealbreaker_cats:
            risk_signals.append(f"category:{condition.category.value}")
        if matched_dealbreaker:
            risk_signals.append("explicit_rejection_or_mandatory_gate_wording")
        return CriticalityExplanation(
            condition_id=condition.condition_id,
            category=condition.category.value,
            criticality=CommercialCriticality.DEALBREAKER,
            criticality_basis="explicit_rejection_mandatory_or_deadline_gate",
            risk_signals=risk_signals,
            rationale=(
                "Clause affects bidder eligibility, mandatory gate documentation, JV/OEM qualification, "
                "submission deadline, or carries explicit rejection/disqualification wording."
            ),
        )

    matched_high = [p.pattern for p in _HIGH_RISK_PATTERNS if p.search(combined)]
    if matched_high or condition.category in {
        CommercialCategory.BID_BOND_EMD,
        CommercialCategory.PERFORMANCE_SECURITY,
        CommercialCategory.LIQUIDATED_DAMAGES,
        CommercialCategory.DELIVERY_SCHEDULE,
        CommercialCategory.WARRANTY_DEFECT_LIABILITY,
        CommercialCategory.VALIDITY_PERIOD,
        CommercialCategory.LOCAL_CONTENT,
    }:
        risk_signals.append(f"category:{condition.category.value}")
        if matched_high:
            risk_signals.append("financial_security_penalty_or_schedule_exposure")
        return CriticalityExplanation(
            condition_id=condition.condition_id,
            category=condition.category.value,
            criticality=CommercialCriticality.HIGH,
            criticality_basis="financial_security_penalty_schedule_or_qualification_exposure",
            risk_signals=risk_signals,
            rationale=(
                "Clause introduces direct financial security obligations (EMD/PBG), penalty/LD exposure, "
                "warranty commitment, delivery schedule constraint, or vendor/OEM qualification risk."
            ),
        )

    matched_medium = [p.pattern for p in _MEDIUM_RISK_PATTERNS if p.search(combined)]
    if matched_medium or condition.category in {
        CommercialCategory.PAYMENT_TERMS,
        CommercialCategory.EVALUATION_CRITERIA,
        CommercialCategory.GOVERNING_LAW_ARBITRATION,
    }:
        risk_signals.append(f"category:{condition.category.value}")
        return CriticalityExplanation(
            condition_id=condition.condition_id,
            category=condition.category.value,
            criticality=CommercialCriticality.MEDIUM,
            criticality_basis="commercial_operations_and_submission_terms",
            risk_signals=risk_signals,
            rationale=(
                "Clause governs payment cash-flow, tax/insurance allocation, or standard bid-package documentation."
            ),
        )

    return CriticalityExplanation(
        condition_id=condition.condition_id,
        category=condition.category.value,
        criticality=condition.criticality or CommercialCriticality.LOW,
        criticality_basis="general_commercial_clause",
        risk_signals=risk_signals or [f"category:{condition.category.value}"],
        rationale=(
            "General commercial or administrative clause with no explicit rejection, forfeiture, "
            "or high financial-penalty trigger detected."
        ),
    )
