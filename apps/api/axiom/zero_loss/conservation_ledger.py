"""Conservation-of-Requirements ledger ensuring 100% explicit fragment accounting."""

from __future__ import annotations

from collections import Counter

from axiom.compliance.models import CommercialConditionModel
from axiom.documents.document_index import DocumentIndex
from axiom.documents.fragments import FragmentDisposition
from axiom.documents.models import DocumentProcessingStatus
from axiom.requirements.models import TechnicalRequirementIR
from axiom.zero_loss.audit_models import AtomicObligation, FragmentAccountingRecord
from axiom.zero_loss.disposition_classifier import classify_fragment_disposition
from axiom.zero_loss.semantic_atomizer import decompose_fragment_into_atoms


def build_conservation_ledger(
    *,
    doc_index: DocumentIndex,
    technical_requirements: list[TechnicalRequirementIR],
    commercial_conditions: list[CommercialConditionModel],
) -> tuple[list[FragmentAccountingRecord], list[AtomicObligation], dict[str, int]]:
    """Classify every canonical fragment deterministically and track semantic atom coverage."""
    tech_by_frag: dict[str, list[TechnicalRequirementIR]] = {}
    for req in technical_requirements:
        for ev in req.evidence_references:
            tech_by_frag.setdefault(ev.source_fragment_id, []).append(req)

    comm_by_frag: dict[str, list[CommercialConditionModel]] = {}
    for cond in commercial_conditions:
        for ev in cond.evidence:
            comm_by_frag.setdefault(ev.source_fragment_id, []).append(cond)

    all_records: list[FragmentAccountingRecord] = []
    all_atoms: list[AtomicObligation] = []
    seen_hashes: set[str] = set()
    counts: Counter[str] = Counter()

    for doc in doc_index.list_documents():
        frags = doc_index.fragments_for_document(doc.document_id)
        for frag in frags:
            atoms = decompose_fragment_into_atoms(frag)
            all_atoms.extend(atoms)

            linked_t = tech_by_frag.get(frag.fragment_id, [])
            linked_c = comm_by_frag.get(frag.fragment_id, [])

            # Check if meaningful obligation atoms still lack coverage
            has_unrecovered = False
            if atoms and (linked_t or linked_c):
                # Compute quick overlap check per atom against covered text
                combined_req_text = " ".join(
                    [
                        *[f"{r.original_value} {r.original_unit or ''} {r.original_wording} {' '.join(r.exceptions)}" for r in linked_t],
                        *[f"{c.threshold or ''} {c.measurement_unit or ''} {c.original_obligation} {c.deadline or ''} {' '.join(c.exceptions)}" for c in linked_c],
                    ]
                ).lower()
                for atom in atoms:
                    if atom.is_meaningful_obligation and atom.contains_protected_qualifier:
                        # Check whether protected qualifier tokens are represented in extracted claims
                        if atom.exception and not any(r.exceptions for r in linked_t) and not any(c.exceptions for c in linked_c):
                            has_unrecovered = True
                            break
                        if atom.consequence and not any(c.consequence_of_noncompliance for c in linked_c):
                            has_unrecovered = True
                            break
                        if atom.time_condition and not any(c.deadline for c in linked_c):
                            has_unrecovered = True
                            break
                        if atom.text.strip().lower()[:32] not in combined_req_text:
                            has_unrecovered = True
                            break

            rec = classify_fragment_disposition(
                frag,
                doc_index=doc_index,
                atoms=atoms,
                linked_tech=linked_t,
                linked_comm=linked_c,
                seen_text_hashes=seen_hashes,
                has_unrecovered_meaningful_residual=has_unrecovered,
            )
            all_records.append(rec)
            counts[rec.primary_disposition.value] += 1

        if doc.processing_status == DocumentProcessingStatus.FAILED:
            counts["failed_documents"] += 1

    counts["total_fragments"] = len(all_records)
    counts["accounted_non_unresolved"] = sum(
        1 for r in all_records if r.primary_disposition != FragmentDisposition.UNRESOLVED
    )
    return (all_records, all_atoms, dict(counts))
