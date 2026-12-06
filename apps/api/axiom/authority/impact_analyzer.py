"""Downstream dependency and calculation impact analyzer over the relationship graph."""

from __future__ import annotations

from dataclasses import dataclass, field

from axiom.entities.relationship_graph import TenderRelationshipGraph

_PARAMETER_CALC_MAP: dict[str, list[str]] = {
    "rated_flow": ["hydraulic_power_kw", "shaft_brake_power_kw", "motor_sizing_margin", "specific_speed"],
    "minimum_flow": ["minimum_continuous_flow_margin", "recirculation_check"],
    "differential_head": ["hydraulic_power_kw", "shaft_brake_power_kw", "shutoff_pressure_mawp"],
    "npsha": ["npsh_safety_margin", "cavitation_risk_check"],
    "npshr_limit": ["npsh_safety_margin", "cavitation_risk_check"],
    "efficiency": ["shaft_brake_power_kw", "motor_sizing_margin"],
    "fluid_density": ["hydraulic_power_kw", "shaft_brake_power_kw", "flange_pressure_check"],
    "viscosity": ["viscosity_derating_factor", "shaft_brake_power_kw"],
    "design_pressure": ["casing_mawp_check", "flange_rating_check"],
    "pumping_temperature": ["seal_plan_temp_check", "flange_temp_derating"],
    "motor_power": ["motor_sizing_margin"],
    "bid_bond_emd": ["emd_financial_exposure", "eligibility_compliance"],
    "financial_eligibility": ["bidder_turnover_gate"],
    "validity_period": ["bid_submission_schedule"],
}


@dataclass(slots=True)
class ImpactReport:
    requirement_id: str
    parameter_key: str
    impacted_pump_ids: list[str] = field(default_factory=list)
    downstream_node_ids: list[str] = field(default_factory=list)
    impacted_calculations: list[str] = field(default_factory=list)


def analyze_requirement_impact(
    *,
    requirement_id: str,
    parameter_key: str,
    pump_id: str | None = None,
    graph: TenderRelationshipGraph | None = None,
) -> ImpactReport:
    """Compute affected pumps, downstream graph dependents, and physics/commercial calculations."""
    downstream: list[str] = []
    pumps: list[str] = [pump_id] if pump_id else []
    if graph is not None:
        downstream = graph.downstream_dependents(requirement_id)
    calcs = list(_PARAMETER_CALC_MAP.get(parameter_key, []))
    return ImpactReport(
        requirement_id=requirement_id,
        parameter_key=parameter_key,
        impacted_pump_ids=pumps,
        downstream_node_ids=downstream,
        impacted_calculations=calcs,
    )
