"""Typed audit, span, reconciliation, debt scheduling, and coverage models for AXIOM Zero-Loss."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from axiom.documents.fragments import FragmentDisposition


class SpanInterval(BaseModel):
    """Half-open character interval [start, end) inside a canonical fragment."""

    model_config = ConfigDict(frozen=True)

    start: int = Field(ge=0)
    end: int = Field(ge=0)
    label: str = "covered"
    requirement_id: str | None = None
    protected_qualifier: bool = False


class AtomicObligation(BaseModel):
    """Single decomposable semantic obligation extracted from part of a fragment."""

    model_config = ConfigDict(frozen=True)

    atom_id: str
    parent_fragment_id: str
    document_id: str
    char_start: int = Field(ge=0)
    char_end: int = Field(ge=0)
    text: str
    actor: str | None = None
    required_action: str
    target: str | None = None
    modality: str = "mandatory"
    value: str | None = None
    unit: str | None = None
    operator: str | None = None
    time_condition: str | None = None
    exception: str | None = None
    consequence: str | None = None
    applicability: str | None = None
    logic_connector: Literal["and", "or", "none"] = "none"
    parent_clause_ref: str | None = None
    parent_heading_path: list[str] = Field(default_factory=list)
    contains_protected_qualifier: bool = False
    is_meaningful_obligation: bool = True


class FragmentAccountingRecord(BaseModel):
    """Conservation ledger entry accounting for 100% of discovered source fragments."""

    fragment_id: str
    document_id: str
    primary_disposition: FragmentDisposition
    additional_roles: list[FragmentDisposition] = Field(default_factory=list)
    disposition_reason: str
    supporting_requirement_ids: list[str] = Field(default_factory=list)
    covered_spans: list[SpanInterval] = Field(default_factory=list)
    uncovered_spans: list[SpanInterval] = Field(default_factory=list)
    coverage_ratio: float = Field(default=0.0, ge=0.0, le=1.0)
    processing_method: str = "deterministic_zero_loss"
    review_status: Literal["auto_accounted", "needs_review", "human_reviewed", "incomplete_region"] = "auto_accounted"
    unresolved_portions: list[str] = Field(default_factory=list)
    classification_version: str = "zero-loss-v1"
    masked_preview: str = ""
    original_text: str = ""


class SourceLedgerRecord(BaseModel):
    """Debit/source side linking meaningful spans/atoms to requirements or justified dispositions."""

    record_id: str
    fragment_id: str
    document_id: str
    atom_id: str | None = None
    span_start: int = Field(ge=0)
    span_end: int = Field(ge=0)
    excerpt: str
    linked_requirement_id: str | None = None
    disposition: FragmentDisposition
    is_balanced: bool = False
    unbalanced_reason: str | None = None


class RequirementLedgerRecord(BaseModel):
    """Credit/requirement side verifying every accepted claim traces back to valid source evidence."""

    requirement_id: str
    claim_kind: Literal["technical", "commercial"]
    parameter_or_category: str
    effective_state: str
    has_evidence: bool = False
    evidence_count: int = 0
    valid_evidence_count: int = 0
    superseded_only_evidence: bool = False
    evidence_supported_value: bool = False
    is_balanced: bool = False
    issues: list[str] = Field(default_factory=list)


class ReconciliationIssueKind(StrEnum):
    REQUIREMENT_MISSING_EVIDENCE = "requirement_missing_evidence"
    SOURCE_SPAN_WITHOUT_REQUIREMENT = "source_span_without_requirement"
    UNSUPPORTED_INFERRED_VALUE = "unsupported_inferred_value"
    CONFLICTING_DISPOSITION = "conflicting_disposition"
    INCOMPLETE_SEMANTIC_COVERAGE = "incomplete_semantic_coverage"
    INVALID_EVIDENCE_REFERENCE = "invalid_evidence_reference"
    DUPLICATE_EFFECTIVE_REQUIREMENT = "duplicate_effective_requirement"
    SUPERSEDED_ONLY_EVIDENCE = "superseded_only_evidence"


class ReconciliationFinding(BaseModel):
    """Machine-readable audit finding emitted by double-entry reconciliation."""

    finding_id: str
    issue_kind: ReconciliationIssueKind
    severity: Literal["critical", "high", "medium", "low"]
    fragment_id: str | None = None
    requirement_id: str | None = None
    title: str
    description: str
    evidence_excerpt: str | None = None


class DriftCategory(StrEnum):
    MISSING_NUMERICAL_THRESHOLD = "missing_numerical_threshold"
    MISSING_UNIT = "missing_unit"
    CHANGED_OPERATOR = "changed_operator"
    MISSING_CONDITION = "missing_condition"
    MISSING_EXCEPTION = "missing_exception"
    MISSING_DEADLINE_QUALIFIER = "missing_deadline_qualifier"
    LOST_NEGATION = "lost_negation"
    CHANGED_MODALITY = "changed_modality"
    INCORRECT_BOOLEAN_LOGIC = "incorrect_boolean_logic"
    MISSING_RESPONSIBLE_PARTY = "missing_responsible_party"
    MISSING_CONSEQUENCE = "missing_consequence"


class ReconstructionResult(BaseModel):
    """Deterministically synthesized obligation from structured IR vs original wording."""

    requirement_id: str
    claim_kind: Literal["technical", "commercial"]
    parameter_or_category: str
    original_wording: str
    reconstructed_text: str
    drifts: list[DriftCategory] = Field(default_factory=list)
    drift_details: list[str] = Field(default_factory=list)
    passed_deterministic_check: bool = True
    semantic_advisory_match: bool | None = None
    semantic_advisory_note: str | None = None


class ChallengeCategory(StrEnum):
    ALTERNATIVE_VALUE = "alternative_value"
    MISSED_AMENDMENT = "missed_amendment"
    MISSED_EXCEPTION = "missed_exception"
    CONTRADICTORY_CLAUSE = "contradictory_clause"
    ENTITY_IDENTITY_AMBIGUITY = "entity_identity_ambiguity"
    SCOPE_RESTRICTION = "scope_restriction"
    UNIT_INCONSISTENCY = "unit_inconsistency"
    INCORRECT_SOURCE_ASSOCIATION = "incorrect_source_association"


class ChallengeFinding(BaseModel):
    """Finding raised by independent high-risk claim challenge search."""

    challenge_id: str
    requirement_id: str
    category: ChallengeCategory
    severity: Literal["critical", "high", "medium", "low"]
    summary: str
    counter_fragment_id: str | None = None
    counter_excerpt: str | None = None
    advisory_only: bool = False


class SchedulerTaskStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    RESOLVED = "resolved"
    MAX_RETRIES_EXHAUSTED = "max_retries_exhausted"
    BLOCKED_BY_DEPENDENCY = "blocked_by_dependency"
    SKIPPED_BUDGET = "skipped_budget"


@dataclass(frozen=True, slots=True)
class SchedulerWeights:
    risk_weight: float = 1.0
    uncertainty_weight: float = 1.0
    info_gain_weight: float = 1.0
    cost_epsilon: float = 0.05
    mandatory_boost: float = 10.0
    starvation_age_boost: float = 0.35


class InformationDebtTask(BaseModel):
    """Scheduled unresolved investigation item prioritized by risk/uncertainty/gain/cost."""

    task_id: str
    target_id: str
    target_kind: Literal["fragment", "requirement", "pump", "document"]
    task_type: str
    description: str
    uncertainty: float = Field(ge=0.0, le=1.0)
    estimated_business_risk: float = Field(ge=0.0, le=1.0)
    expected_information_gain: float = Field(ge=0.0, le=1.0)
    estimated_cost: float = Field(ge=0.01)
    retry_count: int = Field(default=0, ge=0)
    max_retries: int = Field(default=2, ge=1)
    dependencies: list[str] = Field(default_factory=list)
    mandatory_review: bool = False
    age_iterations: int = Field(default=0, ge=0)
    priority_score: float = 0.0
    priority_rationale: str = ""
    status: SchedulerTaskStatus = SchedulerTaskStatus.PENDING


class InvestigationStepTrace(BaseModel):
    iteration: int
    stage: str
    actions_executed: int
    new_claims_recovered: int
    claims_rejected: int
    open_debt_tasks: int
    progress_fingerprint: str
    notes: str = ""


class ZeroLossCoverageMetrics(BaseModel):
    """Eight strictly separated coverage and recovery metrics (never called extraction accuracy)."""

    file_ingestion_coverage: float = Field(default=0.0, ge=0.0, le=1.0)
    page_and_sheet_coverage: float = Field(default=0.0, ge=0.0, le=1.0)
    fragment_accounting_coverage: float = Field(default=0.0, ge=0.0, le=1.0)
    evidence_linked_requirement_coverage: float = Field(default=0.0, ge=0.0, le=1.0)
    total_documents: int = 0
    succeeded_documents: int = 0
    total_fragments: int = 0
    accounted_fragments: int = 0
    unresolved_fragment_count: int = 0
    unreadable_region_count: int = 0
    residual_obligations_recovered: int = 0
    unsupported_claims_rejected: int = 0
    document_completion_blocked: bool = False
    completion_block_reasons: list[str] = Field(default_factory=list)
    disclaimer: str = (
        "Measured source accounting and evidence-link coverage only; not a measure of unlabelled extraction recall or accuracy."
    )


@dataclass(slots=True)
class ZeroLossAuditResult:
    """Complete self-reconciliation audit bundle produced by InvestigationLoop."""

    fragment_records: list[FragmentAccountingRecord] = field(default_factory=list)
    atomic_obligations: list[AtomicObligation] = field(default_factory=list)
    source_ledger: list[SourceLedgerRecord] = field(default_factory=list)
    requirement_ledger: list[RequirementLedgerRecord] = field(default_factory=list)
    reconciliation_findings: list[ReconciliationFinding] = field(default_factory=list)
    reconstructions: list[ReconstructionResult] = field(default_factory=list)
    challenges: list[ChallengeFinding] = field(default_factory=list)
    debt_tasks: list[InformationDebtTask] = field(default_factory=list)
    loop_trace: list[InvestigationStepTrace] = field(default_factory=list)
    termination_reason: str = "converged"
    residual_recovered_count: int = 0
    unsupported_rejected_count: int = 0
    coverage: ZeroLossCoverageMetrics = field(default_factory=ZeroLossCoverageMetrics)
