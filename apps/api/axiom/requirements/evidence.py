"""Typed EvidenceRef model pinning claims to exact fragment spans and entity-binding proof."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from axiom.documents.coordinates import BoundingBox, DocumentCoordinate, TextSpanOffset


class ExtractionMethod(StrEnum):
    RULES_DETERMINISTIC = "rules_deterministic"
    TABLE_STRUCTURE = "table_structure"
    OCR_CALLOUT = "ocr_callout"
    AI_STRUCTURED = "ai_structured"
    RESIDUAL_PASS = "residual_pass"
    HUMAN_ENTRY = "human_entry"


class EvidenceSupportKind(StrEnum):
    """Distinguishes verbatim exact match from semantic support and derived context."""

    EXACT_SOURCE_MATCH = "exact_source_match"
    SEMANTIC_SUPPORT = "semantic_support"
    CORRIGENDUM_OVERRIDE = "corrigendum_override"
    TABLE_HEADER_CONTEXT = "table_header_context"
    CROSS_REFERENCE_CHAIN = "cross_reference_chain"
    DRAWING_CALLOUT = "drawing_callout"


class RelevantContextRef(BaseModel):
    model_config = ConfigDict(frozen=True)

    context_kind: Literal[
        "table_header",
        "section_heading",
        "parent_clause",
        "pump_tag_binding",
        "cross_reference",
        "footnote",
    ]
    fragment_id: str | None = None
    document_id: str
    summary_text: str


class EvidenceRef(BaseModel):
    """Claim-level evidence reference linking structured requirements to exact source proofs."""

    model_config = ConfigDict(frozen=True)

    evidence_id: str
    source_fragment_id: str
    document_id: str
    coordinate: DocumentCoordinate
    text_span: TextSpanOffset
    exact_supporting_text: str = Field(min_length=1)
    bbox: BoundingBox | None = None
    extraction_method: ExtractionMethod
    support_kind: EvidenceSupportKind = EvidenceSupportKind.EXACT_SOURCE_MATCH
    source_content_hash: str = Field(min_length=64, max_length=64)
    relevant_context_refs: list[RelevantContextRef] = Field(default_factory=list)
    entity_binding_verified: bool = False
    entity_binding_rationale: str | None = None
    authority_rank: int = Field(default=50, ge=1, le=100)
    weight: float = Field(default=1.0, ge=0.0, le=1.0)
