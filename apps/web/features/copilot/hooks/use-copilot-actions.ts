"use client";

import { useRouter } from "next/navigation";
import { useToast } from "@/components/providers/toast-provider";
import { validateActionForExecution } from "@/features/copilot/lib/action-registry";
import { useCopilotStore } from "@/features/copilot/stores/copilot-store";
import type { CopilotUIAction } from "@/features/copilot/types/copilot";

export function useCopilotActions() {
  const router = useRouter();
  const { pushToast } = useToast();
  const { pendingConfirmationAction, setPendingConfirmationAction } = useCopilotStore();

  const performValidatedAction = (action: CopilotUIAction) => {
    const check = validateActionForExecution(action);
    if (!check.allowed) {
      pushToast({
        variant: "critical",
        title: "Blocked Unsafe Navigation",
        description: check.reason || "Route outside allowed workspace boundaries.",
      });
      return;
    }
    router.push(action.target_route);
  };

  const triggerAction = (action: CopilotUIAction) => {
    if (action.requires_confirmation || action.is_destructive || action.action_type === "confirm_action") {
      setPendingConfirmationAction(action);
      return;
    }
    performValidatedAction(action);
  };

  const confirmPendingAction = () => {
    if (!pendingConfirmationAction) return;
    const act = pendingConfirmationAction;
    setPendingConfirmationAction(null);
    performValidatedAction(act);
  };

  const cancelPendingAction = () => {
    setPendingConfirmationAction(null);
  };

  return {
    pendingConfirmationAction,
    triggerAction,
    confirmPendingAction,
    cancelPendingAction,
  };
}
