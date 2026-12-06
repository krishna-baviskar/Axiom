"""Reverse Tender Reconstruction synthesizing obligations strictly from structured IR fields."""

from __future__ import annotations

from axiom.compliance.models import CommercialConditionModel
from axiom.requirements.models import (
    ComparisonOperator,
    LogicalConditionNode,
    RequirementModality,
    TechnicalRequirementIR,
)

_OP_SYMBOL: dict[ComparisonOperator, str] = {
    ComparisonOperator.EQ: "=",
    ComparisonOperator.NEQ: "!=",
    ComparisonOperator.GT: ">",
    ComparisonOperator.GTE: ">=",
    ComparisonOperator.LT: "<",
    ComparisonOperator.LTE: "<=",
    ComparisonOperator.BETWEEN: "between",
    ComparisonOperator.IN_SET: "in",
    ComparisonOperator.NOT_IN_SET: "not in",
    ComparisonOperator.CONTAINS: "contains",
    ComparisonOperator.MATCHES: "matches",
    ComparisonOperator.NONE: "",
}

_MODALITY_PHRASE: dict[RequirementModality, str] = {
    RequirementModality.MANDATORY: "shall satisfy",
    RequirementModality.PREFERRED: "should preferably satisfy",
    RequirementModality.INFORMATIONAL: "is recorded as",
    RequirementModality.PROHIBITION: "shall NOT",
    RequirementModality.CONDITIONAL: "shall conditionally satisfy",
}


def _render_logic_tree(node: LogicalConditionNode | None) -> str:
    if node is None:
        return ""
    if node.node_type == "predicate":
        op = _OP_SYMBOL.get(node.operator or ComparisonOperator.EQ, "")
        unit = f" {node.unit}" if node.unit else ""
        return f"({node.field or ''} {op} {node.value or ''}{unit})".strip()
    if not node.children:
        return ""
    joiner = f" {node.node_type.upper()} "
    if node.node_type == "not":
        return f"NOT ({_render_logic_tree(node.children[0])})"
    return f"({joiner.join(_render_logic_tree(ch) for ch in node.children)})"


def reconstruct_technical_obligation(req: TechnicalRequirementIR) -> str:
    """Reconstruct readable technical obligation strictly from structured IR fields (never copying raw prose)."""
    scope = f"pump {req.associated_pump_id}" if (req.project_scope == "pump" and req.associated_pump_id) else "project scope"
    mod_phrase = _MODALITY_PHRASE.get(req.modality, "shall satisfy")
    param = req.canonical_parameter_name.replace("_", " ")
    op_sym = _OP_SYMBOL.get(req.comparison_operator, "")

    if req.lower_bound is not None and req.upper_bound is not None:
        val_str = f"between {req.lower_bound} and {req.upper_bound} {req.normalized_unit or req.original_unit or ''}".strip()
    elif req.normalized_value is not None:
        unit_str = req.normalized_unit or req.original_unit or ""
        val_str = f"{op_sym} {req.normalized_value} {unit_str}".strip()
    else:
        unit_str = req.original_unit or ""
        val_str = f"{op_sym} {req.original_value} {unit_str}".strip()

    parts = [f"For {scope}, parameter '{param}' {mod_phrase} {val_str}".strip()]
    if req.operating_condition:
        parts.append(f"at operating case {req.operating_condition.case_name}")
    logic_str = _render_logic_tree(req.logical_expression)
    if logic_str:
        parts.append(f"under logic {logic_str}")
    if req.exceptions:
        parts.append(f"with exceptions: {'; '.join(req.exceptions)}")
    if req.dependencies:
        parts.append(f"depending on {', '.join(req.dependencies)}")
    return " ".join(parts) + "."


def reconstruct_commercial_obligation(cond: CommercialConditionModel) -> str:
    """Reconstruct readable commercial obligation strictly from structured fields (never copying original text)."""
    party = cond.responsible_party or "Bidder / Contractor"
    cat_label = cond.custom_category_label or cond.category.value.replace("_", " ")
    modal = "shall satisfy" if cond.criticality.value in {"dealbreaker", "high"} else "is subject to"
    op_sym = _OP_SYMBOL.get(cond.operator, "")

    parts = [f"{party} {modal} '{cat_label}'"]
    if cond.threshold is not None:
        unit_str = cond.normalized_unit or cond.measurement_unit or ""
        parts.append(f"at {op_sym} {cond.threshold} {unit_str}".strip())
    if cond.deadline:
        parts.append(f"by deadline [{cond.deadline}]")
    if cond.eligibility_period:
        parts.append(f"over period [{cond.eligibility_period}]")
    if cond.required_document:
        parts.append(f"submitting [{cond.required_document}]")
    logic_str = _render_logic_tree(cond.logical_condition_tree)
    if logic_str:
        parts.append(f"under logic {logic_str}")
    if cond.exceptions:
        parts.append(f"except [{'; '.join(cond.exceptions)}]")
    if cond.consequence_of_noncompliance:
        parts.append(f"or risk consequence [{cond.consequence_of_noncompliance}]")
    return " ".join(parts) + "."
