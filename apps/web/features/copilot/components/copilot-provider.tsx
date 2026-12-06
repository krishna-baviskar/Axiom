"use client";

import * as React from "react";
import { useParams, usePathname } from "next/navigation";
import { CopilotPanel } from "@/features/copilot/components/copilot-panel";
import { inferPageTypeFromPathname } from "@/features/copilot/lib/context-registry";
import { useCopilotContextStore } from "@/features/copilot/stores/context-store";
import { useWorkspaceStore } from "@/stores/workspace-store";

/** Global context sync + persistent right-side AXIOM Copilot layout container. */
export function CopilotProvider({ children }: { children: React.ReactNode }) {
  const pathname = usePathname() || "/dashboard";
  const params = useParams<{ id?: string; pumpId?: string }>();
  const { activeWorkspaceId, activeTenderId } = useWorkspaceStore();
  const { updatePageContext } = useCopilotContextStore();

  const routeTenderId = typeof params?.id === "string" ? params.id : null;
  const routePumpId = typeof params?.pumpId === "string" ? params.pumpId : null;
  const effectiveTenderId = routeTenderId ?? activeTenderId;
  const inferredPage = inferPageTypeFromPathname(pathname);

  React.useEffect(() => {
    updatePageContext({
      route: pathname,
      pageType: inferredPage,
      workspaceId: activeWorkspaceId,
      tenderId: effectiveTenderId,
      ...(routePumpId ? { selectedPumpId: routePumpId } : {}),
    });
  }, [activeWorkspaceId, effectiveTenderId, inferredPage, pathname, routePumpId, updatePageContext]);

  return (
    <div className="flex min-h-0 min-w-0 flex-1">
      <div className="min-h-0 min-w-0 flex-1 lg:overflow-y-auto">{children}</div>
      <CopilotPanel />
    </div>
  );
}
