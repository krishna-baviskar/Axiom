"""Structure-aware context unit builder respecting clauses, datasheets, tables, drawings, and amendments."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from axiom.documents.document_index import DocumentIndex
from axiom.documents.fragments import CanonicalFragment, FragmentType
from axiom.documents.models import DocumentRole
from axiom.documents.reference_index import ReferenceIndex

ContextUnitKind = Literal[
    "amendment_instruction",
    "equipment_datasheet",
    "table_group",
    "drawing_annotations",
    "clause_section",
    "commercial_section",
]


@dataclass(slots=True)
class ContextUnit:
    unit_id: str
    unit_kind: ContextUnitKind
    document_id: str
    document_filename: str
    document_role: DocumentRole
    authority_rank: int
    section_label: str
    fragments: list[CanonicalFragment] = field(default_factory=list)
    referenced_context_texts: list[str] = field(default_factory=list)
    needs_semantic_escalation: bool = False
    escalation_reasons: list[str] = field(default_factory=list)


def _estimate_chars(frags: list[CanonicalFragment]) -> int:
    return sum(len(f.original_text) for f in frags)


def build_context_units(
    doc_index: DocumentIndex,
    ref_index: ReferenceIndex | None = None,
    *,
    max_unit_chars: int = 6000,
) -> list[ContextUnit]:
    """Group canonical fragments into coherent structural units rather than arbitrary fixed windows."""
    units: list[ContextUnit] = []
    unit_counter = 0

    for doc in doc_index.list_documents():
        frags = doc_index.fragments_for_document(doc.document_id)
        if not frags:
            continue

        # Partition by structural role and heading/sheet boundary
        groups: dict[tuple[str, str], list[CanonicalFragment]] = {}
        for frag in frags:
            if frag.fragment_type in {FragmentType.HEADER, FragmentType.FOOTER}:
                continue
            if doc.document_role in {DocumentRole.CORRIGENDUM, DocumentRole.ADDENDUM, DocumentRole.CLARIFICATION_RESPONSE}:
                kind_key = "amendment_instruction"
                sec_key = f"page:{frag.page_number}"
            elif doc.document_role == DocumentRole.DATASHEET:
                kind_key = "equipment_datasheet"
                sec_key = frag.sheet_name or (frag.heading_hierarchy[0] if frag.heading_hierarchy else f"page:{frag.page_number}")
            elif frag.fragment_type == FragmentType.TABLE_ROW:
                kind_key = "table_group"
                sec_key = frag.sheet_name or f"page:{frag.page_number}"
            elif frag.fragment_type in {FragmentType.CALLOUT, FragmentType.TITLE_BLOCK, FragmentType.DIMENSION_LABEL, FragmentType.DRAWING_NOTE} or doc.document_role == DocumentRole.DRAWING:
                kind_key = "drawing_annotations"
                sec_key = f"drawing_p{frag.page_number}"
            elif doc.document_role in {DocumentRole.COMMERCIAL_TERMS, DocumentRole.GENERAL_TERMS}:
                kind_key = "commercial_section"
                sec_key = " > ".join(frag.heading_hierarchy) if frag.heading_hierarchy else (frag.clause_ref or f"page:{frag.page_number}")
            else:
                kind_key = "clause_section"
                sec_key = " > ".join(frag.heading_hierarchy) if frag.heading_hierarchy else (frag.clause_ref or f"page:{frag.page_number}")

            groups.setdefault((kind_key, sec_key), []).append(frag)

        for (kind_key, sec_key), grp_frags in groups.items():
            # Split oversized sections ONLY at fragment boundaries with 1-fragment overlap
            buckets: list[list[CanonicalFragment]] = []
            current: list[CanonicalFragment] = []
            for f in grp_frags:
                if current and _estimate_chars(current) + len(f.original_text) > max_unit_chars:
                    buckets.append(current)
                    current = [current[-1], f]  # minimal 1-fragment boundary overlap
                else:
                    current.append(f)
            if current:
                buckets.append(current)

            for b_idx, bucket in enumerate(buckets):
                unit_counter += 1
                ref_notes: list[str] = []
                if ref_index is not None:
                    for frag in bucket:
                        for entry in ref_index.citations_from_fragment(frag.fragment_id):
                            for tid in entry.resolved_fragment_ids:
                                target = doc_index.get_fragment(tid)
                                if target:
                                    ref_notes.append(f"Ref {entry.raw_citation}: {target.original_text[:280]}")

                label = sec_key if len(buckets) == 1 else f"{sec_key} (part {b_idx + 1})"
                units.append(
                    ContextUnit(
                        unit_id=f"cu-{unit_counter:04d}",
                        unit_kind=kind_key,  # type: ignore[arg-type]
                        document_id=doc.document_id,
                        document_filename=doc.original_filename,
                        document_role=doc.document_role,
                        authority_rank=doc.revision_metadata.authority_rank,
                        section_label=label,
                        fragments=bucket,
                        referenced_context_texts=ref_notes[:5],
                    )
                )

    return units
