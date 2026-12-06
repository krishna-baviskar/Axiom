"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useToast } from "@/components/providers/toast-provider";
import { copilotApi } from "@/features/copilot/lib/chat-api";
import { useCopilotStream } from "@/features/copilot/hooks/use-copilot-stream";
import { buildApiPageContext, useCopilotContextStore } from "@/features/copilot/stores/context-store";
import { useCopilotStore } from "@/features/copilot/stores/copilot-store";
import type { CopilotScopeMode } from "@/features/copilot/types/copilot";

export const copilotKeys = {
  conversations: (ws?: string | null, tid?: string | null) =>
    ["copilot", "conversations", ws ?? "all", tid ?? "all"] as const,
  conversation: (id: string | null) => ["copilot", "conversation", id ?? "none"] as const,
  context: (ctxSig: string, scope?: string | null) =>
    ["copilot", "context", ctxSig, scope ?? "auto"] as const,
  suggestions: (ctxSig: string, scope?: string | null) =>
    ["copilot", "suggestions", ctxSig, scope ?? "auto"] as const,
  capabilities: (ws?: string | null) => ["copilot", "capabilities", ws ?? "default"] as const,
  usage: (ws?: string | null, tid?: string | null) =>
    ["copilot", "usage", ws ?? "default", tid ?? "all"] as const,
};

export function useCopilot() {
  const qc = useQueryClient();
  const { pushToast } = useToast();
  const store = useCopilotStore();
  const ctxState = useCopilotContextStore();
  const stream = useCopilotStream();

  const apiCtx = React.useMemo(() => buildApiPageContext(ctxState), [ctxState]);
  const ctxSig = React.useMemo(() => JSON.stringify(apiCtx), [apiCtx]);
  const activeScope: CopilotScopeMode =
    store.scopeMode ?? (apiCtx.tender_id ? "current_tender" : "workspace_tenders");

  const conversationsQuery = useQuery({
    queryKey: copilotKeys.conversations(apiCtx.workspace_id, apiCtx.tender_id),
    queryFn: () => copilotApi.listConversations(apiCtx.workspace_id, apiCtx.tender_id),
    staleTime: 10_000,
  });

  const activeConvId =
    store.activeConversationId ?? conversationsQuery.data?.items?.[0]?.id ?? null;

  const conversationDetailQuery = useQuery({
    queryKey: copilotKeys.conversation(activeConvId),
    queryFn: () => copilotApi.getConversation(activeConvId!, apiCtx.workspace_id),
    enabled: Boolean(activeConvId),
    staleTime: 5_000,
  });

  const contextQuery = useQuery({
    queryKey: copilotKeys.context(ctxSig, store.scopeMode),
    queryFn: () => copilotApi.getContext(apiCtx, store.scopeMode),
    staleTime: 10_000,
  });

  const suggestionsQuery = useQuery({
    queryKey: copilotKeys.suggestions(ctxSig, store.scopeMode),
    queryFn: () =>
      copilotApi.getSuggestions({ page_context: apiCtx, scope_mode: store.scopeMode }),
    staleTime: 15_000,
  });

  const capabilitiesQuery = useQuery({
    queryKey: copilotKeys.capabilities(apiCtx.workspace_id),
    queryFn: () => copilotApi.getCapabilities(apiCtx.workspace_id),
    staleTime: 30_000,
  });

  const createConvMutation = useMutation({
    mutationFn: (title?: string) =>
      copilotApi.createConversation({
        workspace_id: apiCtx.workspace_id,
        tender_id: apiCtx.tender_id,
        title: title ?? "New Copilot Session",
        scope_mode: activeScope,
        page_context: apiCtx,
      }),
    onSuccess: (conv) => {
      store.setActiveConversationId(conv.id);
      store.setHistoryOpen(false);
      void qc.invalidateQueries({ queryKey: ["copilot", "conversations"] });
    },
  });

  const renameConvMutation = useMutation({
    mutationFn: ({ id, title }: { id: string; title: string }) =>
      copilotApi.updateConversation(id, { workspace_id: apiCtx.workspace_id, title }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["copilot", "conversations"] });
      void qc.invalidateQueries({ queryKey: copilotKeys.conversation(activeConvId) });
    },
  });

  const deleteConvMutation = useMutation({
    mutationFn: (id: string) => copilotApi.deleteConversation(id, apiCtx.workspace_id),
    onSuccess: (_res, deletedId) => {
      if (store.activeConversationId === deletedId) {
        store.setActiveConversationId(null);
      }
      void qc.invalidateQueries({ queryKey: ["copilot", "conversations"] });
    },
  });

  const sendMessageMutation = useMutation({
    mutationFn: async (question: string) => {
      let convId = activeConvId;
      if (!convId) {
        const created = await copilotApi.createConversation({
          workspace_id: apiCtx.workspace_id,
          tender_id: apiCtx.tender_id,
          title: "New Copilot Session",
          scope_mode: activeScope,
          page_context: apiCtx,
        });
        convId = created.id;
        store.setActiveConversationId(convId);
      }
      const turn = await copilotApi.postMessage(convId, {
        question,
        page_context: apiCtx,
        scope_mode: activeScope,
        preferred_provider: store.preferredProvider,
        preferred_model: store.preferredModel,
        external_data_authorized: store.externalDataAuthorized,
      });
      return { convId, turn };
    },
    onSuccess: ({ convId, turn }) => {
      void qc.invalidateQueries({ queryKey: ["copilot", "conversations"] });
      void qc.invalidateQueries({ queryKey: copilotKeys.conversation(convId) });
      void qc.invalidateQueries({ queryKey: ["copilot", "usage"] });
      if (turn.message.id && typeof EventSource !== "undefined") {
        stream.startEventReplay(turn.message.id, apiCtx.workspace_id, () => {
          void qc.invalidateQueries({ queryKey: copilotKeys.conversation(convId) });
        });
      }
    },
    onError: (err) => {
      pushToast({
        variant: "critical",
        title: "Copilot Request Failed",
        description: err instanceof Error ? err.message : "Could not process Copilot message.",
      });
    },
  });

  const cancelActiveGeneration = async () => {
    if (stream.streamingMessageId) {
      try {
        await copilotApi.cancelMessage(stream.streamingMessageId, apiCtx.workspace_id);
      } catch {
        // Ignore transient disconnect
      }
      stream.stopStream();
      void qc.invalidateQueries({ queryKey: copilotKeys.conversation(activeConvId) });
    }
  };

  return {
    store,
    ctxState,
    apiCtx,
    activeScope,
    activeConvId,
    conversations: conversationsQuery.data?.items ?? [],
    conversationsLoading: conversationsQuery.isLoading,
    messages: conversationDetailQuery.data?.messages ?? [],
    messagesLoading: conversationDetailQuery.isLoading,
    semanticContext: contextQuery.data,
    suggestions: suggestionsQuery.data?.suggestions ?? [],
    capabilities: capabilitiesQuery.data,
    isSending: sendMessageMutation.isPending || Boolean(stream.streamingMessageId),
    liveText: stream.liveText,
    liveOperations: stream.liveOperations,
    createNewChat: () => createConvMutation.mutateAsync(undefined),
    selectConversation: (id: string) => {
      store.setActiveConversationId(id);
      store.setHistoryOpen(false);
    },
    renameConversation: (id: string, title: string) =>
      renameConvMutation.mutateAsync({ id, title }),
    deleteConversation: (id: string) => deleteConvMutation.mutateAsync(id),
    sendMessage: (question: string) => sendMessageMutation.mutateAsync(question),
    cancelGeneration: cancelActiveGeneration,
    updateContext: ctxState.updatePageContext,
    toggleAttachedDocument: ctxState.toggleAttachedDocument,
  };
}
