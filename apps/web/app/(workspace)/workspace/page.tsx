import Link from "next/link";
import { LayoutDashboard, Plus } from "lucide-react";
import { ReadinessPanel } from "@/features/system/readiness-panel";
import { WorkspacePanel } from "@/features/workspaces/workspace-panel";
import { Button } from "@/components/ui/button";

export default function WorkspacePage() {
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex flex-col gap-1">
          <h1 className="text-xl font-bold tracking-tight text-[var(--axiom-text-primary)]">
            Workspaces &amp; System Readiness
          </h1>
          <p className="text-sm text-[var(--axiom-text-secondary)]">
            Manage isolated engineering workspaces, verify database &amp; storage readiness, and launch tenders.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" size="sm" asChild>
            <Link href="/dashboard">
              <LayoutDashboard className="h-4 w-4" />
              Open Dashboard
            </Link>
          </Button>
          <Button size="sm" asChild>
            <Link href="/tenders/new">
              <Plus className="h-4 w-4" />
              New Tender Upload
            </Link>
          </Button>
        </div>
      </div>

      <ReadinessPanel />
      <WorkspacePanel />
    </div>
  );
}
