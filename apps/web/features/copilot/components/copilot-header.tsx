"use client";

import { History, Maximize2, Minimize2, Plus, Sparkles, X } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { CopilotPanelMode } from "@/features/copilot/types/copilot";

export function CopilotHeader({
  modelLabel,
  panelMode,
  onNewChat,
  onToggleHistory,
  onToggleExpand,
  onMinimize,
  onClose,
}: {
  modelLabel: string;
  panelMode: CopilotPanelMode;
  onNewChat: () => void;
  onToggleHistory: () => void;
  onToggleExpand: () => void;
  onMinimize: () => void;
  onClose: () => void;
}) {
  return (
    <div className="flex shrink-0 items-center justify-between gap-2 border-b border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-surface)] px-3 py-2">
      <div className="flex min-w-0 items-center gap-2">
        <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-[var(--axiom-accent-primary-tint)] text-[var(--axiom-accent-primary)]">
          <Sparkles className="h-4 w-4" />
        </div>
        <div className="min-w-0">
          <div className="flex items-center gap-1.5">
            <span className="text-xs font-bold tracking-wide text-[var(--axiom-text-primary)]">
              AXIOM Copilot
            </span>
            <Badge variant="info" className="max-w-[120px] truncate text-[9px]">
              {modelLabel}
            </Badge>
          </div>
          <div className="text-[10px] text-[var(--axiom-text-muted)]">
            Context-Aware Tender Intelligence
          </div>
        </div>
      </div>

      <div className="flex items-center gap-0.5">
        <Button
          type="button"
          variant="ghost"
          size="icon"
          onClick={onNewChat}
          aria-label="New Copilot chat"
          title="New chat"
          className="h-7 w-7"
        >
          <Plus className="h-3.5 w-3.5" />
        </Button>
        <Button
          type="button"
          variant="ghost"
          size="icon"
          onClick={onToggleHistory}
          aria-label="Copilot conversation history"
          title="Conversation history"
          className="h-7 w-7"
        >
          <History className="h-3.5 w-3.5" />
        </Button>
        <Button
          type="button"
          variant="ghost"
          size="icon"
          onClick={onToggleExpand}
          aria-label={panelMode === "expanded" ? "Restore Copilot width" : "Expand Copilot panel"}
          title={panelMode === "expanded" ? "Restore width" : "Expand panel"}
          className="h-7 w-7"
        >
          {panelMode === "expanded" ? (
            <Minimize2 className="h-3.5 w-3.5" />
          ) : (
            <Maximize2 className="h-3.5 w-3.5" />
          )}
        </Button>
        <Button
          type="button"
          variant="ghost"
          size="icon"
          onClick={onMinimize}
          aria-label="Minimize Copilot panel"
          title="Minimize"
          className="h-7 w-7"
        >
          <Minimize2 className="h-3.5 w-3.5" />
        </Button>
        <Button
          type="button"
          variant="ghost"
          size="icon"
          onClick={onClose}
          aria-label="Close Copilot panel"
          title="Close"
          className="h-7 w-7"
        >
          <X className="h-3.5 w-3.5" />
        </Button>
      </div>
    </div>
  );
}
