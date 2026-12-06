"""Modality, environmental-observation vs design-limit, and commercial criticality detection."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from axiom.compliance.models import CommercialCriticality
from axiom.requirements.models import RequirementModality

_MANDATORY_RE = re.compile(r"\b(shall|must|is required to|mandatory|compulsory|strictly|guaranteed)\b", re.I)
_PROHIBITION_RE = re.compile(r"\b(shall not|must not|prohibited|not permitted|never|forbidden)\b", re.I)
_PREFERRED_RE = re.compile(r"\b(should|preferred|desirable|recommended|preferably)\b", re.I)
_CONDITIONAL_RE = re.compile(r"\b(if|unless|except|provided that|where applicable|subject to)\b", re.I)

_ENV_OBSERVATION_RE = re.compile(
    r"\b(measured|recorded|observed|site\s+survey|existing\s+reading|sample\s+analysis|"
    r"laboratory\s+report|historical\s+data|field\s+test\s+showed|currently\s+at)\b",
    re.I,
)
_DESIGN_LIMIT_RE = re.compile(
    r"\b(shall\s+be\s+designed|design\s+limit|rated\s+for|minimum\s+continuous|maximum\s+allowable|"
    r"must\s+withstand|guaranteed\s+at|mawp|shall\s+operate|design\s+temperature|design\s+pressure)\b",
    re.I,
)

_EXPLICIT_DISQUALIFICATION_RE = re.compile(
    r"\b(summarily\s+rejected|liable\s+for\s+rejection|disqualif\w*|non[-\s]?responsive|"
    r"bid\s+shall\s+be\s+rejected|automatic\s+rejection|mandatory\s+eligibility|"
    r"forfeiture\s+of\s+(?:emd|bid\s+security))\b",
    re.I,
)


@dataclass(frozen=True, slots=True)
class ModalityAssessment:
    modality: RequirementModality
    is_environmental_observation: bool
    has_conditional_clause: bool
    exceptions: list[str]


@dataclass(frozen=True, slots=True)
class CriticalityAssessment:
    criticality: CommercialCriticality
    criticality_basis: Literal["stated_disqualification", "system_assessed_rule"]
    reason: str


def detect_modality_and_observation(text: str) -> ModalityAssessment:
    """Classify obligation modality and separate passive field measurements from design limits."""
    is_env_obs = bool(_ENV_OBSERVATION_RE.search(text) and not _DESIGN_LIMIT_RE.search(text))
    has_cond = bool(_CONDITIONAL_RE.search(text))
    exceptions: list[str] = []

    exc_match = re.findall(r"(?i)\b(?:except|unless|excluding)\s+([^.;\n]{4,120})", text)
    for m in exc_match:
        exceptions.append(m.strip())

    if _PROHIBITION_RE.search(text):
        mod = RequirementModality.PROHIBITION
    elif _MANDATORY_RE.search(text):
        mod = RequirementModality.MANDATORY
    elif has_cond and not is_env_obs:
        mod = RequirementModality.CONDITIONAL
    elif _PREFERRED_RE.search(text):
        mod = RequirementModality.PREFERRED
    else:
        mod = RequirementModality.INFORMATIONAL

    return ModalityAssessment(
        modality=mod,
        is_environmental_observation=is_env_obs,
        has_conditional_clause=has_cond,
        exceptions=exceptions,
    )


def assess_commercial_criticality(text: str, category_value: str) -> CriticalityAssessment:
    """Distinguish explicit tender disqualification language from system-assessed business rules."""
    if _EXPLICIT_DISQUALIFICATION_RE.search(text):
        return CriticalityAssessment(
            criticality=CommercialCriticality.DEALBREAKER,
            criticality_basis="stated_disqualification",
            reason="Tender text states explicit rejection, non-responsiveness, or disqualification consequence.",
        )

    if category_value in {
        "bid_bond_emd",
        "financial_eligibility",
        "technical_experience",
        "tender_deadlines",
        "rejection_conditions",
    }:
        return CriticalityAssessment(
            criticality=CommercialCriticality.HIGH,
            criticality_basis="system_assessed_rule",
            reason=f"System rule marks '{category_value}' high criticality due to bid eligibility/gate impact.",
        )

    if category_value in {
        "performance_security",
        "liquidated_damages",
        "warranty_defect_liability",
        "delivery_schedule",
        "payment_terms",
    }:
        return CriticalityAssessment(
            criticality=CommercialCriticality.MEDIUM,
            criticality_basis="system_assessed_rule",
            reason=f"System rule assigns medium commercial risk to '{category_value}'.",
        )

    return CriticalityAssessment(
        criticality=CommercialCriticality.LOW,
        criticality_basis="system_assessed_rule",
        reason="Informational or procedural commercial requirement.",
    )
