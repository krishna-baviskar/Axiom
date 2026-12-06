"""Fast $O(1)$ hash, candidate-blocking, reverse-dependency, and SQLite FTS5 indexing engine."""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from dataclasses import dataclass

from axiom.compliance.models import CommercialConditionModel
from axiom.documents.fragments import CanonicalFragment
from axiom.entities.models import PumpEntityModel
from axiom.entities.pump_registry import normalize_tag
from axiom.requirements.models import TechnicalRequirementIR
from axiom.requirements.statuses import EffectiveState


@dataclass(frozen=True, slots=True)
class FtsSearchHit:
    item_id: str
    item_kind: str  # "fragment" | "requirement" | "commercial" | "pump"
    document_id: str
    title_or_param: str
    snippet: str
    bm25_score: float


class HyperCoreDependencyIndex:
    """In-memory O(1) maps + candidate blocks + SQLite FTS5 index avoiding O(N^2) global scans."""

    def __init__(self, *, tender_pack_id: str) -> None:
        self.tender_pack_id = tender_pack_id
        self.fragment_by_id: dict[str, CanonicalFragment] = {}
        self.req_by_id: dict[str, TechnicalRequirementIR] = {}
        self.comm_by_id: dict[str, CommercialConditionModel] = {}
        self.pump_by_id: dict[str, PumpEntityModel] = {}

        # O(1) hash maps
        self.reqs_by_doc_id: dict[str, set[str]] = defaultdict(set)
        self.comm_by_doc_id: dict[str, set[str]] = defaultdict(set)
        self.frags_by_doc_id: dict[str, list[str]] = defaultdict(list)
        self.reqs_by_entity_id: dict[str, set[str]] = defaultdict(set)
        self.reqs_by_fingerprint: dict[str, list[str]] = defaultdict(list)

        # Candidate comparison blocks (avoid O(N^2) pairwise matching)
        self.entity_blocks: dict[str, list[str]] = defaultdict(list)
        self.requirement_blocks: dict[tuple[str, str], list[str]] = defaultdict(list)

        # Reverse dependency graph: source node/req -> affected downstream dependency node IDs
        self.downstream_nodes_by_source: dict[str, set[str]] = defaultdict(set)

        # SQLite FTS5 engine for rapid full-text clause & alias retrieval
        self._fts = sqlite3.connect(":memory:", check_same_thread=False)
        self._fts.execute(
            "CREATE VIRTUAL TABLE fts_entries USING fts5("
            "item_id UNINDEXED, "
            "item_kind UNINDEXED, "
            "document_id UNINDEXED, "
            "title_or_param, "
            "content, "
            "tokenize='porter unicode61'"
            ")"
        )
        self._fts.commit()

    def close(self) -> None:
        self._fts.close()

    def build_index(
        self,
        *,
        fragments: list[CanonicalFragment],
        pumps: list[PumpEntityModel],
        technical_requirements: list[TechnicalRequirementIR],
        commercial_conditions: list[CommercialConditionModel],
    ) -> None:
        """Populate O(1) lookups, candidate blocks, and FTS5 table in linear time O(N)."""
        self._fts.execute("DELETE FROM fts_entries")
        rows_to_insert: list[tuple[str, str, str, str, str]] = []

        for frag in fragments:
            self.fragment_by_id[frag.fragment_id] = frag
            self.frags_by_doc_id[frag.document_id].append(frag.fragment_id)
            rows_to_insert.append(
                (
                    frag.fragment_id,
                    "fragment",
                    frag.document_id,
                    frag.clause_ref or frag.sheet_name or f"page:{frag.page_number}",
                    frag.normalized_text or frag.original_text,
                )
            )

        for pump in pumps:
            self.pump_by_id[pump.pump_id] = pump
            tokens: set[str] = set()
            for tag in pump.equipment_tags:
                nt = normalize_tag(tag)
                if nt:
                    tokens.add(nt[:3])
                    self.entity_blocks[f"tag:{nt}"].append(pump.pump_id)
            for name in pump.original_names:
                for word in name.lower().split():
                    if len(word) >= 3:
                        self.entity_blocks[f"word:{word}"].append(pump.pump_id)
            searchable = " ".join([*pump.equipment_tags, *pump.original_names, pump.pump_family or ""])
            rows_to_insert.append(
                (
                    pump.pump_id,
                    "pump",
                    "",
                    pump.equipment_tags[0] if pump.equipment_tags else (pump.pump_family or "pump"),
                    searchable,
                )
            )

        for req in technical_requirements:
            self.req_by_id[req.requirement_id] = req
            if req.associated_pump_id:
                self.reqs_by_entity_id[req.associated_pump_id].add(req.requirement_id)
            if req.semantic_fingerprint:
                self.reqs_by_fingerprint[req.semantic_fingerprint].append(req.requirement_id)
            unit_key = req.normalized_unit or req.original_unit or ""
            self.requirement_blocks[(req.canonical_parameter_name, unit_key)].append(req.requirement_id)

            doc_ids = {ev.document_id for ev in req.evidence_references}
            for did in doc_ids:
                self.reqs_by_doc_id[did].add(req.requirement_id)
            rows_to_insert.append(
                (
                    req.requirement_id,
                    "requirement",
                    next(iter(doc_ids), ""),
                    req.canonical_parameter_name,
                    f"{req.canonical_parameter_name} {req.original_value} {req.original_unit or ''} {req.original_wording}",
                )
            )

        for cond in commercial_conditions:
            self.comm_by_id[cond.condition_id] = cond
            doc_ids = {ev.document_id for ev in cond.evidence}
            for did in doc_ids:
                self.comm_by_doc_id[did].add(cond.condition_id)
            rows_to_insert.append(
                (
                    cond.condition_id,
                    "commercial",
                    next(iter(doc_ids), ""),
                    cond.category.value,
                    cond.original_obligation,
                )
            )

        self._fts.executemany(
            "INSERT INTO fts_entries (item_id, item_kind, document_id, title_or_param, content) VALUES (?, ?, ?, ?, ?)",
            rows_to_insert,
        )
        self._fts.commit()

    def register_dependency(self, source_id: str, downstream_node_id: str) -> None:
        self.downstream_nodes_by_source[source_id].add(downstream_node_id)

    def candidate_pumps_for_mention(self, mention: str) -> list[PumpEntityModel]:
        """O(1)/bucketed lookup of candidate pumps avoiding O(N^2) global iteration."""
        candidate_ids: set[str] = set()
        nt = normalize_tag(mention)
        if nt and f"tag:{nt}" in self.entity_blocks:
            candidate_ids.update(self.entity_blocks[f"tag:{nt}"])
        for word in mention.lower().split():
            if len(word) >= 3 and f"word:{word}" in self.entity_blocks:
                candidate_ids.update(self.entity_blocks[f"word:{word}"])
        return [self.pump_by_id[pid] for pid in candidate_ids if pid in self.pump_by_id]

    def search_fts(
        self,
        query: str,
        *,
        limit: int = 20,
        item_kind: str | None = None,
    ) -> list[FtsSearchHit]:
        """Sub-millisecond SQLite FTS5 BM25 retrieval (fallback/targeted semantic discovery)."""
        safe_tokens = [
            "".join(ch for ch in tok if ch.isalnum() or ch in {"-", "_"})
            for tok in query.strip().split()
        ]
        safe_tokens = [t for t in safe_tokens if t]
        if not safe_tokens:
            return []
        fts_query = " OR ".join(f'"{t}"' for t in safe_tokens[:10])
        sql = (
            "SELECT item_id, item_kind, document_id, title_or_param, "
            "snippet(fts_entries, 4, '[', ']', '...', 18), bm25(fts_entries) "
            "FROM fts_entries WHERE fts_entries MATCH ?"
        )
        params: list[object] = [fts_query]
        if item_kind:
            sql += " AND item_kind = ?"
            params.append(item_kind)
        sql += " ORDER BY bm25(fts_entries) ASC LIMIT ?"
        params.append(max(1, min(limit, 100)))

        try:
            cursor = self._fts.execute(sql, params)
            rows = cursor.fetchall()
        except sqlite3.OperationalError:
            return []

        return [
            FtsSearchHit(
                item_id=str(r[0]),
                item_kind=str(r[1]),
                document_id=str(r[2]),
                title_or_param=str(r[3]),
                snippet=str(r[4]),
                bm25_score=float(r[5]),
            )
            for r in rows
        ]

    def find_alias_candidates_fallback(self, alias_query: str, *, limit: int = 8) -> list[FtsSearchHit]:
        """Fallback alias/relationship discovery when exact hash buckets yield zero matches."""
        hits = self.search_fts(alias_query, limit=limit, item_kind="pump")
        if hits:
            return hits
        return self.search_fts(alias_query, limit=limit, item_kind="fragment")

    def affected_requirements_for_documents(
        self,
        changed_doc_ids: set[str],
        *,
        include_global_scope: bool = False,
    ) -> tuple[set[str], set[str], set[str]]:
        """Return (affected_req_ids, affected_comm_ids, affected_entity_ids) in O(affected)."""
        if include_global_scope:
            return (
                set(self.req_by_id.keys()),
                set(self.comm_by_id.keys()),
                set(self.pump_by_id.keys()),
            )
        req_ids: set[str] = set()
        comm_ids: set[str] = set()
        ent_ids: set[str] = set()
        for did in changed_doc_ids:
            req_ids.update(self.reqs_by_doc_id.get(did, set()))
            comm_ids.update(self.comm_by_doc_id.get(did, set()))
        for rid in req_ids:
            req = self.req_by_id.get(rid)
            if req and req.associated_pump_id:
                ent_ids.add(req.associated_pump_id)
                req_ids.update(self.reqs_by_entity_id.get(req.associated_pump_id, set()))
        for eid in list(ent_ids):
            for req_id in self.reqs_by_entity_id.get(eid, set()):
                r = self.req_by_id.get(req_id)
                if r and r.effective_state == EffectiveState.EFFECTIVE:
                    req_ids.add(req_id)
        return req_ids, comm_ids, ent_ids
