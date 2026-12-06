"""Deterministic constraint compiler translating requirements and quantities into tracked Z3 predicates."""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from axiom.compliance.models import CommercialConditionModel
from axiom.engineering.engineering_models import TrackedConstraint
from axiom.engineering.normalization import normalize_engineering_quantity
from axiom.entities.models import PumpEntityModel, PumpLifecycleClass
from axiom.entities.quantity_resolver import ReconciledQuantities
from axiom.requirements.models import ComparisonOperator, RequirementCategory, RequirementModality, TechnicalRequirementIR
from axiom.requirements.statuses import EffectiveState


def _float_val(req: TechnicalRequirementIR) -> float | None:
    if isinstance(req.normalized_value, Decimal):
        return float(req.normalized_value)
    conv = normalize_engineering_quantity(req.original_value, req.original_unit, target_unit=req.normalized_unit)
    if conv.decimal_value is not None:
        return float(conv.decimal_value)
    return None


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
    """Compile linear real bounds, integer quantity balances, and exclusive categoricals per scope."""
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
        if req.effective_state != EffectiveState.EFFECTIVE or req.modality == RequirementModality.INFORMATIONAL:
            continue
        p_key = req.canonical_parameter_name
        if p_key in _NON_PHYSICAL_INDEX_KEYS or p_key.startswith(("sr_", "sl_", "item_no", "date_")):
            continue
        if req.category == RequirementCategory.TESTING_INSPECTION and not req.normalized_unit:
            continue
        # Historical/seasonal sampling logs (e.g. monthly water pH series) are observations, not conflicting equalities
        if p_key == "fluid_ph" and re.search(r"\b(?:month|date\s+of\s+sampling|minimum|maximum|average)\b", req.original_wording, re.I):
            continue
        # Unitless custom free-text rows or time-window schedules are not Z3 engineering quantity bounds
        if req.is_custom_unseen_parameter and (
            not req.normalized_unit and not req.original_unit
            or str(req.original_unit or "").lower() in {"hrs", "hours", "days", "weeks", "months", "years"}
        ):
            continue
        # Multi-applicable lists (multiple test/design standards or operating range summaries) are not mutually exclusive equalities
        if p_key in {"design_standard", "applicable_standard", "operating_head_range", "fluid_characteristics", "fluid_type"}:
            continue
        var_name = f"{scope_id}__{p_key}"

        if req.lower_bound is not None and req.upper_bound is not None:
            idx += 1
            constraints.append(
                TrackedConstraint(
                    assertion_id=f"c_{idx}_{req.requirement_id[:8]}",
                    scope_id=scope_id,
                    parameter_key=p_key,
                    requirement_id=req.requirement_id,
                    description=f"{p_key} >= {float(req.lower_bound)} ({req.original_wording[:80]})",
                    predicate_kind="bounds_gte",
                    variable_name=var_name,
                    rhs_value=float(req.lower_bound),
                )
            )
            idx += 1
            constraints.append(
                TrackedConstraint(
                    assertion_id=f"c_{idx}_{req.requirement_id[:8]}",
                    scope_id=scope_id,
                    parameter_key=p_key,
                    requirement_id=req.requirement_id,
                    description=f"{p_key} <= {float(req.upper_bound)} ({req.original_wording[:80]})",
                    predicate_kind="bounds_lte",
                    variable_name=var_name,
                    rhs_value=float(req.upper_bound),
                )
            )
            continue

        val = _float_val(req)
        if val is not None:
            if req.comparison_operator in {ComparisonOperator.GTE, ComparisonOperator.GT}:
                pk = "bounds_gte"
                rhs = val + (1e-4 if req.comparison_operator == ComparisonOperator.GT else 0.0)
            elif req.comparison_operator in {ComparisonOperator.LTE, ComparisonOperator.LT}:
                pk = "bounds_lte"
                rhs = val - (1e-4 if req.comparison_operator == ComparisonOperator.LT else 0.0)
            else:
                pk = "bounds_eq"
                rhs = val
            idx += 1
            constraints.append(
                TrackedConstraint(
                    assertion_id=f"c_{idx}_{req.requirement_id[:8]}",
                    scope_id=scope_id,
                    parameter_key=p_key,
                    requirement_id=req.requirement_id,
                    description=f"{p_key} {req.comparison_operator.value} {rhs} [{req.original_wording[:80]}]",
                    predicate_kind=pk,
                    variable_name=var_name,
                    rhs_value=rhs,
                )
            )

        # Exclusive categorical specifications (materials, voltage codes, etc.)
        if p_key in {"casing_material", "impeller_material", "shaft_material"} and req.original_value.strip():
            idx += 1
            constraints.append(
                TrackedConstraint(
                    assertion_id=f"c_{idx}_{req.requirement_id[:8]}",
                    scope_id=scope_id,
                    parameter_key=p_key,
                    requirement_id=req.requirement_id,
                    description=f"{p_key} == '{req.original_value.strip()}'",
                    predicate_kind="exclusive_value",
                    variable_name=var_name,
                    rhs_value=req.original_value.strip().lower(),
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

    # Mandatory commercial numeric bounds & exclusivity
    if commercial_conditions:
        by_cat: dict[str, list[CommercialConditionModel]] = defaultdict(list)
        for c in commercial_conditions:
            if c.effective_state == EffectiveState.EFFECTIVE and c.criticality.value in {"dealbreaker", "high"}:
                by_cat[c.category.value].append(c)

        for cat_key, group in sorted(by_cat.items()):
            # 'arbitrary_custom' collects heterogeneous commercial clauses; they do not share one single numeric variable
            if cat_key == "arbitrary_custom":
                continue
            for cond in group:
                if cond.threshold is None:
                    continue
                val_dec = cond.normalized_threshold
                if val_dec is None:
                    val_dec = normalize_engineering_quantity(str(cond.threshold), cond.measurement_unit).decimal_value
                if val_dec is None:
                    continue
                fval = float(val_dec)
                var_name = f"comm__{cat_key}"
                if cond.operator in {ComparisonOperator.GTE, ComparisonOperator.GT}:
                    pk = "bounds_gte"
                elif cond.operator in {ComparisonOperator.LTE, ComparisonOperator.LT}:
                    pk = "bounds_lte"
                else:
                    pk = "bounds_eq"
                idx += 1
                constraints.append(
                    TrackedConstraint(
                        assertion_id=f"cm_{idx}_{cond.condition_id[:8]}",
                        scope_id=scope_id,
                        parameter_key=cat_key,
                        requirement_id=cond.condition_id,
                        description=f"Commercial {cat_key} {cond.operator.value} {fval} ({cond.original_obligation[:80]})",
                        predicate_kind=pk,
                        variable_name=var_name,
                        rhs_value=fval,
                    )
                )

    return constraints
