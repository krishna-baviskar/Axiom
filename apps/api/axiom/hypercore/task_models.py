"""Typed DAG task models, persisted checkpoint state, and cancellation contracts for HyperCore."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class TaskState(StrEnum):
    PENDING = "pending"
    READY = "ready"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    SKIPPED = "skipped"


class TaskFailureInfo(BaseModel):
    error_code: str = "task_execution_error"
    message: str
    retry_count: int = 0
    recoverable: bool = True
    failed_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class TaskNode(BaseModel):
    """Single dependency-tracked unit of work inside the HyperCore DAG."""

    task_id: str
    stage_name: str
    description: str = ""
    input_hashes: dict[str, str] = Field(default_factory=dict)
    dependency_ids: list[str] = Field(default_factory=list)
    config_version: str = "hypercore-v1"
    estimated_resource_cost: float = Field(default=1.0, ge=0.0)
    estimated_memory_mb: float = Field(default=32.0, ge=0.0)
    is_heavy_ai_task: bool = False
    is_mandatory_gate: bool = False
    processing_state: TaskState = TaskState.PENDING
    result_ref: str | None = None
    failure_info: TaskFailureInfo | None = None
    cancellation_state: bool = False
    retry_count: int = 0
    max_retries: int = 1
    duration_ms: float = 0.0
    started_at: str | None = None
    completed_at: str | None = None


class TaskGraphSnapshot(BaseModel):
    """Serializable persisted snapshot enabling safe resume after job interruption."""

    job_id: str
    tender_pack_id: str
    workspace_id: str
    profile_name: str
    config_version: str = "hypercore-v1"
    overall_state: TaskState = TaskState.PENDING
    tasks: dict[str, TaskNode] = Field(default_factory=dict)
    execution_order: list[str] = Field(default_factory=list)
    recovered_from_checkpoint: bool = False
    checkpoint_version: int = 1
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    metadata: dict[str, Any] = Field(default_factory=dict)
