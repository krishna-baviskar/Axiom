"use client";

import * as React from "react";
import Link from "next/link";
import { motion } from "motion/react";
import { RefreshCw, Search, ShieldCheck, Trash2, Zap } from "lucide-react";
import { MetricBarChart } from "@/components/charts/axiom-charts";
import { useToast } from "@/components/providers/toast-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert } from "@/components/ui/feedback";
import { Input } from "@/components/ui/form-primitives";
import { PanelLoadingSkeleton } from "@/components/common/loading-states";
import { usePageContext } from "@/features/copilot/hooks/use-page-context";
import {
  useHyperCoreMetricsQuery,
  useHyperCoreSearchQuery,
  useInvalidateHyperCoreCacheMutation,
  useRunHyperCoreIncrementalMutation,
} from "@/hooks/use-axiom";

export function HyperCoreMonitorView({ tenderId }: { tenderId: string }) {
  const { pushToast } = useToast();
  const metrics = useHyperCoreMetricsQuery(tenderId);
  const incremental = useRunHyperCoreIncrementalMutation(tenderId);
  const invalidate = useInvalidateHyperCoreCacheMutation(tenderId);

  const [ftsInput, setFtsInput] = React.useState("");
  const [ftsQuery, setFtsQuery] = React.useState("");
  const ftsResults = useHyperCoreSearchQuery(tenderId, ftsQuery);
  usePageContext({
    pageType: "performance",
    activeFilters: { ftsQuery },
  });

  if (metrics.isLoading) return <PanelLoadingSkeleton rows={6} />;

  if (metrics.isError || !metrics.data) {
    return (
      <Alert variant="critical" title="HyperCore Metrics Unavailable">
        {metrics.error instanceof Error ? metrics.error.message : "Failed loading metrics."}
      </Alert>
    );
  }

  const m = metrics.data;
  const run = m.latest_run_metrics as Record<string, unknown>;
  const stageDurations = (run.stage_durations_ms ?? {}) as Record<string, number>;
  const stageChartData = Object.entries(stageDurations).map(([stage, ms]) => ({
    label: stage.replaceAll("_", " "),
    value: Number(ms) || 0,
    unit: "ms",
    color: "var(--axiom-chart-1)",
  }));

  const cacheStats = m.cache_stats as Record<string, unknown>;
  const resStats = m.resource_stats as Record<string, unknown>;
  const providerAvailability = (run.provider_availability ?? {}) as Record<string, string>;
  const activeProvider = (run.active_provider as string | null) ?? null;
  const activeModel = (run.active_model as string | null) ?? null;
  const currentAiTask = String(run.current_ai_task ?? "idle");
  const aiRequests = Number(run.ai_provider_requests ?? run.ai_request_count ?? 0);
  const aiAvgLatMs = Number(run.ai_avg_latency_ms ?? 0);
  const aiEstCost = run.ai_estimated_cost_usd != null ? Number(run.ai_estimated_cost_usd) : null;
  const aiActCost = run.ai_actual_cost_usd != null ? Number(run.ai_actual_cost_usd) : null;
  const aiCacheRate = run.ai_cache_hit_rate != null ? Number(run.ai_cache_hit_rate) : null;
  const aiFallbacks = Number(run.ai_fallback_events ?? 0);
  const aiRetries = Number(run.ai_retry_events ?? 0);
  const aiRateLimits = Number(run.ai_rate_limit_events ?? 0);
  const aiStructFails = Number(run.ai_structured_failures ?? 0);
  const dagTasks = (m.dag_summary?.tasks ?? {}) as Record<string, Record<string, unknown>>;
  const queuedOrFailed = Object.values(dagTasks).filter(
    (t) => t.processing_state !== "completed"
  ).length;

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Active HyperCore Profile</CardDescription>
            <CardTitle className="text-xl uppercase">{m.profile_name}</CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-[var(--axiom-text-muted)]">
            Runtime Workers: {String(resStats.max_workers ?? "—")}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Measured AI Calls &amp; Tokens</CardDescription>
            <CardTitle className="tabular-nums-engineering text-2xl">
              {Number(run.ai_calls ?? 0)} calls · {Number(run.ai_tokens_used ?? 0)} tok
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-[var(--axiom-text-muted)]">
            OCR ops executed: {Number(run.ocr_pages_executed ?? 0)} (skipped native:{" "}
            {Number(run.ocr_pages_skipped_native ?? 0)})
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Cache Hits / Stored Entries</CardDescription>
            <CardTitle className="tabular-nums-engineering text-2xl">
              {Number(run.cache_hits ?? 0)} hits / {Number(run.cache_misses ?? 0)} miss
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-[var(--axiom-text-muted)]">
            Tenant cache files: {Number(cacheStats.total_entries ?? 0)}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Memory &amp; Task Queue</CardDescription>
            <CardTitle className="tabular-nums-engineering text-2xl">
              {resStats.available_ram_mb != null ? `${Number(resStats.available_ram_mb).toFixed(0)} MB free` : "N/A"}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-[var(--axiom-text-muted)]">
            Unresolved DAG nodes: {queuedOrFailed} · Total DAG: {Object.keys(dagTasks).length}
          </CardContent>
        </Card>
      </div>

      {/* Live AI Gateway Telemetry Panel (100% real measured runtime telemetry, zero synthetic activity) */}
      <Card>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 pb-3">
          <div>
            <CardTitle className="flex items-center gap-2 text-base">
              <ShieldCheck className="h-4 w-4 text-[var(--axiom-accent-primary)]" />
              Live AI Gateway Monitor
            </CardTitle>
            <CardDescription>
              Actual provider execution, latency, tokens, cost attribution, cache efficiency, and circuit availability for this tender.
            </CardDescription>
          </div>
          <Link
            href="/hypercore/ai-usage"
            className="text-xs font-medium text-[var(--axiom-accent-secondary)] hover:underline"
          >
            Open Workspace AI Usage &amp; Traces →
          </Link>
        </CardHeader>
        <CardContent className="space-y-4 text-xs">
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <motion.div
              key={`${activeProvider ?? "none"}-${currentAiTask}`}
              initial={{ opacity: 0.7, y: 2 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.2 }}
              className="rounded-lg border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-elevated)] p-3"
            >
              <div className="text-[11px] text-[var(--axiom-text-muted)]">Active Provider &amp; Model</div>
              <div className="mt-1 font-mono font-semibold text-[var(--axiom-text-primary)]">
                {activeProvider ? `${activeProvider}:${activeModel ?? "default"}` : "rules_only (idle)"}
              </div>
              <div className="mt-0.5 text-[11px] text-[var(--axiom-text-secondary)]">
                Current task: <span className="font-mono">{currentAiTask}</span>
              </div>
            </motion.div>

            <div className="rounded-lg border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-elevated)] p-3">
              <div className="text-[11px] text-[var(--axiom-text-muted)]">Requests &amp; Response Latency</div>
              <div className="mt-1 tabular-nums-engineering text-base font-semibold">
                {aiRequests} req · {aiAvgLatMs.toFixed(1)} ms
              </div>
              <div className="mt-0.5 text-[11px] text-[var(--axiom-text-secondary)]">
                Cache hit rate: {aiCacheRate != null ? `${(aiCacheRate * 100).toFixed(1)}%` : "0.0%"}
              </div>
            </div>

            <div className="rounded-lg border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-elevated)] p-3">
              <div className="text-[11px] text-[var(--axiom-text-muted)]">Estimated vs Actual Cost</div>
              <div className="mt-1 tabular-nums-engineering text-base font-semibold">
                {aiActCost != null
                  ? `$${aiActCost.toFixed(4)} actual`
                  : aiEstCost != null
                  ? `~$${aiEstCost.toFixed(4)} est`
                  : "Unknown / $0 local"}
              </div>
              <div className="mt-0.5 text-[11px] text-[var(--axiom-text-secondary)]">
                Unknown pricing calls: {Number(run.ai_unknown_cost_calls ?? 0)}
              </div>
            </div>

            <div className="rounded-lg border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-elevated)] p-3">
              <div className="text-[11px] text-[var(--axiom-text-muted)]">Resilience &amp; Schema Counters</div>
              <div className="mt-1 tabular-nums-engineering text-sm font-semibold">
                Fallbacks: {aiFallbacks} · Retries: {aiRetries}
              </div>
              <div className="mt-0.5 text-[11px] text-[var(--axiom-text-secondary)]">
                Rate limits: {aiRateLimits} · Structured failures: {aiStructFails}
              </div>
            </div>
          </div>

          {Object.keys(providerAvailability).length > 0 ? (
            <div className="flex flex-wrap items-center gap-2 pt-1">
              <span className="text-[11px] font-semibold text-[var(--axiom-text-muted)]">Provider Availability:</span>
              {Object.entries(providerAvailability).map(([pid, st]) => (
                <Badge
                  key={pid}
                  variant={
                    st === "healthy" ? "healthy" : st === "degraded" || st === "rate_limited" || st === "recovering" ? "warning" : "critical"
                  }
                >
                  {pid}: {st}
                </Badge>
              ))}
            </div>
          ) : null}
        </CardContent>
      </Card>

      {/* Stage Duration Chart + Incremental Controls */}
      <div className="grid gap-6 lg:grid-cols-2">
        <MetricBarChart
          title="Observed Stage Execution Durations"
          subtitle="Measured via HyperCoreProfiler Telemetry (no estimated durations)"
          data={stageChartData}
          emptyLabel="Run tender extraction or incremental recompilation to measure stage timings."
        />

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-sm">
              <Zap className="h-4 w-4 text-[var(--axiom-accent-secondary)]" />
              Incremental Recompilation &amp; Cache Controls
            </CardTitle>
            <CardDescription>
              Recompute only invalidated clauses and inspect SHA-256 semantic fingerprint deltas.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4 text-xs">
            <div className="flex flex-wrap gap-2">
              <Button
                size="sm"
                disabled={incremental.isPending}
                onClick={async () => {
                  const res = await incremental.mutateAsync({
                    profile: (m.profile_name as "fast" | "balanced" | "forensic") || "balanced",
                    external_data_authorized: false,
                  });
                  pushToast({
                    variant: "healthy",
                    title: "Incremental Recompilation Complete",
                    description: `${res.changed_document_ids.length} changed, ${res.unchanged_document_ids.length} reused.`,
                  });
                }}
              >
                <RefreshCw className="h-3.5 w-3.5" />
                {incremental.isPending ? "Recompiling…" : "Run Incremental Recompile"}
              </Button>
              <Button
                size="sm"
                variant="outline"
                disabled={invalidate.isPending}
                onClick={async () => {
                  const res = await invalidate.mutateAsync({});
                  pushToast({
                    variant: "info",
                    title: "Tenant Cache Cleared",
                    description: `Removed ${res.removed_entries} cached entry file(s).`,
                  });
                }}
              >
                <Trash2 className="h-3.5 w-3.5" />
                Invalidate Workspace Cache
              </Button>
            </div>

            {incremental.data ? (
              <div className="space-y-2 rounded-md border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-canvas)] p-3">
                <div className="flex flex-wrap gap-2">
                  <Badge variant={incremental.data.global_invalidation ? "warning" : "healthy"}>
                    {incremental.data.global_invalidation ? "Global Authority Invalidation" : "Targeted Delta"}
                  </Badge>
                  <span>Affected Nodes: {incremental.data.affected_dependency_nodes}</span>
                </div>
                <div className="tabular-nums-engineering text-[11px] text-[var(--axiom-text-secondary)]">
                  Fingerprints +{incremental.data.added_fingerprints_count} / -
                  {incremental.data.removed_fingerprints_count} / unchanged{" "}
                  {incremental.data.unchanged_fingerprints_count}
                </div>
              </div>
            ) : null}

            {/* Live FTS5 Search Tool */}
            <form
              onSubmit={(e) => {
                e.preventDefault();
                setFtsQuery(ftsInput.trim());
              }}
              className="space-y-2 border-t border-[var(--axiom-border-subtle)] pt-3"
            >
              <div className="font-semibold">HyperCore SQLite FTS5 Index Query</div>
              <div className="flex gap-2">
                <Input
                  value={ftsInput}
                  onChange={(e) => setFtsInput(e.target.value)}
                  placeholder="Query FTS5 (e.g. NPSH, API 610, P-201)..."
                />
                <Button type="submit" size="sm" variant="secondary">
                  <Search className="h-3.5 w-3.5" />
                  Search
                </Button>
              </div>
              {ftsResults.data ? (
                <div className="max-h-40 space-y-1.5 overflow-y-auto pt-1">
                  {ftsResults.data.hits.map((h) => (
                    <div
                      key={`${h.item_kind}-${h.item_id}`}
                      className="rounded border border-[var(--axiom-border-subtle)] p-2"
                    >
                      <div className="flex justify-between font-semibold">
                        <span>{h.title_or_param}</span>
                        <span className="tabular-nums-engineering text-[10px] text-[var(--axiom-accent-secondary)]">
                          BM25 {h.bm25_score.toFixed(2)}
                        </span>
                      </div>
                      <div className="text-[11px] text-[var(--axiom-text-secondary)]">{h.snippet}</div>
                    </div>
                  ))}
                </div>
              ) : null}
            </form>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
