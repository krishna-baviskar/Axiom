"""Isolated company/manufacturer qualification profile kept strictly separate from tender facts."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from axiom.persistence.models import HumanReviewDecision
from axiom.requirements.statuses import DataOriginKind


class CompletedProjectRecord(BaseModel):
    project_name: str
    value_usd: Decimal
    completion_year: int | None = None
    pump_family: str | None = None
    scope_summary: str = ""


class ManufacturerProfile(BaseModel):
    """Authorized user-supplied qualification record (never invented or conflated with tender facts)."""

    profile_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    workspace_id: str
    tender_pack_id: str
    origin_kind: Literal[DataOriginKind.HUMAN_REVIEW_DECISION] = (
        DataOriginKind.HUMAN_REVIEW_DECISION
    )
    company_name: str = ""
    average_annual_turnover_usd: Decimal | None = None
    net_worth_usd: Decimal | None = None
    certifications: list[str] = Field(default_factory=list)
    completed_projects: list[CompletedProjectRecord] = Field(default_factory=list)
    approved_manufacturer_status: bool | None = None
    approved_authorities: list[str] = Field(default_factory=list)
    available_documents: list[str] = Field(default_factory=list)
    bid_security_ready: bool | None = None
    msme_or_exempt_status: bool | None = None
    is_joint_venture: bool | None = None
    max_delivery_lead_time_days: int | None = None
    custom_qualifications: dict[str, Any] = Field(default_factory=dict)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


def load_manufacturer_profile(
    session: Session,
    *,
    workspace_id: str,
    tender_pack_id: str,
) -> ManufacturerProfile | None:
    """Load latest persisted ManufacturerProfile from isolated human review decision table."""
    row = session.scalar(
        select(HumanReviewDecision)
        .where(
            HumanReviewDecision.tender_pack_id == tender_pack_id,
            HumanReviewDecision.target_type == "manufacturer_profile",
        )
        .order_by(HumanReviewDecision.created_at.desc())
    )
    if row is None:
        return None
    payload = dict(row.override_payload_json or {})
    payload.setdefault("workspace_id", workspace_id)
    payload.setdefault("tender_pack_id", tender_pack_id)
    return ManufacturerProfile.model_validate(payload)


def save_manufacturer_profile(
    session: Session,
    *,
    profile: ManufacturerProfile,
    rationale: str = "User-entered manufacturer qualification profile",
) -> ManufacturerProfile:
    """Persist authorized company qualification profile strictly separate from extracted tender facts."""
    stored = profile.model_copy(update={"updated_at": datetime.now(timezone.utc)})
    session.add(
        HumanReviewDecision(
            workspace_id=stored.workspace_id,
            tender_pack_id=stored.tender_pack_id,
            target_type="manufacturer_profile",
            target_id=stored.tender_pack_id,
            decision="approve",
            rationale=rationale,
            override_payload_json=stored.model_dump(mode="json"),
        )
    )
    session.commit()
    return stored
