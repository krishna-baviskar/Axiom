"""Double-entry reconciliation engine checking all 8 invariant audit failure modes."""

from __future__ import annotations

import uuid
from collections import defaultdict

from axiom.compliance.models import CommercialConditionModel
from axiom.documents.document_index import DocumentIndex
from axiom.documents.fragments import FragmentDisposition
from axiom.requirements.models import TechnicalRequirementIR
from axiom.requirements.statuses import EffectiveState
from axiom.zero_loss.audit_models import (
    FragmentAccountingRecord,
    ReconciliationFinding,
    ReconciliationIssueKind,
    RequirementLedgerRecord,
    SourceLedgerRecord,
)


def reconcile_double_entry(
    *,
    doc_index: DocumentIndex,
    fragment_records: list[FragmentAccountingRecord],
    source_ledger: list[SourceLedgerRecord],
    requirement_ledger: list[RequirementLedgerRecord],
    technical_requirements: list[TechnicalRequirementIR],
    commercial_conditions: list[CommercialConditionModel],
) -> list[ReconciliationFinding]:
    """Run all 8 double-entry audit queries and emit machine-readable findings."""
    findings: list[ReconciliationFinding] = []
    tech_by_id = {r.requirement_id: r for r in technical_requirements}
    comm_by_id = {c.condition_id: c for c in commercial_conditions}

    # 1, 3, 6, 8: Requirement ledger audits
    for rrec in requirement_ledger:
        if not rrec.has_evidence:
            findings.append(
                ReconciliationFinding(
                    finding_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"rec:missing:{rrec.requirement_id}")),
                    issue_kind=ReconciliationIssueKind.REQUIREMENT_MISSING_EVIDENCE,
                    severity="critical",
                    requirement_id=rrec.requirement_id,
                    title=f"Requirement '{rrec.parameter_or_category}' lacks any source evidence",
                    description="Accepted requirement has zero EvidenceRef links and must be rejected or grounded.",
                )
            )
            continue

        if rrec.valid_evidence_count == 0:
            findings.append(
                ReconciliationFinding(
                    finding_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"rec:invalid_ev:{rrec.requirement_id}")),
                    issue_kind=ReconciliationIssueKind.INVALID_EVIDENCE_REFERENCE,
                    severity="critical",
                    requirement_id=rrec.requirement_id,
                    title=f"Invalid evidence reference on '{rrec.parameter_or_category}'",
                    description="; ".join(rrec.issues),
                )
            )
        elif not rrec.evidence_supported_value:
            findings.append(
                ReconciliationFinding(
                    finding_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"rec:unsup_val:{rrec.requirement_id}")),
                    issue_kind=ReconciliationIssueKind.UNSUPPORTED_INFERRED_VALUE,
                    severity="high",
                    requirement_id=rrec.requirement_id,
                    title=f"Unsupported value claimed for '{rrec.parameter_or_category}'",
                    description="; ".join(rrec.issues),
                )
            )

        if rrec.superseded_only_evidence:
            findings.append(
                ReconciliationFinding(
                    finding_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"rec:sup_only:{rrec.requirement_id}")),
                    issue_kind=ReconciliationIssueKind.SUPERSEDED_ONLY_EVIDENCE,
                    severity="high",
                    requirement_id=rrec.requirement_id,
                    title=f"Effective claim '{rrec.parameter_or_category}' backed solely by superseded evidence",
                    description="Requirement remains marked effective despite originating solely from superseded fragments.",
                )
            )

    # 2: Source spans with no linked requirement or justified disposition
    for srec in source_ledger:
        if not srec.is_balanced:
            findings.append(
                ReconciliationFinding(
                    finding_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"rec:src:{srec.record_id}")),
                    issue_kind=ReconciliationIssueKind.SOURCE_SPAN_WITHOUT_REQUIREMENT,
                    severity="medium",
                    fragment_id=srec.fragment_id,
                    title="Unaccounted source obligation span",
                    description=srec.unbalanced_reason or "Meaningful obligation span has no structured requirement.",
                    evidence_excerpt=srec.excerpt,
                )
            )

    # 4 & 5: Conflicting dispositions and incomplete semantic coverage
    for frec in fragment_records:
        if frec.review_status == "incomplete_region" or (
            frec.primary_disposition in {FragmentDisposition.TECHNICAL_REQUIREMENT, FragmentDisposition.COMMERCIAL_REQUIREMENT}
            and frec.coverage_ratio < 0.35
            and frec.unresolved_portions
        ):
            findings.append(
                ReconciliationFinding(
                    finding_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"rec:cov:{frec.fragment_id}")),
                    issue_kind=ReconciliationIssueKind.INCOMPLETE_SEMANTIC_COVERAGE,
                    severity="high" if frec.review_status == "incomplete_region" else "medium",
                    fragment_id=frec.fragment_id,
                    title="Incomplete semantic span coverage",
                    description=(
                        f"Fragment coverage {frec.coverage_ratio:.2f} leaves meaningful portions unresolved: "
                        + "; ".join(frec.unresolved_portions[:2])
                    ),
                    evidence_excerpt=frec.unresolved_portions[0] if frec.unresolved_portions else frec.original_text[:160],
                )
            )

        # Superseded / excluded fragment still attached to an EFFECTIVE requirement
        if frec.primary_disposition in {FragmentDisposition.SUPERSEDED, FragmentDisposition.JUSTIFIED_EXCLUSION}:
            active_links = [
                rid
                for rid in frec.supporting_requirement_ids
                if (rid in tech_by_id and tech_by_id[rid].effective_state == EffectiveState.EFFECTIVE)
                or (rid in comm_by_id and comm_by_id[rid].effective_state == EffectiveState.EFFECTIVE)
            ]
            if active_links:
                findings.append(
                    ReconciliationFinding(
                        finding_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"rec:disp_conf:{frec.fragment_id}")),
                        issue_kind=ReconciliationIssueKind.CONFLICTING_DISPOSITION,
                        severity="high",
                        fragment_id=frec.fragment_id,
                        requirement_id=active_links[0],
                        title="Conflicting fragment disposition vs active requirement",
                        description=f"Fragment classified '{frec.primary_disposition.value}' still links to active effective claim(s).",
                        evidence_excerpt=frec.original_text[:160],
                    )
                )

    # 7: Duplicate effective requirements on identical (scope, canonical_parameter_name, normalized_value)
    tech_dup_buckets: dict[tuple[str, str, str], list[TechnicalRequirementIR]] = defaultdict(list)
    for req in technical_requirements:
        if req.effective_state == EffectiveState.EFFECTIVE:
            key = (
                req.associated_pump_id or req.project_scope,
                req.canonical_parameter_name,
                str(req.normalized_value or req.original_value).strip().lower(),
            )
            tech_dup_buckets[key].append(req)

    for (scope_k, param_k, val_k), bucket in sorted(tech_dup_buckets.items()):
        if len(bucket) > 1:
            findings.append(
                ReconciliationFinding(
                    finding_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"rec:dup:{scope_k}:{param_k}:{val_k}")),
                    issue_kind=ReconciliationIssueKind.DUPLICATE_EFFECTIVE_REQUIREMENT,
                    severity="low",
                    requirement_id=bucket[0].requirement_id,
                    title=f"Duplicate effective technical requirements on {param_k}",
                    description=f"{len(bucket)} active effective requirements share value '{val_k}' for scope '{scope_k}'.",
                )
            )

    return findings
