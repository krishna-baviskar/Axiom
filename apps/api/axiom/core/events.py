"""Processing event and job telemetry contracts."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class ProcessingStage(StrEnum):
    QUEUED = "queued"
    INGESTION = "ingestion"
    CANONICALIZATION = "canonicalization"
    ENTITY_RESOLUTION = "entity_resolution"
    EXTRACTION = "extraction"
    RECONCILIATION = "reconciliation"
    ZERO_LOSS_AUDIT = "zero_loss_audit"
    ENGINEERING_PROOF = "engineering_proof"
    EXPORT_READY = "export_ready"


class EventSeverity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class JobStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    COMPLETED_WITH_WARNINGS = "completed_with_warnings"
    FAILED = "failed"


class ProcessingEventContract(BaseModel):
    """Deterministic processing event schema persisted and streamed to UI clients."""

    event_id: str
    workspace_id: str
    tender_pack_id: str
    job_id: str
    stage: ProcessingStage
    event_type: str
    severity: EventSeverity = EventSeverity.INFO
    message: str
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class JobProgressSnapshot(BaseModel):
    """Summary snapshot of a tender processing job."""

    job_id: str
    tender_pack_id: str
    profile: str
    status: JobStatus
    current_stage: ProcessingStage
    progress_pct: float = Field(ge=0.0, le=100.0)
    duration_ms: float = 0.0
    degraded_modes: list[str] = Field(default_factory=list)
