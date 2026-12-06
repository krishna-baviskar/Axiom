"""Typed Pydantic v2 request and response schemas (single source of truth for OpenAPI)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field

from axiom.documents.models import DocumentRole
from axiom.entities.models import PumpLifecycleClass
from axiom.exports.export_models import (
    EXPORT_SCHEMA_ID,
    EXPORT_SCHEMA_VERSION,
    ConflictExportItem,
    DatabaseReadyTables,
    ExportValidationResult,
    FactVsCalculationPartition,
    MarketIntelligenceReport,
    MissingInformationItem,
    NormalizedEvidenceRecord,
    ProcessingMetricsSummary,
    UnresolvedReferenceItem,
)
from axiom.requirements.statuses import DataOriginKind

T = TypeVar("T")


class ErrorResponse(BaseModel):
    error_code: str
    message: str
    request_id: str
    details: dict[str, Any] = Field(default_factory=dict)


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: str
    version: str
    request_id: str
    timestamp: datetime


class ReadinessCheckItem(BaseModel):
    name: str
    healthy: bool
    detail: str


class ReadinessResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    database_ready: bool
    storage_ready: bool
    checks: list[ReadinessCheckItem]
    request_id: str
    timestamp: datetime


AIProviderLiteral = Literal[
    "rules_only",
    "ollama",
    "ollama_local",
    "ollama_cloud",
    "openrouter",
    "opencode_zen",
    "openai",
    "openai_compatible",
    "gemini",
]


class SystemInfoResponse(BaseModel):
    app_name: str
    app_subtitle: str
    api_version: str
    deployment_mode: Literal["local", "docker", "hosted", "production"]
    auth_mode: Literal["disabled", "local_session", "bearer_token"]
    ai_provider: AIProviderLiteral
    ai_model: str
    default_profile: Literal["fast", "balanced", "forensic"]
    worker_concurrency: int
    processing_timeout_seconds: int
    ocr_enabled: bool
    ocr_languages: str
    max_upload_mb: int
    max_files_per_pack: int
    workspace_count: int
    degraded_modes: list[str] = Field(default_factory=list)


class PaginatedMeta(BaseModel):
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    total_pages: int = Field(ge=0)


class PaginatedResponse(PaginatedMeta, Generic[T]):
    items: list[T]


class WorkspaceCreateRequest(BaseModel):
    slug: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    name: str = Field(min_length=2, max_length=160)
    description: str | None = Field(default=None, max_length=1000)


class WorkspaceResponse(BaseModel):
    id: str
    slug: str
    name: str
    description: str | None
    created_at: datetime
    updated_at: datetime


class WorkspaceListResponse(BaseModel):
    items: list[WorkspaceResponse]
    total: int


class TenderPackCreateRequest(BaseModel):
    workspace_id: str | None = None
    title: str = Field(min_length=2, max_length=255)
    tender_reference: str | None = Field(default=None, max_length=128)
    client_name: str | None = Field(default=None, max_length=255)
    currency: str = Field(default="USD", min_length=3, max_length=16)
    processing_profile: Literal["fast", "balanced", "forensic"] = "balanced"


class TenderPackResponse(BaseModel):
    id: str
    workspace_id: str
    title: str
    tender_reference: str | None
    client_name: str | None
    currency: str
    status: str
    processing_profile: str
    document_count: int = 0
    created_at: datetime
    updated_at: datetime


class TenderPackListResponse(PaginatedMeta):
    items: list[TenderPackResponse]


class DocumentUploadResponse(BaseModel):
    id: str
    workspace_id: str
    tender_pack_id: str
    original_filename: str
    sanitized_filename: str
    sha256: str
    mime_type: str
    detected_type: str
    byte_size: int
    page_count: int
    document_role: str
    authority_rank: int
    version_label: str
    status: str
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class BatchDocumentUploadResponse(BaseModel):
    created_documents: list[DocumentUploadResponse]
    deduplicated_document_ids: list[str]
    skipped_entries: list[dict[str, str]]
    warnings: list[str]


class DocumentListResponse(PaginatedMeta):
    items: list[DocumentUploadResponse]


class FragmentResponse(BaseModel):
    id: str
    document_id: str
    tender_pack_id: str
    page_number: int
    sheet_name: str | None
    section_path: str | None
    clause_ref: str | None
    cell_ref: str | None
    fragment_type: str
    bbox_json: dict[str, Any] | None
    raw_text: str
    normalized_text: str
    sha256: str
    disposition: str
    coverage_ratio: float
    uncovered_spans_json: list[Any]
    security_flags_json: list[str]
    created_at: datetime


class FragmentListResponse(PaginatedMeta):
    items: list[FragmentResponse]


class StartAnalysisRequest(BaseModel):
    profile: Literal["fast", "balanced", "forensic"] = "balanced"
    trigger_type: Literal["initial", "incremental_amendment", "profile_rerun"] = "initial"
    execution_mode: Literal["run_ingestion", "run_extraction", "run_async", "queue_only"] = "run_extraction"
    external_data_authorized: bool = False


class CancelJobRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class ProcessingJobResponse(BaseModel):
    id: str
    workspace_id: str
    tender_pack_id: str
    profile: str
    trigger_type: str
    status: str
    current_stage: str
    progress_pct: float
    duration_ms: float
    error_code: str | None
    error_message: str | None
    telemetry_json: dict[str, Any]
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime


class ProcessingEventResponse(BaseModel):
    id: str
    job_id: str
    stage: str
    event_type: str
    severity: str
    message: str
    payload_json: dict[str, Any]
    created_at: datetime


class ProcessingEventListResponse(PaginatedMeta):
    items: list[ProcessingEventResponse]


class PumpEntityResponse(BaseModel):
    id: str
    tender_pack_id: str
    primary_tag: str
    service_name: str | None
    aliases_json: list[str]
    pump_type: str | None
    quantity_requested: int | None
    quantity_raw: str | None
    lifecycle_class: PumpLifecycleClass | str
    lifecycle_rationale: str | None
    completeness_status: str
    attributes_summary_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class PumpEntityListResponse(PaginatedMeta):
    items: list[PumpEntityResponse]


class RequirementResponse(BaseModel):
    id: str
    tender_pack_id: str
    entity_id: str | None
    domain: str
    parameter_key: str
    parameter_label: str
    original_value: str
    original_unit: str | None
    original_wording: str
    normalized_value_decimal: str | None
    normalized_value_float: float | None
    normalized_unit: str | None
    normalized_text: str
    comparator: str
    modality: str
    logic_group_json: dict[str, Any]
    effective_status: str
    current_revision_num: int
    semantic_fingerprint: str
    source_kind: str
    extraction_method: str
    confidence: float
    created_at: datetime
    updated_at: datetime


class RequirementListResponse(PaginatedMeta):
    items: list[RequirementResponse]


class EvidenceReferenceResponse(BaseModel):
    id: str
    tender_pack_id: str
    requirement_id: str
    fragment_id: str
    document_id: str
    link_role: str
    span_start: int | None
    span_end: int | None
    quoted_excerpt: str
    authority_rank: int
    weight: float
    created_at: datetime


class EvidenceListResponse(PaginatedMeta):
    items: list[EvidenceReferenceResponse]


class RequirementRevisionResponse(BaseModel):
    id: str
    requirement_id: str
    revision_num: int
    source_document_id: str
    source_fragment_id: str | None
    change_type: str
    previous_value: str | None
    new_value: str
    change_rationale: str
    effective_date_str: str | None
    created_at: datetime


class ValidationFindingResponse(BaseModel):
    id: str
    tender_pack_id: str
    entity_id: str | None
    requirement_id: str | None
    finding_type: str
    severity: str
    title: str
    description: str
    source_kind: str
    involved_ids_json: list[str]
    minimal_unsat_core_json: list[str]
    inputs_json: dict[str, Any]
    assumptions_json: dict[str, Any]
    results_json: dict[str, Any]
    resolution_status: str
    created_at: datetime


class ValidationFindingListResponse(PaginatedMeta):
    items: list[ValidationFindingResponse]


class LedgerEntryResponse(BaseModel):
    id: str
    tender_pack_id: str
    entry_type: str
    fragment_id: str | None
    requirement_id: str | None
    disposition: str
    debit_account: str
    credit_account: str
    amount_units: float
    status: str
    notes: str | None
    created_at: datetime


class LedgerEntryListResponse(PaginatedMeta):
    items: list[LedgerEntryResponse]


class HumanReviewCreateRequest(BaseModel):
    target_type: Literal[
        "requirement",
        "pump_entity",
        "commercial_condition",
        "validation_finding",
        "fragment",
    ]
    target_id: str = Field(min_length=1, max_length=36)
    decision: Literal["approve", "reject", "override", "request_clarification", "mark_unreadable"]
    rationale: str = Field(min_length=3, max_length=2000)
    override_payload: dict[str, Any] = Field(default_factory=dict)


class HumanReviewResponse(BaseModel):
    id: str
    workspace_id: str
    tender_pack_id: str
    target_type: str
    target_id: str
    decision: str
    rationale: str
    override_payload_json: dict[str, Any]
    origin_kind: Literal[DataOriginKind.HUMAN_REVIEW_DECISION] = (
        DataOriginKind.HUMAN_REVIEW_DECISION
    )
    created_at: datetime


class HumanReviewListResponse(PaginatedMeta):
    items: list[HumanReviewResponse]


class BenchmarkMetricResponse(BaseModel):
    id: str
    benchmark_name: str
    profile: str
    metrics_json: dict[str, Any]
    duration_ms: float
    status: str
    created_at: datetime


class TenderMetricsResponse(BaseModel):
    tender_pack_id: str
    total_documents: int
    jobs: list[ProcessingJobResponse]
    benchmarks: list[BenchmarkMetricResponse]


class TenderJsonExportResponse(BaseModel):
    schema_version: str = EXPORT_SCHEMA_VERSION
    schema_id: str = EXPORT_SCHEMA_ID
    exported_at: datetime
    tender_pack: TenderPackResponse
    tender_metadata: dict[str, Any] = Field(default_factory=dict)
    documents: list[DocumentUploadResponse] = Field(default_factory=list)
    document_manifest: list[DocumentUploadResponse] = Field(default_factory=list)
    pumps: list[PumpEntityResponse] = Field(default_factory=list)
    requested_pump_entities: list[PumpEntityResponse] = Field(default_factory=list)
    technical_requirements: list[RequirementResponse] = Field(default_factory=list)
    effective_technical_requirements: list[RequirementResponse] = Field(default_factory=list)
    superseded_and_historical_requirements: list[RequirementResponse] = Field(default_factory=list)
    commercial_conditions: list[RequirementResponse] = Field(default_factory=list)
    source_evidence: list[NormalizedEvidenceRecord] = Field(default_factory=list)
    amendment_history: dict[str, Any] = Field(default_factory=dict)
    conflicts: list[ConflictExportItem] = Field(default_factory=list)
    findings: list[ValidationFindingResponse] = Field(default_factory=list)
    engineering_findings: list[dict[str, Any]] = Field(default_factory=list)
    derived_calculations: list[dict[str, Any]] = Field(default_factory=list)
    hypothetical_scenarios: list[dict[str, Any]] = Field(default_factory=list)
    fact_vs_calculation_partition: FactVsCalculationPartition | None = None
    missing_information: list[MissingInformationItem] = Field(default_factory=list)
    unresolved_references: list[UnresolvedReferenceItem] = Field(default_factory=list)
    coverage_audit: dict[str, Any] = Field(default_factory=dict)
    processing_metrics: ProcessingMetricsSummary | None = None
    ledger_entries: list[LedgerEntryResponse] = Field(default_factory=list)
    human_reviews: list[HumanReviewResponse] = Field(default_factory=list)
    human_review_decisions: list[HumanReviewResponse] = Field(default_factory=list)
    clarification_questions: list[PreBidClarificationResponse] = Field(default_factory=list)
    database_ready_tables: DatabaseReadyTables = Field(default_factory=DatabaseReadyTables)
    market_projection_snapshot: MarketIntelligenceReport | None = None


class DocumentRoleFilter(BaseModel):
    role: DocumentRole | None = None


class RelationshipEdgeResponse(BaseModel):
    id: str
    tender_pack_id: str
    source_type: str
    source_id: str
    target_type: str
    target_id: str
    relation_type: str
    confidence: float
    metadata_json: dict[str, Any]
    created_at: datetime


class RelationshipListResponse(PaginatedMeta):
    items: list[RelationshipEdgeResponse]


class GraphNeighborhoodNode(BaseModel):
    id: str
    node_type: str
    distance: int
    label: str | None = None
    category: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class GraphNeighborhoodEdge(BaseModel):
    source_id: str
    target_id: str
    relation_type: str
    confidence: float
    metadata: dict[str, Any]


class GraphNeighborhoodResponse(BaseModel):
    center: str
    depth: int
    nodes: list[GraphNeighborhoodNode]
    edges: list[GraphNeighborhoodEdge]


class RevisionDeltaResponse(BaseModel):
    target_id: str
    target_kind: str
    parameter_or_category: str
    affected_scope: str
    revision_num: int
    change_type: str
    previous_value: str | None = None
    new_value: str
    supporting_document_id: str | None = None
    supporting_document_name: str
    rationale: str


class RevisionCheckpointResponse(BaseModel):
    checkpoint_index: int
    revision_num: int
    label: str
    source_document_id: str | None = None
    effective_date_str: str | None = None
    delta_count: int
    deltas: list[RevisionDeltaResponse]


class TimeMachineItemResponse(BaseModel):
    target_id: str
    target_kind: str
    parameter_or_category: str
    affected_scope: str
    effective_value_at_revision: str
    previous_value: str | None = None
    change_type: str
    supporting_amendment: str
    revision_num: int
    impacted_calculations: list[str]
    downstream_node_ids: list[str]


class TenderTimelineResponse(BaseModel):
    tender_pack_id: str
    selected_checkpoint_index: int
    selected_revision_num: int
    selected_label: str
    checkpoints: list[RevisionCheckpointResponse]
    effective_items: list[TimeMachineItemResponse]


class ZeroLossCoverageResponse(BaseModel):
    file_ingestion_coverage: float
    page_and_sheet_coverage: float
    fragment_accounting_coverage: float
    evidence_linked_requirement_coverage: float
    total_documents: int
    succeeded_documents: int
    total_fragments: int
    accounted_fragments: int
    unresolved_fragment_count: int
    unreadable_region_count: int
    residual_obligations_recovered: int
    unsupported_claims_rejected: int
    document_completion_blocked: bool
    completion_block_reasons: list[str]
    disclaimer: str


class ZeroLossReportResponse(BaseModel):
    tender_pack_id: str
    termination_reason: str
    coverage: ZeroLossCoverageResponse
    reconstructions_total: int
    reconstructions_passed: int
    challenges_total: int
    reconciliation_issues_total: int
    debt_tasks_total: int
    ledger_source_count: int
    ledger_requirement_count: int
    loop_trace: list[dict[str, Any]]


class ResidualSupportingRequirement(BaseModel):
    requirement_id: str
    parameter_key: str
    parameter_label: str
    original_value: str
    link_role: str
    span_start: int | None = None
    span_end: int | None = None
    quoted_excerpt: str


class ResidualMaskItemResponse(BaseModel):
    fragment_id: str
    document_id: str
    page_number: int
    sheet_name: str | None = None
    clause_ref: str | None = None
    disposition: str
    coverage_ratio: float
    original_text: str
    masked_preview: str
    uncovered_spans: list[dict[str, Any]]
    covered_spans: list[dict[str, Any]] = Field(default_factory=list)
    supporting_requirements: list[ResidualSupportingRequirement] = Field(default_factory=list)


class ResidualMaskListResponse(PaginatedMeta):
    items: list[ResidualMaskItemResponse]


class EngineeringReportResponse(BaseModel):
    tender_pack_id: str
    origin_kind: Literal[DataOriginKind.DERIVED_ENGINEERING_CALCULATION] = (
        DataOriginKind.DERIVED_ENGINEERING_CALCULATION
    )
    definite_contradictions_count: int
    engineering_concerns_count: int
    advisories_count: int
    indeterminate_missing_count: int
    requires_pump_curve_and_oem_data: bool = True
    operating_points: list[dict[str, Any]]
    calculations: list[dict[str, Any]]
    conflict_cores: list[dict[str, Any]]
    findings: list[ValidationFindingResponse]


class CounterfactualScenarioRequest(BaseModel):
    pump_id: str | None = None
    scenario_name: str = Field(default="What-If Hypothetical Scenario", min_length=1, max_length=160)
    flow_m3h: float | None = Field(default=None, gt=0)
    head_m: float | None = Field(default=None, gt=0)
    motor_power_kw: float | None = Field(default=None, gt=0)
    efficiency_pct: float | None = Field(default=None, gt=0, le=100)
    density_kg_m3: float | None = Field(default=None, gt=0)
    duty_quantity: int | None = Field(default=None, ge=0)
    standby_quantity: int | None = Field(default=None, ge=0)
    total_supply_quantity: int | None = Field(default=None, ge=0)


class EngineeringCounterfactualResponse(BaseModel):
    simulation_id: str
    tender_pack_id: str
    pump_id: str | None = None
    scenario_name: str
    origin_kind: Literal[DataOriginKind.HYPOTHETICAL_SIMULATION] = (
        DataOriginKind.HYPOTHETICAL_SIMULATION
    )
    overrides: dict[str, Any]
    max_flow_at_fixed_head_and_power_m3h: str | None = None
    max_head_at_fixed_flow_and_power_m: str | None = None
    required_hydraulic_power_kw: str | None = None
    required_shaft_power_kw: str | None = None
    solver_satisfiable: bool
    conflicts_resolved: list[str]
    conflicts_introduced: list[str]
    derived_calculations: list[dict[str, Any]]
    remaining_findings: list[dict[str, Any]]
    disclaimer: str


class CompletedProjectInput(BaseModel):
    project_name: str = Field(min_length=1, max_length=200)
    value_usd: float = Field(ge=0)
    completion_year: int | None = Field(default=None, ge=1950, le=2100)
    pump_family: str | None = Field(default=None, max_length=120)
    scope_summary: str = Field(default="", max_length=500)


class ManufacturerProfileRequest(BaseModel):
    company_name: str | None = Field(default=None, max_length=200)
    average_annual_turnover_usd: float | None = Field(default=None, ge=0)
    net_worth_usd: float | None = Field(default=None)
    certifications: list[str] = Field(default_factory=list)
    completed_projects: list[CompletedProjectInput] = Field(default_factory=list)
    approved_manufacturer_status: bool | None = None
    approved_authorities: list[str] = Field(default_factory=list)
    available_documents: list[str] = Field(default_factory=list)
    bid_security_ready: bool | None = None
    msme_or_exempt_status: bool | None = None
    is_joint_venture: bool | None = None
    max_delivery_lead_time_days: int | None = Field(default=None, ge=0)
    custom_qualifications: dict[str, Any] = Field(default_factory=dict)
    rationale: str | None = Field(default=None, max_length=500)


class ManufacturerProfileResponse(BaseModel):
    profile_id: str | None = None
    tender_pack_id: str
    profile_present: bool
    origin_kind: Literal[DataOriginKind.HUMAN_REVIEW_DECISION] = (
        DataOriginKind.HUMAN_REVIEW_DECISION
    )
    company_name: str | None = None
    average_annual_turnover_usd: float | None = None
    net_worth_usd: float | None = None
    certifications: list[str] = Field(default_factory=list)
    completed_projects: list[CompletedProjectInput] = Field(default_factory=list)
    approved_manufacturer_status: bool | None = None
    approved_authorities: list[str] = Field(default_factory=list)
    available_documents: list[str] = Field(default_factory=list)
    bid_security_ready: bool | None = None
    msme_or_exempt_status: bool | None = None
    is_joint_venture: bool | None = None
    max_delivery_lead_time_days: int | None = None
    custom_qualifications: dict[str, Any] = Field(default_factory=dict)
    updated_at: str | None = None


class ClarificationResolutionRequest(BaseModel):
    resolution_notes: str = Field(min_length=2, max_length=2000)
    resolved_by: str = Field(default="sales-engineer", min_length=1, max_length=120)


class PreBidClarificationResponse(BaseModel):
    clarification_id: str
    category: str
    severity: Literal["critical", "high", "medium", "low"]
    title: str
    question_text: str
    rationale: str
    source_document_id: str
    source_document_name: str
    clause_ref: str
    related_pump_id: str | None = None
    related_entity_ids: list[str] = Field(default_factory=list)
    status: Literal["open", "resolved"]
    resolution_notes: str | None = None
    resolved_by: str | None = None
    resolved_at: str | None = None
    requires_user_action: bool


class ClarificationListResponse(BaseModel):
    tender_pack_id: str
    open_count: int
    resolved_count: int
    items: list[PreBidClarificationResponse]


class ComplianceReportResponse(BaseModel):
    tender_pack_id: str
    evaluated_at: str
    profile_present: bool
    overall_eligibility_status: Literal[
        "eligible",
        "ineligible",
        "indeterminate_missing_profile_data",
    ]
    satisfied_count: int
    unsatisfied_count: int
    unknown_count: int
    exemptions_applied_count: int
    missing_profile_inputs: list[str]
    blocking_condition_ids: list[str]
    dealbreaker_count: int
    eligibility_items: list[dict[str, Any]]
    deadlines: dict[str, Any]
    checklist: dict[str, Any]
    commercial_conflicts: list[dict[str, Any]]
    clarifications: list[PreBidClarificationResponse]
    open_clarifications_count: int
    resolved_clarifications_count: int
    disclaimer: str


class HyperCoreMetricsResponse(BaseModel):
    tender_pack_id: str
    profile_name: str
    latest_run_metrics: dict[str, Any] = Field(default_factory=dict)
    dag_summary: dict[str, Any] = Field(default_factory=dict)
    working_memory_summary: dict[str, Any] = Field(default_factory=dict)
    cache_stats: dict[str, Any] = Field(default_factory=dict)
    resource_stats: dict[str, Any] = Field(default_factory=dict)


class HyperCoreSearchHitResponse(BaseModel):
    item_id: str
    item_kind: str
    document_id: str
    title_or_param: str
    snippet: str
    bm25_score: float


class HyperCoreSearchResponse(BaseModel):
    tender_pack_id: str
    query: str
    total: int
    hits: list[HyperCoreSearchHitResponse]


class HyperCoreIncrementalRunRequest(BaseModel):
    profile: Literal["fast", "balanced", "forensic"] = "balanced"
    external_data_authorized: bool = False


class HyperCoreIncrementalRunResponse(BaseModel):
    tender_pack_id: str
    profile_name: str
    changed_document_ids: list[str]
    unchanged_document_ids: list[str]
    global_invalidation: bool
    invalidation_reasons: list[str]
    affected_dependency_nodes: int
    added_fingerprints_count: int
    removed_fingerprints_count: int
    unchanged_fingerprints_count: int
    metrics: dict[str, Any]


class HyperCoreCacheInvalidateRequest(BaseModel):
    namespace: str | None = None


class HyperCoreCacheInvalidateResponse(BaseModel):
    tender_pack_id: str
    workspace_id: str
    removed_entries: int
    cache_stats: dict[str, Any]


class ProcessingJobListResponse(PaginatedMeta):
    items: list[ProcessingJobResponse]


class DocumentDeleteResponse(BaseModel):
    tender_pack_id: str
    document_id: str
    deleted: bool


class SpreadsheetSheetData(BaseModel):
    sheet_name: str
    max_row: int
    max_column: int
    truncated: bool = False
    merged_ranges: list[str] = Field(default_factory=list)
    rows: list[list[str]] = Field(default_factory=list)


class DocumentSpreadsheetResponse(BaseModel):
    tender_pack_id: str
    document_id: str
    filename: str
    sheets: list[SpreadsheetSheetData] = Field(default_factory=list)


class DashboardActivityItem(BaseModel):
    tender_pack_id: str
    tender_title: str
    job_id: str
    profile: str
    status: str
    current_stage: str
    progress_pct: float
    duration_ms: float
    created_at: datetime


class DashboardAmendmentItem(BaseModel):
    revision_id: str
    tender_pack_id: str
    tender_title: str
    requirement_id: str
    parameter_label: str
    revision_num: int
    change_type: str
    previous_value: str | None = None
    new_value: str
    supporting_document_name: str
    created_at: datetime


class DashboardSummaryResponse(BaseModel):
    workspace_id: str | None = None
    tender_count: int
    active_processing_jobs: int
    completed_analyses: int
    unresolved_critical_conditions: int
    requested_pumps_count: int
    total_requested_pump_quantity: int
    technical_requirements_count: int
    commercial_conditions_count: int
    mean_fragment_accounting_coverage: float | None = None
    mean_evidence_link_coverage: float | None = None
    recent_tenders: list[TenderPackResponse] = Field(default_factory=list)
    recent_activity: list[DashboardActivityItem] = Field(default_factory=list)
    recent_amendments: list[DashboardAmendmentItem] = Field(default_factory=list)


class TenderOverviewResponse(BaseModel):
    tender_pack: TenderPackResponse
    requested_pump_entities_count: int
    all_equipment_mentions_count: int
    total_requested_quantity: int
    technical_requirements_count: int
    commercial_conditions_count: int
    critical_deadlines: list[dict[str, Any]] = Field(default_factory=list)
    engineering_contradictions_count: int
    engineering_concerns_count: int
    active_amendments_count: int
    unresolved_references_count: int
    open_clarifications_count: int
    eligibility_status: str
    document_coverage_ratio: float | None = None
    evidence_link_coverage_ratio: float | None = None
    latest_job: ProcessingJobResponse | None = None


class PumpDetailResponse(BaseModel):
    tender_pack_id: str
    pump: PumpEntityResponse
    requirements: list[RequirementResponse] = Field(default_factory=list)
    grouped_requirements: dict[str, list[RequirementResponse]] = Field(default_factory=dict)
    evidence: list[EvidenceReferenceResponse] = Field(default_factory=list)
    revisions: list[RequirementRevisionResponse] = Field(default_factory=list)
    findings: list[ValidationFindingResponse] = Field(default_factory=list)


class GraphSummaryNode(BaseModel):
    id: str
    node_type: str
    label: str
    subtitle: str | None = None
    degree: int = 0
    metadata: dict[str, Any] = Field(default_factory=dict)


class GraphSummaryResponse(BaseModel):
    tender_pack_id: str
    total_nodes: int
    total_edges: int
    type_counts: dict[str, int] = Field(default_factory=dict)
    nodes: list[GraphSummaryNode] = Field(default_factory=list)


class RuntimeSettingsResponse(BaseModel):
    deployment_mode: Literal["local", "docker", "hosted", "production"]
    auth_mode: Literal["disabled", "local_session", "bearer_token"]
    ai_provider: AIProviderLiteral
    ai_model: str
    ollama_endpoint: str
    openai_base_url: str
    openai_api_key_configured: bool
    gemini_api_key_configured: bool
    ai_token_budget: int
    worker_concurrency: int
    processing_timeout_seconds: int
    ocr_enabled: bool
    ocr_languages: str
    ocr_dpi_base: int
    ocr_dpi_forensic: int
    default_profile: Literal["fast", "balanced", "forensic"]
    retention_days: int
    privacy_mode: Literal["local_strict", "authorized_escalation"]
    external_data_authorized_default: bool
    theme_preference: Literal["dark", "light", "system"]
    export_default_format: Literal["excel", "pdf", "json"]


class RuntimeSettingsUpdateRequest(BaseModel):
    ai_provider: AIProviderLiteral | None = None
    ai_model: str | None = Field(default=None, max_length=160)
    ollama_endpoint: str | None = Field(default=None, max_length=256)
    openai_base_url: str | None = Field(default=None, max_length=256)
    openai_api_key: str | None = Field(default=None, max_length=512)
    gemini_api_key: str | None = Field(default=None, max_length=512)
    clear_openai_api_key: bool = False
    clear_gemini_api_key: bool = False
    ai_token_budget: int | None = Field(default=None, ge=1000, le=5_000_000)
    worker_concurrency: int | None = Field(default=None, ge=1, le=64)
    processing_timeout_seconds: int | None = Field(default=None, ge=10, le=7200)
    ocr_enabled: bool | None = None
    ocr_languages: str | None = Field(default=None, max_length=64)
    ocr_dpi_base: int | None = Field(default=None, ge=72, le=600)
    ocr_dpi_forensic: int | None = Field(default=None, ge=72, le=1200)
    default_profile: Literal["fast", "balanced", "forensic"] | None = None
    retention_days: int | None = Field(default=None, ge=1, le=3650)
    privacy_mode: Literal["local_strict", "authorized_escalation"] | None = None
    external_data_authorized_default: bool | None = None
    theme_preference: Literal["dark", "light", "system"] | None = None
    export_default_format: Literal["excel", "pdf", "json"] | None = None


class OllamaTestRequest(BaseModel):
    endpoint: str | None = Field(default=None, max_length=256)
    model: str | None = Field(default=None, max_length=160)


class OllamaTestResponse(BaseModel):
    endpoint: str
    reachable: bool
    detail: str
    discovered_models: list[str] = Field(default_factory=list)


class BenchmarkRunRequest(BaseModel):
    workspace_id: str | None = None
    fixture_name: str = Field(default="pump_pack_core_v1", max_length=80)
    profiles: list[Literal["fast", "balanced", "forensic"]] = Field(
        default_factory=lambda: ["fast", "balanced", "forensic"]
    )


class BenchmarkListResponse(BaseModel):
    total: int
    available_fixtures: list[dict[str, Any]] = Field(default_factory=list)
    items: list[BenchmarkMetricResponse] = Field(default_factory=list)


class AuthRegisterRequest(BaseModel):
    email: str = Field(..., min_length=4, max_length=255)
    display_name: str = Field(..., min_length=2, max_length=128)
    password: str = Field(..., min_length=10, max_length=256)
    workspace_name: str | None = Field(default=None, max_length=160)


class AuthLoginRequest(BaseModel):
    email: str = Field(..., min_length=4, max_length=255)
    password: str = Field(..., min_length=1, max_length=256)


class AuthenticatedUserResponse(BaseModel):
    id: str | None = None
    email: str | None = None
    display_name: str
    role: str
    is_local_single_user: bool = False


class AuthSessionResponse(BaseModel):
    authenticated: bool
    auth_mode: Literal["disabled", "local_session", "bearer_token"]
    deployment_mode: Literal["local", "docker", "hosted", "production"]
    is_local_single_user: bool = False
    allow_self_registration: bool = True
    csrf_token: str | None = None
    access_token: str | None = None
    expires_at: datetime | None = None
    user: AuthenticatedUserResponse | None = None
    workspaces: list[WorkspaceResponse] = Field(default_factory=list)


class AuthLogoutResponse(BaseModel):
    logged_out: bool


class WorkspaceMemberAddRequest(BaseModel):
    email: str = Field(..., min_length=4, max_length=255)
    role: Literal["viewer", "editor", "owner"] = "viewer"


class WorkspaceMemberResponse(BaseModel):
    id: str
    workspace_id: str
    user_id: str
    email: str
    display_name: str
    role: str
    created_at: datetime


class WorkspaceMemberListResponse(BaseModel):
    workspace_id: str
    items: list[WorkspaceMemberResponse] = Field(default_factory=list)


class TenderDeleteResponse(BaseModel):
    tender_pack_id: str
    workspace_id: str
    deleted: bool
    deleted_documents: int = 0
    deleted_document_blobs: int = 0
    deleted_export_files: int = 0


class ExportArtifactResponse(BaseModel):
    id: str
    workspace_id: str
    tender_pack_id: str
    format: str
    filename: str
    byte_size: int
    sha256: str
    created_at: datetime


class ExportArtifactListResponse(BaseModel):
    tender_pack_id: str
    total: int
    items: list[ExportArtifactResponse] = Field(default_factory=list)


class ExportArtifactDeleteResponse(BaseModel):
    tender_pack_id: str
    export_id: str
    deleted: bool


class CredentialDeleteResponse(BaseModel):
    provider: Literal["openai", "gemini"]
    openai_api_key_configured: bool
    gemini_api_key_configured: bool


class PrivacyCleanupRequest(BaseModel):
    workspace_id: str | None = None
    purge_caches: bool = True
    purge_expired_sessions: bool = True
    purge_abandoned_uploads: bool = True
    enforce_retention: bool = False
    purge_quarantine: bool = False
    dry_run: bool = False


class PrivacyCleanupResponse(BaseModel):
    dry_run: bool
    retention_days: int
    removed_sessions: int
    removed_temp_dirs: int
    removed_abandoned_tenders: int
    removed_expired_tenders: int
    removed_cache_entries: int
    removed_quarantine_files: int


class PrivacyDisclosureResponse(BaseModel):
    deployment_mode: str
    auth_mode: str
    privacy_mode: Literal["local_strict", "authorized_escalation"]
    ai_provider: str
    ai_model: str
    external_data_leaving_machine: bool
    external_endpoint_host: str | None = None
    external_data_authorized_default: bool
    retention_days: int
    allowed_external_ai_hosts: list[str] = Field(default_factory=list)
    allowed_ollama_hosts: list[str] = Field(default_factory=list)
    local_only_components: list[str] = Field(default_factory=list)
    external_transfer_conditions: str


class AuditEventResponse(BaseModel):
    id: str
    workspace_id: str | None = None
    actor_user_id: str | None = None
    actor_email: str | None = None
    event_type: str
    resource_type: str | None = None
    resource_id: str | None = None
    outcome: str
    ip_address: str | None = None
    request_id: str | None = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class AuditEventListResponse(BaseModel):
    items: list[AuditEventResponse] = Field(default_factory=list)
    total: int
    page: int
    page_size: int
    total_pages: int


MarketIntelligenceResponse = MarketIntelligenceReport
ExportValidationResponse = ExportValidationResult


class ExportSchemaManifestResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    schema_id: str
    schema_version: str
    title: str
    description: str
    guaranteed_invariants: list[str] = Field(default_factory=list)
    database_ready_table_catalog: dict[str, dict[str, Any]] = Field(default_factory=dict)
    database_ready_tables_schema: dict[str, Any] = Field(default_factory=dict)
    json_schema: dict[str, Any] = Field(default_factory=dict)
    required_excel_worksheets: list[str] = Field(default_factory=list)
    printable_report_sections: list[str] = Field(default_factory=list)


# --- Phase 17 AI Gateway Contracts ---
from axiom.providers.contracts import (  # noqa: E402
    BudgetConfig,
    CloudConsentRecord,
    DiscoveredModel,
    ExecutionTraceEntry,
    FallbackTarget,
    ProviderHealthRecord,
    ProviderHealthState,
    ProviderId,
    RoutingPolicyConfig,
    RoutingPresetProfile,
    TaskRoutingAssignment,
)


class ProviderSummaryResponse(BaseModel):
    provider_id: ProviderId
    display_name: str
    locality: Literal["local", "external_cloud"]
    is_truly_local: bool
    enabled: bool = True
    base_url: str
    default_model: str
    configured: bool
    masked_api_key: str | None = None
    credential_source: str = "unconfigured"
    connected_verified: bool = False
    health_state: ProviderHealthState = "healthy"
    consecutive_failures: int = 0
    cooldown_seconds_remaining: float = 0.0
    last_latency_ms: float | None = None
    last_error_code: str | None = None
    last_checked_at: str | None = None
    discovered_models_count: int = 0
    requires_consent: bool = False
    consent_authorized: bool = False
    privacy_notice: str = ""


class ProviderListResponse(BaseModel):
    workspace_id: str
    providers: list[ProviderSummaryResponse] = Field(default_factory=list)


class ProviderModelsResponse(BaseModel):
    workspace_id: str
    provider_id: ProviderId
    models: list[DiscoveredModel] = Field(default_factory=list)
    total: int = 0
    warning: str | None = None


class ProviderCredentialUpdateRequest(BaseModel):
    workspace_id: str | None = None
    api_key: str | None = Field(default=None, max_length=1024)
    base_url: str | None = Field(default=None, max_length=256)
    default_model: str | None = Field(default=None, max_length=160)
    enabled: bool | None = None
    consent_authorized: bool | None = None


class ProviderHealthDetailResponse(BaseModel):
    workspace_id: str
    provider_id: ProviderId
    provider_health: ProviderHealthRecord
    model_health: list[ProviderHealthRecord] = Field(default_factory=list)


class TaskCapabilityMetaResponse(BaseModel):
    task_type: str
    description: str
    requires_json_schema: bool
    requires_vision: bool
    min_context_window: int
    deterministic_bypass_eligible: bool
    min_reliability_tier: str


class AIRoutingResponse(BaseModel):
    workspace_id: str
    policy: RoutingPolicyConfig
    warnings: list[str] = Field(default_factory=list)
    task_catalog: list[TaskCapabilityMetaResponse] = Field(default_factory=list)
    available_presets: list[RoutingPresetProfile] = Field(
        default_factory=lambda: ["local_private", "free_cloud", "balanced", "high_accuracy", "custom"]
    )


class AIRoutingUpdateRequest(BaseModel):
    workspace_id: str | None = None
    apply_preset: RoutingPresetProfile | None = None
    preset_profile: RoutingPresetProfile | None = None
    task_assignments: dict[str, TaskRoutingAssignment] | None = None
    default_fallback_chain: list[FallbackTarget] | None = None
    fallback_triggers: list[
        Literal[
            "rate_limit",
            "timeout",
            "outage",
            "unsupported_model",
            "invalid_structured_output",
            "network_error",
        ]
    ] | None = None
    enabled_providers: dict[str, bool] | None = None
    provider_default_models: dict[str, str] | None = None
    provider_consents: dict[str, bool] | None = None


class AIProviderUsageBreakdown(BaseModel):
    provider_id: str
    requests: int = 0
    successes: int = 0
    failures: int = 0
    cache_hits: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float | None = None
    actual_cost_usd: float | None = None
    unknown_cost_requests: int = 0
    avg_latency_ms: float = 0.0


class AIUsageSummaryResponse(BaseModel):
    workspace_id: str
    tender_pack_id: str | None = None
    total_requests: int = 0
    total_tokens: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    estimated_cost_usd: float | None = None
    actual_cost_usd: float | None = None
    unknown_cost_requests: int = 0
    cache_hits: int = 0
    cache_hit_rate: float | None = None
    avg_latency_ms: float = 0.0
    fallback_count: int = 0
    retry_count: int = 0
    rate_limit_count: int = 0
    invalid_structured_count: int = 0
    by_provider: list[AIProviderUsageBreakdown] = Field(default_factory=list)
    by_task: dict[str, int] = Field(default_factory=dict)


class AIBudgetResponse(BaseModel):
    workspace_id: str
    budget: BudgetConfig
    spent_cost_usd: float = 0.0
    spent_tokens: int = 0
    requests_made: int = 0
    unknown_cost_requests: int = 0


class AIBudgetUpdateRequest(BaseModel):
    workspace_id: str | None = None
    ai_mode: Literal["local_only", "free_only", "cost_aware", "quality_first", "manual"] | None = None
    allow_paid_models: bool | None = None
    allow_paid_fallback: bool | None = None
    allow_cloud_processing: bool | None = None
    max_cost_per_tender_usd: float | None = Field(default=None, ge=0.0, le=10_000.0)
    max_token_budget: int | None = Field(default=None, ge=1000, le=10_000_000)
    max_ai_requests: int | None = Field(default=None, ge=1, le=50_000)
    max_retry_count: int | None = Field(default=None, ge=0, le=8)
    max_concurrent_requests: int | None = Field(default=None, ge=1, le=32)


class AIExecutionTraceListResponse(BaseModel):
    workspace_id: str
    items: list[ExecutionTraceEntry] = Field(default_factory=list)
    total: int = 0
    page: int = 1
    page_size: int = 25
    total_pages: int = 0


# --- Phase 18 AXIOM Copilot Contracts ---
from axiom.copilot.models import (  # noqa: E402
    CopilotAnswerEnvelope,
    CopilotCitation,
    CopilotScopeMode,
    CopilotToolExecutionSummary,
    CopilotToolSpec,
    CopilotTurnDiagnostics,
    CopilotUIAction,
    PageContext,
    ResponseBlock,
    SemanticContextEnvelope,
)


class CopilotConversationCreateRequest(BaseModel):
    workspace_id: str | None = None
    tender_id: str | None = None
    title: str | None = Field(default=None, max_length=200)
    scope_mode: CopilotScopeMode | None = None
    page_context: PageContext | None = None


class CopilotConversationUpdateRequest(BaseModel):
    workspace_id: str | None = None
    title: str | None = Field(default=None, max_length=200)
    scope_mode: CopilotScopeMode | None = None


class CopilotConversationSummaryResponse(BaseModel):
    id: str
    workspace_id: str
    tender_pack_id: str | None = None
    title: str
    scope_mode: str
    revision_id: int | None = None
    created_at: datetime
    updated_at: datetime


class CopilotConversationListResponse(BaseModel):
    workspace_id: str
    items: list[CopilotConversationSummaryResponse] = Field(default_factory=list)
    total: int = 0


class CopilotMessageResponse(BaseModel):
    id: str
    conversation_id: str
    workspace_id: str
    tender_pack_id: str | None = None
    role: Literal["user", "assistant"]
    content: str
    status: str
    intent: str | None = None
    scope_mode: str
    applicable_revision: int | None = None
    revision_warning: str | None = None
    verification_status: str
    blocks: list[ResponseBlock] = Field(default_factory=list)
    citations: list[CopilotCitation] = Field(default_factory=list)
    tool_summaries: list[CopilotToolExecutionSummary] = Field(default_factory=list)
    actions: list[CopilotUIAction] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    unresolved_information: list[str] = Field(default_factory=list)
    suggested_followups: list[str] = Field(default_factory=list)
    provider_id: str | None = None
    model_id: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    estimated_cost_usd: float | None = None
    created_at: datetime
    completed_at: datetime | None = None


class CopilotConversationDetailResponse(BaseModel):
    conversation: CopilotConversationSummaryResponse
    messages: list[CopilotMessageResponse] = Field(default_factory=list)


class CopilotMessageCreateRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=8000)
    page_context: PageContext = Field(default_factory=PageContext)
    scope_mode: CopilotScopeMode | None = None
    preferred_provider: str | None = None
    preferred_model: str | None = None
    external_data_authorized: bool = False


class CopilotMessageTurnResponse(BaseModel):
    conversation_id: str
    message: CopilotMessageResponse
    envelope: CopilotAnswerEnvelope
    stream_url: str


class CopilotCancelResponse(BaseModel):
    message_id: str
    status: str
    cancelled: bool = True


class CopilotSuggestionsRequest(BaseModel):
    page_context: PageContext = Field(default_factory=PageContext)
    scope_mode: CopilotScopeMode | None = None


class CopilotSuggestionsResponse(BaseModel):
    workspace_id: str
    tender_id: str | None = None
    suggestions: list[str] = Field(default_factory=list)


class CopilotCapabilitiesResponse(BaseModel):
    workspace_id: str
    ai_mode: str
    allow_cloud_processing: bool
    allow_paid_models: bool
    providers: list[str] = Field(default_factory=list)
    tools_count: int
    tools: list[CopilotToolSpec] = Field(default_factory=list)


class CopilotUsageResponse(BaseModel):
    workspace_id: str
    tender_id: str | None = None
    assistant_messages: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0


class CopilotDiagnosticsResponse(BaseModel):
    workspace_id: str
    conversation_id: str
    message_id: str
    diagnostics: CopilotTurnDiagnostics


class CopilotConversationDiagnosticsResponse(BaseModel):
    workspace_id: str
    conversation_id: str
    focus_state: dict[str, Any] = Field(default_factory=dict)
    items: list[CopilotTurnDiagnostics] = Field(default_factory=list)


CopilotContextResponse = SemanticContextEnvelope


TenderJsonExportResponse.model_rebuild()
