"""Hybrid requirement extraction engine (rules-first + selective semantic AI escalation)."""

from axiom.intelligence.candidate_discovery import CandidateSignals, discover_candidates
from axiom.intelligence.chunk_builder import ContextUnit, build_context_units
from axiom.intelligence.context_builder import format_context_unit_for_prompt
from axiom.intelligence.extraction_contracts import (
    ExtractionTaskAudit,
    PackExtractionResult,
    SemanticCommercialClaim,
    SemanticEscalationReport,
    SemanticExtractionResponse,
    SemanticTechnicalClaim,
    VerifiedClaimIssue,
)
from axiom.intelligence.extraction_pipeline import HybridExtractionPipeline
from axiom.intelligence.extraction_verifier import VerificationBatchResult, verify_extracted_claims
from axiom.intelligence.modality_detector import (
    CriticalityAssessment,
    ModalityAssessment,
    assess_commercial_criticality,
    detect_modality_and_observation,
)
from axiom.intelligence.prompt_registry import (
    VersionedPrompt,
    get_versioned_prompt,
    wrap_untrusted_context,
)
from axiom.intelligence.semantic_extractor import SemanticEscalationResult, run_semantic_escalation
from axiom.intelligence.structured_extractor import (
    DeterministicExtractionOutput,
    run_deterministic_extraction,
)

__all__ = [
    "CandidateSignals",
    "ContextUnit",
    "CriticalityAssessment",
    "DeterministicExtractionOutput",
    "ExtractionTaskAudit",
    "HybridExtractionPipeline",
    "ModalityAssessment",
    "PackExtractionResult",
    "SemanticCommercialClaim",
    "SemanticEscalationReport",
    "SemanticEscalationResult",
    "SemanticExtractionResponse",
    "SemanticTechnicalClaim",
    "VerificationBatchResult",
    "VersionedPrompt",
    "assess_commercial_criticality",
    "build_context_units",
    "detect_modality_and_observation",
    "discover_candidates",
    "format_context_unit_for_prompt",
    "get_versioned_prompt",
    "run_deterministic_extraction",
    "run_semantic_escalation",
    "verify_extracted_claims",
    "wrap_untrusted_context",
]
