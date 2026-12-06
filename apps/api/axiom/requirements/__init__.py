"""Requirement intermediate representation, evidence references, and resolution statuses."""

from axiom.requirements.evidence import EvidenceRef, EvidenceSupportKind, ExtractionMethod, RelevantContextRef
from axiom.requirements.models import (
    ApplicabilityScope,
    ComparisonOperator,
    ExtractedObservation,
    LogicalConditionNode,
    OperatingCondition,
    ParameterDefinition,
    ParameterRegistry,
    ParameterValueType,
    RequirementCategory,
    RequirementModality,
    RequirementRevisionRecord,
    TechnicalRequirementIR,
    ToleranceSpec,
)
from axiom.requirements.statuses import (
    DataOriginKind,
    EffectiveState,
    MissingDataExplanation,
    ResolutionStatus,
    VerificationStatus,
)
from axiom.requirements.units import NormalizedMeasurement, normalize_measurement

__all__ = [
    "ApplicabilityScope",
    "ComparisonOperator",
    "DataOriginKind",
    "EffectiveState",
    "EvidenceRef",
    "EvidenceSupportKind",
    "ExtractedObservation",
    "ExtractionMethod",
    "LogicalConditionNode",
    "MissingDataExplanation",
    "NormalizedMeasurement",
    "OperatingCondition",
    "ParameterDefinition",
    "ParameterRegistry",
    "ParameterValueType",
    "RelevantContextRef",
    "RequirementCategory",
    "RequirementModality",
    "RequirementRevisionRecord",
    "ResolutionStatus",
    "TechnicalRequirementIR",
    "ToleranceSpec",
    "VerificationStatus",
    "normalize_measurement",
]
