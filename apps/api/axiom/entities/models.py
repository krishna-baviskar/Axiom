"""Pump entity model, quantity observations, and identity candidate resolution structures."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from axiom.requirements.evidence import EvidenceRef
from axiom.requirements.statuses import MissingDataExplanation, ResolutionStatus


class PumpLifecycleClass(StrEnum):
    NEW_EQUIPMENT = "new_equipment"
    EXISTING_EQUIPMENT = "existing_equipment"
    DISMANTLE = "dismantle"
    SPARE_PARTS = "spare_parts"
    SERVICES = "services"
    UNRELATED = "unrelated"
    SUPERSEDED = "superseded"


class QuantityObservation(BaseModel):
    model_config = ConfigDict(frozen=True)

    quantity_kind: Literal["total", "duty", "standby", "common_spare"]
    count: int | None = Field(default=None, ge=0)
    raw_text: str
    resolution_status: ResolutionStatus = ResolutionStatus.STATED
    evidence: EvidenceRef


class UnresolvedIdentityCandidate(BaseModel):
    model_config = ConfigDict(frozen=True)

    candidate_tag: str
    candidate_name: str | None = None
    similarity_score: float = Field(ge=0.0, le=1.0)
    matching_signals: list[str] = Field(default_factory=list)
    conflict_reason: str
    evidence_refs: list[EvidenceRef] = Field(default_factory=list)


class PumpEntityModel(BaseModel):
    """Canonical pump asset model avoiding hardcoded tag patterns or sequential assumptions."""

    pump_id: str
    tender_id: str
    original_names: list[str] = Field(default_factory=list)
    aliases: list[str] = Field(default_factory=list)
    equipment_tags: list[str] = Field(default_factory=list)
    datasheet_refs: list[str] = Field(default_factory=list)
    boq_refs: list[str] = Field(default_factory=list)
    application: str | None = None
    pump_family: str | None = None
    lifecycle_classification: PumpLifecycleClass = PumpLifecycleClass.NEW_EQUIPMENT
    lifecycle_rationale: str | None = None
    quantity_observations: list[QuantityObservation] = Field(default_factory=list)
    duty_quantity: int | None = Field(default=None, ge=0)
    standby_quantity: int | None = Field(default=None, ge=0)
    installation_location: str | None = None
    associated_requirement_ids: list[str] = Field(default_factory=list)
    evidence: list[EvidenceRef] = Field(default_factory=list)
    unresolved_identity_candidates: list[UnresolvedIdentityCandidate] = Field(default_factory=list)
    resolution_status: ResolutionStatus = ResolutionStatus.STATED
    missing_explanation: MissingDataExplanation | None = None
