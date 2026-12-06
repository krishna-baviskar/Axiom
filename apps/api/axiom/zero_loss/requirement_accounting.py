"""Requirement-side double-entry ledger verifying every claim against valid non-superseded evidence."""

from __future__ import annotations

import re

from axiom.compliance.models import CommercialConditionModel
from axiom.documents.document_index import DocumentIndex
from axiom.documents.fragments import FragmentDisposition
from axiom.requirements.evidence import EvidenceRef
from axiom.requirements.models import TechnicalRequirementIR
from axiom.requirements.statuses import EffectiveState
from axiom.zero_loss.audit_models import RequirementLedgerRecord


def _norm_ws(text: str) -> str:
    return " ".join(text.lower().split())


def _evidence_supports_value(
    ev: EvidenceRef,
    *,
    raw_value: str | None,
    frag_text: str,
) -> tuple[bool, bool, str | None]:
    """Return (reference_valid, value_grounded_in_fragment, issue_msg)."""
    if ev.text_span.char_start < 0 or ev.text_span.char_end > len(frag_text) + 5 or ev.text_span.char_end < ev.text_span.char_start:
        return (False, False, f"Evidence span [{ev.text_span.char_start}, {ev.text_span.char_end}) out of range for fragment.")

    q_norm = _norm_ws(ev.exact_supporting_text)
    f_norm = _norm_ws(frag_text)
    if not q_norm or (q_norm not in f_norm and sum(1 for t in q_norm.split() if t in f_norm) / max(1, len(q_norm.split())) < 0.75):
        return (False, False, "Quoted supporting excerpt does not match referenced source fragment.")

    if raw_value:
        val_norm = _norm_ws(raw_value).strip()
        # Allow numeric formatting variance (e.g. 25,000 vs 25000) or non-trivial textual token grounding
        compact_val = re.sub(r"[,\s]+", "", val_norm)
        compact_frag = re.sub(r"[,\s]+", "", f_norm)
        if val_norm and compact_val not in compact_frag:
            num_tokens = re.findall(r"\d+(?:\.\d+)?", val_norm.replace(",", ""))
            if num_tokens:
                frag_nums = compact_frag
                if not all(nt in frag_nums for nt in num_tokens):
                    return (True, False, f"Stated/inferred numeric value '{raw_value}' not found in cited fragment text.")
            else:
                words = [w for w in re.findall(r"[a-z0-9]+", val_norm) if len(w) >= 3]
                if not words or (sum(1 for w in words if w in f_norm) / len(words)) < 0.5:
                    return (True, False, f"Stated/inferred value '{raw_value}' not grounded in cited fragment text.")
    return (True, True, None)


def build_requirement_ledger(
    *,
    technical_requirements: list[TechnicalRequirementIR],
    commercial_conditions: list[CommercialConditionModel],
    doc_index: DocumentIndex,
) -> list[RequirementLedgerRecord]:
    """Credit-side ledger checking every requirement has valid, non-stale, value-grounding evidence."""
    records: list[RequirementLedgerRecord] = []

    for req in technical_requirements:
        issues: list[str] = []
        valid_cnt = 0
        grounded = False
        active_ev_cnt = 0

        if not req.evidence_references:
            issues.append("Requirement has zero EvidenceRef links.")
        else:
            for ev in req.evidence_references:
                frag = doc_index.get_fragment(ev.source_fragment_id)
                doc = doc_index.get_document(ev.document_id)
                if frag is None or doc is None:
                    issues.append(f"Invalid EvidenceRef: fragment '{ev.source_fragment_id}' or doc '{ev.document_id}' missing.")
                    continue
                if ev.support_kind.value == "corrigendum_override":
                    valid_cnt += 1
                    grounded = True
                    active_ev_cnt += 1
                    continue
                ref_ok, val_ok, err = _evidence_supports_value(
                    ev,
                    raw_value=req.original_value,
                    frag_text=frag.original_text,
                )
                if not ref_ok:
                    if err:
                        issues.append(err)
                    continue
                valid_cnt += 1
                if val_ok:
                    grounded = True
                elif err:
                    issues.append(err)
                if frag.disposition_status != FragmentDisposition.SUPERSEDED:
                    active_ev_cnt += 1

        sup_only = bool(req.evidence_references) and valid_cnt > 0 and active_ev_cnt == 0 and req.effective_state == EffectiveState.EFFECTIVE
        if sup_only:
            issues.append("Effective requirement relies exclusively on superseded source evidence.")

        balanced = bool(req.evidence_references) and valid_cnt > 0 and grounded and not sup_only
        records.append(
            RequirementLedgerRecord(
                requirement_id=req.requirement_id,
                claim_kind="technical",
                parameter_or_category=req.canonical_parameter_name,
                effective_state=req.effective_state.value,
                has_evidence=bool(req.evidence_references),
                evidence_count=len(req.evidence_references),
                valid_evidence_count=valid_cnt,
                superseded_only_evidence=sup_only,
                evidence_supported_value=grounded,
                is_balanced=balanced,
                issues=issues,
            )
        )

    for cond in commercial_conditions:
        issues = []
        valid_cnt = 0
        grounded = False
        active_ev_cnt = 0

        if not cond.evidence:
            issues.append("Commercial condition has zero EvidenceRef links.")
        else:
            thresh_check = str(cond.threshold) if cond.threshold is not None else None
            for ev in cond.evidence:
                frag = doc_index.get_fragment(ev.source_fragment_id)
                doc = doc_index.get_document(ev.document_id)
                if frag is None or doc is None:
                    issues.append(f"Invalid EvidenceRef: fragment '{ev.source_fragment_id}' or doc '{ev.document_id}' missing.")
                    continue
                if ev.support_kind.value == "corrigendum_override":
                    valid_cnt += 1
                    grounded = True
                    active_ev_cnt += 1
                    continue
                ref_ok, val_ok, err = _evidence_supports_value(
                    ev,
                    raw_value=thresh_check,
                    frag_text=frag.original_text,
                )
                if not ref_ok:
                    if err:
                        issues.append(err)
                    continue
                valid_cnt += 1
                if val_ok:
                    grounded = True
                elif err:
                    issues.append(err)
                if frag.disposition_status != FragmentDisposition.SUPERSEDED:
                    active_ev_cnt += 1

        sup_only = bool(cond.evidence) and valid_cnt > 0 and active_ev_cnt == 0 and cond.effective_state == EffectiveState.EFFECTIVE
        if sup_only:
            issues.append("Effective commercial condition relies exclusively on superseded source evidence.")

        balanced = bool(cond.evidence) and valid_cnt > 0 and grounded and not sup_only
        records.append(
            RequirementLedgerRecord(
                requirement_id=cond.condition_id,
                claim_kind="commercial",
                parameter_or_category=cond.category.value,
                effective_state=cond.effective_state.value,
                has_evidence=bool(cond.evidence),
                evidence_count=len(cond.evidence),
                valid_evidence_count=valid_cnt,
                superseded_only_evidence=sup_only,
                evidence_supported_value=grounded,
                is_balanced=balanced,
                issues=issues,
            )
        )

    return records
