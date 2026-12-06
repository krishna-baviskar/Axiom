"""Competing-evidence conflict resolution governed strictly by stated PrecedenceGraph."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

from axiom.authority.document_authority import AuthorityDiscoveryResult
from axiom.authority.precedence_graph import PrecedenceGraph
from axiom.compliance.models import CommercialConditionModel
from axiom.documents.document_index import DocumentIndex
from axiom.documents.models import CanonicalDocument
from axiom.entities.relationship_graph import GraphEdgeRecord, RelationType
from axiom.requirements.models import RequirementRevisionRecord, TechnicalRequirementIR
from axiom.requirements.statuses import EffectiveState, ResolutionStatus


@dataclass(frozen=True, slots=True)
class AuthorityConflictFinding:
    finding_type: str  # "unresolved_authority_conflict" | "authority_cycle_conflict"
    severity: str
    title: str
    description: str
    entity_id: str | None
    involved_requirement_ids: list[str]
    minimal_core_descriptions: list[str]


@dataclass(slots=True)
class ConflictResolutionResult:
    resolved_supersessions: int = 0
    unresolved_conflicts: int = 0
    findings: list[AuthorityConflictFinding] = field(default_factory=list)
    edges: list[GraphEdgeRecord] = field(default_factory=list)


def _values_agree(a: TechnicalRequirementIR, b: TechnicalRequirementIR) -> bool:
    if isinstance(a.normalized_value, Decimal) and isinstance(b.normalized_value, Decimal):
        if a.normalized_unit == b.normalized_unit:
            if a.normalized_value == b.normalized_value:
                return True
            denom = max(abs(float(a.normalized_value)), abs(float(b.normalized_value)), 1e-9)
            return abs(float(a.normalized_value) - float(b.normalized_value)) / denom <= 0.005
    return str(a.normalized_value or a.original_value).strip().lower() == str(
        b.normalized_value or b.original_value
    ).strip().lower()


def _governing_doc_for_req(
    req: TechnicalRequirementIR,
    doc_index: DocumentIndex,
    seq_map: dict[str, int],
) -> CanonicalDocument | None:
    docs = [doc_index.get_document(ev.document_id) for ev in req.evidence_references]
    valid = [d for d in docs if d is not None]
    if not valid:
        return None
    return min(
        valid,
        key=lambda d: (
            d.revision_metadata.authority_rank,
            -(seq_map.get(d.document_id) or 0),
            d.original_filename.lower(),
            d.content_hash,
        ),
    )


def _req_sort_key(
    req: TechnicalRequirementIR,
    doc_index: DocumentIndex,
    seq_map: dict[str, int],
) -> tuple[int, int, str, str, str]:
    doc = _governing_doc_for_req(req, doc_index, seq_map)
    if doc is None:
        return (999, 0, "", "", str(req.original_value or ""))
    return (
        doc.revision_metadata.authority_rank,
        -(seq_map.get(doc.document_id) or 0),
        doc.original_filename.lower(),
        doc.content_hash,
        str(req.original_value or ""),
    )


def _comm_sort_key(cond: CommercialConditionModel, doc_index: DocumentIndex) -> tuple[int, str, str, str]:
    doc = doc_index.get_document(cond.evidence[0].document_id) if cond.evidence else None
    if doc is None:
        return (999, "", "", str(cond.threshold or ""))
    return (
        doc.revision_metadata.authority_rank,
        doc.original_filename.lower(),
        doc.content_hash,
        str(cond.threshold or ""),
    )


def resolve_competing_evidence(
    *,
    technical_requirements: list[TechnicalRequirementIR],
    commercial_conditions: list[CommercialConditionModel],
    precedence_graph: PrecedenceGraph,
    authority_discovery: AuthorityDiscoveryResult,
    doc_index: DocumentIndex,
) -> ConflictResolutionResult:
    """Resolve competing requirements where precedence governs, or flag unresolved conflicts explicitly."""
    res = ConflictResolutionResult()
    seq_map = {
        doc_id: meta.amendment_sequence
        for doc_id, meta in authority_discovery.document_metadata.items()
    }

    # Surface precedence cycles immediately as explicit findings
    for cyc in precedence_graph.cycles:
        res.unresolved_conflicts += 1
        res.findings.append(
            AuthorityConflictFinding(
                finding_type="authority_cycle_conflict",
                severity="critical",
                title=f"Contradictory precedence cycle ({' <-> '.join(cyc.cycle_roles)})",
                description=cyc.description,
                entity_id=None,
                involved_requirement_ids=[],
                minimal_core_descriptions=[r.evidence_excerpt for r in cyc.supporting_rules],
            )
        )

    # Group effective technical requirements by (pump_id/scope, parameter_key)
    tech_groups: dict[tuple[str, str], list[TechnicalRequirementIR]] = defaultdict(list)
    for req in technical_requirements:
        if req.effective_state != EffectiveState.EFFECTIVE:
            continue
        scope_key = req.associated_pump_id or req.project_scope
        tech_groups[(scope_key, req.canonical_parameter_name)].append(req)

    for (scope_key, param_key), group in sorted(tech_groups.items()):
        group.sort(key=lambda r: _req_sort_key(r, doc_index, seq_map))
        if len(group) < 2:
            continue
        # Compare deterministic pairs relative to first survivor
        anchor = group[0]
        for other in group[1:]:
            if anchor.effective_state != EffectiveState.EFFECTIVE:
                anchor = other
                continue
            if _values_agree(anchor, other):
                # Corroborate anchor with additional evidence rather than duplicating conflict
                for ev in other.evidence_references:
                    if ev.source_fragment_id not in {e.source_fragment_id for e in anchor.evidence_references}:
                        anchor.evidence_references.append(ev)
                other.effective_state = EffectiveState.SUPERSEDED
                other.resolution_status = ResolutionStatus.VERIFIED
                anchor.resolution_status = ResolutionStatus.VERIFIED
                continue

            doc_a = _governing_doc_for_req(anchor, doc_index, seq_map)
            doc_b = _governing_doc_for_req(other, doc_index, seq_map)
            if doc_a is None or doc_b is None:
                continue

            cmp = precedence_graph.compare_documents(doc_a, doc_b, amendment_sequences=seq_map)
            if cmp == "a_governs":
                winner, loser = anchor, other
                win_doc = doc_a
            elif cmp == "b_governs":
                winner, loser = other, anchor
                win_doc = doc_b
                anchor = winner
            else:
                # Unstated or cyclic precedence -> mark BOTH conflicting, NEVER silently guess!
                anchor.resolution_status = ResolutionStatus.CONFLICTING
                other.resolution_status = ResolutionStatus.CONFLICTING
                res.unresolved_conflicts += 1
                res.findings.append(
                    AuthorityConflictFinding(
                        finding_type="unresolved_authority_conflict" if cmp != "cycle_conflict" else "authority_cycle_conflict",
                        severity="critical",
                        title=f"Unresolved conflict on {param_key} ({doc_a.original_filename} vs {doc_b.original_filename})",
                        description=(
                            f"Competing values '{anchor.original_value} {anchor.original_unit or ''}' vs "
                            f"'{other.original_value} {other.original_unit or ''}' with authority status '{cmp}'."
                        ),
                        entity_id=anchor.associated_pump_id,
                        involved_requirement_ids=[anchor.requirement_id, other.requirement_id],
                        minimal_core_descriptions=[anchor.original_wording[:160], other.original_wording[:160]],
                    )
                )
                res.edges.append(
                    GraphEdgeRecord(
                        source_type="requirement",
                        source_id=anchor.requirement_id,
                        target_type="requirement",
                        target_id=other.requirement_id,
                        relation_type=RelationType.REQUIREMENT_CONFLICTS_WITH_REQUIREMENT,
                        metadata={"authority_status": cmp, "parameter_key": param_key},
                    )
                )
                continue

            # Deterministic precedence supersession
            loser.effective_state = EffectiveState.SUPERSEDED
            loser.resolution_status = ResolutionStatus.SUPERSEDED
            loser.current_revision_num += 1
            loser.revision_history.append(
                RequirementRevisionRecord(
                    revision_num=loser.current_revision_num,
                    source_document_id=win_doc.document_id,
                    source_fragment_id=winner.evidence_references[0].source_fragment_id if winner.evidence_references else None,
                    change_type="superseded",
                    previous_value_summary=f"{loser.original_value} {loser.original_unit or ''}".strip(),
                    new_value_summary=f"{winner.original_value} {winner.original_unit or ''}".strip(),
                    rationale=f"Superseded by governing document '{win_doc.original_filename}' ({win_doc.document_role.value}).",
                )
            )
            winner.resolution_status = ResolutionStatus.VERIFIED
            res.resolved_supersessions += 1
            res.edges.append(
                GraphEdgeRecord(
                    source_type="requirement",
                    source_id=winner.requirement_id,
                    target_type="requirement",
                    target_id=loser.requirement_id,
                    relation_type=RelationType.AMENDMENT_SUPERSEDES_REQUIREMENT,
                    metadata={"governing_document_id": win_doc.document_id},
                )
            )

    # Check competing commercial thresholds on identical category
    comm_groups: dict[str, list[CommercialConditionModel]] = defaultdict(list)
    for cond in commercial_conditions:
        if cond.effective_state == EffectiveState.EFFECTIVE:
            comm_groups[cond.category.value].append(cond)

    for cat_key, cgroup in sorted(comm_groups.items()):
        cgroup.sort(key=lambda c: _comm_sort_key(c, doc_index))
        if len(cgroup) < 2:
            continue
        anchor_c = cgroup[0]
        for other_c in cgroup[1:]:
            if anchor_c.threshold is None or other_c.threshold is None:
                continue
            if str(anchor_c.threshold) == str(other_c.threshold) and anchor_c.measurement_unit == other_c.measurement_unit:
                continue
            doc_a = doc_index.get_document(anchor_c.evidence[0].document_id) if anchor_c.evidence else None
            doc_b = doc_index.get_document(other_c.evidence[0].document_id) if other_c.evidence else None
            if doc_a is None or doc_b is None:
                continue
            cmp = precedence_graph.compare_documents(doc_a, doc_b, amendment_sequences=seq_map)
            if cmp == "a_governs":
                other_c.effective_state = EffectiveState.SUPERSEDED
                other_c.resolution_status = ResolutionStatus.SUPERSEDED
                res.resolved_supersessions += 1
            elif cmp == "b_governs":
                anchor_c.effective_state = EffectiveState.SUPERSEDED
                anchor_c.resolution_status = ResolutionStatus.SUPERSEDED
                anchor_c = other_c
                res.resolved_supersessions += 1
            else:
                anchor_c.resolution_status = ResolutionStatus.CONFLICTING
                other_c.resolution_status = ResolutionStatus.CONFLICTING
                res.unresolved_conflicts += 1
                res.findings.append(
                    AuthorityConflictFinding(
                        finding_type="unresolved_authority_conflict",
                        severity="high",
                        title=f"Unresolved commercial conflict on {cat_key}",
                        description=(
                            f"Competing thresholds '{anchor_c.threshold} {anchor_c.measurement_unit or ''}' vs "
                            f"'{other_c.threshold} {other_c.measurement_unit or ''}' without clear precedence."
                        ),
                        entity_id=None,
                        involved_requirement_ids=[anchor_c.condition_id, other_c.condition_id],
                        minimal_core_descriptions=[
                            anchor_c.original_obligation[:160],
                            other_c.original_obligation[:160],
                        ],
                    )
                )

    return res

