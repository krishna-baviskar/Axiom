"""Separated multi-axis coverage calculator avoiding conflation with extraction accuracy."""

from __future__ import annotations

from axiom.documents.document_index import DocumentIndex
from axiom.documents.fragments import FragmentDisposition
from axiom.documents.models import DocumentProcessingStatus
from axiom.zero_loss.audit_models import (
    FragmentAccountingRecord,
    RequirementLedgerRecord,
    ZeroLossCoverageMetrics,
)


def compute_zero_loss_coverage(
    *,
    doc_index: DocumentIndex,
    fragment_records: list[FragmentAccountingRecord],
    requirement_ledger: list[RequirementLedgerRecord],
    residual_recovered: int,
    unsupported_rejected: int,
) -> ZeroLossCoverageMetrics:
    """Compute file, page/sheet, fragment accounting, and evidence-link coverage metrics independently."""
    docs = doc_index.list_documents()
    total_docs = len(docs)
    succeeded_docs = sum(
        1
        for d in docs
        if d.processing_status in {DocumentProcessingStatus.CANONICALIZED, DocumentProcessingStatus.ANALYZED}
    )
    failed_docs = [d for d in docs if d.processing_status == DocumentProcessingStatus.FAILED]

    expected_units = 0
    parsed_units = 0
    unreadable_count = 0
    for d in docs:
        doc_frags = doc_index.fragments_for_document(d.document_id)
        expected_units += max(1, d.page_or_sheet_count)
        if d.processing_status != DocumentProcessingStatus.FAILED:
            distinct_pages = len({(f.sheet_name or "", f.page_number) for f in doc_frags})
            parsed_units += min(max(1, d.page_or_sheet_count), max(distinct_pages, 1 if doc_frags else 0))
        unreadable_count += sum(1 for f in doc_frags if f.ocr_quality.is_unreadable_suspect)

    total_frags = len(fragment_records)
    unresolved_frags = sum(
        1 for r in fragment_records if r.primary_disposition == FragmentDisposition.UNRESOLVED
    )
    accounted_frags = max(0, total_frags - unresolved_frags)

    total_reqs = len(requirement_ledger)
    ev_linked_reqs = sum(1 for r in requirement_ledger if r.valid_evidence_count > 0)

    block_reasons: list[str] = []
    if failed_docs:
        block_reasons.append(f"{len(failed_docs)} document(s) failed full ingestion.")
    if unreadable_count > 0:
        block_reasons.append(f"{unreadable_count} unreadable OCR region(s) require manual review.")
    if unresolved_frags > 0:
        block_reasons.append(f"{unresolved_frags} fragment(s) carry unresolved obligations or qualifiers.")

    return ZeroLossCoverageMetrics(
        file_ingestion_coverage=round(succeeded_docs / total_docs, 4) if total_docs else 0.0,
        page_and_sheet_coverage=round(min(1.0, parsed_units / expected_units), 4) if expected_units else 0.0,
        fragment_accounting_coverage=round(accounted_frags / total_frags, 4) if total_frags else 0.0,
        evidence_linked_requirement_coverage=round(ev_linked_reqs / total_reqs, 4) if total_reqs else 1.0,
        total_documents=total_docs,
        succeeded_documents=succeeded_docs,
        total_fragments=total_frags,
        accounted_fragments=accounted_frags,
        unresolved_fragment_count=unresolved_frags,
        unreadable_region_count=unreadable_count,
        residual_obligations_recovered=residual_recovered,
        unsupported_claims_rejected=unsupported_rejected,
        document_completion_blocked=bool(block_reasons),
        completion_block_reasons=block_reasons,
    )
