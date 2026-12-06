"use client";

import type { ProviderHealthState, ProviderSummaryResponse } from "@axiom/contracts";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

export function healthVariant(
  state: ProviderHealthState
): "healthy" | "warning" | "critical" | "info" | "default" {
  if (state === "healthy") return "healthy";
  if (state === "degraded" || state === "recovering" || state === "rate_limited") return "warning";
  if (state === "auth_failed" || state === "circuit_open" || state === "temporarily_unavailable") {
    return "critical";
  }
  return "default";
}

export function formatHealthLabel(state: ProviderHealthState): string {
  return state.replaceAll("_", " ").toUpperCase();
}

export function ProviderHealthBoard({
  providers,
}: {
  providers: ProviderSummaryResponse[];
}) {
  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="text-base">Provider Circuit Breakers &amp; Operational Health</CardTitle>
        <CardDescription>
          Real-time circuit states across all 6 gateway adapters (auto-suspends failing endpoints cleanly).
        </CardDescription>
      </CardHeader>
      <CardContent>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {providers.map((p) => (
            <div
              key={p.provider_id}
              className="flex flex-col justify-between gap-2 rounded-lg border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-surface)] p-3 text-xs"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold text-[var(--axiom-text-primary)]">{p.display_name}</span>
                <Badge variant={healthVariant(p.health_state)}>
                  {formatHealthLabel(p.health_state)}
                </Badge>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[var(--axiom-text-muted)]">
                <span>Failures: {p.consecutive_failures}</span>
                <span>
                  Latency: {p.last_latency_ms != null ? `${p.last_latency_ms.toFixed(0)} ms` : "—"}
                </span>
                {p.cooldown_seconds_remaining > 0 ? (
                  <span className="text-[var(--axiom-status-warning)]">
                    Cooldown: {p.cooldown_seconds_remaining.toFixed(0)}s
                  </span>
                ) : null}
              </div>
              {p.last_error_code ? (
                <div className="truncate font-mono text-[10px] text-[var(--axiom-status-critical)]">
                  Last error: {p.last_error_code}
                </div>
              ) : null}
            </div>
          ))}
        </div>
      </CardContent>
    </Card>
  );
}
