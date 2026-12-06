"""Immutable canonical source fragment representation."""

from __future__ import annotations

import hashlib
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator

from axiom.documents.coordinates import BoundingBox, CellRangeRef, TextSpanOffset
from axiom.documents.models import (
    DrawingSpatialNode,
    DrawingSpatialRelation,
    OcrQualityIndicators,
)


class FragmentDisposition(StrEnum):
    TECHNICAL_REQUIREMENT = "technical_requirement"
    COMMERCIAL_REQUIREMENT = "commercial_requirement"
    SUPPORTING_EVIDENCE = "supporting_evidence"
    DUPLICATE = "duplicate"
    SUPERSEDED = "superseded"
    JUSTIFIED_EXCLUSION = "justified_exclusion"
    UNRESOLVED = "unresolved"


class FragmentType(StrEnum):
    HEADING = "heading"
    PARAGRAPH = "paragraph"
    LIST_ITEM = "list_item"
    TABLE_CELL = "table_cell"
    TABLE_ROW = "table_row"
    TABLE_CAPTION = "table_caption"
    FOOTNOTE = "footnote"
    HEADER = "header"
    FOOTER = "footer"
    TITLE_BLOCK = "title_block"
    CALLOUT = "callout"
    DIMENSION_LABEL = "dimension_label"
    DRAWING_NOTE = "drawing_note"
    ANNOTATION = "annotation"


class NeighborReferences(BaseModel):
    model_config = ConfigDict(frozen=True)

    prev_fragment_id: str | None = None
    next_fragment_id: str | None = None
    parent_fragment_id: str | None = None
    child_fragment_ids: list[str] = Field(default_factory=list)


class CanonicalFragment(BaseModel):
    """Immutable canonical source fragment preserving original text and full context."""

    model_config = ConfigDict(frozen=True)

    fragment_id: str
    document_id: str
    tender_pack_id: str
    workspace_id: str
    page_number: int = Field(default=1, ge=1)
    sheet_name: str | None = None
    cell_range: CellRangeRef | None = None
    bbox: BoundingBox | None = None
    text_offsets: TextSpanOffset
    original_text: str
    normalized_text: str
    reading_order: int = Field(ge=0)
    heading_hierarchy: list[str] = Field(default_factory=list)
    associated_table_headers: list[str] = Field(default_factory=list)
    neighbor_refs: NeighborReferences = Field(default_factory=NeighborReferences)
    ocr_quality: OcrQualityIndicators = Field(default_factory=OcrQualityIndicators)
    parser_version: str = "axiom-canonical-v1"
    disposition_status: FragmentDisposition = FragmentDisposition.UNRESOLVED
    fragment_type: FragmentType = FragmentType.PARAGRAPH
    clause_ref: str | None = None
    drawing_spatial_nodes: list[DrawingSpatialNode] = Field(default_factory=list)
    drawing_spatial_relations: list[DrawingSpatialRelation] = Field(default_factory=list)
    security_flags: list[str] = Field(default_factory=list)
    content_hash: str = ""

    @model_validator(mode="after")
    def _ensure_content_hash(self) -> "CanonicalFragment":
        if not self.content_hash:
            digest = hashlib.sha256(self.original_text.encode("utf-8")).hexdigest()
            object.__setattr__(self, "content_hash", digest)
        return self
