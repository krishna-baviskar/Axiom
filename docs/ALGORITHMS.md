# AXIOM Core & HyperCore Algorithms (`docs/ALGORITHMS.md`)

This document describes the concrete deterministic and hybrid algorithms implemented across AXIOM Core (`apps/api/axiom/`). Every formula, data structure, and heuristic below maps directly to verified production modules.

---

## 1. Semantic Atomization & Residual Extraction (`zero_loss/semantic_atomizer.py`, `span_alignment.py`, `residual_extractor.py`)

Multi-clause engineering paragraphs routinely combine primary pump duty parameters with material exceptions, inspection charges, negations, and commercial consequences.

- **Semantic Atomizer**: Splits compound source clauses into typed `AtomicObligation` structures tracking `actor`, `required_action`, `target`, `modality`, numeric/qualitative `value`, `unit`, `comparison_operator`, `time_condition`, `exception`, `consequence`, and `applicability`.
- **Span-Level Coverage Masks**: Given fragment text length $L$ and covered claim spans $\{[s_i, e_i)\}$, `merge_intervals` sorts and merges overlapping intervals in $O(n \log n)$ time, and `subtract_intervals(L, covered)` yields the exact unexplained complement inside $[0, L)$.
- **Non-Destructive Protected Qualifier Guard**: `_qualifier_protected_from_masking` checks whether a covered span omits negations (`not`, `never`, `without`), exceptions (`except`, `unless`, `provided that`), time bounds (`within N days`, `prior to`), consequences (`summarily rejected`, `forfeit`), explicit alternatives (`alternatively`, `or equivalent`), or testing charges (`witnessed test`, `third-party inspection`). Any unrepresented qualifier remains uncovered so extraction passes inspect it explicitly.
- **Residual Extraction (`recover_from_residuals`)**: Re-scans unmasked spans across uncovered obligations, missing parameters, and orphaned commercial clauses, emitting newly recovered structured obligations linked directly to their sub-span coordinates.

---

## 2. Double-Entry Reconciliation & Span Conservation (`zero_loss/conservation_ledger.py`, `reconciliation_engine.py`, `coverage_calculator.py`)

AXIOM tracks every canonical source fragment as an auditable accounting ledger rather than best-effort extraction telemetry:

1. **Fragment Conservation (`disposition_classifier.py`)**: Each `CanonicalFragment` receives one explicit terminal disposition: `technical_requirement`, `commercial_requirement`, `supporting_evidence`, `duplicate`, `superseded`, `justified_exclusion`, or `unresolved`. Boilerplate headers/TOC/page numbers receive justified exclusions only after content inspection.
2. **Bidirectional Source & Requirement Ledgers (`source_accounting.py`, `requirement_accounting.py`)**: Maintains double-entry links (`SourceLedgerRecord` <-> `RequirementLedgerRecord`).
3. **Eight Double-Entry Audit Checks (`reconcile_double_entry`)**: Flags critical/high/medium audit issues for:
   - `REQUIREMENT_MISSING_EVIDENCE` (accepted requirement lacking `EvidenceRef`),
   - `INVALID_EVIDENCE_REFERENCE` (dangling or unverified pointer),
   - `UNSUPPORTED_INFERRED_VALUE` (claim value contradicts cited excerpt),
   - `SUPERSEDED_ONLY_EVIDENCE` (effective requirement backed only by superseded source revisions),
   - `SOURCE_SPAN_WITHOUT_REQUIREMENT` (unaccounted obligation-bearing fragment span),
   - orphan evidence links, silent lifecycle drops, and duplicate requirement assertions.
4. **Completion Gate**: `compute_zero_loss_coverage` sets `document_completion_blocked = True` whenever critical unresolved/unsupported obligations remain open.

---

## 3. Reverse Tender Reconstruction & Semantic Difference (`zero_loss/reverse_compiler.py`, `semantic_difference.py`)

To prevent lossy summarization, AXIOM validates extracted claims by compiling obligations *back* into natural-language assertions **strictly from structured fields** (`reconstruct_technical_obligation`, `reconstruct_commercial_obligation`) without copying raw prose templates.

- Structured reconstruction explicitly verbalizes scope (`pump P-301A/B` vs `project scope`), modality (`shall satisfy`, `shall NOT`), canonical parameter name, comparison operator, lower/upper bounds or normalized value + unit, operating case, logical tree (`AND`/`OR`/`NOT`), exceptions, and dependencies.
- `compare_technical_reconstruction` and `compare_commercial_reconstruction` diff the synthesized assertion against source spans for omitted thresholds, altered operators/negations, lost unit denominators, stripped exceptions, missed deadlines, or flattened `AND`/`OR` alternatives.

---

## 4. Information-Debt Scheduling & Bounded Investigation Loop (`zero_loss/information_debt.py`, `review_scheduler.py`, `investigation_loop.py`)

Ambiguities, residuals, reconciliation failures, and independent challenger flags are queued as typed `InformationDebtTask` items scored by:

$$\text{Priority} = \frac{(risk \cdot w_{risk}) \cdot (uncertainty \cdot w_{unc}) \cdot (gain \cdot w_{gain})}{\max(0.01, cost) + \epsilon} + B_{mandatory} + (age \cdot w_{age})$$

where `B_mandatory = weights.mandatory_boost` applies to safety/dealbreaker checks (`mandatory_review=True`), and `age * starvation_age_boost` prevents starvation of deferred tasks.

`InformationDebtScheduler` pops tasks from a negated max-heap under dual budgets:
- **Protected Mandatory Reserve**: Reserves `protected_mandatory_fraction` (default `0.4`) of `total_compute_budget` exclusively for mandatory checks so low-risk non-mandatory work cannot exhaust mandatory verification capacity.
- **Controlled Investigation Loop**: `run_investigation_loop` executes bounded iterations of `Discover -> Resolve -> Reconcile -> Inspect Residuals -> Challenge -> Revalidate`, terminating cleanly on fixed-point convergence (`_compute_progress_fingerprint`), budget exhaustion, time cap, or cancellation while preserving all remaining unresolved findings cleanly.

---

## 5. Deterministic Engineering Physics & Z3 Conflict Cores (`engineering/unit_registry.py`, `hydraulic.py`, `conflict_core.py`, `counterfactual.py`)

LLMs never act as the calculator. All numerical feasibility checks run deterministically:

1. **Controlled Pint Registry & Decimal Normalization**: `get_engineering_unit_registry()` configures Pint with explicit separation of length/head (`m`, `mwc`, `ft`), gauge/absolute pressure (`bar`, `barg`, `bara`, `psi`, `kg/cm2`), flow (`m3/h`, `L/s`, `us_gpm` vs `igpm`, flagging unqualified `gpm`), metric vs mechanical horsepower (`metric_hp = 735.49875 W` vs `745.7 W`), viscosity, temperature, and density. Values use `Decimal` precision with original string & units preserved immutably.
2. **Hydraulic & Mechanical Proofs**: Using $g = 9.80665\text{ m/s}^2$, hydraulic power and shaft demand follow:

$$P_{hyd} = \frac{\rho \cdot g \cdot (Q / 3600) \cdot H}{1000}\text{ kW}, \qquad P_{shaft} = \frac{P_{hyd}}{\eta / 100}\text{ kW}$$

   Efficiency enforces physical bounds $0 < \eta \le 100\%$ (`DEFINITE_CONTRADICTION`) and centrifugal engineering norm $15\% \le \eta \le 92\%$ (`ENGINEERING_CONCERN`), alongside motor adequacy ($P_{motor} \ge P_{shaft}$), `NPSHa > NPSHr`, operating-case isolation (`Normal` vs `Rated` vs `Max`/`Runout`), and explicit `indeterminate_missing_data` when `rated_flow`, `differential_head`, or `fluid_density` is omitted (never backfilled with defaults).
3. **Z3 SMT Solver & Subset-Minimal Conflict Cores**: `solver_adapter.py` encodes linear hydraulic, mechanical, quantity, and electrical constraints into `z3.Solver` tracked assertions (`assert_and_track`). Upon `UNSAT`, `analyze_conflict_core` extracts `raw_unsat_core_ids` and applies deletion-based shrinking over the core to isolate a `SUBSET_MINIMAL_CONFLICT` (labeled honestly as subset-minimal rather than global minimum cardinality).
4. **Isolated Counterfactual Solver**: `counterfactual.py` clones effective specs into an isolated memory evaluation against user overrides (e.g., testing a higher motor frame or revised head) without altering persisted tender requirements.

---

## 6. Executable 3-Valued Compliance Trees (`compliance/logical_ast.py`, `condition_parser.py`, `condition_evaluator.py`)

Commercial qualification rules (e.g., *"Three completed projects each $\ge \$400{,}000$ OR two projects each $\ge \$700{,}000$ within 7 years"*) compile into recursive `ExecutableConditionNode` trees (`AND`, `OR`, `NOT`, predicates for `EXPERIENCE_COUNT`, `NUMERIC_THRESHOLD`, `CERTIFICATION`, `DOCUMENT_REQUIRED`, `RANGE`, `TIME_WINDOW`).

Evaluation applies **Kleene three-valued logic** (`SATISFIED`, `UNSATISFIED`, `UNKNOWN`) against `ManufacturerProfile`:
- Missing bidder facts return `UNKNOWN` (never coerced to `False`), listing exact `missing_fields` needed to turn the node decisive.
- `OR(SATISFIED, UNKNOWN) -> SATISFIED` preserves valid alternative qualification routes without flattening them into simultaneous conjunctions.
- Dealbreaker deadlines, submission windows (`deadline_tracker.py`), and missing bidder artifacts feed directly into evidence-cited pre-bid clarification questions (`clarification_generator.py`).

---

## 7. Equipment Lifecycle & Quantity Reconciliation (`entities/pump_registry.py`, `equipment_classifier.py`, `quantity_resolver.py`)

To prevent counting existing plant equipment, dismantling lines, spare kits, or installation labor mentions as new requested pumps:

1. Normalized pump identifiers (`P-301A/B`, `PU-101`, service-grouped pump clusters) consolidate across narrative prose, datasheets, and BOQ tables while surfacing unresolvable tag collisions via `identity_resolver.py`.
2. Every mention receives an explicit lifecycle class: `new_equipment`, `existing_equipment`, `dismantle`, `spare_parts`, `services`, `unrelated`, or `superseded`.
3. `quantity_reconciler.py` separates supplied equipment unit counts (including duty + standby arithmetic, e.g., `1 duty + 1 standby = 2 units`) from maintenance/commissioning/installation service mentions and flags unresolved BOQ vs datasheet mismatches.

---

## 8. Precedence Graph & Surgical Amendments (`authority/precedence_graph.py`, `amendment_parser.py`, `amendment_resolver.py`)

1. `discover_document_authority` assigns base ranks strictly from content structure and role headings rather than upload filenames (`Corrigendum` / `Addendum` outrank `Technical Datasheet` / `BOQ` / `Main Tender Specification`).
2. `parse_amendment_instructions` parses replacement, deletion, addition, and value-shift directives with target equipment tags, parameter hints (`differential_head`, `rated_flow`), clause references, and old/new expressions.
3. `_requirement_matches_instruction` enforces **surgical scope matching** (equipment tags -> parameter hint -> sentence-local clause ref -> old value match) so an addendum updating `P-301A/B` differential head supersedes only that claim's state, preserves previous values inside immutable `RequirementRevisionRecord` snapshots (`REVISED_BY` graph edges), and leaves unrelated pumps and unaffected parameters untouched.

---

## 9. HyperCore Execution DAG & 9-Step Incremental Compiler (`hypercore/execution_engine.py`, `incremental_compiler.py`)

`HyperCoreExecutionEngine` executes extraction along typed dependency graphs under selectable profiles (`fast`, `balanced`, `forensic`), enforcing bounded worker pools (`ResourceController`), disk checkpoints (`checkpoint_path_for_job`), token/wall-clock ceilings (`HyperCoreBudgetController`), semantic working memory, and adaptive OCR escalation (fast pass on clean text; high-DPI deskewed/enhanced raster fallback only for low-density or ambiguous scan zones).

Upon addendum upload or selective invalidation, `incremental_compiler.py` executes 9 coordinated steps:
1. Classify documents by SHA-256 content hash (`changed` vs `unchanged`).
2. Load prior fragment caches (`build_structured_fragments_cache_key`) for unchanged documents.
3. Re-ingest and re-extract strictly changed/new documents.
4. Merge canonical `DocumentIndex` slices cleanly while discarding deleted document records.
5. Recompute document authority ranks and precedence graph across the active pack.
6. Re-consolidate pump entities, lifecycle classes, and cross-document links.
7. Run surgical amendment resolution and compute semantic fingerprint diffs (`added`, `removed`, `unchanged`).
8. Re-run bounded Zero-Loss reconciliation, Proof Cache / Engineering validation, and Compliance evaluation on affected scopes.
9. Refresh SQLite FTS5 fragment search entries and emit comparative wall-clock + reuse metrics (`HyperCoreRunMetrics`).

---

## 10. Universal AI Gateway Routing, Fallback & Cost Control (`providers/gateway.py`, `hypercore/model_router.py`, `fallback_manager.py`)

When configured beyond `rules_only` / `local_only`, `ModelRouter` extends its 5-tier adaptive risk escalation cleanly into a **10-factor model selection matrix** evaluating privacy authorization, capability compatibility (`vision`, `json_schema`, context capacity), circuit health (`healthy`/`recovering` vs `auth_failed`/`rate_limited`/`circuit_open`), remaining tender cost/token budget, rate-limit cooldown, historical extraction reliability (`AIUsageRecord`), historical latency, estimated cost, and user preset profile (`local_private`, `free_cloud`, `balanced`, `high_accuracy`, `custom`).

- **Protocol-Accurate Dispatch (`response_normalizer.py`, `capability_registry.py`)**: Dispatches natively across OpenAI Chat, OpenAI Responses (`/responses`), Anthropic Messages (`/messages`), Gemini (`generateContent`), and Ollama (`/api/chat`) while preserving strict schema validation and bounded single-pass syntactic repair where native JSON Schema enforcement is absent.
- **Privacy & Cost-Preserving Fallback (`fallback_manager.py`)**: Evaluates ordered chains strictly under active privacy consent, `allow_paid_fallback`, and per-task requirements—never forwarding confidential text to unauthorized cloud targets or assuming unknown pricing means `$0.00`.
