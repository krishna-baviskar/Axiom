"use client";

import * as React from "react";
import Link from "next/link";
import { CheckCircle2, Eye, History, ShieldAlert, Sparkles } from "lucide-react";
import { usePageContext } from "@/features/copilot/hooks/use-page-context";
import { useSelectionContext } from "@/features/copilot/hooks/use-selection-context";
import type { ResidualMaskItemResponse } from "@axiom/contracts";
import { useToast } from "@/components/providers/toast-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { AccessibleDialog } from "@/components/ui/dialog";
import { Alert } from "@/components/ui/feedback";
import { Label, Select, Textarea } from "@/components/ui/form-primitives";
import { PanelLoadingSkeleton } from "@/components/common/loading-states";
import {
  useHumanReviewsQuery,
  useSubmitHumanReviewMutation,
  useZeroLossReportQuery,
  useZeroLossResidualsQuery,
} from "@/hooks/use-axiom";
import { cn } from "@/lib/utils";

type AuditorViewMode = "original" | "overlay" | "residual" | "side_by_side";

function OverlayHighlightedText({ item }: { item: ResidualMaskItemResponse }) {
  const raw = item.original_text;
  if (!raw) return null;

  const intervals: Array<{ start: number; end: number; kind: "covered" | "uncovered" }> = [];
  for (const cs of item.covered_spans ?? []) {
    const start = Number(cs.start ?? 0);
    const end = Number(cs.end ?? 0);
    if (end > start) intervals.push({ start, end, kind: "covered" });
  }
  for (const us of item.uncovered_spans ?? []) {
    const start = Number(us.start ?? 0);
    const end = Number(us.end ?? 0);
    if (end > start) intervals.push({ start, end, kind: "uncovered" });
  }
  intervals.sort((a, b) => a.start - b.start || a.end - b.end);

  if (intervals.length === 0) {
    return (
      <span
        className={cn(
          "rounded px-1",
          item.coverage_ratio >= 0.99
            ? "bg-[var(--axiom-status-healthy-tint)]"
            : "bg-[var(--axiom-status-warning-tint)]"
        )}
      >
        {raw}
      </span>
    );
  }

  const segments: React.ReactNode[] = [];
  let cursor = 0;
  intervals.forEach((seg, idx) => {
    const s = Math.max(cursor, seg.start);
    const e = Math.min(raw.length, seg.end);
    if (s > cursor) {
      segments.push(<span key={`gap-${idx}`}>{raw.slice(cursor, s)}</span>);
    }
    if (e > s) {
      segments.push(
        <mark
          key={`seg-${idx}`}
          className={cn(
            "rounded px-0.5 text-[var(--axiom-text-primary)]",
            seg.kind === "covered"
              ? "bg-[var(--axiom-status-healthy-tint)]"
              : "bg-[var(--axiom-status-warning-tint)] underline decoration-[var(--axiom-status-warning)]"
          )}
          title={seg.kind === "covered" ? "Accounted span" : "Uncovered residual span"}
        >
          {raw.slice(s, e)}
        </mark>
      );
      cursor = e;
    }
  });
  if (cursor < raw.length) {
    segments.push(<span key="tail">{raw.slice(cursor)}</span>);
  }
  return <span className="leading-relaxed whitespace-pre-wrap">{segments}</span>;
}

export function ZeroLossAuditorView({ tenderId }: { tenderId: string }) {
  const { pushToast } = useToast();
  const [onlyUncovered, setOnlyUncovered] = React.useState(false);
  const [viewMode, setViewMode] = React.useState<AuditorViewMode>("overlay");
  const { askCopilotAbout } = useSelectionContext();
  usePageContext({
    pageType: "zero_loss",
    activeFilters: { onlyUncovered, viewMode },
  });
  const [reviewingFrag, setReviewingFrag] = React.useState<ResidualMaskItemResponse | null>(null);
  const [reviewDecision, setReviewDecision] = React.useState<"approve" | "override" | "mark_unreadable" | "request_clarification">("override");
  const [reviewDisposition, setReviewDisposition] = React.useState("justified_exclusion");
  const [reviewRationale, setReviewRationale] = React.useState("");

  const report = useZeroLossReportQuery(tenderId);
  const residuals = useZeroLossResidualsQuery(tenderId, onlyUncovered);
  const reviews = useHumanReviewsQuery(tenderId);
  const submitReview = useSubmitHumanReviewMutation(tenderId);

  const handleSubmitReview = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!reviewingFrag || !reviewRationale.trim()) return;
    try {
      await submitReview.mutateAsync({
        target_type: "fragment",
        target_id: reviewingFrag.fragment_id,
        decision: reviewDecision,
        rationale: reviewRationale.trim(),
        override_payload: {
          new_disposition:
            reviewDecision === "mark_unreadable" ? "unreadable" : reviewDisposition,
          previous_disposition: reviewingFrag.disposition,
        },
      });
      pushToast({
        variant: "healthy",
        title: "Fragment Audit Recorded",
        description: "Disposition & immutable double-entry ledger audit preserved.",
      });
      setReviewingFrag(null);
      setReviewRationale("");
    } catch (err) {
      pushToast({
        variant: "critical",
        title: "Review Failed",
        description: err instanceof Error ? err.message : "Could not record decision",
      });
    }
  };

  if (report.isLoading || residuals.isLoading) {
    return <PanelLoadingSkeleton rows={6} />;
  }

  if (report.isError || !report.data) {
    return (
      <Alert variant="critical" title="Zero-Loss Report Unavailable">
        {report.error instanceof Error ? report.error.message : "Failed loading Zero-Loss metrics."}
      </Alert>
    );
  }

  const r = report.data;
  const cov = r.coverage;

  return (
    <div className="space-y-6">
      {/* 4 Separated Coverage Metrics */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>File Ingestion Coverage</CardDescription>
            <CardTitle className="tabular-nums-engineering text-2xl">
              {(cov.file_ingestion_coverage * 100).toFixed(1)}%
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-[var(--axiom-text-muted)]">
            {cov.succeeded_documents} / {cov.total_documents} document(s) succeeded
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Page &amp; Sheet Coverage</CardDescription>
            <CardTitle className="tabular-nums-engineering text-2xl">
              {(cov.page_and_sheet_coverage * 100).toFixed(1)}%
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-[var(--axiom-text-muted)]">
            {cov.unreadable_region_count} unreadable region(s) flagged
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Fragment Accounting</CardDescription>
            <CardTitle className="tabular-nums-engineering text-2xl text-[var(--axiom-status-healthy)]">
              {(cov.fragment_accounting_coverage * 100).toFixed(1)}%
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-[var(--axiom-text-muted)]">
            {cov.accounted_fragments} / {cov.total_fragments} fragments ({cov.unresolved_fragment_count} unresolved)
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Evidence-Linked Reqs</CardDescription>
            <CardTitle className="tabular-nums-engineering text-2xl text-[var(--axiom-accent-secondary)]">
              {(cov.evidence_linked_requirement_coverage * 100).toFixed(1)}%
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-[var(--axiom-text-muted)]">
            Residuals recovered: {cov.residual_obligations_recovered} · Unsupported rejected: {cov.unsupported_claims_rejected}
          </CardContent>
        </Card>
      </div>

      {/* Double-Entry + Reconstruction Telemetry */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4 text-xs">
        <div className="rounded-lg border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-surface)] p-3.5">
          <div className="text-[var(--axiom-text-muted)]">Double-Entry Source Entries</div>
          <div className="tabular-nums-engineering mt-1 text-lg font-bold">{r.ledger_source_count}</div>
        </div>
        <div className="rounded-lg border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-surface)] p-3.5">
          <div className="text-[var(--axiom-text-muted)]">Requirement Evidence Entries</div>
          <div className="tabular-nums-engineering mt-1 text-lg font-bold">{r.ledger_requirement_count}</div>
        </div>
        <div className="rounded-lg border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-surface)] p-3.5">
          <div className="text-[var(--axiom-text-muted)]">Reverse Reconstructions</div>
          <div className="tabular-nums-engineering mt-1 text-lg font-bold">
            {r.reconstructions_passed} / {r.reconstructions_total} passed
          </div>
        </div>
        <div className="rounded-lg border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-surface)] p-3.5">
          <div className="text-[var(--axiom-text-muted)]">Challenger &amp; Reconciliation Issues</div>
          <div className="tabular-nums-engineering mt-1 text-lg font-bold">
            {r.challenges_total} / {r.reconciliation_issues_total}
          </div>
        </div>
      </div>

      {cov.document_completion_blocked ? (
        <Alert variant="warning" title="Completion Gate Blocked by Unresolved Items">
          {cov.completion_block_reasons.join(" · ") || "Unresolved fragments or unreadable regions require explicit reviewer disposition."}
        </Alert>
      ) : (
        <Alert variant="healthy" title="Conservation of Requirements Verified">
          {cov.disclaimer}
        </Alert>
      )}

      {/* Span Accounting Document-View Toggle */}
      <Card>
        <CardHeader className="flex flex-wrap flex-row items-center justify-between gap-4">
          <div>
            <CardTitle className="flex items-center gap-2 text-base">
              <Sparkles className="h-4 w-4 text-[var(--axiom-accent-secondary)]" />
              Fragment Conservation &amp; Residual Span Auditor ({residuals.data?.total ?? 0})
            </CardTitle>
            <CardDescription>
              Masks derive strictly from backend uncovered character intervals and supporting requirements.
            </CardDescription>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {(
              [
                { id: "original", label: "Original View" },
                { id: "overlay", label: "Accounted Overlay" },
                { id: "residual", label: "Residual-Only View" },
                { id: "side_by_side", label: "Side-by-Side Comparison" },
              ] as const
            ).map((mode) => (
              <Button
                key={mode.id}
                size="sm"
                variant={viewMode === mode.id ? "default" : "outline"}
                onClick={() => setViewMode(mode.id)}
              >
                <Eye className="h-3.5 w-3.5" />
                {mode.label}
              </Button>
            ))}
            <Button
              size="sm"
              variant={onlyUncovered ? "secondary" : "outline"}
              onClick={() => setOnlyUncovered((u) => !u)}
            >
              {onlyUncovered ? "Showing Uncovered Only" : "Show Uncovered Only"}
            </Button>
          </div>
        </CardHeader>

        <CardContent className="space-y-4">
          {(residuals.data?.items ?? []).length === 0 ? (
            <Alert variant="info" title="No Matching Fragments">
              No fragments match the current Zero-Loss residual filter.
            </Alert>
          ) : (
            (residuals.data?.items ?? []).map((item) => (
              <div
                key={item.fragment_id}
                className="space-y-3 rounded-lg border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-canvas)] p-4 text-xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge
                      variant={
                        item.disposition === "unresolved"
                          ? "critical"
                          : item.coverage_ratio >= 0.99
                          ? "healthy"
                          : "warning"
                      }
                    >
                      {item.disposition}
                    </Badge>
                    <span className="tabular-nums-engineering font-semibold">
                      {(item.coverage_ratio * 100).toFixed(0)}% span accounted
                    </span>
                    <span className="text-[var(--axiom-text-muted)]">
                      {item.clause_ref || `Page ${item.page_number}`}
                      {item.sheet_name ? ` · Sheet ${item.sheet_name}` : ""}
                    </span>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <Button size="sm" variant="outline" asChild>
                      <Link
                        href={`/tenders/${tenderId}/evidence?doc=${encodeURIComponent(item.document_id)}&frag=${encodeURIComponent(item.fragment_id)}`}
                      >
                        Inspect Source
                      </Link>
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() =>
                        askCopilotAbout(
                          `Why is fragment ${item.fragment_id.slice(0, 8)} marked "${item.disposition}" and did anything get missed?`,
                          { selectedFragmentId: item.fragment_id, selectedDocumentId: item.document_id }
                        )
                      }
                    >
                      <Sparkles className="h-3.5 w-3.5" />
                      Ask Copilot
                    </Button>
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => {
                        setReviewingFrag(item);
                        setReviewDisposition("justified_exclusion");
                      }}
                    >
                      Review / Override
                    </Button>
                  </div>
                </div>

                {viewMode === "original" ? (
                  <p className="rounded bg-[var(--axiom-bg-surface)] p-3 leading-relaxed whitespace-pre-wrap">
                    {item.original_text}
                  </p>
                ) : viewMode === "overlay" ? (
                  <div className="rounded bg-[var(--axiom-bg-surface)] p-3">
                    <OverlayHighlightedText item={item} />
                  </div>
                ) : viewMode === "residual" ? (
                  <p className="rounded bg-[var(--axiom-bg-surface)] p-3 font-mono text-[11px] leading-relaxed text-[var(--axiom-status-warning)] whitespace-pre-wrap">
                    {item.masked_preview}
                  </p>
                ) : (
                  <div className="grid gap-3 md:grid-cols-2">
                    <div>
                      <div className="mb-1 text-[10px] font-semibold uppercase text-[var(--axiom-text-muted)]">
                        Original Source Text
                      </div>
                      <p className="rounded bg-[var(--axiom-bg-surface)] p-3 leading-relaxed whitespace-pre-wrap">
                        {item.original_text}
                      </p>
                    </div>
                    <div>
                      <div className="mb-1 text-[10px] font-semibold uppercase text-[var(--axiom-text-muted)]">
                        Accounted Overlay &amp; Uncovered Spans
                      </div>
                      <div className="rounded bg-[var(--axiom-bg-surface)] p-3">
                        <OverlayHighlightedText item={item} />
                      </div>
                    </div>
                  </div>
                )}

                {(item.supporting_requirements ?? []).length > 0 ? (
                  <div className="flex flex-wrap items-center gap-1.5 pt-1">
                    <span className="text-[10px] font-semibold uppercase text-[var(--axiom-text-muted)]">
                      Supporting Requirements:
                    </span>
                    {(item.supporting_requirements ?? []).map((sr) => (
                      <Link
                        key={sr.requirement_id}
                        href={`/tenders/${tenderId}/evidence?doc=${encodeURIComponent(item.document_id)}&frag=${encodeURIComponent(item.fragment_id)}&req=${encodeURIComponent(sr.requirement_id)}`}
                        className="inline-flex items-center gap-1 rounded border border-[var(--axiom-status-healthy)]/35 bg-[var(--axiom-status-healthy-tint)] px-2 py-0.5 text-[11px] hover:opacity-85"
                      >
                        <CheckCircle2 className="h-3 w-3 text-[var(--axiom-status-healthy)]" />
                        <span>
                          {sr.parameter_label}: {sr.original_value}
                        </span>
                      </Link>
                    ))}
                  </div>
                ) : null}
              </div>
            ))
          )}
        </CardContent>
      </Card>

      {/* Immutable Audit Decision History */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-sm">
            <History className="h-4 w-4 text-[var(--axiom-accent-primary)]" />
            Immutable Human Review Audit History ({reviews.data?.total ?? 0})
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-xs">
          {(reviews.data?.items ?? []).length === 0 ? (
            <p className="text-[var(--axiom-text-muted)]">No manual review overrides submitted yet.</p>
          ) : (
            (reviews.data?.items ?? []).map((rev) => (
              <div
                key={rev.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded border border-[var(--axiom-border-subtle)] px-3 py-2"
              >
                <div>
                  <span className="font-semibold">
                    [{rev.target_type}:{rev.target_id.slice(0, 8)}]
                  </span>{" "}
                  <span>{rev.rationale}</span>
                </div>
                <div className="flex items-center gap-2">
                  <Badge variant="info">{rev.decision}</Badge>
                  <span className="tabular-nums-engineering text-[10px] text-[var(--axiom-text-muted)]">
                    {new Date(rev.created_at).toLocaleString()}
                  </span>
                </div>
              </div>
            ))
          )}
        </CardContent>
      </Card>

      <AccessibleDialog
        open={Boolean(reviewingFrag)}
        onClose={() => setReviewingFrag(null)}
        title="Record Authorized Fragment Audit Decision"
        description="Preserves original fragment text immutably and appends a signed ledger & review entry."
      >
        <form onSubmit={handleSubmitReview} className="space-y-4 text-xs">
          <div className="space-y-1">
            <Label htmlFor="zl-decision">Review Decision</Label>
            <Select
              id="zl-decision"
              value={reviewDecision}
              onChange={(e) =>
                setReviewDecision(
                  e.target.value as "approve" | "override" | "mark_unreadable" | "request_clarification"
                )
              }
            >
              <option value="override">Override Fragment Disposition</option>
              <option value="approve">Approve Accounting / Supporting Evidence</option>
              <option value="mark_unreadable">Mark Region Unreadable</option>
              <option value="request_clarification">Flag for Pre-Bid Clarification</option>
            </Select>
          </div>
          {reviewDecision !== "mark_unreadable" ? (
            <div className="space-y-1">
              <Label htmlFor="zl-disp">Target Conservation Disposition</Label>
              <Select
                id="zl-disp"
                value={reviewDisposition}
                onChange={(e) => setReviewDisposition(e.target.value)}
              >
                <option value="justified_exclusion">Justified Exclusion (Informational / Out-of-Scope)</option>
                <option value="supporting_evidence">Supporting Evidence</option>
                <option value="technical_requirement">Technical Requirement</option>
                <option value="commercial_requirement">Commercial Requirement</option>
                <option value="duplicate">Duplicate</option>
                <option value="superseded">Superseded</option>
              </Select>
            </div>
          ) : null}
          <div className="space-y-1">
            <Label htmlFor="zl-rationale">Audit Rationale *</Label>
            <Textarea
              id="zl-rationale"
              required
              minLength={4}
              value={reviewRationale}
              onChange={(e) => setReviewRationale(e.target.value)}
              placeholder="Explain why this fragment classification is verified, excluded, or unreadable..."
            />
          </div>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="outline" onClick={() => setReviewingFrag(null)}>
              Cancel
            </Button>
            <Button type="submit" disabled={submitReview.isPending}>
              <ShieldAlert className="h-3.5 w-3.5" />
              Commit Audit Decision
            </Button>
          </div>
        </form>
      </AccessibleDialog>
    </div>
  );
}
