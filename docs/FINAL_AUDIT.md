# AXIOM Final Red-Team Engineering Audit (`docs/FINAL_AUDIT.md`)

**Audit Date:** 2026-12-05  
**Scope:** Independent adversarial inspection and execution verification across all 30 engineering, zero-loss, domain-generalization, math/Z3, performance, security, UI, deployment, benchmark, and documentation audit dimensions.  
**Policy:** Zero fabricated claims, zero hidden failures, zero hardcoded tender identifiers, and strict isolation of private validation artifacts.

---

## Executive Verdict

An adversarial red-team review of the codebase combined with live multi-document testing against unseen layout structures uncovered **14 concrete functional defects** (several High/Critical affecting real tender scoring) that existing Phase 1–15 synthetic tests had missed—specifically around:
1. Offline OCR unreadable accounting (`unreadable_region_count` silently reading `0`),
2. Merged multi-row spreadsheet banner headers erasing BOQ `"Unit"` and `"Quantity"` columns,
3. Notice-Inviting-Tender documents being misclassified as `corrigendum`,
4. Tabular corrigenda (`Original provision | Revised provision`) being skipped by prose-only amendment regexes while duplicate native PDF table cell fragments conflicted with themselves,
5. Alloy codes (`SS CF8M` parsed as `8 m`), time durations (`7 years` bound to `rated_flow`), missing `L/h`/`LPH` Pint unit normalization, `DRIVER` subsection motor efficiency colliding with pump efficiency in Z3, and `"NON-PUMP"` hyphenated headers matching `\bpump\b`.

All **13 high/medium defects prioritized for immediate correction** have been fixed architecturally (without hardcoding any tender-specific tokens), guarded by **4 new regression test suites** in [`apps/api/tests/test_redteam_audit.py`](../apps/api/tests/test_redteam_audit.py), and verified end-to-end across backend, frontend, benchmarks, Playwright browser E2E, and unseen multi-document test packs. **One residual commercial Z3 unit-typing edge case**, offline PaddleOCR det/rec model weights, Docker daemon non-availability on Windows, single-process rate-limiter scope, and precision-vs-recall tradeoff on sparse synthetic ground truth are reported transparently under Open Limitations.

---

## Findings & Corrections Ledger (Structured Red-Team Defects)

### 1. Silent Zero-Fragment / Zero-Unreadable Accounting on Offline Scanned PDFs & Images
- **Severity:** **Critical** (Zero-Loss & OCR Audit Categories #1, #2, #11)
- **Location:** [`apps/api/axiom/ingestion/pdf_parser.py`](../apps/api/axiom/ingestion/pdf_parser.py#L360-L412), [`apps/api/axiom/ingestion/pipeline.py`](../apps/api/axiom/ingestion/pipeline.py#L270-L410)
- **Reproduction:** Ingest an image-only scanned PDF or `.png`/`.jpg` engineering drawing when local PaddleOCR detection/recognition weights are absent offline (`degraded_reason` set, `detections=[]`). Query Zero-Loss coverage (`unreadable_region_count` and `document_completion_blocked`).
- **Expected vs. Actual:**
  - *Expected:* Unreadable scanned pages/drawings emit explicit `UNRESOLVED` placeholder fragments carrying `is_unreadable_suspect=True`, causing `unreadable_region_count > 0` and `document_completion_blocked == True`.
  - *Actual:* `pdf_parser.py` incremented `unreadable_cnt` only on transient `PageCoverageRecord`, emitting **0 `CanonicalFragment`s**. `coverage_calculator.py` computed `unreadable_region_count` solely from `doc_frags`, reporting **`0` unreadable regions** and failing to surface scanned documents in the fragment ledger.
- **Root Cause:** Disconnected accounting between `PageCoverageRecord` and `CanonicalFragment` emission when OCR returned empty line lists.
- **Correction Applied & Test:** Emitted explicit `[UNREADABLE_SCAN_REGION ...]` / `[UNREADABLE_IMAGE_REGION]` sentinel `CanonicalFragment`s (`disposition_status=UNRESOLVED`, `is_unreadable_suspect=True`, without embedding raw filenames carrying unrelated drawing codes like `HYD-XX`) in `pdf_parser.py` and `pipeline.py`, skipped by downstream extractors. Verified by `test_redteam_unreadable_scanned_pdf_and_image_never_silently_dropped`.

### 2. Multi-Row Merged Excel Title Banners Erase BOQ `"Unit"` and `"Quantity"` Headers
- **Severity:** **Critical** (Ingestion, Generalization, Quantity Reconciliation #1, #2, #4)
- **Location:** [`apps/api/axiom/ingestion/spreadsheet_parser.py`](../apps/api/axiom/ingestion/spreadsheet_parser.py#L110-L129)
- **Reproduction:** Parse an Excel BOQ workbook whose top 2–3 rows contain horizontally merged organization/project title banners above the actual column header row (`Item No. | Description | Unit | Quantity | Ref DS`).
- **Expected vs. Actual:**
  - *Expected:* Skip banner rows and pick `Item No. | Description | Unit | Quantity` as headers so rows format as `Unit: Nos | Quantity: 4`.
  - *Actual:* Merged-cell expansion copied the single banner string into every column `A..G`, giving `len(non_empty) == 7 >= 2`. `_detect_header_row_bounds` treated row 0–1 as the table header and prepended project titles to every cell instead of `"Unit"`/`"Quantity"`, breaking quantity extraction across BOQ rows.
- **Root Cause:** Header detection checked non-empty cell count (`>= 2`) rather than **distinct** non-empty string count.
- **Correction Applied & Test:** Required `len({c.lower() for c in non_empty}) >= 2` across a 25-row scan window skipping footer/note prefixes. Verified by `test_redteam_boq_merged_title_banners_and_unit_quantity_reconciliation`.

### 3. Main Tender Specifications / NITs Misclassified as `DocumentRole.CORRIGENDUM`
- **Severity:** **Critical** (Authority & Precedence #9)
- **Location:** [`apps/api/axiom/ingestion/document_classifier.py`](../apps/api/axiom/ingestion/document_classifier.py#L92-L135)
- **Reproduction:** Ingest a main Notice Inviting Tender / Technical Specification PDF whose opening pages contain boilerplate like *"Corrigenda, if any, shall be published on the e-procurement portal"*.
- **Expected vs. Actual:**
  - *Expected:* Classified as `commercial_terms` / `technical_spec` / `general_terms`, strictly subordinate to actual Corrigenda.
  - *Actual:* Summing `corrigend(um|a)` across the first 12,000 characters inflated `CORRIGENDUM` hits above technical hits, assigning `document_role = "corrigendum"` (`authority_rank = 10`) to the base tender document.
- **Root Cause:** Classifier did not distinguish document identity (filename or masthead title / amendment table columns) from incidental prose references to future corrigenda.
- **Correction Applied & Test:** Gated `CORRIGENDUM`/`ADDENDUM` classification on filename hints, masthead declarations (`sample_text[:1200]`), or explicit amendment structure (`Original provision`/`Revised provision` or `instead of ... read as`). Verified by `test_redteam_role_classifier_alloy_cf8m_lph_and_unit_domain_guards`.

### 4. Double-Emitted PDF Table Cells + Skipped Tabular Corrigenda (`Original provision | Revised provision`)
- **Severity:** **Critical** (Amendments & Conflict Resolution #8, #9, #10)
- **Location:** [`apps/api/axiom/ingestion/pipeline.py`](../apps/api/axiom/ingestion/pipeline.py#L276-L315), [`apps/api/axiom/authority/amendment_parser.py`](../apps/api/axiom/authority/amendment_parser.py#L96-L240), [`apps/api/axiom/authority/amendment_resolver.py`](../apps/api/axiom/authority/amendment_resolver.py#L101-L155), [`apps/api/axiom/intelligence/structured_extractor.py`](../apps/api/axiom/intelligence/structured_extractor.py#L720-L760)
- **Reproduction:** Ingest a Corrigendum PDF formatted as a 4–5 column table (`Sr. | Reference | Original provision | Revised provision | Remarks`) revising head, operating head range, LPH capacity, and critical bid submission dates.
- **Expected vs. Actual:**
  - *Expected:* Parse tabular old->new deltas cleanly, expand tag ranges (`CWP-201 to 203`), match `DS-XX` refs, update effective head/flow ranges and deadlines (`15-12 -> 29-12`), and suppress old cell values.
  - *Actual:* `pdf_parser` emitted both structured `TABLE_ROW` fragments and raw native cell blocks inside `tbl.bbox`; `amendment_parser` skipped all rows lacking prose verbs (`revised from X to Y`), while `structured_extractor` parsed `"Original provision"` and `"Revised provision"` as competing technical parameters creating self-contradictions inside the same Corrigendum document.
- **Root Cause:** Missing native-vs-`TABLE_ROW` overlap deduplication, prose-only amendment grammar, range-omitted amendment resolution (`cands.ranges`), and unrestricted KV table chrome extraction.
- **Correction Applied & Test:** Marked covered in-table native cell clones as immutable `FragmentDisposition.DUPLICATE` in `pipeline.py` (preserving zero-loss ledger accounting); added tabular `Original/Revised provision` pairwise & semicolon-split parser with tag-range expansion in `amendment_parser.py`; added range/DS matching & `bid submission`/`bid opening` scoping in `amendment_resolver.py`; excluded amendment tables and structural table chrome in `structured_extractor.py`. Verified by `test_redteam_tabular_corrigendum_and_driver_efficiency_isolation`.

### 5. Tabular BOQ Quantities (`Unit: Nos | Quantity: 4`) & Datasheet Table Carry-Over Missed
- **Severity:** **High** (Quantity Reconciliation #4, Pump Discovery #3)
- **Location:** [`apps/api/axiom/intelligence/candidate_discovery.py`](../apps/api/axiom/intelligence/candidate_discovery.py#L40-L60), [`apps/api/axiom/entities/pump_registry.py`](../apps/api/axiom/entities/pump_registry.py#L65-L185), [`apps/api/axiom/entities/identity_resolver.py`](../apps/api/axiom/entities/identity_resolver.py#L211-L265)
- **Reproduction:** Process BOQs using separate `Unit` and `Quantity` columns (`Unit: Nos | Quantity: 4`, pipework `Unit: MT | Quantity: 14.5`) and Data Sheets where Row 1 lists `DS-01` + tags while Row 2 states `Parameter: Quantity | Requirement: 4 Nos. (3 working + 1 standby)`, alongside Approved Makes vendor tables (`Brand A Pumps / Brand B Pumps`) and lowercase dismantle BOQ items.
- **Expected vs. Actual:**
  - *Expected:* Extract discrete pump counts (`Nos`/`Sets`/`Units`), ignore continuous pipe/cable quantities (`MT`/`Rmt`/`Lot`), carry datasheet identity onto row-2 `Quantity` rows, filter vendor brands / generic plural overview headers / dangling `Unnamed Equipment`, and capture lowercase BOQ `dismantl*` rows under `dismantle`.
  - *Actual:* `_QTY_RE` only matched inline `4 nos`, yielding `quantity_requested = None` for nearly all pumps; Approved Makes brands and overview plural headings spawned phantom `NEW_EQUIPMENT` entities; datasheet `Quantity` rows were dropped because tags weren't repeated on every row.
- **Root Cause:** Inline-only quantity regex, unblocked Approved Makes rows, and zero row context tracking inside single-datasheet tables.
- **Correction Applied & Test:** Added unit-checked `_TABLE_QTY_COL_RE` (`_NON_COUNT_TABLE_UNITS` exclusion), gated datasheet `active_ds_refs` carry-over to datasheet `Parameter: Quantity` rows (reset on BOQ `Item No.:` rows), excluded Approved Makes / plural untagged family headings lacking specs / empty `Unnamed Equipment` clusters, added lowercase BOQ `TABLE_ROW` dismantle capture, and prioritized `NEW_EQUIPMENT` over `UNRELATED` (while letting explicit `NON_PUMP_EQUIPMENT` win when no pump phrase exists). Verified in `test_redteam_boq_merged_title_banners_and_unit_quantity_reconciliation` & `test_redteam_tabular_corrigendum_and_driver_efficiency_isolation`.

### 6. `"NON-PUMP"` Lookbehind Failure, Alloy Codes (`CF8M` -> `8 m`), Missing `L/h`/`LPH`, and Dimensional Contamination (`7 years` -> `rated_flow`)
- **Severity:** **High** (Equipment Classification #5, Technical Extraction #6, Engineering Math #15)
- **Location:** [`apps/api/axiom/entities/equipment_classifier.py`](../apps/api/axiom/entities/equipment_classifier.py#L57-L148), [`apps/api/axiom/intelligence/candidate_discovery.py`](../apps/api/axiom/intelligence/candidate_discovery.py#L14-L32), [`apps/api/axiom/requirements/units.py`](../apps/api/axiom/requirements/units.py#L18-L30), [`apps/api/axiom/intelligence/structured_extractor.py`](../apps/api/axiom/intelligence/structured_extractor.py#L242-L545)
- **Reproduction:** Extract a clause headed `"AUXILIARY NON-PUMP EQUIPMENT: Supply 2 HVAC exhaust fans (EF-201)"`, an impeller material `"SS CF8M"`, a dosing capacity `"0 - 315 LPH"`, or an eligibility clause `"Technical capacity: 7 years"`.
- **Expected vs. Actual:**
  - *Expected:* `EF-201` classified `UNRELATED`; `SS CF8M` stays textual material; `300 LPH` normalizes to `0.3 m^3/h`; `"Technical capacity ... 7 years"` rejected as `rated_flow`.
  - *Actual:* `\bpump\b` matched `"PUMP"` inside `"NON-PUMP"` turning fans into `NEW_EQUIPMENT` (`unrelated_equipment_insertion` mutation drifted 2 -> 4!); `_SCALAR_UNIT_RE` lacked numeric lookbehind and parsed `"8M"` inside `"CF8M"` as `8 m`; `LPH`/`L/h` were missing from Pint synonyms; `_unit_matches_target_family` returned `True` when `years` wasn't found in `ENGINEERING_UNIT_MAP`, turning `7 years` into `rated_flow = 7.0 years`. Also `MOC - liquid end` matched `"liquid"` -> `fluid_type` before material rules!
- **Correction Applied & Test:** Added negative lookbehind `(?<!non[-\s])` & explicit `_EXPLICIT_NON_PUMP_HEADER_RE`; added numeric lookbehind `(?<![A-Za-z0-9./-])` to scalar/range regexes; added `l/h`, `l/hr`, `lph`, `us gpm`, `imperial gpm` to Pint synonyms; added explicit `_is_unit_compatible` & calendar/currency unit rejection; reordered `MOC`/`operating_head_range` before `fluid_type`/`tdh`; propagated key-level `minimum`/`maximum` operators. Verified by `test_redteam_role_classifier_alloy_cf8m_lph_and_unit_domain_guards` and `21/21` benchmark mutations.

### 7. False Z3 Contradictions, Dangling Foreign-Key Crash, and Bogus Commercial Conflicts (`15% vs 30 days`)
- **Severity:** **Critical / High** (Engineering Proofs #15, #16, Commercial #7, Persistence)
- **Location:** [`apps/api/axiom/intelligence/extraction_pipeline.py`](../apps/api/axiom/intelligence/extraction_pipeline.py#L280-L295), [`apps/api/axiom/hypercore/incremental_compiler.py`](../apps/api/axiom/hypercore/incremental_compiler.py#L400-L410), [`apps/api/axiom/engineering/constraints.py`](../apps/api/axiom/engineering/constraints.py#L99-L250), [`apps/api/axiom/engineering/electrical.py`](../apps/api/axiom/engineering/electrical.py#L15-L45), [`apps/api/axiom/engineering/operating_points.py`](../apps/api/axiom/engineering/operating_points.py#L25-L35), [`apps/api/axiom/compliance/commercial_conflicts.py`](../apps/api/axiom/compliance/commercial_conflicts.py#L14-L105)
- **Reproduction:** Persist requirements extracted under section heading hints (`"Horizontal Split Casing Pumps"`) lacking an exact entity row; run Z3 across `DRIVER` subsection motor efficiency (`95%`) vs pump efficiency (`82%`), multi-test standards (`IS 5120`, `IS 9137`), monthly water quality `pH` lab logs, `"As per Clause 6.7.2"` (`672 V` extraction!), `0 - 315 LPH` adjustable range flow, and EMD clauses combining `%` (`15%`) and refund `days` (`30 days`).
- **Correction Applied:** Demoted unresolved string `associated_pump_id` hints to `project_wide` (`entity_id=None`) preventing SQLite `FOREIGN KEY constraint failed`; isolated `DRIVER` motor efficiency (`motor_efficiency`); excluded `INFORMATIONAL`/lab-series/multi-standard/heterogeneous `arbitrary_custom` constraints from Z3 equality contradictions; skipped non-unit textual cross-references in `electrical.py` and prioritized explicit pump-scoped voltages over project-wide defaults; used `upper_bound` for adjustable `[0, max]` range capacity in `operating_points.py`; required monetary unit filtering in `commercial_conflicts.py`.

---

## Full 30-Category Audit Checklist & Verification Status

| # | Audit Category | Status | Verified Result & Code Basis |
|---|---|---|---|
| 1 | PDF, Excel, scanned PDF & image ingestion | **FIXED / VERIFIED** | PyMuPDF + pdfplumber + OpenPyXL dual formula/value read + OpenCV preprocessing; merged banner fix (`spreadsheet_parser.py`), table-cell clone dedup (`pipeline.py`), unreadable scan sentinels (`pdf_parser.py`). |
| 2 | Generalization to unseen tender layouts | **FIXED / VERIFIED** | Verified zero hardcoded tags/filenames across `apps/`; dynamic parameter slugification (`ParameterRegistry`), header-row multi-banner handling, tabular corrigendum & datasheet row-carryover logic tested on multi-document packs + synthetic benchmarks. |
| 3 | Complete pump discovery & consolidation | **FIXED / VERIFIED** | `1.00 / 1.00` Precision/Recall (`1.00` ID resolution) on benchmark suite; vendor lists & generic plural headings eliminated (`8/8` new pump types discovered cleanly on unseen multi-doc verification). |
| 4 | Quantity reconciliation (duty/standby vs BOQ vs install) | **FIXED / VERIFIED** | `1.000` quantity accuracy on benchmarks; tabular `Unit: Nos \| Quantity: N` extraction rejecting `MT`/`Rmt`/`Lot`, plus `21/21` mutation pass including `installation_quantity_duplication`. |
| 5 | Existing vs requested vs dismantle vs unrelated classification | **FIXED / VERIFIED** | Separates `new_equipment`, `existing_equipment`, `dismantle`, `services`, `spare_parts`, `unrelated` (`"NON-PUMP"` regex fixed, `unrelated_equipment_insertion` passes). |
| 6 | Open-ended technical extraction | **FIXED / VERIFIED** | Alloy (`CF8M`), unit-dimension (`7 years != rated_flow`), `L/h`/`LPH`, qualitative fluid preservation, key-level operators, `DRIVER` efficiency isolation fixed. |
| 7 | Open-ended commercial extraction | **FIXED / VERIFIED** | AST parsing of nested `AND`/`OR`/exemptions; EMD false monetary conflict (`15% vs 30 days`) fixed in `commercial_conflicts.py`. *Open limitation noted on `constraints.py` `bid_bond_emd` `%`/`days` Z3 check.* |
| 8 | Evidence correctness & span provenance | **VERIFIED** | `1.000` Evidence Correctness & `0.000` Unsupported Rate on benchmarks (`extraction_verifier.py` rejects ungrounded quotes). |
| 9 | Amendment scope, authority & precedence | **FIXED / VERIFIED** | NIT corrigendum-mention misclassification fixed; tabular `Original \| Revised provision` parser, `DS-XX`/range resolver & revision history verified (`test_redteam_audit.py`). |
| 10 | Preservation of exceptions & logical `AND`/`OR` conditions | **VERIFIED** | Kleene 3-valued AST (`SATISFIED`/`UNSATISFIED`/`UNKNOWN`); `exceptions` & `nested_and_or_conditions` mutations both **PASS**. |
| 11 | Genuine conservation ledger | **VERIFIED** | `conservation_ledger.py` atomizes clauses and enforces protected-qualifier dispositions; `661/995` accounted & `334` unresolved tracked honestly without silent drops. |
| 12 | Genuine residual semantic extraction | **VERIFIED** | `span_alignment.py` + `residual_extractor.py` + `investigation_loop.py` recover missed obligations (`5/5` omitted synthetic flaws recovered; `40` residual items recovered on multi-doc pack). |
| 13 | Genuine reverse reconstruction | **VERIFIED** | `reverse_compiler.py` deterministically renders structured fields without copying raw prose and diffs against source fragments for lost bounds/modals/negations/dates. |
| 14 | Double-entry accounting correctness | **VERIFIED** | Bidirectional check (`source_accounting.py`, `requirement_accounting.py`, `reconciliation_engine.py`) flags unlinked fragments and rejects unsupported requirements (`unsupported_claims_rejected=3` live; `2/2` benchmark hallucinations rejected). |
| 15 | Engineering & physics validation (`Decimal`, `Pint`) | **FIXED / VERIFIED** | Deterministic hydraulic power (`rho*g*Q*H/1000`), density-missing refusal (`indeterminate_missing_data`), motor deficit detection (`run_demo.py`: `37 kW < 42.496 kW`). Added `L/h`, `LPH`, adjustable `[0, max]` capacity fix. |
| 16 | Z3 constraint solver & minimal conflict cores | **PARTIAL FIX / VERIFIED** | Real deletion-shrunk `unsat_core` (`z3-solver`) isolated; cleared bogus Z3 false positives from `CF8M`, `design_standard`, `BOQ descriptions`, `7 years`, `DRIVER` efficiency, and lab `pH`. *See Limitation #2 below.* |
| 17 | Incremental compilation & parity | **VERIFIED** | `compile_incremental_tender` reuses unchanged doc caches cleanly; verified full-vs-incremental equivalence test (`test_incremental_compilation_matches_full_recompilation_equivalence`) + **`7.51x` speedup** (`664.47 ms` vs `4992.11 ms`). |
| 18 | Cache invalidation & cross-tenant isolation | **VERIFIED** | `cache_keys.py`, `cache_store.py`, `invalidation.py` scope keys by workspace/config/SHA-256 and reject failed runs (`test_phase9_hypercore.py`). |
| 19 | Resource consumption, memory bounds & timeouts | **VERIFIED** | `ResourceController` bounds worker threads, checks free RAM via `psutil`/WinAPI, serializes heavy model slots, and releases raster pixmaps (`Peak RAM = 4.60 MB` in benchmark comparator). |
| 20 | Authentication, CSRF & multi-workspace authorization | **VERIFIED** | Fail-closed hosted config (`Settings`), `scrypt` password hashing, `HttpOnly` sessions, `X-CSRF-Token`, workspace RBAC/IDOR checks verified by `pytest` (`test_phase12_security_privacy.py`) and live Playwright Hosted `AuthGate` test. |
| 21 | Secrets hygiene & credential redaction | **VERIFIED** | Write-only Fernet encrypted credential store (`<storage.parent>/_runtime/`), never echoed to browsers or stored in `localStorage`; tracked-file confidentiality scan returned **`0` hits** after cleaning `NOTES.md` and `structured_extractor.py`. |
| 22 | Untrusted file & prompt-injection containment | **VERIFIED** | Magic-byte, macro (`vbaProject.bin`/activeX), ZIP bomb/traversal checks (`files.py`); prompt delimiter + output grounding (`prompt_guard.py`); SSRF host allowlists & DNS private-IP checks (`network.py`); `prompt_injection_text` mutation **PASS** (`qty 999` rejected); zero `dangerouslySetInnerHTML`. |
| 23 | Frontend-backend API contract & live connectivity | **VERIFIED** | OpenAPI-synced `packages/contracts/api-schema.d.ts`, strict `tsc --noEmit`, live TanStack Query hooks without hardcoded dashboard mocks; verified on 22 Next.js routes & Playwright E2E. |
| 24 | Live processing telemetry & SSE stream | **VERIFIED** | Genuine elapsed timer from backend `started_at` and real `EventSource` SSE updates (`LiveProcessingView`) backed by `ProcessingEvent` rows. |
| 25 | Exports (`JSON v2`, `Excel`, `PDF`, database catalog) | **VERIFIED** | Schema-validated `axiom-export-v2` (separating facts, calculations, counterfactuals, and 13 DB warehouse tables), 10-sheet formula-safe `.xlsx`, and PDF engineering report tested in `test_phase13_exports_market.py`, `run_demo.py`, and Playwright downloads. |
| 26 | UI Accessibility, contrast & keyboard UX | **VERIFIED** | Dark/Light CSS tokens with high-contrast text/surfaces (`packages/design-tokens/tokens.css`), focus rings (`:focus-visible`), `prefers-reduced-motion`, clean Playwright interactions across 20 steps, `92+` `aria-*`/`role` attributes across TSX modules (`42` files). |
| 27 | Reproducible deployment & CI configuration | **STATICALLY VERIFIED** | `compose.yaml` (non-root Dockerfiles, healthchecks, memory/CPU caps, optional `ollama` profile) & fail-closed `compose.hosted.yaml` validated via `yaml.safe_load`. *Live `docker compose up` runtime not executed (Docker daemon absent on Windows host).* |
| 28 | Documentation accuracy | **FIXED / VERIFIED** | Corrected `README.md` OpenPyXL mode claim (`data_only=False`/`True`, `read_only=False`), removed stray root `0.26.0` artifact, cleaned `NOTES.md`, and updated `docs/BENCHMARKS.md` + `docs/IMPLEMENTATION_STATUS.md` to exact latest run outputs. |
| 29 | Benchmark validity & comparator fairness | **VERIFIED** | Baselines A/B use clean single-pass/FTS5 logic without fabricated scores; metrics report explicit failure cases & precision/recall tradeoffs transparently (`21/21` mutations passed). |
| 30 | Non-programmer Sales Engineer usability | **VERIFIED** | Guided upload workflow, clear pump cards separating supply vs dismantle/existing, one-click Excel/PDF/JSON exports, plaintext engineering rationales, and browser-verified deletion/clarification workflows. |

---

## Verified Test, Benchmark & E2E Execution Summary

- **Linter / Typecheck (`scripts/axiom.py lint`):** Python `compileall`, TypeScript `tsc --noEmit`, ESLint `eslint .` -> Exit `0`.
- **Backend Automated Tests (`pytest apps/api/tests`):** **91 passed** in `201.03s` (87 Phases 1–15 unit/integration/security/property/contract tests + 4 new red-team regression suites in `apps/api/tests/test_redteam_audit.py`).
- **Frontend Unit & Component Tests (`vitest run`):** **4 files, 23 tests passed** (`api-client`, `readiness-panel`, `marketing-landing`, `workspace-pages`).
- **Frontend Production Build (`next build`):** Next.js `15.5.29`, 22 App Router routes (`11/11` static pages), Exit `0`.
- **Synthetic Benchmark (`benchmarks/run_benchmark.py --suite all --seeds 42 101 --repeats 2`):**
  - Baseline A: `F1=0.545`, `QtyAcc=0.000`, `Amend=0.000`, `Unsup=1.000`
  - Baseline B: `F1=0.482`, `QtyAcc=1.000`, `Amend=0.000`, `Unsup=1.000`
  - AXIOM: `Pump P/R=1.00/1.00`, `ID Res=1.000`, `Tech P/R/F1=0.21/0.75/0.33`, `QtyAcc=1.000`, `UnitNorm=0.900`, `EvCorr=1.000`, `Unsup=0.000`
  - **21/21 mutation operators passed**; **8/8 Zero-Loss flaws resolved/caught (`0` unresolved remaining)**; **`7.51x` incremental recompilation speedup** (`664.47 ms` vs `4992.11 ms`).
- **Standalone Offline Demo (`scripts/run_demo.py`) & Full-Stack Playwright (`scripts/verify_e2e_playwright.py`):** Exited `0` across all 20 UI steps, mid-workflow addendum incremental recompile, exports, tender deletion, and Hosted `AuthGate` session/CSRF/logout verification.

---

## Remaining Honest Limitations & Follow-Up Priorities

1. **Offline PaddleOCR Model Weights:** The local workstation caches only orientation classification (`PP-LCNet_x1_0_doc_ori`), lacking `det`/`rec` recognition weights offline; purely raster scans and drawings surface deterministically as explicit `UNREADABLE` unresolved fragments (`unreadable_region_count > 0`, `document_completion_blocked=True`) rather than text hallucinations.
2. **Commercial `bid_bond_emd` Z3 Check (`constraints.py`):** While `commercial_conflicts.py` now strictly compares only currency-denominated EMD obligations, `apps/api/axiom/engineering/constraints.py` (lines ~237–256) still compiles any high-criticality `bid_bond_emd` numeric threshold (such as `%` L-1 differential rules vs `days` refund windows) into a single `comm__bid_bond_emd` equality variable. Adding the same currency-unit filter in `constraints.py` is the next small follow-up fix.
3. **Strict Benchmark Precision vs. Comprehensive Extraction (`Tech P=0.21` vs `R=0.75`):** AXIOM extracts exhaustive open-ended tender clauses (auxiliary parameters, fluid chemistry, materials, test standards), lowering exact-key Precision when scored against minimal 6-key synthetic ground truth while beating baselines on Pump P/R, Quantities, Amendments, Unit Normalization, Evidence Provenance, and `0.00` Unsupported Claims.
4. **Mixed Imperial Pre-Addendum Base Shorthand:** Seed `101` mixed-unit synthetic benchmark (`180.4` base ft without unit suffix vs `246.1 ft` post-addendum expectation) yields `Amend Acc = 0.50` across mixed seeds and is logged cleanly in `benchmarks/reports/generated/benchmark_report.md`.
5. **Process-Local Rate Limiter & Container Runtime Check:** `SlidingWindowRateLimiter` stores windows per Python process (multi-replica hosted deployments need Redis/gateway rate limiting), and `compose.yaml` container execution requires Linux/Docker CI runners (absent on the local Windows host).
