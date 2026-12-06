# AXIOM System Architecture (`docs/ARCHITECTURE.md`)

[Run AXIOM](../QUICKSTART.md) | [Documentation index](README.md) | [System diagrams](SYSTEM_DESIGN.md) | [Current limitations](KNOWN_LIMITATIONS.md)


**AXIOM — Zero-Loss Industrial Tender Intelligence** is implemented as a strict **modular monolith** separating untrusted document ingestion, structured canonical indexing, AXIOM Core extraction & self-reconciliation, deterministic physics/Z3 proof validation, executable compliance, HyperCore adaptive scheduling, and controlled exports.

## 1. High-Level Component Architecture

```
+----------------------------------------------------------------------------------+
|                       apps/web — Next.js 15 App Router UI                        |
|  Marketing Landing Page (/) | 18-Route Connected SaaS Workspace (/tenders/...)   |
|  Typed @axiom/contracts (OpenAPI TS) | TanStack Query + Table | React Flow       |
+-----------------------------------------+----------------------------------------+
                                          | HTTPS / JSON + HttpOnly Cookie + CSRF
+-----------------------------------------v----------------------------------------+
|                       apps/api — FastAPI Modular Monolith                        |
|                                                                                  |
|  security/ (scrypt auth, workspace RBAC, Fernet secrets, prompt guard, SSRF)     |
|     |                                                                            |
|  ingestion/ ---> documents/ ---> intelligence/ ---> entities/ ---> authority/    |
|  (PDF/XLSX/IMG   (CanonicalDoc   (Rules+Semantic    (Pump tags,    (Precedence   |
|   + adaptive OCR) + fragments)    escalation)        lifecycle,     & surgical   |
|                                                      quantities)    amendments)  |
|                                        |                                         |
|         +------------------------------+------------------------------+          |
|         v                              v                              v          |
|    zero_loss/                    engineering/                   compliance/      |
|  (Conservation,                (Pint/Decimal,                (3-valued Kleene    |
|   Span masks,                   Hydraulic/Motor/NPSH,         AST evaluator,     |
|   Double-entry,                 Z3 unsat_core &               Eligibility,       |
|   Reverse diff,                 Counterfactuals)              Deadlines &        |
|   Info-debt loop)                                             Clarifications)    |
|         +------------------------------+------------------------------+          |
|                                        |                                         |
|  hypercore/ (DAG Scheduler, Profiles, Disk Cache, Incremental Compiler, FTS5)    |
|                                        |                                         |
|  exports/ (axiom-export-v2 JSON Schema, 13 DB Tables, Multi-Sheet Excel, PDF)    |
+-----------------------------------------+----------------------------------------+
                                          | SQLAlchemy 2.0 + Alembic (20 Tables)
+-----------------------------------------v----------------------------------------+
|         SQLite (WAL Mode + FTS5) / PostgreSQL + Controlled Disk Storage          |
|        (var/data/axiom.db, var/storage/, var/cache/, var/exports/)               |
+----------------------------------------------------------------------------------+
```

## 2. Backend Module Responsibilities (`apps/api/axiom/`)

| Package | Key Modules | Responsibility |
|---|---|---|
| `core` | `config.py`, `runtime_settings.py`, `lifecycle.py`, `errors.py`, `logging.py` | Fail-closed environment settings, Fernet-backed runtime preferences, FastAPI lifespan startup/shutdown, structured errors, secret-redacting JSON logs. |
| `security` | `auth.py`, `passwords.py`, `credentials.py`, `files.py`, `network.py`, `prompt_guard.py`, `maintenance.py`, `rate_limit.py`, `audit.py`, `redaction.py` | `scrypt` password hashing, `SHA-256` session cookies + `X-CSRF-Token`, workspace RBAC (`owner`/`editor`/`viewer`), confined path resolution, SSRF host allowlisting, untrusted prompt marker guarding, rate limiting, retention/privacy purge. |
| `ingestion` | `upload_manager.py`, `mime_detector.py`, `archive_handler.py`, `pdf_parser.py`, `spreadsheet_parser.py`, `image_parser.py`, `ocr_adapter.py`, `preprocessing.py`, `quality_assessor.py`, `document_classifier.py`, `table_extractor.py`, `pipeline.py` | Magic-byte inspection, macro rejection, safe ZIP extraction, streaming PyMuPDF + selective `pdfplumber` parsing, multi-sheet `openpyxl` extraction, OpenCV deskew/denoise/contrast preprocessing, lazy singleton RapidOCR with ONNX Runtime with honest offline fallback, content-driven document classification. |
| `documents` | `models.py`, `fragments.py`, `table_models.py`, `coordinates.py`, `document_index.py`, `reference_index.py` | Immutable `CanonicalDocument`, `CanonicalFragment` (with document/page/sheet/clause/span coordinates and SHA-256 content hashes), `DocumentIndex`, and cross-document citation resolver. |
| `intelligence` | `extraction_pipeline.py`, `structured_extractor.py`, `semantic_extractor.py`, `extraction_verifier.py`, `candidate_discovery.py`, `chunk_builder.py`, `modality_detector.py`, `prompt_registry.py` | Multi-stage hybrid pipeline: deterministic structured extraction paired with constrained AI escalation on low-confidence/residual passages and quote-grounded claim verification (`verify_extracted_claims`). |
| `entities` | `pump_registry.py`, `candidate_index.py`, `equipment_classifier.py`, `quantity_resolver.py`, `reference_resolver.py`, `relationship_graph.py`, `identity_resolver.py`, `models.py` | Equipment/pump entity consolidation, tag normalization (`P-301A/B`), 7-class lifecycle filtering (`new_equipment`, `existing_equipment`, `dismantle`, `spare_parts`, `services`, `unrelated`, `superseded`), quantity vs installation/operating separation, typed tender knowledge graph. |
| `authority` | `document_authority.py`, `precedence_graph.py`, `amendment_parser.py`, `amendment_resolver.py`, `conflict_resolver.py`, `revision_store.py`, `effective_view.py`, `impact_analyzer.py` | Precedence DAG (`corrigendum` > `technical_addendum` > `datasheet` > `boq` > `commercial` > `main_spec`), surgical scope-matched amendment compilation, immutable `RequirementRevisionRecord` history, revision time-machine snapshots. |
| `requirements` | `models.py`, `evidence.py`, `units.py`, `statuses.py` | Canonical `TechnicalRequirementIR`, open-ended `ParameterRegistry`, immutable `EvidenceRef` links, Pint unit helpers, separation of `tender_requirement`, `observed_field_data`, and `derived_engineering_calculation`. |
| `zero_loss` | `conservation_ledger.py`, `disposition_classifier.py`, `source_accounting.py`, `requirement_accounting.py`, `reconciliation_engine.py`, `coverage_calculator.py`, `semantic_atomizer.py`, `span_alignment.py`, `residual_extractor.py`, `reverse_compiler.py`, `semantic_difference.py`, `independent_challenger.py`, `information_debt.py`, `review_scheduler.py`, `investigation_loop.py`, `audit_models.py` | Self-reconciliation core enforcing zero silent omissions, residual phrase recovery, reverse reconstruction verification, double-entry ledger auditing, independent challenge checks, and priority-budgeted review scheduling. |
| `engineering` | `unit_registry.py`, `normalization.py`, `hydraulic.py`, `electrical.py`, `mechanical.py`, `fluid.py`, `quantity_checks.py`, `operating_points.py`, `constraints.py`, `solver_adapter.py`, `conflict_core.py`, `counterfactual.py`, `proof_registry.py`, `proof_cache.py`, `validation_pipeline.py`, `engineering_models.py` | Controlled Pint/Decimal normalization, hydraulic/NPSH/motor/mechanical/fluid formulas, operating-case compatibility checks, Z3 SMT solver + deletion-based `SUBSET_MINIMAL_CONFLICT` core isolation, isolated hypothetical counterfactual simulations. |
| `compliance` | `condition_parser.py`, `logical_ast.py`, `condition_evaluator.py`, `criticality.py`, `eligibility.py`, `deadline_tracker.py`, `document_checklist.py`, `commercial_conflicts.py`, `clarification_generator.py`, `manufacturer_profile.py`, `compliance_report.py` | Disjunction-preserving logical AST parser, 3-valued Kleene evaluator (`satisfied`/`unsatisfied`/`unknown`), dealbreaker criticality, bidder eligibility checker, deadline conflict detector, pre-bid clarification generator. |
| `hypercore` | `execution_engine.py`, `task_graph.py`, `task_models.py`, `scheduler.py`, `resource_controller.py`, `budget_controller.py`, `cache_store.py`, `cache_keys.py`, `model_router.py`, `adaptive_ocr.py`, `working_memory.py`, `semantic_fingerprint.py`, `dependency_index.py`, `invalidation.py`, `incremental_compiler.py`, `proof_cache.py`, `profiler.py`, `metrics.py`, `execution_profiles.py` | Dependency DAG scheduler with disk checkpoints, `Fast`/`Balanced`/`Forensic` execution profiles, bounded worker pool, adaptive OCR escalation, 9-step surgical incremental compilation, SQLite FTS5 indexing (`hypercore/search`), and telemetry profiler. |
| `providers` | `base.py`, `contracts.py`, `gateway.py`, `registry.py`, `openrouter_provider.py`, `ollama_cloud_provider.py`, `ollama_local_provider.py`, `opencode_zen_provider.py`, `gemini_provider.py`, `openai_compatible_provider.py`, `fallback_manager.py`, `circuit_breaker.py`, `rate_limiter.py`, `cost_tracker.py`, `usage_tracker.py`, `privacy_policy.py` | Phase 17 AXIOM Universal AI Gateway: 6 isolated provider adapters, multi-protocol OpenCode Zen dispatcher, local vs `:cloud` Ollama enforcement, 7-state circuit breakers, bounded Retry-After backoff, dynamic catalog & pricing checks, provider-aware caching, and usage telemetry. |
| `copilot` | `orchestrator.py`, `service.py`, `context_builder.py`, `context_registry.py`, `intent_router.py`, `query_planner.py`, `tool_registry.py`, `tool_executor.py`, `retrieval.py`, `structured_query.py`, `answer_composer.py`, `answer_verifier.py`, `conversation_store.py`, `conversation_memory.py`, `permission_guard.py`, `streaming.py`, `cache.py`, `tools/*` | Phase 18 AXIOM Copilot: Persistent global sidebar assistant with semantic dashboard context registry, 13 allowlisted tool families delegating cleanly to domain services, revision-aware answer cache, SSE streaming/cancellation, and post-generation verification (`docs/COPILOT_ARCHITECTURE.md`). |
| `exports` | `export_models.py`, `schema_manifest.py`, `export_validator.py`, `json_export.py`, `excel_export.py`, `report_export.py`, `clarification_exporter.py`, `market_projection.py` | Versioned `axiom-export-v2` JSON & Draft 2020-12 Schema, 13 database-ready warehouse tables, formula-safe multi-sheet `.xlsx`, multi-section PDF report, pre-bid clarification export, and real-tender workspace market intelligence. |
| `persistence` | `database.py`, `models.py`, `repositories/*` | SQLAlchemy 2.0 ORM (20 core tables + `fragments_fts` virtual table), WAL mode configuration, Alembic migration scripts. |
| `benchmarks` | `harness.py` + root `benchmarks/` | Isolated synthetic tender generator, 21-mutation runner, Baseline A/B comparator, Zero-Loss recovery verifier, ablation suite, and Markdown/JSON report publisher. |

## 3. End-to-End Request & Processing Data Flow

1. **Intake & Validation (`POST /api/v1/tenders/{id}/documents`)**: Uploaded files undergo size checks, magic-byte inspection, macro rejection, path confinement, SHA-256 content hashing, and UUID storage key persistence (`var/storage/<workspace>/<tender>/`).
2. **Ingestion & Canonicalization (`ingestion.pipeline`)**: Native PDF text extraction (`PyMuPDF`), border/cell table extraction (`pdfplumber`), multi-sheet spreadsheet normalization (`openpyxl`), and adaptive image preprocessing + conditional RapidOCR with ONNX Runtime emit deterministic `CanonicalFragment` records with full page/sheet/clause/bounding-box coordinates.
3. **HyperCore DAG Dispatch (`POST /api/v1/tenders/{id}/jobs`)**: `HyperCoreExecutionEngine` schedules extraction, entity consolidation, authority compilation, Zero-Loss reconciliation loop, physics/Z3 proof validation, compliance AST evaluation, and FTS5 indexing along a tracked dependency graph with cancellation, checkpointing, and token/runtime budget enforcement.
4. **Incremental Amendment Recompilation (`POST .../hypercore/incremental-run`)**: Uploading an addendum hashes all documents, invalidates only affected document/pump/commercial scopes via `HyperCoreDependencyIndex`, reuses cached untouched extraction fragments and engineering proofs, surgically patches targeted obligations, records `RequirementRevisionRecord` deltas, and re-runs targeted Zero-Loss + Z3 checks.
5. **Audit, Human Review & Exports**: Sales Engineers inspect evidence overlays, resolve flagged clarification questions or accept/reject human review items, simulate counterfactual operating changes without mutating tender facts, and generate validated JSON, Excel, or PDF deliverables.

## 4. Database Persistence Schema (`apps/api/axiom/persistence/models.py`)

Managed by Alembic (`0001_initial_schema.py`, `0002_phase12_security_privacy.py`, `0003_phase17_ai_gateway.py`, `0004_phase18_copilot.py`) across **26 relational tables** plus the SQLite `fragments_fts` virtual search table:

1. **Identity & Security (5 tables)**: `users`, `workspaces`, `workspace_memberships`, `user_sessions`, `audit_events`.
2. **Tender & Document Ingestion (4 tables)**: `tender_packs`, `documents`, `document_fragments`, `processing_jobs`.
3. **Structured Intelligence & Revisions (5 tables)**: `pump_entities`, `requirements`, `evidence_references`, `requirement_revisions`, `relationships`.
4. **Auditing, Governance & Outputs (6 tables)**: `validation_findings`, `ledger_entries`, `processing_events`, `benchmark_runs`, `human_review_decisions`, `export_artifacts`.
5. **AI Gateway Governance & Telemetry (3 tables)**: `ai_routing_configs`, `ai_usage_records`, `ai_provider_health`.
6. **AXIOM Copilot Persistence (3 tables)**: `copilot_conversations`, `copilot_messages`, `copilot_stream_events`.

All tender facts (`requirements`, `evidence_references`) remain strictly separated from `validation_findings`, simulated counterfactual scenarios, and derived `Calculated` / `MarketProjection` structures.

## 5. API Contract Overview (`apps/api/axiom/api/`)

OpenAPI 3.1 schema (`packages/contracts/openapi.json`) compiles automatically via `openapi-typescript` into `packages/contracts/src/api-schema.d.ts` consumed by `apps/web/lib/api-client.ts`:

- **Health & System**: `GET /health`, `GET /ready`, `GET /api/v1/system/info`
- **Auth & Workspaces**: `GET /api/v1/auth/{session,me}`, `POST /api/v1/auth/{register,login,logout}`, `GET/POST /api/v1/workspaces`, `/memberships`
- **Tender Lifecycle & Ingestion**: `GET/POST /api/v1/tenders`, `POST /api/v1/tenders/{id}/documents`, `/documents/batch`, `GET/DELETE /api/v1/tenders/{id}/documents/{docId}`, `POST /api/v1/tenders/{id}/jobs`, `GET /api/v1/tenders/{id}/jobs/{jobId}/stream` (SSE)
- **Domain Views**: `GET /api/v1/tenders/{id}/{overview,pumps,requirements,commercial,evidence,timeline,graph}`, `GET /api/v1/tenders/{id}/requirements/{reqId}/revisions`
- **Zero-Loss, Physics & Compliance**: `GET /api/v1/tenders/{id}/zero-loss/{report,residuals}`, `GET/POST /api/v1/tenders/{id}/engineering/{report,counterfactual}`, `GET /api/v1/tenders/{id}/compliance/report`, `GET/PUT /api/v1/tenders/{id}/manufacturer-profile`, `GET/POST /api/v1/tenders/{id}/clarifications`
- **HyperCore, Market & Exports**: `GET /api/v1/tenders/{id}/hypercore/{metrics,search}`, `POST /api/v1/tenders/{id}/hypercore/{incremental-run,invalidate}`, `GET /api/v1/exports/schema`, `GET /api/v1/tenders/{id}/exports/{json,json/download,excel,pdf,report}`, `GET /api/v1/tenders/{id}/clarifications/export`, `DELETE /api/v1/tenders/{id}/exports/{exportId}`, `GET /api/v1/workspaces/{wsId}/market-projection`
- **Settings, Privacy & Benchmarks**: `GET/PUT/DELETE /api/v1/settings`, `GET/POST /api/v1/privacy/{overview,cleanup}`, `GET/POST /api/v1/benchmarks`.
- **Universal AI Gateway (`/api/v1/providers*`, `/api/v1/ai/*`)**: `GET /api/v1/providers`, `GET /api/v1/providers/{id}/models`, `POST/DELETE /api/v1/providers/{id}/credentials`, `POST /api/v1/providers/{id}/test`, `GET /api/v1/providers/{id}/health`, `GET/PUT /api/v1/ai/{routing,budget}`, `GET /api/v1/ai/{usage,execution-traces}`.
- **AXIOM Copilot (`/api/v1/copilot/*`)**: `POST/GET /api/v1/copilot/conversations`, `GET/PATCH/DELETE /api/v1/copilot/conversations/{id}`, `POST /api/v1/copilot/conversations/{id}/messages`, `GET /api/v1/copilot/messages/{id}/stream` (SSE), `POST /api/v1/copilot/messages/{id}/cancel`, `GET /api/v1/copilot/context`, `POST /api/v1/copilot/suggestions`, `GET /api/v1/copilot/capabilities`, `GET /api/v1/copilot/usage`.
