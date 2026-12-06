"""Phase 14 Synthetic Tender Generator, 21 Mutations, Zero-Loss Recovery & Benchmark Tests."""

from __future__ import annotations

import json
import sys
from pathlib import Path

_API_ROOT = Path(__file__).resolve().parent.parent
_REPO_ROOT = _API_ROOT.parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from axiom.core.config import Settings  # noqa: E402
from benchmarks.baselines import run_axiom_benchmark  # noqa: E402
from benchmarks.evaluators import (  # noqa: E402
    evaluate_mutation_outcome,
    evaluate_prediction_accuracy,
    run_zero_loss_recovery_benchmark,
)
from benchmarks.generators import (  # noqa: E402
    generate_synthetic_tender_pack,
    ingest_generated_pack_to_doc_index,
)
from benchmarks.mutations import ALL_MUTATION_NAMES, apply_mutation  # noqa: E402
from benchmarks.run_benchmark import execute_benchmark_suite  # noqa: E402


def test_phase14_generator_reproducibility_and_multimodal_files(tmp_path: Path) -> None:
    art1 = generate_synthetic_tender_pack(tmp_path / "run1", seed=42, use_imperial=False)
    art2 = generate_synthetic_tender_pack(tmp_path / "run2", seed=42, use_imperial=False)

    assert art1.ground_truth.model_dump(mode="json") == art2.ground_truth.model_dump(mode="json")
    assert len(art1.files) == 8
    detected_types = {f.detected_type for f in art1.files}
    assert detected_types == {"pdf", "xlsx", "png"}
    for fspec in art1.files:
        p = Path(fspec.file_path)
        assert p.exists() and p.stat().st_size > 100
    assert art1.ground_truth.expected_total_new_pump_units in {2, 3}
    assert any(p.lifecycle_class == "existing_equipment" for p in art1.ground_truth.pumps)


def test_phase14_key_mutations_honor_semantic_expectations(tmp_path: Path) -> None:
    assert len(ALL_MUTATION_NAMES) == 21
    base = generate_synthetic_tender_pack(tmp_path / "base", seed=42, use_imperial=False)
    base_cdir = tmp_path / "base_cache"
    b_settings = Settings(
        _env_file=None,
        cache_location=base_cdir,
        storage_location=Path(base.pack_dir),
        export_location=base_cdir / "exports",
        ai_provider="rules_only",
    )
    b_idx, b_tel = ingest_generated_pack_to_doc_index(
        base, cache_dir=base_cdir, workspace_id="p14-mut-ws", profile_name="balanced"
    )
    b_pred = run_axiom_benchmark(
        b_idx,
        tender_id=base.ground_truth.tender_id,
        workspace_id="p14-mut-ws",
        settings=b_settings,
        ingestion_telemetry=b_tel,
    )
    b_acc = evaluate_prediction_accuracy(b_pred, base.ground_truth)

    checked_ops = (
        "document_renaming",
        "unit_conversion",
        "header_terminology_changes",
        "superseded_sheets",
        "installation_quantity_duplication",
        "existing_equipment_insertion",
        "conflicting_specifications",
        "additional_amendments",
        "nested_and_or_conditions",
        "exceptions",
        "prompt_injection_text",
    )
    for mname in checked_ops:
        mart = apply_mutation(base, mname, output_root=tmp_path / "muts")
        mcdir = tmp_path / f"cache_{mname}"
        m_settings = Settings(
            _env_file=None,
            cache_location=mcdir,
            storage_location=Path(mart.pack_dir),
            export_location=mcdir / "exports",
            ai_provider="rules_only",
        )
        m_idx, m_tel = ingest_generated_pack_to_doc_index(
            mart, cache_dir=mcdir, workspace_id=f"ws_{mname}", profile_name="balanced"
        )
        m_pred = run_axiom_benchmark(
            m_idx,
            tender_id=mart.ground_truth.tender_id,
            workspace_id=f"ws_{mname}",
            settings=m_settings,
            ingestion_telemetry=m_tel,
        )
        m_acc = evaluate_prediction_accuracy(m_pred, mart.ground_truth)
        res = evaluate_mutation_outcome(
            baseline_pred=b_pred,
            baseline_acc=b_acc,
            mutated_artifact=mart,
            mutated_pred=m_pred,
            mutated_acc=m_acc,
        )
        assert res.passed, f"Mutation '{mname}' failed: {res.summary}"


def test_phase14_zero_loss_recovery_fixes_omissions_and_rejects_hallucinations() -> None:
    zl = run_zero_loss_recovery_benchmark()
    assert zl.total_injected_flaws == 8
    assert zl.recovered_omissions == 5
    assert zl.rejected_hallucinations == 2
    assert zl.flag_caught_issues == 1
    assert zl.remaining_unresolved_errors == 0
    assert zl.false_recovery_rate == 0.0


def test_phase14_suite_runner_generates_factual_json_and_markdown_reports(tmp_path: Path) -> None:
    out_dir = tmp_path / "bench_reports"
    report, json_path, md_path = execute_benchmark_suite(
        suite="all",
        seeds=[42, 101],
        repeats=1,
        output_dir=out_dir,
        mutations_subset=["document_renaming", "unit_conversion", "prompt_injection_text"],
    )
    assert json_path.exists() and md_path.exists()
    raw = json.loads(json_path.read_text(encoding="utf-8"))
    assert raw["benchmark_version"] == "axiom-phase14-v1"
    assert len(raw["baseline_comparisons"]) == 3
    names = [b["system_name"] for b in raw["baseline_comparisons"]]
    assert any("Baseline A" in n for n in names)
    assert any("Baseline B" in n for n in names)
    assert any("AXIOM" in n for n in names)

    # Incremental compilation must demonstrably reuse untouched docs cleanly
    inc = raw["cold_vs_warm_vs_incremental"]["incremental_vs_full"]
    assert inc["reused_documents_count"] >= 7
    assert inc["changed_documents_count"] == 1
    assert len(raw["ablation_results"]) >= 6

    md_text = md_path.read_text(encoding="utf-8")
    assert "Baseline A vs Baseline B vs AXIOM" in md_text
    assert "Component Ablation Experiments" in md_text
    assert "Honest Limitations" in md_text
