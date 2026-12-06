"use client";

import * as React from "react";
import { DollarSign, Save } from "lucide-react";
import type { AICostMode } from "@axiom/contracts";
import { useToast } from "@/components/providers/toast-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert } from "@/components/ui/feedback";
import { Input, Label, Select } from "@/components/ui/form-primitives";
import { PanelLoadingSkeleton } from "@/components/common/loading-states";
import { useAIBudgetQuery, useUpdateAIBudgetMutation } from "@/hooks/use-axiom";
import { useWorkspaceStore } from "@/stores/workspace-store";
import { SettingsSubnav } from "@/features/ai-gateway/settings-subnav";

export function BudgetSettingsView() {
  const { pushToast } = useToast();
  const { activeWorkspaceId } = useWorkspaceStore();
  const wsId = activeWorkspaceId ?? undefined;

  const budgetQuery = useAIBudgetQuery(wsId);
  const updateBudget = useUpdateAIBudgetMutation(wsId);

  const [aiMode, setAiMode] = React.useState<AICostMode>("local_only");
  const [allowPaidModels, setAllowPaidModels] = React.useState(false);
  const [allowPaidFallback, setAllowPaidFallback] = React.useState(false);
  const [allowCloudProcessing, setAllowCloudProcessing] = React.useState(false);
  const [maxCost, setMaxCost] = React.useState("0");
  const [maxTokens, setMaxTokens] = React.useState("120000");
  const [maxRequests, setMaxRequests] = React.useState("250");
  const [maxRetries, setMaxRetries] = React.useState("2");
  const [maxConcurrent, setMaxConcurrent] = React.useState("2");

  React.useEffect(() => {
    const b = budgetQuery.data?.budget;
    if (!b) return;
    setAiMode(b.ai_mode);
    setAllowPaidModels(b.allow_paid_models);
    setAllowPaidFallback(b.allow_paid_fallback);
    setAllowCloudProcessing(b.allow_cloud_processing);
    setMaxCost(String(b.max_cost_per_tender_usd));
    setMaxTokens(String(b.max_token_budget));
    setMaxRequests(String(b.max_ai_requests));
    setMaxRetries(String(b.max_retry_count));
    setMaxConcurrent(String(b.max_concurrent_requests));
  }, [budgetQuery.data]);

  if (budgetQuery.isLoading) {
    return (
      <div className="space-y-4">
        <SettingsSubnav />
        <PanelLoadingSkeleton rows={5} />
      </div>
    );
  }

  if (budgetQuery.isError || !budgetQuery.data) {
    return (
      <div className="space-y-4">
        <SettingsSubnav />
        <Alert variant="critical" title="Budget Telemetry Unavailable">
          Failed loading processing budget configuration.
        </Alert>
      </div>
    );
  }

  const data = budgetQuery.data;

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    await updateBudget.mutateAsync({
      ai_mode: aiMode,
      allow_paid_models: allowPaidModels,
      allow_paid_fallback: allowPaidFallback,
      allow_cloud_processing: allowCloudProcessing,
      max_cost_per_tender_usd: Number(maxCost) || 0,
      max_token_budget: Number(maxTokens) || 120000,
      max_ai_requests: Number(maxRequests) || 250,
      max_retry_count: Number(maxRetries) || 2,
      max_concurrent_requests: Number(maxConcurrent) || 2,
    });
    pushToast({
      variant: "healthy",
      title: "Processing Budgets Saved",
      description: `Cost mode '${aiMode}' and spend ceilings enforced.`,
    });
  };

  return (
    <div className="space-y-6">
      <SettingsSubnav />

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Observed AI Spend</CardDescription>
            <CardTitle className="tabular-nums-engineering text-2xl">
              ${data.spent_cost_usd.toFixed(4)}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-[var(--axiom-text-muted)]">
            {data.unknown_cost_requests} request(s) had unknown pricing (not assumed free)
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Tokens Consumed</CardDescription>
            <CardTitle className="tabular-nums-engineering text-2xl">
              {data.spent_tokens.toLocaleString()}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-[var(--axiom-text-muted)]">
            Cap: {data.budget.max_token_budget.toLocaleString()} tokens/tender
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>AI Requests Logged</CardDescription>
            <CardTitle className="tabular-nums-engineering text-2xl">
              {data.requests_made}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-xs text-[var(--axiom-text-muted)]">
            Cap: {data.budget.max_ai_requests} requests/tender
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardDescription>Active Cost Mode</CardDescription>
            <CardTitle className="text-xl uppercase">{data.budget.ai_mode.replaceAll("_", " ")}</CardTitle>
          </CardHeader>
          <CardContent>
            <Badge variant={data.budget.allow_paid_models ? "warning" : "healthy"}>
              {data.budget.allow_paid_models ? "Paid Permitted" : "Zero Paid Spend"}
            </Badge>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <DollarSign className="h-4 w-4 text-[var(--axiom-accent-primary)]" />
            Cost Modes &amp; Hard Processing Limits
          </CardTitle>
          <CardDescription>
            When budgets exhaust, partial verified claims and unresolved Zero-Loss items are preserved cleanly without silent omission.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSave} className="space-y-4 text-xs">
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              <div>
                <Label htmlFor="budget-ai-mode">AI Cost &amp; Selection Mode</Label>
                <Select
                  id="budget-ai-mode"
                  value={aiMode}
                  onChange={(e) => setAiMode(e.target.value as AICostMode)}
                  className="mt-1"
                >
                  <option value="local_only">Local Only (Offline Confidential Default)</option>
                  <option value="free_only">Free Cloud &amp; Local Only ($0 verified pricing)</option>
                  <option value="cost_aware">Cost-Aware Escalation</option>
                  <option value="quality_first">Quality-First (Frontier Preferred)</option>
                  <option value="manual">Manual Assignment</option>
                </Select>
              </div>
              <div>
                <Label htmlFor="budget-max-cost">Max Cost Per Tender (USD)</Label>
                <Input
                  id="budget-max-cost"
                  type="number"
                  step="0.01"
                  min="0"
                  value={maxCost}
                  onChange={(e) => setMaxCost(e.target.value)}
                  className="mt-1 font-mono"
                />
              </div>
              <div>
                <Label htmlFor="budget-max-tokens">Max Token Budget</Label>
                <Input
                  id="budget-max-tokens"
                  type="number"
                  min="1000"
                  value={maxTokens}
                  onChange={(e) => setMaxTokens(e.target.value)}
                  className="mt-1 font-mono"
                />
              </div>
              <div>
                <Label htmlFor="budget-max-requests">Max AI Requests</Label>
                <Input
                  id="budget-max-requests"
                  type="number"
                  min="1"
                  value={maxRequests}
                  onChange={(e) => setMaxRequests(e.target.value)}
                  className="mt-1 font-mono"
                />
              </div>
              <div>
                <Label htmlFor="budget-max-retries">Max Retry Count</Label>
                <Input
                  id="budget-max-retries"
                  type="number"
                  min="0"
                  max="8"
                  value={maxRetries}
                  onChange={(e) => setMaxRetries(e.target.value)}
                  className="mt-1 font-mono"
                />
              </div>
              <div>
                <Label htmlFor="budget-max-conc">Max Concurrent AI Requests</Label>
                <Input
                  id="budget-max-conc"
                  type="number"
                  min="1"
                  max="32"
                  value={maxConcurrent}
                  onChange={(e) => setMaxConcurrent(e.target.value)}
                  className="mt-1 font-mono"
                />
              </div>
            </div>

            <div className="space-y-2 rounded-lg border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-elevated)] p-3">
              <label className="flex cursor-pointer items-center gap-2 font-medium">
                <input
                  type="checkbox"
                  checked={allowCloudProcessing}
                  onChange={(e) => setAllowCloudProcessing(e.target.checked)}
                />
                Allow Cloud Processing (required before sending any fragments outside localhost)
              </label>
              <label className="flex cursor-pointer items-center gap-2 font-medium">
                <input
                  type="checkbox"
                  checked={allowPaidModels}
                  onChange={(e) => setAllowPaidModels(e.target.checked)}
                />
                Allow Paid Models (unknown-priced models stay blocked unless explicitly allowed)
              </label>
              <label className="flex cursor-pointer items-center gap-2 font-medium">
                <input
                  type="checkbox"
                  checked={allowPaidFallback}
                  onChange={(e) => setAllowPaidFallback(e.target.checked)}
                />
                Allow Paid Fallback (prohibit paid fallback escalation when unchecked)
              </label>
            </div>

            <Button type="submit" size="sm" disabled={updateBudget.isPending}>
              <Save className="h-3.5 w-3.5" />
              Save Processing Budgets
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
