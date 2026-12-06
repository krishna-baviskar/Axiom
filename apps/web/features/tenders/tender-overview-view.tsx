"use client";

import Link from "next/link";
import {
  AlertTriangle,
  CalendarClock,
  Cpu,
  FileSearch,
  FlaskConical,
  History,
  MessageSquareMore,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert } from "@/components/ui/feedback";
import { PanelLoadingSkeleton } from "@/components/common/loading-states";
import { usePageContext } from "@/features/copilot/hooks/use-page-context";
import { useDocumentsQuery, useTenderOverviewQuery } from "@/hooks/use-axiom";

export function TenderOverviewView({ tenderId }: { tenderId: string }) {
  const overview = useTenderOverviewQuery(tenderId);
  const documents = useDocumentsQuery(tenderId);
  usePageContext({
    pageType: "tender_overview",
    interactionState: { tenderId },
  });

  if (overview.isLoading) return <PanelLoadingSkeleton rows={5} />;

  if (overview.isError) {
    return (
      <Alert variant="critical" title="Unable to Load Tender Overview">
        {overview.error instanceof Error ? overview.error.message : "Failed loading overview."}
      </Alert>
    );
  }

  const d = overview.data;
  if (!d) return null;

  const fragPct =
    d.document_coverage_ratio !== null && d.document_coverage_ratio !== undefined
      ? `${(d.document_coverage_ratio * 100).toFixed(1)}%`
      : "Not analyzed";
  const evPct =
    d.evidence_link_coverage_ratio !== null && d.evidence_link_coverage_ratio !== undefined
      ? `${(d.evidence_link_coverage_ratio * 100).toFixed(1)}%`
      : "Not analyzed";

  return (
    <div className="space-y-6">
      {/* Sales Engineer Priority KPI Row */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center justify-between">
              <span>New Requested Pumps</span>
              <Cpu className="h-4 w-4 text-[var(--axiom-accent-primary)]" />
            </CardDescription>
            <CardTitle className="tabular-nums-engineering text-2xl">
              {d.requested_pump_entities_count} tags
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-[var(--axiom-text-secondary)]">
            Effective Supply Qty: <strong>{d.total_requested_quantity}</strong> ({d.all_equipment_mentions_count} total equipment mentions)
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center justify-between">
              <span>Engineering Proofs</span>
              <FlaskConical className="h-4 w-4 text-[var(--axiom-status-warning)]" />
            </CardDescription>
            <CardTitle className="tabular-nums-engineering text-2xl">
              {d.engineering_contradictions_count} definite / {d.engineering_concerns_count} concerns
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-[var(--axiom-text-secondary)]">
            <Link href={`/tenders/${tenderId}/engineering`} className="underline">
              Inspect Z3 conflict cores &amp; curves
            </Link>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center justify-between">
              <span>Eligibility &amp; Deadlines</span>
              <ShieldCheck className="h-4 w-4 text-[var(--axiom-accent-secondary)]" />
            </CardDescription>
            <CardTitle className="text-lg capitalize">
              {d.eligibility_status.replaceAll("_", " ")}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-[var(--axiom-text-secondary)]">
            {d.commercial_conditions_count} commercial req(s) · {d.open_clarifications_count} open clarification(s)
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardDescription className="flex items-center justify-between">
              <span>Document Coverage</span>
              <Sparkles className="h-4 w-4 text-[var(--axiom-status-healthy)]" />
            </CardDescription>
            <CardTitle className="tabular-nums-engineering text-2xl">{fragPct}</CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-[var(--axiom-text-secondary)]">
            Evidence-linked: {evPct} · Amendments: {d.active_amendments_count} · Unresolved refs: {d.unresolved_references_count}
          </CardContent>
        </Card>
      </div>

      {/* Priority Sales Engineer Shortcuts + Critical Deadlines */}
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-sm">
              <CalendarClock className="h-4 w-4 text-[var(--axiom-accent-secondary)]" />
              Critical Deadlines &amp; Submissions
            </CardTitle>
            <CardDescription>Extracted time-bound bid, security, and delivery windows</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2">
            {(d.critical_deadlines ?? []).length === 0 ? (
              <p className="text-xs text-[var(--axiom-text-muted)]">
                No explicit deadline milestones extracted yet.
              </p>
            ) : (
              (d.critical_deadlines ?? []).slice(0, 8).map((ev, i) => (
                <div
                  key={i}
                  className="flex items-start justify-between gap-2 rounded border border-[var(--axiom-border-subtle)] px-3 py-2 text-xs"
                >
                  <div>
                    <div className="font-medium">{String(ev.label ?? ev.category ?? "Deadline")}</div>
                    <div className="text-[11px] text-[var(--axiom-text-secondary)]">
                      {String(ev.raw_window ?? ev.source_text ?? "")}
                    </div>
                  </div>
                  <Badge variant="warning">{String(ev.severity ?? "tracked")}</Badge>
                </div>
              ))
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-sm">
              <AlertTriangle className="h-4 w-4 text-[var(--axiom-status-warning)]" />
              Sales Engineer Triage &amp; Documents ({documents.data?.total ?? 0})
            </CardTitle>
            <CardDescription>Source files &amp; priority investigation modules</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="outline" asChild>
                <Link href={`/tenders/${tenderId}/pumps`}>
                  <Cpu className="h-3.5 w-3.5" />
                  Pump Explorer
                </Link>
              </Button>
              <Button size="sm" variant="outline" asChild>
                <Link href={`/tenders/${tenderId}/evidence`}>
                  <FileSearch className="h-3.5 w-3.5" />
                  Split Evidence Viewer
                </Link>
              </Button>
              <Button size="sm" variant="outline" asChild>
                <Link href={`/tenders/${tenderId}/zero-loss`}>
                  <Sparkles className="h-3.5 w-3.5" />
                  Zero-Loss Auditor
                </Link>
              </Button>
              <Button size="sm" variant="outline" asChild>
                <Link href={`/tenders/${tenderId}/revisions`}>
                  <History className="h-3.5 w-3.5" />
                  Amendments ({d.active_amendments_count})
                </Link>
              </Button>
              <Button size="sm" variant="outline" asChild>
                <Link href={`/tenders/${tenderId}/clarifications`}>
                  <MessageSquareMore className="h-3.5 w-3.5" />
                  Clarifications ({d.open_clarifications_count})
                </Link>
              </Button>
            </div>

            <div className="divide-y divide-[var(--axiom-border-subtle)] rounded-md border border-[var(--axiom-border-subtle)]">
              {(documents.data?.items ?? []).map((doc) => (
                <Link
                  key={doc.id}
                  href={`/tenders/${tenderId}/evidence?doc=${encodeURIComponent(doc.id)}`}
                  className="flex items-center justify-between px-3 py-2 text-xs hover:bg-[var(--axiom-bg-elevated)]"
                >
                  <span className="truncate font-medium">{doc.original_filename}</span>
                  <div className="flex items-center gap-2 shrink-0">
                    <span className="text-[10px] text-[var(--axiom-text-muted)]">
                      {doc.document_role} · rank {doc.authority_rank}
                    </span>
                    <Badge variant={doc.status === "failed" ? "critical" : "healthy"}>
                      {doc.status}
                    </Badge>
                  </div>
                </Link>
              ))}
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
