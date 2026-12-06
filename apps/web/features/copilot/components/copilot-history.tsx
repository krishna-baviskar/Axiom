"use client";

import * as React from "react";
import { Pencil, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/form-primitives";
import type { CopilotConversationSummaryResponse } from "@/features/copilot/types/copilot";

export function CopilotHistory({
  conversations,
  activeId,
  onSelect,
  onRename,
  onDelete,
  onClose,
}: {
  conversations: CopilotConversationSummaryResponse[];
  activeId: string | null;
  onSelect: (id: string) => void;
  onRename: (id: string, title: string) => void;
  onDelete: (id: string) => void;
  onClose: () => void;
}) {
  const [editingId, setEditingId] = React.useState<string | null>(null);
  const [draftTitle, setDraftTitle] = React.useState("");

  const saveRename = (id: string) => {
    if (draftTitle.trim()) {
      onRename(id, draftTitle.trim());
    }
    setEditingId(null);
  };

  return (
    <div className="min-h-0 flex-1 space-y-2 overflow-y-auto p-3">
      <div className="flex items-center justify-between">
        <span className="text-xs font-semibold">Saved Copilot Conversations</span>
        <Button type="button" variant="ghost" size="sm" onClick={onClose} className="h-6 text-[11px]">
          Back to Chat
        </Button>
      </div>
      {conversations.length === 0 ? (
        <p className="py-6 text-center text-xs text-[var(--axiom-text-muted)]">
          No saved conversations in this scope yet.
        </p>
      ) : (
        <div className="space-y-1.5">
          {conversations.map((c) => (
            <div
              key={c.id}
              className={`rounded-md border p-2 text-xs ${
                c.id === activeId
                  ? "border-[var(--axiom-accent-primary)] bg-[var(--axiom-accent-primary-tint)]"
                  : "border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-surface)]"
              }`}
            >
              {editingId === c.id ? (
                <div className="flex gap-1">
                  <Input
                    value={draftTitle}
                    onChange={(e) => setDraftTitle(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") saveRename(c.id);
                    }}
                    className="h-7 text-xs"
                  />
                  <Button type="button" size="sm" onClick={() => saveRename(c.id)} className="h-7">
                    Save
                  </Button>
                </div>
              ) : (
                <div className="flex items-center justify-between gap-2">
                  <button
                    type="button"
                    onClick={() => onSelect(c.id)}
                    className="min-w-0 flex-1 text-left"
                  >
                    <div className="truncate font-medium">{c.title}</div>
                    <div className="text-[10px] text-[var(--axiom-text-muted)]">
                      {c.scope_mode.replaceAll("_", " ")}
                      {c.revision_id ? ` · Rev #${c.revision_id}` : ""}
                    </div>
                  </button>
                  <div className="flex shrink-0 items-center gap-0.5">
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      className="h-6 w-6"
                      aria-label="Rename conversation"
                      onClick={() => {
                        setEditingId(c.id);
                        setDraftTitle(c.title);
                      }}
                    >
                      <Pencil className="h-3 w-3" />
                    </Button>
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      className="h-6 w-6 text-[var(--axiom-status-critical)]"
                      aria-label="Delete conversation"
                      onClick={() => onDelete(c.id)}
                    >
                      <Trash2 className="h-3 w-3" />
                    </Button>
                  </div>
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
