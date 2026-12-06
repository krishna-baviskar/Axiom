"use client";

import * as React from "react";
import { Building2, Plus } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert } from "@/components/ui/feedback";
import { Input, Label } from "@/components/ui/form-primitives";
import { PanelLoadingSkeleton } from "@/components/common/loading-states";
import { useCreateWorkspaceMutation, useWorkspacesQuery } from "@/hooks/use-axiom";
import { useWorkspaceStore } from "@/stores/workspace-store";

export function WorkspacePanel() {
  const workspaces = useWorkspacesQuery();
  const createMutation = useCreateWorkspaceMutation();
  const { activeWorkspaceId, setActiveWorkspaceId } = useWorkspaceStore();

  const [name, setName] = React.useState("");
  const [slug, setSlug] = React.useState("");
  const [description, setDescription] = React.useState("");

  React.useEffect(() => {
    if (!activeWorkspaceId && workspaces.data?.items[0]) {
      setActiveWorkspaceId(workspaces.data.items[0].id);
    }
  }, [activeWorkspaceId, workspaces.data, setActiveWorkspaceId]);

  const handleSubmit = (event: React.FormEvent) => {
    event.preventDefault();
    if (!name.trim() || !slug.trim()) return;
    createMutation.mutate(
      {
        name: name.trim(),
        slug: slug.trim().toLowerCase(),
        description: description.trim() || null,
      },
      {
        onSuccess: (created) => {
          setName("");
          setSlug("");
          setDescription("");
          setActiveWorkspaceId(created.id);
        },
      }
    );
  };

  if (workspaces.isLoading) {
    return <PanelLoadingSkeleton rows={3} />;
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Building2 className="h-4 w-4 text-blue-400" />
          Engineering Workspaces
        </CardTitle>
        <CardDescription>
          Ownership-isolated sales engineering workspaces persisted in SQLite WAL / PostgreSQL.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-6 lg:grid-cols-2">
        <div className="space-y-2">
          {workspaces.isError ? (
            <Alert variant="critical" title="Failed to Load Workspaces">
              {workspaces.error instanceof Error ? workspaces.error.message : "Request failed"}
            </Alert>
          ) : workspaces.data && workspaces.data.items.length === 0 ? (
            <Alert variant="info" title="No Workspaces Yet">
              Create your first engineering workspace on the right to organize tender packs.
            </Alert>
          ) : (
            workspaces.data?.items.map((ws) => {
              const isSelected = ws.id === activeWorkspaceId;
              return (
                <button
                  key={ws.id}
                  type="button"
                  onClick={() => setActiveWorkspaceId(ws.id)}
                  className={`flex w-full items-center justify-between rounded-md border px-3.5 py-2.5 text-left transition-colors ${
                    isSelected
                      ? "border-blue-500/60 bg-blue-500/10"
                      : "border-[#263244] bg-[#0b0f14] hover:border-[#36475f]"
                  }`}
                >
                  <div>
                    <div className="text-sm font-medium text-[#f3f6fa]">{ws.name}</div>
                    <div className="tabular-nums-engineering text-xs text-[#6b7e95]">{ws.slug}</div>
                  </div>
                  <Badge variant={isSelected ? "info" : "default"}>
                    {isSelected ? "Active" : "Select"}
                  </Badge>
                </button>
              );
            })
          )}
        </div>

        <form onSubmit={handleSubmit} className="space-y-3 rounded-md border border-[#263244] bg-[#0b0f14] p-4">
          <div className="text-xs font-semibold uppercase tracking-wide text-[#9fb0c4]">
            Create Workspace
          </div>
          {createMutation.isError ? (
            <Alert variant="critical" title="Creation Failed">
              {createMutation.error instanceof Error
                ? createMutation.error.message
                : "Could not create workspace"}
            </Alert>
          ) : null}
          <div className="space-y-1">
            <Label htmlFor="ws-name">Workspace Name</Label>
            <Input
              id="ws-name"
              placeholder="e.g. Petrochemical Proposals EMEA"
              value={name}
              onChange={(e) => {
                const nextName = e.target.value;
                setName(nextName);
                if (!slug) {
                  setSlug(
                    nextName
                      .toLowerCase()
                      .replace(/[^a-z0-9]+/g, "-")
                      .replace(/^-|-$/g, "")
                  );
                }
              }}
              required
            />
          </div>
          <div className="space-y-1">
            <Label htmlFor="ws-slug">Slug Identifier</Label>
            <Input
              id="ws-slug"
              placeholder="petrochem-emea"
              value={slug}
              onChange={(e) => setSlug(e.target.value)}
              pattern="^[a-z0-9]+(?:-[a-z0-9]+)*$"
              required
            />
          </div>
          <div className="space-y-1">
            <Label htmlFor="ws-desc">Description</Label>
            <Input
              id="ws-desc"
              placeholder="Optional scope or team description"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
          </div>
          <Button type="submit" size="sm" disabled={createMutation.isPending}>
            <Plus className="h-3.5 w-3.5" />
            {createMutation.isPending ? "Creating…" : "Create Workspace"}
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
