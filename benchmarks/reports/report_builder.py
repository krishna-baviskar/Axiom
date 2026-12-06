"""Generate strictly factual JSON and human-readable Markdown Phase 14 benchmark reports."""

from __future__ import annotations

from pathlib import Path

from benchmarks.reference_outputs.ground_truth import FullBenchmarkReport


def render_markdown_report(report: FullBenchmarkReport) -> str:
    """Render an auditable, non-fabricated Markdown benchmark report."""
    lines: list[str] = [
        "# AXIOM Phase 14 — Synthetic Tender Mutation & Benchmark Report",
        "",
        f"- **Generated At:** {report.generated_at.isoformat()}",
        f"- **Benchmark Version:** `{report.benchmark_version}`",
        f"- **Synthetic Fixture Mode:** `{report.is_synthetic}` (Zero confidential client data used)",
        f"- **Sample Size:** {report.sample_size} tender pack(s), seeds `{report.seeds_evaluated}`",
        "",
        "## 1. Environment & Runtime Configuration",
    ]
    for k, v in report.environment.items():
        lines.append(f"- **{k}:** `{v}`")

    lines.extend(
        [
            "",
            "## 2. Dataset & Ground-Truth Methodology",
            report.dataset_description,
            "",
            report.ground_truth_methodology,
            "",
            "## 3. Baseline A vs Baseline B vs AXIOM (15 Accuracy Metrics + Performance)",
            "",
            "| System | Backend | Pump P/R | ID Res | Tech P / R / F1 | Qty Acc | Unit Norm | Comm Rec | Crit Rec | Amend Acc | Ev Corr | Unsup Rate | Res Rec | Latency (ms) | Peak RAM (MB) |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for b in report.baseline_comparisons:
        a = b.accuracy
        p = b.performance
        ram_mb = round(p.peak_ram_bytes / (1024 * 1024), 2)
        lines.append(
            f"| {b.system_name} | `{b.runtime_backend}` | "
            f"{a.pump_identification_precision:.2f}/{a.pump_identification_recall:.2f} | "
            f"{a.pump_identity_resolution_accuracy:.2f} | "
            f"{a.technical_field_precision:.2f}/{a.technical_field_recall:.2f}/{a.technical_field_f1:.2f} | "
            f"{a.quantity_accuracy:.2f} | {a.unit_normalization_accuracy:.2f} | "
            f"{a.commercial_obligation_recall:.2f} | {a.critical_condition_recall:.2f} | "
            f"{a.amendment_resolution_accuracy:.2f} | {a.evidence_correctness:.2f} | "
            f"{a.unsupported_claim_rate:.2f} | {a.residual_recovery_rate:.2f} | "
            f"{p.end_to_end_latency_ms:.1f} | {ram_mb:.2f} |"
        )
    lines.append("")
    for b in report.baseline_comparisons:
        lines.append(
            f"- **{b.system_name}** ({b.performance.vram_measurement_note}): "
            f"{b.prompt_fairness_note} "
            f"(AI calls={b.performance.ai_requests}, tokens={b.performance.actual_tokens_used}, "
            f"OCR pages={b.performance.ocr_pages}, cache hit rate={b.performance.cache_hit_rate:.2%}, "
            f"false recovery={b.accuracy.false_recovery_rate:.2f}, "
            f"adjudications={b.accuracy.manual_adjudication_count})."
        )

    if report.mutation_results:
        passed_cnt = sum(1 for m in report.mutation_results if m.passed)
        lines.extend(
            [
                "",
                f"## 4. Mutation Operator Suite ({passed_cnt}/{len(report.mutation_results)} Passed)",
                "",
                "| Mutation Operator | Expectation | Passed | Base -> Mut Qty | Base -> Mut F1 | Outcome |",
                "|---|---|---|---:|---:|---|",
            ]
        )
        for m in report.mutation_results:
            lines.append(
                f"| `{m.mutation_name}` | `{m.semantic_expectation}` | "
                f"{'PASS' if m.passed else 'FAIL'} | {m.baseline_new_units} -> {m.mutated_new_units} | "
                f"{m.baseline_f1:.2f} -> {m.mutated_f1:.2f} | {m.summary} |"
            )

    if report.zero_loss_recovery is not None:
        zl = report.zero_loss_recovery
        lines.extend(
            [
                "",
                "## 5. Zero-Loss Recovery Benchmark (8 Injected Flaws)",
                f"- **Total Injected Flaws:** {zl.total_injected_flaws}",
                f"- **Recovered Omissions:** {zl.recovered_omissions}",
                f"- **Rejected Hallucinations:** {zl.rejected_hallucinations}",
                f"- **Flagged Challenges/Issues:** {zl.flag_caught_issues}",
                f"- **Remaining Unresolved Errors:** {zl.remaining_unresolved_errors}",
                f"- **Omission Recovery Rate:** {zl.recovery_rate:.2%}",
                f"- **Hallucination Rejection Rate:** {zl.hallucination_rejection_rate:.2%}",
                f"- **False Recovery Rate:** {zl.false_recovery_rate:.2%}",
                "",
                "| Flaw Scenario | Resolved/Caught | Observed Detail |",
                "|---|---|---|",
            ]
        )
        for c in zl.case_breakdown:
            lines.append(
                f"| `{c.get('flaw')}` | {'YES' if c.get('fixed_or_rejected') else 'NO'} | {c.get('detail')} |"
            )

    if report.cold_vs_warm_vs_incremental:
        p = report.cold_vs_warm_vs_incremental
        inc = p.get("incremental_vs_full") or {}
        lines.extend(
            [
                "",
                "## 6. Performance, Cache & Incremental Processing",
                f"- **Repeated Runs:** {p.get('repeats', 1)}",
                f"- **Cold Cache Average Latency:** {p.get('cold_cache_avg_latency_ms', 0.0)} ms",
                f"- **Warm Cache Average Latency:** {p.get('warm_cache_avg_latency_ms', 0.0)} ms",
                f"- **Incremental Amendment Recompile Latency:** {inc.get('incremental_compile_ms', 0.0)} ms (reused {inc.get('reused_documents_count', 0)} unchanged doc(s), changed {inc.get('changed_documents_count', 0)} doc(s))",
                f"- **Full Recompilation Latency:** {inc.get('full_recompilation_ms', 0.0)} ms (measured speedup ratio: {inc.get('speedup_ratio', 0.0)}x)",
            ]
        )

    if report.ablation_results:
        lines.extend(
            [
                "",
                "## 7. Component Ablation Experiments",
                "",
                "| Variant | Disabled Component | Tech F1 | F1 Delta | Unsup Rate | Latency (ms) | Latency Delta | Assessment |",
                "|---|---|---:|---:|---:|---:|---:|---|",
            ]
        )
        for ab in report.ablation_results:
            lines.append(
                f"| {ab.variant_name} | `{ab.disabled_component}` | "
                f"{ab.accuracy.technical_field_f1:.3f} | {ab.f1_delta_vs_full:+.3f} | "
                f"{ab.accuracy.unsupported_claim_rate:.3f} | {ab.performance.end_to_end_latency_ms:.1f} | "
                f"{ab.latency_delta_ms_vs_full:+.1f} | {ab.assessment} |"
            )

    lines.extend(["", "## 8. Observed Failure Examples & Adjudication Notes"])
    if not report.failure_examples:
        lines.append("- Zero hard failures recorded in this run; check metric tables and manual adjudication queues above for boundary misses.")
    else:
        for fe in report.failure_examples[:25]:
            lines.append(f"- **[{fe.source} | {fe.category}]** {fe.detail}")

    lines.extend(["", "## 9. Honest Limitations"])
    for lim in report.limitations:
        lines.append(f"- {lim}")

    lines.extend(["", "## 10. Reproduction Instructions", "```bash"])
    lines.extend(report.reproduction_commands)
    lines.append("```")
    return "\n".join(lines) + "\n"


def write_benchmark_reports(report: FullBenchmarkReport, output_dir: Path) -> tuple[Path, Path]:
    """Write machine-readable JSON report and human-readable Markdown report."""
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "benchmark_report.json"
    md_path = output_dir / "benchmark_report.md"
    json_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    md_path.write_text(render_markdown_report(report), encoding="utf-8")
    return json_path, md_path
