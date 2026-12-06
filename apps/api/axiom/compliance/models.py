"""Commercial, eligibility, and bidding condition models supporting arbitrary clauses."""

from __future__ import annotations

from decimal import Decimal
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

from axiom.requirements.evidence import EvidenceRef
from axiom.requirements.models import (
    ComparisonOperator,
    LogicalConditionNode,
    RequirementRevisionRecord,
)
from axiom.requirements.statuses import EffectiveState, MissingDataExplanation, ResolutionStatus


class CommercialCategory(StrEnum):
    BID_BOND_EMD = "bid_bond_emd"
    PERFORMANCE_SECURITY = "performance_security"
    PAYMENT_TERMS = "payment_terms"
    DELIVERY_SCHEDULE = "delivery_schedule"
    LIQUIDATED_DAMAGES = "liquidated_damages"
    WARRANTY_DEFECT_LIABILITY = "warranty_defect_liability"
    FINANCIAL_ELIGIBILITY = "financial_eligibility"
    TECHNICAL_EXPERIENCE = "technical_experience"
    JOINT_VENTURE_CONSORTIUM = "joint_venture_consortium"
    LOCAL_CONTENT = "local_content"
    VALIDITY_PERIOD = "validity_period"
    GOVERNING_LAW_ARBITRATION = "governing_law_arbitration"
    PENALTIES_TERMINATION = "penalties_termination"
    EVALUATION_CRITERIA = "evaluation_criteria"
    ARBITRARY_CUSTOM = "arbitrary_custom"


class CommercialCriticality(StrEnum):
    DEALBREAKER = "dealbreaker"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class CommercialConditionModel(BaseModel):
    """Structured commercial/bidding obligation preserving compound rules and evidence."""

    condition_id: str
    tender_id: str
    category: CommercialCategory
    custom_category_label: str | None = None
    original_obligation: str
    responsible_party: str
    required_action: str
    threshold: Decimal | str | None = None
    operator: ComparisonOperator = ComparisonOperator.NONE
    measurement_unit: str | None = None
    normalized_threshold: Decimal | None = None
    normalized_unit: str | None = None
    deadline: str | None = None
    eligibility_period: str | None = None
    required_document: str | None = None
    exceptions: list[str] = Field(default_factory=list)
    consequence_of_noncompliance: str | None = None
    criticality: CommercialCriticality = CommercialCriticality.MEDIUM
    criticality_reason: str
    logical_condition_tree: LogicalConditionNode | None = None
    evidence: list[EvidenceRef] = Field(default_factory=list)
    effective_version: int = Field(default=1, ge=1)
    effective_state: EffectiveState = EffectiveState.EFFECTIVE
    resolution_status: ResolutionStatus = ResolutionStatus.STATED
    missing_explanation: MissingDataExplanation | None = None
    revision_history: list[RequirementRevisionRecord] = Field(default_factory=list)
    extra_attributes: dict[str, Any] = Field(default_factory=dict)
