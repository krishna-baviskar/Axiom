"""Requirement Intermediate Representation (IR), compound logic, and extensible parameter registry."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from axiom.requirements.evidence import EvidenceRef
from axiom.requirements.statuses import (
    DataOriginKind,
    EffectiveState,
    MissingDataExplanation,
    ResolutionStatus,
    VerificationStatus,
)


class ParameterValueType(StrEnum):
    SCALAR = "scalar"
    RANGE = "range"
    CATEGORICAL = "categorical"
    TEXTUAL = "textual"
    LOGICAL = "logical"
    LIST = "list"
    STRUCTURED_OBJECT = "structured_object"


class ComparisonOperator(StrEnum):
    EQ = "eq"
    NEQ = "neq"
    GT = "gt"
    GTE = "gte"
    LT = "lt"
    LTE = "lte"
    BETWEEN = "between"
    IN_SET = "in_set"
    NOT_IN_SET = "not_in_set"
    CONTAINS = "contains"
    MATCHES = "matches"
    NONE = "none"


class RequirementModality(StrEnum):
    MANDATORY = "mandatory"
    PREFERRED = "preferred"
    INFORMATIONAL = "informational"
    PROHIBITION = "prohibition"
    CONDITIONAL = "conditional"


class RequirementCategory(StrEnum):
    HYDRAULIC = "hydraulic"
    FLUID_PROPERTIES = "fluid_properties"
    MECHANICAL = "mechanical"
    MATERIALS = "materials"
    SEALING_AUXILIARIES = "sealing_auxiliaries"
    DRIVER_ELECTRICAL = "driver_electrical"
    INSTRUMENTATION_CONTROLS = "instrumentation_controls"
    TESTING_INSPECTION = "testing_inspection"
    DOCUMENTATION = "documentation"
    COATING_PACKAGING = "coating_packaging"
    COMMERCIAL = "commercial"
    ELIGIBILITY = "eligibility"
    SERVICE = "service"
    UNUSUAL_BESPOKE = "unusual_bespoke"


class ToleranceSpec(BaseModel):
    model_config = ConfigDict(frozen=True)

    plus: Decimal | None = None
    minus: Decimal | None = None
    unit: str | None = None
    basis: Literal["absolute", "percentage", "standard_clause"] = "absolute"
    raw_text: str | None = None


class OperatingCondition(BaseModel):
    model_config = ConfigDict(frozen=True)

    case_name: str = "rated"
    temperature: str | None = None
    pressure: str | None = None
    fluid_state: str | None = None
    notes: str | None = None


class ApplicabilityScope(BaseModel):
    model_config = ConfigDict(frozen=True)

    scope_kind: Literal["pump", "pump_group", "project_wide", "site", "option"] = "pump"
    applies_to_tags: list[str] = Field(default_factory=list)
    excluded_tags: list[str] = Field(default_factory=list)
    condition_note: str | None = None


class LogicalConditionNode(BaseModel):
    """Recursive boolean logic tree preserving compound AND / OR / NOT / XOR requirements."""

    node_type: Literal["and", "or", "not", "xor", "predicate"]
    field: str | None = None
    operator: ComparisonOperator | None = None
    value: Any = None
    unit: str | None = None
    raw_clause: str | None = None
    children: list["LogicalConditionNode"] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_structure(self) -> "LogicalConditionNode":
        if self.node_type == "predicate":
            if not self.field and not self.raw_clause:
                raise ValueError("Predicate LogicalConditionNode requires field or raw_clause")
        elif self.node_type == "not":
            if len(self.children) != 1:
                raise ValueError("NOT LogicalConditionNode requires exactly 1 child")
        elif len(self.children) < 2:
            raise ValueError(f"{self.node_type.upper()} LogicalConditionNode requires >= 2 children")
        return self


LogicalConditionNode.model_rebuild()


class RequirementRevisionRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    revision_num: int = Field(ge=1)
    source_document_id: str
    source_fragment_id: str | None = None
    change_type: Literal["created", "amended", "superseded", "restored", "clarified", "human_override"]
    previous_value_summary: str | None = None
    new_value_summary: str
    rationale: str
    effective_date_str: str | None = None
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ParameterDefinition(BaseModel):
    model_config = ConfigDict(frozen=True)

    canonical_name: str
    category: RequirementCategory
    expected_value_type: ParameterValueType
    canonical_unit: str | None = None
    aliases: list[str] = Field(default_factory=list)
    is_core_pump_param: bool = True
    description: str = ""


class ParameterRegistry:
    """Extensible registry allowing known pump specs plus arbitrary unseen technical parameters."""

    def __init__(self) -> None:
        self._definitions: dict[str, ParameterDefinition] = {}
        self._register_defaults()

    def _register_defaults(self) -> None:
        defaults = [
            # 1. Identity and scope
            ParameterDefinition(canonical_name="pump_type", category=RequirementCategory.MECHANICAL, expected_value_type=ParameterValueType.CATEGORICAL, aliases=["pump type", "pump family", "configuration"]),
            ParameterDefinition(canonical_name="application", category=RequirementCategory.HYDRAULIC, expected_value_type=ParameterValueType.TEXTUAL, aliases=["service", "pump service", "duty service"]),
            ParameterDefinition(canonical_name="equipment_tag", category=RequirementCategory.MECHANICAL, expected_value_type=ParameterValueType.CATEGORICAL, aliases=["tag no", "tag number", "item no"]),
            ParameterDefinition(canonical_name="quantity", category=RequirementCategory.MECHANICAL, expected_value_type=ParameterValueType.SCALAR, aliases=["qty", "no. of pumps", "number required"]),
            ParameterDefinition(canonical_name="duty_standby_arrangement", category=RequirementCategory.MECHANICAL, expected_value_type=ParameterValueType.TEXTUAL, aliases=["arrangement", "duty/standby", "operation mode"]),
            ParameterDefinition(canonical_name="installation_location", category=RequirementCategory.MECHANICAL, expected_value_type=ParameterValueType.TEXTUAL, aliases=["location", "area", "plant area"]),
            # 2. Hydraulic requirements
            ParameterDefinition(canonical_name="rated_flow", category=RequirementCategory.HYDRAULIC, expected_value_type=ParameterValueType.SCALAR, canonical_unit="m^3/h", aliases=["flow rate", "capacity", "rated capacity", "discharge flow"]),
            ParameterDefinition(canonical_name="minimum_flow", category=RequirementCategory.HYDRAULIC, expected_value_type=ParameterValueType.SCALAR, canonical_unit="m^3/h", aliases=["min flow", "minimum continuous stable flow", "mcsf"]),
            ParameterDefinition(canonical_name="maximum_flow", category=RequirementCategory.HYDRAULIC, expected_value_type=ParameterValueType.SCALAR, canonical_unit="m^3/h", aliases=["max flow", "runout flow", "rated max flow"]),
            ParameterDefinition(canonical_name="differential_head", category=RequirementCategory.HYDRAULIC, expected_value_type=ParameterValueType.SCALAR, canonical_unit="m", aliases=["TDH", "total dynamic head", "differential head", "pump head"]),
            ParameterDefinition(canonical_name="design_pressure", category=RequirementCategory.HYDRAULIC, expected_value_type=ParameterValueType.SCALAR, canonical_unit="barg", aliases=["mawp", "working pressure", "operating pressure", "casing pressure"]),
            ParameterDefinition(canonical_name="suction_head", category=RequirementCategory.HYDRAULIC, expected_value_type=ParameterValueType.SCALAR, canonical_unit="m", aliases=["suction pressure", "inlet head"]),
            ParameterDefinition(canonical_name="discharge_head", category=RequirementCategory.HYDRAULIC, expected_value_type=ParameterValueType.SCALAR, canonical_unit="m", aliases=["discharge pressure", "outlet head"]),
            ParameterDefinition(canonical_name="differential_pressure", category=RequirementCategory.HYDRAULIC, expected_value_type=ParameterValueType.SCALAR, canonical_unit="bar", aliases=["delta p", "dp"]),
            ParameterDefinition(canonical_name="npsha", category=RequirementCategory.HYDRAULIC, expected_value_type=ParameterValueType.SCALAR, canonical_unit="m", aliases=["NPSH available", "NPSHa", "available npsh"]),
            ParameterDefinition(canonical_name="npshr_limit", category=RequirementCategory.HYDRAULIC, expected_value_type=ParameterValueType.SCALAR, canonical_unit="m", aliases=["NPSH3", "NPSHr", "NPSHr max"]),
            ParameterDefinition(canonical_name="efficiency", category=RequirementCategory.HYDRAULIC, expected_value_type=ParameterValueType.SCALAR, canonical_unit="%", aliases=["pump efficiency", "hydraulic efficiency", "guaranteed efficiency"]),
            ParameterDefinition(canonical_name="rotational_speed", category=RequirementCategory.HYDRAULIC, expected_value_type=ParameterValueType.SCALAR, canonical_unit="RPM", aliases=["speed", "rpm", "rated speed"]),
            # 3. Fluid characteristics
            ParameterDefinition(canonical_name="fluid_type", category=RequirementCategory.FLUID_PROPERTIES, expected_value_type=ParameterValueType.TEXTUAL, aliases=["pumped fluid", "liquid", "medium", "fluid handled"]),
            ParameterDefinition(canonical_name="pumping_temperature", category=RequirementCategory.FLUID_PROPERTIES, expected_value_type=ParameterValueType.SCALAR, canonical_unit="degC", aliases=["operating temperature", "fluid temperature", "design temperature"]),
            ParameterDefinition(canonical_name="fluid_density", category=RequirementCategory.FLUID_PROPERTIES, expected_value_type=ParameterValueType.SCALAR, canonical_unit="kg/m^3", aliases=["density", "specific gravity", "sg"]),
            ParameterDefinition(canonical_name="viscosity", category=RequirementCategory.FLUID_PROPERTIES, expected_value_type=ParameterValueType.SCALAR, canonical_unit="cP", aliases=["dynamic viscosity", "kinematic viscosity"]),
            ParameterDefinition(canonical_name="fluid_ph", category=RequirementCategory.FLUID_PROPERTIES, expected_value_type=ParameterValueType.SCALAR, aliases=["pH", "ph value"]),
            ParameterDefinition(canonical_name="solids_concentration", category=RequirementCategory.FLUID_PROPERTIES, expected_value_type=ParameterValueType.SCALAR, canonical_unit="ppm", aliases=["solids", "tss", "suspended solids"]),
            ParameterDefinition(canonical_name="particle_size", category=RequirementCategory.FLUID_PROPERTIES, expected_value_type=ParameterValueType.SCALAR, canonical_unit="mm", aliases=["max particle size", "solid size"]),
            ParameterDefinition(canonical_name="corrosive_properties", category=RequirementCategory.FLUID_PROPERTIES, expected_value_type=ParameterValueType.TEXTUAL, aliases=["corrosiveness", "chloride", "h2s", "chemical concentration"]),
            # 4. Mechanical requirements
            ParameterDefinition(canonical_name="pump_construction", category=RequirementCategory.MECHANICAL, expected_value_type=ParameterValueType.CATEGORICAL, aliases=["orientation", "mounting", "horizontal", "vertical"]),
            ParameterDefinition(canonical_name="wetted_material", category=RequirementCategory.MATERIALS, expected_value_type=ParameterValueType.CATEGORICAL, aliases=["wetted parts", "metallurgy"]),
            ParameterDefinition(canonical_name="impeller_material", category=RequirementCategory.MATERIALS, expected_value_type=ParameterValueType.CATEGORICAL, aliases=["impeller moc"]),
            ParameterDefinition(canonical_name="casing_material", category=RequirementCategory.MATERIALS, expected_value_type=ParameterValueType.CATEGORICAL, aliases=["casing moc", "material of construction"]),
            ParameterDefinition(canonical_name="shaft_material", category=RequirementCategory.MATERIALS, expected_value_type=ParameterValueType.CATEGORICAL, aliases=["shaft moc"]),
            ParameterDefinition(canonical_name="seal_type", category=RequirementCategory.SEALING_AUXILIARIES, expected_value_type=ParameterValueType.CATEGORICAL, aliases=["mechanical seal", "api plan", "seal plan", "gland packing"]),
            ParameterDefinition(canonical_name="bearing_requirements", category=RequirementCategory.MECHANICAL, expected_value_type=ParameterValueType.TEXTUAL, aliases=["bearings", "bearing life", "l10h"]),
            ParameterDefinition(canonical_name="connection_sizes", category=RequirementCategory.MECHANICAL, expected_value_type=ParameterValueType.TEXTUAL, canonical_unit="mm", aliases=["nozzle", "suction flange", "discharge flange", "flange rating"]),
            ParameterDefinition(canonical_name="lubrication", category=RequirementCategory.SEALING_AUXILIARIES, expected_value_type=ParameterValueType.TEXTUAL, aliases=["oil mist", "grease lubricated", "bearing lubrication"]),
            # 5. Electrical requirements
            ParameterDefinition(canonical_name="motor_power", category=RequirementCategory.DRIVER_ELECTRICAL, expected_value_type=ParameterValueType.SCALAR, canonical_unit="kW", aliases=["motor rating", "motor output", "driver power", "absorbed power"]),
            ParameterDefinition(canonical_name="motor_voltage", category=RequirementCategory.DRIVER_ELECTRICAL, expected_value_type=ParameterValueType.SCALAR, canonical_unit="V", aliases=["supply voltage", "voltage", "rated voltage"]),
            ParameterDefinition(canonical_name="motor_frequency", category=RequirementCategory.DRIVER_ELECTRICAL, expected_value_type=ParameterValueType.SCALAR, canonical_unit="Hz", aliases=["frequency"]),
            ParameterDefinition(canonical_name="motor_phase", category=RequirementCategory.DRIVER_ELECTRICAL, expected_value_type=ParameterValueType.CATEGORICAL, aliases=["phase"]),
            ParameterDefinition(canonical_name="insulation_class", category=RequirementCategory.DRIVER_ELECTRICAL, expected_value_type=ParameterValueType.CATEGORICAL, aliases=["insulation"]),
            ParameterDefinition(canonical_name="ip_protection", category=RequirementCategory.DRIVER_ELECTRICAL, expected_value_type=ParameterValueType.CATEGORICAL, aliases=["ingress protection", "enclosure"]),
            ParameterDefinition(canonical_name="motor_efficiency_class", category=RequirementCategory.DRIVER_ELECTRICAL, expected_value_type=ParameterValueType.CATEGORICAL, aliases=["ie3", "ie4", "efficiency class"]),
            ParameterDefinition(canonical_name="starting_method", category=RequirementCategory.DRIVER_ELECTRICAL, expected_value_type=ParameterValueType.CATEGORICAL, aliases=["vfd", "vsd", "dol", "soft starter", "drive type"]),
            # 6. Testing and quality
            ParameterDefinition(canonical_name="design_standard", category=RequirementCategory.TESTING_INSPECTION, expected_value_type=ParameterValueType.CATEGORICAL, aliases=["standard", "pump standard", "api 610", "iso 5199", "hi"]),
            ParameterDefinition(canonical_name="performance_testing", category=RequirementCategory.TESTING_INSPECTION, expected_value_type=ParameterValueType.TEXTUAL, aliases=["performance test", "witnessed test", "npsh test"]),
            ParameterDefinition(canonical_name="hydrostatic_testing", category=RequirementCategory.TESTING_INSPECTION, expected_value_type=ParameterValueType.TEXTUAL, aliases=["hydrotest", "hydrostatic test"]),
            ParameterDefinition(canonical_name="acceptance_tolerance", category=RequirementCategory.TESTING_INSPECTION, expected_value_type=ParameterValueType.TEXTUAL, aliases=["iso 9906", "grade 1b", "tolerance"]),
            # 7. Special conditions
            ParameterDefinition(canonical_name="noise_limit", category=RequirementCategory.UNUSUAL_BESPOKE, expected_value_type=ParameterValueType.SCALAR, canonical_unit="dBA", aliases=["noise", "sound pressure level"]),
            ParameterDefinition(canonical_name="vibration_limit", category=RequirementCategory.UNUSUAL_BESPOKE, expected_value_type=ParameterValueType.SCALAR, canonical_unit="mm/s", aliases=["vibration"]),
            ParameterDefinition(canonical_name="site_altitude", category=RequirementCategory.UNUSUAL_BESPOKE, expected_value_type=ParameterValueType.SCALAR, canonical_unit="m", aliases=["altitude", "elevation"]),
            ParameterDefinition(canonical_name="ambient_temperature", category=RequirementCategory.UNUSUAL_BESPOKE, expected_value_type=ParameterValueType.SCALAR, canonical_unit="degC", aliases=["ambient condition", "site temperature"]),
            ParameterDefinition(canonical_name="hazardous_area", category=RequirementCategory.UNUSUAL_BESPOKE, expected_value_type=ParameterValueType.CATEGORICAL, aliases=["atex", "iecex", "zone 1", "zone 2", "explosion proof"]),
            ParameterDefinition(canonical_name="approved_vendors", category=RequirementCategory.UNUSUAL_BESPOKE, expected_value_type=ParameterValueType.TEXTUAL, aliases=["approved manufacturer", "vendor restriction"]),
        ]
        for entry in defaults:
            self._definitions[entry.canonical_name] = entry

    def get(self, canonical_name: str) -> ParameterDefinition | None:
        return self._definitions.get(canonical_name)

    def register_custom_parameter(
        self,
        canonical_name: str,
        *,
        category: RequirementCategory = RequirementCategory.UNUSUAL_BESPOKE,
        expected_value_type: ParameterValueType = ParameterValueType.TEXTUAL,
        canonical_unit: str | None = None,
        description: str = "Dynamically discovered unseen tender parameter",
    ) -> ParameterDefinition:
        existing = self._definitions.get(canonical_name)
        if existing is not None:
            return existing
        entry = ParameterDefinition(
            canonical_name=canonical_name,
            category=category,
            expected_value_type=expected_value_type,
            canonical_unit=canonical_unit,
            is_core_pump_param=False,
            description=description,
        )
        self._definitions[canonical_name] = entry
        return entry

    def list_all(self) -> list[ParameterDefinition]:
        return sorted(self._definitions.values(), key=lambda d: d.canonical_name)


class ExtractedObservation(BaseModel):
    """Raw immutable observation extracted from a fragment prior to reconciliation."""

    model_config = ConfigDict(frozen=True)

    observation_id: str
    tender_id: str
    origin_kind: Literal[DataOriginKind.EXTRACTED_OBSERVATION] = DataOriginKind.EXTRACTED_OBSERVATION
    raw_parameter_name: str
    raw_wording: str
    raw_value: str
    raw_unit: str | None = None
    evidence: EvidenceRef
    confidence: float = Field(ge=0.0, le=1.0)


class TechnicalRequirementIR(BaseModel):
    """Rich polymorphic intermediate representation for technical and unusual requirements."""

    requirement_id: str
    tender_id: str
    associated_pump_id: str | None = None
    project_scope: str = "pump"
    category: RequirementCategory
    canonical_parameter_name: str
    is_custom_unseen_parameter: bool = False

    original_wording: str
    original_value: str
    original_unit: str | None = None

    normalized_value: Decimal | str | list[Any] | dict[str, Any] | bool | None = None
    normalized_unit: str | None = None
    value_type: ParameterValueType
    comparison_operator: ComparisonOperator = ComparisonOperator.EQ
    lower_bound: Decimal | None = None
    upper_bound: Decimal | None = None
    tolerance: ToleranceSpec | None = None
    list_values: list[Any] = Field(default_factory=list)
    structured_value: dict[str, Any] = Field(default_factory=dict)
    logical_expression: LogicalConditionNode | None = None

    operating_condition: OperatingCondition | None = None
    applicability: ApplicabilityScope = Field(default_factory=ApplicabilityScope)
    modality: RequirementModality = RequirementModality.MANDATORY
    exceptions: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)

    evidence_references: list[EvidenceRef] = Field(default_factory=list)
    resolution_status: ResolutionStatus = ResolutionStatus.STATED
    verification_status: VerificationStatus = VerificationStatus.UNVERIFIED
    missing_explanation: MissingDataExplanation | None = None

    current_revision_num: int = Field(default=1, ge=1)
    revision_metadata: RequirementRevisionRecord | None = None
    revision_history: list[RequirementRevisionRecord] = Field(default_factory=list)
    effective_state: EffectiveState = EffectiveState.EFFECTIVE
    origin_kind: Literal[
        DataOriginKind.EXTRACTED_OBSERVATION,
        DataOriginKind.RESOLVED_EFFECTIVE_REQUIREMENT,
    ] = DataOriginKind.RESOLVED_EFFECTIVE_REQUIREMENT
    semantic_fingerprint: str = ""
