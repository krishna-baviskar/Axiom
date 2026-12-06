"use client";

import * as React from "react";
import { RefreshCw, Search } from "lucide-react";
import type { AIProviderId, DiscoveredModel } from "@axiom/contracts";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/form-primitives";
import { axiomApi } from "@/lib/api-client";
import { ModelCapabilities } from "@/features/ai-gateway/model-capabilities";

export function ModelSelector({
  providerId,
  workspaceId,
  selectedModel,
  onSelectModel,
  onDiscoveryCount,
}: {
  providerId: AIProviderId;
  workspaceId?: string;
  selectedModel: string;
  onSelectModel: (modelId: string) => void;
  onDiscoveryCount?: (count: number) => void;
}) {
  const [search, setSearch] = React.useState("");
  const [freeOnly, setFreeOnly] = React.useState(false);
  const [visionOnly, setVisionOnly] = React.useState(false);
  const [schemaOnly, setSchemaOnly] = React.useState(false);
  const [models, setModels] = React.useState<DiscoveredModel[]>([]);
  const [loading, setLoading] = React.useState(false);
  const [warning, setWarning] = React.useState<string | null>(null);

  const fetchCatalog = React.useCallback(
    async (refresh: boolean) => {
      setLoading(true);
      setWarning(null);
      try {
        const res = await axiomApi.discoverProviderModels(providerId, {
          workspaceId,
          freeOnly,
          supportsVision: visionOnly ? true : undefined,
          supportsJsonSchema: schemaOnly ? true : undefined,
          search: search.trim() || undefined,
          refresh,
        });
        setModels(res.models ?? []);
        setWarning(res.warning ?? null);
        onDiscoveryCount?.(res.total ?? (res.models?.length ?? 0));
      } catch (err) {
        setWarning(err instanceof Error ? err.message : "Failed refreshing model catalog.");
      } finally {
        setLoading(false);
      }
    },
    [providerId, workspaceId, freeOnly, visionOnly, schemaOnly, search, onDiscoveryCount]
  );

  React.useEffect(() => {
    void fetchCatalog(false);
  }, [fetchCatalog]);

  const activeObj = models.find((m) => m.model_id === selectedModel) ?? null;

  return (
    <div className="space-y-2 rounded-md border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-elevated)] p-2.5 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-semibold text-[var(--axiom-text-primary)]">
          Discovered Models ({models.length})
        </span>
        <Button
          type="button"
          size="sm"
          variant="secondary"
          disabled={loading}
          onClick={() => void fetchCatalog(true)}
        >
          <RefreshCw className={`h-3 w-3 ${loading ? "animate-spin" : ""}`} />
          Refresh Models
        </Button>
      </div>

      <div className="relative">
        <Search className="pointer-events-none absolute top-2 left-2.5 h-3.5 w-3.5 text-[var(--axiom-text-muted)]" />
        <Input
          aria-label={`Search ${providerId} models`}
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search model id, family, tag..."
          className="h-7 pl-8 text-xs"
        />
      </div>

      <div className="flex flex-wrap gap-2 text-[11px]">
        <label className="flex cursor-pointer items-center gap-1 text-[var(--axiom-text-secondary)]">
          <input type="checkbox" checked={freeOnly} onChange={(e) => setFreeOnly(e.target.checked)} />
          Free only
        </label>
        <label className="flex cursor-pointer items-center gap-1 text-[var(--axiom-text-secondary)]">
          <input type="checkbox" checked={visionOnly} onChange={(e) => setVisionOnly(e.target.checked)} />
          Vision
        </label>
        <label className="flex cursor-pointer items-center gap-1 text-[var(--axiom-text-secondary)]">
          <input type="checkbox" checked={schemaOnly} onChange={(e) => setSchemaOnly(e.target.checked)} />
          JSON Schema
        </label>
      </div>

      <Select
        aria-label={`Select active model for ${providerId}`}
        value={selectedModel}
        onChange={(e) => onSelectModel(e.target.value)}
        className="h-8 text-xs font-mono"
      >
        <option value={selectedModel}>{selectedModel} (configured)</option>
        {models
          .filter((m) => m.model_id !== selectedModel)
          .slice(0, 120)
          .map((m) => (
            <option key={m.model_id} value={m.model_id}>
              {m.model_id} [{m.protocol}]
              {m.pricing?.pricing_status === "free"
                ? " · Free"
                : m.pricing?.pricing_status === "paid"
                ? " · Paid"
                : " · Unknown price"}
            </option>
          ))}
      </Select>

      {warning ? <p className="text-[11px] text-[var(--axiom-status-warning)]">{warning}</p> : null}
      {activeObj ? <ModelCapabilities model={activeObj} /> : null}
    </div>
  );
}
