"use client";

import * as React from "react";
import Link from "next/link";
import { ArrowRight, ArrowUpDown, Cpu, Search } from "lucide-react";
import {
  getCoreRowModel,
  getSortedRowModel,
  type LegacyColumnDef,
  useLegacyTable,
} from "@tanstack/react-table/legacy";
import { flexRender } from "@tanstack/react-table";
import type { PumpEntityResponse, RequirementResponse, ValidationFindingResponse } from "@axiom/contracts";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert } from "@/components/ui/feedback";
import { Input, Select } from "@/components/ui/form-primitives";
import { PanelLoadingSkeleton } from "@/components/common/loading-states";
import { usePageContext } from "@/features/copilot/hooks/use-page-context";
import { useSelectionContext } from "@/features/copilot/hooks/use-selection-context";
import { useFindingsQuery, usePumpsQuery, useRequirementsQuery } from "@/hooks/use-axiom";

interface PumpTableRow {
  pump: PumpEntityResponse;
  ratedFlow: string;
  headOrPressure: string;
  motorOutput: string;
  dynamicSummary: string;
  findingsCount: number;
}

const KNOWN_TABLE_PARAMS = new Set([
  "rated_flow",
  "flow_rate",
  "differential_head",
  "total_dynamic_head",
  "discharge_pressure",
  "motor_power",
  "rated_motor_power",
  "shaft_power",
]);

function pickReqDisplay(reqs: RequirementResponse[], keys: string[]): string {
  for (const key of keys) {
    const match = reqs.find((r) => r.parameter_key.toLowerCase().includes(key));
    if (match) {
      return `${match.original_value}${match.original_unit ? ` ${match.original_unit}` : ""}`;
    }
  }
  return "Not stated";
}

export function PumpExplorerView({ tenderId }: { tenderId: string }) {
  const pumps = usePumpsQuery(tenderId);
  const requirements = useRequirementsQuery(tenderId);
  const findings = useFindingsQuery(tenderId);

  const [search, setSearch] = React.useState("");
  const [lifecycleFilter, setLifecycleFilter] = React.useState("all");
  const [completenessFilter, setCompletenessFilter] = React.useState("all");
  const [sorting, setSorting] = React.useState<Array<{ id: string; desc: boolean }>>([]);
  const { askCopilotAbout } = useSelectionContext();
  usePageContext({
    pageType: "pumps",
    activeFilters: { search, lifecycleFilter, completenessFilter },
  });

  const reqsByPump = React.useMemo(() => {
    const map = new Map<string, RequirementResponse[]>();
    for (const r of requirements.data?.items ?? []) {
      if (!r.entity_id) continue;
      const list = map.get(r.entity_id) ?? [];
      list.push(r);
      map.set(r.entity_id, list);
    }
    return map;
  }, [requirements.data?.items]);

  const findingsByPump = React.useMemo(() => {
    const map = new Map<string, ValidationFindingResponse[]>();
    for (const f of findings.data?.items ?? []) {
      if (!f.entity_id) continue;
      const list = map.get(f.entity_id) ?? [];
      list.push(f);
      map.set(f.entity_id, list);
    }
    return map;
  }, [findings.data?.items]);

  const rows: PumpTableRow[] = React.useMemo(() => {
    const q = search.trim().toLowerCase();
    return (pumps.data?.items ?? [])
      .filter((p) => {
        if (lifecycleFilter !== "all" && p.lifecycle_class !== lifecycleFilter) return false;
        if (completenessFilter !== "all" && p.completeness_status !== completenessFilter) return false;
        if (q) {
          const hay = `${p.primary_tag} ${p.service_name ?? ""} ${p.pump_type ?? ""} ${p.aliases_json.join(" ")}`.toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      })
      .map((pump) => {
        const preqs = reqsByPump.get(pump.id) ?? [];
        const extras = preqs
          .filter((r) => !KNOWN_TABLE_PARAMS.has(r.parameter_key))
          .slice(0, 3)
          .map((r) => `${r.parameter_label}: ${r.original_value}${r.original_unit ? ` ${r.original_unit}` : ""}`);
        return {
          pump,
          ratedFlow: pickReqDisplay(preqs, ["rated_flow", "flow"]),
          headOrPressure: pickReqDisplay(preqs, ["head", "pressure"]),
          motorOutput: pickReqDisplay(preqs, ["motor_power", "shaft_power", "power"]),
          dynamicSummary: extras.join(" · ") || "—",
          findingsCount: (findingsByPump.get(pump.id) ?? []).length,
        };
      });
  }, [
    completenessFilter,
    findingsByPump,
    lifecycleFilter,
    pumps.data?.items,
    reqsByPump,
    search,
  ]);

  const columns: LegacyColumnDef<PumpTableRow>[] = React.useMemo(
    () => [
      {
        id: "identity",
        header: "Pump Identity",
        accessorFn: (row) => row.pump.primary_tag,
        cell: ({ row }) => (
          <div>
            <Link
              href={`/tenders/${tenderId}/pumps/${row.original.pump.id}`}
              className="font-semibold text-[var(--axiom-accent-secondary)] hover:underline"
            >
              {row.original.pump.primary_tag}
            </Link>
            <div className="text-[11px] text-[var(--axiom-text-muted)]">
              {row.original.pump.pump_type || row.original.pump.lifecycle_class}
            </div>
          </div>
        ),
      },
      {
        id: "application",
        header: "Application",
        accessorFn: (row) => row.pump.service_name ?? "",
        cell: ({ row }) => (
          <div>
            <div>{row.original.pump.service_name || "Unassigned service"}</div>
            <div className="text-[10px] text-[var(--axiom-text-muted)]">
              {row.original.pump.lifecycle_class}
            </div>
          </div>
        ),
      },
      {
        id: "quantity",
        header: "Quantity",
        accessorFn: (row) => row.pump.quantity_requested ?? -1,
        cell: ({ row }) => (
          <div className="tabular-nums-engineering">
            <strong>
              {row.original.pump.quantity_requested != null
                ? row.original.pump.quantity_requested
                : "N/A"}
            </strong>
            {row.original.pump.quantity_raw ? (
              <div className="text-[10px] text-[var(--axiom-text-muted)]">
                {row.original.pump.quantity_raw}
              </div>
            ) : null}
          </div>
        ),
      },
      {
        id: "ratedFlow",
        header: "Rated Flow",
        accessorFn: (row) => row.ratedFlow,
        cell: ({ row }) => <span className="tabular-nums-engineering">{row.original.ratedFlow}</span>,
      },
      {
        id: "headOrPressure",
        header: "Head / Pressure",
        accessorFn: (row) => row.headOrPressure,
        cell: ({ row }) => (
          <span className="tabular-nums-engineering">{row.original.headOrPressure}</span>
        ),
      },
      {
        id: "motorOutput",
        header: "Motor Output",
        accessorFn: (row) => row.motorOutput,
        cell: ({ row }) => <span className="tabular-nums-engineering">{row.original.motorOutput}</span>,
      },
      {
        id: "dynamicParams",
        header: "Dynamic Parameters",
        accessorFn: (row) => row.dynamicSummary,
        cell: ({ row }) => (
          <span className="block max-w-[210px] truncate text-[11px] text-[var(--axiom-text-secondary)]">
            {row.original.dynamicSummary}
          </span>
        ),
      },
      {
        id: "status",
        header: "Resolution",
        accessorFn: (row) => row.pump.completeness_status,
        cell: ({ row }) => (
          <Badge variant={row.original.pump.completeness_status === "complete" ? "healthy" : "warning"}>
            {row.original.pump.completeness_status}
          </Badge>
        ),
      },
      {
        id: "findings",
        header: "Findings",
        accessorFn: (row) => row.findingsCount,
        cell: ({ row }) => (
          <Badge variant={row.original.findingsCount > 0 ? "warning" : "default"}>
            {row.original.findingsCount}
          </Badge>
        ),
      },
      {
        id: "action",
        header: "",
        cell: ({ row }) => (
          <div className="flex items-center gap-1.5">
            <Button
              size="sm"
              variant="ghost"
              onClick={() =>
                askCopilotAbout(
                  `Inspect pump ${row.original.pump.primary_tag} (${row.original.pump.lifecycle_class}) specs, quantity, and findings.`,
                  { selectedPumpId: row.original.pump.id }
                )
              }
            >
              Ask
            </Button>
            <Button size="sm" variant="outline" asChild>
              <Link href={`/tenders/${tenderId}/pumps/${row.original.pump.id}`}>
                Inspect
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </Button>
          </div>
        ),
      },
    ],
    [askCopilotAbout, tenderId]
  );

  const table = useLegacyTable({
    data: rows,
    columns,
    state: { sorting },
    onSortingChange: setSorting,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
  });

  if (pumps.isLoading || requirements.isLoading) {
    return <PanelLoadingSkeleton rows={5} />;
  }

  if (pumps.isError) {
    return (
      <Alert variant="critical" title="Failed to Load Pump Entities">
        {pumps.error instanceof Error ? pumps.error.message : "Server error"}
      </Alert>
    );
  }

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Cpu className="h-4 w-4 text-[var(--axiom-accent-primary)]" />
            Discovered Pumps &amp; Equipment Lifecycle Schedule ({rows.length})
          </CardTitle>
          <CardDescription>
            Click any pump tag to inspect technical parameters, source evidence citations, revisions, and physics findings.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="flex flex-wrap items-center gap-3">
            <div className="relative flex-1 min-w-[200px]">
              <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-[var(--axiom-text-muted)]" />
              <Input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search tag, alias, service, or pump type..."
                className="pl-8"
              />
            </div>
            <Select
              aria-label="Filter lifecycle class"
              value={lifecycleFilter}
              onChange={(e) => setLifecycleFilter(e.target.value)}
              className="w-48"
            >
              <option value="all">All Lifecycle Classes</option>
              <option value="new_equipment">New Equipment Requested</option>
              <option value="existing_equipment">Existing Plant Asset</option>
              <option value="dismantle">Dismantle / Removal</option>
              <option value="spare_part">Spare Part</option>
              <option value="installation_service">Installation Service</option>
              <option value="non_pump_equipment">Non-Pump Auxiliary</option>
              <option value="unresolved">Unresolved</option>
            </Select>
            <Select
              aria-label="Filter resolution completeness"
              value={completenessFilter}
              onChange={(e) => setCompletenessFilter(e.target.value)}
              className="w-40"
            >
              <option value="all">All Completeness</option>
              <option value="complete">Complete</option>
              <option value="partial">Partial</option>
            </Select>
          </div>

          {rows.length === 0 ? (
            <Alert variant="info" title="No Matching Equipment Found">
              Run tender extraction or relax your filters to view extracted pumps and dynamic parameters.
            </Alert>
          ) : (
            <div className="overflow-x-auto rounded-md border border-[var(--axiom-border-subtle)]">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-elevated)] text-[var(--axiom-text-secondary)]">
                  {table.getHeaderGroups().map((hg) => (
                    <tr key={hg.id}>
                      {hg.headers.map((header) => (
                        <th key={header.id} className="px-3 py-2.5 font-semibold whitespace-nowrap">
                          {header.isPlaceholder ? null : header.column.getCanSort() ? (
                            <button
                              type="button"
                              onClick={header.column.getToggleSortingHandler()}
                              className="inline-flex items-center gap-1 hover:text-[var(--axiom-text-primary)]"
                            >
                              {flexRender(header.column.columnDef.header, header.getContext())}
                              <ArrowUpDown className="h-3 w-3 opacity-60" />
                            </button>
                          ) : (
                            flexRender(header.column.columnDef.header, header.getContext())
                          )}
                        </th>
                      ))}
                    </tr>
                  ))}
                </thead>
                <tbody className="divide-y divide-[var(--axiom-border-subtle)]">
                  {table.getRowModel().rows.map((row) => (
                    <tr key={row.id} className="hover:bg-[var(--axiom-bg-elevated)]/60">
                      {row.getVisibleCells().map((cell) => (
                        <td key={cell.id} className="px-3 py-2.5 align-top">
                          {flexRender(cell.column.columnDef.cell, cell.getContext())}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
