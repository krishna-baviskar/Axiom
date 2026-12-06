"use client";

import * as React from "react";
import { BarChart3, Play } from "lucide-react";
import { MetricBarChart } from "@/components/charts/axiom-charts";
import { useToast } from "@/components/providers/toast-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert } from "@/components/ui/feedback";
import { PanelLoadingSkeleton } from "@/components/common/loading-states";
import { usePageContext } from "@/features/copilot/hooks/use-page-context";
import { useBenchmarksQuery, useRunBenchmarksMutation } from "@/hooks/use-axiom";
import { useWorkspaceStore } from "@/stores/workspace-store";

export function BenchmarksView() {
  const { pushToast } = useToast();
  const { activeWorkspaceId } = useWorkspaceStore();
  const benchmarks = useBenchmarksQuery(activeWorkspaceId ?? undefined);
  const runBenchmarks = useRunBenchmarksMutation();
  usePageContext({
    pageType: "benchmarks",
    interactionState: { benchmarkRunsCount: benchmarks.data?.items?.length ?? 0 },
  });

  const handleRunAllProfiles = async () => {
    try {
      const results = await runBenchmarks.mutateAsync({
        workspace_id: activeWorkspaceId ?? null,
        fixture_name: "pump_pack_core_v1",
        profiles: ["fast", "balanced", "forensic"],
      });
      pushToast({
        variant: "healthy",
        title: "Synthetic Profile Benchmark Completed",
        description: `Measured ${results.length} execution profiles across synthetic pump fixture.`,
      });
    } catch (err) {
      pushToast({
        variant: "critical",
        title: "Benchmark Failed",
        description: err instanceof Error ? err.message : "Failed executing benchmark harness",
      });
    }
  };

  if (benchmarks.isLoading) return <PanelLoadingSkeleton rows={5} />;

  const items = benchmarks.data?.items ?? [];
  const latestByProfile = new Map<string, typeof items[number]>();
  for (const row of items) {
    if (!latestByProfile.has(row.profile)) latestByProfile.set(row.profile, row);
  }

  const durationChartData = Array.from(latestByProfile.values()).map((r) => ({
    label: `${r.profile.toUpperCase()} (${r.benchmark_name})`,
    value: r.duration_ms,
    unit: "ms",
    color:
      r.profile === "fast"
        ? "var(--axiom-status-healthy)"
        : r.profile === "balanced"
        ? "var(--axiom-accent-secondary)"
        : "var(--axiom-chart-4)",
  }));

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Comparative Benchmark Harness</h1>
          <p className="text-sm text-[var(--axiom-text-secondary)]">
            Measure genuine HyperCore runtime timings, memory usage, and Zero-Loss parity across profiles.
          </p>
        </div>
        <Button size="sm" disabled={runBenchmarks.isPending} onClick={() => void handleRunAllProfiles()}>
          <Play className="h-4 w-4" />
          {runBenchmarks.isPending ? "Running 3 Profiles…" : "Run Fast vs Balanced vs Forensic"}
        </Button>
      </div>

      <Alert variant="warning" title="Synthetic Isolated Fixture Notice">
        Benchmark runs execute against a dedicated synthetic multi-document pump mutation fixture isolated from production tenders. All displayed timings and counts are measured directly on this host.
      </Alert>

      <MetricBarChart
        title="Latest Measured Profile Wall-Clock Duration"
        subtitle="Directly measured in Python (HyperCoreExecutionEngine)"
        data={durationChartData}
        emptyLabel="Click 'Run Fast vs Balanced vs Forensic' above to record live comparative benchmark telemetry."
      />

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <BarChart3 className="h-4 w-4 text-[var(--axiom-accent-secondary)]" />
            Recorded Benchmark Runs ({items.length})
          </CardTitle>
          <CardDescription>Persisted in SQLite `benchmark_runs` table.</CardDescription>
        </CardHeader>
        <CardContent>
          {items.length === 0 ? (
            <p className="text-xs text-[var(--axiom-text-muted)]">No benchmark runs recorded yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-[var(--axiom-border-subtle)] text-[var(--axiom-text-muted)]">
                  <tr>
                    <th className="py-2 pr-3 font-semibold">Profile</th>
                    <th className="py-2 pr-3 font-semibold">Fixture</th>
                    <th className="py-2 pr-3 font-semibold">Duration</th>
                    <th className="py-2 pr-3 font-semibold">Pumps / Reqs</th>
                    <th className="py-2 pr-3 font-semibold">Accounting</th>
                    <th className="py-2 pr-3 font-semibold">Peak Memory</th>
                    <th className="py-2 font-semibold">Recorded</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--axiom-border-subtle)]">
                  {items.map((row) => {
                    const m = row.metrics_json as Record<string, unknown>;
                    return (
                      <tr key={row.id}>
                        <td className="py-2.5 pr-3">
                          <Badge variant="info">{row.profile}</Badge>
                        </td>
                        <td className="py-2.5 pr-3 font-medium">{row.benchmark_name}</td>
                        <td className="tabular-nums-engineering py-2.5 pr-3 font-semibold">
                          {row.duration_ms.toFixed(1)} ms
                        </td>
                        <td className="tabular-nums-engineering py-2.5 pr-3">
                          {Number(m.pumps_discovered ?? 0)} / {Number(m.technical_requirements_count ?? 0)}
                        </td>
                        <td className="tabular-nums-engineering py-2.5 pr-3">
                          {(Number(m.fragment_accounting_coverage ?? 0) * 100).toFixed(0)}%
                        </td>
                        <td className="tabular-nums-engineering py-2.5 pr-3">
                          {m.peak_traced_memory_bytes
                            ? `${(Number(m.peak_traced_memory_bytes) / (1024 * 1024)).toFixed(2)} MB`
                            : "—"}
                        </td>
                        <td className="tabular-nums-engineering py-2.5 text-[var(--axiom-text-muted)]">
                          {new Date(row.created_at).toLocaleString()}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
