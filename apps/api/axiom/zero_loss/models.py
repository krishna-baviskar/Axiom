"""Zero-Loss accounting ledger, residual span, and human review models."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field

from axiom.documents.fragments import FragmentDisposition
from axiom.requirements.statuses import DataOriginKind


class LedgerEntryModel(BaseModel):
    entry_id: str
    tender_id: str
    entry_type: str
    fragment_id: str | None = None
    requirement_id: str | None = None
    disposition: FragmentDisposition
    debit_account: str
    credit_account: str
    amount_units: float = 1.0
    status: str = "reconciled"
    notes: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class HumanReviewDecisionModel(BaseModel):
    decision_id: str
    tender_id: str
    reviewer_user_id: str | None = None
    origin_kind: Literal[DataOriginKind.HUMAN_REVIEW_DECISION] = (
        DataOriginKind.HUMAN_REVIEW_DECISION
    )
    target_type: Literal[
        "requirement",
        "pump_entity",
        "commercial_condition",
        "validation_finding",
        "fragment",
    ]
    target_id: str
    decision: Literal["approve", "reject", "override", "request_clarification", "mark_unreadable"]
    rationale: str = Field(min_length=3, max_length=2000)
    override_payload: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
