"""Deterministic constraint compiler translating requirements and quantities into tracked Z3 predicates."""

from __future__ import annotations

import re
from decimal import Decimal

from axiom.compliance.models import CommercialConditionModel
from axiom.engineering.engineering_models import TrackedConstraint
from axiom.engineering.normalization import normalize_engineering_quantity
from axiom.entities.models import PumpEntityModel, PumpLifecycleClass
from axiom.entities.quantity_resolver import ReconciledQuantities
from axiom.requirements.models import ComparisonOperator, RequirementCategory, RequirementModality, TechnicalRequirementIR
from axiom.requirements.statuses import DataOriginKind, EffectiveState


_NON_PHYSICAL_INDEX_KEYS: frozenset[str] = frozenset(
    {
        "sr",
        "sr_no",
        "sl",
        "sl_no",
        "s_no",
        "row",
        "item",
        "item_no",
        "line_no",
        "tag_numbers",
        "of_item_value",
        "stage",
        "particulars",
        "reference",
        "remarks",
        "approved_makes",
        "cost_of_tender_document",
        "description",
        "requirement",
        "requirements",
        "specification",
        "specifications",
        "test_inspection",
        "parameter",
        "parameters",
        "value",
        "details",
        "notes",
        "unit",
        "equipment",
        "original_provision",
        "revised_provision",
        "date_and_time",
        "activity",
        "schedule",
        "bid_validity",
        "completion_period",
        "design_standard",
    }
)


def compile_scope_constraints(
    *,
    scope_id: str,
    technical_requirements: list[TechnicalRequirementIR],
    commercial_conditions: list[CommercialConditionModel] | None = None,
    pump: PumpEntityModel | None = None,
    reconciled_qty: ReconciledQuantities | None = None,
) -> list[TrackedConstraint]:
    """Compile engineering bounds and quantity balances per scope.

    Commercial conditions are evaluated by the compliance subsystem. The optional
    argument is retained for callers using the previous signature.
    """
    constraints: list[TrackedConstraint] = []
    idx = 0

    for req in technical_requirements:
        if req.effective_state != EffectiveState.EFFECTIVE:
            continue
        if req.category in {
            RequirementCategory.COMMERCIAL,
            RequirementCategory.ELIGIBILITY,
            RequirementCategory.SERVICE,
            RequirementCategory.DOCUMENTATION,
            RequirementCategory.MATERIALS,
        }:
            continue
        if (req.modality != RequirementModality.MANDATORY
            or req.origin_kind == DataOriginKind.EXTRACTED_OBSERVATION
            or not req.evidence_references
            or req.exceptions or req.dependencies or req.logical_expression or req.tolerance
            or req.applicability.condition_note or req.applicability.excluded_tags
            or req.associated_pump_id not in {None, scope_id}
            or req.is_custom_unseen_parameter):
            continue
        p_key = req.canonical_parameter_name
        if p_key in _NON_PHYSICAL_INDEX_KEYS or p_key.startswith(("sr_", "sl_", "item_no", "date_")):
            continue
        if req.category == RequirementCategory.TESTING_INSPECTION and not req.normalized_unit:
            continue
        # Historical/seasonal sampling logs (e.g. monthly water pH series) are observations, not conflicting equalities
        if p_key == "fluid_ph" and re.search(r"\b(?:month|date\s+of\s+sampling|minimum|maximum|average)\b", req.original_wording, re.I):
            continue
        # Multi-applicable lists (multiple test/design standards or operating range summaries) are not mutually exclusive equalities
        if p_key in {"design_standard", "applicable_standard", "operating_head_range", "fluid_characteristics", "fluid_type"}:
            continue
        unit = normalize_engineering_quantity(
            req.original_value, req.original_unit, target_unit=req.normalized_unit
        )
        if unit.error_note or unit.ambiguous_unit_note:
            continue
        applicability = (req.applicability.scope_kind, sorted(req.applicability.applies_to_tags))
        operating_case = req.operating_condition.model_dump_json() if req.operating_condition else ""
        unit_key = req.normalized_unit if isinstance(req.normalized_value, Decimal) else unit.canonical_unit
        var_name = str((scope_id, req.category.value, p_key, unit_key, operating_case, applicability))

        if req.lower_bound is not None and req.upper_bound is not None:
            idx += 1
            constraints.append(
                TrackedConstraint(
                    assertion_id=f"c_{idx}_{req.requirement_id[:8]}",
                    scope_id=scope_id,
                    parameter_key=p_key,
                    requirement_id=req.requirement_id,
                    description=f"{p_key} >= {req.lower_bound} ({req.original_wording[:80]})",
                    predicate_kind="bounds_gte",
                    variable_name=var_name,
                    rhs_value=req.lower_bound,
                )
            )
            idx += 1
            constraints.append(
                TrackedConstraint(
                    assertion_id=f"c_{idx}_{req.requirement_id[:8]}",
                    scope_id=scope_id,
                    parameter_key=p_key,
                    requirement_id=req.requirement_id,
                    description=f"{p_key} <= {req.upper_bound} ({req.original_wording[:80]})",
                    predicate_kind="bounds_lte",
                    variable_name=var_name,
                    rhs_value=req.upper_bound,
                )
            )
            continue

        val = req.normalized_value if isinstance(req.normalized_value, Decimal) else unit.decimal_value
        predicate = {
            ComparisonOperator.EQ: "bounds_eq",
            ComparisonOperator.GTE: "bounds_gte",
            ComparisonOperator.GT: "bounds_gt",
            ComparisonOperator.LTE: "bounds_lte",
            ComparisonOperator.LT: "bounds_lt",
            ComparisonOperator.NEQ: "bounds_neq",
        }.get(req.comparison_operator)
        if predicate is None or val is None or not val.is_finite():
            continue
        idx += 1
        constraints.append(
            TrackedConstraint(
                assertion_id=f"c_{idx}_{req.requirement_id[:8]}",
                scope_id=scope_id,
                parameter_key=p_key,
                requirement_id=req.requirement_id,
                description=f"{p_key} {req.comparison_operator.value} {val} {unit_key or ''} [{req.original_wording[:80]}]",
                predicate_kind=predicate,
                variable_name=var_name,
                rhs_value=val,
            )
        )

    # Integer duty / standby / supply balance constraints
    if pump and pump.lifecycle_classification == PumpLifecycleClass.NEW_EQUIPMENT and reconciled_qty:
        v_d = f"{scope_id}__qty_duty"
        v_s = f"{scope_id}__qty_standby"
        v_t = f"{scope_id}__qty_supply"
        for qv in (v_d, v_s, v_t):
            idx += 1
            constraints.append(
                TrackedConstraint(
                    assertion_id=f"q_{idx}_nonneg",
                    scope_id=scope_id,
                    parameter_key="quantity",
                    description=f"{qv} >= 0",
                    predicate_kind="qty_nonneg",
                    variable_name=qv,
                    rhs_value=0,
                )
            )
        if (
            reconciled_qty.operating_quantity is not None
            and reconciled_qty.standby_quantity is not None
            and reconciled_qty.total_supply_quantity is not None
        ):
            idx += 1
            constraints.append(
                TrackedConstraint(
                    assertion_id=f"q_{idx}_sum",
                    scope_id=scope_id,
                    parameter_key="quantity_balance",
                    description=f"{v_d} + {v_s} == {v_t}",
                    predicate_kind="qty_sum",
                    variable_name=v_d,
                    secondary_var=v_s,
                    group_key=v_t,
                )
            )
            for label, vname, qval in (
                ("duty_quantity", v_d, reconciled_qty.operating_quantity),
                ("standby_quantity", v_s, reconciled_qty.standby_quantity),
                ("total_supply_quantity", v_t, reconciled_qty.total_supply_quantity),
            ):
                idx += 1
                constraints.append(
                    TrackedConstraint(
                        assertion_id=f"q_{idx}_{label}",
                        scope_id=scope_id,
                        parameter_key=label,
                        description=f"{label} == {qval}",
                        predicate_kind="bounds_eq",
                        variable_name=vname,
                        rhs_value=float(qval),
                    )
                )

    return constraints
