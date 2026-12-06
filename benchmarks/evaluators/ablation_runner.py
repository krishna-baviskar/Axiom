"""Measured cold-cache, warm-cache, incremental amendment, and 6-mode ablation benchmarks."""

from __future__ import annotations

import copy
import shutil
import time
import tracemalloc
from pathlib import Path
from typing import Any

import pymupdf
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from axiom.core.config import Settings
from axiom.hypercore.execution_profiles import get_execution_profile
from axiom.hypercore.incremental_compiler import compile_incremental_tender
from benchmarks.baselines.axiom_adapter import run_axiom_benchmark
from benchmarks.baselines.baseline_models import BenchmarkPredictionBundle
from benchmarks.evaluators.accuracy_evaluator import (
    evaluate_prediction_accuracy,
    prediction_to_performance_metrics,
)
from benchmarks.generators.tender_generator import ingest_generated_pack_to_doc_index
from benchmarks.mutations.mutation_operators import apply_mutation
from benchmarks.reference_outputs.ground_truth import AblationResult, GeneratedTenderArtifact


def _clone_fresh_settings(cache_dir: Path, pack_dir: str) -> Settings:
    if cache_dir.exists():
        shutil.rmtree(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    return Settings(
        _env_file=None,
        cache_location=cache_dir,
        storage_location=Path(pack_dir),
        export_location=cache_dir / "exports",
        ai_provider="rules_only",
    )


def run_cache_and_incremental_benchmarks(
    base_artifact: GeneratedTenderArtifact,
    *,
    work_root: Path,
    repeats: int = 2,
) -> dict[str, Any]:
    """Measure Cold Cache vs Warm Cache (repeated runs) and Incremental Amendment vs Full Recompilation."""
    cache_dir = work_root / "perf_cache"
    ws_id = f"perf-ws-{base_artifact.ground_truth.seed}"
    tender_id = base_artifact.ground_truth.tender_id

    cold_runs: list[dict[str, Any]] = []
    warm_runs: list[dict[str, Any]] = []

    for rep in range(max(1, repeats)):
        # Cold run: clean cache
        if cache_dir.exists():
            shutil.rmtree(cache_dir)
        settings = Settings(
            _env_file=None,
            cache_location=cache_dir,
            storage_location=Path(base_artifact.pack_dir),
            export_location=cache_dir / "exports",
            ai_provider="rules_only",
        )
        dindex_cold, tel_cold = ingest_generated_pack_to_doc_index(
            base_artifact,
            cache_dir=cache_dir,
            workspace_id=ws_id,
            profile_name="balanced",
        )
        bundle_cold = run_axiom_benchmark(
            dindex_cold,
            tender_id=tender_id,
            workspace_id=ws_id,
            settings=settings,
            profile_name="balanced",
            ingestion_telemetry=tel_cold,
            system_label="AXIOM Cold Cache",
        )
        perf_cold = prediction_to_performance_metrics(bundle_cold)
        cold_runs.append(perf_cold.model_dump(mode="json"))

        # Warm run: reuse populated cache immediately without clearing
        dindex_warm, tel_warm = ingest_generated_pack_to_doc_index(
            base_artifact,
            cache_dir=cache_dir,
            workspace_id=ws_id,
            profile_name="balanced",
        )
        bundle_warm = run_axiom_benchmark(
            dindex_warm,
            tender_id=tender_id,
            workspace_id=ws_id,
            settings=settings,
            profile_name="balanced",
            ingestion_telemetry=tel_warm,
            system_label="AXIOM Warm Cache",
        )
        perf_warm = prediction_to_performance_metrics(bundle_warm)
        warm_runs.append(perf_warm.model_dump(mode="json"))

    # Incremental amendment benchmark: compare full recompilation vs compile_incremental_tender
    mut_art = apply_mutation(
        base_artifact,
        "additional_amendments",
        output_root=work_root / "incr_mut",
    )
    inc_cache = work_root / "incr_cache"
    if inc_cache.exists():
        shutil.rmtree(inc_cache)
    inc_settings = Settings(
        _env_file=None,
        cache_location=inc_cache,
        storage_location=Path(mut_art.pack_dir),
        export_location=inc_cache / "exports",
        ai_provider="rules_only",
    )
    # 1) Compile initial pack into prior_doc_index & populate cache cleanly
    prior_idx, _ = ingest_generated_pack_to_doc_index(
        base_artifact,
        cache_dir=inc_cache,
        workspace_id=ws_id,
        doc_id_namespace=tender_id,
        profile_name="balanced",
    )
    prior_bundle = run_axiom_benchmark(
        prior_idx,
        tender_id=tender_id,
        workspace_id=ws_id,
        settings=inc_settings,
        profile_name="balanced",
    )
    from axiom.hypercore.execution_engine import HyperCoreExecutionEngine

    prior_ext = HyperCoreExecutionEngine(inc_settings, profile_name="balanced").run_extraction_dag(
        doc_index=prior_idx,
        tender_id=tender_id,
        workspace_id=ws_id,
        recover_if_present=False,
    ).extraction

    # Build updated_doc_index retaining identical prior docs + only adding Addendum 2
    new_idx, mut_tel = ingest_generated_pack_to_doc_index(
        mut_art,
        cache_dir=inc_cache,
        workspace_id=ws_id,
        doc_id_namespace=tender_id,
        profile_name="balanced",
    )

    t_inc0 = time.perf_counter()
    tracemalloc.start()
    inc_res = compile_incremental_tender(
        settings=inc_settings,
        session=None,
        pack=None,
        prior_doc_index=prior_idx,
        prior_extraction=prior_ext,
        updated_doc_index=new_idx,
        tender_id=tender_id,
        workspace_id=ws_id,
        profile_name="balanced",
    )
    _, inc_ram = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    inc_ms = round((time.perf_counter() - t_inc0) * 1000.0, 2)

    # Full recompilation benchmark from scratch on the mutated pack with clean cache
    full_cache = work_root / "full_recomp_cache"
    if full_cache.exists():
        shutil.rmtree(full_cache)
    full_settings = Settings(
        _env_file=None,
        cache_location=full_cache,
        storage_location=Path(mut_art.pack_dir),
        export_location=full_cache / "exports",
        ai_provider="rules_only",
    )
    t_full0 = time.perf_counter()
    full_idx, full_tel = ingest_generated_pack_to_doc_index(
        mut_art,
        cache_dir=full_cache,
        workspace_id=ws_id,
        profile_name="balanced",
    )
    full_bundle = run_axiom_benchmark(
        full_idx,
        tender_id=tender_id,
        workspace_id=ws_id,
        settings=full_settings,
        profile_name="balanced",
        ingestion_telemetry=full_tel,
    )
    full_ms = round((time.perf_counter() - t_full0) * 1000.0, 2)

    avg_cold = round(sum(r["end_to_end_latency_ms"] for r in cold_runs) / len(cold_runs), 2)
    avg_warm = round(sum(r["end_to_end_latency_ms"] for r in warm_runs) / len(warm_runs), 2)

    return {
        "repeats": repeats,
        "cold_cache_avg_latency_ms": avg_cold,
        "warm_cache_avg_latency_ms": avg_warm,
        "cold_cache_runs": cold_runs,
        "warm_cache_runs": warm_runs,
        "incremental_vs_full": {
            "incremental_compile_ms": inc_ms,
            "full_recompilation_ms": full_ms,
            "incremental_peak_ram_bytes": inc_ram,
            "full_peak_ram_bytes": full_bundle.peak_ram_bytes,
            "changed_documents_count": len(inc_res.changed_document_ids),
            "reused_documents_count": len(inc_res.unchanged_document_ids),
            "incremental_added_fingerprints": len(inc_res.fingerprint_diffs.added_fingerprints),
            "speedup_ratio": round(full_ms / inc_ms, 2) if inc_ms > 0 else 0.0,
        },
        "_prior_units_unused": prior_bundle.total_new_pump_units,
    }


def run_ablation_suite(
    base_artifact: GeneratedTenderArtifact,
    *,
    work_root: Path,
) -> list[AblationResult]:
    """Run controlled ablations disabling one AXIOM mechanism at a time."""
    base_cfg = get_execution_profile("balanced")
    ws_id = f"ablation-ws-{base_artifact.ground_truth.seed}"
    tender_id = base_artifact.ground_truth.tender_id

    variants = [
        ("Full AXIOM (Control)", "None", base_cfg),
        (
            "Without Residual Extraction",
            "residual_extraction",
            base_cfg.model_copy(update={"enable_residual_recovery": False}),
        ),
        (
            "Without Reverse Reconstruction",
            "reverse_reconstruction",
            base_cfg.model_copy(update={"enable_reverse_reconstruction": False}),
        ),
        (
            "Without Adaptive Routing",
            "adaptive_routing",
            base_cfg.model_copy(update={"enable_adaptive_routing": False}),
        ),
        (
            "Without Evidence Reconciliation",
            "evidence_reconciliation",
            base_cfg.model_copy(update={"enable_evidence_reconciliation": False}),
        ),
        (
            "Without Proof Caching",
            "proof_caching",
            base_cfg.model_copy(update={"enable_proof_caching": False}),
        ),
    ]

    # Add Incremental vs Full Recompilation row separately via measured latency compare
    results: list[AblationResult] = []
    full_acc = None
    full_perf = None

    for name, disabled, cfg in variants:
        cdir = work_root / f"ablation_{disabled}"
        settings = _clone_fresh_settings(cdir, base_artifact.pack_dir)
        dindex, tel = ingest_generated_pack_to_doc_index(
            base_artifact,
            cache_dir=cdir,
            workspace_id=ws_id,
            profile_name="balanced",
        )
        bundle = run_axiom_benchmark(
            dindex,
            tender_id=tender_id,
            workspace_id=ws_id,
            settings=settings,
            profile_name="balanced",
            profile_override=cfg,
            ingestion_telemetry=tel,
            system_label=name,
        )
        acc = evaluate_prediction_accuracy(bundle, base_artifact.ground_truth)
        perf = prediction_to_performance_metrics(bundle, mode_name=name)
        if full_acc is None:
            full_acc = acc
            full_perf = perf
            f1_delta = 0.0
            lat_delta = 0.0
            unsup_delta = 0.0
            note = "Reference baseline configuration with all subsystems enabled."
        else:
            f1_delta = round(acc.technical_field_f1 - full_acc.technical_field_f1, 4)
            lat_delta = round(perf.end_to_end_latency_ms - full_perf.end_to_end_latency_ms, 2)
            unsup_delta = round(acc.unsupported_claim_rate - full_acc.unsupported_claim_rate, 4)
            note = (
                f"Disabled {disabled}: F1 delta {f1_delta:+.4f}, unsupported delta {unsup_delta:+.4f}, "
                f"latency delta {lat_delta:+.2f} ms."
            )

        results.append(
            AblationResult(
                variant_name=name,
                disabled_component=disabled,
                accuracy=acc,
                performance=perf,
                f1_delta_vs_full=f1_delta,
                latency_delta_ms_vs_full=lat_delta,
                unsupported_rate_delta=unsup_delta,
                assessment=note,
            )
        )

    return results
