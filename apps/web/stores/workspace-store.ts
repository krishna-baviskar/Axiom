"use client";

import { useSyncExternalStore } from "react";

interface WorkspaceSelectionState {
  activeWorkspaceId: string | null;
  activeTenderId: string | null;
}

let state: WorkspaceSelectionState = {
  activeWorkspaceId: null,
  activeTenderId: null,
};

const listeners = new Set<() => void>();

function emit() {
  for (const listener of listeners) {
    listener();
  }
}

export const workspaceStore = {
  getSnapshot: (): WorkspaceSelectionState => state,
  getServerSnapshot: (): WorkspaceSelectionState => state,
  subscribe: (listener: () => void) => {
    listeners.add(listener);
    return () => {
      listeners.delete(listener);
    };
  },
  setActiveWorkspaceId: (workspaceId: string | null) => {
    if (state.activeWorkspaceId === workspaceId) return;
    state = { ...state, activeWorkspaceId: workspaceId, activeTenderId: null };
    emit();
  },
  setActiveTenderId: (tenderId: string | null) => {
    if (state.activeTenderId === tenderId) return;
    state = { ...state, activeTenderId: tenderId };
    emit();
  },
};

export function useWorkspaceStore() {
  const snapshot = useSyncExternalStore(
    workspaceStore.subscribe,
    workspaceStore.getSnapshot,
    workspaceStore.getServerSnapshot
  );
  return {
    ...snapshot,
    setActiveWorkspaceId: workspaceStore.setActiveWorkspaceId,
    setActiveTenderId: workspaceStore.setActiveTenderId,
  };
}
