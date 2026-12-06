"""Phase 19 Hybrid Document, Structured & Graph Retrieval with Revision Caching & Parent Expansion."""

from __future__ import annotations

import hashlib
import re
import threading
from collections import OrderedDict, defaultdict
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from axiom.copilot.models import CopilotCitation
from axiom.documents.coordinates import CellRangeRef, DocumentCoordinate, TextSpanOffset
from axiom.documents.fragments import CanonicalFragment, FragmentDisposition, FragmentType
from axiom.entities.models import PumpEntityModel, PumpLifecycleClass
from axiom.hypercore.dependency_index import HyperCoreDependencyIndex
from axiom.persistence.models import (
    Document,
    DocumentFragment,
    EvidenceReference,
    PumpEntity,
    Relationship,
    Requirement,
)
from axiom.compliance.models import CommercialCategory, CommercialConditionModel
from axiom.requirements.evidence import ExtractionMethod
from axiom.requirements.models import (
    ComparisonOperator,
    EvidenceRef,
    ParameterValueType,
    RequirementCategory,
    TechnicalRequirementIR,
)
from axiom.requirements.statuses import EffectiveState

_SYNONYM_EXPANSIONS: dict[str, tuple[str, ...]] = {
    "head": ("tdh", "total dynamic head", "discharge head", "delivery head"),
    "tdh": ("head", "total dynamic head", "meters"),
    "power": ("motor", "kw", "bhp", "hp", "shaft power", "absorbed power", "driver rating"),
    "motor": ("kw", "power", "driver", "efficiency", "frame"),
    "flow": ("capacity", "discharge", "m3/h", "gpm", "lps", "rated flow"),
    "npsh": ("npshr", "npsha", "cavitation", "suction head"),
    "material": ("moc", "casing", "impeller", "shaft", "ss316", "ss304", "cf8m", "duplex"),
    "emd": ("earnest money deposit", "bid bond", "bid security"),
    "pbg": ("performance bank guarantee", "performance security"),
    "ld": ("liquidated damages", "delay penalty"),
    "documents": ("mandatory document", "annexure", "certificate", "checklist", "enclosure", "bid submission"),
    "deadline": ("submission date", "closing date", "due date", "opening date", "validity"),
    "missing": ("not stated", "unresolved", "to be furnished", "tbd"),
}

_MAX_CACHED_INDEXES = 12
_CACHE_LOCK = threading.RLock()
_INDEX_CACHE: OrderedDict[str, _CachedTenderRetrievalIndex] = OrderedDict()


@dataclass
class _CachedTenderRetrievalIndex:
    signature: str
    lock: threading.RLock
    index: HyperCoreDependencyIndex
    docs_by_id: dict[str, Document]
    frags_by_id: dict[str, DocumentFragment]
    frags_by_doc_page: dict[tuple[str, int], list[DocumentFragment]]
    reqs_by_id: dict[str, Requirement]
    pumps_by_id: dict[str, PumpEntity]
    ev_by_req: dict[str, list[EvidenceReference]]
    ev_by_frag: dict[str, list[EvidenceReference]]
    superseded_doc_ids: set[str]
    superseded_frag_ids: set[str]


@dataclass(slots=True)
class RetrievedHit:
    item_kind: str
    item_id: str
    document_id: str | None
    fragment_id: str | None
    requirement_id: str | None
    entity_id: str | None
    original_filename: str
    page_number: int | None
    sheet_name: str | None
    cell_range: str | None
    clause_ref: str | None
    section_path: str | None
    excerpt: str
    surrounding_context: str = ""
    score: float = 0.0
    effective_status: str = "effective"
    document_role: str = "unknown"
    version_label: str = "base"
    authority_rank: int = 50
    related_items: list[str] = field(default_factory=list)


def invalidate_retrieval_cache(tender_id: str | None = None) -> None:
    """Clear cached FTS5 retrieval indices when tender data changes."""
    with _CACHE_LOCK:
        if tender_id is None:
            for entry in _INDEX_CACHE.values():
                try:
                    entry.index.close()
                except Exception:
                    pass
            _INDEX_CACHE.clear()
        else:
            entry = _INDEX_CACHE.pop(tender_id, None)
            if entry is not None:
                try:
                    entry.index.close()
                except Exception:
                    pass


def _map_frag_type(raw_type: str) -> FragmentType:
    low = (raw_type or "").lower()
    try:
        return FragmentType(low)
    except Exception:
        pass
    mapping = {
        "spreadsheet_cell": FragmentType.TABLE_CELL,
        "ocr_block": FragmentType.CALLOUT,
        "drawing_text": FragmentType.DRAWING_NOTE,
        "caption": FragmentType.TABLE_CAPTION,
    }
    return mapping.get(low, FragmentType.PARAGRAPH)


def _map_frag_disp(raw_disp: str) -> FragmentDisposition:
    low = (raw_disp or "").lower()
    try:
        return FragmentDisposition(low)
    except Exception:
        return FragmentDisposition.UNRESOLVED


def _to_cell_range_ref(frag: DocumentFragment | None) -> CellRangeRef | None:
    if frag is None or not frag.cell_ref:
        return None
    a1 = frag.cell_ref.strip()
    m = re.match(r"([A-Za-z]+)(\d+)", a1)
    row = int(m.group(2)) if m else 1
    col = 1
    if m:
        for ch in m.group(1).upper():
            col = col * 26 + (ord(ch) - ord("A") + 1)
    return CellRangeRef(
        sheet_name=frag.sheet_name or "Sheet1",
        start_row=max(1, row),
        start_col=max(1, col),
        end_row=max(1, row),
        end_col=max(1, col),
        a1_notation=a1,
    )


def _map_lifecycle(raw: str) -> PumpLifecycleClass:
    try:
        return PumpLifecycleClass(raw)
    except Exception:
        return PumpLifecycleClass.NEW_EQUIPMENT


def _map_req_cat(domain: str) -> RequirementCategory:
    mapping = {
        "hydraulic": RequirementCategory.HYDRAULIC,
        "fluid_properties": RequirementCategory.FLUID_PROPERTIES,
        "mechanical": RequirementCategory.MECHANICAL,
        "materials": RequirementCategory.MATERIALS,
        "sealing": RequirementCategory.SEALING_AUXILIARIES,
        "sealing_auxiliaries": RequirementCategory.SEALING_AUXILIARIES,
        "electrical": RequirementCategory.DRIVER_ELECTRICAL,
        "driver_electrical": RequirementCategory.DRIVER_ELECTRICAL,
        "instrumentation": RequirementCategory.INSTRUMENTATION_CONTROLS,
        "testing": RequirementCategory.TESTING_INSPECTION,
        "documentation": RequirementCategory.DOCUMENTATION,
        "commercial": RequirementCategory.COMMERCIAL,
        "eligibility": RequirementCategory.ELIGIBILITY,
        "service": RequirementCategory.SERVICE,
    }
    return mapping.get((domain or "").lower(), RequirementCategory.UNUSUAL_BESPOKE)


def _map_comm_cat(param_key: str) -> CommercialCategory:
    low = (param_key or "").lower()
    if "emd" in low or "bid_bond" in low or "earnest" in low:
        return CommercialCategory.BID_BOND_EMD
    if "pbg" in low or "performance" in low:
        return CommercialCategory.PERFORMANCE_SECURITY
    if "payment" in low:
        return CommercialCategory.PAYMENT_TERMS
    if "delivery" in low or "deadline" in low:
        return CommercialCategory.DELIVERY_SCHEDULE
    if "liquidated" in low or low == "ld":
        return CommercialCategory.LIQUIDATED_DAMAGES
    if "warranty" in low:
        return CommercialCategory.WARRANTY_DEFECT_LIABILITY
    if "turnover" in low or "financial" in low:
        return CommercialCategory.FINANCIAL_ELIGIBILITY
    if "experience" in low:
        return CommercialCategory.TECHNICAL_EXPERIENCE
    return CommercialCategory.ARBITRARY_CUSTOM


def _compute_signature(db: Session, tender_id: str) -> str:
    doc_cnt = db.scalar(select(func.count(Document.id)).where(Document.tender_pack_id == tender_id)) or 0
    frag_cnt = db.scalar(select(func.count(DocumentFragment.id)).where(DocumentFragment.tender_pack_id == tender_id)) or 0
    req_cnt = db.scalar(select(func.count(Requirement.id)).where(Requirement.tender_pack_id == tender_id)) or 0
    pump_cnt = db.scalar(select(func.count(PumpEntity.id)).where(PumpEntity.tender_pack_id == tender_id)) or 0
    rev_max = db.scalar(select(func.max(Requirement.current_revision_num)).where(Requirement.tender_pack_id == tender_id)) or 0
    upd_max = db.scalar(select(func.max(Requirement.updated_at)).where(Requirement.tender_pack_id == tender_id))
    return f"{tender_id}:{doc_cnt}:{frag_cnt}:{req_cnt}:{pump_cnt}:{rev_max}:{upd_max}"


def load_persisted_domain_models(
    db: Session,
    tender_id: str,
) -> tuple[
    list[PumpEntityModel],
    list[TechnicalRequirementIR],
    list[CommercialConditionModel],
    dict[str, Document],
    dict[str, DocumentFragment],
    dict[str, Requirement],
    dict[str, PumpEntity],
    dict[str, list[EvidenceReference]],
    dict[str, list[EvidenceReference]],
]:
    """Load persisted SQLAlchemy tender entities cleanly into canonical domain IR bundles."""
    docs = list(db.scalars(select(Document).where(Document.tender_pack_id == tender_id)).all())
    frags = list(
        db.scalars(
            select(DocumentFragment)
            .where(DocumentFragment.tender_pack_id == tender_id)
            .order_by(DocumentFragment.document_id, DocumentFragment.page_number, DocumentFragment.created_at)
        ).all()
    )
    pumps = list(db.scalars(select(PumpEntity).where(PumpEntity.tender_pack_id == tender_id)).all())
    reqs = list(db.scalars(select(Requirement).where(Requirement.tender_pack_id == tender_id)).all())
    evs = list(db.scalars(select(EvidenceReference).where(EvidenceReference.tender_pack_id == tender_id)).all())

    docs_by_id = {d.id: d for d in docs}
    frags_by_id = {f.id: f for f in frags}
    reqs_by_id = {r.id: r for r in reqs}
    pumps_by_id = {p.id: p for p in pumps}
    ev_by_req: dict[str, list[EvidenceReference]] = defaultdict(list)
    ev_by_frag: dict[str, list[EvidenceReference]] = defaultdict(list)
    for ev in evs:
        ev_by_req[ev.requirement_id].append(ev)
        ev_by_frag[ev.fragment_id].append(ev)

    c_pumps: list[PumpEntityModel] = []
    for p in pumps:
        c_pumps.append(
            PumpEntityModel(
                pump_id=p.id,
                tender_id=p.tender_pack_id,
                original_names=[n for n in [p.service_name or "", p.pump_type or ""] if n],
                aliases=list(p.aliases_json or []),
                equipment_tags=[p.primary_tag],
                pump_family=p.pump_type,
                lifecycle_classification=_map_lifecycle(p.lifecycle_class),
                lifecycle_rationale=p.lifecycle_rationale,
            )
        )

    c_reqs: list[TechnicalRequirementIR] = []
    c_comms: list[CommercialConditionModel] = []
    for r in reqs:
        ev_refs = [
            EvidenceRef(
                evidence_id=e.id,
                source_fragment_id=e.fragment_id,
                document_id=e.document_id,
                coordinate=DocumentCoordinate(
                    document_id=e.document_id,
                    page_number=max(1, int(frags_by_id[e.fragment_id].page_number)) if e.fragment_id in frags_by_id else 1,
                    sheet_name=frags_by_id[e.fragment_id].sheet_name if e.fragment_id in frags_by_id else None,
                    cell_range=_to_cell_range_ref(frags_by_id.get(e.fragment_id)),
                    section_path=frags_by_id[e.fragment_id].section_path if e.fragment_id in frags_by_id else None,
                    clause_ref=frags_by_id[e.fragment_id].clause_ref if e.fragment_id in frags_by_id else None,
                ),
                text_span=TextSpanOffset(char_start=0, char_end=max(1, len(e.quoted_excerpt or r.original_wording))),
                exact_supporting_text=e.quoted_excerpt or r.original_wording,
                extraction_method=(
                    ExtractionMethod.AI_STRUCTURED
                    if r.extraction_method == "ai"
                    else ExtractionMethod.RULES_DETERMINISTIC
                ),
                source_content_hash=(
                    frags_by_id[e.fragment_id].sha256
                    if e.fragment_id in frags_by_id and frags_by_id[e.fragment_id].sha256
                    else r.semantic_fingerprint
                ),
                authority_rank=e.authority_rank,
                weight=e.weight,
            )
            for e in ev_by_req.get(r.id, [])
        ]
        eff_state = (
            EffectiveState.SUPERSEDED
            if r.effective_status == "superseded"
            else (EffectiveState.EXCLUDED if r.effective_status == "excluded" else EffectiveState.EFFECTIVE)
        )
        if r.domain == "commercial":
            c_comms.append(
                CommercialConditionModel(
                    condition_id=r.id,
                    tender_id=r.tender_pack_id,
                    category=_map_comm_cat(r.parameter_key),
                    custom_category_label=r.parameter_label,
                    original_obligation=f"{r.parameter_label}: {r.original_value} {r.original_unit or ''} — {r.original_wording}".strip(),
                    responsible_party="bidder",
                    required_action=r.original_value or r.parameter_label,
                    criticality_reason="Persisted tender commercial requirement",
                    threshold=r.original_value,
                    measurement_unit=r.original_unit,
                    evidence=ev_refs,
                    effective_state=eff_state,
                )
            )
        else:
            c_reqs.append(
                TechnicalRequirementIR(
                    requirement_id=r.id,
                    tender_id=r.tender_pack_id,
                    associated_pump_id=r.entity_id,
                    project_scope="pump" if r.entity_id else "project_wide",
                    category=_map_req_cat(r.domain),
                    canonical_parameter_name=r.parameter_key or r.parameter_label,
                    original_wording=r.original_wording,
                    original_value=r.original_value,
                    original_unit=r.original_unit,
                    normalized_unit=r.normalized_unit,
                    value_type=ParameterValueType.SCALAR,
                    comparison_operator=ComparisonOperator.EQ,
                    evidence_references=ev_refs,
                    effective_state=eff_state,
                    current_revision_num=r.current_revision_num,
                    semantic_fingerprint=r.semantic_fingerprint,
                )
            )
    return (
        c_pumps,
        c_reqs,
        c_comms,
        docs_by_id,
        frags_by_id,
        reqs_by_id,
        pumps_by_id,
        ev_by_req,
        ev_by_frag,
    )


def _get_or_build_cached_index(db: Session, tender_id: str) -> _CachedTenderRetrievalIndex:
    sig = _compute_signature(db, tender_id)
    with _CACHE_LOCK:
        cached = _INDEX_CACHE.get(tender_id)
        if cached is not None and cached.signature == sig:
            _INDEX_CACHE.move_to_end(tender_id)
            return cached

    (
        c_pumps,
        c_reqs,
        c_comms,
        docs_by_id,
        frags_by_id,
        reqs_by_id,
        pumps_by_id,
        ev_by_req,
        ev_by_frag,
    ) = load_persisted_domain_models(db, tender_id)

    frags = list(frags_by_id.values())
    docs = list(docs_by_id.values())
    frags_by_doc_page: dict[tuple[str, int], list[DocumentFragment]] = defaultdict(list)
    for f in frags:
        frags_by_doc_page[(f.document_id, f.page_number)].append(f)

    fully_superseded_docs: set[str] = {
        d.id for d in docs if d.status == "superseded"
    }
    superseded_doc_ids: set[str] = {
        d.supersedes_document_id
        for d in docs
        if d.supersedes_document_id and d.document_role not in {"corrigendum", "addendum", "clarification"}
    } | fully_superseded_docs
    superseded_frag_ids: set[str] = set()
    for f in frags:
        if f.document_id in superseded_doc_ids or f.disposition == "superseded":
            superseded_frag_ids.add(f.id)
        else:
            linked_evs = ev_by_frag.get(f.id, [])
            if linked_evs and all(
                (reqs_by_id.get(e.requirement_id) is not None and reqs_by_id[e.requirement_id].effective_status == "superseded")
                for e in linked_evs
            ):
                superseded_frag_ids.add(f.id)

    c_frags: list[CanonicalFragment] = []
    for idx_i, f in enumerate(frags):
        hierarchy = [p.strip() for p in (f.section_path or "").split(">") if p.strip()]
        c_frags.append(
            CanonicalFragment(
                fragment_id=f.id,
                document_id=f.document_id,
                tender_pack_id=f.tender_pack_id,
                workspace_id=f.workspace_id,
                page_number=max(1, int(f.page_number or 1)),
                sheet_name=f.sheet_name,
                cell_range=_to_cell_range_ref(f),
                bbox=None,
                text_offsets=TextSpanOffset(char_start=0, char_end=max(0, len(f.raw_text))),
                original_text=f.raw_text,
                normalized_text=f.normalized_text or f.raw_text,
                reading_order=idx_i,
                heading_hierarchy=hierarchy,
                associated_table_headers=[f.sheet_name] if f.sheet_name else [],
                fragment_type=_map_frag_type(f.fragment_type),
                clause_ref=f.clause_ref,
                disposition_status=_map_frag_disp(f.disposition),
                content_hash=f.sha256 or hashlib.sha256(f.raw_text.encode("utf-8", errors="ignore")).hexdigest(),
            )
        )

    dindex = HyperCoreDependencyIndex(tender_pack_id=tender_id)
    dindex.build_index(
        fragments=c_frags,
        pumps=c_pumps,
        technical_requirements=c_reqs,
        commercial_conditions=c_comms,
    )

    entry = _CachedTenderRetrievalIndex(
        signature=sig,
        lock=threading.RLock(),
        index=dindex,
        docs_by_id=docs_by_id,
        frags_by_id=frags_by_id,
        frags_by_doc_page=frags_by_doc_page,
        reqs_by_id=reqs_by_id,
        pumps_by_id=pumps_by_id,
        ev_by_req=ev_by_req,
        ev_by_frag=ev_by_frag,
        superseded_doc_ids=superseded_doc_ids,
        superseded_frag_ids=superseded_frag_ids,
    )

    with _CACHE_LOCK:
        old = _INDEX_CACHE.get(tender_id)
        if old is not None and old is not entry:
            try:
                old.index.close()
            except Exception:
                pass
        _INDEX_CACHE[tender_id] = entry
        _INDEX_CACHE.move_to_end(tender_id)
        while len(_INDEX_CACHE) > _MAX_CACHED_INDEXES:
            _, evicted = _INDEX_CACHE.popitem(last=False)
            try:
                evicted.index.close()
            except Exception:
                pass
    return entry


def _expand_query_terms(query: str) -> str:
    tokens = re.findall(r"[A-Za-z0-9/._-]+", query)
    expanded: list[str] = list(tokens)
    seen = {t.lower() for t in tokens}
    for tok in tokens:
        syns = _SYNONYM_EXPANSIONS.get(tok.lower(), ())
        for s in syns:
            for w in s.split():
                if w.lower() not in seen:
                    expanded.append(w)
                    seen.add(w.lower())
    return " ".join(expanded)


def _surrounding_fragment_text(
    entry: _CachedTenderRetrievalIndex,
    frag: DocumentFragment,
    *,
    max_chars: int = 560,
) -> str:
    """Include section header + adjacent sibling fragments / table header row cleanly."""
    siblings = entry.frags_by_doc_page.get((frag.document_id, frag.page_number), [])
    if not siblings:
        return frag.raw_text[:max_chars]
    pos = -1
    for i, s in enumerate(siblings):
        if s.id == frag.id:
            pos = i
            break
    if pos < 0:
        return frag.raw_text[:max_chars]

    parts: list[str] = []
    if frag.section_path:
        parts.append(f"[Section: {frag.section_path}]")
    # Pull nearest preceding heading or table header row on same sheet/page
    for j in range(pos - 1, max(-1, pos - 4), -1):
        prev = siblings[j]
        if prev.fragment_type in {"heading", "table_row"} or (frag.sheet_name and prev.sheet_name == frag.sheet_name):
            parts.append(prev.raw_text[:180])
            break
    parts.append(frag.raw_text[:280])
    if pos + 1 < len(siblings):
        nxt = siblings[pos + 1]
        if nxt.sheet_name == frag.sheet_name or nxt.section_path == frag.section_path:
            parts.append(nxt.raw_text[:160])
    return " | ".join(p for p in parts if p)[:max_chars]


def _graph_neighbors(
    db: Session,
    *,
    tender_id: str,
    target_ids: list[str],
    entry: _CachedTenderRetrievalIndex,
) -> list[str]:
    if not target_ids:
        return []
    rels = list(
        db.scalars(
            select(Relationship)
            .where(Relationship.tender_pack_id == tender_id)
            .where((Relationship.source_id.in_(target_ids)) | (Relationship.target_id.in_(target_ids)))
            .limit(12)
        ).all()
    )
    notes: list[str] = []
    for rel in rels:
        other_id = rel.target_id if rel.source_id in target_ids else rel.source_id
        other_label = other_id[:8]
        if other_id in entry.pumps_by_id:
            other_label = f"Pump {entry.pumps_by_id[other_id].primary_tag}"
        elif other_id in entry.reqs_by_id:
            r = entry.reqs_by_id[other_id]
            other_label = f"{r.parameter_label}={r.original_value}"
        elif other_id in entry.docs_by_id:
            other_label = entry.docs_by_id[other_id].original_filename
        notes.append(f"{rel.relation_type} -> {other_label}")
    return list(dict.fromkeys(notes))[:5]


def hybrid_search_tender(
    db: Session,
    *,
    tender_id: str,
    query: str,
    limit: int = 10,
    include_superseded: bool = False,
    target_document_id: str | None = None,
    document_ids: list[str] | None = None,
    target_entity_id: str | None = None,
) -> tuple[list[RetrievedHit], list[CopilotCitation]]:
    """Run cached FTS5 + synonym + fuzzy fallback + parent/table expansion + graph enrichment."""
    entry = _get_or_build_cached_index(db, tender_id)
    expanded_q = _expand_query_terms(query)
    raw_hits: list[Any] = []
    allowed_docs = set(document_ids or [])
    if target_document_id:
        allowed_docs.add(target_document_id)

    with entry.lock:
        for q_try in (query, expanded_q):
            for kind in ("requirement", "commercial", "fragment", "pump"):
                raw_hits.extend(entry.index.search_fts(q_try, limit=max(limit * 2, 16), item_kind=kind))

    seen_keys: set[tuple[str, str]] = set()
    scored_hits: list[RetrievedHit] = []

    def _add_fragment_hit(f: DocumentFragment, score: float, kind: str = "fragment", req: Requirement | None = None) -> None:
        key = (f.id, req.id if req else "")
        if key in seen_keys:
            return
        if allowed_docs and f.document_id not in allowed_docs:
            return
        if req and target_entity_id and req.entity_id and req.entity_id != target_entity_id:
            return

        doc = entry.docs_by_id.get(f.document_id)
        is_sup = (f.id in entry.superseded_frag_ids) or (req is not None and req.effective_status == "superseded")
        if is_sup and not include_superseded:
            return

        seen_keys.add(key)
        auth_rank = doc.authority_rank if doc else 50
        role = doc.document_role if doc else "unknown"
        ver = doc.version_label if doc else "base"
        # Boost effective higher-authority amendment clauses cleanly
        rank_score = score + (0.4 if not is_sup else -1.5) + (auth_rank / 200.0)
        if req is not None:
            rank_score += 0.35
        if doc and doc.document_role in {"corrigendum", "addendum", "clarification"}:
            rank_score += 0.25

        surr = _surrounding_fragment_text(entry, f)
        scored_hits.append(
            RetrievedHit(
                item_kind=kind,
                item_id=req.id if req else f.id,
                document_id=f.document_id,
                fragment_id=f.id,
                requirement_id=req.id if req else None,
                entity_id=req.entity_id if req else None,
                original_filename=doc.original_filename if doc else f"doc-{f.document_id[:8]}",
                page_number=f.page_number,
                sheet_name=f.sheet_name,
                cell_range=f.cell_ref,
                clause_ref=f.clause_ref,
                section_path=f.section_path,
                excerpt=(req.original_wording if req else f.raw_text)[:360],
                surrounding_context=surr,
                score=rank_score,
                effective_status="superseded" if is_sup else "effective",
                document_role=role,
                version_label=ver,
                authority_rank=auth_rank,
            )
        )

    for h in raw_hits:
        bm25_boost = max(0.1, 2.0 - min(abs(float(h.bm25_score)), 20.0) / 10.0)
        if h.item_kind == "fragment":
            frag = entry.frags_by_id.get(h.item_id)
            if frag is not None:
                linked_evs = entry.ev_by_frag.get(frag.id, [])
                linked_req = entry.reqs_by_id.get(linked_evs[0].requirement_id) if linked_evs else None
                _add_fragment_hit(frag, bm25_boost, "fragment", linked_req)
        elif h.item_kind in {"requirement", "commercial"}:
            req = entry.reqs_by_id.get(h.item_id)
            if req is not None:
                evs = entry.ev_by_req.get(req.id, [])
                for ev in evs[:2]:
                    frag = entry.frags_by_id.get(ev.fragment_id)
                    if frag is not None:
                        _add_fragment_hit(frag, bm25_boost + 0.5, h.item_kind, req)
                if not evs:
                    # Unbound requirement still carries value
                    key = ("", req.id)
                    if key not in seen_keys and (include_superseded or req.effective_status != "superseded"):
                        seen_keys.add(key)
                        scored_hits.append(
                            RetrievedHit(
                                item_kind=h.item_kind,
                                item_id=req.id,
                                document_id=None,
                                fragment_id=None,
                                requirement_id=req.id,
                                entity_id=req.entity_id,
                                original_filename="Extracted Requirement DB",
                                page_number=None,
                                sheet_name=None,
                                cell_range=None,
                                clause_ref=None,
                                section_path=None,
                                excerpt=f"{req.parameter_label}: {req.original_value} {req.original_unit or ''} — {req.original_wording}"[:340],
                                surrounding_context=req.original_wording[:340],
                                score=bm25_boost,
                                effective_status=req.effective_status,
                            )
                        )
        elif h.item_kind == "pump":
            pump = entry.pumps_by_id.get(h.item_id)
            if pump is not None:
                for req in entry.reqs_by_id.values():
                    if req.entity_id == pump.id:
                        for ev in entry.ev_by_req.get(req.id, [])[:1]:
                            frag = entry.frags_by_id.get(ev.fragment_id)
                            if frag is not None:
                                _add_fragment_hit(frag, bm25_boost + 0.4, "pump_req", req)

    # Fallback substring/token overlap across persisted fragments if FTS hits sparse (e.g., sheet cells, typos)
    if len(scored_hits) < limit:
        q_tokens = [t.lower() for t in re.findall(r"[A-Za-z0-9-]{2,}", expanded_q)]
        if q_tokens:
            for f in entry.frags_by_id.values():
                if target_document_id and f.document_id != target_document_id:
                    continue
                hay = f"{f.section_path or ''} {f.clause_ref or ''} {f.cell_ref or ''} {f.normalized_text}".lower()
                hits_cnt = sum(1 for tok in q_tokens if tok in hay)
                if hits_cnt > 0:
                    ratio = hits_cnt / max(len(set(q_tokens)), 1)
                    _add_fragment_hit(f, ratio * 1.5, "fallback_fragment")

    scored_hits.sort(key=lambda item: item.score, reverse=True)
    top_hits = scored_hits[:limit]

    # Attach knowledge graph context cleanly for top hits
    for item in top_hits[:5]:
        ids = [x for x in (item.entity_id, item.requirement_id, item.fragment_id, item.document_id) if x]
        item.related_items = _graph_neighbors(db, tender_id=tender_id, target_ids=ids, entry=entry)

    citations: list[CopilotCitation] = []
    seen_cite: set[str] = set()
    for h in top_hits:
        ckey = f"{h.document_id}:{h.fragment_id}:{h.requirement_id}"
        if ckey in seen_cite:
            continue
        seen_cite.add(ckey)
        citations.append(
            CopilotCitation(
                document_id=h.document_id,
                fragment_id=h.fragment_id,
                requirement_id=h.requirement_id,
                original_filename=h.original_filename,
                page_number=h.page_number,
                sheet_name=h.sheet_name,
                cell_range=h.cell_range,
                clause_ref=h.clause_ref,
                excerpt=(h.surrounding_context or h.excerpt)[:320],
                fact_kind="effective_requirement" if h.effective_status == "effective" else "extracted_fact",
            )
        )
    return top_hits, citations


def search_tender_clauses_and_fragments(
    db: Session,
    *,
    tender_id: str,
    query: str,
    workspace_id: str | None = None,
    document_ids: list[str] | None = None,
    limit: int = 8,
    include_superseded: bool = False,
    target_document_id: str | None = None,
    target_entity_id: str | None = None,
) -> tuple[list[dict[str, Any]], list[CopilotCitation]]:
    """Backward-compatible wrapper returning dict hits + citations via hybrid_search_tender."""
    _ = workspace_id
    hits, citations = hybrid_search_tender(
        db,
        tender_id=tender_id,
        query=query,
        limit=limit,
        include_superseded=include_superseded,
        target_document_id=target_document_id,
        document_ids=document_ids,
        target_entity_id=target_entity_id,
    )
    dict_hits = [
        {
            "item_kind": h.item_kind,
            "item_id": h.item_id,
            "document_id": h.document_id,
            "fragment_id": h.fragment_id,
            "requirement_id": h.requirement_id,
            "entity_id": h.entity_id,
            "original_filename": h.original_filename,
            "page_number": h.page_number,
            "sheet_name": h.sheet_name,
            "cell_range": h.cell_range,
            "clause_ref": h.clause_ref,
            "section_path": h.section_path,
            "excerpt": h.excerpt,
            "surrounding_context": h.surrounding_context,
            "score": round(h.score, 4),
            "effective_status": h.effective_status,
            "document_role": h.document_role,
            "version_label": h.version_label,
            "authority_rank": h.authority_rank,
            "related_items": h.related_items,
        }
        for h in hits
    ]
    return dict_hits, citations
