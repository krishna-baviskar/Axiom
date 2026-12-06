"""Immutable revision timeline store indexing tender checkpoints."""

from __future__ import annotations

from dataclasses import dataclass, field

from axiom.compliance.models import CommercialConditionModel
from axiom.documents.document_index import DocumentIndex
from axiom.requirements.models import TechnicalRequirementIR


@dataclass(frozen=True, slots=True)
class RevisionDeltaEntry:
    target_id: str
    target_kind: str  # "technical" | "commercial"
    parameter_or_category: str
    affected_scope: str
    revision_num: int
    change_type: str
    previous_value: str | None
    new_value: str
    supporting_document_id: str
    supporting_document_name: str
    rationale: str


@dataclass(slots=True)
class RevisionCheckpoint:
    checkpoint_index: int
    label: str
    source_document_id: str | None
    effective_date_str: str | None
    deltas: list[RevisionDeltaEntry] = field(default_factory=list)


def build_revision_checkpoints(
    *,
    technical_requirements: list[TechnicalRequirementIR],
    commercial_conditions: list[CommercialConditionModel],
    doc_index: DocumentIndex,
) -> list[RevisionCheckpoint]:
    """Assemble deterministic ordered checkpoints across base tender and subsequent revisions."""
    deltas_by_rev: dict[int, list[RevisionDeltaEntry]] = {}
    doc_by_rev: dict[int, tuple[str | None, str | None]] = {}

    for req in technical_requirements:
        scope = req.associated_pump_id or req.project_scope
        for rev in req.revision_history:
            doc = doc_index.get_document(rev.source_document_id)
            doc_name = doc.original_filename if doc else rev.source_document_id
            deltas_by_rev.setdefault(rev.revision_num, []).append(
                RevisionDeltaEntry(
                    target_id=req.requirement_id,
                    target_kind="technical",
                    parameter_or_category=req.canonical_parameter_name,
                    affected_scope=scope,
                    revision_num=rev.revision_num,
                    change_type=rev.change_type,
                    previous_value=rev.previous_value_summary,
                    new_value=rev.new_value_summary,
                    supporting_document_id=rev.source_document_id,
                    supporting_document_name=doc_name,
                    rationale=rev.rationale,
                )
            )
            if rev.revision_num not in doc_by_rev and rev.revision_num > 1:
                doc_by_rev[rev.revision_num] = (rev.source_document_id, rev.effective_date_str)

    for cond in commercial_conditions:
        for rev in cond.revision_history:
            doc = doc_index.get_document(rev.source_document_id)
            doc_name = doc.original_filename if doc else rev.source_document_id
            deltas_by_rev.setdefault(rev.revision_num, []).append(
                RevisionDeltaEntry(
                    target_id=cond.condition_id,
                    target_kind="commercial",
                    parameter_or_category=cond.category.value,
                    affected_scope="commercial",
                    revision_num=rev.revision_num,
                    change_type=rev.change_type,
                    previous_value=rev.previous_value_summary,
                    new_value=rev.new_value_summary,
                    supporting_document_id=rev.source_document_id,
                    supporting_document_name=doc_name,
                    rationale=rev.rationale,
                )
            )
            if rev.revision_num not in doc_by_rev and rev.revision_num > 1:
                doc_by_rev[rev.revision_num] = (rev.source_document_id, rev.effective_date_str)

    checkpoints: list[RevisionCheckpoint] = []
    for idx, rev_num in enumerate(sorted(deltas_by_rev)):
        src_doc_id, eff_date = doc_by_rev.get(rev_num, (None, None))
        label = "Base Tender Specification" if rev_num == 1 else f"Revision {rev_num}"
        if src_doc_id:
            d = doc_index.get_document(src_doc_id)
            if d:
                label = f"Rev {rev_num} ({d.original_filename})"
        checkpoints.append(
            RevisionCheckpoint(
                checkpoint_index=idx,
                label=label,
                source_document_id=src_doc_id,
                effective_date_str=eff_date,
                deltas=sorted(
                    deltas_by_rev[rev_num],
                    key=lambda x: (x.target_kind, x.parameter_or_category, x.target_id),
                ),
            )
        )
    return checkpoints
