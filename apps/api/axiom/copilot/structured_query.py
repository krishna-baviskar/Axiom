"""Deterministic structured database queries reusing existing repositories (no fuzzy RAG for counts)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from axiom.copilot.models import CopilotCitation
from axiom.persistence.models import (
    Document,
    DocumentFragment,
    EvidenceReference,
    PumpEntity,
    Requirement,
    RequirementRevision,
    TenderPack,
    ValidationFinding,
)
from axiom.persistence.repositories import TenderDataRepository


def build_citations_for_requirement_ids(
    db: Session,
    *,
    tender_id: str,
    requirement_ids: list[str],
    fact_kind: str = "effective_requirement",
    limit: int = 8,
) -> list[CopilotCitation]:
    if not requirement_ids:
        return []
    docs_by_id = {
        d.id: d
        for d in db.scalars(select(Document).where(Document.tender_pack_id == tender_id)).all()
    }
    ev_rows = list(
        db.scalars(
            select(EvidenceReference)
            .where(
                EvidenceReference.tender_pack_id == tender_id,
                EvidenceReference.requirement_id.in_(requirement_ids[:30]),
            )
            .order_by(EvidenceReference.authority_rank.asc())
            .limit(limit)
        ).all()
    )
    frag_ids = [e.fragment_id for e in ev_rows if e.fragment_id]
    frags_by_id = (
        {
            f.id: f
            for f in db.scalars(
                select(DocumentFragment).where(
                    DocumentFragment.tender_pack_id == tender_id,
                    DocumentFragment.id.in_(frag_ids),
                )
            ).all()
        }
        if frag_ids
        else {}
    )
    citations: list[CopilotCitation] = []
    seen: set[str] = set()
    for ev in ev_rows:
        if ev.id in seen:
            continue
        seen.add(ev.id)
        doc = docs_by_id.get(ev.document_id)
        frag = frags_by_id.get(ev.fragment_id)
        citations.append(
            CopilotCitation(
                evidence_id=ev.id,
                requirement_id=ev.requirement_id,
                document_id=ev.document_id,
                fragment_id=ev.fragment_id,
                original_filename=doc.original_filename if doc else f"document:{ev.document_id[:8]}",
                page_number=frag.page_number if frag else None,
                sheet_name=frag.sheet_name if frag else None,
                cell_range=frag.cell_ref if frag else None,
                clause_ref=frag.clause_ref if frag else None,
                bbox_json=frag.bbox_json if frag else None,
                excerpt=(ev.quoted_excerpt or (frag.raw_text[:220] if frag else ""))[:320],
                fact_kind=fact_kind,  # type: ignore[arg-type]
            )
        )
    return citations


def query_pump_quantity_summary(db: Session, *, tender_id: str) -> dict[str, Any]:
    """Deterministic quantity reconciliation separating new requested pumps from existing/dismantle/service/spares."""
    pumps = list(
        db.scalars(
            select(PumpEntity)
            .where(PumpEntity.tender_pack_id == tender_id)
            .order_by(PumpEntity.primary_tag.asc())
        ).all()
    )
    by_lifecycle: dict[str, list[dict[str, Any]]] = {}
    new_tags: list[dict[str, Any]] = []
    excluded_tags: list[dict[str, Any]] = []
    total_new_units = 0

    for p in pumps:
        attr = dict(p.attributes_summary_json or {})
        rq = dict(attr.get("reconciled_quantities") or {})
        row = {
            "pump_id": p.id,
            "primary_tag": p.primary_tag,
            "service_name": p.service_name,
            "lifecycle_class": p.lifecycle_class,
            "quantity_requested": p.quantity_requested,
            "duty_quantity": rq.get("operating_quantity", attr.get("duty_quantity")),
            "standby_quantity": rq.get("standby_quantity", attr.get("standby_quantity")),
            "installation_mentions": rq.get("installation_service_quantity"),
        }
        by_lifecycle.setdefault(p.lifecycle_class, []).append(row)
        if p.lifecycle_class == "new_equipment":
            new_tags.append(row)
            if p.quantity_requested is not None:
                total_new_units += int(p.quantity_requested)
        else:
            excluded_tags.append(row)

    req_ids = list(
        db.scalars(
            select(Requirement.id).where(
                Requirement.tender_pack_id == tender_id,
                Requirement.entity_id.in_([t["pump_id"] for t in new_tags] or ["__none__"]),
                Requirement.parameter_key.in_(["quantity", "duty_quantity", "standby_quantity"]),
            )
        ).all()
    )
    citations = build_citations_for_requirement_ids(
        db, tender_id=tender_id, requirement_ids=req_ids, fact_kind="effective_requirement", limit=6
    )

    return {
        "tender_id": tender_id,
        "requested_tag_count": len(new_tags),
        "total_requested_units": total_new_units,
        "requested_pumps": new_tags,
        "excluded_non_supply_assets": excluded_tags,
        "lifecycle_counts": {k: len(v) for k, v in by_lifecycle.items()},
        "citations": citations,
    }


def query_authorized_tenders(
    db: Session,
    *,
    workspace_id: str,
    search: str | None = None,
    limit: int = 20,
) -> list[dict[str, Any]]:
    repo = TenderDataRepository(db)
    packs, _ = repo.list_tenders(workspace_id=workspace_id, search=search, page=1, page_size=limit)
    out: list[dict[str, Any]] = []
    for p in packs:
        doc_count = repo.count_pack_documents(p.id)
        pump_cnt = int(
            db.scalar(
                select(func.count())
                .select_from(PumpEntity)
                .where(PumpEntity.tender_pack_id == p.id, PumpEntity.lifecycle_class == "new_equipment")
            )
            or 0
        )
        out.append(
            {
                "tender_id": p.id,
                "title": p.title,
                "tender_reference": p.tender_reference,
                "client_name": p.client_name,
                "status": p.status,
                "processing_profile": p.processing_profile,
                "document_count": doc_count,
                "requested_pump_tags": pump_cnt,
                "updated_at": p.updated_at.isoformat() if p.updated_at else None,
            }
        )
    return out
