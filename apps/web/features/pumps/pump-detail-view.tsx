"use client";

import * as React from "react";
import Link from "next/link";
import { ArrowLeft, ExternalLink, FileSearch, History, ShieldAlert, Sparkles } from "lucide-react";
import type { EvidenceReferenceResponse, RequirementResponse } from "@axiom/contracts";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { AccessibleDialog } from "@/components/ui/dialog";
import { Alert } from "@/components/ui/feedback";
import { PanelLoadingSkeleton } from "@/components/common/loading-states";
import { usePageContext } from "@/features/copilot/hooks/use-page-context";
import { useSelectionContext } from "@/features/copilot/hooks/use-selection-context";
import { usePumpDetailQuery } from "@/hooks/use-axiom";

const SECTION_ORDER = [
  { key: "general", title: "General Specification" },
  { key: "hydraulic", title: "Hydraulic Parameters" },
  { key: "fluid", title: "Fluid Characteristics" },
  { key: "mechanical", title: "Mechanical Requirements" },
  { key: "electrical", title: "Electrical Requirements" },
  { key: "installation", title: "Installation & Interface" },
  { key: "standards_and_testing", title: "Standards and Testing" },
  { key: "special", title: "Special & Custom Requirements" },
] as const;

export function PumpDetailView({
  tenderId,
  pumpId,
}: {
  tenderId: string;
  pumpId: string;
}) {
  const detail = usePumpDetailQuery(tenderId, pumpId);
  const [selectedReq, setSelectedReq] = React.useState<RequirementResponse | null>(null);
  const { askCopilotAbout } = useSelectionContext();
  usePageContext({
    pageType: "pump_detail",
    selectedPumpId: pumpId,
    selectedRequirementId: selectedReq?.id ?? null,
  });

  if (detail.isLoading) return <PanelLoadingSkeleton rows={6} />;

  if (detail.isError || !detail.data) {
    return (
      <Alert variant="critical" title="Pump Detail Unavailable">
        {detail.error instanceof Error ? detail.error.message : "Could not load pump details."}
      </Alert>
    );
  }

  const d = detail.data;
  const evList = d.evidence ?? [];
  const revList = d.revisions ?? [];
  const findingList = d.findings ?? [];
  const groupedReqs = d.grouped_requirements ?? {};

  const evByReq = new Map<string, EvidenceReferenceResponse[]>();
  for (const ev of evList) {
    const arr = evByReq.get(ev.requirement_id) ?? [];
    arr.push(ev);
    evByReq.set(ev.requirement_id, arr);
  }

  const selectedEvidence = selectedReq ? evByReq.get(selectedReq.id) ?? [] : [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <Link
            href={`/tenders/${tenderId}/pumps`}
            className="mb-1 inline-flex items-center gap-1 text-xs text-[var(--axiom-text-secondary)] hover:text-[var(--axiom-text-primary)]"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Pump Explorer
          </Link>
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-xl font-bold">{d.pump.primary_tag}</h2>
            <Badge variant="info">{d.pump.lifecycle_class}</Badge>
            <Badge variant={d.pump.completeness_status === "complete" ? "healthy" : "warning"}>
              {d.pump.completeness_status}
            </Badge>
          </div>
          <p className="mt-1 text-xs text-[var(--axiom-text-secondary)]">
            Service: {d.pump.service_name || "Unassigned"} · Type: {d.pump.pump_type || "Unspecified"} ·{" "}
            Supply Qty: {d.pump.quantity_requested ?? "Not stated"}{" "}
            {d.pump.quantity_raw ? `(${d.pump.quantity_raw})` : ""}
          </p>
        </div>
      </div>

      {/* Discipline-Grouped Requirements */}
      <div className="grid gap-4 lg:grid-cols-2">
        {SECTION_ORDER.map((section) => {
          const items = groupedReqs[section.key] ?? [];
          return (
            <Card key={section.key}>
              <CardHeader className="pb-2">
                <CardTitle className="text-sm">{section.title}</CardTitle>
                <CardDescription>
                  {items.length} parameter(s) · Click any field to open supporting evidence
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-2">
                {items.length === 0 ? (
                  <p className="text-xs text-[var(--axiom-text-muted)]">No requirements in this group.</p>
                ) : (
                  items.map((req) => (
                    <button
                      key={req.id}
                      type="button"
                      onClick={() => setSelectedReq(req)}
                      className="flex w-full items-start justify-between gap-3 rounded-md border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-canvas)] px-3 py-2 text-left text-xs transition-colors hover:border-[var(--axiom-accent-secondary)]"
                    >
                      <div className="min-w-0">
                        <div className="font-semibold text-[var(--axiom-text-primary)]">
                          {req.parameter_label}
                        </div>
                        <div className="mt-0.5 text-[11px] text-[var(--axiom-text-secondary)]">
                          Original: <strong>{req.original_value}</strong>{" "}
                          {req.original_unit ?? ""}
                          {req.normalized_value_decimal ? (
                            <span className="ml-2 text-[var(--axiom-accent-secondary)]">
                              → {req.normalized_value_decimal} {req.normalized_unit ?? ""}
                            </span>
                          ) : null}
                        </div>
                      </div>
                      <div className="flex shrink-0 items-center gap-1.5">
                        <Badge variant="default">Rev {req.current_revision_num}</Badge>
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            askCopilotAbout(
                              `Explain ${req.parameter_label} (${req.original_value} ${req.original_unit ?? ""}) for ${d.pump.primary_tag} and show its source evidence and revision history.`,
                              { selectedPumpId: pumpId, selectedRequirementId: req.id }
                            );
                          }}
                          className="inline-flex items-center gap-0.5 rounded border border-[var(--axiom-border-subtle)] px-1.5 py-0.5 text-[10px] text-[var(--axiom-accent-secondary)] hover:bg-[var(--axiom-bg-elevated)]"
                          aria-label={`Ask Copilot about ${req.parameter_label}`}
                        >
                          <Sparkles className="h-2.5 w-2.5" />
                          Ask
                        </button>
                        <FileSearch className="h-3.5 w-3.5 text-[var(--axiom-accent-secondary)]" />
                      </div>
                    </button>
                  ))
                )}
              </CardContent>
            </Card>
          );
        })}
      </div>

      {/* Evidence, Revisions & Validation Findings */}
      <div className="grid gap-4 lg:grid-cols-3">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-sm">
              <FileSearch className="h-4 w-4 text-[var(--axiom-accent-secondary)]" />
              Linked Evidence ({evList.length})
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 max-h-72 overflow-y-auto text-xs">
            {evList.length === 0 ? (
              <p className="text-[var(--axiom-text-muted)]">No evidence references linked.</p>
            ) : (
              evList.map((ev) => (
                <Link
                  key={ev.id}
                  href={`/tenders/${tenderId}/evidence?doc=${encodeURIComponent(ev.document_id)}&frag=${encodeURIComponent(ev.fragment_id)}&req=${encodeURIComponent(ev.requirement_id)}`}
                  className="block rounded border border-[var(--axiom-border-subtle)] p-2.5 hover:bg-[var(--axiom-bg-elevated)]"
                >
                  <div className="flex items-center justify-between text-[10px] text-[var(--axiom-text-muted)]">
                    <span>{ev.link_role}</span>
                    <span>Rank {ev.authority_rank}</span>
                  </div>
                  <p className="mt-1 line-clamp-3 text-[var(--axiom-text-secondary)]">
                    &ldquo;{ev.quoted_excerpt}&rdquo;
                  </p>
                </Link>
              ))
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-sm">
              <History className="h-4 w-4 text-[var(--axiom-accent-primary)]" />
              Revision History ({revList.length})
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 max-h-72 overflow-y-auto text-xs">
            {revList.length === 0 ? (
              <p className="text-[var(--axiom-text-muted)]">Baseline revisions only.</p>
            ) : (
              revList.map((rev) => (
                <div
                  key={rev.id}
                  className="rounded border border-[var(--axiom-border-subtle)] p-2.5"
                >
                  <div className="flex items-center justify-between">
                    <Badge variant={rev.revision_num > 1 ? "warning" : "default"}>
                      Rev #{rev.revision_num} ({rev.change_type})
                    </Badge>
                  </div>
                  <div className="mt-1 text-[11px]">
                    {rev.previous_value ? `${rev.previous_value} → ` : ""}
                    <strong>{rev.new_value}</strong>
                  </div>
                  <p className="mt-0.5 text-[10px] text-[var(--axiom-text-muted)]">
                    {rev.change_rationale}
                  </p>
                </div>
              ))
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-sm">
              <ShieldAlert className="h-4 w-4 text-[var(--axiom-status-warning)]" />
              Validation Findings ({findingList.length})
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 max-h-72 overflow-y-auto text-xs">
            {findingList.length === 0 ? (
              <p className="text-[var(--axiom-text-muted)]">No pump-specific findings flagged.</p>
            ) : (
              findingList.map((f) => (
                <div
                  key={f.id}
                  className="rounded border border-[var(--axiom-border-subtle)] p-2.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold">{f.title}</span>
                    <Badge
                      variant={
                        f.severity === "critical" || f.severity === "high"
                          ? "critical"
                          : "warning"
                      }
                    >
                      {f.severity}
                    </Badge>
                  </div>
                  <p className="mt-1 text-[11px] text-[var(--axiom-text-secondary)]">
                    {f.description}
                  </p>
                </div>
              ))
            )}
          </CardContent>
        </Card>
      </div>

      {/* Inline Source Evidence Modal when any parameter field is clicked */}
      <AccessibleDialog
        open={Boolean(selectedReq)}
        onClose={() => setSelectedReq(null)}
        title={selectedReq ? `Source Evidence — ${selectedReq.parameter_label}` : "Evidence"}
        description={
          selectedReq
            ? `Original wording: "${selectedReq.original_wording}"`
            : undefined
        }
      >
        {selectedReq ? (
          <div className="space-y-4 text-xs">
            <div className="grid gap-2 rounded-md border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-canvas)] p-3 sm:grid-cols-2">
              <div>
                <span className="text-[var(--axiom-text-muted)]">Original Value:</span>{" "}
                <strong>
                  {selectedReq.original_value} {selectedReq.original_unit ?? ""}
                </strong>
              </div>
              <div>
                <span className="text-[var(--axiom-text-muted)]">Normalized (Pint/Decimal):</span>{" "}
                <strong>
                  {selectedReq.normalized_value_decimal
                    ? `${selectedReq.normalized_value_decimal} ${selectedReq.normalized_unit ?? ""}`
                    : "Non-dimensional / Raw"}
                </strong>
              </div>
            </div>

            {selectedEvidence.length === 0 ? (
              <Alert variant="warning" title="No Direct Fragment Pointer Linked">
                This requirement currently has zero direct evidence references.
              </Alert>
            ) : (
              <div className="space-y-2">
                {selectedEvidence.map((ev) => (
                  <div
                    key={ev.id}
                    className="rounded-md border border-[var(--axiom-border-subtle)] p-3"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <Badge variant="info">{ev.link_role}</Badge>
                      <Button size="sm" variant="outline" asChild>
                        <Link
                          href={`/tenders/${tenderId}/evidence?doc=${encodeURIComponent(ev.document_id)}&frag=${encodeURIComponent(ev.fragment_id)}&req=${encodeURIComponent(ev.requirement_id)}`}
                        >
                          Open in Split Viewer
                          <ExternalLink className="h-3 w-3" />
                        </Link>
                      </Button>
                    </div>
                    <p className="mt-2 rounded bg-[var(--axiom-bg-canvas)] p-2 text-[var(--axiom-text-secondary)]">
                      &ldquo;{ev.quoted_excerpt}&rdquo;
                    </p>
                  </div>
                ))}
              </div>
            )}
          </div>
        ) : null}
      </AccessibleDialog>
    </div>
  );
}
