"""AXIOM Zero-Loss self-reconciliation engine, conservation ledger, and bounded investigation loop."""

from axiom.documents.fragments import FragmentDisposition
from axiom.zero_loss.audit_models import (
    AtomicObligation,
    ChallengeCategory,
    ChallengeFinding,
    DriftCategory,
    FragmentAccountingRecord,
    InformationDebtTask,
    InvestigationStepTrace,
    ReconciliationFinding,
    ReconciliationIssueKind,
    ReconstructionResult,
    RequirementLedgerRecord,
    SchedulerTaskStatus,
    SchedulerWeights,
    SourceLedgerRecord,
    SpanInterval,
    ZeroLossAuditResult,
    ZeroLossCoverageMetrics,
)
from axiom.zero_loss.conservation_ledger import build_conservation_ledger
from axiom.zero_loss.coverage_calculator import compute_zero_loss_coverage
from axiom.zero_loss.disposition_classifier import classify_fragment_disposition
from axiom.zero_loss.independent_challenger import run_independent_challenger
from axiom.zero_loss.information_debt import compute_task_priority
from axiom.zero_loss.investigation_loop import run_investigation_loop
from axiom.zero_loss.models import HumanReviewDecisionModel, LedgerEntryModel
from axiom.zero_loss.reconciliation_engine import reconcile_double_entry
from axiom.zero_loss.requirement_accounting import build_requirement_ledger
from axiom.zero_loss.residual_extractor import recover_from_residuals
from axiom.zero_loss.reverse_compiler import (
    reconstruct_commercial_obligation,
    reconstruct_technical_obligation,
)
from axiom.zero_loss.review_scheduler import InformationDebtScheduler
from axiom.zero_loss.semantic_atomizer import decompose_fragment_into_atoms
from axiom.zero_loss.semantic_difference import (
    compare_commercial_reconstruction,
    compare_technical_reconstruction,
)
from axiom.zero_loss.source_accounting import build_source_ledger
from axiom.zero_loss.span_alignment import (
    compute_fragment_span_mask,
    merge_intervals,
    subtract_intervals,
)

__all__ = [
    "AtomicObligation",
    "ChallengeCategory",
    "ChallengeFinding",
    "DriftCategory",
    "FragmentAccountingRecord",
    "FragmentDisposition",
    "HumanReviewDecisionModel",
    "InformationDebtScheduler",
    "InformationDebtTask",
    "InvestigationStepTrace",
    "LedgerEntryModel",
    "ReconciliationFinding",
    "ReconciliationIssueKind",
    "ReconstructionResult",
    "RequirementLedgerRecord",
    "SchedulerTaskStatus",
    "SchedulerWeights",
    "SourceLedgerRecord",
    "SpanInterval",
    "ZeroLossAuditResult",
    "ZeroLossCoverageMetrics",
    "build_conservation_ledger",
    "build_requirement_ledger",
    "build_source_ledger",
    "classify_fragment_disposition",
    "compare_commercial_reconstruction",
    "compare_technical_reconstruction",
    "compute_fragment_span_mask",
    "compute_task_priority",
    "compute_zero_loss_coverage",
    "decompose_fragment_into_atoms",
    "merge_intervals",
    "reconcile_double_entry",
    "reconstruct_commercial_obligation",
    "reconstruct_technical_obligation",
    "recover_from_residuals",
    "run_independent_challenger",
    "run_investigation_loop",
    "subtract_intervals",
]
