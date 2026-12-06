"use client";

import * as React from "react";
import { ArrowDown, ArrowUp, GripVertical, Plus, Save, Trash2 } from "lucide-react";
import type { AIProviderId, FallbackTarget } from "@axiom/contracts";
import { useToast } from "@/components/providers/toast-provider";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert } from "@/components/ui/feedback";
import { Input, Select } from "@/components/ui/form-primitives";
import { PanelLoadingSkeleton } from "@/components/common/loading-states";
import {
  useAIBudgetQuery,
  useAIProvidersQuery,
  useAIRoutingQuery,
  useUpdateAIBudgetMutation,
  useUpdateAIRoutingMutation,
} from "@/hooks/use-axiom";
import { useWorkspaceStore } from "@/stores/workspace-store";
import { SettingsSubnav } from "@/features/ai-gateway/settings-subnav";

const ALL_TRIGGERS = [
  { id: "rate_limit", label: "Rate Limit (HTTP 429)" },
  { id: "timeout", label: "Request Timeout" },
  { id: "outage", label: "Provider Outage (5xx)" },
  { id: "network_error", label: "Network Disconnect" },
  { id: "unsupported_model", label: "Unsupported Model / Capabilities" },
  { id: "invalid_structured_output", label: "Repeated Invalid JSON Schema Output" },
] as const;

export function FallbackEditorView() {
  const { pushToast } = useToast();
  const { activeWorkspaceId } = useWorkspaceStore();
  const wsId = activeWorkspaceId ?? undefined;

  const routingQuery = useAIRoutingQuery(wsId);
  const providersQuery = useAIProvidersQuery(wsId);
  const budgetQuery = useAIBudgetQuery(wsId);
  const updateRouting = useUpdateAIRoutingMutation(wsId);
  const updateBudget = useUpdateAIBudgetMutation(wsId);

  const [chain, setChain] = React.useState<FallbackTarget[]>([]);
  const [triggers, setTriggers] = React.useState<string[]>([]);
  const [allowPaidFallback, setAllowPaidFallback] = React.useState(false);
  const [dragIdx, setDragIdx] = React.useState<number | null>(null);

  React.useEffect(() => {
    if (routingQuery.data?.policy) {
      setChain(routingQuery.data.policy.default_fallback_chain ?? []);
      setTriggers(routingQuery.data.policy.fallback_triggers ?? []);
    }
  }, [routingQuery.data]);

  React.useEffect(() => {
    if (budgetQuery.data?.budget) {
      setAllowPaidFallback(Boolean(budgetQuery.data.budget.allow_paid_fallback));
    }
  }, [budgetQuery.data]);

  if (routingQuery.isLoading || providersQuery.isLoading) {
    return (
      <div className="space-y-4">
        <SettingsSubnav />
        <PanelLoadingSkeleton rows={5} />
      </div>
    );
  }

  const providers = providersQuery.data?.providers ?? [];

  const moveItem = (fromIdx: number, toIdx: number) => {
    if (toIdx < 0 || toIdx >= chain.length) return;
    setChain((prev) => {
      const next = [...prev];
      const [moved] = next.splice(fromIdx, 1);
      if (moved) next.splice(toIdx, 0, moved);
      return next;
    });
  };

  const toggleTrigger = (id: string) => {
    setTriggers((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const handleSave = async () => {
    await Promise.all([
      updateRouting.mutateAsync({
        default_fallback_chain: chain,
        fallback_triggers: triggers as typeof ALL_TRIGGERS[number]["id"][],
      }),
      updateBudget.mutateAsync({ allow_paid_fallback: allowPaidFallback }),
    ]);
    pushToast({
      variant: "healthy",
      title: "Fallback Chain Updated",
      description: "Ordered fallback priorities and trigger guards saved cleanly.",
    });
  };

  return (
    <div className="space-y-6">
      <SettingsSubnav />

      <Alert variant="info" title="Strict Privacy &amp; Credential Fallback Guarantee">
        AXIOM never circumvents rate limits with alternate credentials, never retries bad API keys blindly, and never leaks confidential fragments to unauthorized cloud fallbacks.
      </Alert>

      <Card>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
          <div>
            <CardTitle className="text-base">Ordered Fallback Priority Chain</CardTitle>
            <CardDescription>
              Drag rows or use Up/Down keyboard buttons to set priority order after primary model failure.
            </CardDescription>
          </div>
          <div className="flex gap-2">
            <Button
              type="button"
              size="sm"
              variant="secondary"
              onClick={() =>
                setChain((prev) => [
                  ...prev,
                  { provider_id: "ollama_local", model_id: "qwen2.5:7b-instruct" },
                ])
              }
            >
              <Plus className="h-3.5 w-3.5" />
              Add Fallback Step
            </Button>
            <Button type="button" size="sm" onClick={() => void handleSave()}>
              <Save className="h-3.5 w-3.5" />
              Save Chain
            </Button>
          </div>
        </CardHeader>
        <CardContent className="space-y-2.5 text-xs">
          {chain.length === 0 ? (
            <p className="text-[var(--axiom-text-muted)]">
              No fallback steps configured; primary failures immediately mark claims unresolved cleanly.
            </p>
          ) : (
            chain.map((step, idx) => (
              <div
                key={`${step.provider_id}-${idx}`}
                draggable
                onDragStart={() => setDragIdx(idx)}
                onDragOver={(e) => e.preventDefault()}
                onDrop={() => {
                  if (dragIdx !== null && dragIdx !== idx) {
                    moveItem(dragIdx, idx);
                  }
                  setDragIdx(null);
                }}
                className="flex flex-wrap items-center gap-2 rounded-lg border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-elevated)] p-2.5"
              >
                <GripVertical className="h-4 w-4 cursor-grab text-[var(--axiom-text-muted)]" />
                <span className="w-6 font-mono font-semibold text-[var(--axiom-text-muted)]">#{idx + 1}</span>
                <Select
                  aria-label={`Fallback provider step ${idx + 1}`}
                  value={step.provider_id}
                  onChange={(e) => {
                    const pid = e.target.value as AIProviderId;
                    setChain((prev) =>
                      prev.map((item, i) => (i === idx ? { ...item, provider_id: pid } : item))
                    );
                  }}
                  className="h-8 w-44 text-xs"
                >
                  {providers.map((p) => (
                    <option key={p.provider_id} value={p.provider_id}>
                      {p.display_name}
                    </option>
                  ))}
                </Select>
                <Input
                  aria-label={`Fallback model step ${idx + 1}`}
                  value={step.model_id}
                  onChange={(e) => {
                    const mid = e.target.value;
                    setChain((prev) =>
                      prev.map((item, i) => (i === idx ? { ...item, model_id: mid } : item))
                    );
                  }}
                  className="h-8 flex-1 min-w-[180px] text-xs font-mono"
                />
                <div className="flex items-center gap-1">
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    aria-label={`Move fallback ${idx + 1} up`}
                    disabled={idx === 0}
                    onClick={() => moveItem(idx, idx - 1)}
                  >
                    <ArrowUp className="h-3.5 w-3.5" />
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    aria-label={`Move fallback ${idx + 1} down`}
                    disabled={idx === chain.length - 1}
                    onClick={() => moveItem(idx, idx + 1)}
                  >
                    <ArrowDown className="h-3.5 w-3.5" />
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="destructive"
                    aria-label={`Remove fallback ${idx + 1}`}
                    onClick={() => setChain((prev) => prev.filter((_, i) => i !== idx))}
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </Button>
                </div>
              </div>
            ))
          )}

          <div className="mt-4 rounded-lg border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-canvas)] p-3 space-y-2">
            <div className="font-semibold text-[var(--axiom-text-primary)]">Automatic Fallback Triggers</div>
            <div className="grid gap-2 sm:grid-cols-2">
              {ALL_TRIGGERS.map((trg) => (
                <label key={trg.id} className="flex cursor-pointer items-center gap-2 text-[var(--axiom-text-secondary)]">
                  <input
                    type="checkbox"
                    checked={triggers.includes(trg.id)}
                    onChange={() => toggleTrigger(trg.id)}
                  />
                  {trg.label}
                </label>
              ))}
            </div>
            <div className="pt-2 border-t border-[var(--axiom-border-subtle)]">
              <label className="flex cursor-pointer items-center gap-2 font-medium text-[var(--axiom-text-primary)]">
                <input
                  type="checkbox"
                  checked={allowPaidFallback}
                  onChange={(e) => setAllowPaidFallback(e.target.checked)}
                />
                Allow Paid Models During Fallback (keep unchecked to prohibit silent paid escalation)
              </label>
            </div>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
