"""Resolution statuses, verification states, missing-data explanations, and data-origin boundaries."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class ResolutionStatus(StrEnum):
    """Explicit requirement and attribute resolution states (never conflate missing types)."""

    STATED = "stated"
    VERIFIED = "verified"
    CONFLICTING = "conflicting"
    SUPERSEDED = "superseded"
    UNRESOLVED = "unresolved"
    NOT_STATED_AFTER_SEARCH = "not_stated_after_search"
    SEARCH_INCOMPLETE = "search_incomplete"
    UNREADABLE = "unreadable"
    NOT_APPLICABLE = "not_applicable"


class VerificationStatus(StrEnum):
    UNVERIFIED = "unverified"
    EVIDENCE_VERIFIED = "evidence_verified"
    CROSS_CHECKED = "cross_checked"
    ENGINEERING_FEASIBLE = "engineering_feasible"
    ENGINEERING_INFEASIBLE = "engineering_infeasible"
    FAILED_RECONSTRUCTION = "failed_reconstruction"


class EffectiveState(StrEnum):
    EFFECTIVE = "effective"
    SUPERSEDED = "superseded"
    TENTATIVE = "tentative"
    EXCLUDED = "excluded"
    WITHDRAWN = "withdrawn"


class DataOriginKind(StrEnum):
    """Enforces separation between facts, effective requirements, calculations, simulations, and reviews."""

    EXTRACTED_OBSERVATION = "extracted_observation"
    RESOLVED_EFFECTIVE_REQUIREMENT = "resolved_effective_requirement"
    DERIVED_ENGINEERING_CALCULATION = "derived_engineering_calculation"
    HYPOTHETICAL_SIMULATION = "hypothetical_simulation"
    HUMAN_REVIEW_DECISION = "human_review_decision"


class MissingDataExplanation(BaseModel):
    """Structured explanation whenever a requirement or value is absent or unreadable."""

    model_config = ConfigDict(frozen=True)

    status: ResolutionStatus
    reason: str
    searched_document_ids: list[str] = Field(default_factory=list)
    unreadable_region_ids: list[str] = Field(default_factory=list)
    recommended_action: str | None = None
