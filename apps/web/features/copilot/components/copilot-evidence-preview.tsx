"use client";

import { Badge } from "@/components/ui/badge";
import type { CopilotCitation } from "@/features/copilot/types/copilot";

export function CopilotEvidencePreview({ citation }: { citation: CopilotCitation }) {
  return (
    <div className="rounded-md border border-[var(--axiom-border-strong)] bg-[var(--axiom-bg-surface)] p-2 text-[11px] shadow-sm">
      <div className="mb-1 flex flex-wrap items-center justify-between gap-1">
        <span className="font-semibold text-[var(--axiom-text-primary)]">
          {citation.original_filename}
        </span>
        <Badge variant="info" className="text-[9px]">
          {citation.fact_kind.replaceAll("_", " ")}
        </Badge>
      </div>
      {citation.excerpt ? (
        <p className="line-clamp-3 rounded bg-[var(--axiom-bg-canvas)] px-2 py-1 text-[10px] italic text-[var(--axiom-text-secondary)]">
          &ldquo;{citation.excerpt}&rdquo;
        </p>
      ) : null}
      {citation.equation ? (
        <p className="mt-1 font-mono text-[10px] text-[var(--axiom-accent-primary)]">
          Eq: {citation.equation}
        </p>
      ) : null}
    </div>
  );
}
