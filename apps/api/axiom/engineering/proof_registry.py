"""Versioned deterministic engineering rule metadata registry."""

from __future__ import annotations

from axiom.engineering.engineering_models import RuleMetadata

PROOF_RULES: dict[str, RuleMetadata] = {
    "ENG-HYD-001": RuleMetadata(
        rule_id="ENG-HYD-001",
        rule_version="1.0.0",
        title="Hydraulic & Shaft Power Calculation and Motor Adequacy",
        domain="hydraulic",
        equation="P_hyd(kW) = rho * g * (Q_m3h / 3600) * H / 1000; P_shaft(kW) = P_hyd / eta",
        applicability="Steady-state rated/operating point when Q, H, density, and/or efficiency are stated.",
    ),
    "ENG-HYD-002": RuleMetadata(
        rule_id="ENG-HYD-002",
        rule_version="1.0.0",
        title="Efficiency Physical Bounds Check",
        domain="hydraulic",
        equation="0 < eta <= 100%",
        applicability="Pump hydraulic efficiency requirement.",
    ),
    "ENG-HYD-003": RuleMetadata(
        rule_id="ENG-HYD-003",
        rule_version="1.0.0",
        title="NPSHa vs NPSHr Cavitation Feasibility Check",
        domain="hydraulic",
        equation="NPSHa > NPSHr (margin >= 0.5 m recommended)",
        applicability="Valid when NPSHa and NPSHr belong to compatible operating flow cases.",
    ),
    "ENG-HYD-004": RuleMetadata(
        rule_id="ENG-HYD-004",
        rule_version="1.0.0",
        title="Operating Flow & Case Consistency Check",
        domain="operating_points",
        equation="Q_min <= Q_normal <= Q_rated <= Q_max",
        applicability="Applies across stated pump flow boundaries on compatible operating cases.",
    ),
    "ENG-HYD-005": RuleMetadata(
        rule_id="ENG-HYD-005",
        rule_version="1.0.0",
        title="Pressure-to-Head Density Gate",
        domain="hydraulic",
        equation="H = dP / (rho * g)",
        applicability="Requires stated fluid density or explicit reference convention.",
    ),
    "ENG-OP-001": RuleMetadata(
        rule_id="ENG-OP-001",
        rule_version="1.0.0",
        title="Incompatible Operating Case Cross-Combination Guard",
        domain="operating_points",
        equation="case(Q) == case(H) before computing hydraulic demand",
        applicability="Prevents silently combining rated/shutoff/runout values.",
    ),
    "ENG-FLU-001": RuleMetadata(
        rule_id="ENG-FLU-001",
        rule_version="1.0.0",
        title="Fluid Density & Pumping Temperature Consistency",
        domain="fluid",
        equation="rho > 0; T_pumping <= T_design",
        applicability="Pumped liquid thermal and physical property limits.",
    ),
    "ENG-ELC-001": RuleMetadata(
        rule_id="ENG-ELC-001",
        rule_version="1.0.0",
        title="Electrical Supply Compatibility & Synchronous Speed Check",
        domain="electrical",
        equation="N_sync(2-pole) = 60 * f; V_a == V_b; f_a == f_b",
        applicability="Motor driver voltage, frequency, and speed limits.",
    ),
    "ENG-MEC-001": RuleMetadata(
        rule_id="ENG-MEC-001",
        rule_version="1.0.0",
        title="Casing Pressure Rating vs Discharge Pressure & Material Consistency",
        domain="mechanical",
        equation="P_design >= P_discharge_max; single effective material per wetted component",
        applicability="Mechanical pressure containment and material of construction.",
    ),
    "ENG-MEC-002": RuleMetadata(
        rule_id="ENG-MEC-002",
        rule_version="1.0.0",
        title="Material & Standard Compatibility Advisory",
        domain="mechanical",
        equation="Advisory heuristic cross-check (non-authoritative)",
        applicability="Advisory only unless complete metallurgical corrosion database provided.",
    ),
    "ENG-QTY-001": RuleMetadata(
        rule_id="ENG-QTY-001",
        rule_version="1.0.0",
        title="Supply, Duty, Standby & BOQ Quantity Consistency",
        domain="quantities",
        equation="Q_supply == Q_duty + Q_standby; exclude existing/dismantle",
        applicability="Pump entity supply vs operating configuration reconciliation.",
    ),
    "ENG-Z3-001": RuleMetadata(
        rule_id="ENG-Z3-001",
        rule_version="1.0.0",
        title="Z3 Discrete & Linear Constraint Contradiction Proof",
        domain="solver",
        equation="SMT satisfiability + unsat_core / subset-minimal shrinking",
        applicability="Min/max bounds, quantities, date ordering, and exclusive mandatory rules.",
    ),
}


def get_rule_metadata(rule_id: str) -> RuleMetadata:
    return PROOF_RULES[rule_id]
