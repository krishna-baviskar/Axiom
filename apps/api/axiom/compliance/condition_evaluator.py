"""Three-valued Kleene evaluator for executable condition ASTs with explicit unknown tracking."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation

from axiom.compliance.logical_ast import (
    ConditionEvaluationResult,
    ConditionTraceItem,
    ExecutableConditionNode,
    ExecutableNodeKind,
    PredicateKind,
    TruthValue,
)
from axiom.compliance.manufacturer_profile import ManufacturerProfile


def _kleene_not(v: TruthValue) -> TruthValue:
    if v == TruthValue.SATISFIED:
        return TruthValue.UNSATISFIED
    if v == TruthValue.UNSATISFIED:
        return TruthValue.SATISFIED
    return TruthValue.UNKNOWN


def _kleene_and(vals: list[TruthValue]) -> TruthValue:
    if any(v == TruthValue.UNSATISFIED for v in vals):
        return TruthValue.UNSATISFIED
    if any(v == TruthValue.UNKNOWN for v in vals):
        return TruthValue.UNKNOWN
    return TruthValue.SATISFIED


def _kleene_or(vals: list[TruthValue]) -> TruthValue:
    if any(v == TruthValue.SATISFIED for v in vals):
        return TruthValue.SATISFIED
    if any(v == TruthValue.UNKNOWN for v in vals):
        return TruthValue.UNKNOWN
    return TruthValue.UNSATISFIED


def _to_decimal(val: object) -> Decimal | None:
    if isinstance(val, Decimal):
        return val
    if isinstance(val, (int, float)):
        return Decimal(str(val))
    if isinstance(val, str):
        try:
            return Decimal(val.replace(",", "").strip())
        except InvalidOperation:
            return None
    return None


def _eval_predicate(
    node: ExecutableConditionNode,
    profile: ManufacturerProfile | None,
    *,
    reference_year: int | None = None,
) -> tuple[TruthValue, list[str], str]:
    """Evaluate a leaf predicate against ManufacturerProfile; return UNKNOWN whenever data missing."""
    if profile is None:
        missing_label = node.required_item or node.field_name or "company_profile"
        return (
            TruthValue.UNKNOWN,
            [missing_label],
            f"Company profile not provided; '{missing_label}' is Unknown.",
        )

    fk = node.field_name or ""

    if node.unit and node.unit != "USD" and (
        node.predicate_kind == PredicateKind.EXPERIENCE_COUNT
        or fk in {"average_annual_turnover_usd", "net_worth_usd"}
    ):
        return (
            TruthValue.UNKNOWN,
            [f"currency_compatible_profile:{node.unit}"],
            f"Condition uses {node.unit}; the available monetary profile fields use USD.",
        )

    if node.predicate_kind == PredicateKind.EXPERIENCE_COUNT or fk == "completed_projects":
        if not profile.completed_projects:
            return (
                TruthValue.UNKNOWN,
                ["completed_projects"],
                "No completed project experience records provided by company profile.",
            )
        req_count = node.min_count or 1
        req_amt = _to_decimal(node.threshold_value) or Decimal("0")
        cur_yr = reference_year or date.today().year
        qualifying = []
        for proj in profile.completed_projects:
            if node.window_years is not None and proj.completion_year is not None:
                if (cur_yr - proj.completion_year) > node.window_years:
                    continue
            if proj.value_usd >= req_amt:
                qualifying.append(proj)
        if len(qualifying) >= req_count:
            return (
                TruthValue.SATISFIED,
                [],
                f"{len(qualifying)} project(s) >= {req_amt} USD meet required count {req_count}.",
            )
        return (
            TruthValue.UNSATISFIED,
            [],
            f"Only {len(qualifying)} project(s) >= {req_amt} USD found; requires {req_count}.",
        )

    if fk in {"average_annual_turnover_usd", "net_worth_usd"}:
        actual = getattr(profile, fk, None)
        if actual is None:
            return (TruthValue.UNKNOWN, [fk], f"Profile missing '{fk}'.")
        thresh = _to_decimal(node.threshold_value)
        if thresh is None:
            return (TruthValue.UNKNOWN, [fk], "Condition threshold unspecified.")
        ok = {
            "gte": actual >= thresh, "gt": actual > thresh,
            "lte": actual <= thresh, "lt": actual < thresh,
            "eq": actual == thresh, "neq": actual != thresh,
        }.get(node.operator)
        if ok is None:
            return (TruthValue.UNKNOWN, [fk], "Unsupported comparison operator.")
        return (
            TruthValue.SATISFIED if ok else TruthValue.UNSATISFIED,
            [],
            f"{fk} ({actual}) {'meets' if ok else 'fails'} threshold ({node.operator} {thresh}).",
        )

    if node.predicate_kind == PredicateKind.CERTIFICATION_REQUIRED or fk == "certifications":
        if not profile.certifications:
            return (
                TruthValue.UNKNOWN,
                [f"certification:{node.required_item}"],
                f"Company certifications list not provided to verify '{node.required_item}'.",
            )
        target_c = (node.required_item or "").lower().replace(" ", "")
        matched = any(target_c in c.lower().replace(" ", "") for c in profile.certifications)
        return (
            TruthValue.SATISFIED if matched else TruthValue.UNSATISFIED,
            [],
            f"Certification '{node.required_item}' {'present' if matched else 'absent'} in company certifications.",
        )

    if node.predicate_kind == PredicateKind.DOCUMENT_REQUIRED or fk == "available_documents":
        if not profile.available_documents:
            return (
                TruthValue.UNKNOWN,
                [f"document:{node.required_item}"],
                f"Document inventory not supplied to check '{node.required_item}'.",
            )
        target_d = (node.required_item or "").lower()
        matched = any(target_d in d.lower() or d.lower() in target_d for d in profile.available_documents)
        return (
            TruthValue.SATISFIED if matched else TruthValue.UNSATISFIED,
            [],
            f"Document '{node.required_item}' {'available' if matched else 'missing from supplied inventory'}.",
        )

    if fk == "max_delivery_lead_time_days":
        if profile.max_delivery_lead_time_days is None:
            return (
                TruthValue.UNKNOWN,
                ["max_delivery_lead_time_days"],
                "Company delivery lead time capability not provided.",
            )
        limit_days = _to_decimal(node.threshold_value) or Decimal("0")
        ok = Decimal(profile.max_delivery_lead_time_days) <= limit_days
        return (
            TruthValue.SATISFIED if ok else TruthValue.UNSATISFIED,
            [],
            f"Lead time {profile.max_delivery_lead_time_days}d vs tender limit {limit_days}d.",
        )

    if fk in {"approved_manufacturer_status", "bid_security_ready", "msme_or_exempt_status", "is_joint_venture"}:
        actual_bool = getattr(profile, fk, None)
        if actual_bool is None:
            return (TruthValue.UNKNOWN, [fk], f"Profile boolean flag '{fk}' not provided.")
        expected_bool = bool(node.threshold_value) if isinstance(node.threshold_value, bool) else True
        ok = actual_bool == expected_bool
        return (
            TruthValue.SATISFIED if ok else TruthValue.UNSATISFIED,
            [],
            f"{fk} is {actual_bool} (expected {expected_bool}).",
        )

    # Custom / unrecognized field checked against custom_qualifications only (never invented)
    if fk.startswith("qualification:"):
        c_key = fk.split(":", 1)[1]
        if c_key in profile.custom_qualifications:
            val = bool(profile.custom_qualifications[c_key])
            return (
                TruthValue.SATISFIED if val else TruthValue.UNSATISFIED,
                [],
                f"Custom qualification '{c_key}' evaluated from profile: {val}.",
            )
        return (
            TruthValue.UNKNOWN,
            [fk],
            f"No user-provided qualification status for '{c_key}'.",
        )

    return (TruthValue.UNKNOWN, [fk or "unspecified"], "Insufficient company profile evidence.")


def _eval_node(
    node: ExecutableConditionNode,
    profile: ManufacturerProfile | None,
    trace: list[ConditionTraceItem],
    *,
    reference_year: int | None = None,
) -> tuple[TruthValue, list[str], bool]:
    """Return (truth_value, missing_inputs, exemption_applied)."""
    if node.node_kind == ExecutableNodeKind.PREDICATE:
        tv, miss, rat = _eval_predicate(node, profile, reference_year=reference_year)
        trace.append(ConditionTraceItem(node_description=node.raw_clause[:120], truth_value=tv, missing_inputs=miss, rationale=rat))
        return (tv, miss, False)

    if node.node_kind == ExecutableNodeKind.NOT:
        sub_tv, sub_miss, sub_ex = _eval_node(node.children[0], profile, trace, reference_year=reference_year)
        inv = _kleene_not(sub_tv)
        trace.append(ConditionTraceItem(node_description=f"NOT({node.children[0].raw_clause[:80]})", truth_value=inv, missing_inputs=sub_miss))
        return (inv, sub_miss, sub_ex)

    if node.node_kind == ExecutableNodeKind.AND:
        sub_results = [_eval_node(ch, profile, trace, reference_year=reference_year) for ch in node.children]
        res_tv = _kleene_and([r[0] for r in sub_results])
        miss = list(dict.fromkeys(m for r in sub_results for m in r[1]))
        return (res_tv, miss, False)

    if node.node_kind == ExecutableNodeKind.OR:
        sub_results = [_eval_node(ch, profile, trace, reference_year=reference_year) for ch in node.children]
        res_tv = _kleene_or([r[0] for r in sub_results])
        # If satisfied via an OR branch, missing inputs on unchosen alternative branches are not blocking!
        miss = [] if res_tv == TruthValue.SATISFIED else list(dict.fromkeys(m for r in sub_results for m in r[1]))
        return (res_tv, miss, False)

    if node.node_kind == ExecutableNodeKind.EXEMPTION:
        base_node, exempt_node = node.children
        ex_tv, ex_miss, _ = _eval_node(exempt_node, profile, trace, reference_year=reference_year)
        # Evaluate exemption ONLY when its condition is established SATISFIED!
        if ex_tv == TruthValue.SATISFIED:
            trace.append(
                ConditionTraceItem(
                    node_description=f"EXEMPTION({exempt_node.raw_clause[:80]})",
                    truth_value=TruthValue.SATISFIED,
                    rationale="Exemption condition verified as SATISFIED.",
                )
            )
            return (TruthValue.SATISFIED, [], True)

        base_tv, base_miss, _ = _eval_node(base_node, profile, trace, reference_year=reference_year)
        if ex_tv == TruthValue.UNSATISFIED:
            return (base_tv, base_miss, False)

        # Exemption is UNKNOWN -> if base obligation already SATISFIED return SATISFIED, else UNKNOWN
        if base_tv == TruthValue.SATISFIED:
            return (TruthValue.SATISFIED, [], False)
        combined_miss = list(dict.fromkeys([*base_miss, *ex_miss]))
        return (TruthValue.UNKNOWN, combined_miss, False)

    if node.node_kind == ExecutableNodeKind.CONDITIONAL:
        cond_node, then_node = node.children
        c_tv, c_miss, _ = _eval_node(cond_node, profile, trace, reference_year=reference_year)
        if c_tv == TruthValue.UNSATISFIED:
            return (TruthValue.SATISFIED, [], False)  # Condition not triggered
        if c_tv == TruthValue.UNKNOWN:
            return (TruthValue.UNKNOWN, c_miss, False)
        return _eval_node(then_node, profile, trace, reference_year=reference_year)

    return (TruthValue.UNKNOWN, [], False)


def evaluate_condition_ast(
    *,
    condition_id: str,
    category: str,
    original_obligation: str,
    ast: ExecutableConditionNode,
    profile: ManufacturerProfile | None,
    reference_year: int | None = None,
) -> ConditionEvaluationResult:
    """Evaluate a parsed condition AST using Kleene three-valued logic without guessing."""
    trace: list[ConditionTraceItem] = []
    tv, miss, ex_applied = _eval_node(ast, profile, trace, reference_year=reference_year)
    if tv == TruthValue.SATISFIED:
        expl = "Exempted by verified exemption rule." if ex_applied else "Satisfied against provided company profile."
    elif tv == TruthValue.UNSATISFIED:
        expl = "Unsatisfied against provided company profile values."
    else:
        expl = f"Unknown: missing company information ({', '.join(miss) if miss else 'profile incomplete'})."

    return ConditionEvaluationResult(
        condition_id=condition_id,
        category=category,
        truth_value=tv,
        original_obligation=original_obligation,
        missing_inputs=miss,
        exemption_applied=ex_applied,
        explanation=expl,
        trace=trace,
    )
