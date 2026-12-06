"""Canonical document models, OCR quality telemetry, and scanned-drawing spatial graphs."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from axiom.documents.coordinates import BoundingBox, ImageRegionRef


class DocumentRole(StrEnum):
    CORRIGENDUM = "corrigendum"
    ADDENDUM = "addendum"
    CLARIFICATION_RESPONSE = "clarification_response"
    DATASHEET = "datasheet"
    TECHNICAL_SPEC = "technical_spec"
    COMMERCIAL_TERMS = "commercial_terms"
    BOQ_SCHEDULE = "boq_schedule"
    DRAWING = "drawing"
    GENERAL_TERMS = "general_terms"
    UNKNOWN = "unknown"


class DocumentProcessingStatus(StrEnum):
    UPLOADED = "uploaded"
    QUEUED = "queued"
    PARSING = "parsing"
    OCR_PENDING = "ocr_pending"
    CANONICALIZED = "canonicalized"
    ANALYZED = "analyzed"
    DEGRADED = "degraded"
    FAILED = "failed"


class DocumentRevisionMetadata(BaseModel):
    model_config = ConfigDict(frozen=True)

    version_label: str = "base"
    revision_number: int = Field(default=1, ge=1)
    issue_date_str: str | None = None
    supersedes_document_id: str | None = None
    superseded_by_document_id: str | None = None
    authority_rank: int = Field(default=50, ge=1, le=100)
    precedence_notes: str | None = None


class IngestionWarning(BaseModel):
    model_config = ConfigDict(frozen=True)

    code: str
    severity: Literal["info", "warning", "error"] = "warning"
    message: str
    page_number: int | None = Field(default=None, ge=1)
    recoverable: bool = True


class OcrQualityIndicators(BaseModel):
    model_config = ConfigDict(frozen=True)

    ocr_used: bool = False
    engine_name: str = "none"
    dpi: int | None = Field(default=None, ge=72, le=1200)
    mean_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    min_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    is_low_confidence: bool = False
    is_unreadable_suspect: bool = False
    skew_angle_deg: float | None = None
    preprocessing_steps: list[str] = Field(default_factory=list)


class DrawingSpatialNode(BaseModel):
    """Preserves a spatial label, unit, or callout extracted from a scanned drawing."""

    model_config = ConfigDict(frozen=True)

    node_id: str
    label_text: str
    extracted_value: str | None = None
    unit: str | None = None
    node_kind: Literal[
        "equipment_tag",
        "dimension",
        "elevation",
        "nozzle",
        "title_field",
        "note",
        "callout",
    ] = "callout"
    bbox: BoundingBox
    image_region: ImageRegionRef | None = None
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class DrawingSpatialRelation(BaseModel):
    """Captures preserved geometric/semantic relationships on engineering drawings."""

    model_config = ConfigDict(frozen=True)

    source_node_id: str
    target_node_id: str
    relation_kind: Literal[
        "callout_for",
        "dimension_of",
        "adjacent_to",
        "inside_zone",
        "connected_to",
    ]
    distance_px: float | None = Field(default=None, ge=0.0)


class CanonicalDocument(BaseModel):
    """Immutable canonical representation of an uploaded tender document."""

    model_config = ConfigDict(frozen=True)

    document_id: str
    workspace_id: str
    tender_pack_id: str
    original_filename: str
    sanitized_filename: str
    content_hash: str = Field(min_length=64, max_length=64)
    mime_type: str
    detected_type: str
    byte_size: int = Field(ge=0)
    document_role: DocumentRole = DocumentRole.UNKNOWN
    revision_metadata: DocumentRevisionMetadata = Field(
        default_factory=DocumentRevisionMetadata
    )
    processing_status: DocumentProcessingStatus = DocumentProcessingStatus.UPLOADED
    page_or_sheet_count: int = Field(default=0, ge=0)
    sheet_names: list[str] = Field(default_factory=list)
    ingestion_warnings: list[IngestionWarning] = Field(default_factory=list)
    parser_version: str = "axiom-canonical-v1"
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
