"use client";

import * as React from "react";
import { Loader2 } from "lucide-react";
import { useReducedMotion } from "motion/react";
import { CopilotMessage } from "@/features/copilot/components/copilot-message";
import type { CopilotMessageResponse, CopilotUIAction } from "@/features/copilot/types/copilot";

export function CopilotMessageList({
  messages,
  isSending,
  liveText,
  liveOperations,
  panelVisible,
  onTriggerAction,
  onRegenerate,
  onSelectFollowup,
}: {
  messages: CopilotMessageResponse[];
  isSending: boolean;
  liveText: string;
  liveOperations: string[];
  panelVisible: boolean;
  onTriggerAction: (act: CopilotUIAction) => void;
  onRegenerate: (assistantIndex: number) => void;
  onSelectFollowup: (q: string) => void;
}) {
  const bottomRef = React.useRef<HTMLDivElement | null>(null);
  const reduced = useReducedMotion();

  React.useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: reduced ? "auto" : "smooth" });
  }, [messages.length, liveText, isSending, reduced]);

  return (
    <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-3" aria-live="polite">
      {messages.map((m, idx) => (
        <CopilotMessage
          key={m.id}
          message={m}
          onTriggerAction={onTriggerAction}
          onRegenerate={m.role === "assistant" ? () => onRegenerate(idx) : undefined}
          onSelectFollowup={onSelectFollowup}
        />
      ))}

      {isSending ? (
        <div className="space-y-1.5 rounded-lg border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-surface)] p-3 text-xs">
          <div className="flex items-center gap-2 text-[var(--axiom-accent-secondary)]">
            <Loader2
              className={`h-3.5 w-3.5 ${!reduced && panelVisible ? "animate-spin" : ""}`}
            />
            <span className="font-medium">
              {liveOperations[liveOperations.length - 1] ?? "Executing verified AXIOM checks..."}
            </span>
          </div>
          {liveText ? (
            <p className="whitespace-pre-wrap text-[11px] text-[var(--axiom-text-secondary)]">
              {liveText}
            </p>
          ) : null}
        </div>
      ) : null}
      <div ref={bottomRef} />
    </div>
  );
}
