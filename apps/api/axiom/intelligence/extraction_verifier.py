"""Evidence validation gate rejecting ungrounded or inconsistent claims before acceptance."""

from __future__ import annotations

from dataclasses import dataclass, field

from axiom.compliance.models import CommercialConditionModel
from axiom.documents.document_index import DocumentIndex
from axiom.entities.models import PumpEntityModel
from axiom.intelligence.extraction_contracts import VerifiedClaimIssue
from axiom.requirements.evidence import ExtractionMethod
from axiom.requirements.models import TechnicalRequirementIR
from axiom.requirements.statuses import EffectiveState, ResolutionStatus, VerificationStatus
from axiom.requirements.units import normalize_measurement


def _norm_ws(text: str) -> str:
    return " ".join(text.lower().split())


def _quote_exists_in_fragment(quote: str, fragment_text: str) -> bool:
    if quote in fragment_text:
        return True
    q_norm = _norm_ws(quote)
    f_norm = _norm_ws(fragment_text)
    if not q_norm:
        return False
    if q_norm in f_norm:
        return True
    # Allow high token overlap (>= 80% of quote tokens present in sequence/fragment)
    q_tokens = q_norm.split()
    if len(q_tokens) >= 3:
        hits = sum(1 for tok in q_tokens if tok in f_norm)
        return (hits / len(q_tokens)) >= 0.85
    return False


@dataclass(slots=True)
class VerificationBatchResult:
    accepted_technical: list[TechnicalRequirementIR] = field(default_factory=list)
    accepted_commercial: list[CommercialConditionModel] = field(default_factory=list)
    unresolved_or_rejected: list[VerifiedClaimIssue] = field(default_factory=list)


def verify_extracted_claims(
    *,
    technical_claims: list[TechnicalRequirementIR],
    commercial_claims: list[CommercialConditionModel],
    pumps_by_key: dict[str, PumpEntityModel],
    doc_index: DocumentIndex,
) -> VerificationBatchResult:
    """Validate source existence, verbatim quote, unit consistency, and entity scope."""
    result = VerificationBatchResult()

    for req in technical_claims:
        if not req.evidence_references:
            req.resolution_status = ResolutionStatus.UNRESOLVED
            result.unresolved_or_rejected.append(
                VerifiedClaimIssue(
                    claim_type="technical",
                    parameter_or_category=req.canonical_parameter_name,
                    source_fragment_id="",
                    reason="Rejected: claim lacks any EvidenceRef.",
                    quoted_excerpt="",
                )
            )
            continue

        ev = req.evidence_references[0]
        frag = doc_index.get_fragment(ev.source_fragment_id)
        if frag is None or doc_index.get_document(ev.document_id) is None:
            result.unresolved_or_rejected.append(
                VerifiedClaimIssue(
                    claim_type="technical",
                    parameter_or_category=req.canonical_parameter_name,
                    source_fragment_id=ev.source_fragment_id,
                    reason="Rejected: cited fragment or document does not exist in DocumentIndex.",
                    quoted_excerpt=ev.exact_supporting_text,
                )
            )
            continue

        if not _quote_exists_in_fragment(ev.exact_supporting_text, frag.original_text):
            result.unresolved_or_rejected.append(
                VerifiedClaimIssue(
                    claim_type="technical",
                    parameter_or_category=req.canonical_parameter_name,
                    source_fragment_id=ev.source_fragment_id,
                    reason="Rejected: quoted excerpt does not match source fragment content.",
                    quoted_excerpt=ev.exact_supporting_text,
                )
            )
            continue

        # Numeric & unit consistency verification
        unit_ok = True
        if req.original_unit and req.normalized_unit:
            check = normalize_measurement(
                req.original_value,
                req.original_unit,
                preferred_target_unit=req.normalized_unit,
            )
            unit_ok = check.unit_consistent

        if not unit_ok:
            req.resolution_status = ResolutionStatus.CONFLICTING
            if ev.extraction_method == ExtractionMethod.AI_STRUCTURED:
                req.effective_state = EffectiveState.TENTATIVE

        # Verify entity scope binding
        if req.associated_pump_id and req.associated_pump_id in pumps_by_key:
            pump = pumps_by_key[req.associated_pump_id]
            haystack = _norm_ws(
                f"{frag.original_text} {' '.join(frag.heading_hierarchy)} {' '.join(frag.associated_table_headers)}"
            )
            candidates = [*pump.equipment_tags, *pump.original_names, *pump.aliases]
            bound = any(_norm_ws(c) in haystack for c in candidates if c)
            if not bound and req.project_scope == "pump":
                pump_label = (
                    pump.equipment_tags[0]
                    if pump.equipment_tags
                    else (pump.original_names[0] if pump.original_names else pump.pump_id)
                )
                # Keep requirement, but mark scope unresolved rather than falsely asserting binding
                req.resolution_status = ResolutionStatus.UNRESOLVED
                if ev.extraction_method == ExtractionMethod.AI_STRUCTURED:
                    req.effective_state = EffectiveState.TENTATIVE
                result.unresolved_or_rejected.append(
                    VerifiedClaimIssue(
                        claim_type="technical",
                        parameter_or_category=req.canonical_parameter_name,
                        source_fragment_id=frag.fragment_id,
                        reason=(
                            f"Entity binding unverified: fragment does not mention pump '{pump_label}' or aliases."
                        ),
                        quoted_excerpt=ev.exact_supporting_text,
                    )
                )

        if req.resolution_status == ResolutionStatus.STATED:
            req.verification_status = VerificationStatus.EVIDENCE_VERIFIED
        result.accepted_technical.append(req)

    for cond in commercial_claims:
        if not cond.evidence:
            result.unresolved_or_rejected.append(
                VerifiedClaimIssue(
                    claim_type="commercial",
                    parameter_or_category=cond.category.value,
                    source_fragment_id="",
                    reason="Rejected: commercial condition lacks EvidenceRef.",
                    quoted_excerpt="",
                )
            )
            continue

        ev = cond.evidence[0]
        frag = doc_index.get_fragment(ev.source_fragment_id)
        if frag is None or not _quote_exists_in_fragment(ev.exact_supporting_text, frag.original_text):
            result.unresolved_or_rejected.append(
                VerifiedClaimIssue(
                    claim_type="commercial",
                    parameter_or_category=cond.category.value,
                    source_fragment_id=ev.source_fragment_id,
                    reason="Rejected: commercial quote does not match source fragment.",
                    quoted_excerpt=ev.exact_supporting_text,
                )
            )
            continue

        result.accepted_commercial.append(cond)

    return result
