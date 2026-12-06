"""Electrical driver validation: voltage, frequency conflicts, synchronous RPM limits."""

from __future__ import annotations

import uuid
from decimal import Decimal

from axiom.engineering.engineering_models import FindingCategory, ProofFinding
from axiom.engineering.normalization import normalize_engineering_quantity
from axiom.engineering.proof_registry import get_rule_metadata
from axiom.requirements.models import ParameterValueType, TechnicalRequirementIR
from axiom.requirements.statuses import EffectiveState


def _dec(req: TechnicalRequirementIR, target_unit: str) -> Decimal | None:
    if req.value_type == ParameterValueType.TEXTUAL or (not req.original_unit and not req.normalized_unit):
        return None
    if isinstance(req.normalized_value, Decimal) and req.normalized_unit == target_unit:
        return req.normalized_value
    return normalize_engineering_quantity(str(req.original_value), req.original_unit, target_unit=target_unit).decimal_value


def validate_electrical_constraints(
    *,
    pump_id: str | None,
    pump_tag: str,
    requirements: list[TechnicalRequirementIR],
) -> list[ProofFinding]:
    """Check motor voltage/frequency conflicts and physical 2-pole synchronous speed limits."""
    findings: list[ProofFinding] = []
    active = [r for r in requirements if r.effective_state == EffectiveState.EFFECTIVE]
    rule = get_rule_metadata("ENG-ELC-001")

    volt_reqs = [r for r in active if r.canonical_parameter_name == "motor_voltage"]
    pump_volt_reqs = [r for r in volt_reqs if r.project_scope == "pump" and _dec(r, "V") is not None]
    if pump_volt_reqs:
        volt_reqs = pump_volt_reqs
    freq_reqs = [r for r in active if r.canonical_parameter_name == "motor_frequency"]
    speed_reqs = [r for r in active if r.canonical_parameter_name == "rotational_speed"]
    has_vfd = any(r.canonical_parameter_name == "starting_method" and "vfd" in str(r.original_value).lower() for r in active)

    volt_vals = [(r, _dec(r, "V")) for r in volt_reqs]
    unique_v = sorted({v for _, v in volt_vals if v is not None})
    if len(unique_v) > 1:
        findings.append(
            ProofFinding(
                finding_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"elc:volt:{pump_tag}:{unique_v}")),
                rule_id=rule.rule_id,
                rule_version=rule.rule_version,
                pump_id=pump_id,
                pump_tag=pump_tag,
                finding_category=FindingCategory.DEFINITE_CONTRADICTION,
                severity="critical",
                title=f"Incompatible supply voltages on {pump_tag}: {unique_v} V",
                description=f"Multiple distinct effective motor supply voltages ({unique_v} V) specified for single scope.",
                input_requirement_ids=[r.requirement_id for r, _ in volt_vals],
                equation="V_a == V_b",
                normalized_inputs={"voltages_V": [str(v) for v in unique_v]},
                result="CONTRADICTION: conflicting motor voltages",
                suggested_clarification="Confirm single governing supply voltage for driver motor.",
            )
        )

    freq_vals = [(r, _dec(r, "Hz")) for r in freq_reqs]
    unique_f = sorted({f for _, f in freq_vals if f is not None})
    if len(unique_f) > 1:
        findings.append(
            ProofFinding(
                finding_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"elc:freq:{pump_tag}:{unique_f}")),
                rule_id=rule.rule_id,
                rule_version=rule.rule_version,
                pump_id=pump_id,
                pump_tag=pump_tag,
                finding_category=FindingCategory.DEFINITE_CONTRADICTION,
                severity="critical",
                title=f"Incompatible supply frequencies on {pump_tag}: {unique_f} Hz",
                description=f"Both {unique_f} Hz are marked effective for the same motor.",
                input_requirement_ids=[r.requirement_id for r, _ in freq_vals],
                equation="f_a == f_b",
                normalized_inputs={"frequencies_Hz": [str(f) for f in unique_f]},
                result="CONTRADICTION: conflicting frequencies",
            )
        )

    if len(unique_f) == 1 and speed_reqs and not has_vfd:
        grid_f = unique_f[0]
        max_sync = Decimal("60") * grid_f
        for sr in speed_reqs:
            rpm = _dec(sr, "RPM")
            if rpm is not None and rpm > (max_sync * Decimal("1.02")):
                findings.append(
                    ProofFinding(
                        finding_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"elc:rpm:{sr.requirement_id}")),
                        rule_id=rule.rule_id,
                        rule_version=rule.rule_version,
                        pump_id=pump_id,
                        pump_tag=pump_tag,
                        finding_category=FindingCategory.ENGINEERING_CONCERN,
                        severity="high",
                        title=f"Rotational speed ({rpm} RPM) exceeds {grid_f} Hz 2-pole synchronous speed ({max_sync} RPM)",
                        description="Direct-online induction motor cannot exceed 2-pole synchronous speed without gearbox or VFD.",
                        input_requirement_ids=[sr.requirement_id, *[r.requirement_id for r, _ in freq_vals]],
                        equation=rule.equation,
                        normalized_inputs={"rpm": str(rpm), "frequency_Hz": str(grid_f)},
                        result=f"CONCERN: {rpm} RPM > {max_sync} RPM",
                        applicability_limitations=["Assumes direct-drive induction motor without VFD/gearbox."],
                        suggested_clarification="Confirm whether high-speed VFD or integral gearbox is required.",
                    )
                )

    return findings
