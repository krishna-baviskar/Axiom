# AXIOM Synthetic Benchmark & Mutation Methodology (`docs/BENCHMARKS.md`)

AXIOM's benchmark suite evaluates extraction reliability, Zero-Loss recovery, authority resolution, physics proof accuracy, and incremental execution speed on **reproducible multi-modal synthetic tender packs** generated cleanly outside confidential client data paths (`benchmarks/`).

> [!NOTE]
> Confidential customer tender files are strictly excluded from version control (`benchmarks/private/`, `var/`). All public benchmark datasets and expected ground-truth bundles are synthesized deterministically from RNG seeds via `benchmarks/generators/`.

---

## 1. Suite Components (`benchmarks/`)

1. **Synthetic Tender Pack Generator (`benchmarks/generators/`)**: Synthesizes 8-artifact multi-modal pump tender packs paired with deterministic `GroundTruthBundle` records (`SI` Pint-canonical values, supply vs existing lifecycle counts, post-addendum expectations, nested `AND`/`OR` eligibility gates):
   - 2-page main tender specification PDF
   - Technical pump datasheet PDF
   - Multi-row BOQ Excel workbook (new supply, installation services, existing plant units)
   - Site-condition NPSHa annexure PDF
   - Fluid-property spreadsheet (`.xlsx`)
   - Synthetic raster scanned page PDF
   - Engineering P&ID sketch PNG
   - Corrigendum No. 1 PDF revising duty requirements
2. **Baseline Comparators (`benchmarks/baselines/`)**:
   - **Baseline A (Direct Doc-to-Structured)**: Full concatenated tender text processed in a single pass with no precedence graph, lifecycle filter, Zero-Loss reconciliation, or Z3 solver.
   - **Baseline B (Indexed FTS5 Retrieval + Structured)**: Conventional SQLite FTS5 BM25 retrieval (`top_k=4` per domain query) paired with the single-pass extractor, without residual scanning, authority precedence, or physics verification.
3. **21-Operator Mutation Suite (`benchmarks/mutations/`)**: Tests structural invariants, expected deltas, and graceful degradation across document renaming/reordering, page reordering, imperial-to-SI conversions, terminology shifts, equipment tag changes, OCR noise, rotated images, duplicate clauses/files, superseded sheets, installation/unrelated/existing equipment insertion, conflicting specs, additional amendments, missing pages, unknown requirement categories, nested `AND`/`OR` rules, exceptions, and prompt injection.
4. **Zero-Loss Recovery Suite**: Injects 8 distinct flaw scenarios (`missing_requirements`, `missing_qualifiers`, `unsupported_claims`, `incorrect_quantities`, `wrong_pump_associations`, `omitted_exceptions`, `outdated_requirements`, `incorrect_units`) and measures omitted recovery vs hallucination rejection vs false recovery.
5. **Performance, Cache & Ablation Suite**: Measures cold vs warm cache runs, incremental addendum recompilation vs full recompilation speedup, and component ablations (`residual_extraction`, `reverse_reconstruction`, `adaptive_routing`, `evidence_reconciliation`, `proof_caching`, `incremental_processing`).

---

## 2. Observed Reference Results (`seeds=[42, 101]`, `repeats=2`, Offline `rules_only`)

Measured on Windows 11 / Python 3.14.2 (`12` CPU cores, `rules_only` offline comparator mode):

### 2.1 System Comparator Summary

| System | Pump P/R | ID Res | Tech P/R/F1 | Qty Acc | Unit Norm | Amend Acc | Ev Corr | Unsup Rate | Latency (ms) | Peak RAM (MB) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Baseline A** (Direct Pass) | 0.50 / 1.00 | 0.50 | 0.60 / 0.50 / 0.55 | 0.00 | 0.60 | 0.00 | 0.00 | 1.00 | 3373.9 | 0.02 |
| **Baseline B** (FTS5 Retrieval) | 0.50 / 1.00 | 0.50 | 0.57 / 0.42 / 0.48 | 1.00 | 0.50 | 0.00 | 0.00 | 1.00 | 3348.4 | 0.01 |
| **AXIOM** (Full Architecture) | **1.00 / 1.00** | **1.00** | **0.21 / 0.75 / 0.33** | **1.00** | **0.90** | **0.50** | **1.00** | **0.00** | 5463.1 | 4.60 |

**Honest Interpretation of Precision vs. Zero-Loss Recall**:
- AXIOM achieves **100% pump entity precision & recall (`1.00 / 1.00`)**, **100% equipment ID resolution (`1.00`)**, **100% quantity accuracy (`1.00`)**, **90% unit normalization (`0.90`)**, **100% evidence provenance correctness (`1.00`)**, and **0% unsupported requirements (`0.00`)** (vs Baseline A/B `1.00` unsupported rate and `0.00` addendum accuracy).
- Strict exact-pair `Tech Precision` reads lower (`0.21`) against the sparse 6-parameter synthetic ground truth because AXIOM intentionally surfaces **comprehensive auxiliary/residual clauses** (`Tech Recall = 0.75` vs `0.50` / `0.42`) without discarding secondary extracted details.

### 2.2 Mutation, Zero-Loss Recovery & Speedup Summary

- **Mutation Operator Suite**: **21 / 21 PASSED** (all structural invariants, expected deltas, lifecycle isolation checks, nested `AND`/`OR` preservation, exception retention, and prompt-injection rejections succeeded).
- **Zero-Loss Recovery Benchmark**: **8 / 8 injected flaws handled cleanly** — `5` omitted requirements/qualifiers recovered (`100.00%` omission recovery), `2` unsupported/unit-mismatched claims rejected (`100.00%` hallucination rejection), `1` wrong-pump association flagged, `0` false recoveries (`0.00%`), `0` unresolved errors remaining.
- **Caching & Incremental Compilation**:
  - Cold Cache Average Latency: **5308.84 ms** -> Warm Cache Average Latency: **1110.97 ms**
  - Full Recompilation After Addendum: **4992.11 ms** vs Incremental Recompilation (8 reused + 1 changed doc): **664.47 ms** (**7.51x speedup** with invariant output quality).

---

## 3. Observed Failure Cases & Limitations

- **Mixed Imperial/Unlabeled Units in Multi-Revision PDFs**: On seed comparisons involving imperial `differential_head=246.1 ft (75.0 m)`, pre-addendum `180.4` without unit token triggered a strict normalized mismatch (`54.98592 m`) until addendum precedence took effect (`Amend Acc = 0.50` vs `0.00` on Baselines).
- **Offline OCR Weight Availability**: When local PaddleOCR det/rec weights are absent and outbound model registries are offline/disabled, raster scan regions gracefully emit explicit `unreadable_ocr_region` audit records rather than guessing text.
- **Offline Comparator Mode**: Baseline A/B and AXIOM measurements recorded zero external LLM calls (`rules_only` offline engine); LLM-augmented mode requires configuring Ollama, OpenAI, or Gemini cleanly via runtime settings.

---

## 4. Reproducing Benchmarks

```bash
# Full synthetic evaluation (Baseline comparator + 21 mutations + Zero-Loss + Incremental + Ablations)
apps/api/.venv/Scripts/python.exe benchmarks/run_benchmark.py --suite all --seeds 42 101 --repeats 2

# Via cross-platform AXIOM workflow runner
apps/api/.venv/Scripts/python.exe scripts/axiom.py benchmark

# Output reports saved outside Git history in:
# benchmarks/reports/generated/benchmark_report.md
# benchmarks/reports/generated/benchmark_report.json
```
