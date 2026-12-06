"""Separated engineering calculation, counterfactual simulation, and validation finding models."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field

from axiom.requirements.statuses import DataOriginKind


class DerivedEngineeringCalculation(BaseModel):
    """Explicitly isolated physics calculation (never stored or treated as extracted tender fact)."""

    calculation_id: str
    tender_id: str
    pump_id: str | None = None
    origin_kind: Literal[DataOriginKind.DERIVED_ENGINEERING_CALCULATION] = (
        DataOriginKind.DERIVED_ENGINEERING_CALCULATION
    )
    calculation_name: str
    status: Literal["pass", "warning", "fail", "indeterminate_missing_data"]
    input_requirement_ids: list[str] = Field(default_factory=list)
    inputs_used: dict[str, Any] = Field(default_factory=dict)
    explicit_assumptions: dict[str, Any] = Field(default_factory=dict)
    result_value: Decimal | str | None = None
    result_unit: str | None = None
    outputs: dict[str, Any] = Field(default_factory=dict)
    explanation: str
    computed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class HypotheticalSimulation(BaseModel):
    """Non-destructive counterfactual scenario isolated from extracted tender facts."""

    simulation_id: str
    tender_id: str
    pump_id: str | None = None
    origin_kind: Literal[DataOriginKind.HYPOTHETICAL_SIMULATION] = (
        DataOriginKind.HYPOTHETICAL_SIMULATION
    )
    scenario_name: str
    overrides: dict[str, Any] = Field(default_factory=dict)
    derived_calculations: list[DerivedEngineeringCalculation] = Field(default_factory=list)
    conflicts_resolved: list[str] = Field(default_factory=list)
    conflicts_introduced: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ValidationFindingModel(BaseModel):
    finding_id: str
    tender_id: str
    entity_id: str | None = None
    requirement_id: str | None = None
    finding_type: str
    severity: Literal["critical", "high", "medium", "low"]
    title: str
    description: str
    origin_kind: DataOriginKind
    involved_ids: list[str] = Field(default_factory=list)
    minimal_unsat_core: list[str] = Field(default_factory=list)
    inputs: dict[str, Any] = Field(default_factory=dict)
    assumptions: dict[str, Any] = Field(default_factory=dict)
    results: dict[str, Any] = Field(default_factory=dict)
    resolution_status: str = "open"
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
