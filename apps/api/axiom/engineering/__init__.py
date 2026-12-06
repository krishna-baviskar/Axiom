"""AXIOM Deterministic Engineering Proof, Physics Calculation, Z3 Solver & Counterfactual Engine."""

from axiom.engineering.conflict_core import analyze_conflict_core
from axiom.engineering.constraints import compile_scope_constraints
from axiom.engineering.counterfactual import simulate_counterfactual_scenario
from axiom.engineering.electrical import validate_electrical_constraints
from axiom.engineering.engineering_models import (
    ConflictCoreResult,
    CoreMinimalityKind,
    CounterfactualOutcome,
    CounterfactualRequest,
    EngineeringValidationReport,
    FindingCategory,
    OperatingPointSummary,
    ProofFinding,
    RuleMetadata,
    TrackedConstraint,
)
from axiom.engineering.fluid import validate_fluid_properties
from axiom.engineering.hydraulic import validate_pump_hydraulics
from axiom.engineering.mechanical import validate_mechanical_and_materials
from axiom.engineering.models import (
    DerivedEngineeringCalculation,
    HypotheticalSimulation,
    ValidationFindingModel,
)
from axiom.engineering.normalization import (
    EngineeringNormalizedValue,
    NormalizedRangeAndTolerance,
    PressureHeadConversionResult,
    convert_pressure_to_head,
    normalize_engineering_quantity,
    normalize_range_and_tolerance,
    parse_decimal_safely,
)
from axiom.engineering.operating_points import check_operating_case_compatibility
from axiom.engineering.proof_cache import ProofResultCache, compute_engineering_cache_key
from axiom.engineering.proof_registry import PROOF_RULES, get_rule_metadata
from axiom.engineering.quantity_checks import validate_pump_quantities
from axiom.engineering.solver_adapter import SolverOutcome, solve_tracked_constraints
from axiom.engineering.unit_registry import (
    CANONICAL_FAMILY_TARGET,
    ENGINEERING_UNIT_MAP,
    get_engineering_unit_registry,
)
from axiom.engineering.validation_pipeline import run_engineering_validation

__all__ = [
    "CANONICAL_FAMILY_TARGET",
    "ConflictCoreResult",
    "CoreMinimalityKind",
    "CounterfactualOutcome",
    "CounterfactualRequest",
    "DerivedEngineeringCalculation",
    "ENGINEERING_UNIT_MAP",
    "EngineeringNormalizedValue",
    "EngineeringValidationReport",
    "FindingCategory",
    "HypotheticalSimulation",
    "NormalizedRangeAndTolerance",
    "OperatingPointSummary",
    "PROOF_RULES",
    "PressureHeadConversionResult",
    "ProofFinding",
    "ProofResultCache",
    "RuleMetadata",
    "SolverOutcome",
    "TrackedConstraint",
    "ValidationFindingModel",
    "analyze_conflict_core",
    "check_operating_case_compatibility",
    "compile_scope_constraints",
    "compute_engineering_cache_key",
    "convert_pressure_to_head",
    "get_engineering_unit_registry",
    "get_rule_metadata",
    "normalize_engineering_quantity",
    "normalize_range_and_tolerance",
    "parse_decimal_safely",
    "run_engineering_validation",
    "simulate_counterfactual_scenario",
    "solve_tracked_constraints",
    "validate_electrical_constraints",
    "validate_fluid_properties",
    "validate_mechanical_and_materials",
    "validate_pump_hydraulics",
    "validate_pump_quantities",
]
