"use client";

import { Activity, Database } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert } from "@/components/ui/feedback";
import { PanelLoadingSkeleton } from "@/components/common/loading-states";
import { useAIExecutionTracesQuery, useAIProvidersQuery, useAIUsageQuery } from "@/hooks/use-axiom";
import { useWorkspaceStore } from "@/stores/workspace-store";
import { ProviderHealthBoard } from "@/features/ai-gateway/provider-health";
import { SettingsSubnav } from "@/features/ai-gateway/settings-subnav";

export function AIUsageDashboardView() {
  const { activeWorkspaceId, activeTenderId } = useWorkspaceStore();
  const wsId = activeWorkspaceId ?? undefined;

  const usageQuery = useAIUsageQuery(wsId);
  const tracesQuery = useAIExecutionTracesQuery({ workspaceId: wsId, page: 1 });
  const providersQuery = useAIProvidersQuery(wsId);

  if (usageQuery.isLoading || tracesQuery.isLoading) {
    return (
      <div className="space-y-4">
        <SettingsSubnav />
        <PanelLoadingSkeleton rows={6} />
      </div>
    );
  }

  if (usageQuery.isError || !usageQuery.data) {
    return (
      <div className="space-y-4">
        <SettingsSubnav />
        <Alert variant="critical" title="AI Usage Metrics Unavailable">
          {usageQuery.error instanceof Error ? usageQuery.error.message : "Failed loading telemetry."}
        </Alert>
      </div>
    );
  }

  const u = usageQuery.data;
  const traces = tracesQuery.data?.items ?? [];

  return (
    <div className="space-y-6">
      <SettingsSubnav />

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Total Gateway Requests</CardDescription>
            <CardTitle className="tabular-nums-engineering text-2xl">{u.total_requests}</CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-[var(--axiom-text-muted)]">
            Fallbacks: {u.fallback_count} · Retries: {u.retry_count} · Rate limits: {u.rate_limit_count}
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Token Consumption</CardDescription>
            <CardTitle className="tabular-nums-engineering text-2xl">
              {u.total_tokens.toLocaleString()}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-[var(--axiom-text-muted)]">
            In: {u.input_tokens.toLocaleString()} · Out: {u.output_tokens.toLocaleString()}
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Estimated vs Actual Cost</CardDescription>
            <CardTitle className="tabular-nums-engineering text-2xl">
              {u.actual_cost_usd != null
                ? `$${u.actual_cost_usd.toFixed(4)}`
                : u.estimated_cost_usd != null
                ? `~$${u.estimated_cost_usd.toFixed(4)}`
                : "Unknown"}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-[var(--axiom-text-muted)]">
            Est: {u.estimated_cost_usd != null ? `$${u.estimated_cost_usd.toFixed(4)}` : "—"} · Unknown calls: {u.unknown_cost_requests}
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Latency &amp; Cache Hit Rate</CardDescription>
            <CardTitle className="tabular-nums-engineering text-2xl">
              {u.avg_latency_ms.toFixed(0)} ms
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-[var(--axiom-text-muted)]">
            Cache hits: {u.cache_hits} ({u.cache_hit_rate != null ? `${(u.cache_hit_rate * 100).toFixed(1)}%` : "0%"}) · Schema fails: {u.invalid_structured_count}
          </CardContent>
        </Card>
      </div>

      {providersQuery.data?.providers ? (
        <ProviderHealthBoard providers={providersQuery.data.providers} />
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Database className="h-4 w-4 text-[var(--axiom-accent-secondary)]" />
            Usage Breakdown by Provider
          </CardTitle>
          <CardDescription>
            Measured tokens, cache efficiency, and latency across workspace AI providers ({activeTenderId ? `workspace includes tender ${activeTenderId.slice(0, 8)}` : "all tenders"}).
          </CardDescription>
        </CardHeader>
        <CardContent>
          {!(u.by_provider ?? []).length ? (
            <p className="py-3 text-xs text-[var(--axiom-text-muted)]">
              No AI gateway requests have executed in this workspace yet (deterministic rules bypass LLMs with zero cost).
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-[var(--axiom-border-subtle)] text-[var(--axiom-text-muted)]">
                  <tr>
                    <th className="py-2 pr-3 font-semibold">Provider</th>
                    <th className="py-2 pr-3 font-semibold">Requests</th>
                    <th className="py-2 pr-3 font-semibold">Success / Fail</th>
                    <th className="py-2 pr-3 font-semibold">Cache Hits</th>
                    <th className="py-2 pr-3 font-semibold">Tokens</th>
                    <th className="py-2 pr-3 font-semibold">Est. Cost</th>
                    <th className="py-2 pr-3 font-semibold">Actual Cost</th>
                    <th className="py-2 font-semibold">Avg Latency</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--axiom-border-subtle)]">
                  {(u.by_provider ?? []).map((row) => (
                    <tr key={row.provider_id}>
                      <td className="py-2 pr-3 font-mono font-semibold">{row.provider_id}</td>
                      <td className="tabular-nums-engineering py-2 pr-3">{row.requests}</td>
                      <td className="tabular-nums-engineering py-2 pr-3">
                        {row.successes} / {row.failures}
                      </td>
                      <td className="tabular-nums-engineering py-2 pr-3">{row.cache_hits}</td>
                      <td className="tabular-nums-engineering py-2 pr-3">{row.total_tokens.toLocaleString()}</td>
                      <td className="tabular-nums-engineering py-2 pr-3">
                        {row.estimated_cost_usd != null ? `$${row.estimated_cost_usd.toFixed(4)}` : "Unknown"}
                      </td>
                      <td className="tabular-nums-engineering py-2 pr-3">
                        {row.actual_cost_usd != null ? `$${row.actual_cost_usd.toFixed(4)}` : "—"}
                      </td>
                      <td className="tabular-nums-engineering py-2">{row.avg_latency_ms.toFixed(1)} ms</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Activity className="h-4 w-4 text-[var(--axiom-accent-primary)]" />
            Secret-Free Execution Traces
          </CardTitle>
          <CardDescription>
            Auditable log of task invocations, protocol dispatch, fallback transitions, and structured validation status (API keys and confidential prompts omitted).
          </CardDescription>
        </CardHeader>
        <CardContent>
          {traces.length === 0 ? (
            <p className="py-3 text-xs text-[var(--axiom-text-muted)]">No execution traces recorded yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-[var(--axiom-border-subtle)] text-[var(--axiom-text-muted)]">
                  <tr>
                    <th className="py-2 pr-3 font-semibold">Task</th>
                    <th className="py-2 pr-3 font-semibold">Provider / Model</th>
                    <th className="py-2 pr-3 font-semibold">Protocol</th>
                    <th className="py-2 pr-3 font-semibold">Status</th>
                    <th className="py-2 pr-3 font-semibold">Schema</th>
                    <th className="py-2 pr-3 font-semibold">Tokens</th>
                    <th className="py-2 pr-3 font-semibold">Latency</th>
                    <th className="py-2 font-semibold">Timestamp</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--axiom-border-subtle)]">
                  {traces.map((tr) => (
                    <tr key={tr.trace_id}>
                      <td className="py-2 pr-3 font-medium">{tr.task_type.replaceAll("_", " ")}</td>
                      <td className="py-2 pr-3 font-mono text-[11px]">
                        {tr.provider_id}:{tr.model_id}
                        {tr.fallback_from_provider ? (
                          <span className="ml-1 text-[10px] text-[var(--axiom-status-warning)]">
                            (from {tr.fallback_from_provider})
                          </span>
                        ) : null}
                      </td>
                      <td className="py-2 pr-3 font-mono text-[11px]">{tr.protocol}</td>
                      <td className="py-2 pr-3">
                        <Badge
                          variant={
                            tr.status === "succeeded"
                              ? "healthy"
                              : tr.status === "fallback" || tr.cache_hit
                              ? "info"
                              : "critical"
                          }
                        >
                          {tr.cache_hit ? "cache hit" : tr.status}
                        </Badge>
                      </td>
                      <td className="py-2 pr-3 font-mono text-[11px]">{tr.validation_status}</td>
                      <td className="tabular-nums-engineering py-2 pr-3">{tr.total_tokens ?? "—"}</td>
                      <td className="tabular-nums-engineering py-2 pr-3">{tr.latency_ms.toFixed(0)} ms</td>
                      <td className="py-2 text-[var(--axiom-text-muted)]">
                        {new Date(tr.created_at).toLocaleString()}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
