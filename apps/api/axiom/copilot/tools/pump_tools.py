"""Pump entity, quantity breakdown, requirement, comparison & finding tools."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from axiom.api.routes.tender_workspace import get_tender_pump_detail
from axiom.copilot.models import CopilotCitation, CopilotToolResult, CopilotToolSpec, CopilotUIAction
from axiom.copilot.structured_query import (
    build_citations_for_requirement_ids,
    query_pump_quantity_summary,
)
from axiom.copilot.tool_registry import CopilotToolRegistry, CopilotToolRuntime
from axiom.persistence.models import PumpEntity, Requirement, ValidationFinding


def _resolve_pump(runtime: CopilotToolRuntime, args: dict[str, Any]) -> PumpEntity | None:
    tid = runtime.tender_id
    if not tid:
        return None
    pid = str(args.get("pump_id") or args.get("entity_id") or "").strip()
    tag = str(args.get("pump_tag") or "").strip().lower()
    if pid:
        p = runtime.db.scalar(select(PumpEntity).where(PumpEntity.tender_pack_id == tid, PumpEntity.id == pid))
        if p:
            return p
    if tag:
        import re

        pumps = list(runtime.db.scalars(select(PumpEntity).where(PumpEntity.tender_pack_id == tid)).all())
        tag_compact = "".join(ch for ch in tag if ch.isalnum())
        tag_num = re.search(r"\d{2,}", tag)
        for p in pumps:
            candidates = [p.primary_tag, *(p.aliases_json or [])]
            if any(c and (c.lower() == tag or c.lower() in tag or tag in c.lower()) for c in candidates):
                return p
            if any(c and "".join(ch for ch in c.lower() if ch.isalnum()) == tag_compact for c in candidates):
                return p
            if (p.service_name and tag in p.service_name.lower()) or tag in p.primary_tag.lower():
                return p
        # Fallback: shared unique numeric pump identifier token (e.g. P-101A/B <-> INST-101 when only one 101 exists)
        if tag_num:
            num_matches = [p for p in pumps if re.search(rf"(?<!\d){re.escape(tag_num.group(0))}(?!\d)", p.primary_tag)]
            if len(num_matches) == 1:
                return num_matches[0]
        return None

    sel_pid = str(runtime.context.page_context.selected_pump_id or "").strip()
    if sel_pid:
        p = runtime.db.scalar(select(PumpEntity).where(PumpEntity.tender_pack_id == tid, PumpEntity.id == sel_pid))
        if p:
            return p
    return runtime.db.scalar(
        select(PumpEntity)
        .where(PumpEntity.tender_pack_id == tid, PumpEntity.lifecycle_class == "new_equipment")
        .order_by(PumpEntity.primary_tag.asc())
    )


def _tool_list_requested_pumps(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(
            tool_name="list_requested_pumps",
            family="pump",
            success=False,
            summary="No active tender pack selected.",
            error="missing_tender_id",
        )
    include_non_supply = bool(args.get("include_non_supply", True))
    summary = query_pump_quantity_summary(runtime.db, tender_id=runtime.tender_id)
    pumps = list(summary["requested_pumps"])
    if include_non_supply:
        pumps.extend(summary["excluded_non_supply_assets"])
    return CopilotToolResult(
        tool_name="list_requested_pumps",
        family="pump",
        summary=(
            f"Found {summary['requested_tag_count']} requested new pump tag(s) totaling "
            f"{summary['total_requested_units']} supply unit(s); "
            f"{len(summary['excluded_non_supply_assets'])} existing/dismantle/service/spare asset(s) excluded from new supply."
        ),
        data={"pumps": pumps, "quantity_summary": {k: v for k, v in summary.items() if k != "citations"}},
        citations=summary["citations"],
        fact_kind="effective_requirement",
        record_count=len(pumps),
        actions=[
            CopilotUIAction(
                action_id="nav-pump-explorer",
                label="Open Pump Explorer",
                action_type="navigate",
                target_route=f"/tenders/{runtime.tender_id}/pumps",
            )
        ],
    )


def _tool_get_pump_details(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="get_pump_details", family="pump", success=False, summary="No tender selected.", error="missing_tender_id")
    pump = _resolve_pump(runtime, args)
    if pump is None:
        return CopilotToolResult(tool_name="get_pump_details", family="pump", success=False, summary="Pump not found in active tender.", error="pump_not_found")
    detail = get_tender_pump_detail(runtime.tender_id, pump.id, db=runtime.db)
    req_ids = [r.id for r in detail.requirements if r.effective_status == "effective"]
    cits = build_citations_for_requirement_ids(runtime.db, tender_id=runtime.tender_id, requirement_ids=req_ids, limit=25)
    return CopilotToolResult(
        tool_name="get_pump_details",
        family="pump",
        summary=f"{pump.primary_tag} ({pump.lifecycle_class}, qty={pump.quantity_requested}): {len(detail.requirements)} requirements, {len(detail.findings)} findings.",
        data=detail.model_dump(mode="json"),
        citations=cits,
        fact_kind="effective_requirement",
        record_count=len(detail.requirements),
        actions=[
            CopilotUIAction(
                action_id=f"open-pump-{pump.id[:8]}",
                label=f"View {pump.primary_tag}",
                action_type="navigate",
                target_route=f"/tenders/{runtime.tender_id}/pumps/{pump.id}",
            )
        ],
    )


def _tool_compare_pumps(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="compare_pumps", family="pump", success=False, summary="No tender selected.", error="missing_tender_id")
    all_pumps = list(
        runtime.db.scalars(
            select(PumpEntity)
            .where(PumpEntity.tender_pack_id == runtime.tender_id)
            .order_by(PumpEntity.primary_tag.asc())
        ).all()
    )
    raw_query_names = args.get("pump_tags_or_ids") or args.get("pump_tags") or []
    query_names = [str(x).strip().lower() for x in raw_query_names if str(x).strip()]
    include_all = bool(args.get("include_all", True))
    selected: list[PumpEntity] = []
    if query_names:
        for q in query_names:
            q_cmp = "".join(ch for ch in q if ch.isalnum())
            for p in all_pumps:
                cands = [p.id.lower(), p.primary_tag.lower(), *(a.lower() for a in (p.aliases_json or [])), (p.service_name or "").lower()]
                if any(q == c or q in c or (q_cmp and q_cmp == "".join(ch for ch in c if ch.isalnum())) for c in cands if c):
                    if p not in selected:
                        selected.append(p)
    else:
        new_pumps = [p for p in all_pumps if p.lifecycle_class == "new_equipment"]
        pool = new_pumps or all_pumps
        selected = pool if include_all else pool[:12]

    rows: list[dict[str, Any]] = []
    req_ids_for_cits: list[str] = []
    for p in selected:
        reqs = list(
            runtime.db.scalars(
                select(Requirement).where(
                    Requirement.tender_pack_id == runtime.tender_id,
                    Requirement.entity_id == p.id,
                    Requirement.effective_status == "effective",
                )
            ).all()
        )
        req_map = {
            r.parameter_key: {
                "requirement_id": r.id,
                "original": f"{r.original_value} {r.original_unit or ''}".strip(),
                "normalized": f"{r.normalized_value_decimal} {r.normalized_unit or ''}".strip() if r.normalized_value_decimal is not None else None,
                "effective_status": r.effective_status,
            }
            for r in reqs
        }
        req_ids_for_cits.extend(r.id for r in reqs[:10])
        rows.append(
            {
                "pump_id": p.id,
                "primary_tag": p.primary_tag,
                "service_name": p.service_name,
                "lifecycle_class": p.lifecycle_class,
                "quantity_requested": p.quantity_requested,
                "completeness_status": p.completeness_status,
                "parameters": req_map,
            }
        )
    cits = build_citations_for_requirement_ids(runtime.db, tender_id=runtime.tender_id, requirement_ids=req_ids_for_cits, limit=30)
    return CopilotToolResult(
        tool_name="compare_pumps",
        family="pump",
        summary=f"Compared {len(rows)} pump entity/entities side by side with normalized effective values.",
        data={"compared_pumps": rows, "total_compared": len(rows)},
        citations=cits,
        fact_kind="effective_requirement",
        record_count=len(rows),
    )


_PARAM_ALIASES: dict[str, tuple[tuple[str, ...], str | None]] = {
    "head": (("differential_head", "total_dynamic_head", "tdh", "head", "discharge_head"), "m"),
    "flow": (("rated_flow", "flow_rate", "flow", "capacity"), "m^3/h"),
    "power": (("motor_power", "rated_motor_power", "shaft_power", "absorbed_power", "brake_power"), "kW"),
    "motor_power": (("motor_power", "rated_motor_power", "driver_power"), "kW"),
    "shaft_power": (("shaft_power", "absorbed_power", "brake_power"), "kW"),
    "npsh": (("npshr_limit", "npshr", "npsha", "npsh"), "m"),
    "speed": (("speed", "rated_speed", "rpm"), "rpm"),
    "efficiency": (("efficiency", "pump_efficiency"), "%"),
}


def _extract_normalized_param(reqs: list[Requirement], keys: tuple[str, ...], target_unit: str | None) -> tuple[float | None, str | None, str | None, str | None]:
    """Return (normalized_float, display_original, unit, req_id) without guessing missing values."""
    from decimal import Decimal
    from axiom.engineering.normalization import normalize_engineering_quantity

    for r in reqs:
        pk = r.parameter_key.lower()
        if any(k == pk or k in pk for k in keys):
            if r.normalized_value_decimal is not None:
                try:
                    val_dec = Decimal(str(r.normalized_value_decimal))
                    if target_unit and r.normalized_unit and r.normalized_unit != target_unit:
                        conv = normalize_engineering_quantity(str(val_dec), r.normalized_unit, target_unit=target_unit)
                        if conv.decimal_value is not None:
                            return float(conv.decimal_value), f"{r.original_value} {r.original_unit or ''}".strip(), target_unit, r.id
                    return float(val_dec), f"{r.original_value} {r.original_unit or ''}".strip(), r.normalized_unit or r.original_unit, r.id
                except Exception:
                    pass
            conv = normalize_engineering_quantity(str(r.original_value), r.original_unit, target_unit=target_unit)
            if conv.decimal_value is not None:
                return float(conv.decimal_value), f"{r.original_value} {r.original_unit or ''}".strip(), conv.canonical_unit or r.original_unit, r.id
    return None, None, None, None


def _tool_rank_pumps_by_parameter(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    """Deterministically normalize and rank all requested pumps, separating facts vs derived shaft power."""
    from decimal import Decimal
    from axiom.engineering.normalization import normalize_engineering_quantity

    if not runtime.tender_id:
        return CopilotToolResult(tool_name="rank_pumps_by_parameter", family="pump", success=False, summary="No tender selected.", error="missing_tender_id")

    param = str(args.get("parameter") or "power").strip().lower()
    direction = str(args.get("direction") or "highest").strip().lower()
    reverse = direction != "lowest"

    pumps = list(
        runtime.db.scalars(
            select(PumpEntity)
            .where(PumpEntity.tender_pack_id == runtime.tender_id, PumpEntity.lifecycle_class == "new_equipment")
            .order_by(PumpEntity.primary_tag.asc())
        ).all()
    )
    if not pumps:
        pumps = list(
            runtime.db.scalars(
                select(PumpEntity).where(PumpEntity.tender_pack_id == runtime.tender_id).order_by(PumpEntity.primary_tag.asc())
            ).all()
        )

    findings = list(
        runtime.db.scalars(
            select(ValidationFinding).where(ValidationFinding.tender_pack_id == runtime.tender_id)
        ).all()
    )
    findings_by_entity: dict[str, list[str]] = {}
    for f in findings:
        if f.entity_id:
            findings_by_entity.setdefault(f.entity_id, []).append(f"{f.title} ({f.severity})")

    ranked_entries: list[dict[str, Any]] = []
    missing_pumps: list[str] = []
    req_ids_for_cits: list[str] = []
    assumptions: list[str] = []

    for p in pumps:
        reqs = list(
            runtime.db.scalars(
                select(Requirement).where(
                    Requirement.tender_pack_id == runtime.tender_id,
                    Requirement.entity_id == p.id,
                    Requirement.effective_status == "effective",
                )
            ).all()
        )
        flow_val, flow_orig, _, flow_rid = _extract_normalized_param(reqs, _PARAM_ALIASES["flow"][0], "m^3/h")
        head_val, head_orig, _, head_rid = _extract_normalized_param(reqs, _PARAM_ALIASES["head"][0], "m")
        eff_val, eff_orig, _, eff_rid = _extract_normalized_param(reqs, _PARAM_ALIASES["efficiency"][0], "%")
        motor_val, motor_orig, _, motor_rid = _extract_normalized_param(reqs, _PARAM_ALIASES["motor_power"][0], "kW")
        shaft_fact_val, shaft_fact_orig, _, shaft_rid = _extract_normalized_param(reqs, _PARAM_ALIASES["shaft_power"][0], "kW")
        dens_val, _, _, _ = _extract_normalized_param(reqs, ("fluid_density", "density", "specific_gravity"), "kg/m^3")

        calc_hyd_kw: float | None = None
        calc_shaft_kw: float | None = None
        eff_assumed = False
        if flow_val is not None and head_val is not None and flow_val > 0 and head_val > 0:
            rho = dens_val if (dens_val is not None and dens_val > 0) else 1000.0
            calc_hyd_kw = round((rho * 9.80665 * (flow_val / 3600.0) * head_val) / 1000.0, 3)
            if eff_val is not None and eff_val > 0:
                calc_shaft_kw = round(calc_hyd_kw / (eff_val / 100.0), 3)
            else:
                eff_assumed = True

        sort_val: float | None = None
        display_val = "not_stated"
        value_source = "not_stated"
        target_rid: str | None = None

        if param == "quantity":
            if p.quantity_requested is not None:
                sort_val = float(p.quantity_requested)
                display_val = f"{p.quantity_requested} unit(s)"
                value_source = "extracted_fact"
        elif param in {"power", "motor_power", "shaft_power"}:
            if param == "motor_power" and motor_val is not None:
                sort_val = motor_val
                display_val = f"{motor_val:.3g} kW (stated: {motor_orig})"
                value_source = "extracted_fact"
                target_rid = motor_rid
            elif shaft_fact_val is not None and param == "shaft_power":
                sort_val = shaft_fact_val
                display_val = f"{shaft_fact_val:.3g} kW (stated shaft power: {shaft_fact_orig})"
                value_source = "extracted_fact"
                target_rid = shaft_rid
            elif motor_val is not None:
                sort_val = motor_val
                display_val = f"{motor_val:.3g} kW (stated motor: {motor_orig})"
                value_source = "extracted_fact"
                target_rid = motor_rid
            elif shaft_fact_val is not None:
                sort_val = shaft_fact_val
                display_val = f"{shaft_fact_val:.3g} kW (stated shaft: {shaft_fact_orig})"
                value_source = "extracted_fact"
                target_rid = shaft_rid
            elif calc_shaft_kw is not None:
                sort_val = calc_shaft_kw
                display_val = f"{calc_shaft_kw:.3g} kW (calculated shaft power from Q={flow_orig}, H={head_orig}, eff={eff_orig})"
                value_source = "derived_calculation"
                target_rid = flow_rid or head_rid
            elif calc_hyd_kw is not None:
                sort_val = calc_hyd_kw
                display_val = f"{calc_hyd_kw:.3g} kW (calculated hydraulic power only; pump efficiency not_stated)"
                value_source = "derived_calculation"
                target_rid = flow_rid or head_rid
                assumptions.append(f"{p.primary_tag}: efficiency not_stated; reported hydraulic power P_hyd = rho*g*Q*H without guessing efficiency.")
        else:
            alias_keys, target_u = _PARAM_ALIASES.get(param, ((param,), None))
            num_v, orig_s, norm_u, rid = _extract_normalized_param(reqs, alias_keys, target_u)
            if num_v is not None:
                sort_val = num_v
                display_val = f"{num_v:.4g} {norm_u or ''}".strip() + (f" (raw: {orig_s})" if orig_s else "")
                value_source = "extracted_fact"
                target_rid = rid

        for rid_cand in (target_rid, motor_rid, flow_rid, head_rid):
            if rid_cand and rid_cand not in req_ids_for_cits:
                req_ids_for_cits.append(rid_cand)

        row = {
            "entity_id": p.id,
            "primary_tag": p.primary_tag,
            "service_name": p.service_name,
            "quantity_requested": p.quantity_requested,
            "sort_value": sort_val,
            "display_value": display_val,
            "value_source": value_source,
            "stated_motor_power_kw": motor_val,
            "stated_motor_raw": motor_orig,
            "stated_shaft_power_kw": shaft_fact_val,
            "calculated_hydraulic_power_kw": calc_hyd_kw,
            "calculated_shaft_power_kw": calc_shaft_kw,
            "flow_m3h": flow_val,
            "head_m": head_val,
            "efficiency_pct": eff_val,
            "efficiency_missing": eff_assumed,
            "findings": findings_by_entity.get(p.id, [])[:3],
        }
        if sort_val is None:
            missing_pumps.append(p.primary_tag)
        else:
            ranked_entries.append(row)

    ranked_entries.sort(key=lambda x: float(x["sort_value"]), reverse=reverse)
    cits = build_citations_for_requirement_ids(runtime.db, tender_id=runtime.tender_id, requirement_ids=req_ids_for_cits[:24], limit=24)

    top_summary = (
        f"Highest {param}: {ranked_entries[0]['primary_tag']} ({ranked_entries[0]['display_value']})"
        if (ranked_entries and reverse)
        else (f"Lowest {param}: {ranked_entries[0]['primary_tag']} ({ranked_entries[0]['display_value']})" if ranked_entries else f"No comparable {param} values stated across {len(pumps)} pumps.")
    )
    if missing_pumps:
        top_summary += f" Not stated for {len(missing_pumps)} pump(s): {', '.join(missing_pumps)}."

    return CopilotToolResult(
        tool_name="rank_pumps_by_parameter",
        family="pump",
        summary=top_summary,
        data={
            "parameter": param,
            "direction": direction,
            "total_pumps_evaluated": len(pumps),
            "ranked_pumps": ranked_entries,
            "not_stated_pumps": missing_pumps,
            "winner": ranked_entries[0] if ranked_entries else None,
        },
        citations=cits,
        fact_kind="derived_calculation" if param in {"power", "shaft_power"} else "effective_requirement",
        assumptions=assumptions,
        unresolved=[f"{tag}: {param} is not_stated" for tag in missing_pumps],
        record_count=len(ranked_entries),
    )


def _tool_filter_pumps(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="filter_pumps", family="pump", success=False, summary="No tender selected.", error="missing_tender_id")
    lc = str(args.get("lifecycle_class") or "").strip() or None
    stmt = select(PumpEntity).where(PumpEntity.tender_pack_id == runtime.tender_id)
    if lc:
        stmt = stmt.where(PumpEntity.lifecycle_class == lc)
    pumps = list(runtime.db.scalars(stmt.order_by(PumpEntity.primary_tag.asc())).all())
    return CopilotToolResult(
        tool_name="filter_pumps",
        family="pump",
        summary=f"Matched {len(pumps)} pump entity/entities" + (f" with lifecycle={lc}." if lc else "."),
        data={
            "pumps": [
                {
                    "pump_id": p.id,
                    "primary_tag": p.primary_tag,
                    "service_name": p.service_name,
                    "lifecycle_class": p.lifecycle_class,
                    "quantity_requested": p.quantity_requested,
                }
                for p in pumps
            ]
        },
        fact_kind="extracted_fact",
        record_count=len(pumps),
    )


def _tool_calculate_total_quantity(runtime: CopilotToolRuntime, _args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="calculate_total_quantity", family="pump", success=False, summary="No tender selected.", error="missing_tender_id")
    summary = query_pump_quantity_summary(runtime.db, tender_id=runtime.tender_id)
    return CopilotToolResult(
        tool_name="calculate_total_quantity",
        family="pump",
        summary=(
            f"Total requested new pump supply = {summary['total_requested_units']} unit(s) across "
            f"{summary['requested_tag_count']} consolidated tag(s). "
            f"Excluded {len(summary['excluded_non_supply_assets'])} existing/dismantle/service/spare item(s)."
        ),
        data={k: v for k, v in summary.items() if k != "citations"},
        citations=summary["citations"],
        fact_kind="effective_requirement",
        record_count=summary["requested_tag_count"],
    )


def _tool_get_pump_requirement(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="get_pump_requirement", family="pump", success=False, summary="No tender selected.", error="missing_tender_id")
    req_id = str(args.get("requirement_id") or runtime.context.page_context.selected_requirement_id or "").strip()
    param_key = str(args.get("parameter_key") or "").strip().lower()
    pump = _resolve_pump(runtime, args)

    stmt = select(Requirement).where(Requirement.tender_pack_id == runtime.tender_id)
    if req_id:
        stmt = stmt.where(Requirement.id == req_id)
    else:
        if pump:
            stmt = stmt.where(Requirement.entity_id == pump.id)
        if param_key:
            stmt = stmt.where(Requirement.parameter_key == param_key)
    rows = list(runtime.db.scalars(stmt.order_by(Requirement.effective_status.asc())).all())
    cits = build_citations_for_requirement_ids(runtime.db, tender_id=runtime.tender_id, requirement_ids=[r.id for r in rows], limit=6)
    return CopilotToolResult(
        tool_name="get_pump_requirement",
        family="pump",
        summary=f"Retrieved {len(rows)} requirement record(s).",
        data={
            "requirements": [
                {
                    "requirement_id": r.id,
                    "entity_id": r.entity_id,
                    "parameter_key": r.parameter_key,
                    "domain": r.domain,
                    "original_wording": r.original_wording,
                    "original_value": r.original_value,
                    "original_unit": r.original_unit,
                    "normalized_value": r.normalized_value_decimal,
                    "normalized_unit": r.normalized_unit,
                    "effective_status": r.effective_status,
                    "resolution_status": r.resolution_status,
                }
                for r in rows
            ]
        },
        citations=cits,
        fact_kind="effective_requirement",
        record_count=len(rows),
    )


def _tool_list_pump_validation_findings(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="list_pump_validation_findings", family="pump", success=False, summary="No tender selected.", error="missing_tender_id")
    pump = _resolve_pump(runtime, args)
    stmt = select(ValidationFinding).where(ValidationFinding.tender_pack_id == runtime.tender_id)
    if pump and not args.get("all_pumps"):
        stmt = stmt.where((ValidationFinding.entity_id == pump.id) | (ValidationFinding.entity_id.is_(None)))
    findings = list(runtime.db.scalars(stmt.order_by(ValidationFinding.created_at.desc())).all())
    return CopilotToolResult(
        tool_name="list_pump_validation_findings",
        family="pump",
        summary=f"Found {len(findings)} validation finding(s).",
        data={
            "findings": [
                {
                    "finding_id": f.id,
                    "entity_id": f.entity_id,
                    "requirement_id": f.requirement_id,
                    "finding_type": f.finding_type,
                    "severity": f.severity,
                    "title": f.title,
                    "description": f.description,
                    "minimal_unsat_core": f.minimal_unsat_core_json,
                    "inputs": f.inputs_json,
                    "results": f.results_json,
                    "resolution_status": f.resolution_status,
                }
                for f in findings
            ]
        },
        fact_kind="derived_calculation",
        record_count=len(findings),
    )


def _tool_get_pump_quantity_breakdown(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    return _tool_calculate_total_quantity(runtime, args)


def _tool_get_pump_source_evidence(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="get_pump_source_evidence", family="pump", success=False, summary="No tender selected.", error="missing_tender_id")
    pump = _resolve_pump(runtime, args)
    if pump is None:
        return CopilotToolResult(tool_name="get_pump_source_evidence", family="pump", success=False, summary="No pump matched.", error="pump_not_found")
    req_ids = list(
        runtime.db.scalars(
            select(Requirement.id).where(Requirement.tender_pack_id == runtime.tender_id, Requirement.entity_id == pump.id)
        ).all()
    )
    cits = build_citations_for_requirement_ids(runtime.db, tender_id=runtime.tender_id, requirement_ids=req_ids, limit=12)
    return CopilotToolResult(
        tool_name="get_pump_source_evidence",
        family="pump",
        summary=f"Retrieved {len(cits)} source citation(s) backing {pump.primary_tag}.",
        data={"pump_id": pump.id, "primary_tag": pump.primary_tag, "evidence": [c.model_dump(mode="json") for c in cits]},
        citations=cits,
        fact_kind="extracted_fact",
        record_count=len(cits),
    )


def register_pump_tools(registry: CopilotToolRegistry) -> None:
    empty_obj = {"type": "object", "properties": {}}
    pump_sel = {"type": "object", "properties": {"pump_id": {"type": "string"}, "pump_tag": {"type": "string"}}}
    specs = [
        ("list_requested_pumps", "List consolidated pump entities separated by lifecycle class.", {"type": "object", "properties": {"include_non_supply": {"type": "boolean"}}}, _tool_list_requested_pumps),
        ("get_pump_details", "Fetch full pump datasheet parameters, evidence, revisions, and findings.", pump_sel, _tool_get_pump_details),
        ("compare_pumps", "Compare two or more (or all) pump tags side by side with normalized units and citations.", {"type": "object", "properties": {"pump_tags_or_ids": {"type": "array", "items": {"type": "string"}}, "include_all": {"type": "boolean"}}}, _tool_compare_pumps),
        ("rank_pumps_by_parameter", "Deterministically normalize units and rank all pumps by highest/lowest head, flow, stated motor power, calculated shaft power, NPSH, speed, or quantity.", {"type": "object", "properties": {"parameter": {"type": "string"}, "direction": {"type": "string"}}}, _tool_rank_pumps_by_parameter),
        ("filter_pumps", "Filter pumps by lifecycle_class (new_equipment, existing_equipment, dismantle, etc.).", {"type": "object", "properties": {"lifecycle_class": {"type": "string"}}}, _tool_filter_pumps),
        ("calculate_total_quantity", "Deterministically aggregate requested pump supply units excluding existing/installation mentions.", empty_obj, _tool_calculate_total_quantity),
        ("get_pump_requirement", "Get exact requirement details by ID, pump, or parameter key.", {"type": "object", "properties": {"requirement_id": {"type": "string"}, "pump_id": {"type": "string"}, "pump_tag": {"type": "string"}, "parameter_key": {"type": "string"}}}, _tool_get_pump_requirement),
        ("list_pump_validation_findings", "List physics contradictions, concerns, or missing-data findings for a pump.", {"type": "object", "properties": {"pump_id": {"type": "string"}, "pump_tag": {"type": "string"}, "all_pumps": {"type": "boolean"}}}, _tool_list_pump_validation_findings),
        ("get_pump_quantity_breakdown", "Return per-pump duty, standby, installation, and supply quantity breakdown.", empty_obj, _tool_get_pump_quantity_breakdown),
        ("get_pump_source_evidence", "Retrieve all verified source EvidenceRefs linked to a pump entity.", pump_sel, _tool_get_pump_source_evidence),
    ]
    for name, desc, schema, fn in specs:
        registry.register(
            CopilotToolSpec(
                name=name,
                family="pump",
                description=desc,
                input_schema=schema,
                output_schema=empty_obj,
                required_permissions=["viewer"],
                access_mode="read_only",
                estimated_cost="low_db",
            ),
            fn,
        )
