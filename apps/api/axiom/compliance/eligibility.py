"""Executable three-valued bidder eligibility evaluator over tender ASTs and ManufacturerProfile."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from axiom.compliance.condition_evaluator import evaluate_condition_ast
from axiom.compliance.condition_parser import parse_condition_ast
from axiom.compliance.criticality import (
    CRITICALITY_DISCLAIMER,
    CriticalityExplanation,
    classify_compliance_criticality,
)
from axiom.compliance.logical_ast import (
    ConditionEvaluationResult,
    ExecutableConditionNode,
    TruthValue,
)
from axiom.compliance.manufacturer_profile import ManufacturerProfile
from axiom.compliance.models import (
    CommercialCategory,
    CommercialConditionModel,
    CommercialCriticality,
)
from axiom.requirements.statuses import EffectiveState

_ELIGIBILITY_CATEGORIES = {
    CommercialCategory.FINANCIAL_ELIGIBILITY,
    CommercialCategory.TECHNICAL_EXPERIENCE,
    CommercialCategory.JOINT_VENTURE_CONSORTIUM,
    CommercialCategory.LOCAL_CONTENT,
    CommercialCategory.PENALTIES_TERMINATION,
    CommercialCategory.BID_BOND_EMD,
    CommercialCategory.EVALUATION_CRITERIA,
}


class EligibilityItemEvaluation(BaseModel):
    condition_id: str
    category: str
    criticality: CommercialCriticality
    criticality_explanation: CriticalityExplanation
    ast: ExecutableConditionNode
    evaluation: ConditionEvaluationResult
    source_document_ids: list[str] = Field(default_factory=list)
    clause_refs: list[str] = Field(default_factory=list)


class EligibilitySummary(BaseModel):
    tender_id: str
    overall_status: Literal[
        "eligible",
        "ineligible",
        "indeterminate_missing_profile_data",
    ]
    profile_present: bool
    satisfied_count: int = 0
    unsatisfied_count: int = 0
    unknown_count: int = 0
    exemptions_applied_count: int = 0
    missing_profile_inputs: list[str] = Field(default_factory=list)
    blocking_condition_ids: list[str] = Field(default_factory=list)
    items: list[EligibilityItemEvaluation] = Field(default_factory=list)
    disclaimer: str = CRITICALITY_DISCLAIMER


def evaluate_eligibility(
    *,
    tender_id: str,
    conditions: list[CommercialConditionModel],
    profile: ManufacturerProfile | None,
    reference_year: int | None = None,
) -> EligibilitySummary:
    """Compile effective conditions to executable ASTs and evaluate strictly in 3-valued logic."""
    items: list[EligibilityItemEvaluation] = []
    missing_inputs: list[str] = []
    blocking_ids: list[str] = []

    satisfied_count = 0
    unsatisfied_count = 0
    unknown_count = 0
    exemptions_applied = 0

    for cond in conditions:
        if cond.effective_state != EffectiveState.EFFECTIVE:
            continue

        crit = classify_compliance_criticality(cond)
        ast = parse_condition_ast(cond.original_obligation, condition=cond)
        eval_res = evaluate_condition_ast(
            condition_id=cond.condition_id,
            category=cond.category.value,
            original_obligation=cond.original_obligation,
            ast=ast,
            profile=profile,
            reference_year=reference_year,
        )

        if eval_res.truth_value == TruthValue.SATISFIED:
            satisfied_count += 1
        elif eval_res.truth_value == TruthValue.UNSATISFIED:
            unsatisfied_count += 1
            if (
                cond.category in _ELIGIBILITY_CATEGORIES
                or crit.criticality == CommercialCriticality.DEALBREAKER
            ):
                blocking_ids.append(cond.condition_id)
        else:
            unknown_count += 1

        if eval_res.exemption_applied:
            exemptions_applied += 1

        for missing in eval_res.missing_inputs:
            if missing not in missing_inputs:
                missing_inputs.append(missing)

        doc_ids = list(dict.fromkeys(ev.document_id for ev in cond.evidence if ev.document_id))
        clause_refs = list(
            dict.fromkeys(
                ref
                for ev in cond.evidence
                for ref in [
                    ev.coordinate.clause_ref
                    or ev.coordinate.sheet_name
                    or f"p.{ev.coordinate.page_number or '?'}"
                ]
                if ref
            )
        )
        items.append(
            EligibilityItemEvaluation(
                condition_id=cond.condition_id,
                category=cond.category.value,
                criticality=crit.criticality,
                criticality_explanation=crit,
                ast=ast,
                evaluation=eval_res,
                source_document_ids=doc_ids,
                clause_refs=clause_refs,
            )
        )

    from axiom.compliance.logical_ast import PredicateKind

    # Gate decisions on eligibility, qualification, certification/document, and dealbreaker clauses;
    # pure commercial metadata clauses (e.g. closing date announcements, LD rates) remain informational
    # unless explicitly marked as eligibility/dealbreaker/profile gates.
    gate_items = [
        item
        for item in items
        if (
            CommercialCategory(item.category) in _ELIGIBILITY_CATEGORIES
            or item.criticality == CommercialCriticality.DEALBREAKER
            or item.ast.predicate_kind
            in {
                PredicateKind.EXPERIENCE_COUNT,
                PredicateKind.CERTIFICATION_REQUIRED,
                PredicateKind.DOCUMENT_REQUIRED,
            }
        )
    ]

    if blocking_ids or any(
        item.evaluation.truth_value == TruthValue.UNSATISFIED for item in gate_items
    ):
        overall: Literal["eligible", "ineligible", "indeterminate_missing_profile_data"] = "ineligible"
    elif (
        profile is None
        or not items
        or any(item.evaluation.truth_value == TruthValue.UNKNOWN for item in gate_items)
        or (not gate_items and unknown_count > 0 and satisfied_count == 0)
    ):
        overall = "indeterminate_missing_profile_data"
    else:
        overall = "eligible"

    return EligibilitySummary(
        tender_id=tender_id,
        overall_status=overall,
        profile_present=profile is not None,
        satisfied_count=satisfied_count,
        unsatisfied_count=unsatisfied_count,
        unknown_count=unknown_count,
        exemptions_applied_count=exemptions_applied,
        missing_profile_inputs=missing_inputs,
        blocking_condition_ids=list(dict.fromkeys(blocking_ids)),
        items=items,
    )
