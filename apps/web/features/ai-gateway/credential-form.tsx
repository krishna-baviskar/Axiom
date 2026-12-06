"use client";

import * as React from "react";
import { KeyRound, Save, Trash2 } from "lucide-react";
import type { AIProviderId } from "@axiom/contracts";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/form-primitives";

export interface CredentialFormProps {
  providerId: AIProviderId;
  providerName: string;
  requiresKey: boolean;
  configured: boolean;
  maskedApiKey: string | null;
  credentialSource: string;
  baseUrl: string;
  defaultModel: string;
  enabled: boolean;
  saving?: boolean;
  deleting?: boolean;
  onSave: (payload: {
    api_key?: string;
    base_url?: string;
    default_model?: string;
    enabled: boolean;
  }) => Promise<void> | void;
  onDelete: () => Promise<void> | void;
}

export function CredentialForm({
  providerId,
  providerName,
  requiresKey,
  configured,
  maskedApiKey,
  credentialSource,
  baseUrl: initialBaseUrl,
  defaultModel: initialDefaultModel,
  enabled: initialEnabled,
  saving = false,
  deleting = false,
  onSave,
  onDelete,
}: CredentialFormProps) {
  const [apiKeyInput, setApiKeyInput] = React.useState("");
  const [baseUrl, setBaseUrl] = React.useState(initialBaseUrl);
  const [defaultModel, setDefaultModel] = React.useState(initialDefaultModel);
  const [enabled, setEnabled] = React.useState(initialEnabled);

  React.useEffect(() => {
    setBaseUrl(initialBaseUrl);
    setDefaultModel(initialDefaultModel);
    setEnabled(initialEnabled);
  }, [initialBaseUrl, initialDefaultModel, initialEnabled]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    await onSave({
      api_key: apiKeyInput.trim() || undefined,
      base_url: baseUrl.trim() || undefined,
      default_model: defaultModel.trim() || undefined,
      enabled,
    });
    setApiKeyInput("");
  };

  return (
    <form onSubmit={handleSubmit} className="space-y-3 text-xs">
      <div className="flex items-center justify-between gap-2 rounded-md border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-elevated)] px-2.5 py-2">
        <label className="flex cursor-pointer items-center gap-2 font-medium text-[var(--axiom-text-primary)]">
          <input
            type="checkbox"
            checked={enabled}
            onChange={(e) => setEnabled(e.target.checked)}
            aria-label={`Enable ${providerName}`}
          />
          Provider Enabled
        </label>
        <span className="font-mono text-[11px] text-[var(--axiom-text-muted)]">
          {requiresKey
            ? configured
              ? `Key: ${maskedApiKey ?? "****"} (${credentialSource})`
              : "No key stored"
            : "Local daemon (no key)"}
        </span>
      </div>

      <div>
        <Label htmlFor={`base-url-${providerId}`}>Endpoint Base URL (SSRF-validated)</Label>
        <Input
          id={`base-url-${providerId}`}
          value={baseUrl}
          onChange={(e) => setBaseUrl(e.target.value)}
          placeholder="https://..."
          className="mt-1 h-8 text-xs font-mono"
        />
      </div>

      {requiresKey ? (
        <div>
          <Label htmlFor={`api-key-${providerId}`}>
            <span className="inline-flex items-center gap-1">
              <KeyRound className="h-3 w-3" />
              API Key (write-only, encrypted at rest)
            </span>
          </Label>
          <Input
            id={`api-key-${providerId}`}
            type="password"
            autoComplete="off"
            value={apiKeyInput}
            onChange={(e) => setApiKeyInput(e.target.value)}
            placeholder={configured ? "Enter new key to rotate..." : `Paste ${providerName} API key`}
            className="mt-1 h-8 text-xs font-mono"
          />
        </div>
      ) : null}

      <div>
        <Label htmlFor={`default-model-${providerId}`}>Default Model ID</Label>
        <Input
          id={`default-model-${providerId}`}
          value={defaultModel}
          onChange={(e) => setDefaultModel(e.target.value)}
          placeholder="Model identifier..."
          className="mt-1 h-8 text-xs font-mono"
        />
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
        <Button type="submit" size="sm" disabled={saving}>
          <Save className="h-3.5 w-3.5" />
          {saving ? "Saving..." : "Save"}
        </Button>

        {requiresKey && configured ? (
          <Button
            type="button"
            variant="destructive"
            size="sm"
            disabled={deleting}
            onClick={() => void onDelete()}
          >
            <Trash2 className="h-3.5 w-3.5" />
            {deleting ? "Removing..." : "Delete Key"}
          </Button>
        ) : null}
      </div>
    </form>
  );
}
