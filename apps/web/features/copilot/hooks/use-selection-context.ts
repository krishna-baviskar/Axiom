"use client";

import { useCopilotContextStore } from "@/features/copilot/stores/context-store";
import { useCopilotStore } from "@/features/copilot/stores/copilot-store";

export function useSelectionContext() {
  const { updatePageContext, ...ctx } = useCopilotContextStore();
  const { setPanelMode, setDraftPrompt } = useCopilotStore();

  const askCopilotAbout = (
    prompt: string,
    selectionPatch?: {
      selectedPumpId?: string | null;
      selectedRequirementId?: string | null;
      selectedEvidenceId?: string | null;
      selectedDocumentId?: string | null;
      selectedFindingId?: string | null;
      selectedConditionId?: string | null;
      selectedFragmentId?: string | null;
      currentPdfPage?: number | null;
      currentSheetName?: string | null;
      selectedCells?: string | null;
      interactionState?: Record<string, unknown>;
    }
  ) => {
    if (selectionPatch) {
      updatePageContext(selectionPatch);
    }
    setPanelMode("open");
    setDraftPrompt(prompt);
  };

  return {
    selection: ctx,
    updateSelection: updatePageContext,
    askCopilotAbout,
  };
}
