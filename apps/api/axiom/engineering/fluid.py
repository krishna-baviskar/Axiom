"""Fluid physical property checks: density/SG bounds, temperature limits, and viscosity advisories."""

from __future__ import annotations

import uuid
from decimal import Decimal

from axiom.engineering.engineering_models import FindingCategory, ProofFinding
from axiom.engineering.normalization import normalize_engineering_quantity
from axiom.engineering.proof_registry import get_rule_metadata
from axiom.requirements.models import TechnicalRequirementIR
from axiom.requirements.statuses import EffectiveState


def _get_decimal(req: TechnicalRequirementIR, target_unit: str | None = None) -> Decimal | None:
    if isinstance(req.normalized_value, Decimal) and (target_unit is None or req.normalized_unit == target_unit):
        return req.normalized_value
    conv = normalize_engineering_quantity(str(req.original_value), req.original_unit, target_unit=target_unit)
    return conv.decimal_value


def validate_fluid_properties(
    *,
    pump_id: str | None,
    pump_tag: str,
    requirements: list[TechnicalRequirementIR],
) -> tuple[Decimal | None, list[ProofFinding]]:
    """Validate fluid density, viscosity, and pumping temperature without guessing missing values."""
    findings: list[ProofFinding] = []
    density_kg_m3: Decimal | None = None
    rule = get_rule_metadata("ENG-FLU-001")

    active = [r for r in requirements if r.effective_state == EffectiveState.EFFECTIVE]
    for r in active:
        key = r.canonical_parameter_name
        ev_ids = [ev.evidence_id for ev in r.evidence_references]
        if key == "fluid_density":
            if r.original_unit and r.original_unit.strip():
                val = _get_decimal(r, "kg/m^3")
            else:
                # Dimensionless Specific Gravity (SG) relative to water at 4 C (1000 kg/m^3)
                sg = _get_decimal(r, None)
                val = (sg * Decimal("1000")) if sg is not None and sg < Decimal("25") else sg
            if val is not None:
                if val <= 0:
                    findings.append(
                        ProofFinding(
                            finding_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"flu:rho:{r.requirement_id}")),
                            rule_id=rule.rule_id,
                            rule_version=rule.rule_version,
                            pump_id=pump_id,
                            pump_tag=pump_tag,
                            finding_category=FindingCategory.DEFINITE_CONTRADICTION,
                            severity="critical",
                            title=f"Non-positive fluid density for {pump_tag}",
                            description=f"Stated density evaluates to {val} kg/m^3, which is physically impossible.",
                            input_requirement_ids=[r.requirement_id],
                            supporting_evidence_ids=ev_ids,
                            equation="rho > 0 kg/m^3",
                            normalized_inputs={"density_kg_m3": str(val)},
                            result="CONTRADICTION: density <= 0",
                            suggested_clarification="Clarify fluid specific gravity / density unit on datasheet.",
                        )
                    )
                elif val < Decimal("200") or val > Decimal("3000"):
                    findings.append(
                        ProofFinding(
                            finding_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"flu:rho_range:{r.requirement_id}")),
                            rule_id=rule.rule_id,
                            rule_version=rule.rule_version,
                            pump_id=pump_id,
                            pump_tag=pump_tag,
                            finding_category=FindingCategory.ENGINEERING_CONCERN,
                            severity="medium",
                            title=f"Unusual fluid density ({val} kg/m^3) on {pump_tag}",
                            description="Stated liquid density falls outside typical 200-3000 kg/m^3 industrial pump range.",
                            input_requirement_ids=[r.requirement_id],
                            supporting_evidence_ids=ev_ids,
                            equation="200 <= rho <= 3000 kg/m^3 typical check",
                            normalized_inputs={"density_kg_m3": str(val)},
                            result=f"CONCERN: {val} kg/m^3",
                            suggested_clarification="Confirm fluid density vs specific gravity units.",
                        )
                    )
                if val > 0:
                    density_kg_m3 = val

        elif key == "viscosity":
            visc_cp = _get_decimal(r, "cP")
            if visc_cp is not None and visc_cp > Decimal("300"):
                findings.append(
                    ProofFinding(
                        finding_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"flu:visc:{r.requirement_id}")),
                        rule_id=rule.rule_id,
                        rule_version=rule.rule_version,
                        pump_id=pump_id,
                        pump_tag=pump_tag,
                        finding_category=FindingCategory.ADVISORY,
                        severity="medium",
                        title=f"High viscosity ({visc_cp} cP) requires HI correction advisory on {pump_tag}",
                        description="Centrifugal pump performance & power require Hydraulic Institute viscosity derating curves above 300 cP.",
                        input_requirement_ids=[r.requirement_id],
                        supporting_evidence_ids=ev_ids,
                        equation="HI B1.4 viscosity derating threshold",
                        normalized_inputs={"viscosity_cp": str(visc_cp)},
                        result="ADVISORY: viscosity derating required",
                        applicability_limitations=["Exact derating requires OEM water-test curve data."],
                    )
                )

        elif key == "pumping_temperature":
            temp_c = _get_decimal(r, "degC")
            if temp_c is not None and temp_c < Decimal("-273.15"):
                findings.append(
                    ProofFinding(
                        finding_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"flu:temp_abs:{r.requirement_id}")),
                        rule_id=rule.rule_id,
                        rule_version=rule.rule_version,
                        pump_id=pump_id,
                        pump_tag=pump_tag,
                        finding_category=FindingCategory.DEFINITE_CONTRADICTION,
                        severity="critical",
                        title=f"Below absolute zero pumping temperature ({temp_c} C) on {pump_tag}",
                        description="Stated temperature violates physical thermodynamic minimum (-273.15 degC).",
                        input_requirement_ids=[r.requirement_id],
                        supporting_evidence_ids=ev_ids,
                        equation="T >= -273.15 degC",
                        normalized_inputs={"pumping_temp_degC": str(temp_c)},
                        result="CONTRADICTION: below absolute zero",
                    )
                )

    return (density_kg_m3, findings)
