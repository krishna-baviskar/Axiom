"""Hybrid canonical document & SQLite FTS5 retrieval reusing existing ingestion artifacts."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from axiom.api.routes.tenders import _build_index_from_persisted_pack
from axiom.copilot.models import CopilotCitation
from axiom.hypercore import HyperCoreDependencyIndex
from axiom.persistence.models import Document, DocumentFragment, Requirement


def search_tender_clauses_and_fragments(
    db: Session,
    *,
    tender_id: str,
    workspace_id: str,
    query: str,
    document_ids: list[str] | None = None,
    limit: int = 10,
) -> tuple[list[dict[str, Any]], list[CopilotCitation]]:
    """Query existing SQLite FTS5 HyperCore index first, then rank fallback token matches."""
    docs_by_id = {
        d.id: d
        for d in db.scalars(select(Document).where(Document.tender_pack_id == tender_id)).all()
    }
    doc_filter = set(document_ids or [])

    dindex, _ = _build_index_from_persisted_pack(db, tender_id, workspace_id)
    frags = [
        f
        for d in dindex.list_documents()
        if not doc_filter or d.document_id in doc_filter
        for f in dindex.fragments_for_document(d.document_id)
    ]

    dep_index = HyperCoreDependencyIndex(tender_id)
    dep_index.build(fragments=frags, technical_requirements=[], commercial_conditions=[])

    raw_hits = dep_index.search_fts(query=query, limit=limit * 2) if query.strip() else []
    results: list[dict[str, Any]] = []
    citations: list[CopilotCitation] = []
    seen_frag_ids: set[str] = set()

    frag_lookup = {f.fragment_id: f for f in frags}
    db_frag_bbox = {
        row.id: row.bbox_json
        for row in db.scalars(select(DocumentFragment).where(DocumentFragment.tender_pack_id == tender_id)).all()
    }

    for hit in raw_hits:
        fid = hit.item_id if hit.item_kind == "fragment" else hit.item_id
        frag = frag_lookup.get(fid)
        if frag is None or frag.fragment_id in seen_frag_ids:
            continue
        seen_frag_ids.add(frag.fragment_id)
        doc = docs_by_id.get(frag.document_id)
        fname = doc.original_filename if doc else frag.document_id[:8]
        results.append(
            {
                "fragment_id": frag.fragment_id,
                "document_id": frag.document_id,
                "filename": fname,
                "page_number": frag.page_number,
                "sheet_name": frag.sheet_name,
                "cell_range": frag.cell_range,
                "clause_ref": frag.clause_ref,
                "disposition": frag.disposition.value,
                "snippet": hit.snippet,
                "text": frag.original_text[:600],
            }
        )
        citations.append(
            CopilotCitation(
                fragment_id=frag.fragment_id,
                document_id=frag.document_id,
                original_filename=fname,
                page_number=frag.page_number,
                sheet_name=frag.sheet_name,
                cell_range=frag.cell_range,
                clause_ref=frag.clause_ref,
                bbox_json=db_frag_bbox.get(frag.fragment_id),
                excerpt=frag.original_text[:280],
                fact_kind="extracted_fact",
            )
        )
        if len(results) >= limit:
            break

    # Token overlap fallback when FTS syntax matches few/zero tokens
    if len(results) < max(3, limit // 2) and query.strip():
        q_tokens = [tok.lower() for tok in query.split() if len(tok) >= 3]
        scored: list[tuple[int, Any]] = []
        for frag in frags:
            if frag.fragment_id in seen_frag_ids:
                continue
            low = frag.original_text.lower()
            score = sum(1 for tok in q_tokens if tok in low)
            if score > 0:
                scored.append((score, frag))
        scored.sort(key=lambda item: (-item[0], item[1].page_number or 0))
        for _score, frag in scored[: limit - len(results)]:
            seen_frag_ids.add(frag.fragment_id)
            doc = docs_by_id.get(frag.document_id)
            fname = doc.original_filename if doc else frag.document_id[:8]
            results.append(
                {
                    "fragment_id": frag.fragment_id,
                    "document_id": frag.document_id,
                    "filename": fname,
                    "page_number": frag.page_number,
                    "sheet_name": frag.sheet_name,
                    "cell_range": frag.cell_range,
                    "clause_ref": frag.clause_ref,
                    "disposition": frag.disposition.value,
                    "snippet": frag.original_text[:220],
                    "text": frag.original_text[:600],
                }
            )
            citations.append(
                CopilotCitation(
                    fragment_id=frag.fragment_id,
                    document_id=frag.document_id,
                    original_filename=fname,
                    page_number=frag.page_number,
                    sheet_name=frag.sheet_name,
                    cell_range=frag.cell_range,
                    clause_ref=frag.clause_ref,
                    bbox_json=db_frag_bbox.get(frag.fragment_id),
                    excerpt=frag.original_text[:280],
                    fact_kind="extracted_fact",
                )
            )

    return results, citations
