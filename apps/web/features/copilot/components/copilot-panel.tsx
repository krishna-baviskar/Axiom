"use client";

import * as React from "react";
import { motion, useReducedMotion } from "motion/react";
import { CopilotComposer } from "@/features/copilot/components/copilot-composer";
import { CopilotConfirmation } from "@/features/copilot/components/copilot-confirmation";
import { CopilotContextBar } from "@/features/copilot/components/copilot-context-bar";
import { CopilotEmptyState } from "@/features/copilot/components/copilot-empty-state";
import { CopilotHeader } from "@/features/copilot/components/copilot-header";
import { CopilotHistory } from "@/features/copilot/components/copilot-history";
import { CopilotMessageList } from "@/features/copilot/components/copilot-message-list";
import { CopilotSuggestions } from "@/features/copilot/components/copilot-suggestions";
import { useCopilot } from "@/features/copilot/hooks/use-copilot";
import { useCopilotActions } from "@/features/copilot/hooks/use-copilot-actions";
import { formatPageLabel } from "@/features/copilot/lib/context-registry";

export function CopilotPanel() {
  const {
    store,
    ctxState,
    activeScope,
    activeConvId,
    conversations,
    messages,
    semanticContext,
    suggestions,
    isSending,
    liveText,
    liveOperations,
    createNewChat,
    selectConversation,
    renameConversation,
    deleteConversation,
    sendMessage,
    cancelGeneration,
    toggleAttachedDocument,
  } = useCopilot();
  const {
    pendingConfirmationAction,
    triggerAction,
    confirmPendingAction,
    cancelPendingAction,
  } = useCopilotActions();
  const reduced = useReducedMotion();

  const isCollapsed = store.panelMode === "collapsed";
  const isExpanded = store.panelMode === "expanded";
  const panelWidth = isExpanded ? Math.max(540, store.widthPx) : store.widthPx;

  const resizingRef = React.useRef(false);
  React.useEffect(() => {
    const onMove = (e: MouseEvent) => {
      if (!resizingRef.current) return;
      const nextWidth = window.innerWidth - e.clientX;
      store.setWidthPx(nextWidth);
    };
    const onUp = () => {
      resizingRef.current = false;
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
    return () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
  }, [store]);

  if (isCollapsed) return null;

  const selectedPumpTag =
    (semanticContext?.active_entity_summary?.selected_pump as { primary_tag?: string } | undefined)
      ?.primary_tag ?? null;
  const modelLabel = store.preferredModel || semanticContext?.ai_provider_active || "rules_only";

  const handleRegenerate = (assistantIdx: number) => {
    for (let i = assistantIdx - 1; i >= 0; i--) {
      const m = messages[i];
      if (m && m.role === "user") {
        void sendMessage(m.content);
        return;
      }
    }
  };

  return (
    <>
      <motion.aside
        data-testid="copilot-panel"
        aria-label="AXIOM Copilot Assistant"
        initial={reduced ? undefined : { opacity: 0, x: 24 }}
        animate={{ opacity: 1, x: 0 }}
        exit={reduced ? undefined : { opacity: 0, x: 24 }}
        transition={{ duration: reduced ? 0 : 0.18 }}
        style={{ width: panelWidth }}
        className="fixed inset-y-0 right-0 z-40 flex max-w-full flex-col border-l border-[var(--axiom-border-strong)] bg-[var(--axiom-bg-surface)] shadow-xl lg:static lg:z-auto lg:h-screen lg:sticky lg:top-0 lg:shrink-0 lg:shadow-none"
      >
        {/* Drag Resize Handle (Desktop) */}
        <div
          role="separator"
          aria-orientation="vertical"
          aria-label="Resize Copilot panel"
          onMouseDown={() => {
            resizingRef.current = true;
          }}
          className="hidden lg:block absolute inset-y-0 left-0 w-1 cursor-col-resize hover:bg-[var(--axiom-accent-primary)]/40"
        />

        <CopilotHeader
          modelLabel={modelLabel}
          panelMode={store.panelMode}
          onNewChat={() => void createNewChat()}
          onToggleHistory={() => store.setHistoryOpen(!store.historyOpen)}
          onToggleExpand={() =>
            store.setPanelMode(store.panelMode === "expanded" ? "open" : "expanded")
          }
          onMinimize={() => store.setPanelMode("collapsed")}
          onClose={() => store.setPanelMode("collapsed")}
        />

        <CopilotContextBar
          pageType={ctxState.pageType}
          semanticContext={semanticContext}
          activeScope={activeScope}
          selectedPumpTag={selectedPumpTag}
        />

        {store.historyOpen ? (
          <CopilotHistory
            conversations={conversations}
            activeId={activeConvId}
            onSelect={selectConversation}
            onRename={(id, t) => void renameConversation(id, t)}
            onDelete={(id) => void deleteConversation(id)}
            onClose={() => store.setHistoryOpen(false)}
          />
        ) : messages.length === 0 && !isSending ? (
          <CopilotEmptyState
            pageLabel={formatPageLabel(ctxState.pageType)}
            tenderTitle={semanticContext?.tender_title}
            suggestions={suggestions}
            onSelectSuggestion={(q) => void sendMessage(q)}
          />
        ) : (
          <>
            <CopilotMessageList
              messages={messages}
              isSending={isSending}
              liveText={liveText}
              liveOperations={liveOperations}
              panelVisible={!isCollapsed}
              onTriggerAction={triggerAction}
              onRegenerate={handleRegenerate}
              onSelectFollowup={(q) => void sendMessage(q)}
            />
            {messages.length > 0 && suggestions.length > 0 && !isSending ? (
              <div className="border-t border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-canvas)] px-3 py-2">
                <CopilotSuggestions
                  suggestions={suggestions.slice(0, 2)}
                  onSelect={(q) => void sendMessage(q)}
                />
              </div>
            ) : null}
          </>
        )}

        <CopilotComposer
          tenderId={ctxState.tenderId}
          scopeMode={activeScope}
          preferredProvider={store.preferredProvider}
          preferredModel={store.preferredModel}
          attachedDocumentIds={ctxState.attachedDocumentIds}
          draftPrompt={store.draftPrompt}
          isSending={isSending}
          onScopeChange={(s) => store.setScopeMode(s)}
          onModelChange={(p, m) => store.setModelSelection(p, m)}
          onToggleDoc={toggleAttachedDocument}
          onDraftChange={(v) => store.setDraftPrompt(v)}
          onSend={(q) => void sendMessage(q)}
          onStop={() => void cancelGeneration()}
        />
      </motion.aside>

      <CopilotConfirmation
        action={pendingConfirmationAction}
        onConfirm={confirmPendingAction}
        onCancel={cancelPendingAction}
      />
    </>
  );
}
