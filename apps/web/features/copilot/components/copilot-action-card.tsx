"use client";

import { ArrowUpRight, Download, Filter } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { CopilotUIAction } from "@/features/copilot/types/copilot";

export function CopilotActionCard({
  actions,
  onTrigger,
}: {
  actions: CopilotUIAction[];
  onTrigger: (action: CopilotUIAction) => void;
}) {
  if (!actions || actions.length === 0) return null;

  return (
    <div className="flex flex-wrap gap-1.5 pt-1">
      {actions.map((act) => {
        const Icon =
          act.action_type === "download"
            ? Download
            : act.action_type === "apply_filter"
            ? Filter
            : ArrowUpRight;
        return (
          <Button
            key={act.action_id}
            type="button"
            variant="outline"
            size="sm"
            onClick={() => onTrigger(act)}
            className="h-7 gap-1 px-2 text-[11px]"
          >
            <Icon className="h-3 w-3 text-[var(--axiom-accent-secondary)]" />
            <span>{act.label}</span>
          </Button>
        );
      })}
    </div>
  );
}
