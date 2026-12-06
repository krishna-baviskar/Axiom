"use client";

import Link from "next/link";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Cpu,
  FileCheck2,
  FolderKanban,
  History,
  Plus,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert } from "@/components/ui/feedback";
import { PanelLoadingSkeleton } from "@/components/common/loading-states";
import { MetricBarChart } from "@/components/charts/axiom-charts";
import { usePageContext } from "@/features/copilot/hooks/use-page-context";
import { useDashboardSummaryQuery } from "@/hooks/use-axiom";
import { useWorkspaceStore } from "@/stores/workspace-store";

export function DashboardView() {
  const { activeWorkspaceId } = useWorkspaceStore();
  usePageContext({ pageType: "dashboard", visibleChartIds: ["aggregate_coverage_accounting"] });
  const dashboard = useDashboardSummaryQuery(activeWorkspaceId ?? undefined);

  if (dashboard.isLoading) {
    return <PanelLoadingSkeleton rows={6} />;
  }

  if (dashboard.isError) {
    return (
      <Alert variant="critical" title="Unable to Load Live Workspace Dashboard">
        <p className="mb-3">
          {dashboard.error instanceof Error ? dashboard.error.message : "Backend API unavailable."}
        </p>
        <Button size="sm" variant="secondary" onClick={() => void dashboard.refetch()}>
          Retry Dashboard Load
        </Button>
      </Alert>
    );
  }

  const data = dashboard.data;
  if (!data || data.tender_count === 0) {
    return (
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-bold tracking-tight">Sales Engineering Dashboard</h1>
            <p className="text-sm text-[var(--axiom-text-secondary)]">
              Live tender telemetry, unresolved obligations, amendment history, and coverage.
            </p>
          </div>
          <Button asChild>
            <Link href="/tenders/new">
              <Plus className="h-4 w-4" />
              Upload First Tender Pack
            </Link>
          </Button>
        </div>

        <Card className="border-dashed">
          <CardContent className="flex flex-col items-center justify-center py-14 text-center">
            <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-full bg-[var(--axiom-accent-primary-tint)] text-[var(--axiom-accent-primary)]">
              <FolderKanban className="h-6 w-6" />
            </div>
            <h2 className="text-lg font-semibold">No Tender Packs Uploaded Yet</h2>
            <p className="mt-2 max-w-md text-xs text-[var(--axiom-text-secondary)]">
              AXIOM displays strictly measured database counts—no sample statistics or mock KPIs.
              Upload PDF specifications, Excel schedules, drawings, or a tender ZIP archive to run
              Zero-Loss analysis.
            </p>
            <div className="mt-6 flex flex-wrap gap-3">
              <Button asChild>
                <Link href="/tenders/new">
                  <Plus className="h-4 w-4" />
                  Launch Upload Wizard
                </Link>
              </Button>
              <Button variant="outline" asChild>
                <Link href="/benchmarks">Run Synthetic Benchmark Harness</Link>
              </Button>
            </div>
          </CardContent>
        </Card>
      </div>
    );
  }

  const fragCovPct =
    data.mean_fragment_accounting_coverage !== null &&
    data.mean_fragment_accounting_coverage !== undefined
      ? `${(data.mean_fragment_accounting_coverage * 100).toFixed(1)}%`
      : "Pending";
  const evCovPct =
    data.mean_evidence_link_coverage !== null && data.mean_evidence_link_coverage !== undefined
      ? `${(data.mean_evidence_link_coverage * 100).toFixed(1)}%`
      : "Pending";

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Sales Engineering Dashboard</h1>
          <p className="text-sm text-[var(--axiom-text-secondary)]">
            Strictly live SQLite / HyperCore database metrics across active tenders and jobs.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" size="sm" asChild>
            <Link href="/tenders">Browse All Tenders</Link>
          </Button>
          <Button size="sm" asChild>
            <Link href="/tenders/new">
              <Plus className="h-4 w-4" />
              New Tender Upload
            </Link>
          </Button>
        </div>
      </div>

      {/* KPI Grid */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center justify-between">
              <span>Tender Packs</span>
              <FolderKanban className="h-4 w-4 text-[var(--axiom-accent-secondary)]" />
            </CardDescription>
            <CardTitle className="tabular-nums-engineering text-2xl">
              {data.tender_count}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-[var(--axiom-text-muted)]">
            {data.completed_analyses} completed analysis run(s)
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center justify-between">
              <span>Active Processing Jobs</span>
              <Activity className="h-4 w-4 text-[var(--axiom-accent-primary)]" />
            </CardDescription>
            <CardTitle className="tabular-nums-engineering text-2xl">
              {data.active_processing_jobs}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-[var(--axiom-text-muted)]">
            Real-time worker executions in queue/progress
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center justify-between">
              <span>Unresolved Critical Issues</span>
              <AlertTriangle className="h-4 w-4 text-[var(--axiom-status-warning)]" />
            </CardDescription>
            <CardTitle className="tabular-nums-engineering text-2xl">
              {data.unresolved_critical_conditions}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-[var(--axiom-text-muted)]">
            Open critical/high engineering &amp; commercial findings
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center justify-between">
              <span>New Pumps Requested</span>
              <Cpu className="h-4 w-4 text-[var(--axiom-status-healthy)]" />
            </CardDescription>
            <CardTitle className="tabular-nums-engineering text-2xl">
              {data.requested_pumps_count} tags ({data.total_requested_pump_quantity} units)
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-[var(--axiom-text-muted)]">
            {data.technical_requirements_count} tech · {data.commercial_conditions_count} commercial reqs
          </CardContent>
        </Card>
      </div>

      {/* Coverage & Summary Bars */}
      <div className="grid gap-4 lg:grid-cols-2">
        <MetricBarChart
          title="Aggregate Coverage & Accounting"
          subtitle="Measured across completed Zero-Loss tender runs (never synthetic)"
          data={[
            ...(data.mean_fragment_accounting_coverage !== null &&
            data.mean_fragment_accounting_coverage !== undefined
              ? [
                  {
                    label: "Fragment Disposition Accounting",
                    value: data.mean_fragment_accounting_coverage * 100,
                    unit: "%",
                    color: "var(--axiom-status-healthy)",
                  },
                ]
              : []),
            ...(data.mean_evidence_link_coverage !== null &&
            data.mean_evidence_link_coverage !== undefined
              ? [
                  {
                    label: "Evidence-Linked Requirement Coverage",
                    value: data.mean_evidence_link_coverage * 100,
                    unit: "%",
                    color: "var(--axiom-accent-secondary)",
                  },
                ]
              : []),
            {
              label: "Technical Requirements Extracted",
              value: data.technical_requirements_count,
              unit: "items",
              color: "var(--axiom-chart-1)",
            },
            {
              label: "Commercial / Eligibility Conditions",
              value: data.commercial_conditions_count,
              unit: "items",
              color: "var(--axiom-chart-4)",
            },
          ]}
          emptyLabel={`Fragment coverage: ${fragCovPct}, Evidence coverage: ${evCovPct}`}
        />

        {/* Recent Tenders Quick Jump */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-sm">
              <FileCheck2 className="h-4 w-4 text-[var(--axiom-accent-secondary)]" />
              Recent Tender Packs
            </CardTitle>
            <CardDescription>Open Sales Engineer intelligence views</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2">
            {(data.recent_tenders ?? []).map((t) => (
              <Link
                key={t.id}
                href={`/tenders/${t.id}`}
                className="flex items-center justify-between rounded-md border border-[var(--axiom-border-subtle)] px-3 py-2 text-xs hover:bg-[var(--axiom-bg-elevated)]"
              >
                <div className="min-w-0">
                  <div className="truncate font-semibold">{t.title}</div>
                  <div className="text-[11px] text-[var(--axiom-text-muted)]">
                    {t.tender_reference || "No ref"} · {t.document_count} docs · {t.processing_profile}
                  </div>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <Badge
                    variant={
                      t.status === "extracted"
                        ? "healthy"
                        : t.status.includes("failed")
                        ? "critical"
                        : "info"
                    }
                  >
                    {t.status}
                  </Badge>
                  <ArrowRight className="h-3.5 w-3.5 text-[var(--axiom-text-muted)]" />
                </div>
              </Link>
            ))}
          </CardContent>
        </Card>
      </div>

      {/* Activity & Amendments */}
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-sm">
              <CheckCircle2 className="h-4 w-4 text-[var(--axiom-status-healthy)]" />
              Recent Processing Activity
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2">
            {(data.recent_activity ?? []).length === 0 ? (
              <p className="text-xs text-[var(--axiom-text-muted)]">No processing jobs executed yet.</p>
            ) : (
              (data.recent_activity ?? []).map((act) => (
                <Link
                  key={act.job_id}
                  href={`/tenders/${act.tender_pack_id}/processing`}
                  className="flex items-center justify-between rounded-md border border-[var(--axiom-border-subtle)] px-3 py-2 text-xs hover:bg-[var(--axiom-bg-elevated)]"
                >
                  <div className="min-w-0">
                    <div className="truncate font-medium">{act.tender_title}</div>
                    <div className="text-[10px] text-[var(--axiom-text-muted)]">
                      Stage: {act.current_stage} · {act.profile} · {act.duration_ms.toFixed(0)} ms
                    </div>
                  </div>
                  <Badge variant={act.status === "completed" ? "healthy" : act.status === "failed" ? "critical" : "info"}>
                    {act.status} ({Math.round(act.progress_pct)}%)
                  </Badge>
                </Link>
              ))
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-sm">
              <History className="h-4 w-4 text-[var(--axiom-accent-primary)]" />
              Recent Corrigendum &amp; Revision Deltas
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2">
            {(data.recent_amendments ?? []).length === 0 ? (
              <p className="text-xs text-[var(--axiom-text-muted)]">
                No post-baseline amendment deltas recorded yet.
              </p>
            ) : (
              (data.recent_amendments ?? []).map((rev) => (
                <Link
                  key={rev.revision_id}
                  href={`/tenders/${rev.tender_pack_id}/revisions`}
                  className="block rounded-md border border-[var(--axiom-border-subtle)] px-3 py-2 text-xs hover:bg-[var(--axiom-bg-elevated)]"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold">
                      {rev.tender_title} — {rev.parameter_label}
                    </span>
                    <Badge variant="warning">Rev #{rev.revision_num}</Badge>
                  </div>
                  <div className="mt-1 text-[11px] text-[var(--axiom-text-secondary)]">
                    {rev.previous_value ? `${rev.previous_value} → ` : ""}
                    <span className="font-medium text-[var(--axiom-text-primary)]">{rev.new_value}</span>
                    {" · "}
                    <span className="text-[var(--axiom-text-muted)]">{rev.supporting_document_name}</span>
                  </div>
                </Link>
              ))
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
