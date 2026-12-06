"""Comparable evaluation runners: Baseline A (direct doc-to-JSON), Baseline B (indexed RAG), and AXIOM."""

from benchmarks.baselines.axiom_adapter import run_axiom_benchmark
from benchmarks.baselines.baseline_a import run_baseline_a
from benchmarks.baselines.baseline_b import run_baseline_b
from benchmarks.baselines.baseline_models import (
    BenchmarkPredictionBundle,
    PredictedCommercialItem,
    PredictedPumpItem,
    PredictedRequirementItem,
    probe_nvidia_vram_mb,
)

__all__ = [
    "BenchmarkPredictionBundle",
    "PredictedCommercialItem",
    "PredictedPumpItem",
    "PredictedRequirementItem",
    "probe_nvidia_vram_mb",
    "run_axiom_benchmark",
    "run_baseline_a",
    "run_baseline_b",
]
