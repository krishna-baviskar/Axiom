"""Unified executable compliance report compiler for AXIOM Phase 8."""

from __future__ import annotations

from datetime import datetime, timezone

from pydantic import BaseModel, Field

from axiom.authority.conflict_resolver import AuthorityConflictFinding
from axiom.compliance.clarification_generator import (
    PreBidClarification,
    generate_prebid_clarifications,
)
from axiom.compliance.commercial_conflicts import (
    CommercialConflictItem,
    detect_commercial_conflicts,
)
from axiom.compliance.criticality import (
    CRITICALITY_DISCLAIMER,
    CriticalityExplanation,
)
from axiom.compliance.deadline_tracker import DeadlineTrackerResult, track_tender_deadlines
from axiom.compliance.document_checklist import DocumentChecklistResult, build_submission_checklist
from axiom.compliance.eligibility import EligibilitySummary, evaluate_eligibility
from axiom.compliance.manufacturer_profile import ManufacturerProfile
from axiom.compliance.models import CommercialConditionModel, CommercialCriticality
from axiom.documents.fragments import CanonicalFragment
from axiom.documents.models import CanonicalDocument
from axiom.engineering.engineering_models import EngineeringValidationReport
from axiom.requirements.models import TechnicalRequirementIR
from axiom.zero_loss.audit_models import ZeroLossAuditResult


class ComplianceReportModel(BaseModel):
    tender_id: str
    evaluated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    profile_present: bool = False
    eligibility: EligibilitySummary
    criticality_explanations: list[CriticalityExplanation] = Field(default_factory=list)
    deadlines: DeadlineTrackerResult = Field(default_factory=DeadlineTrackerResult)
    checklist: DocumentChecklistResult = Field(default_factory=DocumentChecklistResult)
    commercial_conflicts: list[CommercialConflictItem] = Field(default_factory=list)
    clarifications: list[PreBidClarification] = Field(default_factory=list)
    open_clarifications_count: int = 0
    resolved_clarifications_count: int = 0
    dealbreaker_count: int = 0
    disclaimer: str = CRITICALITY_DISCLAIMER


def build_compliance_report(
    *,
    tender_id: str,
    conditions: list[CommercialConditionModel],
    requirements: list[TechnicalRequirementIR],
    documents_by_id: dict[str, CanonicalDocument],
    fragments: list[CanonicalFragment],
    profile: ManufacturerProfile | None = None,
    authority_conflicts: list[AuthorityConflictFinding] | None = None,
    engineering_report: EngineeringValidationReport | None = None,
    zero_loss_audit: ZeroLossAuditResult | None = None,
    existing_resolutions: dict[str, tuple[str, str | None, str | None]] | None = None,
    reference_year: int | None = None,
) -> ComplianceReportModel:
    """Compile AST evaluations, criticality explanations, checklists, deadlines, conflicts, and clarifications."""
    eligibility = evaluate_eligibility(
        tender_id=tender_id,
        conditions=conditions,
        profile=profile,
        reference_year=reference_year,
    )
    deadlines = track_tender_deadlines(
        conditions=conditions,
        technical_requirements=requirements,
    )
    checklist = build_submission_checklist(
        conditions=conditions,
        profile=profile,
    )
    commercial_conflicts = detect_commercial_conflicts(conditions)
    clarifications = generate_prebid_clarifications(
        requirements=requirements,
        documents_by_id=documents_by_id,
        fragments=fragments,
        authority_conflicts=authority_conflicts,
        commercial_conflicts=commercial_conflicts,
        deadline_conflicts=deadlines.conflicts,
        engineering_report=engineering_report,
        eligibility_summary=eligibility,
        zero_loss_audit=zero_loss_audit,
        existing_resolutions=existing_resolutions,
    )
    crit_explanations = [item.criticality_explanation for item in eligibility.items]
    dealbreakers = sum(
        1 for c in crit_explanations if c.criticality == CommercialCriticality.DEALBREAKER
    )
    open_clr = sum(1 for c in clarifications if c.status == "open")
    resolved_clr = sum(1 for c in clarifications if c.status == "resolved")

    return ComplianceReportModel(
        tender_id=tender_id,
        profile_present=profile is not None,
        eligibility=eligibility,
        criticality_explanations=crit_explanations,
        deadlines=deadlines,
        checklist=checklist,
        commercial_conflicts=commercial_conflicts,
        clarifications=clarifications,
        open_clarifications_count=open_clr,
        resolved_clarifications_count=resolved_clr,
        dealbreaker_count=dealbreakers,
    )
