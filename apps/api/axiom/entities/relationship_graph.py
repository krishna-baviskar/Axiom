"""NetworkX + relational persisted relationship graph across documents, fragments, entities, requirements, and decisions."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

import networkx as nx
from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from axiom.persistence.models import Relationship


class RelationType(StrEnum):
    DOCUMENT_CONTAINS_FRAGMENT = "document_contains_fragment"
    FRAGMENT_SUPPORTS_REQUIREMENT = "fragment_supports_requirement"
    REQUIREMENT_APPLIES_TO_PUMP = "requirement_applies_to_pump"
    PUMP_REFERENCED_BY_BOQ_ROW = "pump_referenced_by_boq_row"
    REQUIREMENT_DEPENDS_ON_ANNEXURE = "requirement_depends_on_annexure"
    AMENDMENT_SUPERSEDES_REQUIREMENT = "amendment_supersedes_requirement"
    REQUIREMENT_CONFLICTS_WITH_REQUIREMENT = "requirement_conflicts_with_requirement"
    CALCULATION_DEPENDS_ON_REQUIREMENT = "calculation_depends_on_requirement"
    REQUIREMENT_APPLIES_UNDER_CONDITION = "requirement_applies_under_condition"
    HUMAN_DECISION_RESOLVES_AMBIGUITY = "human_decision_resolves_ambiguity"


@dataclass(frozen=True, slots=True)
class GraphEdgeRecord:
    source_type: str
    source_id: str
    target_type: str
    target_id: str
    relation_type: RelationType
    confidence: float = 1.0
    metadata: dict[str, Any] = field(default_factory=dict)


class TenderRelationshipGraph:
    """In-memory NetworkX MultiDiGraph synchronized deterministically to relational `relationships`."""

    def __init__(self) -> None:
        self._graph = nx.MultiDiGraph()
        self._edges: list[GraphEdgeRecord] = []

    def add_edge(self, edge: GraphEdgeRecord) -> None:
        self._graph.add_node(edge.source_id, node_type=edge.source_type)
        self._graph.add_node(edge.target_id, node_type=edge.target_type)
        self._graph.add_edge(
            edge.source_id,
            edge.target_id,
            key=edge.relation_type.value,
            relation_type=edge.relation_type.value,
            confidence=edge.confidence,
            metadata=edge.metadata,
        )
        self._edges.append(edge)

    @property
    def edges(self) -> list[GraphEdgeRecord]:
        return sorted(
            self._edges,
            key=lambda e: (e.relation_type.value, e.source_id, e.target_id),
        )

    @property
    def nx_graph(self) -> nx.MultiDiGraph:
        return self._graph

    def downstream_dependents(self, node_id: str) -> list[str]:
        if node_id not in self._graph:
            return []
        return sorted(nx.descendants(self._graph, node_id))

    def neighborhood(self, node_id: str, depth: int = 1) -> dict[str, Any]:
        if node_id not in self._graph:
            return {"center": node_id, "nodes": [], "edges": []}

        undirected = self._graph.to_undirected(as_view=True)
        lengths = nx.single_source_shortest_path_length(undirected, node_id, cutoff=max(1, depth))
        sub_nodes = sorted(lengths.keys())
        sub = self._graph.subgraph(sub_nodes)

        nodes_out = [
            {"id": nid, "node_type": self._graph.nodes[nid].get("node_type", "unknown"), "distance": lengths[nid]}
            for nid in sub_nodes
        ]
        edges_out = [
            {
                "source_id": u,
                "target_id": v,
                "relation_type": data.get("relation_type", key),
                "confidence": data.get("confidence", 1.0),
                "metadata": data.get("metadata", {}),
            }
            for u, v, key, data in sorted(sub.edges(keys=True, data=True), key=lambda x: (x[0], x[1], str(x[2])))
        ]
        return {"center": node_id, "nodes": nodes_out, "edges": edges_out}

    def persist(self, session: Session, *, workspace_id: str, tender_pack_id: str) -> int:
        session.execute(delete(Relationship).where(Relationship.tender_pack_id == tender_pack_id))
        session.flush()
        count = 0
        for edge in self.edges:
            session.add(
                Relationship(
                    id=str(
                        uuid.uuid5(
                            uuid.NAMESPACE_URL,
                            f"{tender_pack_id}:{edge.relation_type.value}:{edge.source_id}:{edge.target_id}:{count}",
                        )
                    ),
                    workspace_id=workspace_id,
                    tender_pack_id=tender_pack_id,
                    source_type=edge.source_type,
                    source_id=edge.source_id,
                    target_type=edge.target_type,
                    target_id=edge.target_id,
                    relation_type=edge.relation_type.value,
                    metadata_json=edge.metadata,
                    confidence=edge.confidence,
                )
            )
            count += 1
        return count


def load_graph_from_db(session: Session, tender_pack_id: str) -> TenderRelationshipGraph:
    """Rehydrate a NetworkX relationship graph from relational `relationships` rows."""
    graph = TenderRelationshipGraph()
    rows = session.scalars(
        select(Relationship)
        .where(Relationship.tender_pack_id == tender_pack_id)
        .order_by(Relationship.relation_type.asc(), Relationship.source_id.asc(), Relationship.target_id.asc())
    ).all()
    for r in rows:
        try:
            rel_enum = RelationType(r.relation_type)
        except ValueError:
            continue
        graph.add_edge(
            GraphEdgeRecord(
                source_type=r.source_type,
                source_id=r.source_id,
                target_type=r.target_type,
                target_id=r.target_id,
                relation_type=rel_enum,
                confidence=r.confidence,
                metadata=r.metadata_json or {},
            )
        )
    return graph


def query_persisted_edges_paginated(
    session: Session,
    tender_pack_id: str,
    *,
    node_id: str | None = None,
    relation_type: str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> tuple[list[Relationship], int]:
    from sqlalchemy import func

    stmt = select(Relationship).where(Relationship.tender_pack_id == tender_pack_id)
    if node_id:
        stmt = stmt.where(or_(Relationship.source_id == node_id, Relationship.target_id == node_id))
    if relation_type:
        stmt = stmt.where(Relationship.relation_type == relation_type)
    stmt = stmt.order_by(Relationship.relation_type.asc(), Relationship.source_id.asc(), Relationship.target_id.asc())
    total = int(session.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = list(session.scalars(stmt.offset((page - 1) * page_size).limit(page_size)).all())
    return rows, total
