"""Spatial, text-offset, spreadsheet cell-range, and drawing region coordinate models."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class BoundingBox(BaseModel):
    """Immutable 2D bounding box in PDF points, pixels, or normalized [0..1] coordinates."""

    model_config = ConfigDict(frozen=True)

    x0: float = Field(ge=0.0)
    y0: float = Field(ge=0.0)
    x1: float = Field(ge=0.0)
    y1: float = Field(ge=0.0)
    unit: Literal["pt", "px", "normalized"] = "pt"
    page_width: float | None = Field(default=None, gt=0.0)
    page_height: float | None = Field(default=None, gt=0.0)

    @model_validator(mode="after")
    def _validate_bounds(self) -> "BoundingBox":
        if self.x1 < self.x0:
            raise ValueError("BoundingBox x1 must be >= x0")
        if self.y1 < self.y0:
            raise ValueError("BoundingBox y1 must be >= y0")
        if self.unit == "normalized" and (self.x1 > 1.0 or self.y1 > 1.0):
            raise ValueError("Normalized BoundingBox coordinates must be <= 1.0")
        return self


class TextSpanOffset(BaseModel):
    """Character and optional token offsets within a document page or fragment text."""

    model_config = ConfigDict(frozen=True)

    char_start: int = Field(ge=0)
    char_end: int = Field(ge=0)
    token_start: int | None = Field(default=None, ge=0)
    token_end: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _validate_spans(self) -> "TextSpanOffset":
        if self.char_end < self.char_start:
            raise ValueError("char_end must be >= char_start")
        if self.token_start is not None and self.token_end is not None:
            if self.token_end < self.token_start:
                raise ValueError("token_end must be >= token_start")
        return self


class CellRangeRef(BaseModel):
    """Spreadsheet sheet and A1 cell-range coordinate."""

    model_config = ConfigDict(frozen=True)

    sheet_name: str = Field(min_length=1, max_length=128)
    start_row: int = Field(ge=1)
    start_col: int = Field(ge=1)
    end_row: int = Field(ge=1)
    end_col: int = Field(ge=1)
    a1_notation: str = Field(min_length=2, max_length=64)
    merged_origin: str | None = Field(default=None, max_length=32)

    @model_validator(mode="after")
    def _validate_range(self) -> "CellRangeRef":
        if self.end_row < self.start_row or self.end_col < self.start_col:
            raise ValueError("CellRangeRef end_row/end_col must be >= start_row/start_col")
        return self


class ImageRegionRef(BaseModel):
    """Reference to an image crop or zone inside a scanned page or engineering drawing."""

    model_config = ConfigDict(frozen=True)

    region_id: str = Field(min_length=1, max_length=128)
    page_number: int = Field(ge=1)
    region_kind: Literal[
        "title_block",
        "callout",
        "dimension_box",
        "notes_table",
        "schematic_label",
        "diagram_zone",
        "general_region",
    ] = "general_region"
    bbox: BoundingBox
    dpi: int = Field(default=150, ge=72, le=1200)
    rotation_deg: float = Field(default=0.0, ge=-360.0, le=360.0)
    scale_hint: str | None = Field(default=None, max_length=64)
    image_rel_path: str | None = Field(default=None, max_length=255)


class DocumentCoordinate(BaseModel):
    """Unified immutable locator pinning a claim or fragment to exact document coordinates."""

    model_config = ConfigDict(frozen=True)

    document_id: str = Field(min_length=1)
    page_number: int = Field(default=1, ge=1)
    sheet_name: str | None = Field(default=None, max_length=128)
    cell_range: CellRangeRef | None = None
    bbox: BoundingBox | None = None
    text_span: TextSpanOffset | None = None
    image_region: ImageRegionRef | None = None
    section_path: str | None = Field(default=None, max_length=255)
    clause_ref: str | None = Field(default=None, max_length=128)
