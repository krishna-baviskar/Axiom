"use client";

import { Activity, AlertTriangle, CheckCircle2 } from "lucide-react";
import type { ProviderTestResult } from "@axiom/contracts";
import { Button } from "@/components/ui/button";

export function ConnectionTest({
  testing,
  lastResult,
  connectedVerified,
  lastLatencyMs,
  onTest,
}: {
  testing: boolean;
  lastResult?: ProviderTestResult | null;
  connectedVerified: boolean;
  lastLatencyMs?: number | null;
  onTest: () => void;
}) {
  const effectiveOk = lastResult
    ? lastResult.reachable && lastResult.authenticated
    : connectedVerified;
  const shownLatency = lastResult?.latency_ms ?? lastLatencyMs;

  return (
    <div className="space-y-2 rounded-md border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-canvas)] p-2.5 text-xs">
      <div className="flex items-center justify-between gap-2">
        <Button type="button" variant="secondary" size="sm" onClick={onTest} disabled={testing}>
          <Activity className={`h-3.5 w-3.5 ${testing ? "animate-pulse" : ""}`} />
          {testing ? "Probing Live Endpoint..." : "Test Connection"}
        </Button>
        <div className="flex items-center gap-1.5 text-[11px]">
          {effectiveOk ? (
            <span className="inline-flex items-center gap-1 font-medium text-[var(--axiom-status-healthy)]">
              <CheckCircle2 className="h-3.5 w-3.5" />
              Verified {shownLatency != null ? `(${shownLatency.toFixed(0)} ms)` : ""}
            </span>
          ) : (
            <span className="inline-flex items-center gap-1 text-[var(--axiom-text-muted)]">
              <AlertTriangle className="h-3.5 w-3.5" />
              Not verified by live probe
            </span>
          )}
        </div>
      </div>

      {lastResult ? (
        <p
          className={`text-[11px] leading-relaxed ${
            lastResult.reachable && lastResult.authenticated
              ? "text-[var(--axiom-status-healthy)]"
              : "text-[var(--axiom-status-critical)]"
          }`}
        >
          {lastResult.detail}
        </p>
      ) : null}
    </div>
  );
}
