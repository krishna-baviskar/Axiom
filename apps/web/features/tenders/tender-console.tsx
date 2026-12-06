"use client";

import * as React from "react";
import { FileText, FileUp, FolderOpen, Play, Plus } from "lucide-react";
import type { DocumentUploadResponse } from "@axiom/contracts";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert } from "@/components/ui/feedback";
import { Input, Label, Select } from "@/components/ui/form-primitives";
import { PanelLoadingSkeleton } from "@/components/common/loading-states";
import {
  useComplianceReportQuery,
  useCommercialQuery,
  useCounterfactualMutation,
  useCreateTenderMutation,
  useDocumentFragmentsQuery,
  useDocumentsQuery,
  useEngineeringReportQuery,
  useFindingsQuery,
  useHyperCoreMetricsQuery,
  useHyperCoreSearchQuery,
  useInvalidateHyperCoreCacheMutation,
  useManufacturerProfileQuery,
  usePumpsQuery,
  useRelationshipsQuery,
  useRequirementsQuery,
  useResolveClarificationMutation,
  useRunHyperCoreIncrementalMutation,
  useStartAnalysisMutation,
  useTendersQuery,
  useTimelineQuery,
  useUploadDocumentsBatchMutation,
  useUpsertManufacturerProfileMutation,
  useZeroLossReportQuery,
  useZeroLossResidualsQuery,
} from "@/hooks/use-axiom";
import { useWorkspaceStore } from "@/stores/workspace-store";

interface DocMetaSummary {
  fragment_count?: number;
  table_count?: number;
  cache_hit?: boolean;
  error_message?: string | null;
  ingestion_warnings?: Array<{ code?: string; message?: string; severity?: string }>;
}

function badgeVariantForStatus(status: string): "healthy" | "warning" | "critical" | "info" | "default" {
  if (status === "canonicalized" || status === "analyzed") return "healthy";
  if (status === "degraded") return "warning";
  if (status === "failed") return "critical";
  if (status === "uploaded") return "info";
  return "default";
}

export function TenderConsole() {
  const { activeWorkspaceId, activeTenderId, setActiveTenderId } = useWorkspaceStore();
  const tenders = useTendersQuery(activeWorkspaceId ?? undefined);
  const createTender = useCreateTenderMutation();
  const documents = useDocumentsQuery(activeTenderId);
  const uploadBatch = useUploadDocumentsBatchMutation(activeTenderId ?? "");
  const startAnalysis = useStartAnalysisMutation(activeTenderId ?? "");

  const [selectedDocId, setSelectedDocId] = React.useState<string | null>(null);
  const fragments = useDocumentFragmentsQuery(activeTenderId, selectedDocId);
  const pumps = usePumpsQuery(activeTenderId);
  const techRequirements = useRequirementsQuery(activeTenderId);
  const commercialConditions = useCommercialQuery(activeTenderId);
  const findings = useFindingsQuery(activeTenderId);
  const [selectedCheckpoint, setSelectedCheckpoint] = React.useState<number | undefined>(undefined);
  const timeline = useTimelineQuery(activeTenderId, selectedCheckpoint);
  const relationships = useRelationshipsQuery(activeTenderId);
  const zeroLossReport = useZeroLossReportQuery(activeTenderId);
  const [showMaskedView, setShowMaskedView] = React.useState(true);
  const zeroLossResiduals = useZeroLossResidualsQuery(activeTenderId, false);
  const engReport = useEngineeringReportQuery(activeTenderId);
  const counterfactual = useCounterfactualMutation(activeTenderId ?? "");
  const complianceReport = useComplianceReportQuery(activeTenderId);
  const manufacturerProfile = useManufacturerProfileQuery(activeTenderId);
  const upsertProfile = useUpsertManufacturerProfileMutation(activeTenderId ?? "");
  const resolveClarification = useResolveClarificationMutation(activeTenderId ?? "");
  const hcMetrics = useHyperCoreMetricsQuery(activeTenderId);
  const hcIncremental = useRunHyperCoreIncrementalMutation(activeTenderId ?? "");
  const hcInvalidate = useInvalidateHyperCoreCacheMutation(activeTenderId ?? "");
  const [ftsQuery, setFtsQuery] = React.useState("");
  const [submittedFtsQuery, setSubmittedFtsQuery] = React.useState("");
  const hcSearch = useHyperCoreSearchQuery(activeTenderId, submittedFtsQuery);

  const [companyName, setCompanyName] = React.useState("");
  const [turnoverUsd, setTurnoverUsd] = React.useState("");
  const [netWorthUsd, setNetWorthUsd] = React.useState("");
  const [certificationsCsv, setCertificationsCsv] = React.useState("");
  const [docsCsv, setDocsCsv] = React.useState("");
  const [projName, setProjName] = React.useState("");
  const [projValueUsd, setProjValueUsd] = React.useState("");
  const [projYear, setProjYear] = React.useState("");
  const [bidSecurityReady, setBidSecurityReady] = React.useState<boolean | null>(null);
  const [msmeExempt, setMsmeExempt] = React.useState<boolean | null>(null);
  const [resolutionDrafts, setResolutionDrafts] = React.useState<Record<string, string>>({});

  React.useEffect(() => {
    const p = manufacturerProfile.data;
    if (!p || !p.profile_present) return;
    setCompanyName(p.company_name ?? "");
    setTurnoverUsd(p.average_annual_turnover_usd != null ? String(p.average_annual_turnover_usd) : "");
    setNetWorthUsd(p.net_worth_usd != null ? String(p.net_worth_usd) : "");
    setCertificationsCsv((p.certifications ?? []).join(", "));
    setDocsCsv((p.available_documents ?? []).join(", "));
    setBidSecurityReady(p.bid_security_ready ?? null);
    setMsmeExempt(p.msme_or_exempt_status ?? null);
    const firstProj = p.completed_projects?.[0];
    if (firstProj) {
      setProjName(firstProj.project_name);
      setProjValueUsd(String(firstProj.value_usd));
      setProjYear(
        firstProj.completion_year != null ? String(firstProj.completion_year) : ""
      );
    }
  }, [manufacturerProfile.data]);

  const handleSaveProfile = (event: React.FormEvent) => {
    event.preventDefault();
    if (!activeTenderId) return;
    const certs = certificationsCsv
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    const docs = docsCsv
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    const completedProjects =
      projName.trim() && projValueUsd.trim()
        ? [
            {
              project_name: projName.trim(),
              value_usd: Number(projValueUsd),
              completion_year: projYear.trim() ? Number(projYear) : null,
              pump_family: null,
              scope_summary: "Sales engineer entered reference",
            },
          ]
        : [];
    upsertProfile.mutate({
      company_name: companyName.trim() || null,
      average_annual_turnover_usd: turnoverUsd.trim() ? Number(turnoverUsd) : null,
      net_worth_usd: netWorthUsd.trim() ? Number(netWorthUsd) : null,
      certifications: certs,
      completed_projects: completedProjects,
      approved_authorities: [],
      available_documents: docs,
      bid_security_ready: bidSecurityReady,
      msme_or_exempt_status: msmeExempt,
      is_joint_venture: false,
      custom_qualifications: {},
    });
  };
  const [simFlow, setSimFlow] = React.useState("");
  const [simHead, setSimHead] = React.useState("");
  const [simMotor, setSimMotor] = React.useState("");
  const [simEff, setSimEff] = React.useState("");
  const [simDensity, setSimDensity] = React.useState("");

  const handleRunSimulation = (event: React.FormEvent) => {
    event.preventDefault();
    if (!activeTenderId) return;
    counterfactual.mutate({
      scenario_name: "Engineer Interactive Boundary Check",
      flow_m3h: simFlow.trim() ? Number(simFlow) : undefined,
      head_m: simHead.trim() ? Number(simHead) : undefined,
      motor_power_kw: simMotor.trim() ? Number(simMotor) : undefined,
      efficiency_pct: simEff.trim() ? Number(simEff) : undefined,
      density_kg_m3: simDensity.trim() ? Number(simDensity) : undefined,
    });
  };

  const [title, setTitle] = React.useState("");
  const [reference, setReference] = React.useState("");
  const [clientName, setClientName] = React.useState("");
  const [profile, setProfile] = React.useState<"fast" | "balanced" | "forensic">("balanced");
  const [docRole, setDocRole] = React.useState("unknown");
  const [isDragging, setIsDragging] = React.useState(false);

  React.useEffect(() => {
    setSelectedDocId(null);
    setSelectedCheckpoint(undefined);
  }, [activeTenderId]);

  const handleCreateTender = (event: React.FormEvent) => {
    event.preventDefault();
    if (!title.trim()) return;
    createTender.mutate(
      {
        workspace_id: activeWorkspaceId,
        title: title.trim(),
        tender_reference: reference.trim() || null,
        client_name: clientName.trim() || null,
        currency: "USD",
        processing_profile: profile,
      },
      {
        onSuccess: (created) => {
          setTitle("");
          setReference("");
          setClientName("");
          setActiveTenderId(created.id);
        },
      }
    );
  };

  const triggerFilesUpload = (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0 || !activeTenderId) return;
    uploadBatch.mutate({ files: Array.from(fileList), role: docRole });
  };

  if (tenders.isLoading) {
    return <PanelLoadingSkeleton rows={4} />;
  }

  return (
    <div className="grid gap-6 lg:grid-cols-12">
      <Card className="lg:col-span-5">
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <FolderOpen className="h-4 w-4 text-blue-400" />
            Tender Packs
          </CardTitle>
          <CardDescription>
            Register multi-document tender packs without writing prompts or schema rules.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <form
            onSubmit={handleCreateTender}
            className="space-y-3 rounded-md border border-[#263244] bg-[#0b0f14] p-3.5"
          >
            {createTender.isError ? (
              <Alert variant="critical" title="Tender Creation Failed">
                {createTender.error instanceof Error ? createTender.error.message : "Failed"}
              </Alert>
            ) : null}
            <div className="space-y-1">
              <Label htmlFor="tender-title">Tender Title</Label>
              <Input
                id="tender-title"
                placeholder="e.g. Refinery Process Pump Package RFQ"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                required
              />
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div className="space-y-1">
                <Label htmlFor="tender-ref">Reference</Label>
                <Input
                  id="tender-ref"
                  placeholder="RFQ-2026-01"
                  value={reference}
                  onChange={(e) => setReference(e.target.value)}
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="tender-profile">HyperCore Profile</Label>
                <Select
                  id="tender-profile"
                  value={profile}
                  onChange={(e) =>
                    setProfile(e.target.value as "fast" | "balanced" | "forensic")
                  }
                >
                  <option value="fast">Fast</option>
                  <option value="balanced">Balanced</option>
                  <option value="forensic">Forensic</option>
                </Select>
              </div>
            </div>
            <div className="space-y-1">
              <Label htmlFor="tender-client">Client Name</Label>
              <Input
                id="tender-client"
                placeholder="Optional EPC or end-user name"
                value={clientName}
                onChange={(e) => setClientName(e.target.value)}
              />
            </div>
            <Button type="submit" size="sm" disabled={createTender.isPending}>
              <Plus className="h-3.5 w-3.5" />
              {createTender.isPending ? "Registering…" : "Register Tender Pack"}
            </Button>
          </form>

          {tenders.isError ? (
            <Alert variant="critical" title="Failed to Load Tenders">
              {tenders.error instanceof Error ? tenders.error.message : "Request failed"}
            </Alert>
          ) : tenders.data && tenders.data.items.length === 0 ? (
            <Alert variant="info" title="No Tender Packs Found">
              Register a tender pack above to upload PDFs, spreadsheets, drawings, or ZIP bundles.
            </Alert>
          ) : (
            <div className="space-y-2">
              {tenders.data?.items.map((pack) => {
                const selected = pack.id === activeTenderId;
                return (
                  <button
                    key={pack.id}
                    type="button"
                    onClick={() => setActiveTenderId(pack.id)}
                    className={`flex w-full items-center justify-between rounded-md border px-3 py-2.5 text-left transition-colors ${
                      selected
                        ? "border-blue-500/60 bg-blue-500/10"
                        : "border-[#263244] bg-[#0b0f14] hover:border-[#36475f]"
                    }`}
                  >
                    <div className="min-w-0">
                      <div className="truncate text-sm font-medium">{pack.title}</div>
                      <div className="text-xs text-[#9fb0c4]">
                        {pack.tender_reference ?? "No ref"} · {pack.document_count} file(s) ·{" "}
                        {pack.status}
                      </div>
                    </div>
                    <Badge variant="default">{pack.processing_profile}</Badge>
                  </button>
                );
              })}
            </div>
          )}
        </CardContent>
      </Card>

      <Card className="lg:col-span-7">
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <FileUp className="h-4 w-4 text-blue-400" />
            Universal Multi-Modal Ingestion &amp; Fragment Inspector
          </CardTitle>
          <CardDescription>
            Drag and drop PDFs, XLSX workbooks, PNG/JPG drawings, or complete tender ZIP archives.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {!activeTenderId ? (
            <Alert variant="info" title="Select a Tender Pack">
              Choose or create a tender pack on the left to upload files and run canonical
              ingestion.
            </Alert>
          ) : (
            <>
              <div
                onDragOver={(e) => {
                  e.preventDefault();
                  setIsDragging(true);
                }}
                onDragLeave={() => setIsDragging(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setIsDragging(false);
                  triggerFilesUpload(e.dataTransfer.files);
                }}
                className={`space-y-3 rounded-md border-2 border-dashed p-4 transition-colors ${
                  isDragging
                    ? "border-blue-400 bg-blue-500/10"
                    : "border-[#36475f] bg-[#0b0f14]"
                }`}
              >
                <div className="flex flex-wrap items-end gap-3">
                  <div className="w-44 space-y-1">
                    <Label htmlFor="doc-role">Document Role Hint</Label>
                    <Select
                      id="doc-role"
                      value={docRole}
                      onChange={(e) => setDocRole(e.target.value)}
                    >
                      <option value="unknown">Auto-Detect</option>
                      <option value="technical_spec">Technical Spec</option>
                      <option value="datasheet">Pump Datasheet</option>
                      <option value="corrigendum">Corrigendum</option>
                      <option value="commercial_terms">Commercial Terms</option>
                      <option value="boq_schedule">BOQ / Schedule</option>
                      <option value="drawing">Engineering Drawing</option>
                    </Select>
                  </div>
                  <div className="flex-1 space-y-1">
                    <Label htmlFor="doc-upload">
                      Upload Files or Tender ZIP (.pdf, .xlsx, .png, .jpg, .zip, .txt)
                    </Label>
                    <Input
                      id="doc-upload"
                      type="file"
                      multiple
                      accept=".pdf,.xlsx,.png,.jpg,.jpeg,.zip,.txt"
                      onChange={(e) => {
                        triggerFilesUpload(e.target.files);
                        e.target.value = "";
                      }}
                      disabled={uploadBatch.isPending}
                    />
                  </div>
                  <Button
                    type="button"
                    size="sm"
                    disabled={
                      startAnalysis.isPending ||
                      !documents.data ||
                      documents.data.items.length === 0
                    }
                    onClick={() =>
                      startAnalysis.mutate({
                        profile,
                        trigger_type: "initial",
                        execution_mode: "run_extraction",
                        external_data_authorized: false,
                      })
                    }
                  >
                    <Play className="h-3.5 w-3.5" />
                    {startAnalysis.isPending ? "Extracting…" : "Run Analysis"}
                  </Button>
                </div>
              </div>

              {uploadBatch.isError ? (
                <Alert variant="critical" title="Upload Rejected / Quarantined">
                  {uploadBatch.error instanceof Error ? uploadBatch.error.message : "Upload failed"}
                </Alert>
              ) : null}

              {uploadBatch.isSuccess && uploadBatch.data.warnings.length > 0 ? (
                <Alert variant="warning" title="Upload Notes & Deduplication">
                  <ul className="list-disc pl-4">
                    {uploadBatch.data.warnings.map((w, idx) => (
                      <li key={idx}>{w}</li>
                    ))}
                  </ul>
                </Alert>
              ) : null}

              {startAnalysis.isSuccess ? (
                <Alert
                  variant={startAnalysis.data.status === "completed" ? "healthy" : "warning"}
                  title={`Ingestion ${startAnalysis.data.status}`}
                >
                  Profile <strong>{startAnalysis.data.profile}</strong> finished in{" "}
                  <span className="tabular-nums-engineering">
                    {startAnalysis.data.duration_ms} ms
                  </span>
                  .
                </Alert>
              ) : null}

              {documents.isLoading ? (
                <PanelLoadingSkeleton rows={2} />
              ) : documents.data && documents.data.items.length === 0 ? (
                <Alert variant="info" title="No Documents Uploaded">
                  Drop tender files or ZIP bundles above to ingest pages, sheets, and regions.
                </Alert>
              ) : (
                <div className="space-y-2">
                  {documents.data?.items.map((doc: DocumentUploadResponse) => {
                    const meta = (doc.metadata_json ?? {}) as DocMetaSummary;
                    const isSelected = doc.id === selectedDocId;
                    const warns = meta.ingestion_warnings ?? [];
                    return (
                      <div
                        key={doc.id}
                        className={`rounded-md border p-3 text-xs transition-colors ${
                          isSelected
                            ? "border-blue-500/60 bg-blue-500/10"
                            : "border-[#263244] bg-[#0b0f14]"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-3">
                          <button
                            type="button"
                            onClick={() => setSelectedDocId(isSelected ? null : doc.id)}
                            className="min-w-0 flex-1 text-left"
                          >
                            <div className="flex items-center gap-2 font-medium text-[#f3f6fa]">
                              <FileText className="h-3.5 w-3.5 text-blue-400" />
                              <span className="truncate">{doc.sanitized_filename}</span>
                            </div>
                            <div className="tabular-nums-engineering mt-0.5 text-[#6b7e95]">
                              {doc.detected_type.toUpperCase()} · role: {doc.document_role} ·{" "}
                              {doc.page_count} page/sheet(s) · {meta.fragment_count ?? 0} fragments ·{" "}
                              {meta.table_count ?? 0} tables
                              {meta.cache_hit ? " · CACHE HIT" : ""}
                            </div>
                          </button>
                          <Badge variant={badgeVariantForStatus(doc.status)}>{doc.status}</Badge>
                        </div>

                        {meta.error_message ? (
                          <div className="mt-2 rounded bg-red-500/10 px-2 py-1 text-red-300">
                            {meta.error_message}
                          </div>
                        ) : null}

                        {warns.length > 0 ? (
                          <ul className="mt-2 space-y-1 text-[11px] text-amber-300">
                            {warns.map((w, idx) => (
                              <li key={idx}>• {w.message}</li>
                            ))}
                          </ul>
                        ) : null}
                      </div>
                    );
                  })}
                </div>
              )}

              {selectedDocId ? (
                <div className="space-y-2 rounded-md border border-[#263244] bg-[#0b0f14] p-3">
                  <div className="text-xs font-semibold text-[#9fb0c4]">
                    Canonical Fragments ({fragments.data?.total ?? 0})
                  </div>
                  {fragments.isLoading ? (
                    <PanelLoadingSkeleton rows={2} />
                  ) : fragments.data && fragments.data.items.length === 0 ? (
                    <div className="text-xs text-[#6b7e95]">
                      No fragments ingested yet. Click &ldquo;Run Ingestion&rdquo; above.
                    </div>
                  ) : (
                    <div className="max-h-64 space-y-2 overflow-y-auto pr-1">
                      {fragments.data?.items.map((frag) => (
                        <div
                          key={frag.id}
                          className="rounded border border-[#263244] bg-[#121821] p-2.5 text-xs"
                        >
                          <div className="mb-1 flex flex-wrap items-center gap-2 text-[11px] text-[#9fb0c4]">
                            <Badge variant="default">{frag.fragment_type}</Badge>
                            <span className="tabular-nums-engineering">
                              {frag.sheet_name
                                ? `${frag.sheet_name} (${frag.cell_ref ?? `Sheet ${frag.page_number}`})`
                                : `Page ${frag.page_number}`}
                            </span>
                            {frag.clause_ref ? <span>Clause {frag.clause_ref}</span> : null}
                            {frag.security_flags_json.length > 0 ? (
                              <Badge variant="critical">
                                Security: {frag.security_flags_json.join(", ")}
                              </Badge>
                            ) : null}
                          </div>
                          <div className="whitespace-pre-wrap text-[#f3f6fa]">{frag.raw_text}</div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              ) : null}

              {pumps.data || techRequirements.data || commercialConditions.data ? (
                <div className="space-y-3 rounded-md border border-[#263244] bg-[#0b0f14] p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="text-xs font-semibold text-[#9fb0c4]">
                      Extracted Intelligence Summary
                    </div>
                    <div className="tabular-nums-engineering flex gap-2 text-[11px]">
                      <Badge variant="info">{pumps.data?.total ?? 0} Pumps</Badge>
                      <Badge variant="healthy">{techRequirements.data?.total ?? 0} Tech Reqs</Badge>
                      <Badge variant="warning">
                        {commercialConditions.data?.total ?? 0} Commercial
                      </Badge>
                      <Badge variant="default">{findings.data?.total ?? 0} Findings</Badge>
                    </div>
                  </div>

                  {pumps.data && pumps.data.items.length > 0 ? (
                    <div className="space-y-1.5">
                      <div className="text-[11px] font-semibold uppercase tracking-wide text-[#6b7e95]">
                        Identified Pumps
                      </div>
                      <div className="grid gap-2 sm:grid-cols-2">
                        {pumps.data.items.map((pump) => (
                          <div
                            key={pump.id}
                            className="rounded border border-[#263244] bg-[#121821] p-2 text-xs"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-semibold text-[#f3f6fa]">{pump.primary_tag}</span>
                              <Badge variant="info">{pump.lifecycle_class}</Badge>
                            </div>
                            <div className="mt-0.5 text-[11px] text-[#9fb0c4]">
                              {pump.service_name ?? pump.pump_type ?? "Pump asset"}
                              {pump.quantity_raw ? ` · ${pump.quantity_raw}` : ""}
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>
                  ) : null}

                  {techRequirements.data && techRequirements.data.items.length > 0 ? (
                    <div className="space-y-1.5">
                      <div className="text-[11px] font-semibold uppercase tracking-wide text-[#6b7e95]">
                        Technical Requirements (Original + Normalized)
                      </div>
                      <div className="max-h-52 space-y-1.5 overflow-y-auto pr-1">
                        {techRequirements.data.items.slice(0, 20).map((req) => (
                          <div
                            key={req.id}
                            className="rounded border border-[#263244] bg-[#121821] px-2.5 py-2 text-xs"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-medium text-[#f3f6fa]">
                                {req.parameter_label}
                              </span>
                              <span className="tabular-nums-engineering text-[11px] text-blue-300">
                                {req.original_value} {req.original_unit ?? ""} → {req.normalized_text}
                              </span>
                            </div>
                            <div className="mt-0.5 truncate text-[11px] text-[#6b7e95]">
                              {req.original_wording}
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>
                  ) : null}

                  {commercialConditions.data && commercialConditions.data.items.length > 0 ? (
                    <div className="space-y-1.5">
                      <div className="text-[11px] font-semibold uppercase tracking-wide text-[#6b7e95]">
                        Commercial &amp; Bidding Obligations
                      </div>
                      <div className="max-h-40 space-y-1.5 overflow-y-auto pr-1">
                        {commercialConditions.data.items.slice(0, 12).map((cond) => (
                          <div
                            key={cond.id}
                            className="rounded border border-[#263244] bg-[#121821] px-2.5 py-2 text-xs"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-medium text-[#f3f6fa]">
                                {cond.parameter_label}
                              </span>
                              <Badge variant="warning">{cond.modality}</Badge>
                            </div>
                            <div className="mt-0.5 text-[11px] text-[#9fb0c4]">
                              {cond.original_wording}
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>
                  ) : null}

                  {timeline.data && timeline.data.checkpoints.length > 0 ? (
                    <div className="space-y-2 border-t border-[#263244] pt-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="text-[11px] font-semibold uppercase tracking-wide text-[#6b7e95]">
                          Tender Time Machine ({timeline.data.selected_label})
                        </div>
                        <div className="flex items-center gap-2">
                          <Badge variant="info">
                            {relationships.data?.total ?? 0} Graph Edges
                          </Badge>
                          <Select
                            aria-label="Revision checkpoint"
                            className="h-7 w-48 text-xs"
                            value={String(timeline.data.selected_checkpoint_index)}
                            onChange={(e) => setSelectedCheckpoint(Number(e.target.value))}
                          >
                            {timeline.data.checkpoints.map((cp) => (
                              <option key={cp.checkpoint_index} value={cp.checkpoint_index}>
                                {cp.label} ({cp.delta_count} deltas)
                              </option>
                            ))}
                          </Select>
                        </div>
                      </div>
                      <div className="max-h-44 space-y-1.5 overflow-y-auto pr-1">
                        {timeline.data.effective_items.slice(0, 15).map((item) => (
                          <div
                            key={`${item.target_id}-${item.revision_num}`}
                            className="rounded border border-[#263244] bg-[#121821] px-2.5 py-2 text-xs"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-medium text-[#f3f6fa]">
                                {item.affected_scope} · {item.parameter_or_category}
                              </span>
                              <Badge
                                variant={
                                  item.change_type === "amended" || item.change_type === "superseded"
                                    ? "warning"
                                    : "default"
                                }
                              >
                                rev {item.revision_num} ({item.change_type})
                              </Badge>
                            </div>
                            <div className="mt-0.5 flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#9fb0c4]">
                              <span>
                                {item.previous_value ? `${item.previous_value} → ` : ""}
                                <strong className="text-[#f3f6fa]">
                                  {item.effective_value_at_revision}
                                </strong>
                              </span>
                              <span className="text-[#6b7e95]">{item.supporting_amendment}</span>
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>
                  ) : null}

                  {zeroLossReport.data ? (
                    <div className="space-y-2 border-t border-[#263244] pt-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="text-[11px] font-semibold uppercase tracking-wide text-[#6b7e95]">
                          Zero-Loss Accounting &amp; Coverage Audit ({zeroLossReport.data.termination_reason})
                        </div>
                        <div className="flex items-center gap-2">
                          <Badge variant={zeroLossReport.data.coverage.document_completion_blocked ? "warning" : "healthy"}>
                            {zeroLossReport.data.coverage.unresolved_fragment_count} Unresolved Fragments
                          </Badge>
                          <Button
                            type="button"
                            size="sm"
                            variant="secondary"
                            onClick={() => setShowMaskedView((prev) => !prev)}
                          >
                            {showMaskedView ? "View Original Spans" : "View Masked Residuals"}
                          </Button>
                        </div>
                      </div>
                      <div className="tabular-nums-engineering grid gap-2 text-[11px] sm:grid-cols-4">
                        <div className="rounded border border-[#263244] bg-[#121821] p-2">
                          <div className="text-[#6b7e95]">File / Page Coverage</div>
                          <div className="font-semibold text-[#f3f6fa]">
                            {Math.round(zeroLossReport.data.coverage.file_ingestion_coverage * 100)}% /{" "}
                            {Math.round(zeroLossReport.data.coverage.page_and_sheet_coverage * 100)}%
                          </div>
                        </div>
                        <div className="rounded border border-[#263244] bg-[#121821] p-2">
                          <div className="text-[#6b7e95]">Fragment Accounting</div>
                          <div className="font-semibold text-[#f3f6fa]">
                            {zeroLossReport.data.coverage.accounted_fragments}/
                            {zeroLossReport.data.coverage.total_fragments} (
                            {Math.round(zeroLossReport.data.coverage.fragment_accounting_coverage * 100)}%)
                          </div>
                        </div>
                        <div className="rounded border border-[#263244] bg-[#121821] p-2">
                          <div className="text-[#6b7e95]">Evidence-Linked Claims</div>
                          <div className="font-semibold text-[#f3f6fa]">
                            {Math.round(zeroLossReport.data.coverage.evidence_linked_requirement_coverage * 100)}%
                            ({zeroLossReport.data.reconstructions_passed}/
                            {zeroLossReport.data.reconstructions_total} recon ok)
                          </div>
                        </div>
                        <div className="rounded border border-[#263244] bg-[#121821] p-2">
                          <div className="text-[#6b7e95]">Recovered / Rejected</div>
                          <div className="font-semibold text-[#f3f6fa]">
                            +{zeroLossReport.data.coverage.residual_obligations_recovered} / -
                            {zeroLossReport.data.coverage.unsupported_claims_rejected}
                          </div>
                        </div>
                      </div>
                      <div className="text-[10px] text-[#6b7e95]">
                        {zeroLossReport.data.coverage.disclaimer}
                      </div>
                      {zeroLossResiduals.data && zeroLossResiduals.data.items.length > 0 ? (
                        <div className="max-h-40 space-y-1.5 overflow-y-auto pr-1">
                          {zeroLossResiduals.data.items.slice(0, 8).map((item) => (
                            <div
                              key={item.fragment_id}
                              className="rounded border border-[#263244] bg-[#121821] px-2.5 py-2 text-xs"
                            >
                              <div className="flex items-center justify-between gap-2 text-[11px]">
                                <span className="font-medium text-[#f3f6fa]">
                                  Page {item.page_number} · {item.disposition}
                                </span>
                                <span className="tabular-nums-engineering text-[#9fb0c4]">
                                  span cov {Math.round(item.coverage_ratio * 100)}%
                                </span>
                              </div>
                              <div className="mt-1 whitespace-pre-wrap text-[11px] text-[#9fb0c4]">
                                {showMaskedView ? item.masked_preview : item.original_text}
                              </div>
                            </div>
                          ))}
                        </div>
                      ) : null}
                    </div>
                  ) : null}

                  {engReport.data ? (
                    <div className="space-y-2 border-t border-[#263244] pt-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="text-[11px] font-semibold uppercase tracking-wide text-[#6b7e95]">
                          Deterministic Engineering Feasibility &amp; Z3 Proofs
                        </div>
                        <div className="tabular-nums-engineering flex gap-1.5 text-[11px]">
                          <Badge
                            variant={
                              engReport.data.definite_contradictions_count > 0 ? "critical" : "healthy"
                            }
                          >
                            {engReport.data.definite_contradictions_count} Contradictions
                          </Badge>
                          <Badge variant="warning">
                            {engReport.data.engineering_concerns_count} Concerns
                          </Badge>
                          <Badge variant="default">
                            {engReport.data.indeterminate_missing_count} Indeterminate
                          </Badge>
                        </div>
                      </div>
                      {engReport.data.findings.length > 0 ? (
                        <div className="max-h-36 space-y-1.5 overflow-y-auto pr-1">
                          {engReport.data.findings.slice(0, 8).map((pf) => (
                            <div
                              key={pf.id}
                              className="rounded border border-[#263244] bg-[#121821] px-2.5 py-2 text-xs"
                            >
                              <div className="flex items-center justify-between gap-2">
                                <span className="font-medium text-[#f3f6fa]">{pf.title}</span>
                                <Badge
                                  variant={
                                    pf.finding_type === "engineering_contradiction"
                                      ? "critical"
                                      : "warning"
                                  }
                                >
                                  {pf.severity}
                                </Badge>
                              </div>
                              <div className="mt-0.5 text-[11px] text-[#9fb0c4]">{pf.description}</div>
                            </div>
                          ))}
                        </div>
                      ) : null}

                      <form
                        onSubmit={handleRunSimulation}
                        className="space-y-2 rounded border border-[#263244] bg-[#121821] p-2.5"
                      >
                        <div className="text-[11px] font-semibold uppercase tracking-wide text-[#9fb0c4]">
                          Hypothetical Counterfactual Simulator (Isolated from Tender Facts)
                        </div>
                        <div className="grid gap-2 sm:grid-cols-5">
                          <Input
                            type="number"
                            step="any"
                            placeholder="Flow m3/h"
                            value={simFlow}
                            onChange={(e) => setSimFlow(e.target.value)}
                          />
                          <Input
                            type="number"
                            step="any"
                            placeholder="Head m"
                            value={simHead}
                            onChange={(e) => setSimHead(e.target.value)}
                          />
                          <Input
                            type="number"
                            step="any"
                            placeholder="Motor kW"
                            value={simMotor}
                            onChange={(e) => setSimMotor(e.target.value)}
                          />
                          <Input
                            type="number"
                            step="any"
                            placeholder="Eff %"
                            value={simEff}
                            onChange={(e) => setSimEff(e.target.value)}
                          />
                          <Input
                            type="number"
                            step="any"
                            placeholder="Density kg/m3"
                            value={simDensity}
                            onChange={(e) => setSimDensity(e.target.value)}
                          />
                        </div>
                        <div className="flex items-center justify-between gap-2">
                          <Button type="submit" size="sm" variant="secondary" disabled={counterfactual.isPending}>
                            {counterfactual.isPending ? "Simulating..." : "Run What-If Boundary"}
                          </Button>
                          <span className="text-[10px] text-[#6b7e95]">
                            Curves &amp; OEM data required for final pump selection.
                          </span>
                        </div>
                        {counterfactual.data ? (
                          <div className="space-y-1 rounded border border-[#263244] bg-[#0b0f14] p-2 text-[11px]">
                            <div className="flex items-center justify-between">
                              <Badge variant="info">{counterfactual.data.origin_kind}</Badge>
                              <Badge variant={counterfactual.data.solver_satisfiable ? "healthy" : "critical"}>
                                {counterfactual.data.solver_satisfiable ? "Feasible Boundary" : "Contradiction Remains"}
                              </Badge>
                            </div>
                            <div className="tabular-nums-engineering text-[#f3f6fa]">
                              P_hyd: {counterfactual.data.required_hydraulic_power_kw ?? "—"} kW ·
                              P_shaft: {counterfactual.data.required_shaft_power_kw ?? "—"} kW ·
                              Max Q: {counterfactual.data.max_flow_at_fixed_head_and_power_m3h ?? "—"} m3/h ·
                              Max H: {counterfactual.data.max_head_at_fixed_flow_and_power_m ?? "—"} m
                            </div>
                            <div className="text-[10px] text-[#6b7e95]">
                              {counterfactual.data.disclaimer}
                            </div>
                          </div>
                        ) : null}
                      </form>
                    </div>
                  ) : null}

                  {complianceReport.data ? (
                    <div className="space-y-3 border-t border-[#263244] pt-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="text-[11px] font-semibold uppercase tracking-wide text-[#6b7e95]">
                          Executable Commercial Compliance &amp; Bid Readiness
                        </div>
                        <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                          <Badge
                            variant={
                              complianceReport.data.overall_eligibility_status === "eligible"
                                ? "healthy"
                                : complianceReport.data.overall_eligibility_status === "ineligible"
                                ? "critical"
                                : "warning"
                            }
                          >
                            {complianceReport.data.overall_eligibility_status}
                          </Badge>
                          <Badge variant="default">
                            {complianceReport.data.satisfied_count} Satisfied ·{" "}
                            {complianceReport.data.unsatisfied_count} Unsatisfied ·{" "}
                            {complianceReport.data.unknown_count} Unknown
                          </Badge>
                          <Badge variant={complianceReport.data.open_clarifications_count > 0 ? "warning" : "healthy"}>
                            {complianceReport.data.open_clarifications_count} Open Clarifications
                          </Badge>
                        </div>
                      </div>

                      <form
                        onSubmit={handleSaveProfile}
                        className="space-y-2 rounded border border-[#263244] bg-[#121821] p-2.5"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="text-[11px] font-semibold uppercase tracking-wide text-[#9fb0c4]">
                            Isolated Manufacturer Capability Profile (Separate from Tender Facts)
                          </span>
                          <Badge variant={complianceReport.data.profile_present ? "info" : "warning"}>
                            {complianceReport.data.profile_present ? "HUMAN_REVIEW_DECISION Saved" : "No Company Profile Yet"}
                          </Badge>
                        </div>
                        <div className="grid gap-2 sm:grid-cols-3">
                          <Input
                            placeholder="Company name"
                            value={companyName}
                            onChange={(e) => setCompanyName(e.target.value)}
                          />
                          <Input
                            type="number"
                            step="any"
                            placeholder="Avg Annual Turnover (USD)"
                            value={turnoverUsd}
                            onChange={(e) => setTurnoverUsd(e.target.value)}
                          />
                          <Input
                            type="number"
                            step="any"
                            placeholder="Net Worth (USD)"
                            value={netWorthUsd}
                            onChange={(e) => setNetWorthUsd(e.target.value)}
                          />
                        </div>
                        <div className="grid gap-2 sm:grid-cols-2">
                          <Input
                            placeholder="Certifications CSV (e.g. ISO 9001, ATEX)"
                            value={certificationsCsv}
                            onChange={(e) => setCertificationsCsv(e.target.value)}
                          />
                          <Input
                            placeholder="Available Docs CSV (e.g. Integrity Pact, MAF)"
                            value={docsCsv}
                            onChange={(e) => setDocsCsv(e.target.value)}
                          />
                        </div>
                        <div className="grid gap-2 sm:grid-cols-3">
                          <Input
                            placeholder="Reference Project Name"
                            value={projName}
                            onChange={(e) => setProjName(e.target.value)}
                          />
                          <Input
                            type="number"
                            step="any"
                            placeholder="Project Value (USD)"
                            value={projValueUsd}
                            onChange={(e) => setProjValueUsd(e.target.value)}
                          />
                          <Input
                            type="number"
                            placeholder="Completion Year (e.g. 2024)"
                            value={projYear}
                            onChange={(e) => setProjYear(e.target.value)}
                          />
                        </div>
                        <div className="flex flex-wrap items-center justify-between gap-3 text-xs text-[#9fb0c4]">
                          <div className="flex flex-wrap items-center gap-4">
                            <label className="flex items-center gap-1.5">
                              <input
                                type="checkbox"
                                checked={bidSecurityReady === true}
                                onChange={(e) => setBidSecurityReady(e.target.checked)}
                              />
                              <span>EMD / Bid Security Ready</span>
                            </label>
                            <label className="flex items-center gap-1.5">
                              <input
                                type="checkbox"
                                checked={msmeExempt === true}
                                onChange={(e) => setMsmeExempt(e.target.checked)}
                              />
                              <span>MSME / Fee Exemption Eligible</span>
                            </label>
                          </div>
                          <Button type="submit" size="sm" variant="secondary" disabled={upsertProfile.isPending}>
                            {upsertProfile.isPending ? "Saving..." : "Evaluate Company Profile"}
                          </Button>
                        </div>
                      </form>

                      {complianceReport.data.missing_profile_inputs.length > 0 ? (
                        <div className="rounded border border-[#263244] bg-[#0b0f14] px-2.5 py-2 text-[11px] text-[#9fb0c4]">
                          <strong className="text-[#f3f6fa]">Missing Profile Inputs Required for Determinative Evaluation:</strong>{" "}
                          {complianceReport.data.missing_profile_inputs.join(", ")}
                        </div>
                      ) : null}

                      {complianceReport.data.commercial_conflicts.length > 0 ? (
                        <div className="space-y-1.5">
                          <div className="text-[11px] font-semibold uppercase tracking-wide text-[#f05252]">
                            Detected Commercial &amp; Deadline Conflicts
                          </div>
                          {complianceReport.data.commercial_conflicts.map((conf) => (
                            <div
                              key={String(conf.conflict_id)}
                              className="rounded border border-[#4a1e24] bg-[#1a1114] px-2.5 py-2 text-xs"
                            >
                              <div className="font-medium text-[#f3f6fa]">{String(conf.title)}</div>
                              <div className="text-[11px] text-[#9fb0c4]">{String(conf.description)}</div>
                            </div>
                          ))}
                        </div>
                      ) : null}

                      {complianceReport.data.clarifications.length > 0 ? (
                        <div className="space-y-1.5">
                          <div className="text-[11px] font-semibold uppercase tracking-wide text-[#6b7e95]">
                            Pre-Bid Clarification Register ({complianceReport.data.open_clarifications_count} open /{" "}
                            {complianceReport.data.resolved_clarifications_count} resolved)
                          </div>
                          <div className="max-h-60 space-y-1.5 overflow-y-auto pr-1">
                            {complianceReport.data.clarifications.map((clr) => (
                              <div
                                key={clr.clarification_id}
                                className="rounded border border-[#263244] bg-[#121821] px-2.5 py-2 text-xs"
                              >
                                <div className="flex flex-wrap items-center justify-between gap-2">
                                  <span className="font-medium text-[#f3f6fa]">{clr.title}</span>
                                  <div className="flex items-center gap-1.5">
                                    <Badge variant={clr.status === "resolved" ? "healthy" : clr.severity === "critical" ? "critical" : "warning"}>
                                      {clr.status === "resolved" ? "resolved" : clr.severity}
                                    </Badge>
                                    <Badge variant="default">
                                      {clr.source_document_name} · {clr.clause_ref}
                                    </Badge>
                                  </div>
                                </div>
                                <div className="mt-1 text-[11px] text-[#9fb0c4]">{clr.question_text}</div>
                                {clr.status === "resolved" ? (
                                  <div className="mt-1 text-[11px] text-[#34d399]">
                                    Resolution: {clr.resolution_notes}
                                  </div>
                                ) : (
                                  <div className="mt-1.5 flex items-center gap-2">
                                    <Input
                                      className="h-7 text-xs"
                                      placeholder="Enter vendor/client clarification notes to resolve..."
                                      value={resolutionDrafts[clr.clarification_id] ?? ""}
                                      onChange={(e) =>
                                        setResolutionDrafts((prev) => ({
                                          ...prev,
                                          [clr.clarification_id]: e.target.value,
                                        }))
                                      }
                                    />
                                    <Button
                                      type="button"
                                      size="sm"
                                      variant="secondary"
                                      disabled={
                                        resolveClarification.isPending ||
                                        !(resolutionDrafts[clr.clarification_id] ?? "").trim()
                                      }
                                      onClick={() => {
                                        const notes = (resolutionDrafts[clr.clarification_id] ?? "").trim();
                                        if (!notes) return;
                                        resolveClarification.mutate({
                                          clarificationId: clr.clarification_id,
                                          payload: {
                                            resolution_notes: notes,
                                            resolved_by: "sales-engineer",
                                          },
                                        });
                                      }}
                                    >
                                      Resolve
                                    </Button>
                                  </div>
                                )}
                              </div>
                            ))}
                          </div>
                        </div>
                      ) : null}

                      <div className="text-[10px] text-[#6b7e95]">
                        {complianceReport.data.disclaimer}
                      </div>
                    </div>
                  ) : null}

                  {hcMetrics.data ? (
                    <div className="space-y-2 border-t border-[#263244] pt-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="text-[11px] font-semibold uppercase tracking-wide text-[#6b7e95]">
                          HyperCore Engine Instrumentation &amp; Incremental Compiler ({hcMetrics.data.profile_name})
                        </div>
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Button
                            type="button"
                            size="sm"
                            variant="secondary"
                            disabled={hcIncremental.isPending}
                            onClick={() =>
                              hcIncremental.mutate({
                                profile,
                                external_data_authorized: false,
                              })
                            }
                          >
                            {hcIncremental.isPending ? "Recompiling..." : "Incremental Recompile"}
                          </Button>
                          <Button
                            type="button"
                            size="sm"
                            variant="secondary"
                            disabled={hcInvalidate.isPending}
                            onClick={() => hcInvalidate.mutate({ namespace: null })}
                          >
                            Invalidate Caches
                          </Button>
                        </div>
                      </div>
                      <div className="tabular-nums-engineering grid gap-2 text-[11px] sm:grid-cols-3">
                        <div className="rounded border border-[#263244] bg-[#121821] p-2">
                          <div className="text-[#6b7e95]">Runtime / Peak Memory</div>
                          <div className="font-semibold text-[#f3f6fa]">
                            {String(hcMetrics.data.latest_run_metrics?.total_runtime_ms ?? 0)} ms ·{" "}
                            {Math.round(
                              Number(hcMetrics.data.latest_run_metrics?.peak_memory_bytes ?? 0) / 1024
                            )}{" "}
                            KB
                          </div>
                        </div>
                        <div className="rounded border border-[#263244] bg-[#121821] p-2">
                          <div className="text-[#6b7e95]">Cache Hits / Misses</div>
                          <div className="font-semibold text-[#f3f6fa]">
                            {String(hcMetrics.data.latest_run_metrics?.cache_hits ?? 0)} hits ·{" "}
                            {String(hcMetrics.data.latest_run_metrics?.cache_misses ?? 0)} misses
                          </div>
                        </div>
                        <div className="rounded border border-[#263244] bg-[#121821] p-2">
                          <div className="text-[#6b7e95]">RAM Reserve / OCR Pages</div>
                          <div className="font-semibold text-[#f3f6fa]">
                            {String(hcMetrics.data.resource_stats?.available_memory_mb ?? "—")} MB free ·{" "}
                            {String(hcMetrics.data.latest_run_metrics?.ocr_page_count ?? 0)} OCR pgs
                          </div>
                        </div>
                      </div>

                      <form
                        onSubmit={(e) => {
                          e.preventDefault();
                          setSubmittedFtsQuery(ftsQuery.trim());
                        }}
                        className="flex items-center gap-2"
                      >
                        <Input
                          className="h-7 text-xs"
                          placeholder="SQLite FTS5 rapid search across clauses & parameters..."
                          value={ftsQuery}
                          onChange={(e) => setFtsQuery(e.target.value)}
                        />
                        <Button type="submit" size="sm" variant="secondary">
                          Search Index
                        </Button>
                      </form>

                      {hcSearch.data ? (
                        <div className="max-h-36 space-y-1 overflow-y-auto pr-1 text-[11px]">
                          {hcSearch.data.hits.map((hit) => (
                            <div
                              key={`${hit.item_kind}-${hit.item_id}`}
                              className="rounded border border-[#263244] bg-[#0b0f14] px-2 py-1"
                            >
                              <div className="flex items-center justify-between text-[#f3f6fa]">
                                <span className="font-medium">
                                  [{hit.item_kind}] {hit.title_or_param}
                                </span>
                                <span className="tabular-nums-engineering text-[#6b7e95]">
                                  bm25 {hit.bm25_score.toFixed(2)}
                                </span>
                              </div>
                              <div className="text-[#9fb0c4]">{hit.snippet}</div>
                            </div>
                          ))}
                        </div>
                      ) : null}
                    </div>
                  ) : null}
                </div>
              ) : null}
            </>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
