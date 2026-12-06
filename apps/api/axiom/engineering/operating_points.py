"""Operating-case grouping and flow/head boundary compatibility validation."""

from __future__ import annotations

import uuid
from decimal import Decimal

from axiom.engineering.engineering_models import FindingCategory, ProofFinding
from axiom.engineering.normalization import normalize_engineering_quantity
from axiom.engineering.proof_registry import get_rule_metadata
from axiom.requirements.models import ParameterValueType, TechnicalRequirementIR
from axiom.requirements.statuses import EffectiveState


def _case_name(req: TechnicalRequirementIR) -> str:
    if req.operating_condition and req.operating_condition.case_name:
        return req.operating_condition.case_name.strip().lower()
    txt = req.original_wording.lower()
    for candidate in ("shutoff", "shut-off", "runout", "minimum", "normal", "maximum", "rated"):
        if candidate in txt:
            return candidate.replace("-", "")
    return "rated"


def _dec(req: TechnicalRequirementIR, target_unit: str) -> Decimal | None:
    if req.value_type == ParameterValueType.RANGE and req.upper_bound is not None:
        if req.normalized_unit == target_unit:
            return req.upper_bound
        return normalize_engineering_quantity(str(req.upper_bound), req.normalized_unit or req.original_unit, target_unit=target_unit).decimal_value
    if isinstance(req.normalized_value, Decimal) and req.normalized_unit == target_unit:
        return req.normalized_value
    return normalize_engineering_quantity(str(req.original_value), req.original_unit, target_unit=target_unit).decimal_value


def check_operating_case_compatibility(
    *,
    pump_id: str | None,
    pump_tag: str,
    requirements: list[TechnicalRequirementIR],
) -> tuple[bool, Decimal | None, Decimal | None, list[str], list[ProofFinding], list[str]]:
    """Verify operating-condition compatibility before combining rated Q and H values.

    Returns: (cases_compatible, rated_flow_m3h, rated_head_m, cases_present, findings, used_req_ids)
    """
    findings: list[ProofFinding] = []
    active = [r for r in requirements if r.effective_state == EffectiveState.EFFECTIVE]
    rule_op = get_rule_metadata("ENG-OP-001")
    rule_hyd4 = get_rule_metadata("ENG-HYD-004")

    flows_by_case: dict[str, tuple[Decimal, TechnicalRequirementIR]] = {}
    heads_by_case: dict[str, tuple[Decimal, TechnicalRequirementIR]] = {}
    cases_seen: set[str] = set()

    for r in active:
        c = _case_name(r)
        if r.canonical_parameter_name in {"rated_flow", "minimum_flow", "maximum_flow"}:
            cases_seen.add(c)
            q_val = _dec(r, "m^3/h")
            if q_val is not None:
                key_c = "minimum" if r.canonical_parameter_name == "minimum_flow" else ("maximum" if r.canonical_parameter_name == "maximum_flow" else c)
                flows_by_case[key_c] = (q_val, r)
        elif r.canonical_parameter_name in {"differential_head", "discharge_head"}:
            cases_seen.add(c)
            h_val = _dec(r, "m")
            if h_val is not None:
                heads_by_case[c] = (h_val, r)

    # Check Q_min <= Q_rated <= Q_max ordering
    q_min = flows_by_case.get("minimum")
    q_rated = flows_by_case.get("rated") or flows_by_case.get("normal")
    q_max = flows_by_case.get("maximum") or flows_by_case.get("runout")

    if q_min and q_rated and q_min[0] > q_rated[0]:
        findings.append(
            ProofFinding(
                finding_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"op:qmin_qrated:{pump_tag}:{q_min[1].requirement_id}")),
                rule_id=rule_hyd4.rule_id,
                rule_version=rule_hyd4.rule_version,
                pump_id=pump_id,
                pump_tag=pump_tag,
                finding_category=FindingCategory.DEFINITE_CONTRADICTION,
                severity="critical",
                title=f"Minimum flow exceeds rated flow on {pump_tag}",
                description=f"Stated minimum flow ({q_min[0]} m^3/h) > rated flow ({q_rated[0]} m^3/h).",
                input_requirement_ids=[q_min[1].requirement_id, q_rated[1].requirement_id],
                supporting_evidence_ids=[ev.evidence_id for r in (q_min[1], q_rated[1]) for ev in r.evidence_references],
                equation=rule_hyd4.equation,
                normalized_inputs={"minimum_flow_m3h": str(q_min[0]), "rated_flow_m3h": str(q_rated[0])},
                result="CONTRADICTION: Q_min > Q_rated",
                suggested_clarification="Verify rated flow vs MCSF values on datasheet.",
            )
        )

    if q_rated and q_max and q_rated[0] > q_max[0]:
        findings.append(
            ProofFinding(
                finding_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"op:qrated_qmax:{pump_tag}:{q_rated[1].requirement_id}")),
                rule_id=rule_hyd4.rule_id,
                rule_version=rule_hyd4.rule_version,
                pump_id=pump_id,
                pump_tag=pump_tag,
                finding_category=FindingCategory.DEFINITE_CONTRADICTION,
                severity="critical",
                title=f"Rated flow exceeds maximum flow on {pump_tag}",
                description=f"Stated rated flow ({q_rated[0]} m^3/h) > maximum flow ({q_max[0]} m^3/h).",
                input_requirement_ids=[q_rated[1].requirement_id, q_max[1].requirement_id],
                supporting_evidence_ids=[ev.evidence_id for r in (q_rated[1], q_max[1]) for ev in r.evidence_references],
                equation=rule_hyd4.equation,
                normalized_inputs={"rated_flow_m3h": str(q_rated[0]), "maximum_flow_m3h": str(q_max[0])},
                result="CONTRADICTION: Q_rated > Q_max",
                suggested_clarification="Confirm maximum/runout capacity vs rated duty flow.",
            )
        )

    # Check operating-case compatibility between available Q and available H before computing power
    chosen_q = flows_by_case.get("rated") or flows_by_case.get("normal")
    chosen_h = heads_by_case.get("rated") or heads_by_case.get("normal")

    if chosen_q is not None and chosen_h is None and heads_by_case:
        only_case, (only_h, only_h_req) = next(iter(heads_by_case.items()))
        findings.append(
            ProofFinding(
                finding_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"op:mismatch:{pump_tag}:{only_case}")),
                rule_id=rule_op.rule_id,
                rule_version=rule_op.rule_version,
                pump_id=pump_id,
                pump_tag=pump_tag,
                finding_category=FindingCategory.ENGINEERING_CONCERN,
                severity="high",
                title=f"Incompatible operating conditions on {pump_tag}: '{only_case}' head vs 'rated' flow",
                description=(
                    f"Flow ({chosen_q[0]} m^3/h) is under rated/normal duty, while head ({only_h} m) "
                    f"was stated under '{only_case}' condition; hydraulic power calculation blocked to prevent false mixing."
                ),
                input_requirement_ids=[chosen_q[1].requirement_id, only_h_req.requirement_id],
                supporting_evidence_ids=[ev.evidence_id for r in (chosen_q[1], only_h_req) for ev in r.evidence_references],
                equation=rule_op.equation,
                normalized_inputs={"flow_case": "rated", "head_case": only_case, "head_m": str(only_h)},
                result="BLOCKED: incompatible operating cases",
                suggested_clarification=f"Request rated differential head separately from {only_case} head.",
            )
        )
        return (False, chosen_q[0], None, sorted(cases_seen), findings, [chosen_q[1].requirement_id, only_h_req.requirement_id])

    used_ids: list[str] = []
    if chosen_q:
        used_ids.append(chosen_q[1].requirement_id)
    if chosen_h:
        used_ids.append(chosen_h[1].requirement_id)

    return (
        True,
        chosen_q[0] if chosen_q else None,
        chosen_h[0] if chosen_h else None,
        sorted(cases_seen),
        findings,
        used_ids,
    )
