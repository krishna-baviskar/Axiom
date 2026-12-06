"""Versioned structured export and database-ready normalized record models for AXIOM Phase 13."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

EXPORT_SCHEMA_VERSION = "axiom-export-v2"
EXPORT_SCHEMA_ID = "https://axiom.local/schemas/axiom-export-v2.json"


# ---------------------------------------------------------------------------
# Database-Ready Normalized Relational Records (stable snake_case contract)
# ---------------------------------------------------------------------------


class NormalizedTenderRecord(BaseModel):
    tender_id: str
    workspace_id: str
    title: str
    tender_reference: str | None = None
    client_name: str | None = None
    currency: str = "USD"
    status: str
    processing_profile: str
    content_digest: str | None = None
    created_at: datetime
    updated_at: datetime


class NormalizedPumpTypeRecord(BaseModel):
    pump_type_id: str
    tender_id: str
    pump_id: str
    primary_tag: str
    pump_type: str | None = None
    pump_family: str | None = None


class NormalizedPumpApplicationRecord(BaseModel):
    application_id: str
    tender_id: str
    pump_id: str
    primary_tag: str
    service_name: str | None = None
    lifecycle_class: str
    completeness_status: str


class NormalizedRequestedQuantityRecord(BaseModel):
    quantity_id: str
    tender_id: str
    pump_id: str
    primary_tag: str
    lifecycle_class: str
    quantity_requested: int | None = None
    quantity_raw: str | None = None
    counted_in_supply_total: bool
    lifecycle_rationale: str | None = None


class NormalizedTechnicalParameterRecord(BaseModel):
    requirement_id: str
    tender_id: str
    entity_id: str | None = None
    pump_tag: str
    domain: str
    parameter_key: str
    parameter_label: str
    modality: str
    effective_status: str
    source_kind: str
    extraction_method: str
    confidence: float
    current_revision_num: int
    semantic_fingerprint: str
    is_observed_measurement: bool = False
    original_wording: str


class NormalizedMeasurementDimensionRecord(BaseModel):
    dimension_id: str
    requirement_id: str
    tender_id: str
    parameter_key: str
    canonical_dimension: str
    original_value: str
    original_unit: str | None = None
    normalized_unit: str | None = None
    normalization_status: Literal["normalized", "unnormalized_textual", "not_stated"]


class NormalizedValueRecord(BaseModel):
    value_id: str
    requirement_id: str
    tender_id: str
    parameter_key: str
    original_value: str
    original_unit: str | None = None
    normalized_value_decimal: str | None = None
    normalized_value_float: float | None = None
    normalized_unit: str | None = None
    comparator: str
    normalization_preserved_source: bool = True


class NormalizedOperatingConditionRecord(BaseModel):
    condition_id: str
    tender_id: str
    entity_id: str | None = None
    pump_tag: str
    operating_case: str
    parameter_key: str
    original_value: str
    original_unit: str | None = None
    normalized_value_decimal: str | None = None
    normalized_unit: str | None = None
    is_observed_measurement: bool = False
    original_wording: str


class NormalizedMaterialRecord(BaseModel):
    material_id: str
    tender_id: str
    entity_id: str | None = None
    pump_tag: str
    component_role: str
    material_spec: str
    original_wording: str
    source_requirement_id: str


class NormalizedStandardRecord(BaseModel):
    standard_id: str
    tender_id: str
    entity_id: str | None = None
    pump_tag: str
    standard_code: str
    mandatory_flag: bool
    original_wording: str
    source_requirement_id: str


class NormalizedCommercialConditionRecord(BaseModel):
    condition_id: str
    tender_id: str
    domain: str
    category: str
    criticality: str
    parameter_key: str
    parameter_label: str
    original_value: str
    original_wording: str
    modality: str
    effective_status: str
    evaluation_status: str | None = None
    logic_tree: dict[str, Any] = Field(default_factory=dict)


class NormalizedEvidenceRecord(BaseModel):
    evidence_id: str
    tender_id: str
    requirement_id: str
    fragment_id: str
    document_id: str
    document_filename: str | None = None
    page_number: int | None = None
    sheet_name: str | None = None
    cell_range: str | None = None
    clause_ref: str | None = None
    link_role: str
    span_start: int | None = None
    span_end: int | None = None
    quoted_excerpt: str
    authority_rank: int
    weight: float


class NormalizedRevisionRecord(BaseModel):
    revision_id: str
    tender_id: str
    requirement_id: str
    parameter_key: str | None = None
    revision_num: int
    change_type: str
    previous_value: str | None = None
    new_value: str | None = None
    source_document_id: str
    source_document_name: str | None = None
    source_fragment_id: str | None = None
    change_rationale: str | None = None
    effective_date_str: str | None = None
    created_at: datetime


class DatabaseReadyTables(BaseModel):
    """Normalized flat-table projections directly importable into SQL/warehouse pipelines."""

    tenders: list[NormalizedTenderRecord] = Field(default_factory=list)
    pump_types: list[NormalizedPumpTypeRecord] = Field(default_factory=list)
    pump_applications: list[NormalizedPumpApplicationRecord] = Field(default_factory=list)
    requested_quantities: list[NormalizedRequestedQuantityRecord] = Field(default_factory=list)
    technical_parameters: list[NormalizedTechnicalParameterRecord] = Field(default_factory=list)
    measurement_dimensions: list[NormalizedMeasurementDimensionRecord] = Field(default_factory=list)
    normalized_values: list[NormalizedValueRecord] = Field(default_factory=list)
    operating_conditions: list[NormalizedOperatingConditionRecord] = Field(default_factory=list)
    materials: list[NormalizedMaterialRecord] = Field(default_factory=list)
    standards: list[NormalizedStandardRecord] = Field(default_factory=list)
    commercial_conditions: list[NormalizedCommercialConditionRecord] = Field(default_factory=list)
    evidence: list[NormalizedEvidenceRecord] = Field(default_factory=list)
    revisions: list[NormalizedRevisionRecord] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Phase 13 Structured Export Sections
# ---------------------------------------------------------------------------


class ConflictExportItem(BaseModel):
    conflict_id: str
    conflict_domain: str
    severity: str
    title: str
    description: str
    source_kind: str
    involved_ids: list[str] = Field(default_factory=list)
    minimal_unsat_core: list[str] = Field(default_factory=list)
    resolution_status: str


class MissingInformationItem(BaseModel):
    item_id: str
    scope_type: str
    scope_id: str | None = None
    scope_label: str
    field_name: str
    status: Literal["not_stated", "unresolved", "unknown", "unreadable"] = "not_stated"
    reason: str


class UnresolvedReferenceItem(BaseModel):
    item_id: str
    item_kind: str
    document_id: str | None = None
    document_filename: str | None = None
    page_number: int | None = None
    clause_ref: str | None = None
    description: str
    status: str = "unresolved"


class ProcessingMetricsSummary(BaseModel):
    latest_job_id: str | None = None
    profile: str
    status: str
    duration_ms: float = 0.0
    job_count: int = 0
    degraded_modes: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    telemetry: dict[str, Any] = Field(default_factory=dict)


class FactVsCalculationPartition(BaseModel):
    extracted_facts_count: int
    derived_calculations_count: int
    hypothetical_scenarios_count: int
    separation_verified: bool
    note: str


# ---------------------------------------------------------------------------
# Market Intelligence Projections (Aggregated strictly across real authorized tenders)
# ---------------------------------------------------------------------------


class MarketDemandBucket(BaseModel):
    label: str
    tender_count: int
    total_requested_units: int = 0
    mention_count: int = 0


class MarketNumericRange(BaseModel):
    parameter_key: str
    canonical_unit: str
    design_sample_count: int
    design_min: float | None = None
    design_max: float | None = None
    design_median: float | None = None
    observed_field_readings_count: int = 0
    note: str


class MarketTermFrequency(BaseModel):
    term: str
    tender_count: int
    requirement_count: int


class MarketIntelligenceReport(BaseModel):
    """Strict aggregation strictly from real authorized tenders (never synthetic/fabricated data)."""

    generated_at: datetime
    authorized_tender_count: int
    real_pumps_requested_total: int
    synthetic_records_excluded: int = 0
    pump_family_demand: list[MarketDemandBucket] = Field(default_factory=list)
    flow_range: MarketNumericRange
    head_range: MarketNumericRange
    material_frequency: list[MarketTermFrequency] = Field(default_factory=list)
    common_standards: list[MarketTermFrequency] = Field(default_factory=list)
    recurring_commercial_conditions: list[MarketTermFrequency] = Field(default_factory=list)
    disclaimer: str


class ExportValidationResult(BaseModel):
    valid: bool
    schema_version: str
    schema_id: str
    checks_passed: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
