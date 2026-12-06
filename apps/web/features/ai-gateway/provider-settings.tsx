"use client";

import * as React from "react";
import type { AIProviderId } from "@axiom/contracts";
import { useToast } from "@/components/providers/toast-provider";
import { Alert } from "@/components/ui/feedback";
import { PanelLoadingSkeleton } from "@/components/common/loading-states";
import {
  useAIBudgetQuery,
  useAIProvidersQuery,
  useAIRoutingQuery,
  useDeleteGatewayCredentialMutation,
  useTestProviderConnectionMutation,
  useUpdateAIBudgetMutation,
  useUpdateAIRoutingMutation,
  useUpdateProviderCredentialsMutation,
} from "@/hooks/use-axiom";
import { useWorkspaceStore } from "@/stores/workspace-store";
import { PrivacySettingsPanel } from "@/features/ai-gateway/privacy-settings";
import { ProviderCard } from "@/features/ai-gateway/provider-card";
import { ProviderHealthBoard } from "@/features/ai-gateway/provider-health";
import { SettingsSubnav } from "@/features/ai-gateway/settings-subnav";

export function ProviderSettingsView() {
  const { pushToast } = useToast();
  const { activeWorkspaceId } = useWorkspaceStore();
  const wsId = activeWorkspaceId ?? undefined;

  const providersQuery = useAIProvidersQuery(wsId);
  const routingQuery = useAIRoutingQuery(wsId);
  const budgetQuery = useAIBudgetQuery(wsId);

  const saveCredMutation = useUpdateProviderCredentialsMutation(wsId);
  const deleteCredMutation = useDeleteGatewayCredentialMutation(wsId);
  const testMutation = useTestProviderConnectionMutation(wsId);
  const updateRoutingMutation = useUpdateAIRoutingMutation(wsId);
  const updateBudgetMutation = useUpdateAIBudgetMutation(wsId);

  if (providersQuery.isLoading || routingQuery.isLoading) {
    return (
      <div className="space-y-4">
        <SettingsSubnav />
        <PanelLoadingSkeleton rows={6} />
      </div>
    );
  }

  if (providersQuery.isError || !providersQuery.data) {
    return (
      <div className="space-y-4">
        <SettingsSubnav />
        <Alert variant="critical" title="AI Gateway Unavailable">
          {providersQuery.error instanceof Error
            ? providersQuery.error.message
            : "Could not load gateway provider configuration."}
        </Alert>
      </div>
    );
  }

  const providers = providersQuery.data.providers ?? [];
  const routing = routingQuery.data?.policy;
  const budget = budgetQuery.data?.budget ?? routing?.budget;

  const handleSave = async (
    providerId: AIProviderId,
    payload: { api_key?: string; base_url?: string; default_model?: string; enabled?: boolean }
  ) => {
    try {
      await saveCredMutation.mutateAsync({ providerId, payload });
      pushToast({
        variant: "healthy",
        title: "Provider Configuration Saved",
        description: `Credentials/settings updated securely for ${providerId}. Run Test Connection to verify live connectivity.`,
      });
    } catch (err) {
      pushToast({
        variant: "critical",
        title: "Save Failed",
        description: err instanceof Error ? err.message : "Could not save provider settings.",
      });
    }
  };

  const handleDelete = async (providerId: AIProviderId) => {
    await deleteCredMutation.mutateAsync(providerId);
    pushToast({
      variant: "healthy",
      title: "Credential Deleted",
      description: `Removed encrypted API key for ${providerId}.`,
    });
  };

  const handleTest = async (providerId: AIProviderId) => {
    const res = await testMutation.mutateAsync(providerId);
    pushToast({
      variant: res.reachable && res.authenticated ? "healthy" : "critical",
      title: res.reachable && res.authenticated ? "Connection Verified" : "Connection Probe Failed",
      description: res.detail,
    });
    return res;
  };

  return (
    <div className="space-y-6">
      <SettingsSubnav />

      <div className="grid gap-4 lg:grid-cols-2 xl:grid-cols-3">
        {providers.map((p) => (
          <ProviderCard
            key={p.provider_id}
            provider={p}
            workspaceId={wsId}
            onSaveCredentials={handleSave}
            onDeleteCredentials={handleDelete}
            onTestConnection={handleTest}
          />
        ))}
      </div>

      <ProviderHealthBoard providers={providers} />

      <PrivacySettingsPanel
        allowCloudProcessing={Boolean(budget?.allow_cloud_processing)}
        aiMode={budget?.ai_mode ?? "local_only"}
        providers={providers}
        consents={routing?.provider_consents ?? {}}
        onToggleCloudProcessing={async (enabled) => {
          await updateBudgetMutation.mutateAsync({
            allow_cloud_processing: enabled,
            ai_mode: enabled ? "cost_aware" : "local_only",
          });
          pushToast({
            variant: enabled ? "warning" : "healthy",
            title: enabled ? "Cloud Gateway Enabled" : "Local-Only Enforced",
            description: enabled
              ? "Cloud providers authorized per workspace; confirm per-provider consent before running external extraction."
              : "All external cloud transfers blocked immediately.",
          });
        }}
        onConsentChange={async (pid, authorized) => {
          await updateRoutingMutation.mutateAsync({
            provider_consents: { [pid]: authorized },
          });
          pushToast({
            variant: authorized ? "warning" : "healthy",
            title: authorized ? "Provider Consent Granted" : "Consent Revoked",
            description: `${pid} external data transfer authorization updated.`,
          });
        }}
      />
    </div>
  );
}
