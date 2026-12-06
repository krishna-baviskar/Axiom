"use client";

import * as React from "react";
import { CheckCircle2, Download, MessageSquareMore, ShieldCheck } from "lucide-react";
import { useToast } from "@/components/providers/toast-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert } from "@/components/ui/feedback";
import { Select, Textarea } from "@/components/ui/form-primitives";
import { PanelLoadingSkeleton } from "@/components/common/loading-states";
import { usePageContext } from "@/features/copilot/hooks/use-page-context";
import {
  useClarificationsQuery,
  usePumpsQuery,
  useResolveClarificationMutation,
} from "@/hooks/use-axiom";
import { axiomApi } from "@/lib/api-client";

export function ClarificationsView({ tenderId }: { tenderId: string }) {
  const { pushToast } = useToast();
  const clarifications = useClarificationsQuery(tenderId);
  const pumps = usePumpsQuery(tenderId);
  const resolveMutation = useResolveClarificationMutation(tenderId);

  const [statusFilter, setStatusFilter] = React.useState<"all" | "open" | "resolved">("all");
  const [categoryFilter, setCategoryFilter] = React.useState("all");
  const [pumpFilter, setPumpFilter] = React.useState("all");
  const [selectedIds, setSelectedIds] = React.useState<Record<string, boolean>>({});
  const [notesDraft, setNotesDraft] = React.useState<Record<string, string>>({});
  usePageContext({
    pageType: "clarifications",
    activeFilters: { statusFilter, categoryFilter, pumpFilter },
  });

  if (clarifications.isLoading) return <PanelLoadingSkeleton rows={5} />;

  if (clarifications.isError || !clarifications.data) {
    return (
      <Alert variant="critical" title="Clarifications Unavailable">
        {clarifications.error instanceof Error ? clarifications.error.message : "Failed loading questions."}
      </Alert>
    );
  }

  const allItems = clarifications.data.items;
  const categories = Array.from(new Set(allItems.map((i) => i.category)));
  const pumpMap = new Map((pumps.data?.items ?? []).map((p) => [p.id, p.primary_tag]));

  const filtered = allItems.filter((item) => {
    if (statusFilter !== "all" && item.status !== statusFilter) return false;
    if (categoryFilter !== "all" && item.category !== categoryFilter) return false;
    if (pumpFilter !== "all" && item.related_pump_id !== pumpFilter) return false;
    return true;
  });

  const checkedIds = filtered
    .filter((i) => selectedIds[i.clarification_id])
    .map((i) => i.clarification_id);

  const triggerDownload = (fmt: "csv" | "txt" | "json") => {
    const url = axiomApi.getClarificationsExportUrl(
      tenderId,
      fmt,
      checkedIds.length > 0 ? checkedIds : undefined
    );
    window.open(url, "_blank", "noopener,noreferrer");
  };

  return (
    <div className="space-y-6">
      <Alert variant="info" title="Manual Review & Local Download Only">
        AXIOM never transmits clarification queries automatically to external recipients or buyers. Select questions to mark reviewed, save engineering notes, or export locally.
      </Alert>

      <Card>
        <CardHeader className="flex flex-wrap flex-row items-center justify-between gap-4">
          <div>
            <CardTitle className="flex items-center gap-2 text-base">
              <MessageSquareMore className="h-4 w-4 text-[var(--axiom-accent-secondary)]" />
              Pre-Bid Clarifications ({clarifications.data.open_count} open ·{" "}
              {clarifications.data.resolved_count} resolved)
            </CardTitle>
            <CardDescription>Source-cited buyer clarifications generated from missing/conflicting terms.</CardDescription>
          </div>

          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="outline" onClick={() => triggerDownload("csv")}>
              <Download className="h-3.5 w-3.5" />
              Export {checkedIds.length > 0 ? `Selected (${checkedIds.length}) ` : "All "}CSV
            </Button>
            <Button size="sm" variant="outline" onClick={() => triggerDownload("txt")}>
              <Download className="h-3.5 w-3.5" />
              Export TXT
            </Button>
            <Button size="sm" variant="outline" onClick={() => triggerDownload("json")}>
              <Download className="h-3.5 w-3.5" />
              Export JSON
            </Button>
          </div>
        </CardHeader>

        <CardContent className="space-y-4">
          <div className="grid gap-2 sm:grid-cols-3">
            <Select
              aria-label="Filter status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as "all" | "open" | "resolved")}
            >
              <option value="all">All Statuses</option>
              <option value="open">Open Questions</option>
              <option value="resolved">Resolved / Reviewed</option>
            </Select>
            <Select
              aria-label="Filter issue category"
              value={categoryFilter}
              onChange={(e) => setCategoryFilter(e.target.value)}
            >
              <option value="all">All Issue Types</option>
              {categories.map((cat) => (
                <option key={cat} value={cat}>
                  {cat}
                </option>
              ))}
            </Select>
            <Select
              aria-label="Filter related pump"
              value={pumpFilter}
              onChange={(e) => setPumpFilter(e.target.value)}
            >
              <option value="all">All Pumps / Tender Scope</option>
              {(pumps.data?.items ?? []).map((p) => (
                <option key={p.id} value={p.id}>
                  {p.primary_tag}
                </option>
              ))}
            </Select>
          </div>

          {filtered.length === 0 ? (
            <Alert variant="healthy" title="No Matching Clarifications">
              No pre-bid questions match the active filters.
            </Alert>
          ) : (
            <div className="space-y-3">
              {filtered.map((item) => {
                const draft = notesDraft[item.clarification_id] ?? item.resolution_notes ?? "";
                const checked = Boolean(selectedIds[item.clarification_id]);
                const pumpTag = item.related_pump_id ? pumpMap.get(item.related_pump_id) : null;

                return (
                  <div
                    key={item.clarification_id}
                    className="space-y-3 rounded-lg border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-canvas)] p-4 text-xs"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <label className="flex items-start gap-2.5 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={(e) =>
                            setSelectedIds((prev) => ({
                              ...prev,
                              [item.clarification_id]: e.target.checked,
                            }))
                          }
                          className="mt-1 h-4 w-4 accent-[var(--axiom-accent-primary)]"
                        />
                        <div>
                          <div className="flex flex-wrap items-center gap-2">
                            <Badge
                              variant={
                                item.severity === "critical" || item.severity === "high"
                                  ? "critical"
                                  : "warning"
                              }
                            >
                              {item.severity}
                            </Badge>
                            <Badge variant={item.status === "resolved" ? "healthy" : "info"}>
                              {item.status}
                            </Badge>
                            {pumpTag ? <Badge variant="default">Pump: {pumpTag}</Badge> : null}
                            <span className="font-semibold text-[var(--axiom-text-primary)]">
                              {item.title}
                            </span>
                          </div>
                          <p className="mt-1.5 text-[var(--axiom-text-primary)]">{item.question_text}</p>
                          <p className="mt-1 text-[11px] text-[var(--axiom-text-secondary)]">
                            Source: {item.source_document_name} · Clause: {item.clause_ref} ·{" "}
                            {item.rationale}
                          </p>
                        </div>
                      </label>
                    </div>

                    <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
                      <div className="flex-1">
                        <Textarea
                          aria-label={`Resolution notes for ${item.title}`}
                          value={draft}
                          onChange={(e) =>
                            setNotesDraft((prev) => ({
                              ...prev,
                              [item.clarification_id]: e.target.value,
                            }))
                          }
                          placeholder="Enter Sales Engineer notes or buyer response summary..."
                          className="min-h-[60px]"
                        />
                      </div>
                      <Button
                        size="sm"
                        disabled={resolveMutation.isPending || draft.trim().length < 2}
                        onClick={async () => {
                          await resolveMutation.mutateAsync({
                            clarificationId: item.clarification_id,
                            payload: {
                              resolution_notes: draft.trim(),
                              resolved_by: "sales-engineer",
                            },
                          });
                          pushToast({
                            variant: "healthy",
                            title: "Clarification Saved & Resolved",
                            description: item.title,
                          });
                        }}
                      >
                        {item.status === "resolved" ? (
                          <CheckCircle2 className="h-3.5 w-3.5" />
                        ) : (
                          <ShieldCheck className="h-3.5 w-3.5" />
                        )}
                        {item.status === "resolved" ? "Update Notes" : "Mark Resolved"}
                      </Button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
