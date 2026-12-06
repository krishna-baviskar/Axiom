"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import {
  CheckCircle2,
  FileUp,
  Play,
  ShieldAlert,
  ShieldCheck,
  Trash2,
  XCircle,
} from "lucide-react";
import type { BatchDocumentUploadResponse, DocumentUploadResponse } from "@axiom/contracts";
import { useToast } from "@/components/providers/toast-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert } from "@/components/ui/feedback";
import { Input, Label, Select } from "@/components/ui/form-primitives";
import {
  useCreateTenderMutation,
  useDeleteDocumentMutation,
  useRuntimeSettingsQuery,
  useStartAnalysisMutation,
  useWorkspacesQuery,
} from "@/hooks/use-axiom";
import { axiomApi, AxiomApiError } from "@/lib/api-client";
import { cn } from "@/lib/utils";
import { useWorkspaceStore } from "@/stores/workspace-store";

const ALLOWED_EXT = new Set(["pdf", "xlsx", "png", "jpg", "jpeg", "txt", "zip"]);

export function UploadWizard() {
  const router = useRouter();
  const { pushToast } = useToast();
  const { activeWorkspaceId, setActiveTenderId } = useWorkspaceStore();
  const workspaces = useWorkspacesQuery();
  const runtimeSettings = useRuntimeSettingsQuery();
  const createTender = useCreateTenderMutation();

  const [step, setStep] = React.useState<1 | 2 | 3 | 4 | 5>(1);
  const [tenderTitle, setTenderTitle] = React.useState("");
  const [tenderRef, setTenderRef] = React.useState("");
  const [clientName, setClientName] = React.useState("");
  const [currency, setCurrency] = React.useState("USD");
  const [documentRole, setDocumentRole] = React.useState("unknown");

  const [selectedFiles, setSelectedFiles] = React.useState<File[]>([]);
  const [localWarnings, setLocalWarnings] = React.useState<string[]>([]);
  const [dragActive, setDragActive] = React.useState(false);

  const [createdTenderId, setCreatedTenderId] = React.useState<string | null>(null);
  const [uploadOutcome, setUploadOutcome] = React.useState<BatchDocumentUploadResponse | null>(null);
  const [uploadedDocs, setUploadedDocs] = React.useState<DocumentUploadResponse[]>([]);
  const [uploading, setUploading] = React.useState(false);
  const [uploadPct, setUploadPct] = React.useState<number>(0);
  const [uploadError, setUploadError] = React.useState<string | null>(null);
  const abortRef = React.useRef<AbortController | null>(null);

  const [profile, setProfile] = React.useState<"fast" | "balanced" | "forensic">("balanced");
  const [externalAuthorized, setExternalAuthorized] = React.useState(false);

  const deleteDocMutation = useDeleteDocumentMutation(createdTenderId ?? "");
  const startAnalysis = useStartAnalysisMutation(createdTenderId ?? "");

  React.useEffect(() => {
    if (runtimeSettings.data) {
      setProfile(runtimeSettings.data.default_profile);
      setExternalAuthorized(runtimeSettings.data.external_data_authorized_default);
    }
  }, [runtimeSettings.data]);

  const addCandidateFiles = (incoming: FileList | File[]) => {
    const warnings: string[] = [];
    const next: File[] = [...selectedFiles];
    for (const f of Array.from(incoming)) {
      const ext = f.name.split(".").pop()?.toLowerCase() ?? "";
      if (!ALLOWED_EXT.has(ext)) {
        warnings.push(`Skipped "${f.name}": unsupported extension (.${ext || "none"}).`);
        continue;
      }
      const dup = next.some((existing) => existing.name === f.name && existing.size === f.size);
      if (dup) {
        warnings.push(`Duplicate skipped in local queue: "${f.name}" (${f.size} bytes).`);
        continue;
      }
      if (f.size === 0) {
        warnings.push(`Warning: "${f.name}" is empty (0 bytes).`);
      }
      next.push(f);
    }
    setSelectedFiles(next);
    if (warnings.length > 0) setLocalWarnings(warnings);
  };

  const handleRemoveQueuedFile = (idx: number) => {
    setSelectedFiles((prev) => prev.filter((_, i) => i !== idx));
  };

  const handleUploadAndValidate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!tenderTitle.trim() || selectedFiles.length === 0) return;

    setUploading(true);
    setUploadPct(0);
    setUploadError(null);

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      let targetTenderId = createdTenderId;
      if (!targetTenderId) {
        const wsId = activeWorkspaceId ?? workspaces.data?.items[0]?.id ?? null;
        const created = await createTender.mutateAsync({
          workspace_id: wsId,
          title: tenderTitle.trim(),
          tender_reference: tenderRef.trim() || null,
          client_name: clientName.trim() || null,
          currency: currency.trim() || "USD",
          processing_profile: profile,
        });
        targetTenderId = created.id;
        setCreatedTenderId(created.id);
        setActiveTenderId(created.id);
      }

      const outcome = await axiomApi.uploadDocumentsBatchWithProgress(
        targetTenderId,
        selectedFiles,
        documentRole,
        {
          signal: controller.signal,
          onProgress: (loaded, total) => {
            setUploadPct(total > 0 ? Math.round((loaded / total) * 100) : 0);
          },
        }
      );

      setUploadOutcome(outcome);
      const listRes = await axiomApi.listDocuments(targetTenderId);
      setUploadedDocs(listRes.items);
      setStep(2);
      pushToast({
        variant: outcome.warnings.length > 0 ? "warning" : "healthy",
        title: "Documents Uploaded & Validated",
        description: `${outcome.created_documents.length} created, ${outcome.deduplicated_document_ids.length} deduplicated.`,
      });
    } catch (err) {
      const msg =
        err instanceof AxiomApiError
          ? err.message
          : err instanceof Error
          ? err.message
          : "Upload failed";
      setUploadError(msg);
      pushToast({ variant: "critical", title: "Upload Failed", description: msg });
    } finally {
      setUploading(false);
      abortRef.current = null;
    }
  };

  const handleCancelUpload = () => {
    abortRef.current?.abort();
  };

  const handleDeleteUploadedDoc = async (docId: string) => {
    if (!createdTenderId) return;
    try {
      await deleteDocMutation.mutateAsync(docId);
      setUploadedDocs((prev) => prev.filter((d) => d.id !== docId));
      pushToast({ variant: "info", title: "Document Removed", description: "Removed from pack." });
    } catch (err) {
      pushToast({
        variant: "critical",
        title: "Delete Failed",
        description: err instanceof Error ? err.message : "Could not remove document.",
      });
    }
  };

  const handleStartAnalysis = async () => {
    if (!createdTenderId) return;
    try {
      const job = await startAnalysis.mutateAsync({
        profile,
        trigger_type: "initial",
        execution_mode: "run_async",
        external_data_authorized: externalAuthorized,
      });
      pushToast({
        variant: "healthy",
        title: "Analysis Launched",
        description: `Job ${job.id.slice(0, 8)} running under '${profile}' profile.`,
      });
      router.push(`/tenders/${createdTenderId}/processing?job=${encodeURIComponent(job.id)}`);
    } catch (err) {
      pushToast({
        variant: "critical",
        title: "Failed to Start Analysis",
        description: err instanceof Error ? err.message : "Server error",
      });
    }
  };

  const stepLabels = [
    { num: 1, title: "Select Files / ZIP" },
    { num: 2, title: "Review Validated Docs" },
    { num: 3, title: "Processing Profile" },
    { num: 4, title: "Confirm AI Privacy" },
    { num: 5, title: "Start Analysis" },
  ] as const;

  const activeProvider = runtimeSettings.data?.ai_provider ?? "rules_only";

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Tender Upload &amp; Launch Wizard</h1>
        <p className="text-sm text-[var(--axiom-text-secondary)]">
          Upload multi-file packs or ZIP archives with security scanning, deduplication, and explicit AI privacy consent.
        </p>
      </div>

      {/* Stepper */}
      <div className="grid gap-2 sm:grid-cols-5">
        {stepLabels.map((item) => {
          const active = step === item.num;
          const completed = step > item.num;
          return (
            <button
              key={item.num}
              type="button"
              disabled={item.num > 1 && !createdTenderId}
              onClick={() => {
                if (item.num <= step || createdTenderId) setStep(item.num);
              }}
              className={cn(
                "flex items-center gap-2 rounded-lg border px-3 py-2 text-left text-xs transition-colors",
                active
                  ? "border-[var(--axiom-accent-primary)] bg-[var(--axiom-accent-primary-tint)] font-semibold"
                  : completed
                  ? "border-[var(--axiom-status-healthy)]/40 bg-[var(--axiom-bg-surface)] text-[var(--axiom-text-primary)]"
                  : "border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-surface)] text-[var(--axiom-text-muted)]"
              )}
            >
              <span className="tabular-nums-engineering flex h-5 w-5 shrink-0 items-center justify-center rounded-full border border-current text-[10px]">
                {item.num}
              </span>
              <span className="truncate">{item.title}</span>
            </button>
          );
        })}
      </div>

      {/* Step 1: Select Files & Metadata */}
      {step === 1 ? (
        <Card>
          <CardHeader>
            <CardTitle>Step 1 · Select Tender Documents or Archive (.zip)</CardTitle>
            <CardDescription>
              Accepted formats: PDF, XLSX spreadsheets, PNG/JPG drawings, UTF-8 TXT, or verified tender ZIP bundles.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleUploadAndValidate} className="space-y-4">
              <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
                <div className="space-y-1 lg:col-span-2">
                  <Label htmlFor="wiz-title">Tender Title *</Label>
                  <Input
                    id="wiz-title"
                    value={tenderTitle}
                    onChange={(e) => setTenderTitle(e.target.value)}
                    placeholder="e.g. Desalination Intake Pumping Package"
                    required
                  />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="wiz-ref">Tender Reference</Label>
                  <Input
                    id="wiz-ref"
                    value={tenderRef}
                    onChange={(e) => setTenderRef(e.target.value)}
                    placeholder="e.g. ITB-2026-402"
                  />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="wiz-client">Client / EPC Name</Label>
                  <Input
                    id="wiz-client"
                    value={clientName}
                    onChange={(e) => setClientName(e.target.value)}
                    placeholder="e.g. Municipal Water Board"
                  />
                </div>
              </div>

              <div className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-1">
                  <Label htmlFor="wiz-currency">Currency</Label>
                  <Input
                    id="wiz-currency"
                    value={currency}
                    onChange={(e) => setCurrency(e.target.value.toUpperCase())}
                    maxLength={12}
                  />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="wiz-role">Default Upload Document Role</Label>
                  <Select
                    id="wiz-role"
                    value={documentRole}
                    onChange={(e) => setDocumentRole(e.target.value)}
                  >
                    <option value="unknown">Auto-Detect Role During Ingestion</option>
                    <option value="technical_spec">Technical Specification</option>
                    <option value="boq_schedule">BOQ / Pump Schedule</option>
                    <option value="datasheet">Pump Datasheet</option>
                    <option value="corrigendum">Corrigendum / Addendum</option>
                    <option value="commercial_terms">Commercial &amp; Eligibility Terms</option>
                    <option value="drawing">Engineering Drawing / P&amp;ID</option>
                  </Select>
                </div>
              </div>

              {/* Dropzone */}
              <div
                onDragOver={(e) => {
                  e.preventDefault();
                  setDragActive(true);
                }}
                onDragLeave={() => setDragActive(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setDragActive(false);
                  if (e.dataTransfer.files?.length) addCandidateFiles(e.dataTransfer.files);
                }}
                className={cn(
                  "flex flex-col items-center justify-center rounded-lg border-2 border-dashed p-8 text-center transition-colors",
                  dragActive
                    ? "border-[var(--axiom-accent-secondary)] bg-[var(--axiom-accent-secondary-tint)]"
                    : "border-[var(--axiom-border-strong)] bg-[var(--axiom-bg-canvas)]"
                )}
              >
                <FileUp className="mb-2 h-8 w-8 text-[var(--axiom-accent-secondary)]" />
                <p className="text-sm font-medium">
                  Drag and drop PDFs, XLSX spreadsheets, images, or a tender ZIP archive here
                </p>
                <p className="mt-1 text-xs text-[var(--axiom-text-muted)]">
                  Magic-byte verification &amp; archive bomb/traversal checks execute automatically on upload
                </p>
                <label className="mt-4 inline-flex cursor-pointer items-center gap-2 rounded-md border border-[var(--axiom-border-strong)] bg-[var(--axiom-bg-elevated)] px-3.5 py-2 text-xs font-medium hover:bg-[var(--axiom-bg-subtle)]">
                  <span>Browse Files from Computer</span>
                  <input
                    type="file"
                    multiple
                    accept=".pdf,.xlsx,.png,.jpg,.jpeg,.txt,.zip"
                    className="sr-only"
                    onChange={(e) => {
                      if (e.target.files?.length) addCandidateFiles(e.target.files);
                      e.target.value = "";
                    }}
                  />
                </label>
              </div>

              {localWarnings.length > 0 ? (
                <Alert variant="warning" title="Local Queue Validation Warnings">
                  <ul className="list-disc pl-4 space-y-0.5">
                    {localWarnings.map((w, i) => (
                      <li key={i}>{w}</li>
                    ))}
                  </ul>
                </Alert>
              ) : null}

              {selectedFiles.length > 0 ? (
                <div className="space-y-2">
                  <div className="text-xs font-semibold text-[var(--axiom-text-secondary)]">
                    Selected Files ({selectedFiles.length})
                  </div>
                  <div className="divide-y divide-[var(--axiom-border-subtle)] rounded-md border border-[var(--axiom-border-subtle)]">
                    {selectedFiles.map((file, idx) => (
                      <div
                        key={`${file.name}-${idx}`}
                        className="flex items-center justify-between px-3 py-2 text-xs"
                      >
                        <div className="min-w-0 truncate">
                          <span className="font-medium">{file.name}</span>{" "}
                          <span className="tabular-nums-engineering text-[var(--axiom-text-muted)]">
                            ({(file.size / 1024).toFixed(1)} KB)
                          </span>
                        </div>
                        <button
                          type="button"
                          onClick={() => handleRemoveQueuedFile(idx)}
                          aria-label={`Remove ${file.name}`}
                          className="rounded p-1 text-[var(--axiom-text-muted)] hover:text-[var(--axiom-status-critical)]"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              ) : null}

              {uploading ? (
                <div className="space-y-2 rounded-md border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-elevated)] p-3">
                  <div className="flex items-center justify-between text-xs">
                    <span>Uploading &amp; verifying payloads...</span>
                    <span className="tabular-nums-engineering font-semibold">{uploadPct}%</span>
                  </div>
                  <div className="h-2 w-full overflow-hidden rounded-full bg-[var(--axiom-bg-canvas)]">
                    <div
                      className="h-full bg-[var(--axiom-accent-primary)] transition-all"
                      style={{ width: `${uploadPct}%` }}
                    />
                  </div>
                  <Button type="button" size="sm" variant="destructive" onClick={handleCancelUpload}>
                    <XCircle className="h-3.5 w-3.5" />
                    Cancel Upload
                  </Button>
                </div>
              ) : null}

              {uploadError ? (
                <Alert variant="critical" title="Backend Upload / Security Rejection">
                  {uploadError}
                </Alert>
              ) : null}

              <div className="flex justify-end gap-2">
                <Button
                  type="submit"
                  disabled={uploading || !tenderTitle.trim() || selectedFiles.length === 0}
                >
                  {uploading ? "Uploading…" : "Upload & Validate Documents"}
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      ) : null}

      {/* Step 2: Review Validated Documents */}
      {step === 2 ? (
        <Card>
          <CardHeader>
            <CardTitle>Step 2 · Review Backend-Validated Documents</CardTitle>
            <CardDescription>
              Inspect detected MIME types, SHA-256 deduplication, archive member expansion, and remove unwanted documents.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {uploadOutcome && uploadOutcome.warnings.length > 0 ? (
              <Alert variant="warning" title="Ingestion Warnings">
                <ul className="list-disc pl-4 space-y-0.5">
                  {uploadOutcome.warnings.map((w, i) => (
                    <li key={i}>{w}</li>
                  ))}
                </ul>
              </Alert>
            ) : null}

            {uploadOutcome && uploadOutcome.skipped_entries.length > 0 ? (
              <Alert variant="warning" title="Skipped Unsafe or Duplicate Archive Entries">
                <ul className="list-disc pl-4 space-y-0.5">
                  {uploadOutcome.skipped_entries.map((s, i) => (
                    <li key={i}>
                      {s.entry}: {s.reason}
                    </li>
                  ))}
                </ul>
              </Alert>
            ) : null}

            {uploadOutcome && uploadOutcome.deduplicated_document_ids.length > 0 ? (
              <Alert variant="info" title="SHA-256 Duplicate Detection">
                {uploadOutcome.deduplicated_document_ids.length} identical file(s) already present in this tender were linked without creating duplicate rows.
              </Alert>
            ) : null}

            <div className="divide-y divide-[var(--axiom-border-subtle)] rounded-md border border-[var(--axiom-border-subtle)]">
              {uploadedDocs.map((doc) => (
                <div key={doc.id} className="flex flex-wrap items-center justify-between gap-3 p-3 text-xs">
                  <div className="min-w-0">
                    <div className="font-semibold">{doc.original_filename}</div>
                    <div className="tabular-nums-engineering text-[11px] text-[var(--axiom-text-muted)]">
                      {doc.detected_type.toUpperCase()} · {doc.mime_type} · {(doc.byte_size / 1024).toFixed(1)} KB · Role: {doc.document_role}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge variant="healthy">{doc.status}</Badge>
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={deleteDocMutation.isPending}
                      onClick={() => void handleDeleteUploadedDoc(doc.id)}
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                      Remove
                    </Button>
                  </div>
                </div>
              ))}
            </div>

            <div className="flex justify-between">
              <Button variant="outline" onClick={() => setStep(1)}>
                Back / Add More Files
              </Button>
              <Button disabled={uploadedDocs.length === 0} onClick={() => setStep(3)}>
                Continue to Processing Profile
              </Button>
            </div>
          </CardContent>
        </Card>
      ) : null}

      {/* Step 3: Processing Profile */}
      {step === 3 ? (
        <Card>
          <CardHeader>
            <CardTitle>Step 3 · Choose HyperCore Processing Profile</CardTitle>
            <CardDescription>
              All three profiles enforce Zero-Loss fragment accounting while adapting OCR escalation DPI and parallelism.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid gap-4 md:grid-cols-3">
              {[
                {
                  id: "fast" as const,
                  title: "Fast",
                  detail: "Aggressive native-text skip + base 150 DPI OCR; ideal for clean digital PDFs & schedules.",
                },
                {
                  id: "balanced" as const,
                  title: "Balanced",
                  detail: "Default industrial setting: selective 300 DPI escalation on blurry cells + full Z3 proofs.",
                },
                {
                  id: "forensic" as const,
                  title: "Forensic",
                  detail: "Maximum multi-resolution OCR escalation + strict mandatory verification audits.",
                },
              ].map((opt) => {
                const selected = profile === opt.id;
                return (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => setProfile(opt.id)}
                    className={cn(
                      "rounded-lg border p-4 text-left transition-colors",
                      selected
                        ? "border-[var(--axiom-accent-primary)] bg-[var(--axiom-accent-primary-tint)]"
                        : "border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-canvas)] hover:bg-[var(--axiom-bg-elevated)]"
                    )}
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-sm font-semibold">{opt.title}</span>
                      {selected ? <CheckCircle2 className="h-4 w-4 text-[var(--axiom-accent-primary)]" /> : null}
                    </div>
                    <p className="mt-2 text-xs text-[var(--axiom-text-secondary)]">{opt.detail}</p>
                  </button>
                );
              })}
            </div>
            <div className="flex justify-between">
              <Button variant="outline" onClick={() => setStep(2)}>
                Back
              </Button>
              <Button onClick={() => setStep(4)}>Continue to Privacy Confirmation</Button>
            </div>
          </CardContent>
        </Card>
      ) : null}

      {/* Step 4: Confirm Local vs External Processing */}
      {step === 4 ? (
        <Card>
          <CardHeader>
            <CardTitle>Step 4 · Confirm Processing Boundary &amp; AI Privacy Mode</CardTitle>
            <CardDescription>
              Configured runtime provider:{" "}
              <strong className="text-[var(--axiom-text-primary)]">{activeProvider}</strong>.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid gap-4 md:grid-cols-2">
              <button
                type="button"
                onClick={() => setExternalAuthorized(false)}
                className={cn(
                  "rounded-lg border p-4 text-left",
                  !externalAuthorized
                    ? "border-[var(--axiom-status-healthy)] bg-[var(--axiom-status-healthy-tint)]"
                    : "border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-canvas)]"
                )}
              >
                <div className="flex items-center gap-2 text-sm font-semibold">
                  <ShieldCheck className="h-4 w-4 text-[var(--axiom-status-healthy)]" />
                  Strict Local Execution Only (Default)
                </div>
                <p className="mt-2 text-xs text-[var(--axiom-text-secondary)]">
                  Tender fragments never leave this host. External AI calls remain blocked even if configured in Settings.
                </p>
              </button>

              <button
                type="button"
                onClick={() => setExternalAuthorized(true)}
                className={cn(
                  "rounded-lg border p-4 text-left",
                  externalAuthorized
                    ? "border-[var(--axiom-status-warning)] bg-[var(--axiom-status-warning-tint)]"
                    : "border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-canvas)]"
                )}
              >
                <div className="flex items-center gap-2 text-sm font-semibold">
                  <ShieldAlert className="h-4 w-4 text-[var(--axiom-status-warning)]" />
                  Authorize External Semantic Escalation
                </div>
                <p className="mt-2 text-xs text-[var(--axiom-text-secondary)]">
                  Permits ambiguous clauses to escalate to the configured external provider if{" "}
                  <code>openai</code> or <code>gemini</code> is active and reachable.
                </p>
              </button>
            </div>
            <div className="flex justify-between">
              <Button variant="outline" onClick={() => setStep(3)}>
                Back
              </Button>
              <Button onClick={() => setStep(5)}>Review Launch Summary</Button>
            </div>
          </CardContent>
        </Card>
      ) : null}

      {/* Step 5: Launch */}
      {step === 5 ? (
        <Card>
          <CardHeader>
            <CardTitle>Step 5 · Ready to Compile Tender Intelligence</CardTitle>
            <CardDescription>
              Verify launch configuration before starting background Zero-Loss compilation.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid gap-3 rounded-lg border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-canvas)] p-4 text-xs sm:grid-cols-2">
              <div>
                <span className="text-[var(--axiom-text-muted)]">Tender Title:</span>{" "}
                <strong>{tenderTitle}</strong>
              </div>
              <div>
                <span className="text-[var(--axiom-text-muted)]">Validated Documents:</span>{" "}
                <strong className="tabular-nums-engineering">{uploadedDocs.length}</strong>
              </div>
              <div>
                <span className="text-[var(--axiom-text-muted)]">HyperCore Profile:</span>{" "}
                <strong className="uppercase">{profile}</strong>
              </div>
              <div>
                <span className="text-[var(--axiom-text-muted)]">Privacy Mode:</span>{" "}
                <strong>
                  {externalAuthorized ? "External Escalation Authorized" : "Strict Local Only"}
                </strong>
              </div>
            </div>

            <div className="flex justify-between">
              <Button variant="outline" onClick={() => setStep(4)}>
                Back
              </Button>
              <Button disabled={startAnalysis.isPending} onClick={() => void handleStartAnalysis()}>
                <Play className="h-4 w-4" />
                {startAnalysis.isPending ? "Launching Background Pipeline…" : "Start Tender Analysis"}
              </Button>
            </div>
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
