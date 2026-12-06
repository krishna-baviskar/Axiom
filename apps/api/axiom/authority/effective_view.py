"""Tender Time Machine reconstructing effective requirements at any selected revision point."""

from __future__ import annotations

from dataclasses import dataclass, field

from axiom.authority.impact_analyzer import ImpactReport, analyze_requirement_impact
from axiom.authority.revision_store import RevisionCheckpoint
from axiom.compliance.models import CommercialConditionModel
from axiom.documents.document_index import DocumentIndex
from axiom.entities.relationship_graph import TenderRelationshipGraph
from axiom.requirements.models import TechnicalRequirementIR


@dataclass(frozen=True, slots=True)
class TimeMachineItem:
    target_id: str
    target_kind: str
    parameter_or_category: str
    affected_scope: str
    effective_value_at_revision: str
    previous_value: str | None
    change_type: str
    supporting_amendment: str
    revision_num: int
    impacted_calculations: list[str]


@dataclass(slots=True)
class EffectiveRevisionView:
    checkpoint_index: int
    revision_num: int
    label: str
    items: list[TimeMachineItem] = field(default_factory=list)
    total_changes_in_checkpoint: int = 0


def build_effective_view_at_revision(
    *,
    technical_requirements: list[TechnicalRequirementIR],
    commercial_conditions: list[CommercialConditionModel],
    checkpoints: list[RevisionCheckpoint],
    doc_index: DocumentIndex,
    graph: TenderRelationshipGraph | None = None,
    checkpoint_index: int | None = None,
) -> EffectiveRevisionView:
    """Reconstruct effective technical and commercial state at a chosen revision checkpoint."""
    if not checkpoints:
        return EffectiveRevisionView(checkpoint_index=0, revision_num=1, label="Base Tender")

    chosen_idx = (len(checkpoints) - 1) if checkpoint_index is None else max(0, min(len(checkpoints) - 1, checkpoint_index))
    chosen_cp = checkpoints[chosen_idx]
    target_rev_num = chosen_cp.deltas[0].revision_num if chosen_cp.deltas else (chosen_idx + 1)

    items: list[TimeMachineItem] = []

    for req in technical_requirements:
        revs_up_to = [r for r in req.revision_history if r.revision_num <= target_rev_num]
        if not revs_up_to:
            continue
        latest = max(revs_up_to, key=lambda r: r.revision_num)
        doc = doc_index.get_document(latest.source_document_id)
        impact: ImpactReport = analyze_requirement_impact(
            requirement_id=req.requirement_id,
            parameter_key=req.canonical_parameter_name,
            pump_id=req.associated_pump_id,
            graph=graph,
        )
        items.append(
            TimeMachineItem(
                target_id=req.requirement_id,
                target_kind="technical",
                parameter_or_category=req.canonical_parameter_name,
                affected_scope=req.associated_pump_id or req.project_scope,
                effective_value_at_revision=latest.new_value_summary,
                previous_value=latest.previous_value_summary,
                change_type=latest.change_type,
                supporting_amendment=doc.original_filename if doc else latest.source_document_id,
                revision_num=latest.revision_num,
                impacted_calculations=impact.impacted_calculations,
            )
        )

    for cond in commercial_conditions:
        revs_up_to = [r for r in cond.revision_history if r.revision_num <= target_rev_num]
        if not revs_up_to:
            continue
        latest = max(revs_up_to, key=lambda r: r.revision_num)
        doc = doc_index.get_document(latest.source_document_id)
        impact = analyze_requirement_impact(
            requirement_id=cond.condition_id,
            parameter_key=cond.category.value,
            pump_id=None,
            graph=graph,
        )
        items.append(
            TimeMachineItem(
                target_id=cond.condition_id,
                target_kind="commercial",
                parameter_or_category=cond.category.value,
                affected_scope="commercial",
                effective_value_at_revision=latest.new_value_summary,
                previous_value=latest.previous_value_summary,
                change_type=latest.change_type,
                supporting_amendment=doc.original_filename if doc else latest.source_document_id,
                revision_num=latest.revision_num,
                impacted_calculations=impact.impacted_calculations,
            )
        )

    items.sort(key=lambda i: (i.target_kind, i.parameter_or_category, i.target_id))
    return EffectiveRevisionView(
        checkpoint_index=chosen_idx,
        revision_num=target_rev_num,
        label=chosen_cp.label,
        items=items,
        total_changes_in_checkpoint=len(chosen_cp.deltas),
    )
