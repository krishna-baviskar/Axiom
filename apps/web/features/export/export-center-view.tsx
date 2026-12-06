"use client";

import * as React from "react";
import {
  Download,
  ExternalLink,
  FileCheck2,
  FileCode2,
  FileSpreadsheet,
  FileText,
  History,
  MessageSquareMore,
  Printer,
  Trash2,
} from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { useToast } from "@/components/providers/toast-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert } from "@/components/ui/feedback";
import { PanelLoadingSkeleton } from "@/components/common/loading-states";
import { usePageContext } from "@/features/copilot/hooks/use-page-context";
import {
  queryKeys,
  useComplianceReportQuery,
  useDeleteExportArtifactMutation,
  useExportArtifactsQuery,
  useZeroLossReportQuery,
} from "@/hooks/use-axiom";
import { axiomApi } from "@/lib/api-client";

export function ExportCenterView({ tenderId }: { tenderId: string }) {
  const { pushToast } = useToast();
  const queryClient = useQueryClient();
  const zeroLoss = useZeroLossReportQuery(tenderId);
  const compliance = useComplianceReportQuery(tenderId);
  const exportArtifacts = useExportArtifactsQuery(tenderId);
  const deleteExportMutation = useDeleteExportArtifactMutation(tenderId);
  const [downloadingSchema, setDownloadingSchema] = React.useState(false);
  usePageContext({
    pageType: "export",
    interactionState: { tenderId, artifactsCount: exportArtifacts.data?.items?.length ?? 0 },
  });

  const handleDownloadSchema = async () => {
    setDownloadingSchema(true);
    try {
      const schemaManifest = await axiomApi.getExportSchemaManifest();
      const blob = new Blob([JSON.stringify(schemaManifest, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${schemaManifest.schema_version || "axiom-export-v2"}_schema.json`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      pushToast({
        variant: "healthy",
        title: "Published Schema Downloaded",
        description: `Saved ${schemaManifest.schema_version} Draft 2020-12 JSON Schema & 13-table catalog.`,
      });
    } catch (err) {
      pushToast({
        variant: "critical",
        title: "Schema Download Failed",
        description: err instanceof Error ? err.message : "Could not download schema manifest",
      });
    } finally {
      setDownloadingSchema(false);
    }
  };

  const handleDeleteExport = async (exportId: string, filename: string) => {
    try {
      await deleteExportMutation.mutateAsync(exportId);
      pushToast({
        variant: "healthy",
        title: "Export Deleted",
        description: `Removed "${filename}" from disk storage and database history.`,
      });
    } catch (err) {
      pushToast({
        variant: "critical",
        title: "Delete Failed",
        description: err instanceof Error ? err.message : "Could not delete export.",
      });
    }
  };

  if (zeroLoss.isLoading || compliance.isLoading) return <PanelLoadingSkeleton rows={4} />;

  const blocked = zeroLoss.data?.coverage.document_completion_blocked ?? false;
  const openClarifications = compliance.data?.open_clarifications_count ?? 0;

  return (
    <div className="space-y-6">
      {blocked ? (
        <Alert variant="warning" title="Zero-Loss Unresolved Items Present">
          {zeroLoss.data?.coverage.completion_block_reasons.join(" · ") ||
            "Some document fragments remain unresolved; exports include full audit flags honestly."}
        </Alert>
      ) : (
        <Alert variant="healthy" title="Zero-Loss Reconciliation Accounting Verified">
          All exported outputs preserve original tender wording alongside normalized Pint units and audit trails.
        </Alert>
      )}

      <div className="grid gap-4 md:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <FileSpreadsheet className="h-5 w-5 text-[var(--axiom-status-healthy)]" />
              Multi-Sheet Engineering Excel (.xlsx)
            </CardTitle>
            <CardDescription>
              Formula-safe AutoFilter workbook with frozen headers covering Executive Summary, Pump Overview, Technical Requirements, Commercial Conditions, Critical Checklist, Engineering Findings, Amendment History, Source Evidence, Clarification Questions, Unresolved Information, and Zero-Loss Ledger.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex items-center justify-between">
            <Badge variant="default">Styled OpenPyXL</Badge>
            <Button
              asChild
              size="sm"
              onClick={() => {
                window.setTimeout(() => {
                  void queryClient.invalidateQueries({ queryKey: queryKeys.exportArtifacts(tenderId) });
                }, 1000);
              }}
            >
              <a href={axiomApi.getExcelExportUrl(tenderId)} download>
                <Download className="h-4 w-4" />
                Download Excel
              </a>
            </Button>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <FileText className="h-5 w-5 text-[var(--axiom-status-critical)]" />
              Executive Tender Intelligence PDF (.pdf)
            </CardTitle>
            <CardDescription>
              Executive Sales Engineering summary containing requested pump quantities, eligibility gate, Z3 proofs, and pre-bid clarifications.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex items-center justify-between">
            <Badge variant="default">ReportLab PDF</Badge>
            <Button
              asChild
              size="sm"
              onClick={() => {
                window.setTimeout(() => {
                  void queryClient.invalidateQueries({ queryKey: queryKeys.exportArtifacts(tenderId) });
                }, 1000);
              }}
            >
              <a href={axiomApi.getPdfExportUrl(tenderId)} download>
                <Download className="h-4 w-4" />
                Download PDF
              </a>
            </Button>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <FileCode2 className="h-5 w-5 text-[var(--axiom-accent-secondary)]" />
              Database-Ready Structured JSON (.json)
            </CardTitle>
            <CardDescription>
              Schema-validated export with 13 normalized warehouse tables, fact-vs-calculation partition, Pint/Decimal normalization, amendment deltas, conflicts, and human review decisions.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-wrap items-center justify-between gap-2">
            <Badge variant="info">axiom-export-v2</Badge>
            <div className="flex items-center gap-2">
              <Button
                size="sm"
                variant="outline"
                disabled={downloadingSchema}
                onClick={() => void handleDownloadSchema()}
              >
                <FileCheck2 className="h-4 w-4" />
                {downloadingSchema ? "Loading…" : "Schema"}
              </Button>
              <Button
                asChild
                size="sm"
                variant="outline"
                onClick={() => {
                  window.setTimeout(() => {
                    void queryClient.invalidateQueries({ queryKey: queryKeys.exportArtifacts(tenderId) });
                  }, 1000);
                }}
              >
                <a href={axiomApi.getJsonDownloadUrl(tenderId)} download>
                  <Download className="h-4 w-4" />
                  Download JSON
                </a>
              </Button>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Printer className="h-5 w-5 text-[var(--axiom-accent-primary)]" />
              Printable Sales Engineer Report (.html)
            </CardTitle>
            <CardDescription>
              Non-omitting browser printable engineering dossier including deadlines, requested pumps, critical conditions, unresolved findings, clarifications, and limitations.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex items-center justify-between">
            <Badge variant="default">Sandboxed HTML</Badge>
            <Button
              asChild
              size="sm"
              variant="outline"
              onClick={() => {
                window.setTimeout(() => {
                  void queryClient.invalidateQueries({ queryKey: queryKeys.exportArtifacts(tenderId) });
                }, 1000);
              }}
            >
              <a
                href={axiomApi.getHtmlReportExportUrl(tenderId)}
                target="_blank"
                rel="noopener noreferrer"
              >
                <ExternalLink className="h-4 w-4" />
                Open Printable Report
              </a>
            </Button>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <MessageSquareMore className="h-5 w-5 text-[var(--axiom-status-warning)]" />
              Pre-Bid Clarifications Pack (.csv)
            </CardTitle>
            <CardDescription>
              {openClarifications} open clarification item(s) exported locally with source file &amp; clause citations.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex items-center justify-between">
            <Badge variant="warning">Local Download Only</Badge>
            <Button
              asChild
              size="sm"
              variant="outline"
              onClick={() => {
                window.setTimeout(() => {
                  void queryClient.invalidateQueries({ queryKey: queryKeys.exportArtifacts(tenderId) });
                }, 1000);
              }}
            >
              <a href={axiomApi.getClarificationsExportUrl(tenderId, "csv")} download>
                <Download className="h-4 w-4" />
                Download CSV
              </a>
            </Button>
          </CardContent>
        </Card>
      </div>

      {/* Persisted Export History & Controlled Deletion */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <History className="h-4 w-4 text-[var(--axiom-accent-secondary)]" />
            Export Artifact History &amp; Privacy Deletion
          </CardTitle>
          <CardDescription>
            Every Excel, PDF, HTML, JSON, and clarification export recorded in confined server export storage can be re-downloaded or permanently purged.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {exportArtifacts.isLoading ? (
            <PanelLoadingSkeleton rows={3} />
          ) : (exportArtifacts.data?.items ?? []).length === 0 ? (
            <p className="py-4 text-xs text-[var(--axiom-text-muted)]">
              No export artifacts persisted for this tender yet.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-[var(--axiom-border-subtle)] text-[var(--axiom-text-muted)]">
                  <tr>
                    <th className="py-2 pr-3 font-semibold">Filename</th>
                    <th className="py-2 pr-3 font-semibold">Format</th>
                    <th className="py-2 pr-3 font-semibold">Size</th>
                    <th className="py-2 pr-3 font-semibold">SHA-256</th>
                    <th className="py-2 text-right font-semibold">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--axiom-border-subtle)]">
                  {(exportArtifacts.data?.items ?? []).map((item) => (
                    <tr key={item.id}>
                      <td className="py-2 pr-3 font-medium">{item.filename}</td>
                      <td className="py-2 pr-3">
                        <Badge variant="default">{item.format.toUpperCase()}</Badge>
                      </td>
                      <td className="tabular-nums-engineering py-2 pr-3">
                        {(item.byte_size / 1024).toFixed(1)} KB
                      </td>
                      <td className="font-mono py-2 pr-3 text-[11px] text-[var(--axiom-text-muted)]">
                        {item.sha256.slice(0, 12)}…
                      </td>
                      <td className="py-2 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          <Button asChild size="sm" variant="outline">
                            <a href={axiomApi.getExportArtifactDownloadUrl(tenderId, item.id)} download>
                              <Download className="h-3.5 w-3.5" />
                              Get
                            </a>
                          </Button>
                          <Button
                            type="button"
                            size="sm"
                            variant="destructive"
                            disabled={deleteExportMutation.isPending}
                            onClick={() => void handleDeleteExport(item.id, item.filename)}
                            aria-label={`Delete export ${item.filename}`}
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                            Delete
                          </Button>
                        </div>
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
