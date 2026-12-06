"""Deterministic hydraulic, shaft power, efficiency, NPSH, and motor adequacy proofs."""

from __future__ import annotations

import uuid
from decimal import Decimal

from axiom.engineering.engineering_models import (
    FindingCategory,
    OperatingPointSummary,
    ProofFinding,
)
from axiom.engineering.models import DerivedEngineeringCalculation
from axiom.engineering.normalization import normalize_engineering_quantity
from axiom.engineering.proof_registry import get_rule_metadata
from axiom.requirements.models import TechnicalRequirementIR
from axiom.requirements.statuses import DataOriginKind, EffectiveState

_GRAVITY = Decimal("9.80665")


def _dec(req: TechnicalRequirementIR, target_unit: str) -> Decimal | None:
    if isinstance(req.normalized_value, Decimal) and req.normalized_unit == target_unit:
        return req.normalized_value
    return normalize_engineering_quantity(str(req.original_value), req.original_unit, target_unit=target_unit).decimal_value


def validate_pump_hydraulics(
    *,
    tender_id: str,
    pump_id: str | None,
    pump_tag: str,
    requirements: list[TechnicalRequirementIR],
    rated_flow_m3h: Decimal | None,
    rated_head_m: Decimal | None,
    density_kg_m3: Decimal | None,
    cases_compatible: bool,
    cases_present: list[str],
    case_req_ids: list[str],
) -> tuple[OperatingPointSummary, list[DerivedEngineeringCalculation], list[ProofFinding]]:
    """Run deterministic hydraulic power, shaft demand, efficiency bounds, NPSH, and motor checks."""
    active = [r for r in requirements if r.effective_state == EffectiveState.EFFECTIVE]
    calcs: list[DerivedEngineeringCalculation] = []
    findings: list[ProofFinding] = []

    eff_req = next((r for r in active if r.canonical_parameter_name == "efficiency"), None)
    motor_req = next((r for r in active if r.canonical_parameter_name == "motor_power"), None)
    npsha_req = next((r for r in active if r.canonical_parameter_name == "npsha"), None)
    npshr_req = next((r for r in active if r.canonical_parameter_name == "npshr_limit"), None)

    eff_pct = _dec(eff_req, "%") if eff_req else None
    motor_kw = _dec(motor_req, "kW") if motor_req else None
    npsha_m = _dec(npsha_req, "m") if npsha_req else None
    npshr_m = _dec(npshr_req, "m") if npshr_req else None

    # 1. Negative flow / negative head checks
    if rated_flow_m3h is not None and rated_flow_m3h <= 0:
        r_hyd = get_rule_metadata("ENG-HYD-001")
        findings.append(
            ProofFinding(
                finding_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"hyd:q_nonpos:{pump_tag}")),
                rule_id=r_hyd.rule_id,
                rule_version=r_hyd.rule_version,
                pump_id=pump_id,
                pump_tag=pump_tag,
                finding_category=FindingCategory.DEFINITE_CONTRADICTION,
                severity="critical",
                title=f"Non-positive rated flow ({rated_flow_m3h} m^3/h) on {pump_tag}",
                description="Volumetric rated pump flow must be strictly > 0 m^3/h.",
                input_requirement_ids=case_req_ids,
                equation="Q > 0 m^3/h",
                normalized_inputs={"rated_flow_m3h": str(rated_flow_m3h)},
                result="CONTRADICTION: Q <= 0",
            )
        )
    if rated_head_m is not None and rated_head_m <= 0:
        r_hyd = get_rule_metadata("ENG-HYD-001")
        findings.append(
            ProofFinding(
                finding_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"hyd:h_nonpos:{pump_tag}")),
                rule_id=r_hyd.rule_id,
                rule_version=r_hyd.rule_version,
                pump_id=pump_id,
                pump_tag=pump_tag,
                finding_category=FindingCategory.DEFINITE_CONTRADICTION,
                severity="critical",
                title=f"Non-positive rated head ({rated_head_m} m) on {pump_tag}",
                description="Differential head for pumping must be strictly > 0 m.",
                input_requirement_ids=case_req_ids,
                equation="H > 0 m",
                normalized_inputs={"rated_head_m": str(rated_head_m)},
                result="CONTRADICTION: H <= 0",
            )
        )

    # 2. Efficiency physical bounds check (ENG-HYD-002)
    if eff_req is not None and eff_pct is not None:
        r_eff = get_rule_metadata("ENG-HYD-002")
        ev_ids = [ev.evidence_id for ev in eff_req.evidence_references]
        if eff_pct <= 0 or eff_pct > Decimal("100"):
            findings.append(
                ProofFinding(
                    finding_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"hyd:eff_bad:{eff_req.requirement_id}")),
                    rule_id=r_eff.rule_id,
                    rule_version=r_eff.rule_version,
                    pump_id=pump_id,
                    pump_tag=pump_tag,
                    finding_category=FindingCategory.DEFINITE_CONTRADICTION,
                    severity="critical",
                    title=f"Physically impossible efficiency ({eff_pct}%) on {pump_tag}",
                    description=f"Stated efficiency {eff_pct}% violates thermodynamic conservation (0 < eta <= 100%).",
                    input_requirement_ids=[eff_req.requirement_id],
                    supporting_evidence_ids=ev_ids,
                    equation=r_eff.equation,
                    normalized_inputs={"efficiency_pct": str(eff_pct)},
                    result="CONTRADICTION: efficiency out of (0, 100]%",
                    suggested_clarification="Confirm efficiency percentage vs power factor or stage efficiency.",
                )
            )
        elif eff_pct > Decimal("92") or eff_pct < Decimal("15"):
            findings.append(
                ProofFinding(
                    finding_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"hyd:eff_warn:{eff_req.requirement_id}")),
                    rule_id=r_eff.rule_id,
                    rule_version=r_eff.rule_version,
                    pump_id=pump_id,
                    pump_tag=pump_tag,
                    finding_category=FindingCategory.ENGINEERING_CONCERN,
                    severity="medium",
                    title=f"Unusual hydraulic efficiency ({eff_pct}%) on {pump_tag}",
                    description=f"Efficiency {eff_pct}% lies outside normal 15%-92% centrifugal pump range.",
                    input_requirement_ids=[eff_req.requirement_id],
                    supporting_evidence_ids=ev_ids,
                    equation="15% <= eta <= 92% typical industrial check",
                    normalized_inputs={"efficiency_pct": str(eff_pct)},
                    result=f"CONCERN: {eff_pct}%",
                )
            )

    # 3. Hydraulic power & shaft demand + Motor adequacy (ENG-HYD-001) — NEVER invent missing density/flow/head!
    r_hyd1 = get_rule_metadata("ENG-HYD-001")
    p_hyd_kw: Decimal | None = None
    p_shaft_kw: Decimal | None = None

    if not cases_compatible:
        calcs.append(
            DerivedEngineeringCalculation(
                calculation_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"calc:hyd:{tender_id}:{pump_tag}")),
                tender_id=tender_id,
                pump_id=pump_id,
                origin_kind=DataOriginKind.DERIVED_ENGINEERING_CALCULATION,
                calculation_name="Hydraulic Power & Shaft Demand",
                status="indeterminate_missing_data",
                input_requirement_ids=case_req_ids,
                explanation="Blocked because available flow and head belong to incompatible operating cases.",
            )
        )
    elif rated_flow_m3h is None or rated_head_m is None or density_kg_m3 is None:
        missing_parts = [
            name
            for name, val in (
                ("rated_flow", rated_flow_m3h),
                ("differential_head", rated_head_m),
                ("fluid_density", density_kg_m3),
            )
            if val is None
        ]
        calcs.append(
            DerivedEngineeringCalculation(
                calculation_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"calc:hyd:{tender_id}:{pump_tag}")),
                tender_id=tender_id,
                pump_id=pump_id,
                origin_kind=DataOriginKind.DERIVED_ENGINEERING_CALCULATION,
                calculation_name="Hydraulic Power & Shaft Demand",
                status="indeterminate_missing_data",
                input_requirement_ids=case_req_ids,
                inputs_used={
                    "rated_flow_m3h": str(rated_flow_m3h) if rated_flow_m3h is not None else None,
                    "rated_head_m": str(rated_head_m) if rated_head_m is not None else None,
                    "density_kg_m3": str(density_kg_m3) if density_kg_m3 is not None else None,
                },
                explanation=f"Indeterminate: cannot compute hydraulic power without inventing missing {', '.join(missing_parts)}.",
            )
        )
    elif rated_flow_m3h > 0 and rated_head_m > 0 and density_kg_m3 > 0:
        q_m3s = rated_flow_m3h / Decimal("3600")
        p_hyd_kw = ((density_kg_m3 * _GRAVITY * q_m3s * rated_head_m) / Decimal("1000")).quantize(Decimal("0.001"))

        if eff_pct is not None and Decimal("0") < eff_pct <= Decimal("100"):
            p_shaft_kw = (p_hyd_kw / (eff_pct / Decimal("100"))).quantize(Decimal("0.001"))

        req_ids_used = list(case_req_ids)
        if eff_req:
            req_ids_used.append(eff_req.requirement_id)
        if motor_req:
            req_ids_used.append(motor_req.requirement_id)

        calc_status = "pass"
        calc_expl = f"P_hyd = {p_hyd_kw} kW" + (f", P_shaft = {p_shaft_kw} kW" if p_shaft_kw is not None else " (efficiency not stated; shaft power not calculated)")

        # Check motor adequacy against P_shaft (or lower-bound P_hyd if efficiency absent)
        if motor_kw is not None:
            demand_kw = p_shaft_kw if p_shaft_kw is not None else p_hyd_kw
            demand_label = "shaft power" if p_shaft_kw is not None else "minimum physical hydraulic power (eta < 100%)"
            if motor_kw < demand_kw:
                calc_status = "fail"
                findings.append(
                    ProofFinding(
                        finding_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"hyd:motor_under:{pump_tag}")),
                        rule_id=r_hyd1.rule_id,
                        rule_version=r_hyd1.rule_version,
                        pump_id=pump_id,
                        pump_tag=pump_tag,
                        finding_category=FindingCategory.DEFINITE_CONTRADICTION,
                        severity="critical",
                        title=f"Motor undersized on {pump_tag}: {motor_kw} kW < {demand_kw} kW {demand_label}",
                        description=(
                            f"Rated motor output ({motor_kw} kW) is physically insufficient to meet required {demand_label} ({demand_kw} kW)."
                        ),
                        input_requirement_ids=req_ids_used,
                        equation=r_hyd1.equation,
                        normalized_inputs={
                            "rated_flow_m3h": str(rated_flow_m3h),
                            "rated_head_m": str(rated_head_m),
                            "density_kg_m3": str(density_kg_m3),
                            "efficiency_pct": str(eff_pct) if eff_pct is not None else "not_stated",
                            "motor_power_kw": str(motor_kw),
                        },
                        intermediate_calculation={
                            "hydraulic_power_kw": str(p_hyd_kw),
                            "shaft_power_kw": str(p_shaft_kw) if p_shaft_kw is not None else None,
                        },
                        result=f"CONTRADICTION: margin = {motor_kw - demand_kw} kW",
                        applicability_limitations=["Evaluated strictly at stated operating point; full curve runout power requires OEM curve."],
                        suggested_clarification="Increase specified driver motor kW or clarify duty flow/head/density.",
                    )
                )
            elif p_shaft_kw is not None and motor_kw < (p_shaft_kw * Decimal("1.10")):
                calc_status = "warning"
                findings.append(
                    ProofFinding(
                        finding_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"hyd:motor_margin:{pump_tag}")),
                        rule_id=r_hyd1.rule_id,
                        rule_version=r_hyd1.rule_version,
                        pump_id=pump_id,
                        pump_tag=pump_tag,
                        finding_category=FindingCategory.ENGINEERING_CONCERN,
                        severity="medium",
                        title=f"Tight motor sizing margin (<10%) on {pump_tag}",
                        description=f"Motor power {motor_kw} kW leaves less than 10% API 610 margin over shaft power {p_shaft_kw} kW.",
                        input_requirement_ids=req_ids_used,
                        equation="P_motor >= 1.10 * P_shaft",
                        normalized_inputs={"motor_power_kw": str(motor_kw), "shaft_power_kw": str(p_shaft_kw)},
                        result=f"CONCERN: margin {(motor_kw / p_shaft_kw - Decimal(1)) * Decimal(100):.1f}%",
                        suggested_clarification="Verify API 610/ISO motor sizing margin and end-of-curve power.",
                    )
                )

        calcs.append(
            DerivedEngineeringCalculation(
                calculation_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"calc:hyd:{tender_id}:{pump_tag}")),
                tender_id=tender_id,
                pump_id=pump_id,
                origin_kind=DataOriginKind.DERIVED_ENGINEERING_CALCULATION,
                calculation_name="Hydraulic Power & Shaft Demand",
                status=calc_status,  # type: ignore[arg-type]
                input_requirement_ids=req_ids_used,
                inputs_used={
                    "rated_flow_m3h": str(rated_flow_m3h),
                    "rated_head_m": str(rated_head_m),
                    "density_kg_m3": str(density_kg_m3),
                    "efficiency_pct": str(eff_pct) if eff_pct is not None else "not_stated",
                    "motor_power_kw": str(motor_kw) if motor_kw is not None else "not_stated",
                },
                result_value=p_shaft_kw if p_shaft_kw is not None else p_hyd_kw,
                result_unit="kW",
                outputs={
                    "hydraulic_power_kw": str(p_hyd_kw),
                    "shaft_power_kw": str(p_shaft_kw) if p_shaft_kw is not None else None,
                },
                explanation=calc_expl,
            )
        )

    # 4. NPSHa vs NPSHr cavitation check (ENG-HYD-003)
    if npsha_m is not None and npshr_m is not None and npsha_req and npshr_req:
        r_npsh = get_rule_metadata("ENG-HYD-003")
        margin = npsha_m - npshr_m
        ev_ids = [ev.evidence_id for r in (npsha_req, npshr_req) for ev in r.evidence_references]
        if margin <= 0:
            findings.append(
                ProofFinding(
                    finding_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"hyd:npsh_fail:{pump_tag}")),
                    rule_id=r_npsh.rule_id,
                    rule_version=r_npsh.rule_version,
                    pump_id=pump_id,
                    pump_tag=pump_tag,
                    finding_category=FindingCategory.DEFINITE_CONTRADICTION,
                    severity="critical",
                    title=f"Cavitation risk contradiction on {pump_tag}: NPSHa ({npsha_m} m) <= NPSHr ({npshr_m} m)",
                    description=f"Available NPSH ({npsha_m} m) is less than or equal to required NPSHr ({npshr_m} m).",
                    input_requirement_ids=[npsha_req.requirement_id, npshr_req.requirement_id],
                    supporting_evidence_ids=ev_ids,
                    equation=r_npsh.equation,
                    normalized_inputs={"npsha_m": str(npsha_m), "npshr_m": str(npshr_m)},
                    result=f"CONTRADICTION: NPSH margin = {margin} m",
                    suggested_clarification="Increase suction vessel elevation / lower vapor pressure / clarify NPSHr limit.",
                )
            )
        elif margin < Decimal("0.5"):
            findings.append(
                ProofFinding(
                    finding_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"hyd:npsh_low:{pump_tag}")),
                    rule_id=r_npsh.rule_id,
                    rule_version=r_npsh.rule_version,
                    pump_id=pump_id,
                    pump_tag=pump_tag,
                    finding_category=FindingCategory.ENGINEERING_CONCERN,
                    severity="high",
                    title=f"Low NPSH margin ({margin} m < 0.5 m) on {pump_tag}",
                    description="NPSHa exceeds NPSHr by less than 0.5 m recommended minimum margin.",
                    input_requirement_ids=[npsha_req.requirement_id, npshr_req.requirement_id],
                    supporting_evidence_ids=ev_ids,
                    equation=r_npsh.equation,
                    normalized_inputs={"npsha_m": str(npsha_m), "npshr_m": str(npshr_m)},
                    result=f"CONCERN: margin = {margin} m",
                    suggested_clarification="Verify NPSHr3 at runout flow with OEM curve.",
                )
            )

    summary = OperatingPointSummary(
        pump_id=pump_id,
        pump_tag=pump_tag,
        operating_cases_present=cases_present,
        rated_flow_m3h=rated_flow_m3h,
        rated_head_m=rated_head_m,
        density_kg_m3=density_kg_m3,
        efficiency_pct=eff_pct,
        motor_power_kw=motor_kw,
        hydraulic_power_kw=p_hyd_kw,
        shaft_power_kw=p_shaft_kw,
        npsha_m=npsha_m,
        npshr_m=npshr_m,
    )
    return (summary, calcs, findings)
