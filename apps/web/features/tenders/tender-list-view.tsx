"use client";

import * as React from "react";
import Link from "next/link";
import { ArrowRight, FolderKanban, Plus, Search, Trash2 } from "lucide-react";
import { useToast } from "@/components/providers/toast-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { AccessibleDialog } from "@/components/ui/dialog";
import { Alert } from "@/components/ui/feedback";
import { Input, Select } from "@/components/ui/form-primitives";
import { PanelLoadingSkeleton } from "@/components/common/loading-states";
import { usePageContext } from "@/features/copilot/hooks/use-page-context";
import { MarketIntelligencePanel } from "@/features/tenders/market-intelligence-panel";
import { useDeleteTenderMutation, useTendersQuery } from "@/hooks/use-axiom";
import { useWorkspaceStore } from "@/stores/workspace-store";

export function TenderListView() {
  const { pushToast } = useToast();
  const { activeWorkspaceId, activeTenderId, setActiveTenderId } = useWorkspaceStore();
  const [search, setSearch] = React.useState("");
  const [statusFilter, setStatusFilter] = React.useState("all");
  usePageContext({
    pageType: "tenders_list",
    activeFilters: { search, statusFilter },
  });
  const [confirmDelete, setConfirmDelete] = React.useState<{ id: string; title: string } | null>(null);

  const tenders = useTendersQuery(activeWorkspaceId ?? undefined, search.trim() || undefined);
  const deleteMutation = useDeleteTenderMutation();

  const filtered = React.useMemo(() => {
    const items = tenders.data?.items ?? [];
    if (statusFilter === "all") return items;
    return items.filter((item) => item.status === statusFilter);
  }, [statusFilter, tenders.data?.items]);

  const handleConfirmDelete = async () => {
    if (!confirmDelete) return;
    try {
      const res = await deleteMutation.mutateAsync(confirmDelete.id);
      if (activeTenderId === confirmDelete.id) {
        setActiveTenderId(null);
      }
      pushToast({
        variant: "healthy",
        title: "Tender Pack Deleted",
        description: `Removed "${confirmDelete.title}" (${res.deleted_documents} document(s), ${res.deleted_export_files} export file(s)).`,
      });
      setConfirmDelete(null);
    } catch (err) {
      pushToast({
        variant: "critical",
        title: "Tender Deletion Denied",
        description: err instanceof Error ? err.message : "Could not delete tender pack.",
      });
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Tender Packs</h1>
          <p className="text-sm text-[var(--axiom-text-secondary)]">
            Search, filter, open, or permanently delete tender packs inside your authorized workspace.
          </p>
        </div>
        <Button asChild>
          <Link href="/tenders/new">
            <Plus className="h-4 w-4" />
            New Tender Upload Wizard
          </Link>
        </Button>
      </div>

      <Card>
        <CardHeader className="pb-3">
          <div className="flex flex-wrap items-center gap-3">
            <div className="relative flex-1 min-w-[220px]">
              <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-[var(--axiom-text-muted)]" />
              <Input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Filter by tender title, reference, or client..."
                className="pl-8"
              />
            </div>
            <Select
              aria-label="Filter by status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="w-44"
            >
              <option value="all">All Statuses</option>
              <option value="draft">Draft</option>
              <option value="ingested">Ingested</option>
              <option value="extracted">Extracted</option>
              <option value="ingested_with_warnings">With Warnings</option>
            </Select>
          </div>
        </CardHeader>
        <CardContent>
          {tenders.isLoading ? (
            <PanelLoadingSkeleton rows={4} />
          ) : tenders.isError ? (
            <Alert variant="critical" title="Failed to Load Tenders">
              {tenders.error instanceof Error ? tenders.error.message : "Backend request error"}
            </Alert>
          ) : filtered.length === 0 ? (
            <div className="py-12 text-center">
              <FolderKanban className="mx-auto mb-3 h-8 w-8 text-[var(--axiom-text-muted)]" />
              <p className="text-sm font-medium">No matching tender packs found</p>
              <p className="mt-1 text-xs text-[var(--axiom-text-secondary)]">
                Create a tender pack and upload documents with the Upload Wizard.
              </p>
              <Button className="mt-4" size="sm" asChild>
                <Link href="/tenders/new">Upload Tender Pack</Link>
              </Button>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-[var(--axiom-border-subtle)] text-[var(--axiom-text-muted)]">
                  <tr>
                    <th className="py-2.5 pr-4 font-semibold">Tender Title</th>
                    <th className="py-2.5 pr-4 font-semibold">Reference</th>
                    <th className="py-2.5 pr-4 font-semibold">Client</th>
                    <th className="py-2.5 pr-4 font-semibold">Profile</th>
                    <th className="py-2.5 pr-4 font-semibold">Docs</th>
                    <th className="py-2.5 pr-4 font-semibold">Status</th>
                    <th className="py-2.5 text-right font-semibold">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--axiom-border-subtle)]">
                  {filtered.map((t) => (
                    <tr key={t.id} className="hover:bg-[var(--axiom-bg-elevated)]/60">
                      <td className="py-3 pr-4 font-semibold text-[var(--axiom-text-primary)]">
                        {t.title}
                      </td>
                      <td className="tabular-nums-engineering py-3 pr-4 text-[var(--axiom-text-secondary)]">
                        {t.tender_reference || "—"}
                      </td>
                      <td className="py-3 pr-4 text-[var(--axiom-text-secondary)]">
                        {t.client_name || "—"}
                      </td>
                      <td className="py-3 pr-4">
                        <Badge variant="default">{t.processing_profile}</Badge>
                      </td>
                      <td className="tabular-nums-engineering py-3 pr-4">{t.document_count}</td>
                      <td className="py-3 pr-4">
                        <Badge
                          variant={
                            t.status === "extracted"
                              ? "healthy"
                              : t.status.includes("failed")
                              ? "critical"
                              : "info"
                          }
                        >
                          {t.status}
                        </Badge>
                      </td>
                      <td className="py-3 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          <Button size="sm" variant="outline" asChild>
                            <Link href={`/tenders/${t.id}`} onClick={() => setActiveTenderId(t.id)}>
                              Open
                              <ArrowRight className="h-3.5 w-3.5" />
                            </Link>
                          </Button>
                          <Button
                            type="button"
                            size="sm"
                            variant="destructive"
                            onClick={() => setConfirmDelete({ id: t.id, title: t.title })}
                            aria-label={`Delete tender ${t.title}`}
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </Button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      <MarketIntelligencePanel workspaceId={activeWorkspaceId ?? undefined} />

      <AccessibleDialog
        open={Boolean(confirmDelete)}
        onClose={() => setConfirmDelete(null)}
        title="Delete Tender Pack & Stored Files"
        description="Permanently remove this tender pack, uploaded binaries, persisted export files, extracted fragments, and ledger rows."
      >
        <div className="space-y-4 text-xs">
          <p className="text-[var(--axiom-text-secondary)]">
            Target tender pack:{" "}
            <span className="font-semibold text-[var(--axiom-text-primary)]">
              {confirmDelete?.title}
            </span>
          </p>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="outline" size="sm" onClick={() => setConfirmDelete(null)}>
              Cancel
            </Button>
            <Button
              type="button"
              variant="destructive"
              size="sm"
              disabled={deleteMutation.isPending}
              onClick={() => void handleConfirmDelete()}
            >
              {deleteMutation.isPending ? "Deleting…" : "Confirm Permanent Delete"}
            </Button>
          </div>
        </div>
      </AccessibleDialog>
    </div>
  );
}
