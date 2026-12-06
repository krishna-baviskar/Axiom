"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { FileText } from "lucide-react";
import { isAuthorizedSafeRoute } from "@/features/copilot/lib/action-registry";
import { CopilotEvidencePreview } from "@/features/copilot/components/copilot-evidence-preview";
import type { CopilotCitation } from "@/features/copilot/types/copilot";

export function CopilotSourceCitations({
  citations,
  tenderId,
}: {
  citations: CopilotCitation[];
  tenderId?: string | null;
}) {
  const router = useRouter();
  const [hovered, setHovered] = React.useState<CopilotCitation | null>(null);

  if (!citations || citations.length === 0) return null;

  const openCitation = (c: CopilotCitation) => {
    if (!tenderId) return;
    const params = new URLSearchParams();
    if (c.document_id) params.set("doc", c.document_id);
    if (c.page_number) params.set("page", String(c.page_number));
    if (c.evidence_id) params.set("evidence", c.evidence_id);
    if (c.requirement_id) params.set("req", c.requirement_id);
    const qs = params.toString();
    const target = `/tenders/${tenderId}/evidence${qs ? `?${qs}` : ""}`;
    if (isAuthorizedSafeRoute(target)) {
      router.push(target);
    }
  };

  return (
    <div className="space-y-1.5">
      <div className="text-[10px] font-semibold uppercase tracking-wider text-[var(--axiom-text-muted)]">
        Verified Source Citations ({citations.length})
      </div>
      <div className="flex flex-wrap gap-1.5">
        {citations.slice(0, 6).map((c, idx) => {
          const loc = [
            c.original_filename,
            c.page_number ? `p.${c.page_number}` : null,
            c.sheet_name ? `${c.sheet_name}${c.cell_range ? `!${c.cell_range}` : ""}` : null,
            c.clause_ref ? `§${c.clause_ref}` : null,
          ]
            .filter(Boolean)
            .join(" · ");
          return (
            <button
              key={`${c.evidence_id ?? c.fragment_id ?? idx}`}
              type="button"
              onClick={() => openCitation(c)}
              onMouseEnter={() => setHovered(c)}
              onFocus={() => setHovered(c)}
              onMouseLeave={() => setHovered(null)}
              className="inline-flex max-w-full items-center gap-1 rounded border border-[var(--axiom-border-strong)] bg-[var(--axiom-bg-canvas)] px-2 py-0.5 text-[10px] text-[var(--axiom-accent-secondary)] hover:bg-[var(--axiom-bg-elevated)]"
              title="Open citation in Evidence Explorer"
            >
              <FileText className="h-3 w-3 shrink-0" />
              <span className="truncate">{loc || "Source reference"}</span>
            </button>
          );
        })}
      </div>
      {hovered ? <CopilotEvidencePreview citation={hovered} /> : null}
    </div>
  );
}
