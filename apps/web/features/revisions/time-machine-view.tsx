"use client";

import * as React from "react";
import Link from "next/link";
import { ArrowRight, History, RefreshCw, UploadCloud } from "lucide-react";
import { useToast } from "@/components/providers/toast-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert } from "@/components/ui/feedback";
import { Select } from "@/components/ui/form-primitives";
import { PanelLoadingSkeleton } from "@/components/common/loading-states";
import { usePageContext } from "@/features/copilot/hooks/use-page-context";
import {
  useRunHyperCoreIncrementalMutation,
  useTimelineQuery,
  useUploadDocumentsBatchMutation,
} from "@/hooks/use-axiom";
import { cn } from "@/lib/utils";

export function TimeMachineView({ tenderId }: { tenderId: string }) {
  const { pushToast } = useToast();
  const [selectedCheckpoint, setSelectedCheckpoint] = React.useState<number | undefined>(undefined);
  const [amendmentFiles, setAmendmentFiles] = React.useState<File[]>([]);
  const [amendmentRole, setAmendmentRole] = React.useState("corrigendum");
  const timeline = useTimelineQuery(tenderId, selectedCheckpoint);
  const uploadMutation = useUploadDocumentsBatchMutation(tenderId);
  const incrementalMutation = useRunHyperCoreIncrementalMutation(tenderId);

  usePageContext({
    pageType: "revisions",
    revisionId: selectedCheckpoint ?? timeline.data?.selected_revision_num ?? null,
    interactionState: { selectedCheckpoint: selectedCheckpoint ?? null },
  });

  const handleUploadAndRecompile = async () => {
    if (amendmentFiles.length === 0) return;
    try {
      await uploadMutation.mutateAsync({ files: amendmentFiles, role: amendmentRole });
      const res = await incrementalMutation.mutateAsync({
        profile: "balanced",
        external_data_authorized: false,
      });
      await timeline.refetch();
      setAmendmentFiles([]);
      pushToast({
        variant: "healthy",
        title: "Amendment Compiled Incrementally",
        description: `Updated ${res.changed_document_ids.length} doc(s), reused ${res.unchanged_document_ids.length} unchanged doc(s).`,
      });
    } catch (err) {
      pushToast({
        variant: "critical",
        title: "Amendment Recompile Failed",
        description: err instanceof Error ? err.message : "Could not upload and recompile addendum.",
      });
    }
  };

  if (timeline.isLoading) return <PanelLoadingSkeleton rows={5} />;

  if (timeline.isError || !timeline.data) {
    return (
      <Alert variant="critical" title="Timeline Unavailable">
        {timeline.error instanceof Error ? timeline.error.message : "Failed loading revisions."}
      </Alert>
    );
  }

  const t = timeline.data;
  const activeCp = t.checkpoints.find((cp) => cp.checkpoint_index === t.selected_checkpoint_index);

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <UploadCloud className="h-4 w-4 text-[var(--axiom-accent-secondary)]" />
            Upload Amendment / Corrigendum &amp; Recompile Incrementally
          </CardTitle>
          <CardDescription>
            Add a new addendum or corrigendum after initial extraction. HyperCore re-ingests only changed documents, preserves unaffected requirements, and records revision history.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap items-center gap-3 text-xs">
          <input
            aria-label="Select amendment document files"
            type="file"
            multiple
            onChange={(e) => setAmendmentFiles(Array.from(e.target.files ?? []))}
            className="max-w-xs text-xs text-[var(--axiom-text-secondary)] file:mr-2 file:rounded file:border file:border-[var(--axiom-border-strong)] file:bg-[var(--axiom-bg-canvas)] file:px-2.5 file:py-1 file:text-xs file:font-medium"
          />
          <Select
            aria-label="Amendment role"
            value={amendmentRole}
            onChange={(e) => setAmendmentRole(e.target.value)}
            className="w-48"
          >
            <option value="corrigendum">Corrigendum</option>
            <option value="technical_addendum">Technical Addendum</option>
            <option value="commercial_addendum">Commercial Addendum</option>
          </Select>
          <Button
            size="sm"
            disabled={amendmentFiles.length === 0 || uploadMutation.isPending || incrementalMutation.isPending}
            onClick={() => void handleUploadAndRecompile()}
          >
            <RefreshCw className="h-3.5 w-3.5" />
            {uploadMutation.isPending || incrementalMutation.isPending
              ? "Uploading & Recompiling…"
              : "Upload Amendment & Recompile"}
          </Button>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <History className="h-4 w-4 text-[var(--axiom-accent-secondary)]" />
            Tender Time Machine — Authority Checkpoints
          </CardTitle>
          <CardDescription>
            Select any revision snapshot to inspect effective requirements, amendment source docs, and downstream dependency impact.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {t.checkpoints.length === 0 ? (
            <Alert variant="info" title="No Version Checkpoints Recorded">
              Run tender extraction to build authority-ordered requirement revision snapshots.
            </Alert>
          ) : (
            <div className="flex flex-wrap gap-2">
              {t.checkpoints.map((cp) => {
                const selected = cp.checkpoint_index === t.selected_checkpoint_index;
                return (
                  <button
                    key={cp.checkpoint_index}
                    type="button"
                    onClick={() => setSelectedCheckpoint(cp.checkpoint_index)}
                    className={cn(
                      "rounded-lg border px-3.5 py-2.5 text-left text-xs transition-colors",
                      selected
                        ? "border-[var(--axiom-accent-primary)] bg-[var(--axiom-accent-primary-tint)]"
                        : "border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-canvas)] hover:bg-[var(--axiom-bg-elevated)]"
                    )}
                  >
                    <div className="flex items-center gap-2 font-semibold">
                      <span>{cp.label}</span>
                      <Badge variant={cp.revision_num > 1 ? "warning" : "default"}>
                        {cp.delta_count} delta(s)
                      </Badge>
                    </div>
                    {cp.effective_date_str ? (
                      <div className="mt-0.5 text-[10px] text-[var(--axiom-text-muted)]">
                        Effective: {cp.effective_date_str}
                      </div>
                    ) : null}
                  </button>
                );
              })}
            </div>
          )}
        </CardContent>
      </Card>

      {activeCp && activeCp.deltas.length > 0 ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-sm">
              Deltas Introduced in {activeCp.label} ({activeCp.deltas.length})
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-xs">
            {activeCp.deltas.map((d, i) => (
              <div
                key={`${d.target_id}-${i}`}
                className="flex flex-wrap items-center justify-between gap-2 rounded border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-canvas)] px-3 py-2"
              >
                <div>
                  <span className="font-semibold">{d.parameter_or_category}</span> ({d.affected_scope}):{" "}
                  <span className="line-through text-[var(--axiom-text-muted)]">
                    {d.previous_value ?? "None"}
                  </span>{" "}
                  <ArrowRight className="inline h-3 w-3" />{" "}
                  <strong className="text-[var(--axiom-accent-secondary)]">{d.new_value}</strong>
                  <div className="mt-0.5 text-[11px] text-[var(--axiom-text-muted)]">
                    {d.rationale} · Source: {d.supporting_document_name}
                  </div>
                </div>
                <Badge variant={d.change_type === "amendment" ? "warning" : "info"}>
                  {d.change_type}
                </Badge>
              </div>
            ))}
          </CardContent>
        </Card>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle className="text-sm">
            Effective Tender Snapshot at {t.selected_label} ({t.effective_items.length} requirements)
          </CardTitle>
        </CardHeader>
        <CardContent>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-[var(--axiom-border-subtle)] text-[var(--axiom-text-muted)]">
                <tr>
                  <th className="py-2 pr-3 font-semibold">Scope / Parameter</th>
                  <th className="py-2 pr-3 font-semibold">Original / Previous</th>
                  <th className="py-2 pr-3 font-semibold">Effective Value</th>
                  <th className="py-2 pr-3 font-semibold">Authority Source</th>
                  <th className="py-2 font-semibold">Downstream Proof Impact</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--axiom-border-subtle)]">
                {t.effective_items.map((item) => (
                  <tr key={item.target_id}>
                    <td className="py-2.5 pr-3">
                      <Link
                        href={`/tenders/${tenderId}/evidence?req=${encodeURIComponent(item.target_id)}`}
                        className="font-semibold text-[var(--axiom-accent-secondary)] hover:underline"
                      >
                        {item.parameter_or_category}
                      </Link>
                      <div className="text-[10px] text-[var(--axiom-text-muted)]">{item.affected_scope}</div>
                    </td>
                    <td className="py-2.5 pr-3 text-[var(--axiom-text-muted)]">
                      {item.previous_value ?? "Baseline"}
                    </td>
                    <td className="py-2.5 pr-3 font-semibold">{item.effective_value_at_revision}</td>
                    <td className="py-2.5 pr-3 text-[var(--axiom-text-secondary)]">
                      Rev #{item.revision_num} · {item.supporting_amendment}
                    </td>
                    <td className="py-2.5">
                      {item.impacted_calculations.length > 0 ? (
                        <div className="flex flex-wrap gap-1">
                          {item.impacted_calculations.map((calc, i) => (
                            <Badge key={i} variant="warning">
                              {calc}
                            </Badge>
                          ))}
                        </div>
                      ) : (
                        <span className="text-[var(--axiom-text-muted)]">No recalculated proofs</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
