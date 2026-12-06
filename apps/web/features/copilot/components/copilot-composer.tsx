"use client";

import * as React from "react";
import { Paperclip, Send, Square } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Select, Textarea } from "@/components/ui/form-primitives";
import { CopilotModelSelector } from "@/features/copilot/components/copilot-model-selector";
import { useDocumentsQuery } from "@/hooks/use-axiom";
import type { CopilotScopeMode } from "@/features/copilot/types/copilot";

export function CopilotComposer({
  tenderId,
  scopeMode,
  preferredProvider,
  preferredModel,
  attachedDocumentIds,
  draftPrompt,
  isSending,
  onScopeChange,
  onModelChange,
  onToggleDoc,
  onDraftChange,
  onSend,
  onStop,
}: {
  tenderId: string | null;
  scopeMode: CopilotScopeMode;
  preferredProvider: string | null;
  preferredModel: string | null;
  attachedDocumentIds: string[];
  draftPrompt: string;
  isSending: boolean;
  onScopeChange: (scope: CopilotScopeMode) => void;
  onModelChange: (provider: string | null, model: string | null) => void;
  onToggleDoc: (docId: string) => void;
  onDraftChange: (v: string) => void;
  onSend: (q: string) => void;
  onStop: () => void;
}) {
  const [docsOpen, setDocsOpen] = React.useState(false);
  const docsQuery = useDocumentsQuery(tenderId);
  const docs = docsQuery.data?.items ?? [];

  const handleSubmit = () => {
    const trimmed = draftPrompt.trim();
    if (!trimmed || isSending) return;
    onDraftChange("");
    onSend(trimmed);
  };

  return (
    <div className="shrink-0 space-y-2 border-t border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-surface)] p-2.5">
      {docsOpen && tenderId ? (
        <div className="max-h-36 space-y-1 overflow-y-auto rounded-md border border-[var(--axiom-border-strong)] bg-[var(--axiom-bg-canvas)] p-2 text-[11px]">
          <div className="flex items-center justify-between font-semibold">
            <span>Focus Existing Tender Documents</span>
            <button type="button" onClick={() => setDocsOpen(false)} className="text-[10px] underline">
              Done
            </button>
          </div>
          {docs.length === 0 ? (
            <p className="text-[10px] text-[var(--axiom-text-muted)]">No uploaded documents in tender.</p>
          ) : (
            docs.map((d) => {
              const checked = attachedDocumentIds.includes(d.id);
              return (
                <label key={d.id} className="flex cursor-pointer items-center gap-1.5 py-0.5">
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => onToggleDoc(d.id)}
                  />
                  <span className="truncate">{d.original_filename}</span>
                </label>
              );
            })
          )}
        </div>
      ) : null}

      <div className="flex flex-wrap items-center gap-1.5">
        <Select
          aria-label="Copilot context scope"
          value={scopeMode}
          onChange={(e) => onScopeChange(e.target.value as CopilotScopeMode)}
          className="h-7 w-auto min-w-[125px] px-2 text-[11px]"
        >
          <option value="current_page">Current Page</option>
          <option value="current_selection">Current Selection</option>
          <option value="current_tender">Entire Tender</option>
          <option value="selected_documents">Selected Documents</option>
          <option value="workspace_tenders">All Workspace Tenders</option>
        </Select>
        <CopilotModelSelector
          preferredProvider={preferredProvider}
          preferredModel={preferredModel}
          onChange={onModelChange}
        />
        {tenderId ? (
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="ml-auto h-7 w-7"
            onClick={() => setDocsOpen((p) => !p)}
            aria-label="Attach existing tender documents"
            title={`Select tender documents (${attachedDocumentIds.length} active)`}
          >
            <Paperclip className="h-3.5 w-3.5" />
          </Button>
        ) : null}
      </div>

      <div className="relative flex items-end gap-1.5">
        <Textarea
          aria-label="Ask AXIOM Copilot"
          placeholder="Ask about pump quantities, physics proofs, corrigenda, Zero-Loss gaps..."
          value={draftPrompt}
          onChange={(e) => onDraftChange(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              handleSubmit();
            }
          }}
          className="min-h-[44px] max-h-28 resize-none pr-10 text-xs"
        />
        {isSending ? (
          <Button
            type="button"
            variant="destructive"
            size="icon"
            onClick={onStop}
            aria-label="Stop Copilot generation"
            className="h-9 w-9 shrink-0"
          >
            <Square className="h-3.5 w-3.5" />
          </Button>
        ) : (
          <Button
            type="button"
            size="icon"
            disabled={!draftPrompt.trim()}
            onClick={handleSubmit}
            aria-label="Send message to Copilot"
            className="h-9 w-9 shrink-0"
          >
            <Send className="h-3.5 w-3.5" />
          </Button>
        )}
      </div>
    </div>
  );
}
