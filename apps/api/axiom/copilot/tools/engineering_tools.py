"""Deterministic hydraulic, shaft power, Z3 & counterfactual engineering tools."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import select

from axiom.api.routes.tenders import get_engineering_report, run_engineering_counterfactual
from axiom.api.schemas import CounterfactualScenarioRequest
from axiom.copilot.models import CopilotToolResult, CopilotToolSpec, CopilotUIAction
from axiom.copilot.structured_query import build_citations_for_requirement_ids
from axiom.copilot.tool_registry import CopilotToolRegistry, CopilotToolRuntime
from axiom.engineering.normalization import normalize_engineering_quantity
from axiom.persistence.models import PumpEntity, Requirement, ValidationFinding

_G = Decimal("9.80665")


def _resolve_pump_id_with_tag(runtime: CopilotToolRuntime, args: dict[str, Any]) -> str | None:
    """Resolve explicit pump_id, explicit pump_tag (incl. aliases), or selected UI pump_id cleanly."""
    pid = str(args.get("pump_id") or "").strip()
    if pid:
        return pid
    tag = str(args.get("pump_tag") or "").strip().lower()
    if tag and runtime.tender_id:
        pumps = list(
            runtime.db.scalars(select(PumpEntity).where(PumpEntity.tender_pack_id == runtime.tender_id)).all()
        )
        tag_cmp = "".join(ch for ch in tag if ch.isalnum())
        for p in pumps:
            cands = [p.primary_tag, *(p.aliases_json or [])]
            if any(c and c.lower() == tag for c in cands):
                return p.id
            if any(c and "".join(ch for ch in c.lower() if ch.isalnum()) == tag_cmp for c in cands):
                return p.id
            if p.service_name and tag in p.service_name.lower():
                return p.id
    return str(runtime.context.page_context.selected_pump_id or "").strip() or None


def _get_pump_numeric_inputs(runtime: CopilotToolRuntime, pump_id: str | None) -> tuple[dict[str, Decimal], list[str], list[str]]:
    """Load exact DB normalized requirements without inventing missing inputs."""
    if not runtime.tender_id:
        return {}, [], ["No tender pack active."]
    stmt = select(Requirement).where(
        Requirement.tender_pack_id == runtime.tender_id,
        Requirement.effective_status == "effective",
    )
    if pump_id:
        stmt = stmt.where((Requirement.entity_id == pump_id) | (Requirement.entity_id.is_(None)))
    reqs = list(runtime.db.scalars(stmt).all())
    vals: dict[str, Decimal] = {}
    req_ids: list[str] = []
    _ALIASES = {
        "rated_flow": "rated_flow",
        "flow_rate": "rated_flow",
        "differential_head": "differential_head",
        "total_dynamic_head": "differential_head",
        "efficiency": "efficiency",
        "pump_efficiency": "efficiency",
        "motor_power": "motor_power",
        "rated_motor_power": "motor_power",
        "fluid_density": "fluid_density",
        "density": "fluid_density",
    }
    for r in reqs:
        canon = _ALIASES.get(r.parameter_key.lower())
        if canon and r.normalized_value_decimal is not None:
            if canon not in vals or r.entity_id == pump_id:
                try:
                    vals[canon] = Decimal(str(r.normalized_value_decimal))
                    req_ids.append(r.id)
                except Exception:
                    pass
    return vals, req_ids, []


def _tool_calculate_hydraulic_power(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    pump_id = _resolve_pump_id_with_tag(runtime, args)
    vals, req_ids, _ = _get_pump_numeric_inputs(runtime, pump_id)
    q = Decimal(str(args["flow_m3h"])) if args.get("flow_m3h") is not None else vals.get("rated_flow")
    h = Decimal(str(args["head_m"])) if args.get("head_m") is not None else vals.get("differential_head")
    rho = Decimal(str(args["density_kg_m3"])) if args.get("density_kg_m3") is not None else vals.get("fluid_density")

    missing = []
    if q is None:
        missing.append("rated_flow (m^3/h)")
    if h is None:
        missing.append("differential_head (m)")
    if rho is None:
        missing.append("fluid_density (kg/m^3)")

    if missing:
        return CopilotToolResult(
            tool_name="calculate_hydraulic_power",
            family="engineering",
            summary=f"Cannot compute hydraulic power deterministically; missing: {', '.join(missing)}.",
            data={"missing_inputs": missing, "available_inputs": {k: str(v) for k, v in vals.items()}},
            fact_kind="unresolved",
            unresolved=missing,
        )

    # P_hyd (kW) = rho * g * (Q / 3600) * H / 1000
    p_hyd_kw = (rho * _G * (q / Decimal("3600")) * h) / Decimal("1000")
    p_hyd_rounded = round(p_hyd_kw, 4)
    cits = build_citations_for_requirement_ids(runtime.db, tender_id=runtime.tender_id or "", requirement_ids=req_ids, fact_kind="derived_calculation") if runtime.tender_id else []
    for c in cits:
        c.equation = "P_hyd = (rho * g * Q_m3s * H) / 1000"
    return CopilotToolResult(
        tool_name="calculate_hydraulic_power",
        family="engineering",
        summary=f"Hydraulic power = {p_hyd_rounded} kW using P_hyd = (rho * g * Q_m3s * H) / 1000.",
        data={
            "hydraulic_power_kw": str(p_hyd_rounded),
            "equation": "P_hyd = (rho * 9.80665 * (Q / 3600) * H) / 1000",
            "inputs": {"flow_m3h": str(q), "head_m": str(h), "density_kg_m3": str(rho)},
        },
        citations=cits,
        fact_kind="derived_calculation",
        record_count=1,
    )


def _tool_calculate_shaft_power(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    resolved_pid = _resolve_pump_id_with_tag(runtime, args)
    eff_args = {**args, "pump_id": resolved_pid} if resolved_pid else dict(args)
    hyd_res = _tool_calculate_hydraulic_power(runtime, eff_args)
    if hyd_res.unresolved:
        return hyd_res.model_copy(update={"tool_name": "calculate_shaft_power"})
    vals, req_ids, _ = _get_pump_numeric_inputs(runtime, resolved_pid)
    eff = Decimal(str(args["efficiency_pct"])) if args.get("efficiency_pct") is not None else vals.get("efficiency")
    if eff is None or eff <= 0:
        return CopilotToolResult(
            tool_name="calculate_shaft_power",
            family="engineering",
            summary=f"Hydraulic power={hyd_res.data['hydraulic_power_kw']} kW, but pump efficiency (%) is missing so shaft power cannot be computed.",
            data={**hyd_res.data, "missing_inputs": ["efficiency (%)"]},
            citations=hyd_res.citations,
            fact_kind="unresolved",
            unresolved=["efficiency (%)"],
        )
    p_hyd = Decimal(str(hyd_res.data["hydraulic_power_kw"]))
    p_shaft = round(p_hyd / (eff / Decimal("100")), 4)
    return CopilotToolResult(
        tool_name="calculate_shaft_power",
        family="engineering",
        summary=f"Shaft power = {p_shaft} kW (hydraulic={p_hyd} kW at efficiency={eff}%).",
        data={**hyd_res.data, "efficiency_pct": str(eff), "shaft_power_kw": str(p_shaft), "equation": "P_shaft = P_hyd / (efficiency / 100)"},
        citations=hyd_res.citations,
        fact_kind="derived_calculation",
        record_count=1,
    )


def _tool_validate_motor_requirement(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    resolved_pid = _resolve_pump_id_with_tag(runtime, args)
    eff_args = {**args, "pump_id": resolved_pid} if resolved_pid else dict(args)
    shaft_res = _tool_calculate_shaft_power(runtime, eff_args)
    if shaft_res.unresolved:
        return shaft_res.model_copy(update={"tool_name": "validate_motor_requirement"})
    vals, _, _ = _get_pump_numeric_inputs(runtime, resolved_pid)
    motor_kw = Decimal(str(args["motor_power_kw"])) if args.get("motor_power_kw") is not None else vals.get("motor_power")
    if motor_kw is None:
        return CopilotToolResult(
            tool_name="validate_motor_requirement",
            family="engineering",
            summary=f"Calculated shaft demand={shaft_res.data['shaft_power_kw']} kW, but specified motor_power (kW) is missing.",
            data={**shaft_res.data, "missing_inputs": ["motor_power (kW)"]},
            citations=shaft_res.citations,
            fact_kind="unresolved",
            unresolved=["motor_power (kW)"],
        )
    p_shaft = Decimal(str(shaft_res.data["shaft_power_kw"]))
    sufficient = motor_kw >= p_shaft
    margin_pct = round(((motor_kw - p_shaft) / p_shaft) * Decimal("100"), 2) if p_shaft > 0 else Decimal("0")
    return CopilotToolResult(
        tool_name="validate_motor_requirement",
        family="engineering",
        summary=(
            f"Motor {'SUFFICIENT' if sufficient else 'UNDERSIZED'}: rated={motor_kw} kW vs required shaft={p_shaft} kW "
            f"(margin={margin_pct}%)."
        ),
        data={
            **shaft_res.data,
            "motor_power_kw": str(motor_kw),
            "motor_sufficient": sufficient,
            "margin_pct": str(margin_pct),
        },
        citations=shaft_res.citations,
        fact_kind="derived_calculation",
        record_count=1,
    )


def _tool_compare_operating_points(runtime: CopilotToolRuntime, _args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="compare_operating_points", family="engineering", success=False, summary="No tender selected.", error="missing_tender_id")
    rep = get_engineering_report(runtime.tender_id, db=runtime.db)
    return CopilotToolResult(
        tool_name="compare_operating_points",
        family="engineering",
        summary=f"Retrieved {len(rep.operating_points)} analyzed pump operating point(s).",
        data={"operating_points": rep.operating_points},
        fact_kind="derived_calculation",
        record_count=len(rep.operating_points),
    )


def _tool_normalize_engineering_units(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    raw_val = str(args.get("value") or "").strip()
    raw_unit = args.get("unit")
    target = args.get("target_unit")
    res = normalize_engineering_quantity(raw_val, raw_unit, target_unit=target)
    return CopilotToolResult(
        tool_name="normalize_engineering_units",
        family="engineering",
        summary=f"Normalized {raw_val} {raw_unit or ''} -> {res.decimal_value} {res.canonical_unit or ''}.",
        data={
            "original_value": res.original_value,
            "original_unit": res.original_unit,
            "decimal_value": str(res.decimal_value) if res.decimal_value is not None else None,
            "canonical_unit": res.canonical_unit,
            "family": res.family,
            "conversion_applied": res.conversion_applied,
            "error_note": res.error_note,
        },
        fact_kind="derived_calculation",
        record_count=1,
    )


def _tool_run_supported_constraint_check(runtime: CopilotToolRuntime, _args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="run_supported_constraint_check", family="engineering", success=False, summary="No tender selected.", error="missing_tender_id")
    rep = get_engineering_report(runtime.tender_id, db=runtime.db)
    return CopilotToolResult(
        tool_name="run_supported_constraint_check",
        family="engineering",
        summary=(
            f"{rep.definite_contradictions_count} contradiction(s), {rep.engineering_concerns_count} concern(s), "
            f"{rep.indeterminate_missing_count} missing proof input(s)."
        ),
        data=rep.model_dump(mode="json"),
        fact_kind="derived_calculation",
        record_count=len(rep.findings),
        actions=[
            CopilotUIAction(
                action_id="open-engineering-lab",
                label="Open Engineering Lab",
                action_type="navigate",
                target_route=f"/tenders/{runtime.tender_id}/engineering",
            )
        ],
    )


def _tool_explain_engineering_finding(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="explain_engineering_finding", family="engineering", success=False, summary="No tender selected.", error="missing_tender_id")
    fid = str(args.get("finding_id") or runtime.context.page_context.selected_finding_id or "").strip()
    if fid:
        f = runtime.db.scalar(
            select(ValidationFinding).where(ValidationFinding.tender_pack_id == runtime.tender_id, ValidationFinding.id == fid)
        )
        rows = [f] if f else []
    else:
        rows = list(
            runtime.db.scalars(
                select(ValidationFinding)
                .where(ValidationFinding.tender_pack_id == runtime.tender_id)
                .order_by(ValidationFinding.created_at.desc())
                .limit(10)
            ).all()
        )
    return CopilotToolResult(
        tool_name="explain_engineering_finding",
        family="engineering",
        summary=f"Retrieved {len(rows)} engineering validation finding(s) with equation & Z3 core inputs.",
        data={
            "findings": [
                {
                    "id": f.id,
                    "title": f.title,
                    "severity": f.severity,
                    "finding_type": f.finding_type,
                    "description": f.description,
                    "inputs": f.inputs_json,
                    "assumptions": f.assumptions_json,
                    "results": f.results_json,
                    "minimal_unsat_core": f.minimal_unsat_core_json,
                }
                for f in rows
            ]
        },
        fact_kind="derived_calculation",
        record_count=len(rows),
    )


def _tool_simulate_counterfactual(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="simulate_counterfactual", family="engineering", success=False, summary="No tender selected.", error="missing_tender_id")
    resolved_pid = _resolve_pump_id_with_tag(runtime, args)
    req = CounterfactualScenarioRequest(
        pump_id=resolved_pid,
        scenario_name=str(args.get("scenario_name") or "Copilot Hypothetical Boundary Simulation"),
        flow_m3h=args.get("flow_m3h"),
        head_m=args.get("head_m"),
        motor_power_kw=args.get("motor_power_kw"),
        efficiency_pct=args.get("efficiency_pct"),
        density_kg_m3=args.get("density_kg_m3"),
    )
    out = run_engineering_counterfactual(runtime.tender_id, req, db=runtime.db)
    return CopilotToolResult(
        tool_name="simulate_counterfactual",
        family="engineering",
        summary=(
            f"Hypothetical simulation: solver_satisfiable={out.solver_satisfiable}, "
            f"shaft_power={out.required_shaft_power_kw} kW, max_flow={out.max_flow_at_fixed_head_and_power_m3h} m^3/h."
        ),
        data=out.model_dump(mode="json"),
        fact_kind="hypothetical_scenario",
        assumptions=[out.disclaimer],
        record_count=1,
    )


def _tool_identify_conflicting_constraints(runtime: CopilotToolRuntime, _args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="identify_conflicting_constraints", family="engineering", success=False, summary="No tender selected.", error="missing_tender_id")
    rep = get_engineering_report(runtime.tender_id, db=runtime.db)
    return CopilotToolResult(
        tool_name="identify_conflicting_constraints",
        family="engineering",
        summary=f"Isolated {len(rep.conflict_cores)} Z3 subset-minimal conflict core(s).",
        data={"conflict_cores": rep.conflict_cores},
        fact_kind="derived_calculation",
        record_count=len(rep.conflict_cores),
    )


def register_engineering_tools(registry: CopilotToolRegistry) -> None:
    empty_obj = {"type": "object", "properties": {}}
    calc_schema = {
        "type": "object",
        "properties": {
            "pump_id": {"type": "string"},
            "pump_tag": {"type": "string"},
            "flow_m3h": {"type": "number"},
            "head_m": {"type": "number"},
            "density_kg_m3": {"type": "number"},
            "efficiency_pct": {"type": "number"},
            "motor_power_kw": {"type": "number"},
        },
    }
    specs = [
        ("calculate_hydraulic_power", "Compute hydraulic power deterministically using Pint/Decimal.", calc_schema, _tool_calculate_hydraulic_power),
        ("calculate_shaft_power", "Compute pump shaft power requirement cleanly without guessing missing inputs.", calc_schema, _tool_calculate_shaft_power),
        ("validate_motor_requirement", "Compare required shaft power vs rated motor kW.", calc_schema, _tool_validate_motor_requirement),
        ("compare_operating_points", "List analyzed pump operating points and checks.", empty_obj, _tool_compare_operating_points),
        ("normalize_engineering_units", "Normalize engineering measurements safely with Pint.", {"type": "object", "properties": {"value": {"type": "string"}, "unit": {"type": "string"}, "target_unit": {"type": "string"}}}, _tool_normalize_engineering_units),
        ("run_supported_constraint_check", "Fetch deterministic physics + Z3 validation report.", empty_obj, _tool_run_supported_constraint_check),
        ("explain_engineering_finding", "Explain an engineering contradiction, Z3 unsat_core, inputs, and equation.", {"type": "object", "properties": {"finding_id": {"type": "string"}}}, _tool_explain_engineering_finding),
        ("simulate_counterfactual", "Run isolated hypothetical operating boundary simulation without mutating tender facts.", calc_schema, _tool_simulate_counterfactual),
        ("identify_conflicting_constraints", "Return Z3 subset-minimal conflicting constraint sets.", empty_obj, _tool_identify_conflicting_constraints),
    ]
    for name, desc, schema, fn in specs:
        registry.register(
            CopilotToolSpec(
                name=name,
                family="engineering",
                description=desc,
                input_schema=schema,
                output_schema=empty_obj,
                required_permissions=["viewer"],
                access_mode="read_only",
                estimated_cost="medium_compute",
            ),
            fn,
        )
