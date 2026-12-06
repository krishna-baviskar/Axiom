"use client";

import * as React from "react";
import { KeyRound, Moon, PlugZap, Save, ScrollText, ShieldCheck, Sun, Trash2 } from "lucide-react";
import type { OllamaTestResponse, RuntimeSettingsResponse } from "@axiom/contracts";
import { SettingsSubnav } from "@/features/ai-gateway/settings-subnav";
import { useAxiomTheme } from "@/components/providers/theme-provider";
import { useToast } from "@/components/providers/toast-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert } from "@/components/ui/feedback";
import { Input, Label, Select } from "@/components/ui/form-primitives";
import { PanelLoadingSkeleton } from "@/components/common/loading-states";
import { usePageContext } from "@/features/copilot/hooks/use-page-context";
import {
  useAuditEventsQuery,
  useDeleteCredentialMutation,
  usePrivacyCleanupMutation,
  usePrivacyDisclosureQuery,
  useRuntimeSettingsQuery,
  useUpdateRuntimeSettingsMutation,
} from "@/hooks/use-axiom";
import { axiomApi } from "@/lib/api-client";

export function SettingsView() {
  const { pushToast } = useToast();
  const { theme, setTheme } = useAxiomTheme();
  const settingsQuery = useRuntimeSettingsQuery();
  const updateMutation = useUpdateRuntimeSettingsMutation();
  const deleteCredMutation = useDeleteCredentialMutation();
  const disclosureQuery = usePrivacyDisclosureQuery();
  const cleanupMutation = usePrivacyCleanupMutation();
  const auditQuery = useAuditEventsQuery();

  const [aiProvider, setAiProvider] = React.useState<RuntimeSettingsResponse["ai_provider"]>("rules_only");
  usePageContext({
    pageType: "settings",
    activeFilters: { aiProvider },
  });
  const [aiModel, setAiModel] = React.useState("");
  const [ollamaEndpoint, setOllamaEndpoint] = React.useState("");
  const [openaiBaseUrl, setOpenaiBaseUrl] = React.useState("");
  const [openaiKeyInput, setOpenaiKeyInput] = React.useState("");
  const [geminiKeyInput, setGeminiKeyInput] = React.useState("");

  const [aiTokenBudget, setAiTokenBudget] = React.useState("120000");
  const [workerConcurrency, setWorkerConcurrency] = React.useState("4");
  const [timeoutSec, setTimeoutSec] = React.useState("300");

  const [ocrEnabled, setOcrEnabled] = React.useState(true);
  const [ocrLanguages, setOcrLanguages] = React.useState("en");
  const [ocrDpiBase, setOcrDpiBase] = React.useState("150");
  const [ocrDpiForensic, setOcrDpiForensic] = React.useState("300");

  const [defaultProfile, setDefaultProfile] = React.useState<"fast" | "balanced" | "forensic">("balanced");
  const [privacyMode, setPrivacyMode] = React.useState<"local_strict" | "authorized_escalation">("local_strict");
  const [retentionDays, setRetentionDays] = React.useState("90");
  const [externalAuthDefault, setExternalAuthDefault] = React.useState(false);
  const [exportFormat, setExportFormat] = React.useState<"excel" | "pdf" | "json">("excel");

  const [testingOllama, setTestingOllama] = React.useState(false);
  const [ollamaResult, setOllamaResult] = React.useState<OllamaTestResponse | null>(null);

  React.useEffect(() => {
    const s = settingsQuery.data;
    if (!s) return;
    setAiProvider(s.ai_provider);
    setAiModel(s.ai_model);
    setOllamaEndpoint(s.ollama_endpoint);
    setOpenaiBaseUrl(s.openai_base_url);
    setAiTokenBudget(String(s.ai_token_budget));
    setWorkerConcurrency(String(s.worker_concurrency));
    setTimeoutSec(String(s.processing_timeout_seconds));
    setOcrEnabled(s.ocr_enabled);
    setOcrLanguages(s.ocr_languages);
    setOcrDpiBase(String(s.ocr_dpi_base));
    setOcrDpiForensic(String(s.ocr_dpi_forensic));
    setDefaultProfile(s.default_profile);
    setPrivacyMode(s.privacy_mode);
    setRetentionDays(String(s.retention_days));
    setExternalAuthDefault(s.external_data_authorized_default);
    setExportFormat(s.export_default_format);
  }, [settingsQuery.data]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await updateMutation.mutateAsync({
        ai_provider: aiProvider,
        ai_model: aiModel.trim(),
        ollama_endpoint: ollamaEndpoint.trim(),
        openai_base_url: openaiBaseUrl.trim(),
        openai_api_key: openaiKeyInput.trim() || undefined,
        gemini_api_key: geminiKeyInput.trim() || undefined,
        clear_openai_api_key: false,
        clear_gemini_api_key: false,
        ai_token_budget: Number(aiTokenBudget) || 120000,
        worker_concurrency: Number(workerConcurrency) || 4,
        processing_timeout_seconds: Number(timeoutSec) || 300,
        ocr_enabled: ocrEnabled,
        ocr_languages: ocrLanguages.trim() || "en",
        ocr_dpi_base: Number(ocrDpiBase) || 150,
        ocr_dpi_forensic: Number(ocrDpiForensic) || 300,
        default_profile: defaultProfile,
        retention_days: Number(retentionDays) || 90,
        privacy_mode: privacyMode,
        external_data_authorized_default: externalAuthDefault,
        theme_preference: theme,
        export_default_format: exportFormat,
      });
      setOpenaiKeyInput("");
      setGeminiKeyInput("");
      pushToast({
        variant: "healthy",
        title: "Runtime Settings Saved",
        description: "Preferences updated and API secrets stored strictly server-side.",
      });
    } catch (err) {
      pushToast({
        variant: "critical",
        title: "Settings Validation Error",
        description: err instanceof Error ? err.message : "Failed saving settings.",
      });
    }
  };

  const handleTestOllama = async () => {
    setTestingOllama(true);
    try {
      const res = await axiomApi.testOllamaConnection({
        endpoint: ollamaEndpoint.trim() || undefined,
        model: aiModel.trim() || undefined,
      });
      setOllamaResult(res);
      pushToast({
        variant: res.reachable ? "healthy" : "warning",
        title: res.reachable ? "Ollama Reachable" : "Ollama Unreachable",
        description: res.detail,
      });
    } finally {
      setTestingOllama(false);
    }
  };

  if (settingsQuery.isLoading) return <PanelLoadingSkeleton rows={6} />;

  const s = settingsQuery.data;

  return (
    <div className="space-y-6">
      <SettingsSubnav />
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Workspace &amp; Engine Settings</h1>
          <p className="text-sm text-[var(--axiom-text-secondary)]">
            Configure runtime model providers, write-only credentials, OCR resolution, budgets, and privacy controls.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button
            type="button"
            variant={theme === "dark" ? "default" : "outline"}
            size="sm"
            onClick={() => setTheme("dark")}
          >
            <Moon className="h-3.5 w-3.5" />
            Dark
          </Button>
          <Button
            type="button"
            variant={theme === "light" ? "default" : "outline"}
            size="sm"
            onClick={() => setTheme("light")}
          >
            <Sun className="h-3.5 w-3.5" />
            Light
          </Button>
        </div>
      </div>

      <form onSubmit={handleSave} className="space-y-6">
        {/* Provider & Write-Only Secrets */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <KeyRound className="h-4 w-4 text-[var(--axiom-accent-secondary)]" />
              AI Runtime Provider &amp; Server-Side Credentials
            </CardTitle>
            <CardDescription>
              API keys are stored write-only in confined backend storage and are never returned to the browser.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              <div className="space-y-1">
                <Label htmlFor="set-provider">Runtime Provider</Label>
                <Select
                  id="set-provider"
                  value={aiProvider}
                  onChange={(e) =>
                    setAiProvider(e.target.value as RuntimeSettingsResponse["ai_provider"])
                  }
                >
                  <option value="rules_only">rules_only (100% Deterministic Local)</option>
                  <option value="ollama">ollama (Local LLM Server)</option>
                  <option value="ollama_local">ollama_local (Local LLM Server)</option>
                  <option value="ollama_cloud">ollama_cloud (Ollama Cloud API)</option>
                  <option value="openrouter">openrouter (OpenRouter Gateway)</option>
                  <option value="opencode_zen">opencode_zen (OpenCode Zen)</option>
                  <option value="openai">openai (OpenAI-Compatible API)</option>
                  <option value="openai_compatible">openai_compatible (Custom OpenAI API)</option>
                  <option value="gemini">gemini (Google Gemini API)</option>
                </Select>
              </div>
              <div className="space-y-1">
                <Label htmlFor="set-model">Model Identifier</Label>
                <Input id="set-model" value={aiModel} onChange={(e) => setAiModel(e.target.value)} />
              </div>
              <div className="space-y-1">
                <Label htmlFor="set-ollama">Ollama Endpoint</Label>
                <div className="flex gap-2">
                  <Input
                    id="set-ollama"
                    value={ollamaEndpoint}
                    onChange={(e) => setOllamaEndpoint(e.target.value)}
                  />
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    disabled={testingOllama}
                    onClick={() => void handleTestOllama()}
                  >
                    <PlugZap className="h-3.5 w-3.5" />
                    {testingOllama ? "Testing…" : "Test Ollama"}
                  </Button>
                </div>
              </div>
            </div>

            {ollamaResult ? (
              <Alert
                variant={ollamaResult.reachable ? "healthy" : "warning"}
                title={`Ollama Probe (${ollamaResult.endpoint})`}
              >
                <p>{ollamaResult.detail}</p>
                {(ollamaResult.discovered_models ?? []).length > 0 ? (
                  <div className="mt-2 flex flex-wrap gap-1">
                    {(ollamaResult.discovered_models ?? []).map((mod) => (
                      <button
                        key={mod}
                        type="button"
                        onClick={() => setAiModel(mod)}
                        className="rounded border border-[var(--axiom-border-strong)] px-2 py-0.5 text-[11px] hover:bg-[var(--axiom-bg-elevated)]"
                      >
                        Use {mod}
                      </button>
                    ))}
                  </div>
                ) : null}
              </Alert>
            ) : null}

            <div className="grid gap-4 sm:grid-cols-3">
              <div className="space-y-1">
                <Label htmlFor="set-openai-base">OpenAI-Compatible Base URL</Label>
                <Input
                  id="set-openai-base"
                  value={openaiBaseUrl}
                  onChange={(e) => setOpenaiBaseUrl(e.target.value)}
                />
              </div>
              <div className="space-y-1">
                <div className="flex items-center justify-between">
                  <Label htmlFor="set-openai-key">OpenAI API Key (Write-Only)</Label>
                  <Badge variant={s?.openai_api_key_configured ? "healthy" : "default"}>
                    {s?.openai_api_key_configured ? "Configured Server-Side" : "Not Set"}
                  </Badge>
                </div>
                <div className="flex gap-1.5">
                  <Input
                    id="set-openai-key"
                    type="password"
                    autoComplete="off"
                    placeholder={s?.openai_api_key_configured ? "•••••••• (unchanged)" : "sk-..."}
                    value={openaiKeyInput}
                    onChange={(e) => setOpenaiKeyInput(e.target.value)}
                  />
                  {s?.openai_api_key_configured ? (
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      disabled={deleteCredMutation.isPending}
                      onClick={() =>
                        void deleteCredMutation.mutateAsync("openai").then(() =>
                          pushToast({
                            variant: "healthy",
                            title: "OpenAI Credential Deleted",
                            description: "Removed encrypted server-side credential.",
                          })
                        )
                      }
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                      Delete
                    </Button>
                  ) : null}
                </div>
              </div>
              <div className="space-y-1">
                <div className="flex items-center justify-between">
                  <Label htmlFor="set-gemini-key">Gemini API Key (Write-Only)</Label>
                  <Badge variant={s?.gemini_api_key_configured ? "healthy" : "default"}>
                    {s?.gemini_api_key_configured ? "Configured Server-Side" : "Not Set"}
                  </Badge>
                </div>
                <div className="flex gap-1.5">
                  <Input
                    id="set-gemini-key"
                    type="password"
                    autoComplete="off"
                    placeholder={s?.gemini_api_key_configured ? "•••••••• (unchanged)" : "AIza..."}
                    value={geminiKeyInput}
                    onChange={(e) => setGeminiKeyInput(e.target.value)}
                  />
                  {s?.gemini_api_key_configured ? (
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      disabled={deleteCredMutation.isPending}
                      onClick={() =>
                        void deleteCredMutation.mutateAsync("gemini").then(() =>
                          pushToast({
                            variant: "healthy",
                            title: "Gemini Credential Deleted",
                            description: "Removed encrypted server-side credential.",
                          })
                        )
                      }
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                      Delete
                    </Button>
                  ) : null}
                </div>
              </div>
            </div>
          </CardContent>
        </Card>

        {/* OCR, Budgets, Workers & Governance */}
        <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">OCR &amp; Execution Resource Budgets</CardTitle>
            </CardHeader>
            <CardContent className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1">
                <Label htmlFor="set-ocr-enabled">Adaptive OCR Enabled</Label>
                <Select
                  id="set-ocr-enabled"
                  value={ocrEnabled ? "true" : "false"}
                  onChange={(e) => setOcrEnabled(e.target.value === "true")}
                >
                  <option value="true">Enabled (Native Skip + Escalation)</option>
                  <option value="false">Disabled (Native Text Only)</option>
                </Select>
              </div>
              <div className="space-y-1">
                <Label htmlFor="set-ocr-lang">OCR Languages</Label>
                <Input id="set-ocr-lang" value={ocrLanguages} onChange={(e) => setOcrLanguages(e.target.value)} />
              </div>
              <div className="space-y-1">
                <Label htmlFor="set-dpi-base">Base OCR DPI</Label>
                <Input id="set-dpi-base" type="number" value={ocrDpiBase} onChange={(e) => setOcrDpiBase(e.target.value)} />
              </div>
              <div className="space-y-1">
                <Label htmlFor="set-dpi-forensic">Forensic Escalated DPI</Label>
                <Input id="set-dpi-forensic" type="number" value={ocrDpiForensic} onChange={(e) => setOcrDpiForensic(e.target.value)} />
              </div>
              <div className="space-y-1">
                <Label htmlFor="set-budget">AI Token Budget / Run</Label>
                <Input id="set-budget" type="number" value={aiTokenBudget} onChange={(e) => setAiTokenBudget(e.target.value)} />
              </div>
              <div className="space-y-1">
                <Label htmlFor="set-workers">Max Worker Threads</Label>
                <Input id="set-workers" type="number" min="1" max="64" value={workerConcurrency} onChange={(e) => setWorkerConcurrency(e.target.value)} />
              </div>
              <div className="space-y-1">
                <Label htmlFor="set-timeout">Processing Timeout (sec)</Label>
                <Input id="set-timeout" type="number" value={timeoutSec} onChange={(e) => setTimeoutSec(e.target.value)} />
              </div>
              <div className="space-y-1">
                <Label htmlFor="set-profile">Default Execution Profile</Label>
                <Select
                  id="set-profile"
                  value={defaultProfile}
                  onChange={(e) =>
                    setDefaultProfile(e.target.value as "fast" | "balanced" | "forensic")
                  }
                >
                  <option value="fast">Fast</option>
                  <option value="balanced">Balanced</option>
                  <option value="forensic">Forensic</option>
                </Select>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <ShieldCheck className="h-4 w-4 text-[var(--axiom-status-healthy)]" />
                Privacy Mode, Retention &amp; Exports
              </CardTitle>
            </CardHeader>
            <CardContent className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1 sm:col-span-2">
                <Label htmlFor="set-privacy">Data Privacy Boundary</Label>
                <Select
                  id="set-privacy"
                  value={privacyMode}
                  onChange={(e) =>
                    setPrivacyMode(e.target.value as "local_strict" | "authorized_escalation")
                  }
                >
                  <option value="local_strict">Strict Local Execution (Never share external data)</option>
                  <option value="authorized_escalation">Allow Explicit Per-Run External Escalation</option>
                </Select>
              </div>
              <div className="space-y-1">
                <Label htmlFor="set-retention">Data Retention (Days)</Label>
                <Input id="set-retention" type="number" value={retentionDays} onChange={(e) => setRetentionDays(e.target.value)} />
              </div>
              <div className="space-y-1">
                <Label htmlFor="set-export-fmt">Default Export Format</Label>
                <Select
                  id="set-export-fmt"
                  value={exportFormat}
                  onChange={(e) => setExportFormat(e.target.value as "excel" | "pdf" | "json")}
                >
                  <option value="excel">Styled Excel (.xlsx)</option>
                  <option value="pdf">Executive PDF (.pdf)</option>
                  <option value="json">Canonical JSON (.json)</option>
                </Select>
              </div>
              <div className="space-y-1 sm:col-span-2">
                <label className="flex items-center gap-2 text-xs font-medium cursor-pointer pt-1">
                  <input
                    type="checkbox"
                    checked={externalAuthDefault}
                    onChange={(e) => setExternalAuthDefault(e.target.checked)}
                    className="h-4 w-4 accent-[var(--axiom-accent-primary)]"
                  />
                  Default external AI escalation consent ON in Upload Wizard
                </label>
              </div>
            </CardContent>
          </Card>
        </div>

        <div className="flex justify-end">
          <Button type="submit" disabled={updateMutation.isPending}>
            <Save className="h-4 w-4" />
            {updateMutation.isPending ? "Saving Runtime Configuration…" : "Save Runtime Settings"}
          </Button>
        </div>
      </form>

      {/* Explicit Data-Leaving-Machine Disclosure & Cleanup Controls */}
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <ShieldCheck className="h-4 w-4 text-[var(--axiom-accent-secondary)]" />
              Data Boundary &amp; Outbound Transfer Disclosure
            </CardTitle>
            <CardDescription>
              Transparent inventory of local-only artifacts vs external AI transfer conditions.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            {disclosureQuery.data ? (
              <>
                <div className="flex items-center justify-between">
                  <span className="text-[var(--axiom-text-secondary)]">External Data Transfer Possible</span>
                  <Badge variant={disclosureQuery.data.external_data_leaving_machine ? "warning" : "healthy"}>
                    {disclosureQuery.data.external_data_leaving_machine ? "When Authorized Per-Run" : "Zero Outbound Transfer"}
                  </Badge>
                </div>
                <p className="rounded border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-canvas)] p-2.5 text-[var(--axiom-text-secondary)]">
                  {disclosureQuery.data.external_transfer_conditions}
                </p>
                <div className="space-y-1">
                  <div className="font-semibold text-[var(--axiom-text-muted)] uppercase text-[10px]">
                    Always Strictly Local
                  </div>
                  <ul className="list-disc pl-4 space-y-0.5 text-[var(--axiom-text-secondary)]">
                    {(disclosureQuery.data.local_only_components ?? []).map((item) => (
                      <li key={item}>{item}</li>
                    ))}
                  </ul>
                </div>
              </>
            ) : (
              <p className="text-[var(--axiom-text-muted)]">Disclosure telemetry loading or restricted.</p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Cache, Retention &amp; Quarantine Hygiene</CardTitle>
            <CardDescription>
              Purge HyperCore caches, expired sessions, stale temp folders, or tenders past {retentionDays} day(s).
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            <div className="flex flex-wrap gap-2">
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={cleanupMutation.isPending}
                onClick={() =>
                  void cleanupMutation
                    .mutateAsync({
                      purge_caches: true,
                      purge_expired_sessions: true,
                      purge_abandoned_uploads: true,
                      enforce_retention: false,
                      purge_quarantine: false,
                      dry_run: false,
                    })
                    .then((res) =>
                      pushToast({
                        variant: "healthy",
                        title: "Privacy Cleanup Completed",
                        description: `Cleared ${res.removed_cache_entries} cache entry(ies), ${res.removed_abandoned_tenders} abandoned pack(s), and ${res.removed_sessions} expired session(s).`,
                      })
                    )
                }
              >
                <Trash2 className="h-3.5 w-3.5" />
                Clean Caches &amp; Abandoned Drafts
              </Button>
              <Button
                type="button"
                size="sm"
                variant="destructive"
                disabled={cleanupMutation.isPending}
                onClick={() =>
                  void cleanupMutation
                    .mutateAsync({
                      purge_caches: true,
                      purge_expired_sessions: true,
                      purge_abandoned_uploads: true,
                      enforce_retention: true,
                      purge_quarantine: true,
                      dry_run: false,
                    })
                    .then((res) =>
                      pushToast({
                        variant: "healthy",
                        title: "Retention Policy Applied",
                        description: `Purged ${res.removed_expired_tenders} retention-expired tender(s) and ${res.removed_quarantine_files} quarantine file(s).`,
                      })
                    )
                }
              >
                <Trash2 className="h-3.5 w-3.5" />
                Enforce {retentionDays}-Day Retention Purge
              </Button>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Redacted Security & Privacy Audit Trail */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <ScrollText className="h-4 w-4 text-[var(--axiom-accent-secondary)]" />
            Security &amp; Privacy Audit Events
          </CardTitle>
          <CardDescription>
            Workspace-scoped, secret-redacted audit trail across auth, uploads, deletions, settings, and exports.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {(auditQuery.data?.items ?? []).length === 0 ? (
            <p className="py-3 text-xs text-[var(--axiom-text-muted)]">No audit events recorded yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-[var(--axiom-border-subtle)] text-[var(--axiom-text-muted)]">
                  <tr>
                    <th className="py-2 pr-3 font-semibold">Event</th>
                    <th className="py-2 pr-3 font-semibold">Outcome</th>
                    <th className="py-2 pr-3 font-semibold">Actor</th>
                    <th className="py-2 pr-3 font-semibold">Resource</th>
                    <th className="py-2 font-semibold">Timestamp</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--axiom-border-subtle)]">
                  {(auditQuery.data?.items ?? []).slice(0, 15).map((ev) => (
                    <tr key={ev.id}>
                      <td className="py-2 pr-3 font-mono text-[11px]">{ev.event_type}</td>
                      <td className="py-2 pr-3">
                        <Badge variant={ev.outcome === "success" ? "healthy" : "critical"}>
                          {ev.outcome}
                        </Badge>
                      </td>
                      <td className="py-2 pr-3 text-[var(--axiom-text-secondary)]">
                        {ev.actor_email || "local-single-user"}
                      </td>
                      <td className="py-2 pr-3 text-[var(--axiom-text-secondary)]">
                        {ev.resource_type || "—"} {ev.resource_id ? `(${ev.resource_id.slice(0, 8)})` : ""}
                      </td>
                      <td className="tabular-nums-engineering py-2 text-[var(--axiom-text-muted)]">
                        {new Date(ev.created_at).toLocaleString()}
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
