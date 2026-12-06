"use client";

import { Bot } from "lucide-react";
import { CopilotSuggestions } from "@/features/copilot/components/copilot-suggestions";

export function CopilotEmptyState({
  pageLabel,
  tenderTitle,
  suggestions,
  onSelectSuggestion,
}: {
  pageLabel: string;
  tenderTitle?: string | null;
  suggestions: string[];
  onSelectSuggestion: (q: string) => void;
}) {
  return (
    <div className="flex flex-1 flex-col justify-center space-y-5 p-4">
      <div className="space-y-2 text-center">
        <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-full bg-[var(--axiom-accent-primary-tint)] text-[var(--axiom-accent-primary)]">
          <Bot className="h-5 w-5" />
        </div>
        <h3 className="text-sm font-semibold text-[var(--axiom-text-primary)]">
          AXIOM Copilot · {pageLabel}
        </h3>
        <p className="text-xs text-[var(--axiom-text-secondary)]">
          {tenderTitle
            ? `Inspecting "${tenderTitle}" directly through verified extraction, physics, compliance, and Zero-Loss engines.`
            : "Inspecting your authorized workspace KPIs, tenders, and AI Gateway telemetry."}
        </p>
      </div>
      <CopilotSuggestions suggestions={suggestions} onSelect={onSelectSuggestion} />
    </div>
  );
}
