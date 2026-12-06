"""HyperCore Adaptive Execution Engine: DAG scheduling, multi-tier caching, routing, FTS5 indexing & incremental compilation."""

from axiom.hypercore.adaptive_ocr import HyperCoreAdaptiveOcrController
from axiom.hypercore.budget_controller import (
    ExecutionCancelledError,
    ExecutionTimeoutError,
    HyperCoreBudgetController,
)
from axiom.hypercore.cache_keys import (
    ALL_CACHE_NAMESPACES,
    CURRENT_ENGINEERING_RULE_VERSION,
    CURRENT_PARSER_VERSION,
    CURRENT_SCHEMA_VERSION,
    CacheNamespace,
    build_cache_key,
    build_structured_fragments_cache_key,
    hash_canonical_json,
)
from axiom.hypercore.cache_store import HyperCoreCacheStore
from axiom.hypercore.dependency_index import FtsSearchHit, HyperCoreDependencyIndex
from axiom.hypercore.execution_engine import (
    HyperCoreExecutionEngine,
    HyperCoreExecutionResult,
)
from axiom.hypercore.execution_profiles import (
    HyperCoreProfileConfig,
    ProfileName,
    get_execution_profile,
)
from axiom.hypercore.incremental_compiler import (
    FingerprintDiffSummary,
    IncrementalCompileResult,
    compile_incremental_tender,
)
from axiom.hypercore.invalidation import InvalidationEngine, InvalidationScopeResult
from axiom.hypercore.metrics import HyperCoreRunMetrics
from axiom.hypercore.model_router import (
    ComputeTier,
    EffectiveConfidenceAssessment,
    ModelRouter,
    RoutingDecision,
)
from axiom.hypercore.profiler import HyperCoreProfiler, measure_available_memory_mb
from axiom.hypercore.proof_cache import HyperCoreProofCache
from axiom.hypercore.resource_controller import ResourceController, ResourcePressureError
from axiom.hypercore.scheduler import HyperCoreScheduler
from axiom.hypercore.semantic_fingerprint import (
    are_requirements_semantically_equivalent,
    compute_commercial_fingerprint,
    compute_semantic_fingerprint,
    merge_preserving_evidence,
    resolve_unit_dimension,
)
from axiom.hypercore.task_graph import (
    CyclicTaskGraphError,
    TaskDependencyGraph,
    load_snapshot_from_disk,
    persist_snapshot_to_disk,
)
from axiom.hypercore.task_models import (
    TaskFailureInfo,
    TaskGraphSnapshot,
    TaskNode,
    TaskState,
)
from axiom.hypercore.working_memory import (
    CompactWorkingRecord,
    HydratedObligationContext,
    SemanticWorkingMemory,
)

EXECUTION_PROFILES = ("fast", "balanced", "forensic")

__all__ = [
    "ALL_CACHE_NAMESPACES",
    "CURRENT_ENGINEERING_RULE_VERSION",
    "CURRENT_PARSER_VERSION",
    "CURRENT_SCHEMA_VERSION",
    "EXECUTION_PROFILES",
    "CacheNamespace",
    "CompactWorkingRecord",
    "ComputeTier",
    "CyclicTaskGraphError",
    "EffectiveConfidenceAssessment",
    "ExecutionCancelledError",
    "ExecutionTimeoutError",
    "FingerprintDiffSummary",
    "FtsSearchHit",
    "HydratedObligationContext",
    "HyperCoreAdaptiveOcrController",
    "HyperCoreBudgetController",
    "HyperCoreCacheStore",
    "HyperCoreDependencyIndex",
    "HyperCoreExecutionEngine",
    "HyperCoreExecutionResult",
    "HyperCoreProfileConfig",
    "HyperCoreProfiler",
    "HyperCoreProofCache",
    "HyperCoreRunMetrics",
    "HyperCoreScheduler",
    "IncrementalCompileResult",
    "InvalidationEngine",
    "InvalidationScopeResult",
    "ModelRouter",
    "ProfileName",
    "ResourceController",
    "ResourcePressureError",
    "RoutingDecision",
    "SemanticWorkingMemory",
    "TaskDependencyGraph",
    "TaskFailureInfo",
    "TaskGraphSnapshot",
    "TaskNode",
    "TaskState",
    "are_requirements_semantically_equivalent",
    "build_cache_key",
    "build_structured_fragments_cache_key",
    "compile_incremental_tender",
    "compute_commercial_fingerprint",
    "compute_semantic_fingerprint",
    "get_execution_profile",
    "hash_canonical_json",
    "load_snapshot_from_disk",
    "measure_available_memory_mb",
    "merge_preserving_evidence",
    "persist_snapshot_to_disk",
    "resolve_unit_dimension",
]
