"""Canonical semantic fingerprints preventing value-only collisions and preserving all evidence."""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from typing import Iterable

from axiom.compliance.models import CommercialConditionModel
from axiom.engineering.unit_registry import (
    ENGINEERING_UNIT_MAP,
    get_engineering_unit_registry,
)
from axiom.requirements.evidence import EvidenceRef
from axiom.requirements.models import TechnicalRequirementIR, ToleranceSpec


def resolve_unit_dimension(unit_str: str | None) -> str:
    """Resolve canonical Pint dimensionality string (e.g., [length], [power]) safely."""
    if not unit_str or not unit_str.strip():
        return "dimensionless"
    low = unit_str.strip().lower()
    if low in {"%", "percent"}:
        return "percent"
    if low in ENGINEERING_UNIT_MAP:
        pint_expr, canonical_label, family, _ = ENGINEERING_UNIT_MAP[low]
        ureg = get_engineering_unit_registry()
        try:
            dim = str(ureg.parse_expression(pint_expr).dimensionality)
            return f"{family}:{dim}"
        except Exception:
            return f"{family}:{canonical_label}"
    ureg = get_engineering_unit_registry()
    try:
        q = ureg.parse_units(unit_str.strip())
        return str(q.dimensionality)
    except Exception:
        return f"raw_unit:{low}"


def _canonical_tolerance(tol: ToleranceSpec | None) -> str:
    if tol is None:
        return "none"
    return f"+{tol.plus or 0}/-{tol.minus or 0}:{tol.unit or ''}:{tol.basis}"


def compute_semantic_fingerprint(req: TechnicalRequirementIR) -> str:
    """Compute canonical fingerprint across entity, parameter, normalized value, unit dimension,
    comparison operator, operating condition, scope, modality, and applicability.
    Never merges two requirements merely because raw numbers match!
    """
    entity_key = req.associated_pump_id or f"scope:{req.project_scope}"
    unit_ref = req.normalized_unit or req.original_unit
    dim = resolve_unit_dimension(unit_ref)

    norm_val = (
        f"{Decimal(str(req.normalized_value)).normalize()}"
        if isinstance(req.normalized_value, (Decimal, int, float))
        else str(req.normalized_value or req.original_value).strip().lower()
    )
    op_case = req.operating_condition.case_name.lower() if req.operating_condition else "unspecified"
    op_temp = (req.operating_condition.temperature or "").strip().lower() if req.operating_condition else ""
    op_press = (req.operating_condition.pressure or "").strip().lower() if req.operating_condition else ""

    payload = {
        "entity": entity_key,
        "parameter": req.canonical_parameter_name.strip().lower(),
        "normalized_value": norm_val,
        "lower_bound": str(req.lower_bound) if req.lower_bound is not None else "",
        "upper_bound": str(req.upper_bound) if req.upper_bound is not None else "",
        "tolerance": _canonical_tolerance(req.tolerance),
        "unit_canonical": (unit_ref or "").strip(),
        "unit_dimension": dim,
        "operator": req.comparison_operator.value,
        "operating_case": op_case,
        "operating_temp": op_temp,
        "operating_pressure": op_press,
        "scope_kind": req.applicability.scope_kind,
        "applies_to": sorted(req.applicability.applies_to_tags),
        "excluded_tags": sorted(req.applicability.excluded_tags),
        "condition_note": (req.applicability.condition_note or "").strip().lower(),
        "modality": req.modality.value,
        "exceptions": sorted(e.strip().lower() for e in req.exceptions),
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def compute_commercial_fingerprint(cond: CommercialConditionModel) -> str:
    payload = {
        "category": cond.category.value,
        "custom": (cond.custom_category_label or "").strip().lower(),
        "threshold": str(cond.normalized_threshold or cond.threshold or "").strip().lower(),
        "unit_dimension": resolve_unit_dimension(cond.normalized_unit or cond.measurement_unit),
        "operator": cond.operator.value,
        "required_document": (cond.required_document or "").strip().lower(),
        "deadline": (cond.deadline or "").strip().lower(),
        "exceptions": sorted(e.strip().lower() for e in cond.exceptions),
        "criticality": cond.criticality.value,
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def are_requirements_semantically_equivalent(
    a: TechnicalRequirementIR,
    b: TechnicalRequirementIR,
    *,
    rel_tol: Decimal = Decimal("0.0001"),
) -> bool:
    """Compare normalized semantics strictly respecting unit dimensionality, operator, modality, and tolerance."""
    if (a.associated_pump_id or a.project_scope) != (b.associated_pump_id or b.project_scope):
        return False
    if a.canonical_parameter_name != b.canonical_parameter_name:
        return False
    if resolve_unit_dimension(a.normalized_unit or a.original_unit) != resolve_unit_dimension(
        b.normalized_unit or b.original_unit
    ):
        return False
    if a.comparison_operator != b.comparison_operator or a.modality != b.modality:
        return False
    a_case = a.operating_condition.case_name if a.operating_condition else "unspecified"
    b_case = b.operating_condition.case_name if b.operating_condition else "unspecified"
    if a_case != b_case or _canonical_tolerance(a.tolerance) != _canonical_tolerance(b.tolerance):
        return False
    if a.applicability != b.applicability or sorted(a.exceptions) != sorted(b.exceptions):
        return False

    if isinstance(a.normalized_value, Decimal) and isinstance(b.normalized_value, Decimal):
        scale = max(abs(a.normalized_value), abs(b.normalized_value), Decimal("1"))
        return abs(a.normalized_value - b.normalized_value) <= (rel_tol * scale)
    return str(a.normalized_value or a.original_value).strip().lower() == str(
        b.normalized_value or b.original_value
    ).strip().lower()


def merge_preserving_evidence(reqs: Iterable[TechnicalRequirementIR]) -> list[TechnicalRequirementIR]:
    """Deduplicate ONLY requirements sharing full semantic fingerprints while preserving ALL EvidenceRefs."""
    merged: dict[str, TechnicalRequirementIR] = {}
    for req in reqs:
        fp = compute_semantic_fingerprint(req)
        req.semantic_fingerprint = fp
        existing = merged.get(fp)
        if existing is None:
            merged[fp] = req.model_copy(deep=True)
            continue
        seen_ev_ids = {ev.evidence_id for ev in existing.evidence_references}
        for ev in req.evidence_references:
            if ev.evidence_id not in seen_ev_ids:
                existing.evidence_references.append(ev)
                seen_ev_ids.add(ev.evidence_id)
    return list(merged.values())
