"use client";

import * as React from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Loader2,
  Play,
  RotateCcw,
  StopCircle,
  XCircle,
} from "lucide-react";
import type { ProcessingEventResponse, ProcessingJobResponse } from "@axiom/contracts";
import { useToast } from "@/components/providers/toast-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert } from "@/components/ui/feedback";
import { Select } from "@/components/ui/form-primitives";
import { PanelLoadingSkeleton } from "@/components/common/loading-states";
import { usePageContext } from "@/features/copilot/hooks/use-page-context";
import {
  useCancelJobMutation,
  useJobEventsQuery,
  useProcessingJobQuery,
  useProcessingJobsQuery,
  useRetryJobMutation,
  useStartAnalysisMutation,
} from "@/hooks/use-axiom";
import { axiomApi } from "@/lib/api-client";
import { cn } from "@/lib/utils";
import { useQueryClient } from "@tanstack/react-query";
import { queryKeys } from "@/hooks/use-axiom";

const AXIOM_STAGES = [
  { id: "ingestion", label: "Ingestion", detail: "Magic bytes, archive safety & SHA-256 dedup" },
  { id: "ocr_and_parsing", label: "OCR and Parsing", detail: "PyMuPDF/OpenPyXL/Image & adaptive OCR" },
  { id: "pump_discovery", label: "Pump Discovery", detail: "Lifecycle separation & alias clustering" },
  { id: "requirement_extraction", label: "Requirement Extraction", detail: "Rules-first + semantic escalation" },
  { id: "cross_document_resolution", label: "Cross-Document Resolution", detail: "Graph edges & cross-reference binding" },
  { id: "amendment_compilation", label: "Amendment Compilation", detail: "Authority hierarchy & delta history" },
  { id: "zero_loss_reconciliation", label: "Zero-Loss Reconciliation", detail: "Conservation ledger & double-entry checks" },
  { id: "residual_investigation", label: "Residual Investigation", detail: "Span coverage masks & orphan recovery" },
  { id: "engineering_validation", label: "Engineering Validation", detail: "Pint/Decimal physics & Z3 conflict cores" },
  { id: "output_compilation", label: "Output Compilation", detail: "DB persistence, FTS5 index & export readiness" },
] as const;

export function LiveProcessingView({ tenderId }: { tenderId: string }) {
  const searchParams = useSearchParams();
  const { pushToast } = useToast();
  const client = useQueryClient();

  const jobsList = useProcessingJobsQuery(tenderId);
  const queryJobId = searchParams.get("job");
  const [selectedJobId, setSelectedJobId] = React.useState<string | null>(queryJobId);

  React.useEffect(() => {
    if (queryJobId) {
      setSelectedJobId(queryJobId);
    } else if (!selectedJobId && jobsList.data?.items[0]) {
      setSelectedJobId(jobsList.data.items[0].id);
    }
  }, [jobsList.data?.items, queryJobId, selectedJobId]);

  const [sseEvents, setSseEvents] = React.useState<ProcessingEventResponse[]>([]);
  const [liveJobOverride, setLiveJobOverride] = React.useState<ProcessingJobResponse | null>(null);
  const [selectedProfile, setSelectedProfile] = React.useState<"fast" | "balanced" | "forensic">(
    "balanced"
  );

  const jobQuery = useProcessingJobQuery(
    tenderId,
    selectedJobId,
    liveJobOverride?.status === "running" ? 1500 : 2500
  );
  const eventsQuery = useJobEventsQuery(tenderId, selectedJobId, 2500);
  const cancelMutation = useCancelJobMutation(tenderId);
  const retryMutation = useRetryJobMutation(tenderId);
  const startMutation = useStartAnalysisMutation(tenderId);

  const activeJob =
    liveJobOverride && liveJobOverride.id === selectedJobId ? liveJobOverride : jobQuery.data;

  usePageContext({
    pageType: "processing",
    currentJobId: selectedJobId,
    interactionState: { selectedProfile, jobStatus: activeJob?.status ?? null },
  });

  // Real SSE EventSource listener for the active job
  React.useEffect(() => {
    if (!selectedJobId || typeof EventSource === "undefined") return;
    setSseEvents([]);
    setLiveJobOverride(null);

    const url = axiomApi.getJobEventsStreamUrl(tenderId, selectedJobId);
    const es = new EventSource(url, { withCredentials: true });

    const handleStageEvent = (ev: MessageEvent) => {
      try {
        const parsed = JSON.parse(ev.data) as ProcessingEventResponse;
        setSseEvents((prev) => (prev.some((p) => p.id === parsed.id) ? prev : [...prev, parsed]));
      } catch {
        // ignore non-JSON frame
      }
    };

    const handleJobStatus = (ev: MessageEvent) => {
      try {
        const parsed = JSON.parse(ev.data) as ProcessingJobResponse;
        setLiveJobOverride(parsed);
        void Promise.all([
          client.invalidateQueries({ queryKey: queryKeys.jobs(tenderId) }),
          client.invalidateQueries({ queryKey: queryKeys.tenderOverview(tenderId) }),
          client.invalidateQueries({ queryKey: queryKeys.pumps(tenderId) }),
          client.invalidateQueries({ queryKey: ["tenders"] }),
          client.invalidateQueries({ queryKey: ["dashboard"] }),
        ]);
        es.close();
      } catch {
        // ignore
      }
    };

    for (const evtName of [
      "job_queued",
      "ingestion_started",
      "document_ingested",
      "document_failed",
      "ingestion_completed",
      "stage_started",
      "stage_completed",
      "extraction_completed",
      "job_cancelled",
      "job_failed",
      "job_retried",
    ]) {
      es.addEventListener(evtName, handleStageEvent as EventListener);
    }
    es.addEventListener("job_status", handleJobStatus as EventListener);

    es.onerror = () => {
      es.close();
    };

    return () => {
      es.close();
    };
  }, [client, selectedJobId, tenderId]);

  const combinedEvents = React.useMemo(() => {
    const map = new Map<string, ProcessingEventResponse>();
    for (const ev of eventsQuery.data?.items ?? []) map.set(ev.id, ev);
    for (const ev of sseEvents) map.set(ev.id, ev);
    return Array.from(map.values()).sort(
      (a, b) => new Date(a.created_at).getTime() - new Date(b.created_at).getTime()
    );
  }, [eventsQuery.data?.items, sseEvents]);

  // Compute genuine elapsed seconds from backend timestamps (zero fake progress bars)
  const [nowMs, setNowMs] = React.useState(() => Date.now());
  const isRunning = activeJob?.status === "running" || activeJob?.status === "pending";

  React.useEffect(() => {
    if (!isRunning) return;
    const id = window.setInterval(() => setNowMs(Date.now()), 500);
    return () => window.clearInterval(id);
  }, [isRunning]);

  const elapsedSeconds = React.useMemo(() => {
    if (!activeJob) return 0;
    if (!isRunning && activeJob.duration_ms > 0) {
      return activeJob.duration_ms / 1000;
    }
    if (activeJob.started_at) {
      return Math.max(0, (nowMs - new Date(activeJob.started_at).getTime()) / 1000);
    }
    return 0;
  }, [activeJob, isRunning, nowMs]);

  const completedStages = new Set(
    combinedEvents
      .filter((e) => e.event_type === "stage_completed" || e.event_type === "extraction_completed")
      .map((e) => e.stage)
  );
  if (combinedEvents.some((e) => e.event_type === "ingestion_completed")) {
    completedStages.add("ingestion");
    completedStages.add("ocr_and_parsing");
  }
  if (activeJob?.status === "completed" || activeJob?.status === "completed_with_warnings") {
    for (const s of AXIOM_STAGES) completedStages.add(s.id);
  }

  const warningCount = combinedEvents.filter((e) => e.severity === "warning").length;
  const retryCount = combinedEvents.filter((e) => e.event_type === "job_retried").length;
  const progressKnown = activeJob ? activeJob.progress_pct > 0 : false;

  const handleLaunchRun = async () => {
    try {
      const created = await startMutation.mutateAsync({
        profile: selectedProfile,
        trigger_type: "profile_rerun",
        execution_mode: "run_async",
        external_data_authorized: false,
      });
      setSelectedJobId(created.id);
      pushToast({ variant: "healthy", title: "Background Run Started", description: `Profile: ${selectedProfile}` });
    } catch (err) {
      pushToast({
        variant: "critical",
        title: "Launch Failed",
        description: err instanceof Error ? err.message : "Could not launch job.",
      });
    }
  };

  if (jobsList.isLoading) return <PanelLoadingSkeleton rows={5} />;

  return (
    <div className="space-y-6">
      {/* Controls & Run Selector */}
      <Card>
        <CardHeader className="flex flex-wrap flex-row items-center justify-between gap-4">
          <div>
            <CardTitle className="flex items-center gap-2">
              <Activity className="h-4 w-4 text-[var(--axiom-accent-secondary)]" />
              Real-Time Analysis Pipeline
            </CardTitle>
            <CardDescription>
              Driven strictly by persisted backend job telemetry and SSE stage events.
            </CardDescription>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Select
              aria-label="Run profile"
              value={selectedProfile}
              onChange={(e) => setSelectedProfile(e.target.value as "fast" | "balanced" | "forensic")}
              className="w-32"
            >
              <option value="fast">Fast</option>
              <option value="balanced">Balanced</option>
              <option value="forensic">Forensic</option>
            </Select>
            <Button size="sm" disabled={startMutation.isPending} onClick={() => void handleLaunchRun()}>
              <Play className="h-3.5 w-3.5" />
              Run New Analysis
            </Button>
          </div>
        </CardHeader>

        <CardContent className="space-y-4">
          {jobsList.data && jobsList.data.items.length > 0 ? (
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <span className="text-xs text-[var(--axiom-text-muted)]">Inspect Job:</span>
                <Select
                  aria-label="Select processing job"
                  value={selectedJobId ?? ""}
                  onChange={(e) => setSelectedJobId(e.target.value)}
                  className="w-64"
                >
                  {jobsList.data.items.map((j) => (
                    <option key={j.id} value={j.id}>
                      {j.profile.toUpperCase()} · {j.status} · {new Date(j.created_at).toLocaleTimeString()}
                    </option>
                  ))}
                </Select>
              </div>

              {activeJob ? (
                <div className="flex flex-wrap items-center gap-2">
                  {isRunning ? (
                    <Button
                      size="sm"
                      variant="destructive"
                      disabled={cancelMutation.isPending}
                      onClick={() =>
                        void cancelMutation.mutateAsync({
                          jobId: activeJob.id,
                          reason: "Cancelled by Sales Engineer in Processing Monitor.",
                        })
                      }
                    >
                      <StopCircle className="h-3.5 w-3.5" />
                      Cancel Job
                    </Button>
                  ) : (
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={retryMutation.isPending}
                      onClick={async () => {
                        const retried = await retryMutation.mutateAsync({ jobId: activeJob.id });
                        setSelectedJobId(retried.id);
                      }}
                    >
                      <RotateCcw className="h-3.5 w-3.5" />
                      Retry / Re-run
                    </Button>
                  )}
                  <Button size="sm" variant="secondary" asChild>
                    <Link href={`/tenders/${tenderId}`}>View Overview</Link>
                  </Button>
                </div>
              ) : null}
            </div>
          ) : (
            <Alert variant="info" title="No Processing Runs Yet">
              Click <strong>Run New Analysis</strong> above to execute ingestion, Zero-Loss reconciliation, and engineering proofs.
            </Alert>
          )}

          {activeJob ? (
            <div className="space-y-3 rounded-lg border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-canvas)] p-4">
              <div className="flex flex-wrap items-center justify-between gap-4">
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <Badge
                    variant={
                      activeJob.status === "completed"
                        ? "healthy"
                        : activeJob.status === "failed"
                        ? "critical"
                        : activeJob.status === "cancelled"
                        ? "warning"
                        : "info"
                    }
                  >
                    {activeJob.status}
                  </Badge>
                  <span className="font-medium">Current Stage: {activeJob.current_stage}</span>
                </div>
                <div className="tabular-nums-engineering flex flex-wrap items-center gap-4 text-xs text-[var(--axiom-text-secondary)]">
                  <span className="inline-flex items-center gap-1">
                    <Clock className="h-3.5 w-3.5" />
                    {elapsedSeconds.toFixed(1)}s elapsed
                  </span>
                  <span>Warnings: {warningCount}</span>
                  <span>Retries: {retryCount}</span>
                  <span className="font-semibold text-[var(--axiom-text-primary)]">
                    {progressKnown ? `${Math.round(activeJob.progress_pct)}%` : isRunning ? "Indeterminate" : "0%"}
                  </span>
                </div>
              </div>

              <div className="h-2.5 w-full overflow-hidden rounded-full bg-[var(--axiom-bg-elevated)]">
                {progressKnown ? (
                  <div
                    className={cn(
                      "h-full transition-all duration-300",
                      activeJob.status === "failed"
                        ? "bg-[var(--axiom-status-critical)]"
                        : activeJob.status === "completed"
                        ? "bg-[var(--axiom-status-healthy)]"
                        : "bg-[var(--axiom-accent-primary)]"
                    )}
                    style={{ width: `${Math.min(100, Math.max(0, activeJob.progress_pct))}%` }}
                  />
                ) : isRunning ? (
                  <div className="h-full w-1/3 animate-pulse rounded-full bg-[var(--axiom-accent-secondary)]" />
                ) : null}
              </div>

              {activeJob.error_message ? (
                <Alert variant="critical" title={`Error (${activeJob.error_code || "failure"})`}>
                  {activeJob.error_message}
                </Alert>
              ) : null}
            </div>
          ) : null}
        </CardContent>
      </Card>

      {/* 10 Pipeline Stages Grid */}
      <div className="grid gap-3 md:grid-cols-2">
        {AXIOM_STAGES.map((stage, idx) => {
          const done = completedStages.has(stage.id);
          const current = isRunning && activeJob?.current_stage === stage.id;
          const failed = activeJob?.status === "failed" && activeJob.current_stage === stage.id;
          return (
            <div
              key={stage.id}
              className={cn(
                "flex items-start gap-3 rounded-lg border p-3.5 text-xs",
                done
                  ? "border-[var(--axiom-status-healthy)]/40 bg-[var(--axiom-bg-surface)]"
                  : current
                  ? "border-[var(--axiom-accent-secondary)] bg-[var(--axiom-accent-secondary-tint)]"
                  : failed
                  ? "border-[var(--axiom-status-critical)] bg-[var(--axiom-status-critical-tint)]"
                  : "border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-surface)] opacity-75"
              )}
            >
              <div className="mt-0.5 shrink-0">
                {done ? (
                  <CheckCircle2 className="h-4 w-4 text-[var(--axiom-status-healthy)]" />
                ) : failed ? (
                  <XCircle className="h-4 w-4 text-[var(--axiom-status-critical)]" />
                ) : current ? (
                  <Loader2 className="h-4 w-4 animate-spin text-[var(--axiom-accent-secondary)]" />
                ) : (
                  <span className="tabular-nums-engineering inline-flex h-4 w-4 items-center justify-center rounded-full border border-[var(--axiom-border-strong)] text-[10px]">
                    {idx + 1}
                  </span>
                )}
              </div>
              <div className="min-w-0 flex-1">
                <div className="font-semibold text-[var(--axiom-text-primary)]">{stage.label}</div>
                <div className="mt-0.5 text-[11px] text-[var(--axiom-text-secondary)]">
                  {stage.detail}
                </div>
              </div>
            </div>
          );
        })}
      </div>

      {/* Backend Event Stream Log */}
      <Card>
        <CardHeader>
          <CardTitle className="text-sm">Persisted Stage Events ({combinedEvents.length})</CardTitle>
        </CardHeader>
        <CardContent>
          {combinedEvents.length === 0 ? (
            <p className="text-xs text-[var(--axiom-text-muted)]">No events recorded yet.</p>
          ) : (
            <div className="max-h-72 space-y-1.5 overflow-y-auto pr-1 text-xs">
              {combinedEvents.map((ev) => (
                <div
                  key={ev.id}
                  className="flex flex-wrap items-start justify-between gap-2 rounded border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-canvas)] px-3 py-2"
                >
                  <div className="flex items-start gap-2 min-w-0 flex-1">
                    {ev.severity === "warning" ? (
                      <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--axiom-status-warning)]" />
                    ) : ev.severity === "error" ? (
                      <XCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--axiom-status-critical)]" />
                    ) : (
                      <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--axiom-accent-secondary)]" />
                    )}
                    <div className="min-w-0">
                      <span className="font-semibold text-[var(--axiom-text-primary)]">
                        [{ev.stage}]
                      </span>{" "}
                      <span className="text-[var(--axiom-text-secondary)]">{ev.message}</span>
                    </div>
                  </div>
                  <span className="tabular-nums-engineering shrink-0 text-[10px] text-[var(--axiom-text-muted)]">
                    {new Date(ev.created_at).toLocaleTimeString()}
                  </span>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
