# AXIOM Copilot — Phase 19 Root-Cause Investigation Report

**Date:** 2026-12-06  
**Scope:** End-to-end audit of frontend composer, API transport, orchestration, context resolution, conversation memory, intent classification, query planning, tool execution, document retrieval, LLM gateway routing, answer composition, post-verification, citation resolution, and SSE streaming.

---

## 1. End-to-End Trace of an Actual User Question

Consider a realistic Sales Engineer query asked in the Copilot panel:
> *"Which pump needs the most power, why, and where is that information mentioned?"*  
> or a follow-up: *"What about its head?"* / *"Tell everything about this."*

1. **Frontend Composer & Context Transport (`apps/web/features/copilot/`)**
   - `CopilotComposer` -> `useCopilot` -> `chat-api.ts` sends `POST /api/v1/copilot/conversations/{id}/messages` with `{ question, page_context, scope_mode, preferred_provider, preferred_model, external_data_authorized }`.
   - `usePageContext` / `useSelectionContext` only populate `page_context` on 7 of 17 application views. On `tender-overview-view.tsx`, `time-machine-view.tsx`, `knowledge-graph-view.tsx`, `clarifications-view.tsx`, `hypercore-monitor-view.tsx`, `live-processing-view.tsx`, `export-center-view.tsx`, `benchmarks-view.tsx`, `settings-view.tsx`, and `tender-list-view.tsx`, Copilot receives stale or generic `dashboard` page context with missing `selected_*_id` fields.
2. **Backend API & Service (`apps/api/axiom/api/routes/copilot.py`, `apps/api/axiom/copilot/service.py`)**
   - `post_copilot_message` enforces CSRF & RBAC (`min_role="viewer"`), then calls `CopilotService.post_message` -> `CopilotOrchestrator.execute_turn`.
   - Note: `post_message` computes the entire turn synchronously inside `POST /messages` before returning `{ message, envelope, stream_url }`; `GET /messages/{id}/stream` replays recorded `CopilotStreamEvent` rows sequentially rather than streaming incremental pipeline verification events during execution.
3. **Context Construction (`context_builder.py`, `context_registry.py`)**
   - `build_semantic_context` validates ownership/existence of `tender_id` and selected IDs, resolves `effective_revision_number` via `get_effective_revision_number`, counts KPIs, and loads `load_routing_policy`.
   - However, active pump/requirement/finding summaries are shallow snapshots and do not bind conversation history pronouns cleanly.
4. **Conversation Memory (`conversation_memory.py`, `persistence/models.py`)**
   - `build_memory_context` returns only a flat window of truncated text lines (`user:` / `assistant:`).
   - Neither `CopilotConversation` nor `conversation_memory.py` persists structured focus entities (`last_pump_id`, `last_requirement_id`, `last_document_id`, `last_comparison_entities`, `last_amendment_id`, `last_citations`). Follow-ups such as *"its head"*, *"compare these two"*, *"why was it changed?"*, and *"where did you get this?"* fail to resolve targets when `selected_pump_id` is unset in the UI.
5. **Intent Classification & Query Planning (`intent_router.py`, `query_planner.py`)**
   - `classify_intent` runs 13 fixed regex rules (`_INTENT_PATTERNS`). Any question outside those exact phrasings, containing typos (`pums`, `valeu`), abbreviations (`TDH`, `kW`, `EMD`), or multi-part requirements collapses into a single bucket (`overview` / `general` / `pump_query`) with no structured fields (objective, entities, requested parameters, extremum direction, comparison operator, expected format, calculation vs fact separation, or ambiguity flags).
   - `build_query_plan` emits a rigid 1–3 tool call script once. It cannot decompose a compound query like *"most power, why, and where mentioned"* into: (a) enumerate all `new_equipment` pumps -> (b) collect/normalize stated motor power vs calculated shaft power across all pumps -> (c) deterministically rank values & report missing ratings -> (d) inspect motor/engineering validation findings -> (e) pull exact document/page/clause citations.
6. **Tool Execution & Silent Data Truncation (`tools/*.py`, `structured_query.py`)**
   - **Truncation:** `pump_tools.py:_tool_compare_pumps` slices `[:4]` pumps regardless of tender size; `compliance_tools.py` caps citation enrichment (`[:8]`); `answer_composer.py` slices `req_pumps[:12]`, `conds[:10]`, `findings[:5]`, `changes[:8]`, `hits[:5]`, and clips serialized JSON at `[:8500]` chars in `delimited_prompt`.
   - **Missing Normalized Extremum / Ranking:** No deterministic cross-pump ranking tool normalizes units with `Pint`/`Decimal` across pumps or separates `motor_power` facts from `calculated shaft power`.
   - **Broken Zero-Loss Investigation:** `zero_loss_tools.py:_tool_investigate_missing_requirement` passes empty `[]` lists for `technical_requirements`, `commercial_conditions`, and `pumps` instead of reading persisted tender requirements/pumps.
   - **Ignored Parameter & Entity Lookups:** `engineering_tools.py:_tool_validate_motor_requirement` does not resolve `pump_tag` directly when `entity_id` is omitted; `graph_tools.py` requires raw UUID `node_id` instead of accepting pump tag or document filename.
7. **Broken / Shallow Retrieval (`retrieval.py`, `tenders.py:_build_index_from_persisted_pack`)**
   - `retrieval.py` constructs `HyperCoreDependencyIndex.build_index(...)` on every turn with `technical_requirements=[]`, `commercial_conditions=[]`, and `pumps=[]` (indexing only fragments), with no session/revision index reuse.
   - Retrieval lacks: (a) heading-hierarchy / table-header / cell-range metadata preservation & expansion, (b) parent-child surrounding clause expansion, (c) explicit effective-vs-superseded status filtering and weighting, (d) domain synonym/semantic fallback when exact FTS tokens miss (`EMD` <-> `earnest money deposit`, `TDH` <-> `total dynamic head`), and (e) knowledge-graph cross-reference expansion.
8. **Single-Pass Orchestration Without Sufficiency Verification (`orchestrator.py`)**
   - After `execute_tool_plan` runs once, the orchestrator proceeds straight to composition without verifying whether: the target entity was found, all pumps in a complete-list request were included, numeric units exist to compute/compare, revision/effective status is known, or citations actually support the claim.
9. **LLM Routing, Prompt Construction, Unused Tool Schemas & Weak Verification (`answer_composer.py`, `answer_verifier.py`, `providers/gateway.py`)**
   - `CopilotToolRegistry.to_openai_tool_schemas()` is defined in `tool_registry.py` but never invoked for dynamic tool selection / multi-step AI routing (`GenerationRequest` has no typed tool-selection loop integration).
   - `answer_composer.py` relies on one generic system prompt without role depth, active workspace/page context explanation, explicit untrusted-data framing for conversation snippets, or structured `AnswerPlan` pre-verification.
   - `answer_verifier.py` performs only regex float checks against evidence text and does not verify totals, ordering (`highest`/`lowest`), deadlines, `AND`/`OR` alternatives, unit mismatches, or contradictions between LLM prose and deterministic tool outputs (nor does it repair/fallback when conflicts occur).
   - Error/privacy attribution exists at a basic level (`blocked_privacy`), yet there is no persisted per-turn developer diagnostics record (`intent`, `subqueries`, `tools`, `retrieval`, `sufficiency`, `verification`, `route`, `latency`).

---

## 2. Summary Root-Cause Matrix

| Pipeline Stage | Current Defect | Impact on User Answers |
|---|---|---|
| Question Understanding | 13 regex buckets, no structured intent or typo/slang normalization | Informal, misspelled, or compound questions hit fallback templates |
| Query Decomposition | Single fixed plan per regex bucket | Multi-part ("which + why + where") queries drop parts |
| Structured Queries & Tools | `[:4]` pump cap, no unit-normalized extremum ranking, `[]` bug in `investigate_missing_requirement`, `pump_tag`/graph tag lookup gaps | Wrong "highest/lowest" answers, incomplete lists, broken missing-item checks |
| Document Retrieval | Empty requirements/pumps passed to FTS5 index, no table/clause expansion, no superseded awareness or synonym expansion | Misses clauses phrased with synonyms, returns table rows without column headers |
| Sufficiency Loop | Single pass, no completeness/evidence checks | Answers with gaps or guesses instead of targeted follow-up retrieval |
| Conversation Memory | Flat truncated text only; no `ConversationFocusState` | Pronouns ("its", "these two", "this") and follow-ups fail |
| Answer Synthesis & Verification | Generic prompt, `[:8500]` truncation, no two-stage `AnswerPlan` check | Hallucinated ordering/units/totals or truncated lists go unflagged |
| Frontend Context & Diagnostics | 10/17 views missing `usePageContext`; no developer diagnostics API/UI | Context blind spots on 10 views; difficult debugging of turn failures |

---

## 3. Architectural Repair Strategy (Phase 19)
All repairs reuse existing AXIOM modules (`AIGateway`, `HyperCoreDependencyIndex`, `Pint`/`Decimal`/`Z3`, Zero-Loss engine, `CopilotService`, and `Tenant/RBAC` guards) while adding:
1. Structured `StructuredQuestionIntent`, `SubQueryStep`, `SufficiencyCheckResult`, `ConversationFocusState`, `AnswerPlan`, and `CopilotTurnDiagnostics` contracts + Alembic migration `0005_phase19_copilot_diagnostics`.
2. Hybrid deterministic + semantic question understanding (`question_understanding.py`) and multi-step query decomposer (`query_planner.py`).
3. Revision-aware session-cached retrieval (`retrieval.py` + enriched `_build_index_from_persisted_pack`) with parent-child clause expansion, table-header preservation, superseded weighting, domain synonyms, and graph cross-references.
4. Repaired & expanded tools (cross-pump Pint/Decimal ranking separating stated vs calculated power, full paginated lists, fixed `investigate_missing_requirement`, tag-based motor & graph lookup, evidence validation, classification rationale).
5. Bounded sufficiency loop in `orchestrator.py` + dynamic tool-selection integration via `AIGateway` + two-stage `AnswerPlan` -> `AnswerVerifier` checking quantities, units, totals, ordering, deadlines, and `AND`/`OR` logic.
6. Persisted turn diagnostics (`/api/v1/copilot/messages/{id}/diagnostics`, `/conversations/{id}/diagnostics`) + developer diagnostics drawer + complete `usePageContext` coverage across all 17 views.
