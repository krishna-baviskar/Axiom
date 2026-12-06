"""Deduplicates and validates verified source EvidenceRefs across Copilot tool outputs."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from axiom.copilot.models import CopilotCitation
from axiom.persistence.models import Document, DocumentFragment, EvidenceReference


def resolve_and_filter_citations(
    db: Session,
    *,
    tender_id: str | None,
    workspace_id: str,
    raw_citations: list[CopilotCitation],
    limit: int = 12,
) -> list[CopilotCitation]:
    """Ensure every emitted citation belongs strictly to the active authorized tender/workspace."""
    if not raw_citations or not tender_id:
        return []

    valid_docs = {
        d.id: d
        for d in db.scalars(
            select(Document).where(Document.tender_pack_id == tender_id, Document.workspace_id == workspace_id)
        ).all()
    }
    valid_ev_ids = set(
        db.scalars(
            select(EvidenceReference.id).where(
                EvidenceReference.tender_pack_id == tender_id,
                EvidenceReference.workspace_id == workspace_id,
            )
        ).all()
    )
    valid_frag_ids = set(
        db.scalars(
            select(DocumentFragment.id).where(
                DocumentFragment.tender_pack_id == tender_id,
                DocumentFragment.workspace_id == workspace_id,
            )
        ).all()
    )

    out: list[CopilotCitation] = []
    seen: set[tuple[str | None, str | None, str | None, int | None]] = set()
    for cit in raw_citations:
        if cit.document_id and cit.document_id not in valid_docs:
            continue
        if cit.evidence_id and cit.evidence_id not in valid_ev_ids:
            continue
        if cit.fragment_id and cit.fragment_id not in valid_frag_ids:
            continue
        key = (cit.evidence_id, cit.fragment_id, cit.document_id, cit.page_number)
        if key in seen:
            continue
        seen.add(key)
        doc = valid_docs.get(cit.document_id) if cit.document_id else None
        out.append(
            cit.model_copy(
                update={"original_filename": doc.original_filename if doc else cit.original_filename}
            )
        )
        if len(out) >= limit:
            break
    return out
