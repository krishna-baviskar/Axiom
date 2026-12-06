"use client";

import * as React from "react";
import { Cloud, Cpu, Globe, Server, Sparkles, Terminal } from "lucide-react";
import type { AIProviderId, ProviderSummaryResponse, ProviderTestResult } from "@axiom/contracts";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ConnectionTest } from "@/features/ai-gateway/connection-test";
import { CredentialForm } from "@/features/ai-gateway/credential-form";
import { ModelSelector } from "@/features/ai-gateway/model-selector";
import { formatHealthLabel, healthVariant } from "@/features/ai-gateway/provider-health";

function ProviderIcon({ providerId }: { providerId: AIProviderId }) {
  if (providerId === "ollama_local") return <Cpu className="h-4 w-4 text-[var(--axiom-accent-primary)]" />;
  if (providerId === "ollama_cloud") return <Cloud className="h-4 w-4 text-[var(--axiom-accent-secondary)]" />;
  if (providerId === "openrouter") return <Globe className="h-4 w-4 text-[var(--axiom-accent-primary)]" />;
  if (providerId === "opencode_zen") return <Terminal className="h-4 w-4 text-[var(--axiom-accent-secondary)]" />;
  if (providerId === "gemini") return <Sparkles className="h-4 w-4 text-[var(--axiom-accent-primary)]" />;
  return <Server className="h-4 w-4 text-[var(--axiom-accent-secondary)]" />;
}

export function ProviderCard({
  provider,
  workspaceId,
  onSaveCredentials,
  onDeleteCredentials,
  onTestConnection,
}: {
  provider: ProviderSummaryResponse;
  workspaceId?: string;
  onSaveCredentials: (
    providerId: AIProviderId,
    payload: { api_key?: string; base_url?: string; default_model?: string; enabled?: boolean }
  ) => Promise<void>;
  onDeleteCredentials: (providerId: AIProviderId) => Promise<void>;
  onTestConnection: (providerId: AIProviderId) => Promise<ProviderTestResult>;
}) {
  const [selectedModel, setSelectedModel] = React.useState(provider.default_model);
  const [saving, setSaving] = React.useState(false);
  const [deleting, setDeleting] = React.useState(false);
  const [testing, setTesting] = React.useState(false);
  const [lastTest, setLastTest] = React.useState<ProviderTestResult | null>(null);
  const [modelCount, setModelCount] = React.useState(provider.discovered_models_count);

  React.useEffect(() => {
    setSelectedModel(provider.default_model);
  }, [provider.default_model]);

  return (
    <Card className="flex flex-col justify-between">
      <CardHeader className="pb-3">
        <div className="flex items-start justify-between gap-2">
          <div>
            <CardTitle className="flex items-center gap-2 text-base">
              <ProviderIcon providerId={provider.provider_id} />
              {provider.display_name}
            </CardTitle>
            <CardDescription className="mt-0.5 text-[11px]">
              {provider.is_truly_local ? "Strictly Local Execution" : "External Cloud API"}
              {modelCount > 0 ? ` · ${modelCount} model(s)` : ""}
            </CardDescription>
          </div>
          <div className="flex flex-col items-end gap-1">
            <Badge variant={provider.enabled ? "healthy" : "default"}>
              {provider.enabled ? "Enabled" : "Disabled"}
            </Badge>
            <Badge variant={healthVariant(provider.health_state)}>
              {formatHealthLabel(provider.health_state)}
            </Badge>
          </div>
        </div>
      </CardHeader>

      <CardContent className="space-y-3">
        <CredentialForm
          providerId={provider.provider_id}
          providerName={provider.display_name}
          requiresKey={provider.provider_id !== "ollama_local"}
          configured={provider.configured}
          maskedApiKey={provider.masked_api_key ?? null}
          credentialSource={provider.credential_source}
          baseUrl={provider.base_url}
          defaultModel={selectedModel}
          enabled={provider.enabled}
          saving={saving}
          deleting={deleting}
          onSave={async (payload) => {
            setSaving(true);
            try {
              await onSaveCredentials(provider.provider_id, {
                ...payload,
                default_model: selectedModel || payload.default_model,
              });
            } finally {
              setSaving(false);
            }
          }}
          onDelete={async () => {
            setDeleting(true);
            try {
              await onDeleteCredentials(provider.provider_id);
              setLastTest(null);
            } finally {
              setDeleting(false);
            }
          }}
        />

        <ConnectionTest
          testing={testing}
          lastResult={lastTest}
          connectedVerified={provider.connected_verified}
          lastLatencyMs={provider.last_latency_ms}
          onTest={async () => {
            setTesting(true);
            try {
              const res = await onTestConnection(provider.provider_id);
              setLastTest(res);
            } finally {
              setTesting(false);
            }
          }}
        />

        <ModelSelector
          providerId={provider.provider_id}
          workspaceId={workspaceId}
          selectedModel={selectedModel}
          onSelectModel={setSelectedModel}
          onDiscoveryCount={setModelCount}
        />
      </CardContent>
    </Card>
  );
}
