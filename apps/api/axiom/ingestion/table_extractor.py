"""Table extraction combining PyMuPDF find_tables() and selective pdfplumber reconstruction."""

from __future__ import annotations

import uuid
from typing import Any

import pdfplumber

from axiom.documents.coordinates import BoundingBox
from axiom.documents.table_models import (
    CanonicalTable,
    TableCellModel,
    TableHeaderPath,
    TableRowModel,
)


def _clean_cell(value: Any) -> str:
    if value is None:
        return ""
    return " ".join(str(value).split())


def _build_canonical_table(
    *,
    document_id: str,
    tender_pack_id: str,
    page_number: int,
    raw_rows: list[list[str]],
    bbox: BoundingBox | None,
    method: str,
) -> CanonicalTable | None:
    non_empty = [r for r in raw_rows if any(cell.strip() for cell in r)]
    if len(non_empty) < 2:
        return None

    col_count = max(len(r) for r in non_empty)
    header_row = non_empty[0]
    headers = [
        TableHeaderPath(
            col_index=col_idx,
            header_levels=[_clean_cell(header_row[col_idx]) if col_idx < len(header_row) else f"Col {col_idx + 1}"],
        )
        for col_idx in range(col_count)
    ]

    body_rows: list[TableRowModel] = []
    for r_idx, row_vals in enumerate(non_empty[1:], start=1):
        cells: list[TableCellModel] = []
        for c_idx in range(col_count):
            val = _clean_cell(row_vals[c_idx]) if c_idx < len(row_vals) else ""
            cells.append(
                TableCellModel(
                    row_index=r_idx,
                    col_index=c_idx,
                    raw_text=val,
                    header_path=headers[c_idx].header_levels,
                    is_header=False,
                )
            )
        row_label = cells[0].raw_text if cells and cells[0].raw_text else f"Row {r_idx}"
        body_rows.append(
            TableRowModel(row_index=r_idx, row_label=row_label, cells=cells)
        )

    return CanonicalTable(
        table_id=str(uuid.uuid4()),
        document_id=document_id,
        tender_pack_id=tender_pack_id,
        page_number=page_number,
        headers=headers,
        rows=body_rows,
        bbox=bbox,
        extraction_method=method,  # type: ignore[arg-type]
    )


def extract_tables_from_pdf_page(
    *,
    fitz_page: Any,
    pdf_path: str,
    document_id: str,
    tender_pack_id: str,
    page_number: int,
    prefer_pdfplumber: bool = False,
) -> list[CanonicalTable]:
    """Extract structured tables using PyMuPDF first, with selective pdfplumber fallback."""
    tables: list[CanonicalTable] = []
    page_w = float(fitz_page.rect.width)
    page_h = float(fitz_page.rect.height)

    if not prefer_pdfplumber and hasattr(fitz_page, "find_tables"):
        try:
            finder = fitz_page.find_tables()
            for tbl in getattr(finder, "tables", []):
                raw = tbl.extract()
                if not raw:
                    continue
                x0, y0, x1, y1 = tbl.bbox
                bbox = BoundingBox(
                    x0=max(0.0, float(x0)),
                    y0=max(0.0, float(y0)),
                    x1=max(0.0, float(x1)),
                    y1=max(0.0, float(y1)),
                    unit="pt",
                    page_width=page_w,
                    page_height=page_h,
                )
                built = _build_canonical_table(
                    document_id=document_id,
                    tender_pack_id=tender_pack_id,
                    page_number=page_number,
                    raw_rows=[[_clean_cell(c) for c in row] for row in raw],
                    bbox=bbox,
                    method="pymupdf",
                )
                if built is not None:
                    tables.append(built)
        except Exception:
            tables = []

    if tables and not prefer_pdfplumber:
        return tables

    # Selective pdfplumber pass when PyMuPDF finds none or complex borderless grid reconstruction is requested
    try:
        with pdfplumber.open(pdf_path) as pdf_doc:
            if 0 <= page_number - 1 < len(pdf_doc.pages):
                p_page = pdf_doc.pages[page_number - 1]
                for p_tbl in p_page.find_tables():
                    extracted = p_tbl.extract()
                    if not extracted:
                        continue
                    x0, y0, x1, y1 = p_tbl.bbox
                    bbox = BoundingBox(
                        x0=max(0.0, float(x0)),
                        y0=max(0.0, float(y0)),
                        x1=max(0.0, float(x1)),
                        y1=max(0.0, float(y1)),
                        unit="pt",
                        page_width=float(p_page.width),
                        page_height=float(p_page.height),
                    )
                    built = _build_canonical_table(
                        document_id=document_id,
                        tender_pack_id=tender_pack_id,
                        page_number=page_number,
                        raw_rows=[[_clean_cell(c) for c in row] for row in extracted],
                        bbox=bbox,
                        method="pdfplumber",
                    )
                    if built is not None:
                        tables.append(built)
    except Exception:
        pass

    return tables
