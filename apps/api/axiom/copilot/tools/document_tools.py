"""Canonical document, page, spreadsheet cell, fragment & unreadable region tools."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from axiom.api.routes.tender_workspace import get_tender_document_spreadsheet
from axiom.copilot.models import CopilotCitation, CopilotToolResult, CopilotToolSpec, CopilotUIAction
from axiom.copilot.retrieval import search_tender_clauses_and_fragments
from axiom.copilot.tool_registry import CopilotToolRegistry, CopilotToolRuntime
from axiom.persistence.models import Document, DocumentFragment


def _tool_search_document_content(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="search_document_content", family="document", success=False, summary="No tender selected.", error="missing_tender_id")
    q = str(args.get("query") or "").strip()
    doc_ids = args.get("document_ids") or runtime.context.page_context.attached_document_ids or []
    hits, cits = search_tender_clauses_and_fragments(
        runtime.db,
        tender_id=runtime.tender_id,
        workspace_id=runtime.workspace_id,
        query=q,
        document_ids=[str(d) for d in doc_ids if str(d).strip()] or None,
        limit=min(max(int(args.get("limit") or 8), 1), 20),
        include_superseded=bool(args.get("include_superseded", False)),
    )
    return CopilotToolResult(
        tool_name="search_document_content",
        family="document",
        summary=f"Retrieved {len(hits)} indexed clause/fragment match(es) for query '{q}'.",
        data={"hits": hits},
        citations=cits,
        fact_kind="extracted_fact",
        record_count=len(hits),
    )


def _tool_get_document_page(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="get_document_page", family="document", success=False, summary="No tender selected.", error="missing_tender_id")
    doc_id = str(args.get("document_id") or runtime.context.page_context.selected_document_id or "").strip()
    page_num = args.get("page_number") or runtime.context.page_context.current_pdf_page
    if not doc_id:
        doc = runtime.db.scalar(select(Document).where(Document.tender_pack_id == runtime.tender_id).order_by(Document.authority_rank.asc()))
        doc_id = doc.id if doc else ""
    else:
        doc = runtime.db.scalar(select(Document).where(Document.tender_pack_id == runtime.tender_id, Document.id == doc_id))
    if doc is None:
        return CopilotToolResult(tool_name="get_document_page", family="document", success=False, summary="Document not found.", error="document_not_found")
    stmt = select(DocumentFragment).where(
        DocumentFragment.tender_pack_id == runtime.tender_id,
        DocumentFragment.document_id == doc.id,
    )
    if page_num is not None:
        stmt = stmt.where(DocumentFragment.page_number == int(page_num))
    frags = list(
        runtime.db.scalars(
            stmt.order_by(DocumentFragment.page_number.asc(), DocumentFragment.created_at.asc()).limit(30)
        ).all()
    )
    cits = [
        CopilotCitation(
            fragment_id=f.id,
            document_id=doc.id,
            original_filename=doc.original_filename,
            page_number=f.page_number,
            clause_ref=f.clause_ref,
            bbox_json=f.bbox_json,
            excerpt=f.raw_text[:240],
            fact_kind="extracted_fact",
        )
        for f in frags[:5]
    ]
    return CopilotToolResult(
        tool_name="get_document_page",
        family="document",
        summary=f"{doc.original_filename}" + (f" p.{page_num}" if page_num else "") + f": {len(frags)} fragment(s).",
        data={
            "document_id": doc.id,
            "filename": doc.original_filename,
            "page_number": page_num,
            "fragments": [
                {
                    "fragment_id": f.id,
                    "page_number": f.page_number,
                    "clause_ref": f.clause_ref,
                    "disposition": f.disposition,
                    "text": f.raw_text,
                }
                for f in frags
            ],
        },
        citations=cits,
        fact_kind="extracted_fact",
        record_count=len(frags),
        actions=[
            CopilotUIAction(
                action_id=f"open-doc-{doc.id[:8]}",
                label=f"Open {doc.original_filename}",
                action_type="navigate",
                target_route=f"/tenders/{runtime.tender_id}/evidence?doc={doc.id}" + (f"&page={page_num}" if page_num else ""),
            )
        ],
    )


def _tool_get_spreadsheet_cells(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="get_spreadsheet_cells", family="document", success=False, summary="No tender selected.", error="missing_tender_id")
    doc_id = str(args.get("document_id") or runtime.context.page_context.selected_document_id or "").strip()
    if not doc_id:
        doc = runtime.db.scalar(
            select(Document).where(Document.tender_pack_id == runtime.tender_id, Document.detected_type == "xlsx")
        )
    else:
        doc = runtime.db.scalar(
            select(Document).where(Document.tender_pack_id == runtime.tender_id, Document.id == doc_id, Document.detected_type == "xlsx")
        )
    if doc is None:
        return CopilotToolResult(tool_name="get_spreadsheet_cells", family="document", success=False, summary="No XLSX spreadsheet found in tender.", error="xlsx_not_found")
    sheet_res = get_tender_document_spreadsheet(
        runtime.tender_id, doc.id, max_rows_per_sheet=80, settings=runtime.settings, db=runtime.db
    )
    target_sheet = str(args.get("sheet_name") or runtime.context.page_context.current_sheet_name or "").strip()
    sheets = [s for s in sheet_res.sheets if not target_sheet or s.sheet_name == target_sheet]
    return CopilotToolResult(
        tool_name="get_spreadsheet_cells",
        family="document",
        summary=f"Loaded {len(sheets)} worksheet(s) from {doc.original_filename}.",
        data={
            "document_id": doc.id,
            "filename": doc.original_filename,
            "sheets": [s.model_dump(mode="json") for s in sheets],
        },
        citations=[
            CopilotCitation(
                document_id=doc.id,
                original_filename=doc.original_filename,
                sheet_name=sheets[0].sheet_name if sheets else None,
                cell_range=runtime.context.page_context.selected_cells,
                excerpt=f"Spreadsheet workbook ({len(sheets)} sheet(s) inspected)",
                fact_kind="extracted_fact",
            )
        ],
        fact_kind="extracted_fact",
        record_count=sum(len(s.rows) for s in sheets),
    )


def _tool_get_document_fragment(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="get_document_fragment", family="document", success=False, summary="No tender selected.", error="missing_tender_id")
    fid = str(args.get("fragment_id") or runtime.context.page_context.selected_fragment_id or "").strip()
    frag = runtime.db.scalar(
        select(DocumentFragment).where(DocumentFragment.tender_pack_id == runtime.tender_id, DocumentFragment.id == fid)
    )
    if frag is None:
        return CopilotToolResult(tool_name="get_document_fragment", family="document", success=False, summary="Fragment not found.", error="fragment_not_found")
    doc = runtime.db.get(Document, frag.document_id)
    fname = doc.original_filename if doc else frag.document_id[:8]
    return CopilotToolResult(
        tool_name="get_document_fragment",
        family="document",
        summary=f"Fragment {frag.id[:8]} from {fname} (disposition={frag.disposition}).",
        data={
            "fragment_id": frag.id,
            "document_id": frag.document_id,
            "filename": fname,
            "page_number": frag.page_number,
            "sheet_name": frag.sheet_name,
            "cell_range": frag.cell_ref,
            "clause_ref": frag.clause_ref,
            "disposition": frag.disposition,
            "original_text": frag.raw_text,
            "bbox_json": frag.bbox_json,
        },
        citations=[
            CopilotCitation(
                fragment_id=frag.id,
                document_id=frag.document_id,
                original_filename=fname,
                page_number=frag.page_number,
                sheet_name=frag.sheet_name,
                cell_range=frag.cell_ref,
                clause_ref=frag.clause_ref,
                bbox_json=frag.bbox_json,
                excerpt=frag.raw_text[:280],
                fact_kind="extracted_fact",
            )
        ],
        fact_kind="extracted_fact",
        record_count=1,
    )


def _tool_resolve_document_reference(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    ref_str = str(args.get("reference") or args.get("clause_ref") or "").strip()
    return _tool_search_document_content(runtime, {"query": ref_str, "limit": 8})


def _tool_search_original_clause(runtime: CopilotToolRuntime, args: dict[str, Any]) -> CopilotToolResult:
    q = str(args.get("query") or "").strip()
    return _tool_search_document_content(runtime, {"query": q, "limit": 10, "include_superseded": True})


def _tool_list_unreadable_regions(runtime: CopilotToolRuntime, _args: dict[str, Any]) -> CopilotToolResult:
    if not runtime.tender_id:
        return CopilotToolResult(tool_name="list_unreadable_regions", family="document", success=False, summary="No tender selected.", error="missing_tender_id")
    frags = list(
        runtime.db.scalars(
            select(DocumentFragment).where(
                DocumentFragment.tender_pack_id == runtime.tender_id,
                DocumentFragment.disposition.in_(["unreadable", "unresolved"]),
            )
        ).all()
    )
    docs_by_id = {
        d.id: d.original_filename
        for d in runtime.db.scalars(select(Document).where(Document.tender_pack_id == runtime.tender_id)).all()
    }
    return CopilotToolResult(
        tool_name="list_unreadable_regions",
        family="document",
        summary=f"Identified {len(frags)} unreadable or unresolved source fragment(s).",
        data={
            "regions": [
                {
                    "fragment_id": f.id,
                    "document_id": f.document_id,
                    "filename": docs_by_id.get(f.document_id, f.document_id[:8]),
                    "page_number": f.page_number,
                    "disposition": f.disposition,
                    "text": f.raw_text[:280],
                }
                for f in frags
            ]
        },
        fact_kind="unresolved",
        record_count=len(frags),
    )


def register_document_tools(registry: CopilotToolRegistry) -> None:
    empty_obj = {"type": "object", "properties": {}}
    specs = [
        ("search_document_content", "Search indexed tender clauses, spreadsheets, and document fragments via FTS5.", {"type": "object", "properties": {"query": {"type": "string"}, "document_ids": {"type": "array", "items": {"type": "string"}}, "limit": {"type": "integer"}}}, _tool_search_document_content),
        ("get_document_page", "Retrieve canonical fragments on a specific document page.", {"type": "object", "properties": {"document_id": {"type": "string"}, "page_number": {"type": "integer"}}}, _tool_get_document_page),
        ("get_spreadsheet_cells", "Read bounded worksheet cell tables from an XLSX workbook.", {"type": "object", "properties": {"document_id": {"type": "string"}, "sheet_name": {"type": "string"}}}, _tool_get_spreadsheet_cells),
        ("get_document_fragment", "Inspect a single document fragment with coordinates and disposition.", {"type": "object", "properties": {"fragment_id": {"type": "string"}}}, _tool_get_document_fragment),
        ("resolve_document_reference", "Resolve an annexure, clause, or drawing reference string.", {"type": "object", "properties": {"reference": {"type": "string"}}}, _tool_resolve_document_reference),
        ("search_original_clause", "Search raw original wording across tender documents.", {"type": "object", "properties": {"query": {"type": "string"}}}, _tool_search_original_clause),
        ("list_unreadable_regions", "List OCR-unreadable or unresolved regions flagged by ingestion/Zero-Loss.", empty_obj, _tool_list_unreadable_regions),
    ]
    for name, desc, schema, fn in specs:
        registry.register(
            CopilotToolSpec(
                name=name,
                family="document",
                description=desc,
                input_schema=schema,
                output_schema=empty_obj,
                required_permissions=["viewer"],
                access_mode="read_only",
                estimated_cost="low_db",
            ),
            fn,
        )
