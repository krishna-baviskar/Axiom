"use client";

import * as React from "react";
import {
  Background,
  Controls,
  type Edge,
  Handle,
  MiniMap,
  type Node,
  type NodeProps,
  Position,
  ReactFlow,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { GitBranch, Loader2, Maximize2, Search } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert } from "@/components/ui/feedback";
import { Input, Select } from "@/components/ui/form-primitives";
import { PanelLoadingSkeleton } from "@/components/common/loading-states";
import { usePageContext } from "@/features/copilot/hooks/use-page-context";
import { useGraphSummaryQuery } from "@/hooks/use-axiom";
import { axiomApi } from "@/lib/api-client";

interface AxiomGraphNodeData extends Record<string, unknown> {
  label: string;
  category: string;
  subtitle?: string;
  degree?: number;
  selected?: boolean;
}

const NODE_COLORS: Record<string, string> = {
  document: "border-cyan-500/60 bg-cyan-950/50 text-cyan-100",
  amendment: "border-amber-500/70 bg-amber-950/50 text-amber-100",
  pump: "border-teal-500/70 bg-teal-950/50 text-teal-100",
  technical_requirement: "border-emerald-500/60 bg-emerald-950/40 text-emerald-100",
  commercial_obligation: "border-purple-500/60 bg-purple-950/40 text-purple-100",
  finding: "border-red-500/60 bg-red-950/50 text-red-100",
  evidence: "border-slate-500/60 bg-slate-900/70 text-slate-200",
};

function AxiomGraphNode({ data }: NodeProps<Node<AxiomGraphNodeData>>) {
  const palette = NODE_COLORS[data.category] ?? NODE_COLORS.evidence;
  return (
    <div
      className={`min-w-[160px] max-w-[210px] rounded-lg border px-3 py-2 text-xs shadow-sm ${palette} ${
        data.selected ? "ring-2 ring-[var(--axiom-accent-secondary)]" : ""
      }`}
    >
      <Handle type="target" position={Position.Left} className="h-2 w-2" />
      <div className="text-[9px] font-bold uppercase tracking-wider opacity-80">
        {data.category.replaceAll("_", " ")}
      </div>
      <div className="mt-0.5 truncate font-semibold">{data.label}</div>
      {data.subtitle ? <div className="mt-0.5 truncate text-[10px] opacity-75">{data.subtitle}</div> : null}
      <Handle type="source" position={Position.Right} className="h-2 w-2" />
    </div>
  );
}

const nodeTypes = { axiomNode: AxiomGraphNode };

export function KnowledgeGraphView({ tenderId }: { tenderId: string }) {
  const [nodeTypeFilter, setNodeTypeFilter] = React.useState("");
  const [search, setSearch] = React.useState("");
  const summary = useGraphSummaryQuery(
    tenderId,
    nodeTypeFilter || undefined,
    search.trim() || undefined
  );

  const [nodes, setNodes] = React.useState<Array<Node<AxiomGraphNodeData>>>([]);
  const [edges, setEdges] = React.useState<Edge[]>([]);
  const [selectedNode, setSelectedNode] = React.useState<AxiomGraphNodeData | null>(null);
  const [selectedNodeId, setSelectedNodeId] = React.useState<string | null>(null);
  const [expanding, setExpanding] = React.useState(false);

  usePageContext({
    pageType: "graph",
    selectedPumpId: selectedNode?.category === "pump" ? selectedNodeId : null,
    selectedRequirementId: selectedNode?.category === "technical_requirement" ? selectedNodeId : null,
    selectedDocumentId:
      selectedNode?.category === "document" || selectedNode?.category === "amendment"
        ? selectedNodeId
        : null,
    selectedFindingId: selectedNode?.category === "finding" ? selectedNodeId : null,
    activeFilters: { nodeTypeFilter, search },
    interactionState: { selectedNodeId, selectedNodeLabel: selectedNode?.label ?? null },
  });

  // Initialize bounded lazy root layout from backend summary (<= 24 initial nodes)
  React.useEffect(() => {
    const list = (summary.data?.nodes ?? []).slice(0, 24);
    const cols = 4;
    const laidOut: Array<Node<AxiomGraphNodeData>> = list.map((item, idx) => ({
      id: item.id,
      type: "axiomNode",
      position: {
        x: (idx % cols) * 250 + 30,
        y: Math.floor(idx / cols) * 115 + 30,
      },
      data: {
        label: item.label,
        category: item.node_type,
        subtitle: item.subtitle ?? undefined,
        degree: item.degree,
        selected: item.id === selectedNodeId,
      },
    }));
    setNodes(laidOut);
  }, [selectedNodeId, summary.data?.nodes]);

  const handleExpandNode = async (targetId: string, nodeData?: AxiomGraphNodeData) => {
    setSelectedNodeId(targetId);
    if (nodeData) setSelectedNode(nodeData);
    setExpanding(true);
    try {
      const hood = await axiomApi.getGraphNeighborhood(tenderId, targetId, 1);
      setNodes((prev) => {
        const existing = new Map(prev.map((n) => [n.id, n]));
        const centerPos = existing.get(targetId)?.position ?? { x: 240, y: 180 };
        const newNodes = hood.nodes.filter((hn) => !existing.has(hn.id));
        newNodes.forEach((hn, idx) => {
          const angle = (idx / Math.max(1, newNodes.length)) * Math.PI * 2;
          existing.set(hn.id, {
            id: hn.id,
            type: "axiomNode",
            position: {
              x: centerPos.x + Math.cos(angle) * 230,
              y: centerPos.y + Math.sin(angle) * 160,
            },
            data: {
              label: hn.label || hn.id.slice(0, 12),
              category: hn.category || hn.node_type,
              subtitle: `Distance ${hn.distance}`,
            },
          });
        });
        return Array.from(existing.values()).map((n) => ({
          ...n,
          data: { ...n.data, selected: n.id === targetId },
        }));
      });

      setEdges((prev) => {
        const seen = new Set(prev.map((e) => e.id));
        const next = [...prev];
        for (const e of hood.edges) {
          const eid = `${e.source_id}->${e.relation_type}->${e.target_id}`;
          const touchesCenter = e.source_id === targetId || e.target_id === targetId;
          if (!seen.has(eid)) {
            seen.add(eid);
            next.push({
              id: eid,
              source: e.source_id,
              target: e.target_id,
              label: e.relation_type.replaceAll("_", " "),
              animated: touchesCenter,
              style: {
                stroke: touchesCenter ? "#22d3ee" : "#475569",
                strokeWidth: touchesCenter ? 2 : 1,
              },
            });
          }
        }
        return next;
      });
    } finally {
      setExpanding(false);
    }
  };

  if (summary.isLoading) return <PanelLoadingSkeleton rows={5} />;

  if (summary.isError) {
    return (
      <Alert variant="critical" title="Knowledge Graph Unavailable">
        {summary.error instanceof Error ? summary.error.message : "Failed loading graph."}
      </Alert>
    );
  }

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <CardTitle className="flex items-center gap-2 text-base">
                <GitBranch className="h-4 w-4 text-[var(--axiom-accent-secondary)]" />
                Cross-Document Knowledge Graph ({summary.data?.total_nodes ?? 0} nodes ·{" "}
                {summary.data?.total_edges ?? 0} edges)
              </CardTitle>
              <CardDescription>
                Bounded lazy graph rendering: click any node to expand its depth-1 relationships.
              </CardDescription>
            </div>
            {expanding ? (
              <Badge variant="info" className="gap-1">
                <Loader2 className="h-3 w-3 animate-spin" />
                Expanding neighborhood...
              </Badge>
            ) : null}
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative flex-1 min-w-[200px]">
              <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-[var(--axiom-text-muted)]" />
              <Input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search node label (pump tag, parameter, filename)..."
                className="pl-8"
              />
            </div>
            <Select
              aria-label="Filter node type"
              value={nodeTypeFilter}
              onChange={(e) => setNodeTypeFilter(e.target.value)}
              className="w-52"
            >
              <option value="">All Node Types</option>
              <option value="document">Documents</option>
              <option value="amendment">Amendments</option>
              <option value="pump">Pumps</option>
              <option value="technical_requirement">Technical Requirements</option>
              <option value="commercial_obligation">Commercial Obligations</option>
              <option value="finding">Findings</option>
              <option value="evidence">Evidence Fragments</option>
            </Select>
            <Button
              size="sm"
              variant="outline"
              onClick={() => {
                setEdges([]);
                setSelectedNodeId(null);
                setSelectedNode(null);
              }}
            >
              <Maximize2 className="h-3.5 w-3.5" />
              Reset Expansion
            </Button>
          </div>

          <div className="grid gap-4 lg:grid-cols-12">
            <div className="h-[520px] rounded-lg border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-canvas)] lg:col-span-9">
              <ReactFlow
                nodes={nodes}
                edges={edges}
                nodeTypes={nodeTypes}
                fitView
                onNodeClick={(_, node) => void handleExpandNode(node.id, node.data)}
              >
                <Background />
                <Controls />
                <MiniMap />
              </ReactFlow>
            </div>

            <div className="space-y-3 rounded-lg border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-canvas)] p-4 text-xs lg:col-span-3">
              <div className="font-semibold text-[var(--axiom-text-primary)]">Node Inspector</div>
              {selectedNode && selectedNodeId ? (
                <div className="space-y-2">
                  <Badge variant="info">{selectedNode.category}</Badge>
                  <div className="font-semibold">{selectedNode.label}</div>
                  {selectedNode.subtitle ? (
                    <p className="text-[var(--axiom-text-secondary)]">{selectedNode.subtitle}</p>
                  ) : null}
                  <div className="tabular-nums-engineering text-[10px] text-[var(--axiom-text-muted)]">
                    ID: {selectedNodeId}
                  </div>
                </div>
              ) : (
                <p className="text-[var(--axiom-text-muted)]">
                  Click any node in the graph canvas to highlight relationships and inspect metadata.
                </p>
              )}

              <div className="border-t border-[var(--axiom-border-subtle)] pt-3">
                <div className="mb-1.5 text-[10px] font-semibold uppercase text-[var(--axiom-text-muted)]">
                  Entity Breakdown
                </div>
                <div className="space-y-1">
                  {Object.entries(summary.data?.type_counts ?? {}).map(([k, count]) => (
                    <div key={k} className="flex justify-between text-[11px]">
                      <span className="capitalize">{k.replaceAll("_", " ")}</span>
                      <span className="tabular-nums-engineering font-semibold">{count}</span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
