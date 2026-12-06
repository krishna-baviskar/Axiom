"""Typed ground-truth, mutation expectation, accuracy, performance, and report schemas."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field


class ExpectedPumpGT(BaseModel):
    primary_tag: str
    aliases: list[str] = Field(default_factory=list)
    service_name: str
    pump_family: str
    lifecycle_class: str  # new_equipment, existing_equipment, dismantling, installation_service, spare_parts, non_pump_equipment
    requested_quantity: int | None = None
    flow_value: float | None = None
    flow_unit: str | None = None
    flow_m3h: float | None = None
    head_value: float | None = None
    head_unit: str | None = None
    head_m: float | None = None
    motor_power_kw: float | None = None


class ExpectedRequirementGT(BaseModel):
    parameter_key: str
    parameter_label: str
    pump_tag: str | None = None
    expected_value: str
    expected_unit: str | None = None
    canonical_value: float | None = None
    canonical_unit: str | None = None
    modality: str = "mandatory"
    expected_exceptions: list[str] = Field(default_factory=list)
    expected_status: Literal["effective", "superseded", "not_stated", "conflict"] = "effective"
    source_clue: str = ""
    from_amendment: bool = False


class ExpectedCommercialGT(BaseModel):
    category: str
    title: str
    criticality: Literal["dealbreaker", "high", "medium", "low"] = "high"
    is_nested_or: bool = False
    expected_branches: list[str] = Field(default_factory=list)
    has_exception: bool = False
    expected_status: str = "effective"
    source_clue: str = ""


class GroundTruthBundle(BaseModel):
    tender_id: str
    seed: int
    title: str
    is_synthetic: bool = True
    scenario_variant: str = "multi_modal_standard"
    pumps: list[ExpectedPumpGT] = Field(default_factory=list)
    requirements: list[ExpectedRequirementGT] = Field(default_factory=list)
    commercial_conditions: list[ExpectedCommercialGT] = Field(default_factory=list)
    expected_amendments: list[dict[str, str]] = Field(default_factory=list)
    expected_conflicts: list[str] = Field(default_factory=list)
    expected_missing_fields: list[str] = Field(default_factory=list)
    expected_security_flags: int = 0
    expected_total_new_pump_units: int = 0


class GeneratedFileSpec(BaseModel):
    file_path: str
    filename: str
    document_role: str
    detected_type: str  # pdf, xlsx, png
    authority_rank: int
    version_label: str
    page_count: int = 1
    description: str = ""


class MutationExpectation(BaseModel):
    mutation_name: str
    semantic_expectation: Literal["invariant", "expected_delta", "robustness_degraded"]
    description: str
    expected_delta_notes: str
    expected_new_units_delta: int = 0
    expect_conflict_increase: bool = False
    expect_missing_increase: bool = False
    expect_security_flag: bool = False
    expect_ast_or_branches: bool = False
    expect_exception_preserved: bool = False
    expect_custom_category: bool = False
    tag_rename_map: dict[str, str] = Field(default_factory=dict)


class GeneratedTenderArtifact(BaseModel):
    pack_dir: str
    files: list[GeneratedFileSpec] = Field(default_factory=list)
    ground_truth: GroundTruthBundle
    mutation_applied: MutationExpectation | None = None


class AdjudicationItem(BaseModel):
    item_kind: str
    expected_label: str
    predicted_label: str | None = None
    reason: str
    requires_manual_adjudication: bool = True


class AccuracyMetrics(BaseModel):
    pump_identification_precision: float
    pump_identification_recall: float
    pump_identity_resolution_accuracy: float
    technical_field_precision: float
    technical_field_recall: float
    technical_field_f1: float
    quantity_accuracy: float
    unit_normalization_accuracy: float
    commercial_obligation_recall: float
    critical_condition_recall: float
    amendment_resolution_accuracy: float
    evidence_correctness: float
    unsupported_claim_rate: float
    residual_recovery_rate: float
    false_recovery_rate: float
    manual_adjudication_count: int = 0
    adjudication_items: list[AdjudicationItem] = Field(default_factory=list)


class PerformanceMetrics(BaseModel):
    mode_name: str
    end_to_end_latency_ms: float
    ingestion_latency_ms: float
    extraction_latency_ms: float
    stage_latencies_ms: dict[str, float] = Field(default_factory=dict)
    peak_ram_bytes: int
    peak_vram_mb: float | None = None
    vram_measurement_note: str
    ai_requests: int
    actual_tokens_used: int
    ocr_pages: int
    ocr_retries: int
    cache_hits: int
    cache_misses: int
    cache_hit_rate: float


class BaselineComparisonEntry(BaseModel):
    system_name: str
    runtime_backend: str
    prompt_fairness_note: str
    accuracy: AccuracyMetrics
    performance: PerformanceMetrics
    predicted_pump_count: int
    predicted_new_units_total: int
    predicted_technical_count: int
    predicted_commercial_count: int
    failure_notes: list[str] = Field(default_factory=list)


class MutationEvaluationResult(BaseModel):
    mutation_name: str
    semantic_expectation: str
    passed: bool
    summary: str
    baseline_new_units: int
    mutated_new_units: int
    baseline_f1: float
    mutated_f1: float
    extra_checks: dict[str, Any] = Field(default_factory=dict)


class ZeroLossRecoveryReport(BaseModel):
    total_injected_flaws: int
    recovered_omissions: int
    rejected_hallucinations: int
    flag_caught_issues: int
    remaining_unresolved_errors: int
    recovery_rate: float
    hallucination_rejection_rate: float
    false_recovery_rate: float
    case_breakdown: list[dict[str, Any]] = Field(default_factory=list)


class AblationResult(BaseModel):
    variant_name: str
    disabled_component: str
    accuracy: AccuracyMetrics
    performance: PerformanceMetrics
    f1_delta_vs_full: float
    latency_delta_ms_vs_full: float
    unsupported_rate_delta: float
    assessment: str


class FailureExample(BaseModel):
    source: str
    category: str
    detail: str


class FullBenchmarkReport(BaseModel):
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    benchmark_version: str = "axiom-phase14-v1"
    is_synthetic: bool = True
    environment: dict[str, Any] = Field(default_factory=dict)
    dataset_description: str
    ground_truth_methodology: str
    sample_size: int
    seeds_evaluated: list[int] = Field(default_factory=list)
    baseline_comparisons: list[BaselineComparisonEntry] = Field(default_factory=list)
    mutation_results: list[MutationEvaluationResult] = Field(default_factory=list)
    zero_loss_recovery: ZeroLossRecoveryReport | None = None
    cold_vs_warm_vs_incremental: dict[str, Any] = Field(default_factory=dict)
    ablation_results: list[AblationResult] = Field(default_factory=list)
    failure_examples: list[FailureExample] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    reproduction_commands: list[str] = Field(default_factory=list)
