"use client";

import * as React from "react";
import { ChevronDown, ChevronUp } from "lucide-react";

export function CopilotTable({
  title,
  columns,
  rows,
}: {
  title?: string | null;
  columns: string[];
  rows: string[][];
}) {
  const [expanded, setExpanded] = React.useState(false);
  const visibleRows = expanded ? rows : rows.slice(0, 6);

  return (
    <div className="overflow-hidden rounded-md border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-surface)]">
      {title ? (
        <div className="flex items-center justify-between border-b border-[var(--axiom-border-subtle)] px-2.5 py-1.5 text-[11px] font-semibold">
          <span>{title}</span>
          {rows.length > 6 ? (
            <button
              type="button"
              onClick={() => setExpanded((p) => !p)}
              className="inline-flex items-center gap-0.5 text-[10px] text-[var(--axiom-accent-secondary)]"
            >
              {expanded ? (
                <>
                  Show fewer <ChevronUp className="h-3 w-3" />
                </>
              ) : (
                <>
                  All {rows.length} <ChevronDown className="h-3 w-3" />
                </>
              )}
            </button>
          ) : null}
        </div>
      ) : null}
      <div className="overflow-x-auto">
        <table className="w-full text-left text-[11px]">
          <thead className="bg-[var(--axiom-bg-canvas)] text-[10px] uppercase text-[var(--axiom-text-muted)]">
            <tr>
              {columns.map((col) => (
                <th key={col} className="px-2 py-1.5 font-medium">
                  {col}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--axiom-border-subtle)]">
            {visibleRows.map((row, rIdx) => {
              const cells = Array.isArray(row) ? row : columns.map((col) => String((row as Record<string, unknown>)[col] ?? ""));
              return (
                <tr key={rIdx}>
                  {cells.map((cell, cIdx) => (
                    <td key={cIdx} className="px-2 py-1.5 tabular-nums-engineering text-[var(--axiom-text-primary)]">
                      {cell}
                    </td>
                  ))}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
