"""Controlled Discover -> Resolve -> Reconcile -> Inspect Residuals -> Challenge -> Revalidate loop."""

from __future__ import annotations

import hashlib
import threading
import time
import uuid

from axiom.compliance.models import CommercialConditionModel
from axiom.documents.document_index import DocumentIndex
from axiom.documents.fragments import FragmentDisposition
from axiom.entities.identity_resolver import IdentityAmbiguityFinding
from axiom.entities.models import PumpEntityModel
from axiom.requirements.models import ParameterRegistry, TechnicalRequirementIR
from axiom.requirements.statuses import EffectiveState, ResolutionStatus, VerificationStatus
from axiom.zero_loss.audit_models import (
    InformationDebtTask,
    InvestigationStepTrace,
    ReconciliationIssueKind,
    SchedulerWeights,
    ZeroLossAuditResult,
)
from axiom.zero_loss.conservation_ledger import build_conservation_ledger
from axiom.zero_loss.coverage_calculator import compute_zero_loss_coverage
from axiom.zero_loss.independent_challenger import run_independent_challenger
from axiom.zero_loss.reconciliation_engine import reconcile_double_entry
from axiom.zero_loss.requirement_accounting import build_requirement_ledger
from axiom.zero_loss.residual_extractor import recover_from_residuals
from axiom.zero_loss.review_scheduler import InformationDebtScheduler
from axiom.zero_loss.semantic_difference import (
    compare_commercial_reconstruction,
    compare_technical_reconstruction,
)
from axiom.zero_loss.source_accounting import build_source_ledger


def _compute_progress_fingerprint(
    *,
    technical_requirements: list[TechnicalRequirementIR],
    commercial_conditions: list[CommercialConditionModel],
    unresolved_count: int,
    residual_recovered: int,
    rejected_count: int,
) -> str:
    tech_sig = "|".join(
        sorted(
            f"{r.requirement_id}:{r.effective_state.value}:{len(r.exceptions)}:{bool(r.logical_expression)}"
            for r in technical_requirements
        )
    )
    comm_sig = "|".join(
        sorted(
            f"{c.condition_id}:{c.effective_state.value}:{len(c.exceptions)}:{c.deadline or ''}"
            for c in commercial_conditions
        )
    )
    raw = f"{tech_sig}||{comm_sig}||{unresolved_count}||{residual_recovered}||{rejected_count}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def run_investigation_loop(
    *,
    doc_index: DocumentIndex,
    technical_requirements: list[TechnicalRequirementIR],
    commercial_conditions: list[CommercialConditionModel],
    pumps: list[PumpEntityModel],
    identity_findings: list[IdentityAmbiguityFinding],
    tender_id: str,
    registry: ParameterRegistry,
    max_iterations: int = 3,
    time_limit_seconds: float = 15.0,
    compute_budget: float = 20.0,
    scheduler_weights: SchedulerWeights | None = None,
    cancel_event: threading.Event | None = None,
    enable_residual_recovery: bool = True,
    enable_reverse_reconstruction: bool = True,
    enable_evidence_reconciliation: bool = True,
) -> ZeroLossAuditResult:
    """Execute bounded self-reconciliation loop retaining all unresolved findings upon termination."""
    t_start = time.perf_counter()
    audit = ZeroLossAuditResult()
    scheduler = InformationDebtScheduler(weights=scheduler_weights, total_compute_budget=compute_budget)
    preserved_rejection_findings: dict[str, object] = {}

    prev_fingerprint: str | None = None
    termination_reason = "iteration_budget_reached"

    for iteration in range(1, max(1, max_iterations) + 1):
        if cancel_event is not None and cancel_event.is_set():
            termination_reason = "cancelled_by_user"
            break
        if (time.perf_counter() - t_start) > time_limit_seconds:
            termination_reason = "time_limit_reached"
            break

        # 1. Discover & classify fragments + build conservation & double-entry ledgers
        frag_records, atoms, _counts = build_conservation_ledger(
            doc_index=doc_index,
            technical_requirements=technical_requirements,
            commercial_conditions=commercial_conditions,
        )
        src_ledger = build_source_ledger(fragment_records=frag_records, atomic_obligations=atoms)
        req_ledger = build_requirement_ledger(
            technical_requirements=technical_requirements,
            commercial_conditions=commercial_conditions,
            doc_index=doc_index,
        )

        # 2. Reconcile & enforce rejection/flagging of unsupported requirements
        rec_findings = reconcile_double_entry(
            doc_index=doc_index,
            fragment_records=frag_records,
            source_ledger=src_ledger,
            requirement_ledger=req_ledger,
            technical_requirements=technical_requirements,
            commercial_conditions=commercial_conditions,
        )
        for rf in rec_findings:
            if rf.issue_kind in {
                ReconciliationIssueKind.REQUIREMENT_MISSING_EVIDENCE,
                ReconciliationIssueKind.INVALID_EVIDENCE_REFERENCE,
                ReconciliationIssueKind.UNSUPPORTED_INFERRED_VALUE,
                ReconciliationIssueKind.SUPERSEDED_ONLY_EVIDENCE,
            }:
                preserved_rejection_findings[rf.finding_id] = rf

        tech_by_id = {r.requirement_id: r for r in technical_requirements}
        comm_by_id = {c.condition_id: c for c in commercial_conditions}
        rejected_this_iter = 0
        for rrec in (req_ledger if enable_evidence_reconciliation else []):
            if not rrec.is_balanced and (
                not rrec.has_evidence or rrec.valid_evidence_count == 0 or not rrec.evidence_supported_value or rrec.superseded_only_evidence
            ):
                if rrec.requirement_id in tech_by_id and tech_by_id[rrec.requirement_id].effective_state == EffectiveState.EFFECTIVE:
                    req_obj = tech_by_id[rrec.requirement_id]
                    req_obj.effective_state = EffectiveState.EXCLUDED
                    req_obj.resolution_status = ResolutionStatus.UNRESOLVED
                    req_obj.verification_status = VerificationStatus.UNVERIFIED
                    rejected_this_iter += 1
                    audit.unsupported_rejected_count += 1
                elif rrec.requirement_id in comm_by_id and comm_by_id[rrec.requirement_id].effective_state == EffectiveState.EFFECTIVE:
                    cond_obj = comm_by_id[rrec.requirement_id]
                    cond_obj.effective_state = EffectiveState.EXCLUDED
                    cond_obj.resolution_status = ResolutionStatus.UNRESOLVED
                    rejected_this_iter += 1
                    audit.unsupported_rejected_count += 1

        # 3. Schedule prioritized Information-Debt tasks for unresolved/incomplete spans and failed claims
        seen_task_ids = {t.task_id for t in scheduler.all_tasks()}
        for rf in rec_findings:
            tid = f"debt:{rf.finding_id}"
            if tid in seen_task_ids:
                continue
            is_mandatory = rf.issue_kind in {
                ReconciliationIssueKind.REQUIREMENT_MISSING_EVIDENCE,
                ReconciliationIssueKind.INVALID_EVIDENCE_REFERENCE,
                ReconciliationIssueKind.SUPERSEDED_ONLY_EVIDENCE,
                ReconciliationIssueKind.INCOMPLETE_SEMANTIC_COVERAGE,
            }
            risk = 0.95 if rf.severity == "critical" else (0.75 if rf.severity == "high" else 0.5)
            unc = 0.85 if rf.issue_kind == ReconciliationIssueKind.SOURCE_SPAN_WITHOUT_REQUIREMENT else 0.65
            cost = 0.25 if rf.fragment_id else 0.4
            scheduler.enqueue(
                InformationDebtTask(
                    task_id=tid,
                    target_id=rf.fragment_id or rf.requirement_id or rf.finding_id,
                    target_kind="fragment" if rf.fragment_id else "requirement",
                    task_type=rf.issue_kind.value,
                    description=rf.title,
                    uncertainty=unc,
                    estimated_business_risk=risk,
                    expected_information_gain=0.8,
                    estimated_cost=cost,
                    mandatory_review=is_mandatory,
                )
            )
            seen_task_ids.add(tid)

        # 4. Inspect Residuals ("Disappearing Tender") via prioritized budget
        actions_run = 0
        while scheduler.has_actionable_tasks():
            if cancel_event is not None and cancel_event.is_set():
                termination_reason = "cancelled_by_user"
                break
            next_task = scheduler.pop_next_executable()
            if next_task is None:
                break
            actions_run += 1
            # Mark source-span task resolved upon residual inspection pass below; retries cap bounded
            scheduler.complete_task(
                next_task.task_id,
                resolved=(next_task.target_kind == "fragment"),
                can_retry=(next_task.target_kind != "requirement"),
            )
            if actions_run >= 25:
                break

        scheduler.age_pending_tasks()

        if enable_residual_recovery:
            rec_tech, rec_comm, enrichments = recover_from_residuals(
                doc_index=doc_index,
                fragment_records=frag_records,
                atomic_obligations=atoms,
                technical_requirements=technical_requirements,
                commercial_conditions=commercial_conditions,
                pumps=pumps,
                tender_id=tender_id,
                registry=registry,
            )
            technical_requirements.extend(rec_tech)
            commercial_conditions.extend(rec_comm)
            recovered_now = len(rec_tech) + len(rec_comm) + enrichments
        else:
            recovered_now = 0
        audit.residual_recovered_count += recovered_now

        # 5. Revalidate: Reverse Tender Reconstruction + Independent Challenger
        if enable_reverse_reconstruction:
            recons = [
                *[compare_technical_reconstruction(r) for r in technical_requirements if r.effective_state == EffectiveState.EFFECTIVE],
                *[compare_commercial_reconstruction(c) for c in commercial_conditions if c.effective_state == EffectiveState.EFFECTIVE],
            ]
            for rc in recons:
                if not rc.passed_deterministic_check and rc.requirement_id in tech_by_id:
                    tech_by_id[rc.requirement_id].verification_status = VerificationStatus.FAILED_RECONSTRUCTION
        else:
            recons = []

        challenges = run_independent_challenger(
            doc_index=doc_index,
            technical_requirements=technical_requirements,
            commercial_conditions=commercial_conditions,
            pumps=pumps,
            identity_findings=identity_findings,
        )

        # Rebuild post-recovery state snapshot
        frag_records, atoms, _counts = build_conservation_ledger(
            doc_index=doc_index,
            technical_requirements=technical_requirements,
            commercial_conditions=commercial_conditions,
        )
        src_ledger = build_source_ledger(fragment_records=frag_records, atomic_obligations=atoms)
        req_ledger = build_requirement_ledger(
            technical_requirements=technical_requirements,
            commercial_conditions=commercial_conditions,
            doc_index=doc_index,
        )
        rec_findings = reconcile_double_entry(
            doc_index=doc_index,
            fragment_records=frag_records,
            source_ledger=src_ledger,
            requirement_ledger=req_ledger,
            technical_requirements=technical_requirements,
            commercial_conditions=commercial_conditions,
        )
        for rf in rec_findings:
            if rf.issue_kind in {
                ReconciliationIssueKind.REQUIREMENT_MISSING_EVIDENCE,
                ReconciliationIssueKind.INVALID_EVIDENCE_REFERENCE,
                ReconciliationIssueKind.UNSUPPORTED_INFERRED_VALUE,
                ReconciliationIssueKind.SUPERSEDED_ONLY_EVIDENCE,
            }:
                preserved_rejection_findings[rf.finding_id] = rf

        unresolved_cnt = sum(1 for r in frag_records if r.primary_disposition == FragmentDisposition.UNRESOLVED)
        fp = _compute_progress_fingerprint(
            technical_requirements=technical_requirements,
            commercial_conditions=commercial_conditions,
            unresolved_count=unresolved_cnt,
            residual_recovered=audit.residual_recovered_count,
            rejected_count=audit.unsupported_rejected_count,
        )
        audit.loop_trace.append(
            InvestigationStepTrace(
                iteration=iteration,
                stage="reconcile_residual_challenge",
                actions_executed=actions_run,
                new_claims_recovered=recovered_now,
                claims_rejected=rejected_this_iter,
                open_debt_tasks=sum(1 for t in scheduler.all_tasks() if t.status.value == "pending"),
                progress_fingerprint=fp,
                notes=f"recons={len(recons)}, challenges={len(challenges)}",
            )
        )

        merged_findings = {rf.finding_id: rf for rf in rec_findings}
        merged_findings.update(preserved_rejection_findings)  # type: ignore[arg-type]
        audit.fragment_records = frag_records
        audit.atomic_obligations = atoms
        audit.source_ledger = src_ledger
        audit.requirement_ledger = req_ledger
        audit.reconciliation_findings = list(merged_findings.values())
        audit.reconstructions = recons
        audit.challenges = challenges
        audit.debt_tasks = scheduler.all_tasks()

        if cancellation := (cancel_event is not None and cancel_event.is_set()):
            _ = cancellation
            termination_reason = "cancelled_by_user"
            break
        if prev_fingerprint == fp and recovered_now == 0 and rejected_this_iter == 0:
            termination_reason = (
                "no_actionable_tasks_remaining"
                if not scheduler.has_actionable_tasks()
                else "no_new_validated_claims"
            )
            break
        if recovered_now == 0 and rejected_this_iter == 0 and not scheduler.has_actionable_tasks():
            termination_reason = "no_actionable_tasks_remaining"
            break
        prev_fingerprint = fp

    # Compute final separated 8-axis coverage metrics
    audit.termination_reason = termination_reason
    audit.coverage = compute_zero_loss_coverage(
        doc_index=doc_index,
        fragment_records=audit.fragment_records,
        requirement_ledger=audit.requirement_ledger,
        residual_recovered=audit.residual_recovered_count,
        unsupported_rejected=audit.unsupported_rejected_count,
    )
    return audit
