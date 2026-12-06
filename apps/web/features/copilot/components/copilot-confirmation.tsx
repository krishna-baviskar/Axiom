"use client";

import { AccessibleDialog } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import type { CopilotUIAction } from "@/features/copilot/types/copilot";

export function CopilotConfirmation({
  action,
  onConfirm,
  onCancel,
}: {
  action: CopilotUIAction | null;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  return (
    <AccessibleDialog
      open={Boolean(action)}
      onClose={onCancel}
      title="Confirm Copilot Action"
      description={action?.confirmation_prompt || `Execute ${action?.label ?? "action"}?`}
    >
      <div className="space-y-3 text-xs">
        <div className="rounded border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-canvas)] p-2.5 text-[var(--axiom-text-secondary)]">
          Target route: <span className="font-mono text-[11px]">{action?.target_route}</span>
        </div>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="outline" size="sm" onClick={onCancel}>
            Cancel
          </Button>
          <Button
            type="button"
            variant={action?.is_destructive ? "destructive" : "default"}
            size="sm"
            onClick={onConfirm}
          >
            Confirm
          </Button>
        </div>
      </div>
    </AccessibleDialog>
  );
}
