"""Multi-role fragment disposition classifier enforcing explicit zero-loss accounting."""

from __future__ import annotations

import re

from axiom.compliance.models import CommercialConditionModel
from axiom.documents.document_index import DocumentIndex
from axiom.documents.fragments import CanonicalFragment, FragmentDisposition, FragmentType
from axiom.documents.models import DocumentProcessingStatus
from axiom.requirements.models import TechnicalRequirementIR
from axiom.requirements.statuses import EffectiveState
from axiom.zero_loss.audit_models import AtomicObligation, FragmentAccountingRecord
from axiom.zero_loss.span_alignment import compute_fragment_span_mask

_NON_OBLIGATION_BOILERPLATE_RE = re.compile(
    r"^(table\s+of\s+contents|page\s+\d+(?:\s+of\s+\d+)?|confidential|end\s+of\s+(?:document|section)|index)$",
    re.I,
)


def classify_fragment_disposition(
    frag: CanonicalFragment,
    *,
    doc_index: DocumentIndex,
    atoms: list[AtomicObligation],
    linked_tech: list[TechnicalRequirementIR],
    linked_comm: list[CommercialConditionModel],
    seen_text_hashes: set[str],
    has_unrecovered_meaningful_residual: bool,
) -> FragmentAccountingRecord:
    """Assign primary disposition, secondary semantic roles, coverage spans, and review state."""
    doc = doc_index.get_document(frag.document_id)
    covered, uncovered, ratio, masked_preview = compute_fragment_span_mask(
        frag,
        atoms=atoms,
        tech_reqs=linked_tech,
        comm_conds=linked_comm,
    )

    sup_ids = [*[r.requirement_id for r in linked_tech], *[c.condition_id for c in linked_comm]]
    roles: list[FragmentDisposition] = []
    if linked_tech:
        roles.append(FragmentDisposition.TECHNICAL_REQUIREMENT)
    if linked_comm:
        roles.append(FragmentDisposition.COMMERCIAL_REQUIREMENT)

    unresolved_portions = [
        frag.original_text[iv.start : iv.end].strip()[:200]
        for iv in uncovered
        if any(a.is_meaningful_obligation and not (a.char_end <= iv.start or a.char_start >= iv.end) for a in atoms)
        or iv.protected_qualifier
    ]

    doc_failed = doc is not None and doc.processing_status == DocumentProcessingStatus.FAILED
    region_unreadable = frag.ocr_quality.is_unreadable_suspect

    # 1. Explicit document failure / unreadable region blocks completion
    if region_unreadable or doc_failed:
        primary = FragmentDisposition.UNRESOLVED
        reason = (
            "OCR region flagged unreadable suspect; manual verification required."
            if region_unreadable
            else "Parent document failed full ingestion; completeness cannot be claimed."
        )
        review_status = "incomplete_region"
        return FragmentAccountingRecord(
            fragment_id=frag.fragment_id,
            document_id=frag.document_id,
            primary_disposition=primary,
            additional_roles=roles,
            disposition_reason=reason,
            supporting_requirement_ids=sup_ids,
            covered_spans=covered,
            uncovered_spans=uncovered,
            coverage_ratio=ratio,
            processing_method="deterministic_zero_loss",
            review_status=review_status,
            unresolved_portions=unresolved_portions or [frag.original_text[:200]],
            masked_preview=masked_preview,
            original_text=frag.original_text,
        )

    # 2. Superseded sheet / fragment / all linked requirements superseded
    if frag.disposition_status == FragmentDisposition.SUPERSEDED or (
        sup_ids
        and all(r.effective_state == EffectiveState.SUPERSEDED for r in linked_tech)
        and all(c.effective_state == EffectiveState.SUPERSEDED for c in linked_comm)
    ):
        primary = FragmentDisposition.SUPERSEDED
        reason = "Fragment originates from superseded sheet/revision or all extracted claims were superseded by governing authority."
        review_status = "auto_accounted"
    # 3. Duplicate content fragment with zero distinct obligations
    elif frag.content_hash in seen_text_hashes and not sup_ids:
        primary = FragmentDisposition.DUPLICATE
        reason = "Exact textual duplicate of an earlier accounted canonical fragment."
        review_status = "auto_accounted"
    # 4. Technical & commercial primary roles (supporting multi-purpose roles)
    elif linked_tech and linked_comm:
        primary = FragmentDisposition.TECHNICAL_REQUIREMENT
        reason = "Fragment supports both technical parameter specifications and commercial obligations."
        review_status = "needs_review" if (has_unrecovered_meaningful_residual or unresolved_portions) else "auto_accounted"
    elif linked_tech:
        primary = FragmentDisposition.TECHNICAL_REQUIREMENT
        reason = f"Supports {len(linked_tech)} verified technical requirement(s)."
        review_status = "needs_review" if (has_unrecovered_meaningful_residual or unresolved_portions) else "auto_accounted"
    elif linked_comm:
        primary = FragmentDisposition.COMMERCIAL_REQUIREMENT
        reason = f"Supports {len(linked_comm)} verified commercial/eligibility condition(s)."
        review_status = "needs_review" if (has_unrecovered_meaningful_residual or unresolved_portions) else "auto_accounted"
    # 5. Headers/footers/titles/structural markers
    elif frag.fragment_type in {
        FragmentType.HEADER,
        FragmentType.FOOTER,
        FragmentType.HEADING,
        FragmentType.TABLE_CAPTION,
        FragmentType.TITLE_BLOCK,
    }:
        if any(a.is_meaningful_obligation for a in atoms):
            primary = FragmentDisposition.UNRESOLVED
            reason = "Structural header/title block contains meaningful obligation/qualifier text without linked requirement."
            review_status = "needs_review"
        else:
            primary = FragmentDisposition.SUPPORTING_EVIDENCE
            roles.append(FragmentDisposition.SUPPORTING_EVIDENCE)
            reason = f"Structural {frag.fragment_type.value} providing document/section navigation context."
            review_status = "auto_accounted"
    # 6. Boilerplate non-obligation text
    elif _NON_OBLIGATION_BOILERPLATE_RE.match(frag.original_text.strip()) or not any(
        a.is_meaningful_obligation for a in atoms
    ):
        # Context-only descriptive text without obligations or protected qualifiers
        if any(a.contains_protected_qualifier for a in atoms):
            primary = FragmentDisposition.UNRESOLVED
            reason = "Contains exception/negation/deadline qualifier not bound to any accepted requirement."
            review_status = "needs_review"
        elif len(frag.original_text.split()) <= 5 and frag.fragment_type == FragmentType.PARAGRAPH:
            primary = FragmentDisposition.JUSTIFIED_EXCLUSION
            reason = "Short non-binding label/header with zero obligation signals."
            review_status = "auto_accounted"
        else:
            primary = FragmentDisposition.SUPPORTING_EVIDENCE
            roles.append(FragmentDisposition.SUPPORTING_EVIDENCE)
            reason = "Contextual narrative supporting neighboring sections without standalone numeric/commercial obligations."
            review_status = "auto_accounted"
    # 7. Unclassified/unextracted meaningful obligation stays visibly UNRESOLVED
    else:
        primary = FragmentDisposition.UNRESOLVED
        reason = "Meaningful obligation or qualifier text detected in fragment with no linked structured requirement."
        review_status = "needs_review"

    seen_text_hashes.add(frag.content_hash)
    return FragmentAccountingRecord(
        fragment_id=frag.fragment_id,
        document_id=frag.document_id,
        primary_disposition=primary,
        additional_roles=roles,
        disposition_reason=reason,
        supporting_requirement_ids=sup_ids,
        covered_spans=covered,
        uncovered_spans=uncovered,
        coverage_ratio=ratio,
        processing_method="deterministic_zero_loss",
        review_status=review_status,
        unresolved_portions=unresolved_portions,
        masked_preview=masked_preview,
        original_text=frag.original_text,
    )
