"""Typed contracts for AXIOM Copilot (Phase 18)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field

CopilotScopeMode = Literal[
    "current_page",
    "current_selection",
    "current_tender",
    "selected_documents",
    "workspace_tenders",
]

CopilotPageType = Literal[
    "dashboard",
    "tenders_list",
    "tender_upload",
    "tender_overview",
    "processing",
    "pumps",
    "pump_detail",
    "compliance",
    "evidence",
    "zero_loss",
    "engineering",
    "revisions",
    "graph",
    "clarifications",
    "performance",
    "benchmarks",
    "export",
    "settings",
    "ai_providers",
    "model_routing",
    "fallback",
    "budgets",
    "ai_usage",
    "workspaces",
    "docs",
    "other",
]

FactKind = Literal[
    "extracted_fact",
    "effective_requirement",
    "derived_calculation",
    "general_engineering",
    "hypothetical_scenario",
    "unresolved",
]

CopilotStreamEventType = Literal[
    "message_started",
    "context_resolved",
    "tool_started",
    "tool_completed",
    "evidence_found",
    "text_delta",
    "response_block",
    "warning",
    "usage_update",
    "message_completed",
    "message_failed",
    "cancelled",
]

VerificationStatus = Literal[
    "verified_deterministic",
    "verified_grounded",
    "partially_verified",
    "unverified_llm_fallback",
    "incomplete_cancelled",
    "blocked_privacy",
    "blocked_budget",
    "blocked_permission",
    "failed",
]

ResponseBlockType = Literal[
    "markdown",
    "table",
    "kpi_grid",
    "chart",
    "evidence_card",
    "revision_diff",
    "engineering_calc",
    "warning",
    "clarification_card",
    "action_bar",
]


class MetricDefinition(BaseModel):
    metric_id: str
    label: str
    value: Any
    unit: str | None = None
    calculation_method: str
    data_source: str
    active_filters: dict[str, Any] = Field(default_factory=dict)
    revision_id: int | None = None
    computed_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    backend_query: str = ""
    associated_finding_ids: list[str] = Field(default_factory=list)
    limitations: str | None = None


class ChartDataContext(BaseModel):
    chart_id: str
    title: str
    chart_type: Literal["bar", "line", "scatter", "area", "curve", "summary"] = "bar"
    series: list[dict[str, Any]] = Field(default_factory=list)
    notes: str | None = None


class TableContextSnapshot(BaseModel):
    table_id: str
    title: str
    columns: list[str] = Field(default_factory=list)
    row_count: int = 0
    sample_rows: list[dict[str, Any]] = Field(default_factory=list)


class PageContext(BaseModel):
    route: str = "/dashboard"
    page_type: CopilotPageType = "dashboard"
    workspace_id: str | None = None
    tender_id: str | None = None
    revision_id: int | None = None
    selected_pump_id: str | None = None
    selected_requirement_id: str | None = None
    selected_evidence_id: str | None = None
    selected_document_id: str | None = None
    selected_finding_id: str | None = None
    selected_condition_id: str | None = None
    selected_fragment_id: str | None = None
    current_pdf_page: int | None = Field(default=None, ge=1)
    current_sheet_name: str | None = None
    selected_cells: str | None = None
    active_filters: dict[str, Any] = Field(default_factory=dict)
    visible_chart_ids: list[str] = Field(default_factory=list)
    selected_row_ids: list[str] = Field(default_factory=list)
    current_job_id: str | None = None
    attached_document_ids: list[str] = Field(default_factory=list)
    interaction_state: dict[str, Any] = Field(default_factory=dict)
    scope_mode: CopilotScopeMode | None = None


class SemanticContextEnvelope(BaseModel):
    workspace_id: str
    workspace_name: str = "Workspace"
    tender_id: str | None = None
    tender_title: str | None = None
    tender_reference: str | None = None
    current_revision_num: int = 0
    requested_revision_num: int | None = None
    scope_mode: CopilotScopeMode = "current_tender"
    page_context: PageContext
    active_entity_summary: dict[str, Any] = Field(default_factory=dict)
    dashboard_metrics: list[MetricDefinition] = Field(default_factory=list)
    charts: list[ChartDataContext] = Field(default_factory=list)
    tables: list[TableContextSnapshot] = Field(default_factory=list)
    privacy_mode: str = "local_only"
    cloud_processing_allowed: bool = False
    ai_provider_active: str = "rules_only"
    security_notes: list[str] = Field(default_factory=list)


class CopilotToolSpec(BaseModel):
    name: str
    family: str
    description: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    required_permissions: list[str] = Field(default_factory=lambda: ["viewer"])
    applicable_scope: list[CopilotScopeMode] = Field(
        default_factory=lambda: ["current_page", "current_selection", "current_tender", "selected_documents", "workspace_tenders"]
    )
    access_mode: Literal["read_only", "write_action", "navigation"] = "read_only"
    estimated_cost: Literal["free_deterministic", "low_db", "medium_compute", "export_io"] = "low_db"
    timeout_seconds: float = 15.0
    evidence_behavior: str = "Returns verified database IDs and Source EvidenceRefs when applicable."
    requires_confirmation: bool = False


class CopilotToolCallPlan(BaseModel):
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    rationale: str = ""
    depends_on: list[int] = Field(default_factory=list)


class CopilotToolExecutionSummary(BaseModel):
    tool_name: str
    family: str
    status: Literal["completed", "failed", "denied", "skipped"] = "completed"
    summary: str
    latency_ms: float = 0.0
    cache_hit: bool = False
    record_count: int = 0
    error: str | None = None


class CopilotCitation(BaseModel):
    evidence_id: str | None = None
    requirement_id: str | None = None
    document_id: str | None = None
    fragment_id: str | None = None
    original_filename: str
    page_number: int | None = None
    sheet_name: str | None = None
    cell_range: str | None = None
    clause_ref: str | None = None
    bbox_json: dict[str, Any] | list[Any] | None = None
    excerpt: str = ""
    fact_kind: FactKind = "extracted_fact"
    equation: str | None = None
    revision_num: int | None = None


class CopilotUIAction(BaseModel):
    action_id: str
    label: str
    action_type: Literal["navigate", "apply_filter", "download", "confirm_action"] = "navigate"
    target_route: str
    params: dict[str, Any] = Field(default_factory=dict)
    requires_confirmation: bool = False
    confirmation_prompt: str | None = None
    is_destructive: bool = False


class ResponseBlock(BaseModel):
    block_type: ResponseBlockType
    title: str | None = None
    fact_kind: FactKind = "extracted_fact"
    payload: dict[str, Any] = Field(default_factory=dict)


class CopilotAnswerEnvelope(BaseModel):
    answer_text: str
    blocks: list[ResponseBlock] = Field(default_factory=list)
    citations: list[CopilotCitation] = Field(default_factory=list)
    tool_summaries: list[CopilotToolExecutionSummary] = Field(default_factory=list)
    applicable_revision: int | None = None
    revision_warning: str | None = None
    assumptions: list[str] = Field(default_factory=list)
    unresolved_information: list[str] = Field(default_factory=list)
    suggested_followups: list[str] = Field(default_factory=list)
    actions: list[CopilotUIAction] = Field(default_factory=list)
    verification_status: VerificationStatus = "verified_deterministic"
    verification_notes: list[str] = Field(default_factory=list)


class CopilotToolResult(BaseModel):
    tool_name: str
    family: str
    success: bool = True
    summary: str
    data: dict[str, Any] = Field(default_factory=dict)
    citations: list[CopilotCitation] = Field(default_factory=list)
    actions: list[CopilotUIAction] = Field(default_factory=list)
    fact_kind: FactKind = "extracted_fact"
    assumptions: list[str] = Field(default_factory=list)
    unresolved: list[str] = Field(default_factory=list)
    error: str | None = None
    latency_ms: float = 0.0
    cache_hit: bool = False
    record_count: int = 0
