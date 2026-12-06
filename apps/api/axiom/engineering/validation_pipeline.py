"""End-to-end deterministic engineering validation pipeline orchestrating physics & Z3 proofs."""

from __future__ import annotations

import uuid

from axiom.compliance.models import CommercialConditionModel
from axiom.engineering.conflict_core import analyze_conflict_core
from axiom.engineering.constraints import compile_scope_constraints
from axiom.engineering.electrical import validate_electrical_constraints
from axiom.engineering.engineering_models import (
    ConflictCoreResult,
    EngineeringValidationReport,
    FindingCategory,
    ProofFinding,
)
from axiom.engineering.fluid import validate_fluid_properties
from axiom.engineering.hydraulic import validate_pump_hydraulics
from axiom.engineering.mechanical import validate_mechanical_and_materials
from axiom.engineering.operating_points import check_operating_case_compatibility
from axiom.engineering.proof_cache import ProofResultCache, compute_engineering_cache_key
from axiom.engineering.proof_registry import get_rule_metadata
from axiom.engineering.quantity_checks import validate_pump_quantities
from axiom.entities.models import PumpEntityModel, PumpLifecycleClass
from axiom.entities.quantity_resolver import ReconciledQuantities
from axiom.requirements.models import TechnicalRequirementIR
from axiom.requirements.statuses import EffectiveState

_SHARED_PROOF_CACHE = ProofResultCache()


def run_engineering_validation(
    *,
    tender_id: str,
    pumps: list[PumpEntityModel],
    quantities_by_pump: dict[str, ReconciledQuantities],
    technical_requirements: list[TechnicalRequirementIR],
    commercial_conditions: list[CommercialConditionModel] | None = None,
    use_cache: bool = True,
) -> EngineeringValidationReport:
    """Execute isolated, reproducible deterministic engineering and Z3 constraint proofs."""
    active_tech = [r for r in technical_requirements if r.effective_state == EffectiveState.EFFECTIVE]
    active_comm = [c for c in (commercial_conditions or []) if c.effective_state == EffectiveState.EFFECTIVE]

    cache_key = compute_engineering_cache_key(
        {
            "tender_id": tender_id,
            "rule_vers": "1.0.0",
            "pumps": [(p.pump_id, p.lifecycle_classification.value, p.equipment_tags) for p in pumps],
            "qtys": [
                (
                    pid,
                    q.total_supply_quantity,
                    q.operating_quantity,
                    q.standby_quantity,
                )
                for pid, q in sorted(quantities_by_pump.items())
            ],
            "tech": [
                (
                    r.requirement_id,
                    r.associated_pump_id,
                    r.canonical_parameter_name,
                    str(r.original_value),
                    r.original_unit,
                    str(r.normalized_value),
                    r.comparison_operator.value,
                    r.operating_condition.case_name if r.operating_condition else "",
                )
                for r in active_tech
            ],
            "comm": [
                (c.condition_id, c.category.value, str(c.threshold), c.operator.value)
                for c in active_comm
            ],
        }
    )

    if use_cache:
        cached = _SHARED_PROOF_CACHE.get(cache_key)
        if cached is not None:
            return EngineeringValidationReport(
                tender_id=cached.tender_id,
                calculations=list(cached.calculations),
                findings=list(cached.findings),
                conflict_cores=list(cached.conflict_cores),
                operating_points=list(cached.operating_points),
                definite_contradictions_count=cached.definite_contradictions_count,
                engineering_concerns_count=cached.engineering_concerns_count,
                advisories_count=cached.advisories_count,
                indeterminate_missing_count=cached.indeterminate_missing_count,
                cache_hits=cached.cache_hits + 1,
                requires_pump_curve_and_oem_data=True,
            )

    report = EngineeringValidationReport(tender_id=tender_id)
    reqs_by_pump: dict[str, list[TechnicalRequirementIR]] = {}
    project_wide_reqs: list[TechnicalRequirementIR] = []

    for r in active_tech:
        if r.associated_pump_id and r.project_scope == "pump":
            reqs_by_pump.setdefault(r.associated_pump_id, []).append(r)
        else:
            project_wide_reqs.append(r)

    # 1. Quantity checks across ALL pumps (including existing vs proposed separation)
    report.findings.extend(
        validate_pump_quantities(pumps=pumps, quantities_by_pump=quantities_by_pump)
    )

    # 2. Per-pump physics + Z3 proofs for active NEW_EQUIPMENT pumps
    scopes_to_evaluate: list[tuple[str | None, str, list[TechnicalRequirementIR], PumpEntityModel | None]] = []
    for p in pumps:
        if p.lifecycle_classification != PumpLifecycleClass.NEW_EQUIPMENT:
            continue
        ptag = p.equipment_tags[0] if p.equipment_tags else (p.original_names[0] if p.original_names else p.pump_id)
        p_reqs = [*reqs_by_pump.get(p.pump_id, []), *project_wide_reqs]
        scopes_to_evaluate.append((p.pump_id, ptag, p_reqs, p))

    if not scopes_to_evaluate and project_wide_reqs:
        scopes_to_evaluate.append((None, "tender_pump_scope", project_wide_reqs, None))

    r_z3 = get_rule_metadata("ENG-Z3-001")

    for pid, ptag, sc_reqs, pump_obj in scopes_to_evaluate:
        rho, fl_findings = validate_fluid_properties(
            pump_id=pid,
            pump_tag=ptag,
            requirements=sc_reqs,
        )
        report.findings.extend(fl_findings)

        compat, q_val, h_val, cases, op_findings, used_ids = check_operating_case_compatibility(
            pump_id=pid,
            pump_tag=ptag,
            requirements=sc_reqs,
        )
        report.findings.extend(op_findings)

        op_summary, hyd_calcs, hyd_findings = validate_pump_hydraulics(
            tender_id=tender_id,
            pump_id=pid,
            pump_tag=ptag,
            requirements=sc_reqs,
            rated_flow_m3h=q_val,
            rated_head_m=h_val,
            density_kg_m3=rho,
            cases_compatible=compat,
            cases_present=cases,
            case_req_ids=used_ids,
        )
        report.operating_points.append(op_summary)
        report.calculations.extend(hyd_calcs)
        report.findings.extend(hyd_findings)

        report.findings.extend(
            validate_electrical_constraints(pump_id=pid, pump_tag=ptag, requirements=sc_reqs)
        )
        report.findings.extend(
            validate_mechanical_and_materials(pump_id=pid, pump_tag=ptag, requirements=sc_reqs)
        )

        scope_key = pid or ptag
        constraints = compile_scope_constraints(
            scope_id=scope_key,
            technical_requirements=sc_reqs,
            commercial_conditions=active_comm if pump_obj == scopes_to_evaluate[0][3] else None,
            pump=pump_obj,
            reconciled_qty=quantities_by_pump.get(pid) if pid else None,
        )
        core: ConflictCoreResult = analyze_conflict_core(
            scope_id=scope_key,
            constraints=constraints,
            shrink_to_subset_minimal=True,
        )
        report.conflict_cores.append(core)
        if not core.is_satisfiable:
            report.findings.append(
                ProofFinding(
                    finding_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"z3:{scope_key}:{':'.join(core.conflicting_assertion_ids)}")),
                    rule_id=r_z3.rule_id,
                    rule_version=r_z3.rule_version,
                    pump_id=pid,
                    pump_tag=ptag,
                    finding_category=FindingCategory.DEFINITE_CONTRADICTION,
                    severity="critical",
                    title=f"Z3 constraint contradiction ({core.minimality_kind.value}) on {ptag}",
                    description=f"Mutually unsatisfiable constraints detected: {'; '.join(core.descriptions)}. ({core.note})",
                    input_requirement_ids=core.conflicting_requirement_ids,
                    equation=r_z3.equation,
                    normalized_inputs={"minimality_kind": core.minimality_kind.value},
                    intermediate_calculation={"conflicting_assertions": core.conflicting_assertion_ids},
                    result="UNSAT",
                    assumptions=[core.note],
                    suggested_clarification="Resolve conflicting min/max bounds, quantities, or materials highlighted in subset-minimal core.",
                )
            )

    # Tally metrics cleanly
    report.definite_contradictions_count = sum(
        1 for f in report.findings if f.finding_category == FindingCategory.DEFINITE_CONTRADICTION
    )
    report.engineering_concerns_count = sum(
        1 for f in report.findings if f.finding_category == FindingCategory.ENGINEERING_CONCERN
    )
    report.advisories_count = sum(
        1 for f in report.findings if f.finding_category == FindingCategory.ADVISORY
    )
    report.indeterminate_missing_count = sum(
        1 for c in report.calculations if c.status == "indeterminate_missing_data"
    )

    if use_cache:
        _SHARED_PROOF_CACHE.put(cache_key, report)
    return report
