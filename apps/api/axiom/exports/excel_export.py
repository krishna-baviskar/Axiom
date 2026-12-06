"""Styled, filterable, formula-injection-proof OpenPyXL multi-sheet workbook exporter."""

from __future__ import annotations

import io
from datetime import datetime, timezone
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from axiom.exports.report_export import commercial_display, deadline_display, report_deadlines

_HEADER_FILL = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
_ZEBRA_FILL = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
_CRIT_FILL = PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid")
_WARN_FILL = PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid")
_OK_FILL = PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid")

_HEADER_FONT = Font(name="Calibri", size=11, bold=True, color="F8FAFC")
_BODY_FONT = Font(name="Calibri", size=10, color="0F172A")
_BOLD_FONT = Font(name="Calibri", size=10, bold=True, color="0F172A")
_THIN_BORDER = Border(
    left=Side(style="thin", color="CBD5E1"),
    right=Side(style="thin", color="CBD5E1"),
    top=Side(style="thin", color="CBD5E1"),
    bottom=Side(style="thin", color="CBD5E1"),
)


def safe_excel_cell(value: Any) -> Any:
    """Escape spreadsheet formula prefixes (`=`, `+`, `-`, `@`, `\\t`, `\\r`, even after leading spaces)."""
    if value is None:
        return ""
    if isinstance(value, (int, float, bool)):
        return value
    text = str(value)
    stripped = text.lstrip(" \t\r\n")
    if (text and text[0] in ("=", "+", "-", "@", "\t", "\r")) or (
        stripped and stripped[0] in ("=", "+", "-", "@")
    ):
        return f"'{text}"
    return text


def _style_headers(ws, headers: list[str]) -> None:
    ws.append(headers)
    ws.freeze_panes = "A2"
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        cell.border = _THIN_BORDER
    ws.row_dimensions[1].height = 24


def _append_row(ws, values: list[Any], *, highlight_token: str | None = None) -> None:
    safe_vals = [safe_excel_cell(v) for v in values]
    ws.append(safe_vals)
    row_idx = ws.max_row
    tok = (highlight_token or "").lower()
    row_fill: PatternFill | None = None
    if any(k in tok for k in ("critical", "dealbreaker", "unsatisfied", "definite", "failed", "unreadable")):
        row_fill = _CRIT_FILL
    elif any(k in tok for k in ("high", "warning", "unknown", "open", "unresolved", "not_stated", "partial")):
        row_fill = _WARN_FILL
    elif any(k in tok for k in ("satisfied", "healthy", "resolved", "effective", "complete", "reconciled")):
        row_fill = _OK_FILL
    elif row_idx % 2 == 1:
        row_fill = _ZEBRA_FILL

    for col_idx in range(1, len(safe_vals) + 1):
        cell = ws.cell(row=row_idx, column=col_idx)
        cell.font = _BOLD_FONT if col_idx == 1 else _BODY_FONT
        if row_fill is not None:
            cell.fill = row_fill
        cell.alignment = Alignment(vertical="top", wrap_text=True)
        cell.border = _THIN_BORDER


def _finalize_sheet(ws, *, min_width: int = 13, max_width: int = 56) -> None:
    if ws.max_column >= 1 and ws.max_row >= 1:
        last_col = get_column_letter(ws.max_column)
        ws.auto_filter.ref = f"A1:{last_col}{ws.max_row}"
    for col in ws.columns:
        max_len = 0
        col_letter = get_column_letter(col[0].column)
        for cell in col:
            raw = str(cell.value or "")
            line0 = raw.splitlines()[0] if raw else ""
            max_len = max(max_len, len(line0))
        ws.column_dimensions[col_letter].width = max(min_width, min(max_width, max_len + 4))


def build_tender_excel_bytes(
    *,
    export_payload: dict[str, Any],
    compliance_payload: dict[str, Any] | None = None,
    engineering_payload: dict[str, Any] | None = None,
    zero_loss_payload: dict[str, Any] | None = None,
    revisions: list[dict[str, Any]] | None = None,
) -> bytes:
    """Compile the 10 required Sales Engineer worksheets (+ Zero-Loss Ledger) safely in OpenPyXL."""
    wb = Workbook()

    pack = export_payload.get("tender_pack") or export_payload.get("tender_metadata") or {}
    docs = export_payload.get("documents") or export_payload.get("document_manifest") or []
    pumps = export_payload.get("pumps") or []
    tech_reqs = export_payload.get("effective_technical_requirements") or export_payload.get("technical_requirements") or []
    comm_reqs = export_payload.get("commercial_conditions") or []
    findings = export_payload.get("engineering_findings") or export_payload.get("findings") or []
    reviews = export_payload.get("human_reviews") or export_payload.get("human_review_decisions") or []
    evidence_rows = export_payload.get("source_evidence") or []
    missing_info = export_payload.get("missing_information") or []
    unresolved_refs = export_payload.get("unresolved_references") or []

    comp = compliance_payload or {}
    eng = engineering_payload or {}
    zl = zero_loss_payload or export_payload.get("coverage_audit") or {}
    cov = zl.get("coverage") or {}
    revs_list = revisions if revisions is not None else ((export_payload.get("amendment_history") or {}).get("revisions") or [])
    clrs = export_payload.get("clarification_questions") or comp.get("clarifications") or []

    # 1. Executive Summary
    ws_exec = wb.active
    ws_exec.title = "Executive Summary"
    _style_headers(ws_exec, ["Section / Metric", "Value", "Provenance & Engineering Caveat"])
    exec_rows = [
        ("Schema Version", export_payload.get("schema_version", "axiom-export-v2"), "Versioned structured export"),
        ("Tender Title", pack.get("title", ""), "Tender pack record"),
        ("Tender Reference", pack.get("tender_reference") or "Not stated", "Tender pack record"),
        ("Client / Authority", pack.get("client_name") or "Not stated", "Tender pack record"),
        ("Currency", pack.get("currency", "USD"), "Tender pack record"),
        ("Processing Profile", pack.get("processing_profile", "balanced"), "HyperCore adaptive profile"),
        ("Lifecycle Status", pack.get("status", "draft"), "Pipeline state"),
        ("Exported At (UTC)", datetime.now(timezone.utc).isoformat(), "Deterministic DB compilation"),
        ("Uploaded Documents", len(docs), "Verified content-addressed documents"),
        (
            "Requested New Equipment Pumps",
            sum(1 for p in pumps if p.get("lifecycle_class") == "new_equipment"),
            f"{len(pumps)} total entities detected (existing, dismantled & spares isolated)",
        ),
        ("Total Requested Units (New Equipment)", sum(int(p.get("quantity_requested") or 0) for p in pumps if p.get("lifecycle_class") == "new_equipment"), "Excludes installation-context and obsolete mentions"),
        ("Effective Technical Requirements", len(tech_reqs), "Preserves original wording + normalized Pint units"),
        ("Commercial & Eligibility Clauses", len(comm_reqs), "AND/OR/NOT structure preserved without flattening"),
        ("Overall Eligibility Status", comp.get("overall_eligibility_status", "not_evaluated"), comp.get("disclaimer", "Three-valued logic without guessing")),
        ("Engineering Contradictions / Concerns", f"{eng.get('definite_contradictions_count', 0)} definite / {eng.get('engineering_concerns_count', 0)} concerns", "OEM pump curve & BEP required for final sizing"),
        ("Open Pre-Bid Clarifications", sum(1 for c in clrs if c.get("status") == "open"), "Exported locally for Sales Engineer review"),
        ("Missing / Unresolved Items Count", len(missing_info) + len(unresolved_refs), "Explicitly retained without fabricating defaults"),
        ("Fragment Accounting Coverage", f"{round(float(cov.get('fragment_accounting_coverage', 0.0)) * 100, 1)}%", cov.get("disclaimer", "Source accounting ratio only")),
        ("Human Review Overrides Logged", len(reviews), "Immutable audit decisions"),
    ]
    for sec, val, note in exec_rows:
        _append_row(ws_exec, [sec, val, note])
    _finalize_sheet(ws_exec)

    # 2. Pump Overview
    ws_pumps = wb.create_sheet("Pump Overview")
    _style_headers(
        ws_pumps,
        [
            "Pump Tag",
            "Service / Application",
            "Pump Type / Family",
            "Lifecycle Class",
            "Supply Qty",
            "Qty Raw Wording",
            "Completeness",
            "Aliases",
            "Lifecycle Rationale",
        ],
    )
    for p in pumps:
        _append_row(
            ws_pumps,
            [
                p.get("primary_tag", ""),
                p.get("service_name") or "Not stated",
                p.get("pump_type") or "Not stated",
                p.get("lifecycle_class", ""),
                p.get("quantity_requested") if p.get("quantity_requested") is not None else "Not stated",
                p.get("quantity_raw") or "",
                p.get("completeness_status", ""),
                ", ".join(p.get("aliases_json") or []),
                p.get("lifecycle_rationale") or "",
            ],
            highlight_token=p.get("completeness_status"),
        )
    _finalize_sheet(ws_pumps)

    # 3. Technical Requirements
    pump_tag_by_id = {p.get("id"): p.get("primary_tag", "") for p in pumps}
    ws_tech = wb.create_sheet("Technical Requirements")
    _style_headers(
        ws_tech,
        [
            "Pump Tag",
            "Domain",
            "Parameter",
            "Original Value",
            "Original Unit",
            "Normalized Value",
            "Normalized Unit",
            "Comparator",
            "Modality",
            "Status",
            "Rev #",
            "Original Wording",
        ],
    )
    for r in tech_reqs:
        _append_row(
            ws_tech,
            [
                pump_tag_by_id.get(r.get("entity_id"), "Tender-wide"),
                r.get("domain", ""),
                r.get("parameter_label") or r.get("parameter_key", ""),
                r.get("original_value", ""),
                r.get("original_unit") or "",
                r.get("normalized_value_decimal") or "",
                r.get("normalized_unit") or "",
                r.get("comparator", ""),
                r.get("modality", ""),
                r.get("effective_status", ""),
                r.get("current_revision_num", 1),
                r.get("original_wording", ""),
            ],
            highlight_token=r.get("effective_status"),
        )
    _finalize_sheet(ws_tech)

    # 4. Commercial Conditions
    ws_comm = wb.create_sheet("Commercial Conditions")
    _style_headers(
        ws_comm,
        [
            "Domain",
            "Category",
            "Criticality",
            "Parameter",
            "Original Value",
            "Modality",
            "Effective Status",
            "AST Logic Summary",
            "Original Obligation Wording",
        ],
    )
    for c in comm_reqs:
        lg = c.get("logic_group_json") or {}
        crit = str(lg.get("criticality") or "standard")
        _append_row(
            ws_comm,
            [
                c.get("domain", ""),
                lg.get("category") or c.get("parameter_key", ""),
                crit,
                c.get("parameter_label") or c.get("parameter_key", ""),
                c.get("original_value", ""),
                c.get("modality", ""),
                c.get("effective_status", ""),
                str(lg.get("executable_ast") or lg),
                c.get("original_wording", ""),
            ],
            highlight_token=crit,
        )
    _finalize_sheet(ws_comm)

    # 5. Critical Checklist
    ws_check = wb.create_sheet("Critical Checklist")
    _style_headers(
        ws_check,
        ["Item Type", "Title / Criterion", "Severity / Criticality", "Evaluation Status", "Detail / Deadline / Missing Input"],
    )
    for title, value in map(deadline_display, report_deadlines(comp)):
        _append_row(
            ws_check,
            [
                "Deadline",
                title,
                "high",
                "tracked",
                value,
            ],
            highlight_token="high",
        )
    for item in commercial_display(export_payload, comp):
        _append_row(
            ws_check, ["Commercial condition", item.title, "", item.evaluation_status, item.obligation],
            highlight_token=item.evaluation_status,
        )
    for doc_chk in (comp.get("checklist") or {}).get("items") or []:
        st = str(doc_chk.get("status") or "unknown")
        _append_row(
            ws_check,
            [
                "Document Checklist",
                doc_chk.get("document_name") or doc_chk.get("label") or "",
                doc_chk.get("severity") or "standard",
                st,
                doc_chk.get("reason") or "",
            ],
            highlight_token=st,
        )
    _finalize_sheet(ws_check)

    # 6. Engineering Findings
    ws_eng = wb.create_sheet("Engineering Findings")
    _style_headers(
        ws_eng,
        [
            "Severity",
            "Finding Type",
            "Origin Kind",
            "Title",
            "Description",
            "Equation / Rule",
            "Minimal Conflict Core",
            "Resolution Status",
        ],
    )
    for f in findings:
        res_json = f.get("results_json") or {}
        _append_row(
            ws_eng,
            [
                f.get("severity", ""),
                f.get("finding_type", ""),
                f.get("source_kind", "engineering_calculation"),
                f.get("title", ""),
                f.get("description", ""),
                res_json.get("equation") or res_json.get("rule_id") or "",
                ", ".join(f.get("minimal_unsat_core_json") or []),
                f.get("resolution_status", ""),
            ],
            highlight_token=f.get("severity"),
        )
    _finalize_sheet(ws_eng)

    # 7. Amendment History
    ws_rev = wb.create_sheet("Amendment History")
    _style_headers(
        ws_rev,
        [
            "Record Type",
            "Parameter / Target",
            "Revision # / Decision",
            "Change Type",
            "Previous Value",
            "New Value / Rationale",
            "Source Document / Reviewer",
            "Effective Date / Timestamp",
        ],
    )
    for rev in revs_list:
        _append_row(
            ws_rev,
            [
                "amendment_delta",
                rev.get("parameter_key") or rev.get("parameter_or_category") or rev.get("requirement_id", ""),
                f"Rev #{rev.get('revision_num', 1)}",
                rev.get("change_type", ""),
                rev.get("previous_value") or "",
                rev.get("new_value") or rev.get("rationale", ""),
                rev.get("source_document_name") or rev.get("supporting_document_name") or "",
                rev.get("effective_date_str") or str(rev.get("created_at") or ""),
            ],
        )
    for review in reviews:
        _append_row(
            ws_rev,
            [
                f"human_review:{review.get('target_type', '')}",
                review.get("target_id", ""),
                review.get("decision", ""),
                "manual_override",
                "",
                review.get("rationale", ""),
                str(review.get("override_payload_json") or {}),
                str(review.get("created_at") or ""),
            ],
        )
    _finalize_sheet(ws_rev)

    # 8. Source Evidence
    ws_ev = wb.create_sheet("Source Evidence")
    _style_headers(
        ws_ev,
        [
            "Document",
            "Page / Sheet",
            "Clause / Cell",
            "Authority Rank",
            "Link Role",
            "Requirement ID",
            "Fragment ID",
            "Verbatim Quoted Excerpt",
        ],
    )
    for ev in evidence_rows:
        loc_page = ev.get("sheet_name") or (f"Page {ev.get('page_number')}" if ev.get("page_number") else "")
        loc_clause = ev.get("clause_ref") or ev.get("cell_range") or ""
        _append_row(
            ws_ev,
            [
                ev.get("document_filename") or ev.get("document_id", ""),
                loc_page,
                loc_clause,
                ev.get("authority_rank", ""),
                ev.get("link_role", ""),
                ev.get("requirement_id", ""),
                ev.get("fragment_id", ""),
                ev.get("quoted_excerpt", ""),
            ],
        )
    _finalize_sheet(ws_ev)

    # 9. Clarification Questions
    ws_clr = wb.create_sheet("Clarification Questions")
    _style_headers(
        ws_clr,
        [
            "Clarification ID",
            "Severity",
            "Category",
            "Source Document",
            "Clause",
            "Title",
            "Question",
            "Status",
            "Resolution Notes",
        ],
    )
    for clr in clrs:
        st = str(clr.get("status") or "open")
        _append_row(
            ws_clr,
            [
                clr.get("clarification_id", ""),
                clr.get("severity", ""),
                clr.get("category", ""),
                clr.get("source_document_name", ""),
                clr.get("clause_ref", ""),
                clr.get("title", ""),
                clr.get("question_text", ""),
                st,
                clr.get("resolution_notes") or "",
            ],
            highlight_token=st,
        )
    _finalize_sheet(ws_clr)

    # 10. Unresolved Information
    ws_unres = wb.create_sheet("Unresolved Information")
    _style_headers(
        ws_unres,
        ["Category", "Scope / Location", "Field / Kind", "Status", "Detail (Never Guessed)"],
    )
    for mi in missing_info:
        _append_row(
            ws_unres,
            [
                f"Missing ({mi.get('scope_type', '')})",
                mi.get("scope_label", ""),
                mi.get("field_name", ""),
                mi.get("status", "not_stated"),
                mi.get("reason", ""),
            ],
            highlight_token="not_stated",
        )
    for ur in unresolved_refs:
        loc = f"{ur.get('document_filename') or ''} p.{ur.get('page_number') or '-'} {ur.get('clause_ref') or ''}".strip()
        _append_row(
            ws_unres,
            [
                "Unresolved Reference / Fragment",
                loc or ur.get("item_kind", ""),
                ur.get("item_kind", ""),
                ur.get("status", "unresolved"),
                ur.get("description", ""),
            ],
            highlight_token="unresolved",
        )
    _finalize_sheet(ws_unres)

    # 11. Zero-Loss Ledger (retains conservation audit visibility)
    ws_zl = wb.create_sheet("Zero-Loss Ledger")
    _style_headers(
        ws_zl,
        ["Entry Type", "Disposition", "Debit Account", "Credit Account", "Amount", "Status", "Fragment ID", "Requirement ID", "Notes"],
    )
    for entry in export_payload.get("ledger_entries") or []:
        _append_row(
            ws_zl,
            [
                entry.get("entry_type", ""),
                entry.get("disposition", ""),
                entry.get("debit_account", ""),
                entry.get("credit_account", ""),
                entry.get("amount_units", 0),
                entry.get("status", ""),
                entry.get("fragment_id") or "",
                entry.get("requirement_id") or "",
                entry.get("notes") or "",
            ],
            highlight_token=entry.get("status"),
        )
    _finalize_sheet(ws_zl)

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
