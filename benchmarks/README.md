# AXIOM Phase 14 — Synthetic Tender Mutation & Benchmark Suite

This directory implements AXIOM's non-confidential evaluation framework separating **synthetic generators and public fixtures** from confidential customer data (keep confidential packs inside `benchmarks/private/`, which is gitignored).

## Directory Structure

- `generators/`: Reproducible seed-driven generator creating multi-modal tender packs (`01_main_tender_invitation.pdf`, `02_pump_technical_datasheet.pdf`, `03_boq_schedule.xlsx`, `04_site_conditions_annexure.pdf`, `05_fluid_properties.xlsx`, raster `06_scanned_duty_sheet.pdf`, `07_pid_equipment_sketch.png`, and `08_addendum_corrigendum_01.pdf`) alongside ground truth.
- `mutations/`: All 21 tender mutation operators (`document_renaming`, `unit_conversion`, `header_terminology_changes`, `ocr_noise`, `image_rotation`, `superseded_sheets`, `installation_quantity_duplication`, `conflicting_specifications`, `prompt_injection_text`, etc.) with explicit semantic expectations (`invariant`, `expected_delta`, `robustness_degraded`).
- `reference_outputs/`: Typed Pydantic ground-truth contracts and public evaluation schemas.
- `baselines/`: Comparable evaluation modes for Baseline A (direct doc-to-structured), Baseline B (indexed SQLite FTS5 retrieval + extraction), and AXIOM (full architecture + ablation switches).
- `evaluators/`: Evaluates all 15 accuracy metrics, 8 injected Zero-Loss recovery scenarios, cold/warm cache & incremental amendment compilation speedups, and all 6 component ablations.
- `reports/`: Writes `benchmark_report.json` and human-readable `benchmark_report.md` from strictly observed metrics.
- `run_benchmark.py`: CLI entry point.

## Reproduction Commands

Run full benchmark suite across all evaluators, 21 mutations, Zero-Loss recovery, performance, and ablations:

```powershell
apps/api/.venv/Scripts/python.exe benchmarks/run_benchmark.py --suite all --seeds 42 101 --repeats 2
```

Run via unified AXIOM developer CLI:

```powershell
apps/api/.venv/Scripts/python.exe scripts/axiom.py benchmark
```
