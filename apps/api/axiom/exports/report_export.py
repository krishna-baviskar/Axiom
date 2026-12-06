"""Printable human-readable Sales Engineer PDF and HTML tender reports."""

from __future__ import annotations

import html
import io
from datetime import datetime, timezone
from collections.abc import Iterator
from typing import Any
from xml.sax.saxutils import escape

from pydantic import BaseModel
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def _p(text: Any, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(str(text if text is not None else "")), style)


def _h(value: Any) -> str:
    return html.escape("" if value is None else str(value))


def report_deadlines(compliance: dict[str, Any]) -> list[dict[str, Any]]:
    timeline = compliance.get("deadlines") or {}
    return timeline.get("items") or timeline.get("events") or []


def deadline_display(item: dict[str, Any]) -> tuple[str, str]:
    return (
        item.get("title") or item.get("label") or "Deadline",
        item.get("raw_value") or item.get("raw_text") or item.get("parsed_date") or item.get("date_str") or "See clause",
    )


def source_label(evidence: dict[str, Any]) -> str:
    locations = [
        evidence.get("document_filename"),
        f"p. {evidence['page_number']}" if evidence.get("page_number") else None,
        evidence.get("sheet_name"),
        evidence.get("cell_range"),
        evidence.get("clause_ref"),
    ]
    return ", ".join(dict.fromkeys(part for part in locations if part)) or "Source location unresolved"


class CommercialConditionView(BaseModel):
    condition_id: str | None
    title: str
    obligation: str
    evaluation_status: str


def commercial_display(
    payload: dict[str, Any], compliance: dict[str, Any]
) -> Iterator[CommercialConditionView]:
    evaluations = {item["condition_id"]: item for item in compliance.get("eligibility_items") or []}
    for clause in payload.get("commercial_conditions") or []:
        if clause.get("effective_status", "effective") != "effective":
            continue
        item = evaluations.get(clause.get("id"), {})
        evaluation = item.get("evaluation") or {}
        yield CommercialConditionView(
            condition_id=clause.get("id"),
            title=clause.get("parameter_label") or "Commercial condition",
            obligation=clause.get("original_wording") or evaluation.get("original_obligation")
            or clause.get("original_value") or "Source wording unresolved",
            evaluation_status=evaluation.get("truth_value") or item.get("status") or "not evaluated",
        )


def build_tender_pdf_bytes(
    *,
    export_payload: dict[str, Any],
    compliance_payload: dict[str, Any] | None = None,
    engineering_payload: dict[str, Any] | None = None,
    zero_loss_payload: dict[str, Any] | None = None,
    executive_summary: bool = False,
) -> bytes:
    """Render a comprehensive, non-omitting Sales Engineer PDF report via ReportLab."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=15 * mm,
        rightMargin=15 * mm,
        topMargin=15 * mm,
        bottomMargin=15 * mm,
        title="AXIOM Sales Engineer Tender Report",
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "AxiomTitle",
        parent=styles["Heading1"],
        fontSize=16,
        textColor=colors.HexColor("#0F172A"),
        spaceAfter=4,
    )
    subtitle_style = ParagraphStyle(
        "AxiomSub",
        parent=styles["Normal"],
        fontSize=8.5,
        textColor=colors.HexColor("#475569"),
        spaceAfter=10,
    )
    h2_style = ParagraphStyle(
        "AxiomH2",
        parent=styles["Heading2"],
        fontSize=11,
        textColor=colors.HexColor("#0D9488"),
        spaceBefore=10,
        spaceAfter=4,
    )
    cell_style = ParagraphStyle(
        "AxiomCell",
        parent=styles["Normal"],
        fontSize=8,
        leading=10.5,
        textColor=colors.HexColor("#0F172A"),
    )

    header_style = ParagraphStyle(
        "AxiomTableHeader", parent=cell_style, textColor=colors.white, fontName="Helvetica-Bold",
    )

    pack = export_payload.get("tender_pack") or export_payload.get("tender_metadata") or {}
    pumps = export_payload.get("pumps") or []
    tech_reqs = export_payload.get("effective_technical_requirements", export_payload.get("technical_requirements") or [])
    requested_pumps = [p for p in pumps if p.get("lifecycle_class") == "new_equipment"]
    findings = export_payload.get("engineering_findings") or export_payload.get("findings") or []
    evidence = export_payload.get("source_evidence") or []
    sources_by_requirement: dict[str, list[str]] = {}
    for item in evidence:
        label = source_label(item)
        labels = sources_by_requirement.setdefault(item["requirement_id"], []) if item.get("requirement_id") else []
        if label not in labels:
            labels.append(label)
    missing_info = export_payload.get("missing_information") or []
    unresolved_refs = export_payload.get("unresolved_references") or []
    proc_metrics = export_payload.get("processing_metrics") or {}
    comp = compliance_payload or {}
    eng = engineering_payload or {}
    zl = zero_loss_payload or export_payload.get("coverage_audit") or {}
    cov = zl.get("coverage") or {}

    def footer(canvas, page_doc):
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#475569"))
        canvas.drawRightString(A4[0] - 15 * mm, 8 * mm, f"AXIOM | {page_doc.page}")

    story: list[Any] = [
        _p("AXIOM | Industrial Tender Intelligence", title_style),
        _p(pack.get("title") or "Tender pack", h2_style),
        _p("Executive summary" if executive_summary else "Technical and commercial tender report", subtitle_style),
        *([_p("Provisional analysis", h2_style)] if (
            missing_info or unresolved_refs or proc_metrics.get("degraded_modes")
        ) else []),
        _p(
            f"Ref: {pack.get('tender_reference') or 'Not stated'} | Client: {pack.get('client_name') or 'Not stated'} | "
            f"Profile: {pack.get('processing_profile', 'balanced')} | Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
            subtitle_style,
        ),
    ]

    # 1. Tender Overview
    story.append(_p("1. Tender Overview", h2_style))
    summary_rows = [
        [_p("Metric", header_style), _p("Observed value", header_style), _p("Notes", header_style)],
        [_p("Documents", cell_style), _p(len(export_payload.get("documents") or []), cell_style), _p("Content-addressed source pack", cell_style)],
        [_p("Requested pump groups", cell_style), _p(len(requested_pumps), cell_style), _p(
            f"{sum(p['quantity_requested'] for p in requested_pumps)} stated units"
            if all(p.get("quantity_requested") is not None for p in requested_pumps) and requested_pumps
            else "Total quantity unresolved", cell_style
        )],
        [_p("Effective Technical Reqs", cell_style), _p(len(tech_reqs), cell_style), _p("Original values + Pint normalized values preserved", cell_style)],
        [_p("Eligibility Gate", cell_style), _p(comp.get("overall_eligibility_status", "not_evaluated").replace("_", " ").capitalize(), cell_style), _p(f"Unknown: {comp.get('unknown_count', 0)} | Dealbreakers: {comp.get('dealbreaker_count', 0)}", cell_style)],
        [_p("Engineering Proofs", cell_style), _p(f"{eng.get('definite_contradictions_count', 0)} definite / {eng.get('engineering_concerns_count', 0)} concerns", cell_style), _p("OEM pump curve & BEP required for selection", cell_style)],
        [_p("Fragment Accounting", cell_style), _p(f"{round(float(cov.get('fragment_accounting_coverage', 0.0)) * 100, 1)}%", cell_style), _p(f"Unresolved items: {len(missing_info) + len(unresolved_refs)}", cell_style)],
    ]
    t1 = Table(summary_rows, colWidths=[42 * mm, 45 * mm, 89 * mm], repeatRows=1, splitInRow=1)
    t1.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("PADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.extend([t1, Spacer(1, 5)])

    # 2. Key Deadlines
    story.append(_p("2. Key Deadlines", h2_style))
    dl_events = report_deadlines(comp)
    if executive_summary:
        dl_events = [item for item in dl_events if item.get("is_critical") and item.get("parsed_date")]
    if dl_events:
        for ev in dl_events:
            title, value = deadline_display(ev)
            story.append(_p(f"{title}: {value}", cell_style))
    else:
        story.append(_p("No explicit tender schedule deadlines extracted ('not_stated').", cell_style))

    if executive_summary:
        doc.build(story, onFirstPage=footer, onLaterPages=footer)
        return buffer.getvalue()

    # 3. Requested Pumps
    story.append(_p("3. Requested Pumps (Supply Scope)", h2_style))
    pump_rows = [[_p(label, header_style) for label in ("Tags", "Service", "Lifecycle", "Qty", "Completeness")]]
    for p in requested_pumps:
        pump_rows.append(
            [
                _p(", ".join((p.get("attributes_summary_json") or {}).get("equipment_tags") or [p.get("primary_tag") or ""]), cell_style),
                _p(p.get("service_name") or "Not stated", cell_style),
                _p(p.get("lifecycle_class", "").replace("_", " "), cell_style),
                _p(p.get("quantity_requested") if p.get("quantity_requested") is not None else "Not stated", cell_style),
                _p(p.get("completeness_status", ""), cell_style),
            ]
        )
    if len(pump_rows) == 1:
        pump_rows.append([_p("None extracted", cell_style), _p("-", cell_style), _p("-", cell_style), _p("-", cell_style), _p("-", cell_style)])
    t2 = Table(pump_rows, colWidths=[30 * mm, 48 * mm, 32 * mm, 24 * mm, 42 * mm], repeatRows=1, splitInRow=1)
    t2.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0D9488")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("PADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.extend([t2, Spacer(1, 5)])

    # 4. Effective Requirements
    story.append(_p("4. Effective Technical Requirements", h2_style))
    def add_requirement(r: dict[str, Any]) -> None:
        norm_bit = f" -> {r.get('normalized_value_decimal')} {r.get('normalized_unit') or ''}" if r.get("normalized_value_decimal") else ""
        label = r.get("parameter_label") or r.get("parameter_key")
        value = r.get("original_value") or "Unresolved"
        story.append(_p(f"{label}: {value} {r.get('original_unit') or ''}{norm_bit}", cell_style))
        if sources := sources_by_requirement.get(r.get("id"), []):
            story.append(_p(" | ".join(sources), subtitle_style))
    reqs_by_entity: dict[str | None, list[dict[str, Any]]] = {}
    for req in tech_reqs:
        reqs_by_entity.setdefault(req.get("entity_id"), []).append(req)
    for pump in requested_pumps:
        tags = (pump.get("attributes_summary_json") or {}).get("equipment_tags") or [pump.get("primary_tag") or ""]
        label = pump.get("service_name") or pump.get("pump_type") or "Pump group"
        story.append(_p(f"{label} | {', '.join(tags)}", styles["Heading3"]))
        for req in reqs_by_entity.pop(pump.get("id"), []):
            add_requirement(req)
    for entity_id, requirements in reqs_by_entity.items():
        entity = next((pump for pump in pumps if pump.get("id") == entity_id), {})
        label = (entity.get("service_name") or entity.get("primary_tag") or "Other equipment") if entity_id else "Project-wide or unassigned"
        story.append(_p(label, styles["Heading3"]))
        for req in requirements:
            add_requirement(req)
    if not tech_reqs:
        story.append(_p("No effective technical requirements persisted yet.", cell_style))

    # 5. Critical Commercial Conditions
    story.append(_p("5. Critical Commercial Conditions & Checklist", h2_style))
    obligations = list(commercial_display(export_payload, comp))
    for obligation in obligations:
        status = obligation.evaluation_status.replace("_", " ")
        story.append(_p(f"{obligation.title} ({status}): {obligation.obligation}", cell_style))
        if sources := sources_by_requirement.get(obligation.condition_id, []):
            story.append(_p(" | ".join(sources), subtitle_style))
    if not obligations:
        story.append(_p("No effective commercial conditions extracted.", cell_style))
    for item in (comp.get("checklist") or {}).get("items") or []:
        story.append(_p(f"{item['document_name']} ({item['due_stage'].replace('_', ' ')})", cell_style))

    revisions = (export_payload.get("amendment_history") or {}).get("revisions") or []
    if revisions:
        story.append(_p("Amendment history", h2_style))
        for revision in revisions:
            title = (revision.get("parameter_key") or "Requirement").replace("_", " ")
            before = revision.get("previous_value") or "Original value unresolved"
            after = revision.get("new_value") or "Revised value unresolved"
            source = revision.get("source_document_name") or "Source document unresolved"
            story.append(_p(f"{title}: {before} to {after} | {source}", cell_style))

    # 6. Engineering Concerns & Findings (never omitted)
    story.append(_p("6. Engineering Concerns & Unresolved Findings", h2_style))
    if eng.get("definite_contradictions_count") == 0:
        story.append(_p("No definite contradiction established in the evaluated requirements.", cell_style))
    if findings:
        for f in findings:
            story.append(_p(f"- [{str(f.get('severity', '')).upper()} | {f.get('resolution_status', 'open')}] {f.get('title', '')}: {f.get('description', '')}", cell_style))
    else:
        story.append(_p("No engineering or validation findings recorded.", cell_style))

    # 7. Unresolved Information & Missing Inputs (explicitly retained)
    story.append(_p("7. Missing & Unresolved Information", h2_style))
    combined_unres = [*missing_info, *unresolved_refs]
    if combined_unres:
        for item in combined_unres:
            story.append(_p(f"- [{item.get('status', 'unresolved')}] {item.get('reason') or item.get('description') or ''}", cell_style))
    else:
        story.append(_p("No unresolved items were recorded.", cell_style))

    # 8. Source References
    story.append(_p("8. Key Source References", h2_style))
    for ev in evidence:
        story.append(_p(f"{source_label(ev)} | {ev.get('quoted_excerpt') or ''}", cell_style))
    if not evidence:
        story.append(_p("No source evidence links recorded.", cell_style))

    # 9. Outstanding Clarification Questions & Processing Limitations
    story.append(_p("9. Outstanding Pre-Bid Clarification Questions", h2_style))
    clrs = export_payload.get("clarification_questions") or comp.get("clarifications") or []
    if clrs:
        for clr in clrs:
            story.append(_p(f"- [{str(clr.get('status', 'open')).upper()} / {clr.get('severity', '')}] {clr.get('source_document_name', '')} ({clr.get('clause_ref', '')}): {clr.get('question_text', '')}", cell_style))
    else:
        story.append(_p("No pre-bid clarification questions generated.", cell_style))

    story.append(_p("10. Processing Limitations & Degraded Modes", h2_style))
    for msg in (proc_metrics.get("degraded_modes") or []) + (proc_metrics.get("limitations") or []):
        story.append(_p(f"- {msg}", cell_style))

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()


def build_tender_printable_html(
    *,
    export_payload: dict[str, Any],
    compliance_payload: dict[str, Any] | None = None,
    engineering_payload: dict[str, Any] | None = None,
    zero_loss_payload: dict[str, Any] | None = None,
) -> str:
    """Render an HTML-escaped printable report retaining all unresolved findings and source citations."""
    pack = export_payload.get("tender_pack") or export_payload.get("tender_metadata") or {}
    pumps = export_payload.get("pumps") or []
    tech_reqs = export_payload.get("effective_technical_requirements") or export_payload.get("technical_requirements") or []
    findings = export_payload.get("engineering_findings") or export_payload.get("findings") or []
    evidence = export_payload.get("source_evidence") or []
    missing_info = export_payload.get("missing_information") or []
    unresolved_refs = export_payload.get("unresolved_references") or []
    proc_metrics = export_payload.get("processing_metrics") or {}
    comp = compliance_payload or {}
    eng = engineering_payload or {}
    zl = zero_loss_payload or export_payload.get("coverage_audit") or {}
    cov = zl.get("coverage") or {}
    clrs = export_payload.get("clarification_questions") or comp.get("clarifications") or []
    deadlines = report_deadlines(comp)

    pump_rows_html = "".join(
        f"<tr><td>{_h(p.get('primary_tag'))}</td><td>{_h(p.get('service_name') or 'Not stated')}</td>"
        f"<td>{_h(p.get('pump_type') or 'Not stated')}</td><td>{_h(p.get('lifecycle_class'))}</td>"
        f"<td>{_h(p.get('quantity_requested') if p.get('quantity_requested') is not None else 'Not stated')}</td>"
        f"<td>{_h(p.get('completeness_status'))}</td></tr>"
        for p in pumps
    ) or "<tr><td colspan='6'>No pump entities extracted.</td></tr>"

    req_rows_html = "".join(
        f"<tr><td>{_h(r.get('parameter_label') or r.get('parameter_key'))}</td>"
        f"<td>{_h(r.get('original_value'))} {_h(r.get('original_unit') or '')}</td>"
        f"<td>{_h(r.get('normalized_value_decimal') or '—')} {_h(r.get('normalized_unit') or '')}</td>"
        f"<td>{_h(r.get('modality'))}</td><td>{_h(r.get('original_wording'))}</td></tr>"
        for r in tech_reqs
    ) or "<tr><td colspan='5'>No effective technical requirements extracted.</td></tr>"

    deadline_html = "".join(
        f"<li><strong>{_h(title)}</strong>: {_h(value)}</li>"
        for title, value in map(deadline_display, deadlines)
    ) or "<li>No deadline clauses extracted.</li>"

    critical_html = "".join(
        f"<li><strong>{_h(item.title)} ({_h(item.evaluation_status.replace('_', ' '))})</strong>: {_h(item.obligation)}</li>"
        for item in commercial_display(export_payload, comp)
    ) or "<li>No effective commercial conditions extracted.</li>"

    finding_html = "".join(
        f"<li><strong>[{_h(str(f.get('severity')).upper())} | {_h(f.get('resolution_status', 'open'))}]</strong> {_h(f.get('title'))}: {_h(f.get('description'))}</li>"
        for f in findings
    ) or "<li>No engineering findings recorded.</li>"

    unresolved_html = "".join(
        f"<li><strong>[{_h(u.get('status', 'unresolved'))}]</strong> {_h(u.get('scope_label') or u.get('item_kind'))}: {_h(u.get('reason') or u.get('description'))}</li>"
        for u in [*missing_info, *unresolved_refs]
    ) or "<li>No missing or unresolved items reported.</li>"

    evidence_html = "".join(
        f"<li><code>{_h(e.get('document_filename') or e.get('document_id'))}</code> ({_h(e.get('clause_ref') or e.get('sheet_name') or f'p.{e.get('page_number')}')}): &ldquo;{_h(e.get('quoted_excerpt'))}&rdquo;</li>"
        for e in evidence
    ) or "<li>No source evidence links recorded.</li>"

    clr_html = "".join(
        f"<li><strong>[{_h(str(c.get('status', 'open')).upper())} | {_h(c.get('severity'))}]</strong> {_h(c.get('source_document_name'))} ({_h(c.get('clause_ref'))}): {_h(c.get('question_text'))}</li>"
        for c in clrs
    ) or "<li>No pre-bid clarification questions generated.</li>"

    lim_html = "".join(
        f"<li>{_h(m)}</li>"
        for m in [*(proc_metrics.get("degraded_modes") or []), *(proc_metrics.get("limitations") or [])]
    ) or "<li>Deterministic checks executed without degraded warnings.</li>"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>AXIOM Tender Report — {_h(pack.get('title'))}</title>
<style>
  body {{ font-family: system-ui, -apple-system, Segoe UI, sans-serif; color: #0f172a; margin: 24px auto; max-width: 1024px; line-height: 1.45; }}
  h1 {{ font-size: 22px; margin-bottom: 4px; }}
  h2 {{ font-size: 15px; color: #0d9488; border-bottom: 1px solid #cbd5e1; padding-bottom: 4px; margin-top: 22px; }}
  .meta {{ color: #475569; font-size: 12px; margin-bottom: 18px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 12px; margin-top: 8px; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 6px 8px; text-align: left; vertical-align: top; }}
  th {{ background: #0f172a; color: #f8fafc; }}
  ul {{ padding-left: 18px; font-size: 12.5px; }}
  li {{ margin-bottom: 4px; }}
  @media print {{ body {{ margin: 8mm; }} button.no-print {{ display: none; }} }}
</style>
</head>
<body>
  <button class="no-print" onclick="window.print()" style="float:right;padding:6px 12px;cursor:pointer;">Print / Save PDF</button>
  <h1>AXIOM Sales Engineer Report: {_h(pack.get('title'))}</h1>
  <div class="meta">
    Reference: {_h(pack.get('tender_reference') or 'Not stated')} · Client: {_h(pack.get('client_name') or 'Not stated')} ·
    Profile: {_h(pack.get('processing_profile', 'balanced'))} · Coverage: {round(float(cov.get('fragment_accounting_coverage', 0.0)) * 100, 1)}% ·
    Eligibility: {_h(comp.get('overall_eligibility_status', 'not_evaluated'))} ·
    Engineering Contradictions: {_h(eng.get('definite_contradictions_count', 0))} definite / {_h(eng.get('engineering_concerns_count', 0))} concerns
  </div>

  <h2>1. Tender Overview</h2>
  <ul>
    <li><strong>Schema Version:</strong> {_h(export_payload.get('schema_version', 'axiom-export-v2'))}</li>
    <li><strong>Uploaded Documents:</strong> {len(export_payload.get('documents') or [])}</li>
    <li><strong>New Equipment Pumps Requested:</strong> {sum(1 for p in pumps if p.get('lifecycle_class') == 'new_equipment')} entity group(s)</li>
  </ul>

  <h2>2. Key Deadlines</h2>
  <ul>{deadline_html}</ul>

  <h2>3. Requested Pumps</h2>
  <table><thead><tr><th>Tag</th><th>Service</th><th>Pump Type</th><th>Lifecycle</th><th>Qty</th><th>Completeness</th></tr></thead><tbody>{pump_rows_html}</tbody></table>

  <h2>4. Effective Requirements</h2>
  <table><thead><tr><th>Parameter</th><th>Original Value</th><th>Normalized (Pint)</th><th>Modality</th><th>Source Wording</th></tr></thead><tbody>{req_rows_html}</tbody></table>

  <h2>5. Critical Conditions</h2>
  <ul>{critical_html}</ul>

  <h2>6. Engineering Concerns &amp; Unresolved Findings</h2>
  <ul>{finding_html}</ul>

  <h2>7. Source References</h2>
  <ul>{evidence_html}</ul>

  <h2>8. Outstanding Questions</h2>
  <ul>{clr_html}</ul>

  <h2>9. Unresolved Information</h2>
  <ul>{unresolved_html}</ul>

  <h2>10. Processing Limitations</h2>
  <ul>{lim_html}</ul>
</body>
</html>
"""
