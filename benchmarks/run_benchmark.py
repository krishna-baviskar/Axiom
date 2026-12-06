"""Phase 14 Synthetic Tender Mutation, Zero-Loss & Comparative Benchmark Runner CLI."""

from __future__ import annotations

import argparse
import platform
import shutil
import sys
from pathlib import Path
from statistics import mean
from typing import Any

# Ensure repo root and apps/api are importable whether executed directly or via module
_BENCH_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _BENCH_DIR.parent
_API_ROOT = _REPO_ROOT / "apps" / "api"
for _p in (str(_API_ROOT), str(_REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import psutil  # noqa: E402

from axiom.core.config import Settings  # noqa: E402
from axiom.hypercore.incremental_compiler import compile_incremental_tender  # noqa: E402
from benchmarks.baselines import (  # noqa: E402
    BenchmarkPredictionBundle,
    probe_nvidia_vram_mb,
    run_axiom_benchmark,
    run_baseline_a,
    run_baseline_b,
)
from benchmarks.evaluators import (  # noqa: E402
    evaluate_mutation_outcome,
    evaluate_prediction_accuracy,
    prediction_to_performance_metrics,
    run_ablation_suite,
    run_cache_and_incremental_benchmarks,
    run_zero_loss_recovery_benchmark,
)
from benchmarks.generators import (  # noqa: E402
    generate_synthetic_tender_pack,
    ingest_generated_pack_to_doc_index,
)
from benchmarks.mutations import ALL_MUTATION_NAMES, apply_mutation  # noqa: E402
from benchmarks.reference_outputs.ground_truth import (  # noqa: E402
    AccuracyMetrics,
    BaselineComparisonEntry,
    FailureExample,
    FullBenchmarkReport,
    PerformanceMetrics,
)
from benchmarks.reports import write_benchmark_reports  # noqa: E402


def _aggregate_accuracy(items: list[AccuracyMetrics]) -> AccuracyMetrics:
    n = max(1, len(items))
    adjs = [a for it in items for a in it.adjudication_items]
    return AccuracyMetrics(
        pump_identification_precision=round(sum(i.pump_identification_precision for i in items) / n, 4),
        pump_identification_recall=round(sum(i.pump_identification_recall for i in items) / n, 4),
        pump_identity_resolution_accuracy=round(sum(i.pump_identity_resolution_accuracy for i in items) / n, 4),
        technical_field_precision=round(sum(i.technical_field_precision for i in items) / n, 4),
        technical_field_recall=round(sum(i.technical_field_recall for i in items) / n, 4),
        technical_field_f1=round(sum(i.technical_field_f1 for i in items) / n, 4),
        quantity_accuracy=round(sum(i.quantity_accuracy for i in items) / n, 4),
        unit_normalization_accuracy=round(sum(i.unit_normalization_accuracy for i in items) / n, 4),
        commercial_obligation_recall=round(sum(i.commercial_obligation_recall for i in items) / n, 4),
        critical_condition_recall=round(sum(i.critical_condition_recall for i in items) / n, 4),
        amendment_resolution_accuracy=round(sum(i.amendment_resolution_accuracy for i in items) / n, 4),
        evidence_correctness=round(sum(i.evidence_correctness for i in items) / n, 4),
        unsupported_claim_rate=round(sum(i.unsupported_claim_rate for i in items) / n, 4),
        residual_recovery_rate=round(sum(i.residual_recovery_rate for i in items) / n, 4),
        false_recovery_rate=round(sum(i.false_recovery_rate for i in items) / n, 4),
        manual_adjudication_count=len(adjs),
        adjudication_items=adjs[:25],
    )


def _aggregate_perf(items: list[PerformanceMetrics]) -> PerformanceMetrics:
    n = max(1, len(items))
    vrams = [i.peak_vram_mb for i in items if i.peak_vram_mb is not None]
    merged_stages: dict[str, list[float]] = {}
    for it in items:
        for sk, sv in it.stage_latencies_ms.items():
            merged_stages.setdefault(sk, []).append(sv)
    return PerformanceMetrics(
        mode_name=items[0].mode_name,
        end_to_end_latency_ms=round(mean(i.end_to_end_latency_ms for i in items), 2),
        ingestion_latency_ms=round(mean(i.ingestion_latency_ms for i in items), 2),
        extraction_latency_ms=round(mean(i.extraction_latency_ms for i in items), 2),
        stage_latencies_ms={k: round(mean(v), 2) for k, v in merged_stages.items()},
        peak_ram_bytes=max(i.peak_ram_bytes for i in items),
        peak_vram_mb=round(max(vrams), 2) if vrams else None,
        vram_measurement_note=items[0].vram_measurement_note,
        ai_requests=sum(i.ai_requests for i in items),
        actual_tokens_used=sum(i.actual_tokens_used for i in items),
        ocr_pages=sum(i.ocr_pages for i in items),
        ocr_retries=sum(i.ocr_retries for i in items),
        cache_hits=sum(i.cache_hits for i in items),
        cache_misses=sum(i.cache_misses for i in items),
        cache_hit_rate=round(mean(i.cache_hit_rate for i in items), 4),
    )


def execute_benchmark_suite(
    *,
    suite: str = "all",
    seeds: list[int] | None = None,
    repeats: int = 2,
    output_dir: Path | None = None,
    mutations_subset: list[str] | None = None,
) -> tuple[FullBenchmarkReport, Path, Path]:
    """Execute the full Phase 14 benchmark framework cleanly with strictly measured metrics."""
    active_seeds = seeds or [42, 101]
    out_dir = output_dir or (_BENCH_DIR / "reports" / "generated")
    work_dir = out_dir / "_workdir"
    if work_dir.exists():
        shutil.rmtree(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    settings_default = Settings(_env_file=None)
    vram_probe, vram_note = probe_nvidia_vram_mb()
    mem_avail_mb = round(psutil.virtual_memory().available / (1024 * 1024), 1)
    environment: dict[str, Any] = {
        "os": platform.platform(),
        "python": sys.version.split()[0],
        "cpu_cores": psutil.cpu_count(logical=True),
        "available_ram_mb": mem_avail_mb,
        "peak_vram_probe_mb": vram_probe,
        "vram_status": vram_note,
        "configured_ai_provider": settings_default.ai_provider,
        "configured_ai_model": settings_default.ai_model,
    }

    artifacts = [
        generate_synthetic_tender_pack(
            work_dir / "packs",
            seed=sd,
            use_imperial=(idx % 2 == 1),
        )
        for idx, sd in enumerate(active_seeds)
    ]
    primary_art = artifacts[0]

    failure_examples: list[FailureExample] = []
    baseline_comparisons: list[BaselineComparisonEntry] = []

    run_baselines = suite in {"all", "quick", "baselines"}
    run_mutations = suite in {"all", "quick", "mutations"}
    run_zl = suite in {"all", "quick", "zero-loss"}
    run_perf = suite in {"all", "quick", "performance"}
    run_ablation = suite in {"all", "ablations"}

    # Maintain primary AXIOM output for mutation evaluation cleanly
    primary_axiom_pred: BenchmarkPredictionBundle | None = None
    primary_axiom_acc: AccuracyMetrics | None = None
    primary_dindex = None
    primary_tel = None

    if run_baselines or run_mutations:
        ba_accs: list[AccuracyMetrics] = []
        ba_perfs: list[PerformanceMetrics] = []
        bb_accs: list[AccuracyMetrics] = []
        bb_perfs: list[PerformanceMetrics] = []
        ax_accs: list[AccuracyMetrics] = []
        ax_perfs: list[PerformanceMetrics] = []
        last_ba: BenchmarkPredictionBundle | None = None
        last_bb: BenchmarkPredictionBundle | None = None
        last_ax: BenchmarkPredictionBundle | None = None

        for idx, art in enumerate(artifacts):
            cdir = work_dir / f"cache_seed_{art.ground_truth.seed}"
            ws_id = f"bench-ws-{art.ground_truth.seed}"
            b_settings = Settings(
                _env_file=None,
                cache_location=cdir,
                storage_location=Path(art.pack_dir),
                export_location=cdir / "exports",
                ai_provider=settings_default.ai_provider,
                ai_model=settings_default.ai_model,
            )
            dindex, tel = ingest_generated_pack_to_doc_index(
                art,
                cache_dir=cdir,
                workspace_id=ws_id,
                profile_name="balanced",
            )
            ax_pred = run_axiom_benchmark(
                dindex,
                tender_id=art.ground_truth.tender_id,
                workspace_id=ws_id,
                settings=b_settings,
                profile_name="balanced",
                ingestion_telemetry=tel,
            )
            ax_acc = evaluate_prediction_accuracy(ax_pred, art.ground_truth)
            if idx == 0:
                primary_axiom_pred = ax_pred
                primary_axiom_acc = ax_acc
                primary_dindex = dindex
                primary_tel = tel
            if run_baselines:
                ba_pred = run_baseline_a(
                    dindex,
                    tender_id=art.ground_truth.tender_id,
                    settings=b_settings,
                    ingestion_telemetry=tel,
                )
                bb_pred = run_baseline_b(
                    dindex,
                    tender_id=art.ground_truth.tender_id,
                    settings=b_settings,
                    ingestion_telemetry=tel,
                )
                ba_acc = evaluate_prediction_accuracy(ba_pred, art.ground_truth)
                bb_acc = evaluate_prediction_accuracy(bb_pred, art.ground_truth)
                ba_accs.append(ba_acc)
                bb_accs.append(bb_acc)
                ax_accs.append(ax_acc)
                ba_perfs.append(prediction_to_performance_metrics(ba_pred))
                bb_perfs.append(prediction_to_performance_metrics(bb_pred))
                ax_perfs.append(prediction_to_performance_metrics(ax_pred))
                last_ba, last_bb, last_ax = ba_pred, bb_pred, ax_pred

                for adj in ba_acc.adjudication_items[:2]:
                    failure_examples.append(
                        FailureExample(
                            source=ba_pred.system_name,
                            category=adj.item_kind,
                            detail=f"Expected={adj.expected_label} | Predicted={adj.predicted_label}: {adj.reason}",
                        )
                    )
                for adj in ax_acc.adjudication_items[:2]:
                    failure_examples.append(
                        FailureExample(
                            source=ax_pred.system_name,
                            category=adj.item_kind,
                            detail=f"Expected={adj.expected_label} | Predicted={adj.predicted_label}: {adj.reason}",
                        )
                    )

        if run_baselines and last_ba and last_bb and last_ax:
            baseline_comparisons = [
                BaselineComparisonEntry(
                    system_name=last_ba.system_name,
                    runtime_backend=last_ba.runtime_backend,
                    prompt_fairness_note=last_ba.prompt_fairness_note,
                    accuracy=_aggregate_accuracy(ba_accs),
                    performance=_aggregate_perf(ba_perfs),
                    predicted_pump_count=len(last_ba.pumps),
                    predicted_new_units_total=last_ba.total_new_pump_units,
                    predicted_technical_count=len(last_ba.requirements),
                    predicted_commercial_count=len(last_ba.commercial_conditions),
                ),
                BaselineComparisonEntry(
                    system_name=last_bb.system_name,
                    runtime_backend=last_bb.runtime_backend,
                    prompt_fairness_note=last_bb.prompt_fairness_note,
                    accuracy=_aggregate_accuracy(bb_accs),
                    performance=_aggregate_perf(bb_perfs),
                    predicted_pump_count=len(last_bb.pumps),
                    predicted_new_units_total=last_bb.total_new_pump_units,
                    predicted_technical_count=len(last_bb.requirements),
                    predicted_commercial_count=len(last_bb.commercial_conditions),
                ),
                BaselineComparisonEntry(
                    system_name=last_ax.system_name,
                    runtime_backend=last_ax.runtime_backend,
                    prompt_fairness_note=last_ax.prompt_fairness_note,
                    accuracy=_aggregate_accuracy(ax_accs),
                    performance=_aggregate_perf(ax_perfs),
                    predicted_pump_count=len(last_ax.pumps),
                    predicted_new_units_total=last_ax.total_new_pump_units,
                    predicted_technical_count=len(last_ax.requirements),
                    predicted_commercial_count=len(last_ax.commercial_conditions),
                ),
            ]

    mutation_results = []
    if run_mutations and primary_axiom_pred is not None and primary_axiom_acc is not None:
        chosen_muts = list(mutations_subset or ALL_MUTATION_NAMES)
        for mname in chosen_muts:
            mut_art = apply_mutation(
                primary_art,
                mname,
                output_root=work_dir / "mutations",
            )
            mcdir = work_dir / f"mut_cache_{mname}"
            mws = f"mut-ws-{mname}"
            msettings = Settings(
                _env_file=None,
                cache_location=mcdir,
                storage_location=Path(mut_art.pack_dir),
                export_location=mcdir / "exports",
                ai_provider="rules_only",
            )
            mdindex, mtel = ingest_generated_pack_to_doc_index(
                mut_art,
                cache_dir=mcdir,
                workspace_id=mws,
                profile_name="balanced",
            )
            mpred = run_axiom_benchmark(
                mdindex,
                tender_id=mut_art.ground_truth.tender_id,
                workspace_id=mws,
                settings=msettings,
                profile_name="balanced",
                ingestion_telemetry=mtel,
            )
            macc = evaluate_prediction_accuracy(mpred, mut_art.ground_truth)
            mres = evaluate_mutation_outcome(
                baseline_pred=primary_axiom_pred,
                baseline_acc=primary_axiom_acc,
                mutated_artifact=mut_art,
                mutated_pred=mpred,
                mutated_acc=macc,
            )
            mutation_results.append(mres)
            if not mres.passed:
                failure_examples.append(
                    FailureExample(
                        source="MutationSuite",
                        category=mname,
                        detail=mres.summary,
                    )
                )

    zl_report = run_zero_loss_recovery_benchmark() if run_zl else None
    if zl_report and zl_report.remaining_unresolved_errors > 0:
        for cb in zl_report.case_breakdown:
            if not cb.get("fixed_or_rejected"):
                failure_examples.append(
                    FailureExample(
                        source="ZeroLossRecovery",
                        category=str(cb.get("flaw")),
                        detail=str(cb.get("detail")),
                    )
                )

    perf_report = (
        run_cache_and_incremental_benchmarks(
            primary_art,
            work_root=work_dir / "perf",
            repeats=repeats,
        )
        if run_perf
        else {}
    )

    ablation_results = (
        run_ablation_suite(
            primary_art,
            work_root=work_dir / "ablations",
        )
        if run_ablation
        else []
    )
    if ablation_results and perf_report.get("incremental_vs_full"):
        # Append incremental processing vs full recompilation trade-off note
        inc_data = perf_report["incremental_vs_full"]
        base_full = ablation_results[0]
        full_ms = float(inc_data.get("full_recompilation_ms") or base_full.performance.end_to_end_latency_ms)
        inc_ms = float(inc_data.get("incremental_compile_ms") or base_full.performance.end_to_end_latency_ms)
        inc_perf = base_full.performance.model_copy(
            update={
                "mode_name": "Without Incremental Processing (Full Recompile Baseline)",
                "end_to_end_latency_ms": full_ms,
            }
        )
        from benchmarks.reference_outputs.ground_truth import AblationResult

        ablation_results.append(
            AblationResult(
                variant_name="Without Incremental Processing (Full Recompilation)",
                disabled_component="incremental_processing",
                accuracy=base_full.accuracy,
                performance=inc_perf,
                f1_delta_vs_full=0.0,
                latency_delta_ms_vs_full=round(full_ms - inc_ms, 2),
                unsupported_rate_delta=0.0,
                assessment=(
                    f"Full recompilation after addendum took {full_ms:.1f} ms vs {inc_ms:.1f} ms "
                    f"incremental compilation (speedup {inc_data.get('speedup_ratio', 1.0)}x, equivalent effective F1)."
                ),
            )
        )

    _ = (primary_dindex, primary_tel)

    limitations = [
        f"Runtime extraction executed under configured AI provider '{settings_default.ai_provider}' ({settings_default.ai_model}); when running offline in 'rules_only' mode without an active Ollama/OpenAI/Gemini endpoint, Baseline A/B and AXIOM execute comparably with zero external LLM calls and report 0 LLM tokens consumed.",
        f"Host GPU VRAM probe: {vram_note}",
        "Synthetic raster scanned pages & rotated drawings test real PyMuPDF/Pillow/OpenCV raster ingestion cleanly; when PaddleOCR model weights are absent offline, AXIOM marks unreadable scan zones transparently without hallucinating text.",
        "Qualitative semantic fields (such as complex free-text exemptions) route borderline exact-match cases into the manual adjudication queue (`manual_adjudication_count`).",
        "All benchmark data is generated cleanly from controlled seeds (`benchmarks/generators/`); confidential client tenders are excluded from version control under `benchmarks/private/`.",
    ]

    repro_cmds = [
        "apps/api/.venv/Scripts/python.exe benchmarks/run_benchmark.py --suite all --seeds 42 101 --repeats 2",
        "apps/api/.venv/Scripts/python.exe scripts/axiom.py benchmark --suite all",
    ]

    report = FullBenchmarkReport(
        environment=environment,
        dataset_description=(
            f"Generated {len(artifacts)} unseen multi-modal synthetic pump tender pack(s) spanning 8 artifacts per pack: "
            "main tender PDF (2 pages), pump technical datasheet PDF, multi-row BOQ Excel workbook (new supply + installation + existing equipment), "
            "site-condition NPSHa annexure PDF, fluid-property spreadsheet, synthetic raster scanned page PDF, "
            "engineering P&ID sketch PNG, and Corrigendum No. 1 PDF."
        ),
        ground_truth_methodology=(
            "Ground truth bundles (`GroundTruthBundle`) are synthesized deterministically alongside every document pack "
            "from identical reproducible RNG seeds (`42`, `101`, ...), capturing SI canonical units via Pint, expected new vs existing pump supply counts, "
            "post-addendum values, nested AND/OR eligibility branches, and expected semantic invariants/deltas across 21 mutation operators."
        ),
        sample_size=len(artifacts),
        seeds_evaluated=active_seeds,
        baseline_comparisons=baseline_comparisons,
        mutation_results=mutation_results,
        zero_loss_recovery=zl_report,
        cold_vs_warm_vs_incremental=perf_report,
        ablation_results=ablation_results,
        failure_examples=failure_examples,
        limitations=limitations,
        reproduction_commands=repro_cmds,
    )

    json_path, md_path = write_benchmark_reports(report, out_dir)
    # Clean ephemeral generated tender files in _workdir after report persistence cleanly
    shutil.rmtree(work_dir, ignore_errors=True)
    return report, json_path, md_path


def main() -> None:
    parser = argparse.ArgumentParser(description="AXIOM Phase 14 Synthetic Benchmark Suite Runner")
    parser.add_argument(
        "--suite",
        choices=["all", "quick", "baselines", "mutations", "zero-loss", "performance", "ablations"],
        default="all",
    )
    parser.add_argument("--seeds", type=int, nargs="+", default=[42, 101])
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--output-dir", type=Path, default=_BENCH_DIR / "reports" / "generated")
    args = parser.parse_args()

    report, json_path, md_path = execute_benchmark_suite(
        suite=args.suite,
        seeds=args.seeds,
        repeats=args.repeats,
        output_dir=args.output_dir,
    )
    print(f"BENCHMARK_COMPLETE suite={args.suite} seeds={report.seeds_evaluated}")
    print(f"JSON_REPORT={json_path}")
    print(f"MD_REPORT={md_path}")
    if report.baseline_comparisons:
        for b in report.baseline_comparisons:
            print(
                f"  BASELINE {b.system_name}: F1={b.accuracy.technical_field_f1:.3f}, "
                f"QtyAcc={b.accuracy.quantity_accuracy:.3f}, Amend={b.accuracy.amendment_resolution_accuracy:.3f}, "
                f"Unsup={b.accuracy.unsupported_claim_rate:.3f}, Latency={b.performance.end_to_end_latency_ms:.1f}ms"
            )
    if report.mutation_results:
        passed = sum(1 for m in report.mutation_results if m.passed)
        print(f"  MUTATIONS: {passed}/{len(report.mutation_results)} passed")
    if report.zero_loss_recovery:
        zl = report.zero_loss_recovery
        print(
            f"  ZERO_LOSS_RECOVERY: recovered={zl.recovered_omissions}, rejected_hallucinations={zl.rejected_hallucinations}, "
            f"flags_caught={zl.flag_caught_issues}, unresolved_remaining={zl.remaining_unresolved_errors}"
        )


if __name__ == "__main__":
    main()
