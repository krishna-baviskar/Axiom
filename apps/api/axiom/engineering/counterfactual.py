"""Isolated hypothetical scenario counterfactual engine leaving tender facts immutable."""

from __future__ import annotations

import uuid
from decimal import Decimal

from axiom.engineering.engineering_models import (
    CounterfactualOutcome,
    CounterfactualRequest,
    FindingCategory,
    ProofFinding,
)
from axiom.engineering.fluid import validate_fluid_properties
from axiom.engineering.hydraulic import validate_pump_hydraulics
from axiom.engineering.models import DerivedEngineeringCalculation, HypotheticalSimulation
from axiom.engineering.operating_points import check_operating_case_compatibility
from axiom.engineering.proof_registry import get_rule_metadata
from axiom.entities.models import PumpEntityModel
from axiom.entities.quantity_resolver import ReconciledQuantities
from axiom.requirements.models import (
    ComparisonOperator,
    ParameterValueType,
    RequirementCategory,
    TechnicalRequirementIR,
)
from axiom.requirements.statuses import DataOriginKind, EffectiveState

_GRAVITY = Decimal("9.80665")


def simulate_counterfactual_scenario(
    *,
    tender_id: str,
    pump: PumpEntityModel | None,
    base_requirements: list[TechnicalRequirementIR],
    base_reconciled_qty: ReconciledQuantities | None,
    base_findings: list[ProofFinding],
    request: CounterfactualRequest,
) -> CounterfactualOutcome:
    """Compute feasibility boundaries and what-if hydraulic checks without altering extracted tender facts."""
    pump_id = pump.pump_id if pump else request.pump_id
    pump_tag = (
        pump.equipment_tags[0]
        if (pump and pump.equipment_tags)
        else (pump.original_names[0] if (pump and pump.original_names) else (pump_id or "simulated_pump"))
    )

    # Clone requirements cleanly so caller/DB tender facts are NEVER mutated
    sim_reqs: list[TechnicalRequirementIR] = [r.model_copy(deep=True) for r in base_requirements]

    overrides_map: list[tuple[str, Decimal | None, str, RequirementCategory]] = [
        ("rated_flow", request.flow_m3h, "m^3/h", RequirementCategory.HYDRAULIC),
        ("differential_head", request.head_m, "m", RequirementCategory.HYDRAULIC),
        ("motor_power", request.motor_power_kw, "kW", RequirementCategory.DRIVER_ELECTRICAL),
        ("efficiency", request.efficiency_pct, "%", RequirementCategory.HYDRAULIC),
        ("fluid_density", request.density_kg_m3, "kg/m^3", RequirementCategory.FLUID_PROPERTIES),
    ]
    overrides_applied: dict[str, str] = {}

    for param_key, override_val, unit_str, cat in overrides_map:
        if override_val is None:
            continue
        overrides_applied[param_key] = f"{override_val} {unit_str}"
        existing = [r for r in sim_reqs if r.effective_state == EffectiveState.EFFECTIVE and r.canonical_parameter_name == param_key]
        if existing:
            for item in existing:
                item.original_value = str(override_val)
                item.original_unit = unit_str
                item.normalized_value = override_val
                item.normalized_unit = unit_str
                item.original_wording = f"[Hypothetical Override] {param_key} = {override_val} {unit_str}"
        else:
            sim_reqs.append(
                TechnicalRequirementIR(
                    requirement_id=f"sim-{param_key}-{uuid.uuid4().hex[:8]}",
                    tender_id=tender_id,
                    associated_pump_id=pump_id,
                    project_scope="pump" if pump_id else "project_wide",
                    category=cat,
                    canonical_parameter_name=param_key,
                    original_wording=f"[Hypothetical Override] {param_key} = {override_val} {unit_str}",
                    original_value=str(override_val),
                    original_unit=unit_str,
                    normalized_value=override_val,
                    normalized_unit=unit_str,
                    value_type=ParameterValueType.SCALAR,
                    comparison_operator=ComparisonOperator.EQ,
                    origin_kind=DataOriginKind.RESOLVED_EFFECTIVE_REQUIREMENT,
                )
            )

    rho, fl_findings = validate_fluid_properties(pump_id=pump_id, pump_tag=pump_tag, requirements=sim_reqs)
    compat, q_val, h_val, cases, op_findings, used_ids = check_operating_case_compatibility(
        pump_id=pump_id,
        pump_tag=pump_tag,
        requirements=sim_reqs,
    )
    summary, hyd_calcs, hyd_findings = validate_pump_hydraulics(
        tender_id=tender_id,
        pump_id=pump_id,
        pump_tag=pump_tag,
        requirements=sim_reqs,
        rated_flow_m3h=q_val,
        rated_head_m=h_val,
        density_kg_m3=rho,
        cases_compatible=compat,
        cases_present=cases,
        case_req_ids=used_ids,
    )

    sim_findings: list[ProofFinding] = [*fl_findings, *op_findings, *hyd_findings]

    # Quantity counterfactual overrides if requested
    sim_sat = True
    duty_q = request.duty_quantity if request.duty_quantity is not None else (base_reconciled_qty.operating_quantity if base_reconciled_qty else None)
    standby_q = request.standby_quantity if request.standby_quantity is not None else (base_reconciled_qty.standby_quantity if base_reconciled_qty else None)
    total_q = request.total_supply_quantity if request.total_supply_quantity is not None else (base_reconciled_qty.total_supply_quantity if base_reconciled_qty else None)
    if any(x is not None for x in (request.duty_quantity, request.standby_quantity, request.total_supply_quantity)):
        overrides_applied["quantities"] = f"duty={duty_q}, standby={standby_q}, total={total_q}"
        if duty_q is not None and standby_q is not None and total_q is not None and (duty_q + standby_q != total_q):
            sim_sat = False
            r_qty = get_rule_metadata("ENG-QTY-001")
            sim_findings.append(
                ProofFinding(
                    finding_id=str(uuid.uuid4()),
                    rule_id=r_qty.rule_id,
                    rule_version=r_qty.rule_version,
                    pump_id=pump_id,
                    pump_tag=pump_tag,
                    finding_category=FindingCategory.DEFINITE_CONTRADICTION,
                    severity="critical",
                    title="Simulated quantity balance infeasible",
                    description=f"Hypothetical total ({total_q}) != duty ({duty_q}) + standby ({standby_q}).",
                    equation=r_qty.equation,
                    normalized_inputs={"duty": duty_q, "standby": standby_q, "total": total_q},
                    result="CONTRADICTION in simulation",
                )
            )

    if any(f.finding_category == FindingCategory.DEFINITE_CONTRADICTION for f in sim_findings):
        sim_sat = False

    # Boundary calculations: Max Flow at fixed H & P_motor, Max Head at fixed Q & P_motor
    max_flow: Decimal | None = None
    max_head: Decimal | None = None
    if summary.motor_power_kw and summary.density_kg_m3 and summary.efficiency_pct:
        eta_frac = summary.efficiency_pct / Decimal("100")
        if Decimal("0") < eta_frac <= Decimal("1") and summary.density_kg_m3 > 0:
            avail_hyd_watts = summary.motor_power_kw * eta_frac * Decimal("1000")
            if summary.rated_head_m and summary.rated_head_m > 0:
                q_max_m3s = avail_hyd_watts / (summary.density_kg_m3 * _GRAVITY * summary.rated_head_m)
                max_flow = (q_max_m3s * Decimal("3600")).quantize(Decimal("0.01"))
            if summary.rated_flow_m3h and summary.rated_flow_m3h > 0:
                q_m3s = summary.rated_flow_m3h / Decimal("3600")
                max_head = (avail_hyd_watts / (summary.density_kg_m3 * _GRAVITY * q_m3s)).quantize(Decimal("0.01"))

    # Mark all calculations cleanly as HYPOTHETICAL_SIMULATION-tagged derivations
    tagged_calcs: list[DerivedEngineeringCalculation] = []
    for c in hyd_calcs:
        tagged_calcs.append(
            c.model_copy(
                update={
                    "calculation_name": f"[SIMULATED] {c.calculation_name}",
                    "explicit_assumptions": {"counterfactual_overrides": overrides_applied},
                }
            )
        )

    base_titles = {f.title for f in base_findings if f.finding_category == FindingCategory.DEFINITE_CONTRADICTION}
    sim_titles = {f.title for f in sim_findings if f.finding_category == FindingCategory.DEFINITE_CONTRADICTION}

    simulation = HypotheticalSimulation(
        simulation_id=str(uuid.uuid4()),
        tender_id=tender_id,
        pump_id=pump_id,
        origin_kind=DataOriginKind.HYPOTHETICAL_SIMULATION,
        scenario_name=request.scenario_name,
        overrides=overrides_applied,
        derived_calculations=tagged_calcs,
        conflicts_resolved=sorted(base_titles - sim_titles),
        conflicts_introduced=sorted(sim_titles - base_titles),
    )
    return CounterfactualOutcome(
        simulation=simulation,
        max_flow_at_fixed_head_and_power_m3h=max_flow,
        max_head_at_fixed_flow_and_power_m=max_head,
        required_shaft_power_kw=summary.shaft_power_kw,
        required_hydraulic_power_kw=summary.hydraulic_power_kw,
        solver_satisfiable=sim_sat,
        remaining_findings=sim_findings,
    )
