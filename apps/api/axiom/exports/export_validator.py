"""Deterministic schema and invariant validators for JSON, Excel, and Report exports."""

from __future__ import annotations

import html
import io
from typing import Any

from openpyxl import load_workbook

from axiom.exports.export_models import (
    EXPORT_SCHEMA_ID,
    EXPORT_SCHEMA_VERSION,
    DatabaseReadyTables,
    ExportValidationResult,
)

REQUIRED_EXCEL_WORKSHEETS = (
    "Executive Summary",
    "Pump Overview",
    "Technical Requirements",
    "Commercial Conditions",
    "Critical Checklist",
    "Engineering Findings",
    "Amendment History",
    "Source Evidence",
    "Clarification Questions",
    "Unresolved Information",
)

_FORMULA_DANGER_PREFIXES = ("=", "+", "-", "@")


def validate_json_export_payload(
    payload: dict[str, Any],
    *,
    model_cls: type[Any] | None = None,
    expected_effective_tech_ids: set[str] | None = None,
) -> ExportValidationResult:
    """Validate structured JSON export against published schema and zero-loss/fact-calc invariants."""
    if model_cls is None:
        from axiom.api.schemas import TenderJsonExportResponse

        model_cls = TenderJsonExportResponse

    errors: list[str] = []
    warnings: list[str] = []
    checks_passed: list[str] = []

    try:
        model_cls.model_validate(payload)
        checks_passed.append("pydantic_published_json_schema")
    except Exception as exc:
        errors.append(f"Schema validation failed: {exc}")

    if payload.get("schema_version") != EXPORT_SCHEMA_VERSION:
        errors.append(
            f"Unexpected schema_version '{payload.get('schema_version')}', expected '{EXPORT_SCHEMA_VERSION}'."
        )
    else:
        checks_passed.append("schema_version_exact")

    # Verify normalized database_ready_tables invariant & non-overwritten source preservation
    tables_raw = payload.get("database_ready_tables") or {}
    try:
        tables = DatabaseReadyTables.model_validate(tables_raw)
        checks_passed.append("database_ready_13_tables")
        for val_row in tables.normalized_values:
            if not val_row.normalization_preserved_source:
                errors.append(f"Value record '{val_row.value_id}' did not preserve original source flag.")
        checks_passed.append("original_values_preserved_alongside_normalization")
    except Exception as exc:
        errors.append(f"Normalized database_ready_tables validation failed: {exc}")

    # Verify extracted facts vs derived calculations vs hypothetical separation
    eff_tech = payload.get("effective_technical_requirements") or []
    for req in eff_tech:
        sk = str(req.get("source_kind") or "extracted_fact")
        if sk in {"engineering_calculation", "hypothetical_simulation"}:
            errors.append(
                f"Contamination: calculated/hypothetical record '{req.get('id')}' leaked into effective_technical_requirements."
            )
        if str(req.get("effective_status") or "") != "effective":
            errors.append(
                f"Non-effective requirement '{req.get('id')}' appeared inside effective_technical_requirements."
            )
    checks_passed.append("fact_vs_calculation_separation")

    if payload.get("hypothetical_scenarios"):
        warnings.append("Hypothetical scenarios present outside extracted facts partition.")

    if expected_effective_tech_ids is not None:
        actual_ids = {str(r.get("id")) for r in eff_tech if r.get("id")}
        if actual_ids != expected_effective_tech_ids:
            errors.append(
                f"Effective technical requirement ID mismatch: missing={expected_effective_tech_ids - actual_ids}, extra={actual_ids - expected_effective_tech_ids}"
            )
        else:
            checks_passed.append("consistent_effective_requirements")

    return ExportValidationResult(
        valid=(len(errors) == 0),
        schema_version=EXPORT_SCHEMA_VERSION,
        schema_id=EXPORT_SCHEMA_ID,
        checks_passed=checks_passed,
        errors=errors,
        warnings=warnings,
    )


def validate_excel_workbook_bytes(xlsx_bytes: bytes) -> ExportValidationResult:
    """Verify all required Sales Engineer tabs exist cleanly with zero unescaped formulas."""
    errors: list[str] = []
    checks_passed: list[str] = []

    wb = load_workbook(io.BytesIO(xlsx_bytes), data_only=False)
    try:
        names = set(wb.sheetnames)
        missing_sheets = [s for s in REQUIRED_EXCEL_WORKSHEETS if s not in names]
        if missing_sheets:
            errors.append(f"Missing required Excel worksheets: {', '.join(missing_sheets)}")
        else:
            checks_passed.append("all_10_required_worksheets_present")

        for sheet_name in REQUIRED_EXCEL_WORKSHEETS:
            if sheet_name not in wb.sheetnames:
                continue
            ws = wb[sheet_name]
            if ws.freeze_panes != "A2":
                errors.append(f"Worksheet '{sheet_name}' missing frozen header pane A2.")
            if not ws.auto_filter or not ws.auto_filter.ref:
                errors.append(f"Worksheet '{sheet_name}' missing Excel AutoFilter configuration.")
            for row in ws.iter_rows(values_only=True):
                for cell_val in row:
                    if isinstance(cell_val, str) and cell_val:
                        stripped = cell_val.lstrip()
                        if stripped.startswith(_FORMULA_DANGER_PREFIXES) and not cell_val.startswith("'"):
                            errors.append(
                                f"Potential unescaped spreadsheet formula detected in '{sheet_name}': {cell_val[:40]}"
                            )
        checks_passed.append("formula_injection_protection_verified")
    finally:
        wb.close()

    return ExportValidationResult(
        valid=(len(errors) == 0),
        schema_version=EXPORT_SCHEMA_VERSION,
        schema_id=EXPORT_SCHEMA_ID,
        checks_passed=checks_passed,
        errors=errors,
    )


def validate_report_outputs(
    *,
    pdf_bytes: bytes,
    html_text: str,
    unresolved_titles: list[str] | None = None,
    clarification_questions: list[str] | None = None,
) -> ExportValidationResult:
    """Confirm printable PDF and HTML reports preserve all required sections and unresolved disclosures."""
    errors: list[str] = []
    checks_passed: list[str] = []

    if not pdf_bytes.startswith(b"%PDF-"):
        errors.append("Generated PDF payload does not start with valid %PDF header.")
    else:
        checks_passed.append("valid_pdf_header")

    required_headings = (
        "Tender Overview",
        "Key Deadlines",
        "Requested Pumps",
        "Effective Requirements",
        "Critical Conditions",
        "Engineering Concerns",
        "Source References",
        "Outstanding Questions",
        "Unresolved Information",
        "Processing Limitations",
    )
    lowered_html = html.unescape(html_text).lower()
    missing_sections = [h for h in required_headings if h.lower() not in lowered_html]
    if missing_sections:
        errors.append(f"HTML report missing required sections: {', '.join(missing_sections)}")
    else:
        checks_passed.append("all_report_sections_present")

    for utitle in unresolved_titles or []:
        if utitle and utitle.lower() not in lowered_html:
            errors.append(f"Unresolved finding omitted from human-readable report: {utitle}")
    for q in clarification_questions or []:
        if q and q[:48].lower() not in lowered_html:
            errors.append(f"Clarification question omitted from human-readable report: {q[:48]}")
    if not any("omitted" in e for e in errors):
        checks_passed.append("unresolved_and_questions_never_omitted")

    return ExportValidationResult(
        valid=(len(errors) == 0),
        schema_version=EXPORT_SCHEMA_VERSION,
        schema_id=EXPORT_SCHEMA_ID,
        checks_passed=checks_passed,
        errors=errors,
    )
