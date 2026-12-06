"""Typed three-valued executable logical expression trees for commercial and eligibility clauses."""

from __future__ import annotations

from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


class TruthValue(StrEnum):
    """Three-valued Kleene compliance truth states (never assume missing company data is satisfied)."""

    SATISFIED = "satisfied"
    UNSATISFIED = "unsatisfied"
    UNKNOWN = "unknown"


class ExecutableNodeKind(StrEnum):
    AND = "and"
    OR = "or"
    NOT = "not"
    CONDITIONAL = "conditional"  # children = [condition, consequent]
    EXEMPTION = "exemption"      # children = [base_obligation, exempt_when]
    PREDICATE = "predicate"


class PredicateKind(StrEnum):
    COMPARISON = "comparison"
    RANGE = "range"
    TIME_WINDOW = "time_window"
    EXPERIENCE_COUNT = "experience_count"
    DOCUMENT_REQUIRED = "document_required"
    CERTIFICATION_REQUIRED = "certification_required"
    STATUS_CHECK = "status_check"
    APPLICABILITY = "applicability"


class ExecutableConditionNode(BaseModel):
    """Recursive executable condition AST supporting AND/OR/NOT/CONDITIONAL/EXEMPTION & leaf predicates."""

    node_kind: ExecutableNodeKind
    predicate_kind: PredicateKind | None = None
    field_name: str | None = None
    operator: Literal["gte", "lte", "gt", "lt", "eq", "neq", "between", "contains", "in_set"] | None = None
    threshold_value: Decimal | str | bool | None = None
    upper_value: Decimal | str | None = None
    unit: str | None = None
    min_count: int | None = None
    window_years: int | None = None
    required_item: str | None = None
    raw_clause: str = ""
    children: list["ExecutableConditionNode"] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_arity(self) -> "ExecutableConditionNode":
        if self.node_kind == ExecutableNodeKind.NOT and len(self.children) != 1:
            raise ValueError("NOT node requires exactly 1 child")
        if self.node_kind in {ExecutableNodeKind.CONDITIONAL, ExecutableNodeKind.EXEMPTION} and len(self.children) != 2:
            raise ValueError(f"{self.node_kind.value} node requires exactly 2 children")
        if self.node_kind in {ExecutableNodeKind.AND, ExecutableNodeKind.OR} and len(self.children) < 1:
            raise ValueError(f"{self.node_kind.value} node requires >= 1 child")
        return self


ExecutableConditionNode.model_rebuild()


class ConditionTraceItem(BaseModel):
    node_description: str
    truth_value: TruthValue
    missing_inputs: list[str] = Field(default_factory=list)
    rationale: str = ""


class ConditionEvaluationResult(BaseModel):
    condition_id: str
    category: str
    truth_value: TruthValue
    original_obligation: str
    missing_inputs: list[str] = Field(default_factory=list)
    exemption_applied: bool = False
    explanation: str
    trace: list[ConditionTraceItem] = Field(default_factory=list)
