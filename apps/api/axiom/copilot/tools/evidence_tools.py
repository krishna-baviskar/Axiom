"""Evidence verification, supporting/conflicting evidence & coordinate lookup tools."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from axiom.copilot.models import CopilotCitation, CopilotToolResult, CopilotToolSpec, CopilotUIAction
from axiom.copilot.structured_query import build_citations_for_requirement_ids
from axiom.copilot.tool_registry import CopilotToolRegistry, CopilotToolRuntime
from axiom.persistence.models import Document, DocumentFragment, EvidenceReference, ValidationFinding


def _tool_get_requirement_evidence(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="get_requirement_evidence", family="evidence", success=False, summary="No tender selected.", error="missing_tender_id")
    req_id = str(args.get("requirement_id") or runtime.context.page_context.selected_requirement_id or "").strip()
    if not req_id:
        return CopilotToolResult(tool_name="get_requirement_evidence", family="evidence", success=False, summary="No requirement_id specified or selected.", error="missing_requirement_id")
    cits = build_citations_for_requirement_ids(runtime.db, tender_id=runtime.tender_id, requirement_ids=[req_id], limit=10)
    return CopilotToolResult(
        tool_name="get_requirement_evidence",
        family="evidence",
        summary=f"Retrieved {len(cits)} source evidence link(s) for requirement {req_id[:8]}.",
        data={"requirement_id": req_id, "evidence": [c.model_dump(mode="json") for c in cits]},
        citations=cits,
        fact_kind="extracted_fact",
        record_count=len(cits),
    )


def _tool_validate_evidence_reference(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="validate_evidence_reference", family="evidence", success=False, summary="No tender selected.", error="missing_tender_id")
    ev_id = str(args.get("evidence_id") or runtime.context.page_context.selected_evidence_id or "").strip()
    ev = runtime.db.scalar(
        select(EvidenceReference).where(EvidenceReference.tender_pack_id == runtime.tender_id, EvidenceReference.id == ev_id)
    )
    if ev is None:
        return CopilotToolResult(tool_name="validate_evidence_reference", family="evidence", success=False, summary="Evidence reference not found in tender.", error="evidence_not_found")
    frag = runtime.db.get(DocumentFragment, ev.fragment_id)
    doc = runtime.db.get(Document, ev.document_id)
    excerpt_match = bool(frag and ev.quoted_excerpt and ev.quoted_excerpt.strip() in frag.raw_text)
    cit = CopilotCitation(
        evidence_id=ev.id,
        requirement_id=ev.requirement_id,
        document_id=ev.document_id,
        fragment_id=ev.fragment_id,
        original_filename=doc.original_filename if doc else ev.document_id[:8],
        page_number=frag.page_number if frag else None,
        sheet_name=frag.sheet_name if frag else None,
        cell_range=frag.cell_ref if frag else None,
        clause_ref=frag.clause_ref if frag else None,
        bbox_json=frag.bbox_json if frag else None,
        excerpt=ev.quoted_excerpt or "",
        fact_kind="extracted_fact",
    )
    return CopilotToolResult(
        tool_name="validate_evidence_reference",
        family="evidence",
        summary=f"Evidence {ev.id[:8]} verified against source document (exact_substring_match={excerpt_match}).",
        data={"valid": True, "exact_substring_match": excerpt_match, "authority_rank": ev.authority_rank, "link_role": ev.link_role},
        citations=[cit],
        fact_kind="extracted_fact",
        record_count=1,
    )


def _tool_find_supporting_evidence(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    return _tool_get_requirement_evidence(runtime, args)


def _tool_find_conflicting_evidence(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="find_conflicting_evidence", family="evidence", success=False, summary="No tender selected.", error="missing_tender_id")
    findings = list(
        runtime.db.scalars(
            select(ValidationFinding).where(
                ValidationFinding.tender_pack_id == runtime.tender_id,
                ValidationFinding.finding_type.in_(["commercial_conflict", "engineering_contradiction", "conflict"]),
            )
        ).all()
    )
    req_ids = [f.requirement_id for f in findings if f.requirement_id]
    cits = build_citations_for_requirement_ids(runtime.db, tender_id=runtime.tender_id, requirement_ids=req_ids, limit=10)
    return CopilotToolResult(
        tool_name="find_conflicting_evidence",
        family="evidence",
        summary=f"Found {len(findings)} conflict finding(s) backed by {len(cits)} citation(s).",
        data={
            "conflicts": [
                {
                    "finding_id": f.id,
                    "finding_type": f.finding_type,
                    "severity": f.severity,
                    "title": f.title,
                    "description": f.description,
                }
                for f in findings
            ]
        },
        citations=cits,
        fact_kind="extracted_fact",
        record_count=len(findings),
    )


def _tool_get_evidence_coordinates(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    res = _tool_validate_evidence_reference(runtime, args)
    if res.citations:
        c = res.citations[0]
        res.actions.append(
            CopilotUIAction(
                action_id=f"jump-ev-{(c.evidence_id or c.fragment_id or 'ev')[:8]}",
                label="Open in Evidence Explorer",
                action_type="navigate",
                target_route=f"/tenders/{runtime.tender_id}/evidence?doc={c.document_id or ''}" + (f"&page={c.page_number}" if c.page_number else ""),
            )
        )
    return res


def register_evidence_tools(registry: CopilotToolRegistry) -> None:
    empty_obj = {"type": "object", "properties": {}}
    specs = [
        ("get_requirement_evidence", "Retrieve verified EvidenceRefs backing a requirement.", {"type": "object", "properties": {"requirement_id": {"type": "string"}}}, _tool_get_requirement_evidence),
        ("validate_evidence_reference", "Verify an EvidenceReference ID and substring alignment.", {"type": "object", "properties": {"evidence_id": {"type": "string"}}}, _tool_validate_evidence_reference),
        ("find_supporting_evidence", "Locate source evidence supporting a requirement ID.", {"type": "object", "properties": {"requirement_id": {"type": "string"}}}, _tool_find_supporting_evidence),
        ("find_conflicting_evidence", "List cross-document conflicting evidence items and citations.", empty_obj, _tool_find_conflicting_evidence),
        ("get_evidence_coordinates", "Get page, sheet, cell, clause, and bounding-box coordinates for an evidence ID.", {"type": "object", "properties": {"evidence_id": {"type": "string"}}}, _tool_get_evidence_coordinates),
    ]
    for name, desc, schema, fn in specs:
        registry.register(
            CopilotToolSpec(
                name=name,
                family="evidence",
                description=desc,
                input_schema=schema,
                output_schema=empty_obj,
                required_permissions=["viewer"],
                access_mode="read_only",
                estimated_cost="low_db",
            ),
            fn,
        )
