"use client";

import { useSyncExternalStore } from "react";
import type {
  CopilotPanelMode,
  CopilotScopeMode,
  CopilotUIAction,
} from "@/features/copilot/types/copilot";

export interface CopilotUiState {
  panelMode: CopilotPanelMode;
  widthPx: number;
  activeConversationId: string | null;
  scopeMode: CopilotScopeMode | null;
  preferredProvider: string | null;
  preferredModel: string | null;
  externalDataAuthorized: boolean;
  historyOpen: boolean;
  streamingMessageId: string | null;
  liveText: string;
  liveOperations: string[];
  pendingConfirmationAction: CopilotUIAction | null;
  draftPrompt: string;
}

const DEFAULT_WIDTH = 410;

let state: CopilotUiState = {
  panelMode: "open",
  widthPx: DEFAULT_WIDTH,
  activeConversationId: null,
  scopeMode: null,
  preferredProvider: null,
  preferredModel: null,
  externalDataAuthorized: false,
  historyOpen: false,
  streamingMessageId: null,
  liveText: "",
  liveOperations: [],
  pendingConfirmationAction: null,
  draftPrompt: "",
};

const listeners = new Set<() => void>();

function emit() {
  for (const listener of listeners) {
    listener();
  }
}

export const copilotStore = {
  getSnapshot: (): CopilotUiState => state,
  getServerSnapshot: (): CopilotUiState => state,
  subscribe: (listener: () => void) => {
    listeners.add(listener);
    return () => {
      listeners.delete(listener);
    };
  },
  setPanelMode: (panelMode: CopilotPanelMode) => {
    if (state.panelMode === panelMode) return;
    state = { ...state, panelMode };
    emit();
  },
  toggleOpen: () => {
    const next: CopilotPanelMode = state.panelMode === "collapsed" ? "open" : "collapsed";
    state = { ...state, panelMode: next };
    emit();
  },
  setWidthPx: (widthPx: number) => {
    const clamped = Math.max(360, Math.min(640, Math.round(widthPx)));
    if (state.widthPx === clamped) return;
    state = { ...state, widthPx: clamped };
    emit();
  },
  setActiveConversationId: (activeConversationId: string | null) => {
    if (state.activeConversationId === activeConversationId) return;
    state = { ...state, activeConversationId };
    emit();
  },
  setScopeMode: (scopeMode: CopilotScopeMode | null) => {
    if (state.scopeMode === scopeMode) return;
    state = { ...state, scopeMode };
    emit();
  },
  setModelSelection: (preferredProvider: string | null, preferredModel: string | null) => {
    state = { ...state, preferredProvider, preferredModel };
    emit();
  },
  setExternalDataAuthorized: (externalDataAuthorized: boolean) => {
    state = { ...state, externalDataAuthorized };
    emit();
  },
  setHistoryOpen: (historyOpen: boolean) => {
    state = { ...state, historyOpen };
    emit();
  },
  setStreamingProgress: (
    streamingMessageId: string | null,
    liveText = "",
    liveOperations: string[] = []
  ) => {
    state = { ...state, streamingMessageId, liveText, liveOperations };
    emit();
  },
  appendLiveText: (delta: string) => {
    state = { ...state, liveText: state.liveText + delta };
    emit();
  },
  pushLiveOperation: (op: string) => {
    if (!op || state.liveOperations.includes(op)) return;
    state = { ...state, liveOperations: [...state.liveOperations, op] };
    emit();
  },
  setPendingConfirmationAction: (pendingConfirmationAction: CopilotUIAction | null) => {
    state = { ...state, pendingConfirmationAction };
    emit();
  },
  setDraftPrompt: (draftPrompt: string) => {
    state = { ...state, draftPrompt };
    emit();
  },
};

export function useCopilotStore() {
  const snap = useSyncExternalStore(
    copilotStore.subscribe,
    copilotStore.getSnapshot,
    copilotStore.getServerSnapshot
  );
  return {
    ...snap,
    setPanelMode: copilotStore.setPanelMode,
    toggleOpen: copilotStore.toggleOpen,
    setWidthPx: copilotStore.setWidthPx,
    setActiveConversationId: copilotStore.setActiveConversationId,
    setScopeMode: copilotStore.setScopeMode,
    setModelSelection: copilotStore.setModelSelection,
    setExternalDataAuthorized: copilotStore.setExternalDataAuthorized,
    setHistoryOpen: copilotStore.setHistoryOpen,
    setStreamingProgress: copilotStore.setStreamingProgress,
    appendLiveText: copilotStore.appendLiveText,
    pushLiveOperation: copilotStore.pushLiveOperation,
    setPendingConfirmationAction: copilotStore.setPendingConfirmationAction,
    setDraftPrompt: copilotStore.setDraftPrompt,
  };
}
