"""Source-side double-entry ledger verifying every obligation span maps to a claim or disposition."""

from __future__ import annotations

import uuid

from axiom.documents.fragments import FragmentDisposition
from axiom.zero_loss.audit_models import (
    AtomicObligation,
    FragmentAccountingRecord,
    SourceLedgerRecord,
)


def _overlaps(a_st: int, a_en: int, b_st: int, b_en: int) -> bool:
    return min(a_en, b_en) > max(a_st, b_st)


def build_source_ledger(
    *,
    fragment_records: list[FragmentAccountingRecord],
    atomic_obligations: list[AtomicObligation],
) -> list[SourceLedgerRecord]:
    """Debit-side ledger mapping every meaningful source atom/fragment to structured links or justified disposition."""
    atoms_by_frag: dict[str, list[AtomicObligation]] = {}
    for atom in atomic_obligations:
        atoms_by_frag.setdefault(atom.parent_fragment_id, []).append(atom)

    entries: list[SourceLedgerRecord] = []
    for rec in fragment_records:
        frag_atoms = atoms_by_frag.get(rec.fragment_id, [])

        # Non-obligation or cleanly suppressed fragments balance directly via justified disposition
        if rec.primary_disposition in {
            FragmentDisposition.DUPLICATE,
            FragmentDisposition.SUPERSEDED,
            FragmentDisposition.JUSTIFIED_EXCLUSION,
        }:
            entries.append(
                SourceLedgerRecord(
                    record_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"src:{rec.fragment_id}:disp")),
                    fragment_id=rec.fragment_id,
                    document_id=rec.document_id,
                    span_start=0,
                    span_end=len(rec.original_text),
                    excerpt=rec.original_text[:200],
                    linked_requirement_id=rec.supporting_requirement_ids[0] if rec.supporting_requirement_ids else None,
                    disposition=rec.primary_disposition,
                    is_balanced=True,
                )
            )
            continue

        if not frag_atoms:
            justified = rec.primary_disposition != FragmentDisposition.UNRESOLVED and rec.review_status != "incomplete_region"
            entries.append(
                SourceLedgerRecord(
                    record_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"src:{rec.fragment_id}:whole")),
                    fragment_id=rec.fragment_id,
                    document_id=rec.document_id,
                    span_start=0,
                    span_end=len(rec.original_text),
                    excerpt=rec.original_text[:200],
                    linked_requirement_id=rec.supporting_requirement_ids[0] if rec.supporting_requirement_ids else None,
                    disposition=rec.primary_disposition,
                    is_balanced=justified,
                    unbalanced_reason=None if justified else rec.disposition_reason,
                )
            )
            continue

        for atom in frag_atoms:
            if not atom.is_meaningful_obligation and not atom.contains_protected_qualifier:
                entries.append(
                    SourceLedgerRecord(
                        record_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"src:{atom.atom_id}")),
                        fragment_id=rec.fragment_id,
                        document_id=rec.document_id,
                        atom_id=atom.atom_id,
                        span_start=atom.char_start,
                        span_end=atom.char_end,
                        excerpt=atom.text[:200],
                        linked_requirement_id=None,
                        disposition=FragmentDisposition.SUPPORTING_EVIDENCE,
                        is_balanced=True,
                    )
                )
                continue

            covering = [
                iv
                for iv in rec.covered_spans
                if _overlaps(atom.char_start, atom.char_end, iv.start, iv.end)
            ]
            # Protected qualifiers explicitly carved into uncovered_spans stay flagged as unbalanced!
            protected_uncovered = any(
                iv.protected_qualifier and _overlaps(atom.char_start, atom.char_end, iv.start, iv.end)
                for iv in rec.uncovered_spans
            )
            if covering and not protected_uncovered:
                entries.append(
                    SourceLedgerRecord(
                        record_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"src:{atom.atom_id}")),
                        fragment_id=rec.fragment_id,
                        document_id=rec.document_id,
                        atom_id=atom.atom_id,
                        span_start=atom.char_start,
                        span_end=atom.char_end,
                        excerpt=atom.text[:200],
                        linked_requirement_id=covering[0].requirement_id,
                        disposition=rec.primary_disposition,
                        is_balanced=True,
                    )
                )
            else:
                reason = (
                    "Contains uncovered exception, negation, deadline, consequence, or OR-branch qualifier."
                    if protected_uncovered
                    else "Meaningful source obligation span has no linked accepted requirement."
                )
                entries.append(
                    SourceLedgerRecord(
                        record_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"src:{atom.atom_id}")),
                        fragment_id=rec.fragment_id,
                        document_id=rec.document_id,
                        atom_id=atom.atom_id,
                        span_start=atom.char_start,
                        span_end=atom.char_end,
                        excerpt=atom.text[:200],
                        linked_requirement_id=None,
                        disposition=FragmentDisposition.UNRESOLVED,
                        is_balanced=False,
                        unbalanced_reason=reason,
                    )
                )
    return entries
