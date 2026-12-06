"""Zero-Loss conservation ledger, residual fragments, reconstruction & investigation tools."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from axiom.api.routes.tenders import _build_index_from_persisted_pack, get_zero_loss_report, list_zero_loss_residuals
from axiom.copilot.models import CopilotCitation, CopilotToolResult, CopilotToolSpec, CopilotUIAction
from axiom.copilot.tool_registry import CopilotToolRegistry, CopilotToolRuntime
from axiom.persistence.models import Document, DocumentFragment, LedgerEntry, ValidationFinding
from axiom.requirements.models import ParameterRegistry
from axiom.zero_loss.conservation_ledger import build_conservation_ledger
from axiom.zero_loss.residual_extractor import recover_from_residuals


def _tool_get_conservation_ledger(runtime: CopilotToolRuntime, _args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="get_conservation_ledger", family="zero_loss", success=False, summary="No tender selected.", error="missing_tender_id")
    rep = get_zero_loss_report(runtime.tender_id, db=runtime.db)
    entries = list(
        runtime.db.scalars(
            select(LedgerEntry)
            .where(LedgerEntry.tender_pack_id == runtime.tender_id)
            .order_by(LedgerEntry.created_at.desc())
            .limit(40)
        ).all()
    )
    return CopilotToolResult(
        tool_name="get_conservation_ledger",
        family="zero_loss",
        summary=(
            f"Ledger holds {rep.ledger_source_count} source disposition entries and "
            f"{rep.ledger_requirement_count} requirement-evidence links; "
            f"coverage={round(rep.coverage.fragment_accounting_coverage * 100, 1)}%."
        ),
        data={
            "report": rep.model_dump(mode="json"),
            "sample_entries": [
                {
                    "id": e.id,
                    "entry_type": e.entry_type,
                    "disposition_or_status": e.disposition,
                    "notes": e.notes,
                    "document_id": e.document_id,
                    "fragment_id": e.fragment_id,
                    "requirement_id": e.requirement_id,
                }
                for e in entries[:20]
            ],
        },
        fact_kind="extracted_fact",
        record_count=len(entries),
        actions=[
            CopilotUIAction(
                action_id="open-zero-loss",
                label="Open Zero-Loss Auditor",
                action_type="navigate",
                target_route=f"/tenders/{runtime.tender_id}/zero-loss",
            )
        ],
    )


def _tool_get_fragment_accounting_status(runtime: CopilotToolRuntime, _args: dict[str, Any]) -> CopilotToolResult:
    return _tool_get_conservation_ledger(runtime, {})


def _tool_list_residual_fragments(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="list_residual_fragments", family="zero_loss", success=False, summary="No tender selected.", error="missing_tender_id")
    only_uncovered = bool(args.get("only_uncovered", True))
    masks = list_zero_loss_residuals(runtime.tender_id, only_uncovered=only_uncovered, db=runtime.db)
    docs_by_id = {
        d.id: d.original_filename
        for d in runtime.db.scalars(select(Document).where(Document.tender_pack_id == runtime.tender_id)).all()
    }
    cits = [
        CopilotCitation(
            fragment_id=m.fragment_id,
            document_id=m.document_id,
            original_filename=docs_by_id.get(m.document_id, m.document_id[:8]),
            page_number=m.page_number,
            clause_ref=m.clause_ref,
            excerpt=m.original_text[:240],
            fact_kind="unresolved",
        )
        for m in masks.items[:8]
    ]
    return CopilotToolResult(
        tool_name="list_residual_fragments",
        family="zero_loss",
        summary=f"Found {masks.total} residual/uncovered fragment(s) (uncovered_only={only_uncovered}).",
        data=masks.model_dump(mode="json"),
        citations=cits,
        fact_kind="unresolved",
        record_count=masks.total,
        actions=[
            CopilotUIAction(
                action_id="open-residuals",
                label="Inspect Residuals in Zero-Loss Auditor",
                action_type="navigate",
                target_route=f"/tenders/{runtime.tender_id}/zero-loss",
            )
        ],
    )


def _tool_list_recovered_requirements(runtime: CopilotToolRuntime, _args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="list_recovered_requirements", family="zero_loss", success=False, summary="No tender selected.", error="missing_tender_id")
    findings = list(
        runtime.db.scalars(
            select(ValidationFinding).where(
                ValidationFinding.tender_pack_id == runtime.tender_id,
                ValidationFinding.finding_type.in_(["residual_recovery", "zero_loss_recovery"]),
            )
        ).all()
    )
    entries = list(
        runtime.db.scalars(
            select(LedgerEntry).where(
                LedgerEntry.tender_pack_id == runtime.tender_id,
                LedgerEntry.entry_type.in_(["residual_recovery", "requirement_evidence"]),
            )
        ).all()
    )
    rep = get_zero_loss_report(runtime.tender_id, db=runtime.db)
    return CopilotToolResult(
        tool_name="list_recovered_requirements",
        family="zero_loss",
        summary=f"Zero-Loss recovered {rep.coverage.residual_obligations_recovered} latent obligation(s) and recorded {len(findings)} recovery finding(s).",
        data={
            "residual_obligations_recovered": rep.coverage.residual_obligations_recovered,
            "findings": [
                {"id": f.id, "title": f.title, "description": f.description, "severity": f.severity}
                for f in findings
            ],
            "ledger_samples": [{"notes": e.notes, "requirement_id": e.requirement_id} for e in entries[:15]],
        },
        fact_kind="effective_requirement",
        record_count=len(findings) or rep.coverage.residual_obligations_recovered,
    )


def _tool_list_unsupported_claims(runtime: CopilotToolRuntime, _args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="list_unsupported_claims", family="zero_loss", success=False, summary="No tender selected.", error="missing_tender_id")
    findings = list(
        runtime.db.scalars(
            select(ValidationFinding).where(
                ValidationFinding.tender_pack_id == runtime.tender_id,
                ValidationFinding.finding_type.in_(["unsupported_requirement", "reconciliation_issue", "zero_loss_audit"]),
            )
        ).all()
    )
    rep = get_zero_loss_report(runtime.tender_id, db=runtime.db)
    return CopilotToolResult(
        tool_name="list_unsupported_claims",
        family="zero_loss",
        summary=(
            f"Unsupported claims rejected={rep.coverage.unsupported_claims_rejected}; "
            f"reconciliation issues={rep.reconciliation_issues_total}."
        ),
        data={
            "unsupported_claims_rejected": rep.coverage.unsupported_claims_rejected,
            "reconciliation_issues_total": rep.reconciliation_issues_total,
            "findings": [
                {"id": f.id, "title": f.title, "description": f.description, "severity": f.severity}
                for f in findings
            ],
        },
        fact_kind="extracted_fact",
        record_count=len(findings),
    )


def _tool_get_reconstruction_findings(runtime: CopilotToolRuntime, _args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="get_reconstruction_findings", family="zero_loss", success=False, summary="No tender selected.", error="missing_tender_id")
    rep = get_zero_loss_report(runtime.tender_id, db=runtime.db)
    findings = list(
        runtime.db.scalars(
            select(ValidationFinding).where(
                ValidationFinding.tender_pack_id == runtime.tender_id,
                ValidationFinding.finding_type.in_(["reverse_reconstruction_drift", "zero_loss_reconstruction"]),
            )
        ).all()
    )
    return CopilotToolResult(
        tool_name="get_reconstruction_findings",
        family="zero_loss",
        summary=f"Reverse reconstruction checked {rep.reconstructions_total} obligation(s) ({rep.reconstructions_passed} passed).",
        data={
            "reconstructions_total": rep.reconstructions_total,
            "reconstructions_passed": rep.reconstructions_passed,
            "drift_findings": [{"id": f.id, "title": f.title, "description": f.description} for f in findings],
        },
        fact_kind="derived_calculation",
        record_count=rep.reconstructions_total,
    )


def _tool_investigate_missing_requirement(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    """Invoke existing read-only Zero-Loss residual extraction with persisted requirements and pumps."""
    from axiom.copilot.retrieval import load_persisted_domain_models

    if not runtime.tender_id:
        return CopilotToolResult(tool_name="investigate_missing_requirement", family="zero_loss", success=False, summary="No tender selected.", error="missing_tender_id")
    dindex, doc_rows = _build_index_from_persisted_pack(runtime.db, runtime.tender_id, runtime.workspace_id)
    doc_name_by_id = {d.id: d.original_filename for d in doc_rows}
    c_pumps, c_reqs, c_comms, _, _, _, _, _, _ = load_persisted_domain_models(runtime.db, runtime.tender_id)
    frag_recs, atomic_obs, _counts = build_conservation_ledger(
        doc_index=dindex,
        technical_requirements=c_reqs,
        commercial_conditions=c_comms,
    )
    reg = ParameterRegistry()
    rec_tech, rec_comm, _enrich = recover_from_residuals(
        doc_index=dindex,
        fragment_records=frag_recs,
        atomic_obligations=atomic_obs,
        technical_requirements=c_reqs,
        commercial_conditions=c_comms,
        pumps=c_pumps,
        tender_id=runtime.tender_id,
        registry=reg,
    )
    query_kw = str(args.get("query") or "").strip().lower()
    tech_cands = [
        {
            "parameter": t.canonical_parameter_name,
            "value": f"{t.original_value} {t.original_unit or ''}".strip(),
            "wording": t.original_wording[:220],
            "exceptions": t.exceptions,
        }
        for t in rec_tech
        if not query_kw or query_kw in t.original_wording.lower() or query_kw in t.canonical_parameter_name.lower()
    ]
    comm_cands = [
        {
            "category": c.category.value,
            "obligation": c.original_obligation[:220],
            "criticality": c.criticality.value,
            "exceptions": c.exceptions,
        }
        for c in rec_comm
        if not query_kw or query_kw in c.original_obligation.lower()
    ]
    cits = [
        CopilotCitation(
            document_id=ev.document_id,
            fragment_id=ev.source_fragment_id,
            original_filename=doc_name_by_id.get(ev.document_id, ev.document_id[:8]),
            page_number=ev.coordinate.page_number,
            excerpt=ev.exact_supporting_text[:240],
            fact_kind="unresolved",
        )
        for t in rec_tech[:4]
        for ev in t.evidence_references[:1]
    ]
    return CopilotToolResult(
        tool_name="investigate_missing_requirement",
        family="zero_loss",
        summary=(
            f"Read-only Zero-Loss scan surfaced {len(tech_cands)} technical and {len(comm_cands)} commercial "
            "candidate obligation(s) from uncovered text; persistent changes require Human Review confirmation."
        ),
        data={
            "advisory_only": True,
            "technical_candidates": tech_cands[:10],
            "commercial_candidates": comm_cands[:10],
        },
        citations=cits,
        fact_kind="unresolved",
        assumptions=[
            "Read-only Zero-Loss investigation: effective tender records were NOT modified automatically."
        ],
        record_count=len(tech_cands) + len(comm_cands),
        actions=[
            CopilotUIAction(
                action_id="review-in-zeroloss",
                label="Review in Zero-Loss Auditor",
                action_type="navigate",
                target_route=f"/tenders/{runtime.tender_id}/zero-loss",
            )
        ],
    )


def _tool_explain_unresolved_fragment(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="explain_unresolved_fragment", family="zero_loss", success=False, summary="No tender selected.", error="missing_tender_id")
    fid = str(args.get("fragment_id") or runtime.context.page_context.selected_fragment_id or "").strip()
    frag = (
        runtime.db.scalar(
            select(DocumentFragment).where(DocumentFragment.tender_pack_id == runtime.tender_id, DocumentFragment.id == fid)
        )
        if fid
        else runtime.db.scalar(
            select(DocumentFragment).where(
                DocumentFragment.tender_pack_id == runtime.tender_id,
                DocumentFragment.disposition.in_(["unresolved", "unreadable", "justified_exclusion"]),
            )
        )
    )
    if frag is None:
        return CopilotToolResult(tool_name="explain_unresolved_fragment", family="zero_loss", success=False, summary="No matching unresolved or excluded fragment found.", error="fragment_not_found")
    doc = runtime.db.get(Document, frag.document_id)
    entry = runtime.db.scalar(select(LedgerEntry).where(LedgerEntry.fragment_id == frag.id))
    return CopilotToolResult(
        tool_name="explain_unresolved_fragment",
        family="zero_loss",
        summary=f"Fragment {frag.id[:8]} disposition='{frag.disposition}'" + (f": {entry.notes}" if entry and entry.notes else "."),
        data={
            "fragment_id": frag.id,
            "disposition": frag.disposition,
            "ledger_notes": entry.notes if entry else None,
            "text": frag.raw_text,
        },
        citations=[
            CopilotCitation(
                fragment_id=frag.id,
                document_id=frag.document_id,
                original_filename=doc.original_filename if doc else frag.document_id[:8],
                page_number=frag.page_number,
                clause_ref=frag.clause_ref,
                bbox_json=frag.bbox_json,
                excerpt=frag.raw_text[:280],
                fact_kind="unresolved",
            )
        ],
        fact_kind="unresolved",
        record_count=1,
    )


def _tool_get_coverage_metrics(runtime: CopilotToolRuntime, _args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="get_coverage_metrics", family="zero_loss", success=False, summary="No tender selected.", error="missing_tender_id")
    rep = get_zero_loss_report(runtime.tender_id, db=runtime.db)
    return CopilotToolResult(
        tool_name="get_coverage_metrics",
        family="zero_loss",
        summary=(
            f"Fragment accounting={round(rep.coverage.fragment_accounting_coverage * 100, 1)}%, "
            f"Evidence coverage={round(rep.coverage.evidence_linked_requirement_coverage * 100, 1)}%, "
            f"Unresolved={rep.coverage.unresolved_fragment_count}."
        ),
        data=rep.coverage.model_dump(mode="json"),
        fact_kind="extracted_fact",
        record_count=1,
    )


def register_zero_loss_tools(registry: CopilotToolRegistry) -> None:
    empty_obj = {"type": "object", "properties": {}}
    specs = [
        ("get_conservation_ledger", "Retrieve Zero-Loss conservation ledger entries and summary.", empty_obj, _tool_get_conservation_ledger),
        ("get_fragment_accounting_status", "Inspect accounting dispositions across source fragments.", empty_obj, _tool_get_fragment_accounting_status),
        ("list_residual_fragments", "List fragments containing uncovered or residual spans.", {"type": "object", "properties": {"only_uncovered": {"type": "boolean"}}}, _tool_list_residual_fragments),
        ("list_recovered_requirements", "List requirements recovered during Zero-Loss residual passes.", empty_obj, _tool_list_recovered_requirements),
        ("list_unsupported_claims", "List double-entry claims rejected or flagged for missing source evidence.", empty_obj, _tool_list_unsupported_claims),
        ("get_reconstruction_findings", "Return reverse tender reconstruction comparison counts and drift findings.", empty_obj, _tool_get_reconstruction_findings),
        ("investigate_missing_requirement", "Run read-only Zero-Loss residual scan to surface candidate missed obligations safely.", {"type": "object", "properties": {"query": {"type": "string"}}}, _tool_investigate_missing_requirement),
        ("explain_unresolved_fragment", "Explain why a specific fragment was excluded, unresolved, or unreadable.", {"type": "object", "properties": {"fragment_id": {"type": "string"}}}, _tool_explain_unresolved_fragment),
        ("get_coverage_metrics", "Fetch all Zero-Loss file, page, fragment, and evidence coverage percentages.", empty_obj, _tool_get_coverage_metrics),
    ]
    for name, desc, schema, fn in specs:
        registry.register(
            CopilotToolSpec(
                name=name,
                family="zero_loss",
                description=desc,
                input_schema=schema,
                output_schema=empty_obj,
                required_permissions=["viewer"],
                access_mode="read_only",
                estimated_cost="medium_compute" if name == "investigate_missing_requirement" else "low_db",
            ),
            fn,
        )
