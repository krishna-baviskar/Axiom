"""Phase 7 structured engineering proof, contradiction, solver core, and boundary models."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from axiom.engineering.models import DerivedEngineeringCalculation, HypotheticalSimulation


class FindingCategory(StrEnum):
    DEFINITE_CONTRADICTION = "definite_contradiction"
    ENGINEERING_CONCERN = "engineering_concern"
    ADVISORY = "advisory"
    INDETERMINATE_MISSING_DATA = "indeterminate_missing_data"


class CoreMinimalityKind(StrEnum):
    Z3_UNSAT_CORE = "z3_unsat_core"
    SUBSET_MINIMAL_CONFLICT = "subset_minimal_conflict"
    PROVEN_MINIMUM_CARDINALITY = "proven_minimum_cardinality"


class RuleMetadata(BaseModel):
    model_config = ConfigDict(frozen=True)

    rule_id: str
    rule_version: str
    title: str
    domain: str
    equation: str
    applicability: str


class ProofFinding(BaseModel):
    """Auditable deterministic contradiction or engineering concern isolated from raw facts."""

    finding_id: str
    rule_id: str
    rule_version: str
    pump_id: str | None = None
    pump_tag: str | None = None
    finding_category: FindingCategory
    severity: Literal["critical", "high", "medium", "low"]
    title: str
    description: str
    input_requirement_ids: list[str] = Field(default_factory=list)
    supporting_evidence_ids: list[str] = Field(default_factory=list)
    equation: str
    normalized_inputs: dict[str, Any] = Field(default_factory=dict)
    intermediate_calculation: dict[str, Any] = Field(default_factory=dict)
    result: str
    assumptions: list[str] = Field(default_factory=list)
    applicability_limitations: list[str] = Field(default_factory=list)
    suggested_clarification: str | None = None


class TrackedConstraint(BaseModel):
    """Discrete, logical, or linear arithmetic assertion traced back to a source requirement."""

    assertion_id: str
    scope_id: str
    parameter_key: str
    requirement_id: str | None = None
    description: str
    predicate_kind: Literal["bounds_gte", "bounds_lte", "bounds_eq", "bounds_gt", "bounds_lt", "bounds_neq", "qty_sum", "qty_nonneg", "date_order", "exclusive_value"]
    variable_name: str
    rhs_value: Decimal | float | str | None = None
    secondary_var: str | None = None
    group_key: str | None = None


class ConflictCoreResult(BaseModel):
    """Solver unsatisfiability explanation distinguishing raw core vs subset-minimal vs cardinality-minimal."""

    scope_id: str
    is_satisfiable: bool
    minimality_kind: CoreMinimalityKind
    conflicting_assertion_ids: list[str] = Field(default_factory=list)
    conflicting_requirement_ids: list[str] = Field(default_factory=list)
    descriptions: list[str] = Field(default_factory=list)
    note: str = ""


class OperatingPointSummary(BaseModel):
    pump_id: str | None = None
    pump_tag: str
    operating_cases_present: list[str] = Field(default_factory=list)
    rated_flow_m3h: Decimal | None = None
    rated_head_m: Decimal | None = None
    density_kg_m3: Decimal | None = None
    efficiency_pct: Decimal | None = None
    motor_power_kw: Decimal | None = None
    hydraulic_power_kw: Decimal | None = None
    shaft_power_kw: Decimal | None = None
    npsha_m: Decimal | None = None
    npshr_m: Decimal | None = None
    requires_pump_curve_and_oem_data: bool = True
    feasibility_disclaimer: str = (
        "Hydraulic checks evaluate stated operating points only; complete pump selection requires OEM performance curves, BEP, and full operating cases."
    )


class CounterfactualRequest(BaseModel):
    pump_id: str | None = None
    scenario_name: str = "What-If Hypothetical Scenario"
    flow_m3h: Decimal | None = None
    head_m: Decimal | None = None
    motor_power_kw: Decimal | None = None
    efficiency_pct: Decimal | None = None
    density_kg_m3: Decimal | None = None
    duty_quantity: int | None = None
    standby_quantity: int | None = None
    total_supply_quantity: int | None = None


class CounterfactualOutcome(BaseModel):
    simulation: HypotheticalSimulation
    max_flow_at_fixed_head_and_power_m3h: Decimal | None = None
    max_head_at_fixed_flow_and_power_m: Decimal | None = None
    required_shaft_power_kw: Decimal | None = None
    required_hydraulic_power_kw: Decimal | None = None
    solver_satisfiable: bool = True
    remaining_findings: list[ProofFinding] = Field(default_factory=list)
    disclaimer: str = (
        "HYPOTHETICAL SIMULATION ONLY — simulated values and feasibility boundaries are NOT tender facts and NOT approved engineering designs."
    )


@dataclass(slots=True)
class EngineeringValidationReport:
    tender_id: str
    calculations: list[DerivedEngineeringCalculation] = field(default_factory=list)
    findings: list[ProofFinding] = field(default_factory=list)
    conflict_cores: list[ConflictCoreResult] = field(default_factory=list)
    operating_points: list[OperatingPointSummary] = field(default_factory=list)
    definite_contradictions_count: int = 0
    engineering_concerns_count: int = 0
    advisories_count: int = 0
    indeterminate_missing_count: int = 0
    cache_hits: int = 0
    requires_pump_curve_and_oem_data: bool = True
