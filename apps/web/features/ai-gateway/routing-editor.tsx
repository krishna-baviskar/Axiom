"use client";

import * as React from "react";
import { AlertTriangle, CheckCircle2, Save } from "lucide-react";
import type {
  AIProviderId,
  RoutingPresetProfile,
  TaskRoutingAssignment,
} from "@axiom/contracts";
import { useToast } from "@/components/providers/toast-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert } from "@/components/ui/feedback";
import { Input, Select } from "@/components/ui/form-primitives";
import { PanelLoadingSkeleton } from "@/components/common/loading-states";
import {
  useAIProvidersQuery,
  useAIRoutingQuery,
  useUpdateAIRoutingMutation,
} from "@/hooks/use-axiom";
import { useWorkspaceStore } from "@/stores/workspace-store";
import { SettingsSubnav } from "@/features/ai-gateway/settings-subnav";

const PRESETS: Array<{ id: RoutingPresetProfile; label: string; subtitle: string }> = [
  { id: "local_private", label: "Local Private", subtitle: "Zero external transmission (Ollama local)" },
  { id: "free_cloud", label: "Free Cloud", subtitle: "OpenRouter verified $0 models when consented" },
  { id: "balanced", label: "Balanced", subtitle: "Local-first with cost-aware cloud escalation" },
  { id: "high_accuracy", label: "High Accuracy", subtitle: "Frontier models + independent challenger" },
  { id: "custom", label: "Custom", subtitle: "Manual per-task provider/model control" },
];

export function RoutingEditorView() {
  const { pushToast } = useToast();
  const { activeWorkspaceId } = useWorkspaceStore();
  const wsId = activeWorkspaceId ?? undefined;

  const routingQuery = useAIRoutingQuery(wsId);
  const providersQuery = useAIProvidersQuery(wsId);
  const updateRouting = useUpdateAIRoutingMutation(wsId);

  const [draftAssignments, setDraftAssignments] = React.useState<
    Record<string, TaskRoutingAssignment>
  >({});

  React.useEffect(() => {
    if (routingQuery.data?.policy?.task_assignments) {
      setDraftAssignments(routingQuery.data.policy.task_assignments);
    }
  }, [routingQuery.data]);

  if (routingQuery.isLoading || providersQuery.isLoading) {
    return (
      <div className="space-y-4">
        <SettingsSubnav />
        <PanelLoadingSkeleton rows={6} />
      </div>
    );
  }

  if (routingQuery.isError || !routingQuery.data) {
    return (
      <div className="space-y-4">
        <SettingsSubnav />
        <Alert variant="critical" title="Routing Configuration Unavailable">
          Failed loading AI task routing assignments.
        </Alert>
      </div>
    );
  }

  const { policy } = routingQuery.data;
  const warnings = routingQuery.data.warnings ?? [];
  const task_catalog = routingQuery.data.task_catalog ?? [];
  const providers = providersQuery.data?.providers ?? [];

  const updateRow = (
    taskKey: string,
    patch: Partial<TaskRoutingAssignment>
  ) => {
    setDraftAssignments((prev) => {
      const existing = prev[taskKey];
      if (!existing) return prev;
      return {
        ...prev,
        [taskKey]: { ...existing, ...patch },
      };
    });
  };

  const handleApplyPreset = async (preset: RoutingPresetProfile) => {
    if (preset === "custom") return;
    await updateRouting.mutateAsync({ apply_preset: preset });
    pushToast({
      variant: preset === "local_private" ? "healthy" : "info",
      title: `Preset Applied: ${preset.replaceAll("_", " ")}`,
      description: "Task routing assignments updated.",
    });
  };

  const handleSaveMatrix = async () => {
    await updateRouting.mutateAsync({
      preset_profile: "custom",
      task_assignments: draftAssignments,
    });
    pushToast({
      variant: "healthy",
      title: "Model Routing Saved",
      description: `All ${task_catalog.length} AXIOM intelligence task assignments saved to workspace policy.`,
    });
  };

  return (
    <div className="space-y-6">
      <SettingsSubnav />

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Routing Preset Profiles</CardTitle>
          <CardDescription>
            Choose an engineering privacy/cost preset or customize individual intelligence tasks below.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap gap-2">
          {PRESETS.map((p) => {
            const active = policy.preset_profile === p.id;
            return (
              <Button
                key={p.id}
                type="button"
                size="sm"
                variant={active ? "default" : "secondary"}
                onClick={() => void handleApplyPreset(p.id)}
                disabled={p.id === "custom" || updateRouting.isPending}
                title={p.subtitle}
              >
                {active ? <CheckCircle2 className="h-3.5 w-3.5" /> : null}
                {p.label}
              </Button>
            );
          })}
        </CardContent>
      </Card>

      {warnings.length > 0 ? (
        <Alert variant="warning" title="Model Compatibility &amp; Privacy Warnings">
          <ul className="list-disc pl-4 text-xs space-y-1">
            {warnings.map((w, idx) => (
              <li key={idx}>{w}</li>
            ))}
          </ul>
        </Alert>
      ) : null}

      <Card>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
          <div>
            <CardTitle className="text-base">AXIOM Task-to-Model Assignment Matrix</CardTitle>
            <CardDescription>
              Deterministic tasks bypass LLMs automatically; escalated clauses follow primary → fallback → local safety chain.
            </CardDescription>
          </div>
          <Button type="button" size="sm" onClick={() => void handleSaveMatrix()} disabled={updateRouting.isPending}>
            <Save className="h-3.5 w-3.5" />
            Save Task Matrix
          </Button>
        </CardHeader>
        <CardContent>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-[var(--axiom-border-subtle)] text-[var(--axiom-text-muted)]">
                <tr>
                  <th className="py-2 pr-3 font-semibold">AXIOM Task</th>
                  <th className="py-2 pr-3 font-semibold">Primary Provider</th>
                  <th className="py-2 pr-3 font-semibold">Primary Model</th>
                  <th className="py-2 pr-3 font-semibold">Fallback Provider</th>
                  <th className="py-2 pr-3 font-semibold">Fallback Model</th>
                  <th className="py-2 pr-3 font-semibold">Capabilities</th>
                  <th className="py-2 pr-3 font-semibold">Budget Cap ($)</th>
                  <th className="py-2 font-semibold">Verification Policy</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--axiom-border-subtle)]">
                {task_catalog.map((meta) => {
                  const row = draftAssignments[meta.task_type];
                  if (!row) return null;
                  const fb0 = row.fallback_targets?.[0] ?? {
                    provider_id: "ollama_local" as AIProviderId,
                    model_id: "qwen2.5:7b-instruct",
                  };
                  const rowWarn = warnings.find((w) => w.includes(`'${meta.task_type}'`));

                  return (
                    <tr key={meta.task_type} className="align-top">
                      <td className="py-2.5 pr-3">
                        <div className="font-semibold text-[var(--axiom-text-primary)]">
                          {meta.task_type.replaceAll("_", " ")}
                        </div>
                        <div className="max-w-[220px] text-[11px] text-[var(--axiom-text-muted)]">
                          {meta.description}
                        </div>
                        {rowWarn ? (
                          <div className="mt-1 flex items-center gap-1 text-[10px] text-[var(--axiom-status-warning)]">
                            <AlertTriangle className="h-3 w-3 shrink-0" />
                            <span>{rowWarn}</span>
                          </div>
                        ) : null}
                      </td>
                      <td className="py-2.5 pr-3">
                        <Select
                          aria-label={`Primary provider for ${meta.task_type}`}
                          value={row.primary_provider ?? "ollama_local"}
                          onChange={(e) =>
                            updateRow(meta.task_type, {
                              primary_provider: e.target.value as AIProviderId,
                            })
                          }
                          className="h-8 min-w-[130px] text-xs"
                        >
                          {providers.map((p) => (
                            <option key={p.provider_id} value={p.provider_id}>
                              {p.display_name}
                            </option>
                          ))}
                        </Select>
                      </td>
                      <td className="py-2.5 pr-3">
                        <Input
                          aria-label={`Primary model for ${meta.task_type}`}
                          value={row.primary_model ?? ""}
                          onChange={(e) =>
                            updateRow(meta.task_type, { primary_model: e.target.value })
                          }
                          className="h-8 min-w-[150px] text-xs font-mono"
                        />
                      </td>
                      <td className="py-2.5 pr-3">
                        <Select
                          aria-label={`Fallback provider for ${meta.task_type}`}
                          value={fb0.provider_id}
                          onChange={(e) =>
                            updateRow(meta.task_type, {
                              fallback_targets: [
                                {
                                  provider_id: e.target.value as AIProviderId,
                                  model_id: fb0.model_id,
                                },
                                ...(row.fallback_targets ?? []).slice(1),
                              ],
                            })
                          }
                          className="h-8 min-w-[130px] text-xs"
                        >
                          {providers.map((p) => (
                            <option key={p.provider_id} value={p.provider_id}>
                              {p.display_name}
                            </option>
                          ))}
                        </Select>
                      </td>
                      <td className="py-2.5 pr-3">
                        <Input
                          aria-label={`Fallback model for ${meta.task_type}`}
                          value={fb0.model_id}
                          onChange={(e) =>
                            updateRow(meta.task_type, {
                              fallback_targets: [
                                { provider_id: fb0.provider_id, model_id: e.target.value },
                                ...(row.fallback_targets ?? []).slice(1),
                              ],
                            })
                          }
                          className="h-8 min-w-[140px] text-xs font-mono"
                        />
                      </td>
                      <td className="py-2.5 pr-3">
                        <div className="flex flex-wrap gap-1">
                          {meta.requires_vision ? <Badge variant="info">Vision</Badge> : null}
                          {meta.requires_json_schema ? <Badge variant="healthy">JSON</Badge> : null}
                          <Badge variant="default">{Math.round(meta.min_context_window / 1024)}k</Badge>
                        </div>
                      </td>
                      <td className="py-2.5 pr-3">
                        <Input
                          aria-label={`Max cost USD for ${meta.task_type}`}
                          type="number"
                          step="0.05"
                          min="0"
                          value={row.max_task_cost_usd ?? ""}
                          placeholder="Inherit"
                          onChange={(e) =>
                            updateRow(meta.task_type, {
                              max_task_cost_usd: e.target.value ? Number(e.target.value) : null,
                            })
                          }
                          className="h-8 w-20 text-xs font-mono"
                        />
                      </td>
                      <td className="py-2.5">
                        <Select
                          aria-label={`Verification policy for ${meta.task_type}`}
                          value={row.verification_policy}
                          onChange={(e) =>
                            updateRow(meta.task_type, {
                              verification_policy: e.target.value as TaskRoutingAssignment["verification_policy"],
                            })
                          }
                          className="h-8 min-w-[155px] text-xs"
                        >
                          <option value="deterministic_only">Deterministic Only</option>
                          <option value="single_pass_verified">Single Pass Verified</option>
                          <option value="escalate_on_uncertainty">Escalate on Uncertainty</option>
                          <option value="independent_challenger">Independent Challenger</option>
                          <option value="human_review_mandatory">Human Review Mandatory</option>
                        </Select>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
