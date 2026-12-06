"use client";

import * as React from "react";
import { useCopilotContextStore, type CopilotContextState } from "@/features/copilot/stores/context-store";

export function usePageContext(
  pageMeta: Partial<
    Pick<
      CopilotContextState,
      | "pageType"
      | "revisionId"
      | "selectedDocumentId"
      | "selectedPumpId"
      | "selectedRequirementId"
      | "selectedEvidenceId"
      | "selectedFindingId"
      | "selectedConditionId"
      | "selectedFragmentId"
      | "currentPdfPage"
      | "currentSheetName"
      | "selectedCells"
      | "activeFilters"
      | "visibleChartIds"
      | "selectedRowIds"
      | "currentJobId"
      | "interactionState"
    >
  >
) {
  const { updatePageContext } = useCopilotContextStore();
  const serialized = JSON.stringify(pageMeta);

  React.useEffect(() => {
    updatePageContext(JSON.parse(serialized) as Partial<CopilotContextState>);
  }, [serialized, updatePageContext]);
}
