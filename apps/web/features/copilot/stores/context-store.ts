"use client";

import { useSyncExternalStore } from "react";
import type { CopilotPageContext, CopilotPageType } from "@/features/copilot/types/copilot";

export interface CopilotContextState {
  route: string;
  pageType: CopilotPageType;
  workspaceId: string | null;
  tenderId: string | null;
  revisionId: number | null;
  selectedPumpId: string | null;
  selectedRequirementId: string | null;
  selectedEvidenceId: string | null;
  selectedDocumentId: string | null;
  selectedFindingId: string | null;
  selectedConditionId: string | null;
  selectedFragmentId: string | null;
  currentPdfPage: number | null;
  currentSheetName: string | null;
  selectedCells: string | null;
  activeFilters: Record<string, unknown>;
  visibleChartIds: string[];
  selectedRowIds: string[];
  currentJobId: string | null;
  attachedDocumentIds: string[];
  interactionState: Record<string, unknown>;
}

let ctxState: CopilotContextState = {
  route: "/dashboard",
  pageType: "dashboard",
  workspaceId: null,
  tenderId: null,
  revisionId: null,
  selectedPumpId: null,
  selectedRequirementId: null,
  selectedEvidenceId: null,
  selectedDocumentId: null,
  selectedFindingId: null,
  selectedConditionId: null,
  selectedFragmentId: null,
  currentPdfPage: null,
  currentSheetName: null,
  selectedCells: null,
  activeFilters: {},
  visibleChartIds: [],
  selectedRowIds: [],
  currentJobId: null,
  attachedDocumentIds: [],
  interactionState: {},
};

const listeners = new Set<() => void>();

function emit() {
  for (const listener of listeners) {
    listener();
  }
}

export const copilotContextStore = {
  getSnapshot: (): CopilotContextState => ctxState,
  getServerSnapshot: (): CopilotContextState => ctxState,
  subscribe: (listener: () => void) => {
    listeners.add(listener);
    return () => {
      listeners.delete(listener);
    };
  },
  updatePageContext: (patch: Partial<CopilotContextState>) => {
    ctxState = { ...ctxState, ...patch };
    emit();
  },
  toggleAttachedDocument: (docId: string) => {
    const exists = ctxState.attachedDocumentIds.includes(docId);
    const next = exists
      ? ctxState.attachedDocumentIds.filter((id) => id !== docId)
      : [...ctxState.attachedDocumentIds, docId];
    ctxState = { ...ctxState, attachedDocumentIds: next };
    emit();
  },
  clearSelection: () => {
    ctxState = {
      ...ctxState,
      selectedPumpId: null,
      selectedRequirementId: null,
      selectedEvidenceId: null,
      selectedFindingId: null,
      selectedConditionId: null,
      selectedFragmentId: null,
    };
    emit();
  },
};

export function buildApiPageContext(snap: CopilotContextState): CopilotPageContext {
  return {
    route: snap.route,
    page_type: snap.pageType,
    workspace_id: snap.workspaceId,
    tender_id: snap.tenderId,
    revision_id: snap.revisionId,
    selected_pump_id: snap.selectedPumpId,
    selected_requirement_id: snap.selectedRequirementId,
    selected_evidence_id: snap.selectedEvidenceId,
    selected_document_id: snap.selectedDocumentId,
    selected_finding_id: snap.selectedFindingId,
    selected_condition_id: snap.selectedConditionId,
    selected_fragment_id: snap.selectedFragmentId,
    current_pdf_page: snap.currentPdfPage,
    current_sheet_name: snap.currentSheetName,
    selected_cells: snap.selectedCells,
    active_filters: snap.activeFilters,
    visible_chart_ids: snap.visibleChartIds,
    selected_row_ids: snap.selectedRowIds,
    current_job_id: snap.currentJobId,
    attached_document_ids: snap.attachedDocumentIds,
    interaction_state: snap.interactionState,
  };
}

export function useCopilotContextStore() {
  const snap = useSyncExternalStore(
    copilotContextStore.subscribe,
    copilotContextStore.getSnapshot,
    copilotContextStore.getServerSnapshot
  );
  return {
    ...snap,
    updatePageContext: copilotContextStore.updatePageContext,
    toggleAttachedDocument: copilotContextStore.toggleAttachedDocument,
    clearSelection: copilotContextStore.clearSelection,
  };
}
