# AXIOM Copilot Context System (`docs/COPILOT_CONTEXT_SYSTEM.md`)

Instead of DOM scraping or screenshot analysis, AXIOM Copilot uses a structured **Semantic Context Registry** linking frontend selection stores cleanly to server-verified backend data.

## 1. Frontend Context Propagation

- `copilotContextStore` (`apps/web/features/copilot/stores/context-store.ts`) tracks:
  - `route`, `pageType`, `workspaceId`, `tenderId`, `revisionId`
  - Selected IDs: `selectedPumpId`, `selectedRequirementId`, `selectedEvidenceId`, `selectedDocumentId`, `selectedFindingId`, `selectedConditionId`, `selectedFragmentId`
  - Document coordinates & UI state: `currentPdfPage`, `currentSheetName`, `selectedCells`, `activeFilters`, `visibleChartIds`, `selectedRowIds`, `currentJobId`, `attachedDocumentIds`
- Workspace screens register active context via `usePageContext(...)` and attach granular item queries via `useSelectionContext().askCopilotAbout(...)` (`Ask Copilot` actions on pump rows, technical parameters, engineering findings, commercial conditions, and Zero-Loss fragments).

## 2. Scope Modes

Users switch scope cleanly in the Composer:
- `current_page`
- `current_selection`
- `current_tender` (default whenever a tender pack is active)
- `selected_documents`
- `workspace_tenders` (default when viewing `/dashboard`, `/benchmarks`, or `/settings`)

## 3. Semantic Dashboard Metrics (`context_registry.py`)

`build_semantic_dashboard_metrics` exposes explicit `MetricDefinition`, `ChartDataContext`, and `TableContextSnapshot` structures directly to Copilot:
- Exact calculation formulas (e.g., `SUM(quantity_requested) over new_equipment consolidated entities`, `(total_fragments - unresolved_fragments) / total_fragments * 100`)
- Backend REST endpoints & SQL tables
- Active filters, revision number, and explicit caveats/limitations

## 4. Revision-Aware Memory & Cache Invalidation

- `prepare_conversation_memory` keeps recent turns verbatim within `settings.copilot_history_token_budget` (`6000` default) and summarizes older messages explicitly marked as **non-authoritative**.
- Switching `tender_id` isolates prior tender turns and inserts a clear scope-change boundary warning.
- `CopilotAnswerCache` hashes `tender_state_digest` (documents SHA-256 hashes, revision count, requirement count, finding count, `updated_at`), guaranteeing automatic invalidation whenever a corrigendum or re-extraction updates the tender. Prior-revision answers display an explicit `revision_warning`.
