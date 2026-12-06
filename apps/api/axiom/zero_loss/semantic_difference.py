"""Deterministic + advisory semantic diff comparing source obligations with reconstructions."""

from __future__ import annotations

import re

from axiom.compliance.models import CommercialConditionModel
from axiom.requirements.models import ComparisonOperator, RequirementModality, TechnicalRequirementIR
from axiom.zero_loss.audit_models import DriftCategory, ReconstructionResult
from axiom.zero_loss.reverse_compiler import (
    reconstruct_commercial_obligation,
    reconstruct_technical_obligation,
)

_NUM_RE = re.compile(r"\b\d+(?:,\d{3})*(?:\.\d+)?\b")
_UNIT_RE = re.compile(
    r"\b(m3/h|m³/h|m\^3/h|gpm|usgpm|l/s|barg|bar|mpa|kpa|kw|mw|rpm|degc|degf|mm/s|mm|cm|ft|cp|ppm|dba|usd|eur|inr|gbp|days?|weeks?|months?|years?)\b",
    re.I,
)
_GTE_CUES = re.compile(r"\b(minimum|min\.?|at\s+least|not\s+(?:be\s+)?less\s+than)\b|>=|>", re.I)
_LTE_CUES = re.compile(r"\b(maximum|max\.?|not\s+exceed|at\s+most|capped\s+at)\b|<=|<", re.I)
_NEGATION_RE = re.compile(r"\b(shall\s+not|must\s+not|prohibited|never|without|no\s+deviation)\b", re.I)
_EXCEPTION_RE = re.compile(r"\b(except(?:\s+for)?|unless|excluding|other\s+than|provided\s+that|subject\s+to)\b", re.I)
_CONDITION_RE = re.compile(r"\b(provided\s+that|subject\s+to|if\s+[^.;]{4,}|where\s+[^.;]{4,}|applicable\s+only\s+if)\b", re.I)
_DEADLINE_RE = re.compile(r"\b(within\s+\d+\s+(?:calendar\s+|working\s+)?(?:days?|weeks?|months?)|no\s+later\s+than|prior\s+to|valid\s+for\s+\d+)\b", re.I)
_CONSEQUENCE_RE = re.compile(r"\b(summarily\s+rejected|shall\s+be\s+rejected|liable\s+for\s+rejection|disqualif\w*|forfeit\w*|penalt(?:y|ies)|liquidated\s+damages)\b", re.I)
_OR_LOGIC_RE = re.compile(r"\bOR\b|\b(alternatively|or\s+equivalent|either\s+[^.;]+\s+or)\b", re.I)
_MANDATORY_CUES = re.compile(r"\b(shall|must|mandatory|compulsory|summarily\s+rejected)\b", re.I)
_PREFERRED_CUES = re.compile(r"\b(should|preferred|desirable|recommended|optional)\b", re.I)
_PURCHASER_ACTOR_RE = re.compile(r"\b(purchaser|owner|client)\s+shall\b", re.I)


def compare_technical_reconstruction(req: TechnicalRequirementIR) -> ReconstructionResult:
    """Compare source wording of a technical requirement against its structured-only reconstruction."""
    reconstructed = reconstruct_technical_obligation(req)
    orig = req.original_wording or ""
    drifts: list[DriftCategory] = []
    details: list[str] = []

    orig_nums = {n.replace(",", "") for n in _NUM_RE.findall(orig) if not re.match(r"^(4\.|10\d|610|5199|2858|316)$", n)}
    if orig_nums and req.normalized_value is None and not _NUM_RE.findall(str(req.original_value or "")):
        drifts.append(DriftCategory.MISSING_NUMERICAL_THRESHOLD)
        details.append(f"Source contains numerical values {sorted(orig_nums)} absent in structured value.")

    orig_units = {u.lower().replace("³", "^3") for u in _UNIT_RE.findall(orig)}
    struct_units = f"{req.original_unit or ''} {req.normalized_unit or ''}".lower()
    if orig_units and not any(u in struct_units or (u == "m^3/h" and "m3/h" in struct_units) for u in orig_units):
        # Allow temperature / unit conversion pairs cleanly
        if not ({"degc", "degf"} & orig_units and ("degc" in struct_units or "degf" in struct_units)):
            drifts.append(DriftCategory.MISSING_UNIT)
            details.append(f"Source unit(s) {sorted(orig_units)} missing from structured units.")

    if _GTE_CUES.search(orig) and req.comparison_operator in {ComparisonOperator.LT, ComparisonOperator.LTE}:
        drifts.append(DriftCategory.CHANGED_OPERATOR)
        details.append(f"Source requires minimum/GTE, structured operator is '{req.comparison_operator.value}'.")
    elif _LTE_CUES.search(orig) and req.comparison_operator in {ComparisonOperator.GT, ComparisonOperator.GTE}:
        drifts.append(DriftCategory.CHANGED_OPERATOR)
        details.append(f"Source requires maximum/LTE, structured operator is '{req.comparison_operator.value}'.")

    if _NEGATION_RE.search(orig) and req.modality != RequirementModality.PROHIBITION and "not" not in reconstructed.lower():
        drifts.append(DriftCategory.LOST_NEGATION)
        details.append("Source expresses prohibition/negation not captured in modality or reconstruction.")

    if _EXCEPTION_RE.search(orig) and not req.exceptions:
        drifts.append(DriftCategory.MISSING_EXCEPTION)
        details.append("Source contains exception clause ('except'/'unless'/'excluding') absent from structured exceptions.")

    if _CONDITION_RE.search(orig) and req.logical_expression is None and not req.exceptions:
        drifts.append(DriftCategory.MISSING_CONDITION)
        details.append("Source contains conditional trigger absent from logical_expression/exceptions.")

    if _DEADLINE_RE.search(orig) and _DEADLINE_RE.search(reconstructed) is None and "within" not in str(req.original_value).lower():
        drifts.append(DriftCategory.MISSING_DEADLINE_QUALIFIER)
        details.append("Source states time/deadline qualifier lost in structured reconstruction.")

    if _MANDATORY_CUES.search(orig) and not _NEGATION_RE.search(orig) and req.modality in {RequirementModality.PREFERRED, RequirementModality.INFORMATIONAL}:
        drifts.append(DriftCategory.CHANGED_MODALITY)
        details.append(f"Source uses mandatory language, structured modality is '{req.modality.value}'.")
    elif _PREFERRED_CUES.search(orig) and not _MANDATORY_CUES.search(orig) and req.modality == RequirementModality.MANDATORY:
        drifts.append(DriftCategory.CHANGED_MODALITY)
        details.append("Source uses preferred/desirable language, structured modality is 'mandatory'.")

    if _OR_LOGIC_RE.search(orig) and (req.logical_expression is None or req.logical_expression.node_type != "or"):
        drifts.append(DriftCategory.INCORRECT_BOOLEAN_LOGIC)
        details.append("Source contains OR alternative missing from structured logical_expression.")

    return ReconstructionResult(
        requirement_id=req.requirement_id,
        claim_kind="technical",
        parameter_or_category=req.canonical_parameter_name,
        original_wording=orig,
        reconstructed_text=reconstructed,
        drifts=drifts,
        drift_details=details,
        passed_deterministic_check=len(drifts) == 0,
    )


def compare_commercial_reconstruction(cond: CommercialConditionModel) -> ReconstructionResult:
    """Compare original commercial obligation against structured-only reconstruction."""
    reconstructed = reconstruct_commercial_obligation(cond)
    orig = cond.original_obligation or ""
    drifts: list[DriftCategory] = []
    details: list[str] = []

    orig_nums = {n.replace(",", "") for n in _NUM_RE.findall(orig)}
    if orig_nums and cond.threshold is None and cond.normalized_threshold is None and not cond.deadline:
        drifts.append(DriftCategory.MISSING_NUMERICAL_THRESHOLD)
        details.append(f"Source contains threshold number(s) {sorted(orig_nums)} absent from structured condition.")

    orig_units = {u.lower() for u in _UNIT_RE.findall(orig)}
    if orig_units and not cond.measurement_unit and not cond.deadline:
        drifts.append(DriftCategory.MISSING_UNIT)
        details.append(f"Source unit(s) {sorted(orig_units)} missing from structured commercial condition.")

    if _GTE_CUES.search(orig) and cond.operator in {ComparisonOperator.EQ, ComparisonOperator.LT, ComparisonOperator.LTE}:
        drifts.append(DriftCategory.CHANGED_OPERATOR)
        details.append(f"Source specifies minimum/>= threshold, structured operator is '{cond.operator.value}'.")

    if _NEGATION_RE.search(orig) and "not" not in reconstructed.lower():
        drifts.append(DriftCategory.LOST_NEGATION)
        details.append("Source contains negation/prohibition missing from commercial reconstruction.")

    if _EXCEPTION_RE.search(orig) and not cond.exceptions:
        drifts.append(DriftCategory.MISSING_EXCEPTION)
        details.append("Source states commercial/warranty exception absent from structured exceptions.")

    if _CONDITION_RE.search(orig) and cond.logical_condition_tree is None and not cond.exceptions:
        drifts.append(DriftCategory.MISSING_CONDITION)
        details.append("Source states applicability condition absent from structured tree.")

    if _DEADLINE_RE.search(orig) and not cond.deadline:
        drifts.append(DriftCategory.MISSING_DEADLINE_QUALIFIER)
        details.append("Source states deadline qualifier missing from structured condition.")

    if _CONSEQUENCE_RE.search(orig) and not cond.consequence_of_noncompliance:
        drifts.append(DriftCategory.MISSING_CONSEQUENCE)
        details.append("Source states rejection/penalty/forfeiture consequence absent from structured condition.")

    if _OR_LOGIC_RE.search(orig) and (cond.logical_condition_tree is None or cond.logical_condition_tree.node_type != "or"):
        drifts.append(DriftCategory.INCORRECT_BOOLEAN_LOGIC)
        details.append("Source expresses OR alternative absent from structured logical_condition_tree.")

    if _PURCHASER_ACTOR_RE.search(orig) and "purchaser" not in (cond.responsible_party or "").lower():
        drifts.append(DriftCategory.MISSING_RESPONSIBLE_PARTY)
        details.append("Source obligates Purchaser/Owner, but structured responsible_party drifted to Bidder.")

    if _MANDATORY_CUES.search(orig) and not _NEGATION_RE.search(orig) and cond.criticality.value == "low":
        drifts.append(DriftCategory.CHANGED_MODALITY)
        details.append("Mandatory commercial obligation downgraded to low criticality.")

    return ReconstructionResult(
        requirement_id=cond.condition_id,
        claim_kind="commercial",
        parameter_or_category=cond.category.value,
        original_wording=orig,
        reconstructed_text=reconstructed,
        drifts=drifts,
        drift_details=details,
        passed_deterministic_check=len(drifts) == 0,
    )


def check_semantic_equivalence_advisory(
    result: ReconstructionResult,
    *,
    provider: object | None = None,
    external_data_authorized: bool = False,
) -> ReconstructionResult:
    """Optionally attach an advisory semantic-equivalence check; never treated as mathematical proof."""
    if provider is None or result.passed_deterministic_check:
        return result
    try:
        from pydantic import BaseModel
        from axiom.providers.base import ProviderRequest

        class _SemEquiv(BaseModel):
            meaning_equivalent: bool
            rationale: str

        req = ProviderRequest(
            prompt_id="zero_loss_semantic_equivalence_advisory",
            prompt_version="v1.0",
            system_instruction=(
                "Compare two engineering/commercial clauses. Return whether all obligations, "
                "thresholds, negations, deadlines, and exceptions are semantically preserved."
            ),
            untrusted_context_block=(
                f"ORIGINAL:\n{result.original_wording}\n\n"
                f"RECONSTRUCTED:\n{result.reconstructed_text}"
            ),
            response_model=_SemEquiv,
            timeout_seconds=10.0,
            external_data_authorized=external_data_authorized,
        )
        out = provider.generate_structured(req)  # type: ignore[attr-defined]
        parsed: _SemEquiv = out.parsed_payload
        return result.model_copy(
            update={
                "semantic_advisory_match": parsed.meaning_equivalent,
                "semantic_advisory_note": (
                    f"[Fallible advisory signal — not mathematical proof]: {parsed.rationale[:200]}"
                ),
            }
        )
    except Exception:
        return result.model_copy(
            update={
                "semantic_advisory_match": None,
                "semantic_advisory_note": "Semantic advisory comparator unavailable; deterministic drift checks govern.",
            }
        )
