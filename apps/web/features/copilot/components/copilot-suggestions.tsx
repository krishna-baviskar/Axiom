"use client";

import { Sparkles } from "lucide-react";

export function CopilotSuggestions({
  suggestions,
  onSelect,
  disabled,
}: {
  suggestions: string[];
  onSelect: (question: string) => void;
  disabled?: boolean;
}) {
  if (!suggestions || suggestions.length === 0) return null;

  return (
    <div className="space-y-1.5">
      <div className="flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wider text-[var(--axiom-text-muted)]">
        <Sparkles className="h-3 w-3 text-[var(--axiom-accent-secondary)]" />
        <span>Suggested Context Questions</span>
      </div>
      <div className="flex flex-col gap-1.5">
        {suggestions.slice(0, 4).map((q) => (
          <button
            key={q}
            type="button"
            disabled={disabled}
            onClick={() => onSelect(q)}
            className="rounded-md border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-surface)] px-2.5 py-2 text-left text-xs text-[var(--axiom-text-primary)] transition-colors hover:border-[var(--axiom-accent-primary)] hover:bg-[var(--axiom-bg-elevated)] disabled:opacity-50"
          >
            {q}
          </button>
        ))}
      </div>
    </div>
  );
}
