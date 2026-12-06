"""Canonical table structure models for PDFs and spreadsheets."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from axiom.documents.coordinates import BoundingBox, CellRangeRef


class TableHeaderPath(BaseModel):
    model_config = ConfigDict(frozen=True)

    col_index: int = Field(ge=0)
    header_levels: list[str] = Field(default_factory=list)
    unit_hint: str | None = None
    column_role: str | None = None


class TableCellModel(BaseModel):
    model_config = ConfigDict(frozen=True)

    row_index: int = Field(ge=0)
    col_index: int = Field(ge=0)
    cell_ref: str | None = None
    raw_text: str
    evaluated_value: str | None = None
    formula_text: str | None = None
    row_span: int = Field(default=1, ge=1)
    col_span: int = Field(default=1, ge=1)
    header_path: list[str] = Field(default_factory=list)
    fragment_id: str | None = None
    is_header: bool = False


class TableRowModel(BaseModel):
    model_config = ConfigDict(frozen=True)

    row_index: int = Field(ge=0)
    row_label: str | None = None
    cells: list[TableCellModel] = Field(default_factory=list)
    fragment_id: str | None = None


class CanonicalTable(BaseModel):
    model_config = ConfigDict(frozen=True)

    table_id: str
    document_id: str
    tender_pack_id: str
    page_number: int = Field(default=1, ge=1)
    sheet_name: str | None = None
    caption: str | None = None
    headers: list[TableHeaderPath] = Field(default_factory=list)
    rows: list[TableRowModel] = Field(default_factory=list)
    bbox: BoundingBox | None = None
    cell_range: CellRangeRef | None = None
    extraction_method: Literal["pdfplumber", "pymupdf", "openpyxl", "ocr_table"] = "pdfplumber"
    parser_version: str = "axiom-canonical-v1"
