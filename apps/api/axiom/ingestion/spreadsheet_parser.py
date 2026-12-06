"""OpenPyXL multi-sheet spreadsheet parser preserving merged cells, formulas, units, and sheet status."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import openpyxl
from openpyxl.utils import get_column_letter

from axiom.documents.coordinates import CellRangeRef, TextSpanOffset
from axiom.documents.fragments import (
    CanonicalFragment,
    FragmentDisposition,
    FragmentType,
    NeighborReferences,
)
from axiom.documents.models import IngestionWarning, OcrQualityIndicators
from axiom.documents.table_models import (
    CanonicalTable,
    TableCellModel,
    TableHeaderPath,
    TableRowModel,
)
from axiom.security.prompt_guard import scan_untrusted_text_flags

PARSER_VERSION = "axiom-xlsx-v1"

SheetStatus = Literal["active", "superseded", "draft", "informational"]

_UNIT_IN_HEADER_RE = re.compile(r"\(([^()]{1,20})\)|\[([^\[\]]{1,20})\]")
_REV_LABEL_RE = re.compile(r"\b(?:rev(?:ision)?\.?\s*[a-z0-9.\-]+|ver(?:sion)?\.?\s*\d+(?:\.\d+)?)\b", re.I)


@dataclass(slots=True)
class SheetCoverageRecord:
    sheet_index: int
    sheet_name: str
    is_hidden: bool
    sheet_status: SheetStatus
    status_evidence: str
    row_count: int
    col_count: int
    formula_count: int
    unresolved_formula_count: int
    fragment_count: int
    revision_labels: list[str] = field(default_factory=list)


@dataclass(slots=True)
class ParsedSpreadsheetOutput:
    sheet_count: int
    sheet_names: list[str]
    fragments: list[CanonicalFragment]
    tables: list[CanonicalTable]
    sheet_coverage: list[SheetCoverageRecord]
    warnings: list[IngestionWarning]
    sample_text: str


def _detect_sheet_status_from_evidence(
    *,
    sheet_name: str,
    is_hidden: bool,
    top_text: str,
) -> tuple[SheetStatus, str]:
    """Detect sheet lifecycle from internal textual evidence rather than filename assumptions."""
    lowered_top = top_text.lower()
    if re.search(r"\b(superseded|obsolete|replaced by|do not use|void)\b", lowered_top):
        return ("superseded", "Internal sheet header/notes explicitly state superseded or obsolete.")
    if re.search(r"\b(draft|preliminary|for review only|tentative)\b", lowered_top):
        return ("draft", "Internal sheet content indicates draft/preliminary status.")
    if re.search(r"\b(reference only|for information only|abbreviations|legend|instructions)\b", lowered_top):
        return ("informational", "Internal sheet content is informational/reference.")
    if is_hidden:
        return ("informational", f"Worksheet '{sheet_name}' is marked hidden inside workbook.")
    return ("active", "No supersession or draft markers found in worksheet content.")


def _infer_unit_hint(header_text: str, number_format: str | None) -> str | None:
    match = _UNIT_IN_HEADER_RE.search(header_text)
    if match:
        return (match.group(1) or match.group(2) or "").strip()
    if number_format:
        if "%" in number_format:
            return "%"
        for cur in ("USD", "EUR", "INR", "GBP", "$", "€"):
            if cur in number_format:
                return cur
    return None


def _build_merged_lookup(ws) -> tuple[dict[tuple[int, int], Any], dict[tuple[int, int], str]]:
    """Map every cell inside merged ranges back to its anchor value and A1 origin."""
    merged_values: dict[tuple[int, int], Any] = {}
    merged_origins: dict[tuple[int, int], str] = {}
    for merged_range in ws.merged_cells.ranges:
        origin_coord = f"{get_column_letter(merged_range.min_col)}{merged_range.min_row}"
        top_left_val = ws.cell(row=merged_range.min_row, column=merged_range.min_col).value
        for r in range(merged_range.min_row, merged_range.max_row + 1):
            for c in range(merged_range.min_col, merged_range.max_col + 1):
                merged_values[(r, c)] = top_left_val
                merged_origins[(r, c)] = origin_coord
    return merged_values, merged_origins


def _detect_header_row_bounds(grid_texts: list[list[str]]) -> tuple[int, int]:
    """Identify header row span (0-indexed into grid_texts) supporting multi-row headers."""
    for idx, row in enumerate(grid_texts[:25]):
        non_empty = [c.strip() for c in row if c.strip()]
        # Merged banner titles replicate one string across all columns; require >=2 distinct header cells.
        distinct = {c.lower() for c in non_empty}
        if len(non_empty) >= 2 and len(distinct) >= 2:
            first_low = non_empty[0].lower()
            if first_low.startswith(("note", "remark", "sd/-")):
                continue
            # Check if next row looks like a continuation sub-header (units/subcolumns)
            if idx + 1 < len(grid_texts):
                next_non_empty = [c.strip() for c in grid_texts[idx + 1] if c.strip()]
                next_distinct = {c.lower() for c in next_non_empty}
                numeric_like = sum(
                    1 for c in next_non_empty if re.fullmatch(r"[-+]?\d+(?:[.,]\d+)?%?", c)
                )
                if next_non_empty and len(next_distinct) >= 2 and numeric_like == 0 and len(next_non_empty) >= 2:
                    return (idx, idx + 1)
            return (idx, idx)
    return (0, 0)


def parse_spreadsheet_document(
    *,
    xlsx_path: Path,
    document_id: str,
    tender_pack_id: str,
    workspace_id: str,
    max_cells_per_sheet: int = 250_000,
) -> ParsedSpreadsheetOutput:
    """Parse all worksheets in an XLSX workbook safely without macro execution."""
    warnings: list[IngestionWarning] = []
    fragments: list[CanonicalFragment] = []
    tables: list[CanonicalTable] = []
    coverage: list[SheetCoverageRecord] = []
    sample_chunks: list[str] = []

    # OpenPyXL does not execute macros when keep_vba=False
    wb_formulas = openpyxl.load_workbook(
        str(xlsx_path), data_only=False, keep_vba=False, read_only=False
    )
    wb_values = openpyxl.load_workbook(
        str(xlsx_path), data_only=True, keep_vba=False, read_only=False
    )

    try:
        sheet_names = list(wb_formulas.sheetnames)
        for sheet_idx, sheet_name in enumerate(sheet_names, start=1):
            ws_f = wb_formulas[sheet_name]
            ws_v = wb_values[sheet_name]
            is_hidden = ws_f.sheet_state != "visible"

            max_row = ws_f.max_row or 0
            max_col = ws_f.max_column or 0
            if max_row == 0 or max_col == 0:
                coverage.append(
                    SheetCoverageRecord(
                        sheet_index=sheet_idx,
                        sheet_name=sheet_name,
                        is_hidden=is_hidden,
                        sheet_status="informational" if is_hidden else "active",
                        status_evidence="Empty worksheet.",
                        row_count=0,
                        col_count=0,
                        formula_count=0,
                        unresolved_formula_count=0,
                        fragment_count=0,
                    )
                )
                continue

            if max_row * max_col > max_cells_per_sheet:
                warnings.append(
                    IngestionWarning(
                        code="xlsx_sheet_cell_cap",
                        severity="warning",
                        message=(
                            f"Worksheet '{sheet_name}' ({max_row}x{max_col}) exceeds max cell cap "
                            f"{max_cells_per_sheet}; bounding scan rows."
                        ),
                    )
                )
                max_row = max(1, max_cells_per_sheet // max(1, max_col))

            merged_f, merged_origins = _build_merged_lookup(ws_f)
            merged_v, _ = _build_merged_lookup(ws_v)

            grid_texts: list[list[str]] = []
            notes_rows: list[tuple[int, str, str]] = []
            formula_count = 0
            unresolved_formula_count = 0
            revision_labels: list[str] = []

            raw_cell_meta: list[list[dict[str, Any]]] = []
            for r in range(1, max_row + 1):
                row_strs: list[str] = []
                row_meta: list[dict[str, Any]] = []
                for c in range(1, max_col + 1):
                    cell_f = ws_f.cell(row=r, column=c)
                    cell_v = ws_v.cell(row=r, column=c)
                    val_f = cell_f.value if cell_f.value is not None else merged_f.get((r, c))
                    val_v = cell_v.value if cell_v.value is not None else merged_v.get((r, c))

                    formula_str: str | None = None
                    eval_str: str | None = None
                    is_unresolved = False

                    if isinstance(val_f, str) and val_f.startswith("="):
                        formula_count += 1
                        formula_str = val_f
                        if val_v is None:
                            is_unresolved = True
                            unresolved_formula_count += 1
                            display = f"<UNRESOLVED_FORMULA: {val_f}>"
                        else:
                            eval_str = str(val_v)
                            display = eval_str
                    elif val_v is not None:
                        display = str(val_v)
                        eval_str = display
                    elif val_f is not None:
                        display = str(val_f)
                    else:
                        display = ""

                    display_clean = " ".join(display.split())
                    row_strs.append(display_clean)

                    if cell_f.comment and cell_f.comment.text:
                        notes_rows.append(
                            (r, f"{get_column_letter(c)}{r}", cell_f.comment.text.strip())
                        )
                    for m in _REV_LABEL_RE.findall(display_clean):
                        if m not in revision_labels:
                            revision_labels.append(m)

                    row_meta.append(
                        {
                            "row": r,
                            "col": c,
                            "a1": f"{get_column_letter(c)}{r}",
                            "display": display_clean,
                            "formula": formula_str,
                            "evaluated": eval_str,
                            "unresolved_formula": is_unresolved,
                            "number_format": cell_f.number_format,
                            "merged_origin": merged_origins.get((r, c)),
                        }
                    )
                grid_texts.append(row_strs)
                raw_cell_meta.append(row_meta)

            top_sample = "\n".join(
                " | ".join(c for c in row if c) for row in grid_texts[:12] if any(row)
            )
            bottom_sample = "\n".join(
                " | ".join(c for c in row if c) for row in grid_texts[-5:] if any(row)
            )
            sheet_status, status_evidence = _detect_sheet_status_from_evidence(
                sheet_name=sheet_name,
                is_hidden=is_hidden,
                top_text=f"{top_sample}\n{bottom_sample}",
            )
            if top_sample and len(sample_chunks) < 8:
                sample_chunks.append(f"[{sheet_name}]\n{top_sample[:1200]}")

            if unresolved_formula_count > 0:
                warnings.append(
                    IngestionWarning(
                        code="xlsx_unresolved_formula_cached_values",
                        severity="warning",
                        message=(
                            f"Worksheet '{sheet_name}' has {unresolved_formula_count} formula(s) "
                            "with no cached evaluated value; marked unresolved rather than guessed."
                        ),
                    )
                )

            hdr_start, hdr_end = _detect_header_row_bounds(grid_texts)
            headers: list[TableHeaderPath] = []
            for c_idx in range(max_col):
                levels: list[str] = []
                for h_r in range(hdr_start, hdr_end + 1):
                    val = grid_texts[h_r][c_idx]
                    if val and (not levels or levels[-1] != val):
                        levels.append(val)
                if not levels:
                    levels = [f"Col_{get_column_letter(c_idx + 1)}"]
                unit_hint = _infer_unit_hint(
                    " ".join(levels),
                    raw_cell_meta[min(hdr_end + 1, max_row - 1)][c_idx]["number_format"]
                    if max_row > hdr_end + 1
                    else None,
                )
                headers.append(
                    TableHeaderPath(col_index=c_idx, header_levels=levels, unit_hint=unit_hint)
                )

            table_rows: list[TableRowModel] = []
            sheet_frags: list[CanonicalFragment] = []
            running_offset = 0
            reading_seq = 0

            # Capture preamble/title/footnote lines before header row as fragments too
            for r_idx in range(0, hdr_start):
                non_empty = [c for c in grid_texts[r_idx] if c]
                if not non_empty:
                    continue
                line_text = " | ".join(non_empty)
                a1_range = f"{sheet_name}!A{r_idx + 1}:{get_column_letter(max_col)}{r_idx + 1}"
                frag = CanonicalFragment(
                    fragment_id=str(uuid.uuid4()),
                    document_id=document_id,
                    tender_pack_id=tender_pack_id,
                    workspace_id=workspace_id,
                    page_number=sheet_idx,
                    sheet_name=sheet_name,
                    cell_range=CellRangeRef(
                        sheet_name=sheet_name,
                        start_row=r_idx + 1,
                        start_col=1,
                        end_row=r_idx + 1,
                        end_col=max_col,
                        a1_notation=a1_range,
                    ),
                    text_offsets=TextSpanOffset(
                        char_start=running_offset, char_end=running_offset + len(line_text)
                    ),
                    original_text=line_text,
                    normalized_text=" ".join(line_text.lower().split()),
                    reading_order=reading_seq,
                    heading_hierarchy=[sheet_name],
                    ocr_quality=OcrQualityIndicators(ocr_used=False, engine_name="openpyxl"),
                    parser_version=PARSER_VERSION,
                    disposition_status=(
                        FragmentDisposition.SUPERSEDED
                        if sheet_status == "superseded"
                        else FragmentDisposition.UNRESOLVED
                    ),
                    fragment_type=FragmentType.HEADING if r_idx == 0 else FragmentType.PARAGRAPH,
                    security_flags=scan_untrusted_text_flags(line_text),
                )
                running_offset += len(line_text) + 1
                reading_seq += 1
                sheet_frags.append(frag)

            for r_idx in range(hdr_end + 1, max_row):
                row_vals = grid_texts[r_idx]
                if not any(row_vals):
                    continue
                row_meta = raw_cell_meta[r_idx]
                cells: list[TableCellModel] = []
                row_parts: list[str] = []
                for c_idx in range(max_col):
                    meta = row_meta[c_idx]
                    hdr_label = " / ".join(headers[c_idx].header_levels)
                    if headers[c_idx].unit_hint and headers[c_idx].unit_hint not in hdr_label:
                        hdr_label = f"{hdr_label} ({headers[c_idx].unit_hint})"
                    cells.append(
                        TableCellModel(
                            row_index=r_idx,
                            col_index=c_idx,
                            cell_ref=meta["a1"],
                            raw_text=meta["display"],
                            evaluated_value=meta["evaluated"],
                            formula_text=meta["formula"],
                            header_path=headers[c_idx].header_levels,
                        )
                    )
                    if meta["display"]:
                        suffix = f" [fmt:{meta['number_format']}]" if meta["number_format"] not in (None, "General", "@") else ""
                        row_parts.append(f"{hdr_label}: {meta['display']}{suffix}")

                row_text = " | ".join(row_parts)
                a1_range = f"{sheet_name}!A{r_idx + 1}:{get_column_letter(max_col)}{r_idx + 1}"
                is_note_row = row_text.lower().startswith(("note", "*"))
                frag_id = str(uuid.uuid4())
                frag = CanonicalFragment(
                    fragment_id=frag_id,
                    document_id=document_id,
                    tender_pack_id=tender_pack_id,
                    workspace_id=workspace_id,
                    page_number=sheet_idx,
                    sheet_name=sheet_name,
                    cell_range=CellRangeRef(
                        sheet_name=sheet_name,
                        start_row=r_idx + 1,
                        start_col=1,
                        end_row=r_idx + 1,
                        end_col=max_col,
                        a1_notation=a1_range,
                    ),
                    text_offsets=TextSpanOffset(
                        char_start=running_offset, char_end=running_offset + len(row_text)
                    ),
                    original_text=row_text,
                    normalized_text=" ".join(row_text.lower().split()),
                    reading_order=reading_seq,
                    heading_hierarchy=[sheet_name, f"status:{sheet_status}"],
                    associated_table_headers=[" / ".join(h.header_levels) for h in headers],
                    ocr_quality=OcrQualityIndicators(ocr_used=False, engine_name="openpyxl"),
                    parser_version=PARSER_VERSION,
                    disposition_status=(
                        FragmentDisposition.SUPERSEDED
                        if sheet_status == "superseded"
                        else FragmentDisposition.UNRESOLVED
                    ),
                    fragment_type=FragmentType.FOOTNOTE if is_note_row else FragmentType.TABLE_ROW,
                    security_flags=scan_untrusted_text_flags(row_text),
                )
                running_offset += len(row_text) + 1
                reading_seq += 1
                sheet_frags.append(frag)
                table_rows.append(
                    TableRowModel(
                        row_index=r_idx,
                        row_label=row_vals[0] or f"Row {r_idx + 1}",
                        cells=cells,
                        fragment_id=frag_id,
                    )
                )

            # Cell comments / notes preserved as footnote fragments
            for note_row, cell_addr, comment_text in notes_rows:
                note_line = f"Cell Note ({sheet_name}!{cell_addr}): {comment_text}"
                sheet_frags.append(
                    CanonicalFragment(
                        fragment_id=str(uuid.uuid4()),
                        document_id=document_id,
                        tender_pack_id=tender_pack_id,
                        workspace_id=workspace_id,
                        page_number=sheet_idx,
                        sheet_name=sheet_name,
                        cell_range=CellRangeRef(
                            sheet_name=sheet_name,
                            start_row=note_row,
                            start_col=1,
                            end_row=note_row,
                            end_col=1,
                            a1_notation=f"{sheet_name}!{cell_addr}:{cell_addr}",
                        ),
                        text_offsets=TextSpanOffset(
                            char_start=running_offset, char_end=running_offset + len(note_line)
                        ),
                        original_text=note_line,
                        normalized_text=" ".join(note_line.lower().split()),
                        reading_order=reading_seq,
                        heading_hierarchy=[sheet_name, "cell_notes"],
                        ocr_quality=OcrQualityIndicators(ocr_used=False, engine_name="openpyxl"),
                        parser_version=PARSER_VERSION,
                        disposition_status=FragmentDisposition.UNRESOLVED,
                        fragment_type=FragmentType.FOOTNOTE,
                        security_flags=scan_untrusted_text_flags(note_line),
                    )
                )
                running_offset += len(note_line) + 1
                reading_seq += 1

            for i, frag in enumerate(sheet_frags):
                prev_id = sheet_frags[i - 1].fragment_id if i > 0 else None
                next_id = sheet_frags[i + 1].fragment_id if i + 1 < len(sheet_frags) else None
                object.__setattr__(
                    frag,
                    "neighbor_refs",
                    NeighborReferences(prev_fragment_id=prev_id, next_fragment_id=next_id),
                )
            fragments.extend(sheet_frags)

            tables.append(
                CanonicalTable(
                    table_id=str(uuid.uuid4()),
                    document_id=document_id,
                    tender_pack_id=tender_pack_id,
                    page_number=sheet_idx,
                    sheet_name=sheet_name,
                    caption=f"{sheet_name} ({sheet_status})",
                    headers=headers,
                    rows=table_rows,
                    cell_range=CellRangeRef(
                        sheet_name=sheet_name,
                        start_row=1,
                        start_col=1,
                        end_row=max_row,
                        end_col=max_col,
                        a1_notation=f"{sheet_name}!A1:{get_column_letter(max_col)}{max_row}",
                    ),
                    extraction_method="openpyxl",
                    parser_version=PARSER_VERSION,
                )
            )

            coverage.append(
                SheetCoverageRecord(
                    sheet_index=sheet_idx,
                    sheet_name=sheet_name,
                    is_hidden=is_hidden,
                    sheet_status=sheet_status,
                    status_evidence=status_evidence,
                    row_count=max_row,
                    col_count=max_col,
                    formula_count=formula_count,
                    unresolved_formula_count=unresolved_formula_count,
                    fragment_count=len(sheet_frags),
                    revision_labels=revision_labels,
                )
            )
    finally:
        wb_formulas.close()
        wb_values.close()

    return ParsedSpreadsheetOutput(
        sheet_count=len(coverage),
        sheet_names=[c.sheet_name for c in coverage],
        fragments=fragments,
        tables=tables,
        sheet_coverage=coverage,
        warnings=warnings,
        sample_text="\n".join(sample_chunks),
    )
