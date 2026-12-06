"use client";

import * as React from "react";
import { Bug, ChevronDown, ChevronRight, Loader2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { copilotApi } from "@/features/copilot/lib/chat-api";
import type { CopilotTurnDiagnostics } from "@/features/copilot/types/copilot";

export function CopilotDiagnosticsDrawer({
  messageId,
  workspaceId,
}: {
  messageId: string;
  workspaceId?: string | null;
}) {
  const [open, setOpen] = React.useState(false);
  const [loading, setLoading] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [data, setData] = React.useState<CopilotTurnDiagnostics | null>(null);

  const toggleOpen = async () => {
    const next = !open;
    setOpen(next);
    if (next && !data && !loading) {
      setLoading(true);
      setError(null);
      try {
        const res = await copilotApi.getMessageDiagnostics(messageId, workspaceId);
        setData(res.diagnostics);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed loading diagnostics.");
      } finally {
        setLoading(false);
      }
    }
  };

  return (
    <div className="mt-2 border-t border-[var(--axiom-border)]/70 pt-1.5">
      <button
        type="button"
        onClick={toggleOpen}
        aria-expanded={open}
        className="inline-flex items-center gap-1.5 rounded px-1.5 py-0.5 text-[11px] font-medium text-[var(--axiom-text-muted)] transition hover:bg-[var(--axiom-bg-surface)] hover:text-[var(--axiom-text-primary)]"
      >
        <Bug className="h-3 w-3" />
        <span>Diagnostics</span>
        {open ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}
        {data?.total_latency_ms ? (
          <span className="text-[10px] opacity-80">({data.total_latency_ms} ms)</span>
        ) : null}
      </button>

      {open ? (
        <div className="mt-2 space-y-2 rounded-lg border border-[var(--axiom-border)] bg-[var(--axiom-bg-surface)] p-2.5 text-[11px]">
          {loading ? (
            <div className="flex items-center gap-1.5 text-[var(--axiom-text-muted)]">
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
              Loading execution trace...
            </div>
          ) : error ? (
            <div className="text-red-500">{error}</div>
          ) : data ? (
            <>
              <div className="flex flex-wrap items-center gap-1.5">
                <Badge variant="default">
                  intent: {String(data.detected_intent?.primary_intent ?? data.detected_intent?.intent ?? "unknown")}
                </Badge>
                <Badge variant="default">
                  objective: {String(data.detected_intent?.user_objective ?? "n/a")}
                </Badge>
                <Badge variant="default">
                  complexity: {String(data.detected_intent?.complexity ?? "n/a")}
                </Badge>
                <Badge variant="default">
                  hits: {data.retrieval_hits_count ?? 0}
                </Badge>
                <Badge variant="default">
                  verification: {String(data.verification_outcome?.status ?? "n/a")}
                </Badge>
              </div>

              {data.subqueries && data.subqueries.length > 0 ? (
                <div>
                  <div className="font-semibold text-[var(--axiom-text-secondary)]">
                    Subqueries & Tools ({data.subqueries.length})
                  </div>
                  <ul className="mt-1 space-y-0.5 font-mono text-[10px] text-[var(--axiom-text-muted)]">
                    {data.subqueries.map((sq: Record<string, unknown>, idx: number) => (
                      <li key={idx}>
                        • {String(sq.tool_name)} — {String(sq.rationale ?? "").slice(0, 100)}
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}

              {data.sufficiency_checks && data.sufficiency_checks.length > 0 ? (
                <div>
                  <div className="font-semibold text-[var(--axiom-text-secondary)]">
                    Sufficiency Passes ({data.sufficiency_checks.length})
                  </div>
                  <ul className="mt-1 space-y-0.5 text-[10px] text-[var(--axiom-text-muted)]">
                    {data.sufficiency_checks.map((sc: Record<string, unknown>, idx: number) => (
                      <li key={idx}>
                        Pass #{String(sc.iteration)}: sufficient={String(sc.is_sufficient)}{" "}
                        {Array.isArray(sc.notes) ? sc.notes.join("; ") : ""}
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}

              {data.model_route && Object.keys(data.model_route).length > 0 ? (
                <div className="font-mono text-[10px] text-[var(--axiom-text-muted)]">
                  Route: {String(data.model_route.provider_id ?? "rules_only")}:
                  {String(data.model_route.model_id ?? "deterministic")} | tokens:{" "}
                  {String(data.model_route.input_tokens ?? 0)}/
                  {String(data.model_route.output_tokens ?? 0)} | latency:{" "}
                  {String(data.total_latency_ms ?? 0)} ms
                </div>
              ) : null}
            </>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
