"use client";

import { Select } from "@/components/ui/form-primitives";
import { useAIProvidersQuery } from "@/hooks/use-axiom";

export function CopilotModelSelector({
  preferredProvider,
  preferredModel,
  onChange,
}: {
  preferredProvider: string | null;
  preferredModel: string | null;
  onChange: (provider: string | null, model: string | null) => void;
}) {
  const providersQuery = useAIProvidersQuery();
  const providers = providersQuery.data?.providers ?? [];

  const handleSelect = (val: string) => {
    if (!val || val === "auto") {
      onChange(null, null);
      return;
    }
    const [pid, mid] = val.split("::");
    onChange(pid || null, mid || null);
  };

  const currentVal = preferredProvider ? `${preferredProvider}::${preferredModel || ""}` : "auto";

  return (
    <Select
      aria-label="Copilot AI model"
      value={currentVal}
      onChange={(e) => handleSelect(e.target.value)}
      className="h-7 max-w-[165px] px-2 text-[11px]"
    >
      <option value="auto">Auto (Gateway Policy)</option>
      <option value="rules_only::deterministic">Deterministic Only (Offline)</option>
      {providers.map((p) => (
        <option
          key={p.provider_id}
          value={`${p.provider_id}::${p.default_model || ""}`}
          disabled={!p.enabled}
        >
          {p.display_name} ({p.default_model || "default"})
        </option>
      ))}
    </Select>
  );
}
