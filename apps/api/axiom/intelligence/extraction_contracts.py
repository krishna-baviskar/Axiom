"""Typed extraction contracts separating deterministic rules-first tasks from semantic AI tasks."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field

from axiom.authority.conflict_resolver import AuthorityConflictFinding
from axiom.authority.effective_view import EffectiveRevisionView
from axiom.authority.revision_store import RevisionCheckpoint
from axiom.compliance.compliance_report import ComplianceReportModel
from axiom.compliance.models import CommercialConditionModel
from axiom.engineering.engineering_models import EngineeringValidationReport
from axiom.entities.identity_resolver import IdentityAmbiguityFinding
from axiom.entities.models import PumpEntityModel
from axiom.entities.quantity_resolver import ReconciledQuantities
from axiom.entities.relationship_graph import TenderRelationshipGraph
from axiom.requirements.models import TechnicalRequirementIR
from axiom.requirements.statuses import MissingDataExplanation
from axiom.zero_loss.audit_models import ZeroLossAuditResult

ExtractionTaskKind = Literal[
    "deterministic_rules",
    "deterministic_table",
    "deterministic_key_value",
    "deterministic_drawing",
    "semantic_ai",
]


class SemanticTechnicalClaim(BaseModel):
    """Schema-constrained AI output for one technical requirement claim."""

    pump_tag_or_name: str | None = None
    canonical_parameter_name: str
    category: str = "unusual_bespoke"
    original_wording: str
    original_value: str
    original_unit: str | None = None
    comparison_operator: str = "eq"
    modality: str = "mandatory"
    is_environmental_observation: bool = False
    exceptions: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    source_fragment_id: str
    quoted_excerpt: str


class SemanticCommercialClaim(BaseModel):
    """Schema-constrained AI output for one commercial/eligibility obligation."""

    category: str = "arbitrary_custom"
    custom_category_label: str | None = None
    original_obligation: str
    responsible_party: str = "Bidder"
    required_action: str
    threshold: str | None = None
    operator: str = "none"
    measurement_unit: str | None = None
    deadline: str | None = None
    eligibility_period: str | None = None
    required_document: str | None = None
    exceptions: list[str] = Field(default_factory=list)
    consequence_of_noncompliance: str | None = None
    stated_disqualification: bool = False
    criticality_reason: str = "Semantic extraction"
    source_fragment_id: str
    quoted_excerpt: str


class SemanticExtractionResponse(BaseModel):
    """Strict structured output envelope returned by AI providers."""

    pump_names_discovered: list[str] = Field(default_factory=list)
    technical_claims: list[SemanticTechnicalClaim] = Field(default_factory=list)
    commercial_claims: list[SemanticCommercialClaim] = Field(default_factory=list)


@dataclass(frozen=True, slots=True)
class ExtractionTaskAudit:
    task_name: str
    mode: ExtractionTaskKind
    context_unit_id: str
    source_fragment_ids: list[str]
    items_extracted: int
    provider_used: str | None = None
    notes: str = ""


@dataclass(slots=True)
class VerifiedClaimIssue:
    claim_type: Literal["technical", "commercial"]
    parameter_or_category: str
    source_fragment_id: str
    reason: str
    quoted_excerpt: str


@dataclass(slots=True)
class SemanticEscalationReport:
    status: Literal[
        "not_needed",
        "executed",
        "skipped_rules_only",
        "degraded_provider_unavailable",
        "degraded_unauthorized",
        "degraded_budget_exceeded",
        "failed_provider_error",
    ]
    provider_name: str
    escalated_units_count: int = 0
    accepted_claims_count: int = 0
    tokens_used: int = 0
    message: str = ""


@dataclass(slots=True)
class PackExtractionResult:
    pumps: list[PumpEntityModel] = field(default_factory=list)
    quantities_by_pump: dict[str, ReconciledQuantities] = field(default_factory=dict)
    technical_requirements: list[TechnicalRequirementIR] = field(default_factory=list)
    commercial_conditions: list[CommercialConditionModel] = field(default_factory=list)
    missing_records: list[MissingDataExplanation] = field(default_factory=list)
    rejected_or_unresolved: list[VerifiedClaimIssue] = field(default_factory=list)
    identity_findings: list[IdentityAmbiguityFinding] = field(default_factory=list)
    authority_findings: list[AuthorityConflictFinding] = field(default_factory=list)
    unresolved_reference_messages: list[str] = field(default_factory=list)
    revision_checkpoints: list[RevisionCheckpoint] = field(default_factory=list)
    effective_view: EffectiveRevisionView | None = None
    relationship_graph: TenderRelationshipGraph | None = None
    zero_loss_audit: ZeroLossAuditResult | None = None
    engineering_report: EngineeringValidationReport | None = None
    compliance_report: ComplianceReportModel | None = None
    task_audits: list[ExtractionTaskAudit] = field(default_factory=list)
    semantic_report: SemanticEscalationReport = field(
        default_factory=lambda: SemanticEscalationReport(status="not_needed", provider_name="rules_only")
    )
    telemetry: dict[str, Any] = field(default_factory=dict)
