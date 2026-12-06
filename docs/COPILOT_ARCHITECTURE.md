# AXIOM Copilot Architecture (`docs/COPILOT_ARCHITECTURE.md`)

**AXIOM Copilot** is a persistent, context-aware agentic AI assistant embedded inside the shared AXIOM workspace layout (`apps/web/components/layout/workspace-shell.tsx`), powered by a modular backend orchestrator (`apps/api/axiom/copilot/`) and the shared **AXIOM Universal AI Gateway** (`apps/api/axiom/providers/gateway.py`).

## 1. End-to-End Execution Pipeline

1. **Frontend Context & Selection Capture (`apps/web/features/copilot/`)**:
   - `CopilotProvider` tracks active `workspace_id`, `tender_id`, `route`, `page_type`, selected entity IDs (`selected_pump_id`, `selected_requirement_id`, `selected_document_id`, `selected_finding_id`, `selected_fragment_id`, `current_pdf_page`, `current_sheet_name`), filters, and attached tender document IDs inside `copilotContextStore`.
   - Switching workspace pages updates `copilotContextStore` cleanly **without wiping active conversation history**.
2. **Permission & Injection Guard (`permission_guard.py`)**:
   - Verifies workspace membership and tender RBAC before resolving context (`resolve_authorized_workspace_and_tender`).
   - Validates every frontend-supplied selection ID against the active `(workspace_id, tender_id)` and strips cross-workspace/invalid IDs safely.
   - Scans prompts for injection patterns (`scan_untrusted_text_flags`) and strips unsafe script/markup.
3. **Hybrid Context + Intent + Bounded Planning (`intent_router.py`, `query_planner.py`)**:
   - Classifies single and compound analytical queries deterministically.
   - Builds a deduplicated, bounded tool plan (`settings.copilot_max_tool_calls`, default `8`) — using exact database queries for counts/quantities/comparisons, SQLite FTS5 (`retrieval.py`) for document clauses, and domain engines (`hydraulic`, `Z3`, `Kleene`, `Zero-Loss`, `revision_tools`) for proofs & calculations.
4. **Deterministic-First Execution + Optional AI Gateway Synthesis (`orchestrator.py`, `answer_composer.py`)**:
   - In `rules_only` offline mode or when cloud calls are unauthorized, Copilot returns structured `ResponseBlock` items (`kpi_grid`, `table`, `chart`, `revision_diff`, `engineering_calc`, `warning`, `action_bar`) and deterministic markdown explanations cleanly.
   - When a Gateway provider/model is active and permitted by privacy policy, `AIGateway` receives delimited verified tool outputs (`<<<UNTRUSTED_TENDER_DOCUMENT_DATA_START/END>>>`), honoring fallback chains, budgets, rate limits, and circuit breakers.
5. **Answer Verification, Citations & Streaming (`answer_verifier.py`, `citation_resolver.py`, `streaming.py`)**:
   - Verifies citations belong strictly to the active tender, flags unverified large numbers if introduced by LLM text, strips any secret patterns, records `applicable_revision`, stores ordered SSE events (`copilot_stream_events`), and caches verified outputs in `CopilotAnswerCache` keyed by `tender_state_digest` + `revision_num` + `privacy_scope`.

## 2. Database Tables (`0004_phase18_copilot.py`)

- `copilot_conversations`: Workspace- and tender-scoped sessions with `scope_mode`, `revision_id`, `summary_text`, and `context_snapshot_json`.
- `copilot_messages`: Ordered `user` and `assistant` messages storing typed `response_blocks_json`, `citations_json`, `tool_summaries_json`, `actions_json`, `assumptions_json`, `unresolved_json`, `verification_status`, `applicable_revision`, `provider_id`, `model_id`, tokens, and cost.
- `copilot_stream_events`: Ordered SSE replay log supporting reconnect and cooperative cancellation.

## 3. REST & SSE Endpoints (`/api/v1/copilot/`)

- `POST /api/v1/copilot/conversations` & `GET /api/v1/copilot/conversations`
- `GET / PATCH / DELETE /api/v1/copilot/conversations/{id}`
- `POST /api/v1/copilot/conversations/{id}/messages`
- `GET /api/v1/copilot/messages/{id}/stream` (`text/event-stream`)
- `POST /api/v1/copilot/messages/{id}/cancel`
- `GET /api/v1/copilot/context`, `POST /api/v1/copilot/suggestions`, `GET /api/v1/copilot/capabilities`, `GET /api/v1/copilot/usage`
