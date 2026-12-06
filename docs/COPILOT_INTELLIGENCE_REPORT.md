# AXIOM Copilot — Phase 19 Intelligence Repair & Answer Accuracy Report

**Date:** 2026-12-06  
**Scope:** End-to-end repair of AXIOM Copilot question understanding, multi-step query decomposition, structured tool accuracy, hybrid document retrieval, conversation focus memory, bounded sufficiency checking, two-stage answer verification, persisted turn diagnostics, and workspace page-context wiring.

---

## 1. Root Causes Identified & Repaired

Detailed trace findings from the pre-edit codebase audit are recorded in `docs/COPILOT_ROOT_CAUSE.md`. In addition to the eight backend/frontend pipeline defects audited prior to implementation, live full-stack Playwright E2E verification (`scripts/verify_e2e_playwright.py` Step 11C) caught one additional runtime UI bug:

| Defect Area | Observed Root Cause | Implemented Repair |
|---|---|---|
| Question Understanding | Rigid regex rules failed on typos (`pums`, `valeu`), abbreviations (`TDH`, `kW`, `EMD`), paraphrases, unseen pump tags, and multi-part questions | Added `apps/api/axiom/copilot/question_understanding.py` (`_TYPO_AND_SLANG_MAP`, dynamic DB entity/filename binding, unseen tag extraction, counterfactual override parsing, compound secondary intents) producing `StructuredQuestionIntent` |
| Query Decomposition | Single-step fixed tool dispatch could not decompose multi-part queries (`which + why + where`) | Upgraded `apps/api/axiom/copilot/query_planner.py` to generate ordered `SubQueryStep` plans across the 87 allowlisted tools (`build_default_tool_registry()`) |
| Tool Data Access & Accuracy | `_tool_compare_pumps` truncated to `[:4]` and broke on `ResolutionStatus`; `_tool_investigate_missing_requirement` passed empty domain lists; missing unit-normalized extremum ranking; `pump_tag`/graph tag lookup gaps | Repaired `pump_tools.py` (added deterministic Pint/Decimal `rank_pumps_by_parameter` separating stated motor vs calculated shaft power, untruncated `compare_pumps`, alias/stem lookup), `engineering_tools.py`, `zero_loss_tools.py` (real persisted domain models), `compliance_tools.py`, `document_tools.py` (`include_superseded=True`), `graph_tools.py`, and `tender_tools.py` (`get_tender_kpi_overview`) |
| Document Retrieval | Built `HyperCoreDependencyIndex` with empty `requirements=[]`/`pumps=[]` per turn; missed synonyms, table headers, surrounding clauses, and superseded history | Upgraded `apps/api/axiom/copilot/retrieval.py` with `load_persisted_domain_models`, session/revision index reuse, domain synonym expansion, lexical fallback, parent/table-header context windows, selective corrigendum awareness, and graph neighbor enrichment |
| Conversation Memory | Flat truncated text transcript with no entity/reference persistence | Added `ConversationFocusState` persistence (`copilot_conversations.focus_state_json`), pronoun/reference resolution (`resolve_coreferences`), tender-switch isolation, and zero-guessing ambiguity prompts |
| Single-Pass Orchestration | No completeness check before composition; unused tool schemas; generic prompt; `[:8500]` tool clipping | Added bounded 3-iteration `evaluate_information_sufficiency` (`sufficiency.py`), optional `select_additional_tools_via_gateway`, dynamic page/objective prompting, 28,000-character tool payload budget, and complexity routing (`COPILOT_SUMMARIZATION` vs `COPILOT_REASONING`) |
| Verification & Table Rendering | Weak float-only verification; `answer_composer.py` emitted `list[dict]` rows without `columns` while `CopilotTable` called `row.map(...)` causing a browser render error on table blocks; `revision_diff` used `deltas` instead of `items` | Added two-stage `build_verified_answer_plan` + `verify_copilot_answer` (`answer_verifier.py`); emitted strict `columns` + `rows: list[list[str]]` across all 4 table blocks in `answer_composer.py`, hardened `copilot-message.tsx` & `copilot-table.tsx`, aligned `revision_diff` (`items`/`deltas`), and subscribed to `retrieval_progress` / `verification_completed` in `use-copilot-stream.ts` |
| Frontend Context & Diagnostics | 10/17 workspace views lacked `usePageContext`; no turn diagnostics store/UI | Wired `usePageContext` across all workspace views (`tender-overview-view.tsx`, `time-machine-view.tsx`, `knowledge-graph-view.tsx`, `clarifications-view.tsx`, `hypercore-monitor-view.tsx`, `live-processing-view.tsx`, `export-center-view.tsx`, `benchmarks-view.tsx`, `settings-view.tsx`, `tender-list-view.tsx`); added Alembic migration `0005_phase19_copilot_diagnostics`, RBAC-protected `/diagnostics` endpoints, and `CopilotDiagnosticsDrawer` |

---

## 2. Database & API Extensions

- **Alembic Migration:** `apps/api/migrations/versions/0005_phase19_copilot_diagnostics.py` (`0004_phase18_copilot` -> `0005_phase19_copilot_diagnostics`) adds:
  - `copilot_conversations.focus_state_json` (`JSON`, default `'{}'`)
  - `copilot_messages.diagnostics_json` (`JSON`, default `'{}'`)
- **Diagnostics API Routes (`apps/api/axiom/api/routes/copilot.py`):**
  - `GET /api/v1/copilot/messages/{message_id}/diagnostics`
  - `GET /api/v1/copilot/conversations/{conversation_id}/diagnostics`
- **Contracts Synced:** `packages/contracts/openapi.json`, `packages/contracts/src/api-schema.d.ts`, `packages/contracts/src/index.ts`.

---

## 3. Observed Post-Edit Verification Results

All checks below ran after the final code edit and passed with zero failures:

| Check | Command | Observed Result |
|---|---|---|
| Repo Lint & Static Checks | `apps\api\.venv\Scripts\python.exe scripts/axiom.py lint` | Exit `0` (`python -m compileall -q axiom tests`, `tsc --noEmit`, `eslint .`) |
| Phase 19 Copilot Suite (14 test modules + `conftest.py`) | `apps\api\.venv\Scripts\python.exe -m pytest apps/api/tests/copilot -v` | Exit `0` — **15 passed, 2 warnings in 18.44s** (`test_amendment_awareness.py`, `test_answer_verification.py`, `test_complete_list_retrieval.py`, `test_context_resolution.py`, `test_conversation_memory.py`, `test_document_retrieval.py`, `test_end_to_end_answers.py`, `test_information_sufficiency.py`, `test_provider_fallback.py`, `test_query_decomposition.py`, `test_question_understanding.py`, `test_security.py`, `test_structured_queries.py`, `test_tool_execution.py`) |
| Phase 18 Copilot Suite | `apps\api\.venv\Scripts\python.exe -m pytest apps/api/tests/test_phase18_copilot.py -v` | Exit `0` — **3 passed, 2 warnings in 15.09s** |
| Full Backend Suite | `apps\api\.venv\Scripts\python.exe -m pytest apps/api/tests -q -rs` | Exit `0` — **115 passed, 1 skipped, 2 warnings in 175.65s (0:02:55)** (`SKIPPED [1] apps\api\tests\test_phase17_ai_gateway.py:611`: opt-in live test skipped unless `AXIOM_RUN_LIVE_AI_TESTS=true` with synthetic-only authorization) |
| Frontend Unit & Component Tests | `npm.cmd --prefix apps\web run test` | Exit `0` — `vitest run`: **6 test files passed, 28 passed** in `7.94s` |
| Frontend Production Build | `npm.cmd --prefix apps\web run build` | Exit `0` — `next build` (`Next.js 15.5.29`), **27 routes compiled**, `16/16` static pages |
| Live Full-Stack Playwright E2E + Hosted Auth | `apps\api\.venv\Scripts\python.exe scripts/verify_e2e_playwright.py` | Exit `0` (`59s`) — `PLAYWRIGHT_E2E_SUCCESS: Full 20-step user journey passed end-to-end!` & `PLAYWRIGHT_HOSTED_AUTH_SUCCESS: Hosted login, HttpOnly cookie, CSRF & logout verified!` |

---

## 4. Honest Limitations & Degraded Modes

- **Offline Deterministic Synthesis:** In the workspace's default `rules_only` / `local_only` posture (or when local Ollama / consented external API credentials are absent), Copilot executes deterministic verification, unit normalization, FTS5/synonym retrieval, and structured composition directly; cloud LLM synthesis, complexity-routed gateway prose, and AI tool selection are verified against mocked `AIGateway` transport in CI while live external provider checks remain opt-in (`AXIOM_RUN_LIVE_AI_TESTS=true`).
- **SSE Turn Execution Model:** `POST /api/v1/copilot/conversations/{id}/messages` persists the completed turn and recorded stream events before returning, and `GET /api/v1/copilot/messages/{id}/stream` replays recorded `CopilotStreamEvent` frames sequentially over SSE (`retrieval_progress`, `tool_started`, `tool_completed`, `verification_completed`, `text_delta`, `response_block`, `message_completed`).
- **Lexical/FTS5 Hybrid Retrieval Offline:** Document retrieval combines SQLite FTS5 indexing, domain synonym expansion, lexical fallback, surrounding clause/table-header context windows, corrigendum superseded weighting, and knowledge-graph neighbor expansion without requiring an external vector/embedding service.
