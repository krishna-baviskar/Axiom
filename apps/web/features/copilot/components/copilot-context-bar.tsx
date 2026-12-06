"use client";

import { Lock, ShieldCheck } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { formatPageLabel } from "@/features/copilot/lib/context-registry";
import type {
  CopilotPageType,
  CopilotScopeMode,
  CopilotSemanticContextResponse,
} from "@/features/copilot/types/copilot";

export function CopilotContextBar({
  pageType,
  semanticContext,
  activeScope,
  selectedPumpTag,
}: {
  pageType: CopilotPageType;
  semanticContext?: CopilotSemanticContextResponse;
  activeScope: CopilotScopeMode;
  selectedPumpTag?: string | null;
}) {
  const privacyMode = semanticContext?.privacy_mode ?? "local_only";
  const isCloud = Boolean(semanticContext?.cloud_processing_allowed);
  const tenderTitle = semanticContext?.tender_title;
  const revNum = semanticContext?.current_revision_num;

  return (
    <div
      data-testid="copilot-context-bar"
      className="flex shrink-0 flex-wrap items-center gap-1 border-b border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-canvas)] px-3 py-1.5 text-[10px]"
    >
      <Badge variant="info" className="text-[10px]">
        Page: {formatPageLabel(pageType)}
      </Badge>
      {tenderTitle ? (
        <Badge variant="default" className="max-w-[140px] truncate text-[10px]" title={tenderTitle}>
          Tender: {tenderTitle}
        </Badge>
      ) : (
        <Badge variant="default" className="text-[10px]">
          Scope: Workspace
        </Badge>
      )}
      {selectedPumpTag ? (
        <Badge variant="healthy" className="text-[10px]">
          Pump: {selectedPumpTag}
        </Badge>
      ) : null}
      {typeof revNum === "number" && revNum > 0 && semanticContext?.tender_id ? (
        <Badge variant="warning" className="tabular-nums-engineering text-[10px]">
          Rev #{revNum}
        </Badge>
      ) : null}
      <Badge variant="default" className="text-[10px]">
        {activeScope.replaceAll("_", " ")}
      </Badge>
      <Badge variant={isCloud ? "warning" : "healthy"} className="ml-auto gap-1 text-[10px]">
        {isCloud ? <ShieldCheck className="h-2.5 w-2.5" /> : <Lock className="h-2.5 w-2.5" />}
        <span>{privacyMode}</span>
      </Badge>
    </div>
  );
}
