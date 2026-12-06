"use client";

import type { DiscoveredModel, ModelCapabilities as ModelCapsType, PricingInfo } from "@axiom/contracts";
import { Badge } from "@/components/ui/badge";

function formatContext(tokens?: number | null): string {
  if (!tokens) return "Ctx: Auto";
  if (tokens >= 1_000_000) return `${(tokens / 1_000_000).toFixed(1)}M ctx`;
  if (tokens >= 1000) return `${Math.round(tokens / 1000)}k ctx`;
  return `${tokens} ctx`;
}

export function PricingBadge({ pricing }: { pricing?: PricingInfo | null }) {
  if (!pricing || pricing.pricing_status === "unknown") {
    return (
      <Badge variant="warning" title="Pricing metadata unavailable — never assumed free">
        Pricing Unknown
      </Badge>
    );
  }
  if (pricing.pricing_status === "free" || pricing.is_free === true) {
    return <Badge variant="healthy">Free</Badge>;
  }
  const promptRate =
    pricing.prompt_per_1m_usd != null ? `$${pricing.prompt_per_1m_usd.toFixed(2)}/1M` : "Paid";
  return <Badge variant="info">{promptRate}</Badge>;
}

export function ModelCapabilities({
  capabilities,
  model,
}: {
  capabilities?: ModelCapsType | null;
  model?: DiscoveredModel | null;
}) {
  const caps = model?.capabilities ?? capabilities;
  if (!caps) return null;

  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <Badge variant={caps.is_truly_local ? "healthy" : "default"}>
        {caps.is_truly_local ? "Local Weights" : "Cloud API"}
      </Badge>
      {caps.supports_text ? <Badge variant="default">Text</Badge> : null}
      {caps.supports_vision ? <Badge variant="info">Vision</Badge> : null}
      {caps.supports_json_schema ? (
        <Badge variant="healthy">JSON Schema</Badge>
      ) : (
        <Badge variant="warning">Repair+Pydantic</Badge>
      )}
      {caps.supports_streaming ? <Badge variant="default">Stream</Badge> : null}
      <Badge variant="default">{formatContext(caps.context_window)}</Badge>
      <Badge variant="default" className="font-mono text-[10px]">
        {caps.protocol}
      </Badge>
      {model?.pricing ? <PricingBadge pricing={model.pricing} /> : null}
      {model && !model.is_truly_local && model.provider_id === "ollama_local" ? (
        <Badge variant="critical" title="Proxies remotely via :cloud — disallowed in strict local mode">
          Remote Proxy (:cloud)
        </Badge>
      ) : null}
    </div>
  );
}
