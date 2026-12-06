"use client";

import * as React from "react";
import { CheckCircle2, ChevronDown, ChevronRight, Wrench, XCircle } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import type { CopilotToolExecutionSummary } from "@/features/copilot/types/copilot";

export function CopilotToolStatus({ tools }: { tools: CopilotToolExecutionSummary[] }) {
  const [expanded, setExpanded] = React.useState(false);
  if (!tools || tools.length === 0) return null;

  return (
    <div className="rounded-md border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-canvas)] text-[11px]">
      <button
        type="button"
        onClick={() => setExpanded((p) => !p)}
        className="flex w-full items-center justify-between gap-2 px-2.5 py-1.5 text-left hover:bg-[var(--axiom-bg-elevated)]"
        aria-expanded={expanded}
      >
        <span className="inline-flex items-center gap-1.5 font-medium text-[var(--axiom-text-secondary)]">
          <Wrench className="h-3 w-3 text-[var(--axiom-accent-secondary)]" />
          <span>{tools.length} verified tool check(s)</span>
        </span>
        {expanded ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}
      </button>
      {expanded ? (
        <div className="space-y-1.5 border-t border-[var(--axiom-border-subtle)] px-2.5 py-2">
          {tools.map((t, idx) => (
            <div key={`${t.tool_name}-${idx}`} className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                <div className="flex items-center gap-1 font-medium text-[var(--axiom-text-primary)]">
                  {t.status === "completed" ? (
                    <CheckCircle2 className="h-3 w-3 shrink-0 text-[var(--axiom-status-healthy)]" />
                  ) : (
                    <XCircle className="h-3 w-3 shrink-0 text-[var(--axiom-status-critical)]" />
                  )}
                  <span className="truncate font-mono text-[10px]">{t.tool_name}</span>
                </div>
                <p className="text-[10px] text-[var(--axiom-text-muted)]">{t.summary}</p>
              </div>
              <Badge variant="default" className="shrink-0 tabular-nums-engineering text-[9px]">
                {t.latency_ms.toFixed(0)}ms
              </Badge>
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}
