"""NetworkX precedence graph detecting authority order and contradictory cycles."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

import networkx as nx

from axiom.authority.document_authority import AuthorityDiscoveryResult, AuthorityRule
from axiom.documents.models import CanonicalDocument, DocumentRole

AuthorityComparison = Literal["a_governs", "b_governs", "unstated", "cycle_conflict", "same_document"]


@dataclass(frozen=True, slots=True)
class PrecedenceCycleConflict:
    cycle_roles: list[str]
    supporting_rules: list[AuthorityRule]
    description: str


@dataclass(slots=True)
class PrecedenceGraph:
    """Directed precedence graph where an edge A -> B means role A governs over role B."""

    graph: nx.DiGraph = field(default_factory=nx.DiGraph)
    rules: list[AuthorityRule] = field(default_factory=list)
    cycles: list[PrecedenceCycleConflict] = field(default_factory=list)
    roles_in_cycles: set[str] = field(default_factory=set)

    @classmethod
    def from_discovery(cls, discovery: AuthorityDiscoveryResult) -> "PrecedenceGraph":
        g = nx.DiGraph()
        for rule in discovery.rules:
            g.add_edge(
                rule.higher_role.value,
                rule.lower_role.value,
                evidence=rule.evidence_excerpt,
                source_document_id=rule.source_document_id,
            )

        raw_cycles = sorted(nx.simple_cycles(g))
        cycles: list[PrecedenceCycleConflict] = []
        cycle_roles_set: set[str] = set()
        for cyc in raw_cycles:
            cycle_roles_set.update(cyc)
            involved = [
                r
                for r in discovery.rules
                if r.higher_role.value in cyc and r.lower_role.value in cyc
            ]
            cycles.append(
                PrecedenceCycleConflict(
                    cycle_roles=cyc,
                    supporting_rules=involved,
                    description=f"Contradictory document precedence cycle detected: {' -> '.join([*cyc, cyc[0]])}.",
                )
            )

        return cls(
            graph=g,
            rules=list(discovery.rules),
            cycles=cycles,
            roles_in_cycles=cycle_roles_set,
        )

    def compare_documents(
        self,
        doc_a: CanonicalDocument,
        doc_b: CanonicalDocument,
        *,
        amendment_sequences: dict[str, int | None] | None = None,
    ) -> AuthorityComparison:
        """Compare authority between two documents using stated rules & explicit amendment sequence."""
        if doc_a.document_id == doc_b.document_id:
            return "same_document"

        ra = doc_a.document_role.value
        rb = doc_b.document_role.value

        # Cycle check: if both roles sit inside a contradictory precedence cycle, never silently pick!
        if ra in self.roles_in_cycles and rb in self.roles_in_cycles and ra != rb:
            return "cycle_conflict"

        # Explicit directed precedence path between roles
        if ra in self.graph and rb in self.graph and ra != rb:
            a_to_b = nx.has_path(self.graph, ra, rb)
            b_to_a = nx.has_path(self.graph, rb, ra)
            if a_to_b and b_to_a:
                return "cycle_conflict"
            if a_to_b:
                return "a_governs"
            if b_to_a:
                return "b_governs"

        # Explicit numbered amendment/corrigendum sequence governs over non-amendment or earlier amendment
        amend_roles = {
            DocumentRole.CORRIGENDUM.value,
            DocumentRole.ADDENDUM.value,
            DocumentRole.CLARIFICATION_RESPONSE.value,
        }
        seq_map = amendment_sequences or {}
        seq_a = seq_map.get(doc_a.document_id)
        seq_b = seq_map.get(doc_b.document_id)

        if ra in amend_roles and rb not in amend_roles:
            return "a_governs"
        if rb in amend_roles and ra not in amend_roles:
            return "b_governs"
        if ra in amend_roles and rb in amend_roles and seq_a is not None and seq_b is not None and seq_a != seq_b:
            return "a_governs" if seq_a > seq_b else "b_governs"

        # Otherwise precedence between these roles is NOT stated -> surface conflict rather than guessing!
        return "unstated"
