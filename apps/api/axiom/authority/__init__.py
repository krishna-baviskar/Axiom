"""Document authority discovery, precedence graphs, amendment compilation, and time machine."""

from axiom.authority.amendment_parser import (
    AmendmentChangeType,
    AmendmentInstruction,
    parse_amendment_instructions,
)
from axiom.authority.amendment_resolver import AmendmentApplicationResult, apply_amendments
from axiom.authority.conflict_resolver import (
    AuthorityConflictFinding,
    ConflictResolutionResult,
    resolve_competing_evidence,
)
from axiom.authority.document_authority import (
    AuthorityDiscoveryResult,
    AuthorityRule,
    DocumentAuthorityMetadata,
    discover_document_authority,
)
from axiom.authority.effective_view import (
    EffectiveRevisionView,
    TimeMachineItem,
    build_effective_view_at_revision,
)
from axiom.authority.impact_analyzer import ImpactReport, analyze_requirement_impact
from axiom.authority.precedence_graph import (
    AuthorityComparison,
    PrecedenceCycleConflict,
    PrecedenceGraph,
)
from axiom.authority.revision_store import (
    RevisionCheckpoint,
    RevisionDeltaEntry,
    build_revision_checkpoints,
)

__all__ = [
    "AmendmentApplicationResult",
    "AmendmentChangeType",
    "AmendmentInstruction",
    "AuthorityComparison",
    "AuthorityConflictFinding",
    "AuthorityDiscoveryResult",
    "AuthorityRule",
    "ConflictResolutionResult",
    "DocumentAuthorityMetadata",
    "EffectiveRevisionView",
    "ImpactReport",
    "PrecedenceCycleConflict",
    "PrecedenceGraph",
    "RevisionCheckpoint",
    "RevisionDeltaEntry",
    "TimeMachineItem",
    "analyze_requirement_impact",
    "apply_amendments",
    "build_effective_view_at_revision",
    "build_revision_checkpoints",
    "discover_document_authority",
    "parse_amendment_instructions",
    "resolve_competing_evidence",
]
