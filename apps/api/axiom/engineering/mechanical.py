"""Mechanical pressure containment, contradictory materials, and advisory compatibility checks."""

from __future__ import annotations

import uuid
from decimal import Decimal

from axiom.engineering.engineering_models import FindingCategory, ProofFinding
from axiom.engineering.normalization import normalize_engineering_quantity
from axiom.engineering.proof_registry import get_rule_metadata
from axiom.requirements.models import TechnicalRequirementIR
from axiom.requirements.statuses import EffectiveState


def _norm_mat(raw: str) -> str:
    low = raw.lower().strip()
    if any(tok in low for tok in ("ss316", "ss 316", "cf8m", "316l")):
        return "austenitic_ss316"
    if any(tok in low for tok in ("duplex", "cd4mcu", "2205", "super duplex")):
        return "duplex_stainless"
    if any(tok in low for tok in ("carbon steel", "wcb", "a216")):
        return "carbon_steel"
    if any(tok in low for tok in ("cast iron", "gg25", "ductile iron", "sg iron")):
        return "cast_iron"
    if any(tok in low for tok in ("high chrome", "ni-hard", "a05", "cr27")):
        return "high_chrome_iron"
    return " ".join(low.split())


def validate_mechanical_and_materials(
    *,
    pump_id: str | None,
    pump_tag: str,
    requirements: list[TechnicalRequirementIR],
) -> list[ProofFinding]:
    """Validate casing pressure limits, material contradictions, and strictly advisory corrosion warnings."""
    findings: list[ProofFinding] = []
    active = [r for r in requirements if r.effective_state == EffectiveState.EFFECTIVE]
    r_mec1 = get_rule_metadata("ENG-MEC-001")
    r_mec2 = get_rule_metadata("ENG-MEC-002")

    # 1. Material contradictions across identical component on identical scope
    for mat_key in ("casing_material", "impeller_material", "shaft_material"):
        m_reqs = [r for r in active if r.canonical_parameter_name == mat_key]
        norms = {(_norm_mat(r.original_value), r.original_value): r for r in m_reqs if r.original_value.strip()}
        norm_families = {_norm_mat(r.original_value) for r in m_reqs if r.original_value.strip()}
        if len(norm_families) > 1:
            findings.append(
                ProofFinding(
                    finding_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"mec:mat:{pump_tag}:{mat_key}")),
                    rule_id=r_mec1.rule_id,
                    rule_version=r_mec1.rule_version,
                    pump_id=pump_id,
                    pump_tag=pump_tag,
                    finding_category=FindingCategory.DEFINITE_CONTRADICTION,
                    severity="high",
                    title=f"Contradictory {mat_key.replace('_', ' ')} specifications on {pump_tag}",
                    description=f"Incompatible effective materials specified: {[r.original_value for r in m_reqs]}.",
                    input_requirement_ids=[r.requirement_id for r in m_reqs],
                    equation="Single effective metallurgy per wetted component",
                    normalized_inputs={mat_key: [r.original_value for r in m_reqs]},
                    result="CONTRADICTION: conflicting materials",
                    suggested_clarification=f"Clarify governing {mat_key.replace('_', ' ')} between datasheet and spec.",
                )
            )

    # 2. Design pressure < discharge / working pressure contradiction
    dp_req = next((r for r in active if r.canonical_parameter_name == "design_pressure"), None)
    dis_req = next((r for r in active if r.canonical_parameter_name == "differential_pressure"), None)
    if dp_req and dis_req:
        dp_bar = normalize_engineering_quantity(dp_req.original_value, dp_req.original_unit, target_unit="bar").decimal_value
        dis_bar = normalize_engineering_quantity(dis_req.original_value, dis_req.original_unit, target_unit="bar").decimal_value
        if dp_bar is not None and dis_bar is not None and dp_bar < dis_bar:
            findings.append(
                ProofFinding(
                    finding_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"mec:pres:{pump_tag}")),
                    rule_id=r_mec1.rule_id,
                    rule_version=r_mec1.rule_version,
                    pump_id=pump_id,
                    pump_tag=pump_tag,
                    finding_category=FindingCategory.DEFINITE_CONTRADICTION,
                    severity="critical",
                    title=f"Casing design pressure ({dp_bar} bar) < differential pressure ({dis_bar} bar) on {pump_tag}",
                    description="Pressure containment rating must exceed operating differential/discharge pressure.",
                    input_requirement_ids=[dp_req.requirement_id, dis_req.requirement_id],
                    equation="P_design >= P_discharge_max",
                    normalized_inputs={"design_pressure_bar": str(dp_bar), "differential_pressure_bar": str(dis_bar)},
                    result="CONTRADICTION: pressure rating exceeded",
                )
            )

    # 3. Advisory-only material vs fluid / standard warning (explicitly non-authoritative per spec!)
    fluid_req = next((r for r in active if r.canonical_parameter_name == "fluid_type"), None)
    casing_req = next((r for r in active if r.canonical_parameter_name == "casing_material"), None)
    if fluid_req and casing_req:
        fl = fluid_req.original_value.lower()
        mat = _norm_mat(casing_req.original_value)
        if any(chem in fl for chem in ("seawater", "brine", "acid", "chloride", "caustic")) and mat in {
            "carbon_steel",
            "cast_iron",
        }:
            findings.append(
                ProofFinding(
                    finding_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"mec:adv:{pump_tag}")),
                    rule_id=r_mec2.rule_id,
                    rule_version=r_mec2.rule_version,
                    pump_id=pump_id,
                    pump_tag=pump_tag,
                    finding_category=FindingCategory.ADVISORY,
                    severity="medium",
                    title=f"Material compatibility advisory on {pump_tag}: {casing_req.original_value} with '{fluid_req.original_value}'",
                    description=(
                        "Corrosive/saline service paired with carbon steel/cast iron warrants metallurgical review. "
                        "This is strictly advisory; corrosion compatibility depends on exact concentration, temperature, and corrosion allowance."
                    ),
                    input_requirement_ids=[fluid_req.requirement_id, casing_req.requirement_id],
                    equation=r_mec2.equation,
                    normalized_inputs={"fluid": fluid_req.original_value, "casing_material": casing_req.original_value},
                    result="ADVISORY: metallurgical review recommended",
                    applicability_limitations=[
                        "Advisory only: no complete authoritative metallurgical corrosion database attached."
                    ],
                )
            )

    return findings
