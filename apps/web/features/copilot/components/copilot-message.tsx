"use client";

import * as React from "react";
import { AlertTriangle, Check, Copy, RefreshCw, ShieldCheck } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { CopilotActionCard } from "@/features/copilot/components/copilot-action-card";
import { CopilotChart } from "@/features/copilot/components/copilot-chart";
import { CopilotDiagnosticsDrawer } from "@/features/copilot/components/copilot-diagnostics";
import { CopilotSourceCitations } from "@/features/copilot/components/copilot-source-citations";
import { CopilotTable } from "@/features/copilot/components/copilot-table";
import { CopilotToolStatus } from "@/features/copilot/components/copilot-tool-status";
import {
  parseSafeInlineTokens,
  parseSafeMarkdownLines,
  type SafeInlineToken,
} from "@/features/copilot/lib/message-renderer";

function renderInlineTokens(tokens: SafeInlineToken[], keyPrefix: string): React.ReactNode[] {
  return tokens.map((tok, idx) => {
    const key = `${keyPrefix}-${idx}`;
    if (tok.kind === "code") {
      return (
        <code
          key={key}
          className="rounded bg-[var(--axiom-bg-canvas)] px-1 py-0.5 font-mono text-[11px] text-[var(--axiom-accent-secondary)]"
        >
          {tok.text}
        </code>
      );
    }
    if (tok.kind === "bold") {
      return (
        <strong key={key} className="font-semibold text-[var(--axiom-text-primary)]">
          {renderInlineTokens(tok.children, key)}
        </strong>
      );
    }
    if (tok.kind === "italic") {
      return (
        <em key={key} className="italic">
          {renderInlineTokens(tok.children, key)}
        </em>
      );
    }
    return <React.Fragment key={key}>{tok.text}</React.Fragment>;
  });
}

function SafeInlineText({ text, idPrefix }: { text: string; idPrefix: string }) {
  return <>{renderInlineTokens(parseSafeInlineTokens(text), idPrefix)}</>;
}
import type {
  CopilotMessageResponse,
  CopilotResponseBlock,
  CopilotUIAction,
} from "@/features/copilot/types/copilot";

function ResponseBlockRenderer({ block }: { block: CopilotResponseBlock }) {
  const payload = (block.payload ?? {}) as Record<string, unknown>;
  if (block.block_type === "kpi_grid") {
    const items = (payload.items as Array<{ label: string; value: string; method?: string }>) || [];
    return (
      <div className="space-y-1.5">
        {block.title ? (
          <div className="text-[11px] font-semibold text-[var(--axiom-text-primary)]">{block.title}</div>
        ) : null}
        <div className="grid grid-cols-2 gap-1.5">
          {items.map((it, idx) => (
            <div
              key={`${it.label}-${idx}`}
              className="rounded-md border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-canvas)] p-2"
              title={it.method || undefined}
            >
              <div className="text-[10px] text-[var(--axiom-text-muted)]">{it.label}</div>
              <div className="tabular-nums-engineering text-xs font-bold text-[var(--axiom-text-primary)]">
                {it.value}
              </div>
            </div>
          ))}
        </div>
      </div>
    );
  }
  if (block.block_type === "table") {
    const rawRows = (payload.rows as Array<unknown>) || [];
    let columns = Array.isArray(payload.columns) ? (payload.columns as unknown[]).map((c) => String(c)) : [];
    const normalizedRows: string[][] = [];
    for (const r of rawRows) {
      if (Array.isArray(r)) {
        normalizedRows.push(r.map((cell) => (cell === null || cell === undefined ? "" : String(cell))));
      } else if (r && typeof r === "object") {
        const obj = r as Record<string, unknown>;
        if (columns.length === 0) {
          columns = Object.keys(obj);
        }
        normalizedRows.push(
          columns.map((col) => {
            const val = obj[col];
            if (val === null || val === undefined) return "";
            if (typeof val === "object") return JSON.stringify(val);
            return String(val);
          })
        );
      }
    }
    if (columns.length === 0 && normalizedRows[0]) {
      columns = normalizedRows[0].map((_, idx) => `Column ${idx + 1}`);
    }
    return <CopilotTable title={block.title} columns={columns} rows={normalizedRows} />;
  }
  if (block.block_type === "chart") {
    const series = (payload.series as Array<{ label: string; value: number; unit?: string }>) || [];
    return <CopilotChart title={block.title || "Chart"} series={series} />;
  }
  if (block.block_type === "revision_diff") {
    const items =
      (payload.items as Array<Record<string, unknown>>) ||
      (payload.deltas as Array<Record<string, unknown>>) ||
      [];
    return (
      <div className="space-y-1.5 rounded-md border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-canvas)] p-2 text-[11px]">
        <div className="font-semibold text-[var(--axiom-text-primary)]">{block.title || "Revision Diff"}</div>
        {items.map((it, i) => (
          <div key={i} className="rounded border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-surface)] px-2 py-1">
            <div className="font-medium">{String(it.parameter ?? it.parameter_or_category ?? "Parameter")}</div>
            <div className="text-[10px] text-[var(--axiom-text-secondary)]">
              {String(it.previous_value ?? "initial")} → <strong>{String(it.new_value ?? "")}</strong>
            </div>
          </div>
        ))}
      </div>
    );
  }
  if (block.block_type === "engineering_calc") {
    return (
      <div className="rounded-md border border-[var(--axiom-accent-primary)]/40 bg-[var(--axiom-bg-canvas)] p-2.5 text-[11px]">
        <div className="mb-1 flex items-center justify-between gap-2">
          <span className="font-semibold text-[var(--axiom-accent-primary)]">
            {block.title || "Engineering Calculation"}
          </span>
          <Badge variant={block.fact_kind === "hypothetical_scenario" ? "warning" : "info"} className="text-[9px]">
            {block.fact_kind.replaceAll("_", " ")}
          </Badge>
        </div>
        {payload.equation ? (
          <div className="font-mono text-[10px] text-[var(--axiom-text-secondary)]">
            {String(payload.equation)}
          </div>
        ) : null}
        {payload.hydraulic_power_kw ? (
          <div>Hydraulic Power: <strong>{String(payload.hydraulic_power_kw)} kW</strong></div>
        ) : null}
        {payload.shaft_power_kw ? (
          <div>Shaft Power: <strong>{String(payload.shaft_power_kw)} kW</strong></div>
        ) : null}
        {payload.motor_sufficient !== undefined ? (
          <div>
            Motor Verdict: <strong>{payload.motor_sufficient ? "SUFFICIENT" : "UNDERSIZED"}</strong>
          </div>
        ) : null}
      </div>
    );
  }
  if (block.block_type === "warning") {
    return (
      <div className="flex items-start gap-2 rounded-md border border-[var(--axiom-status-warning)]/40 bg-[var(--axiom-status-warning-tint)] p-2 text-[11px]">
        <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--axiom-status-warning)]" />
        <span>{String(payload.message ?? block.title ?? "Warning")}</span>
      </div>
    );
  }
  return null;
}

export function CopilotMessage({
  message,
  onTriggerAction,
  onRegenerate,
  onSelectFollowup,
}: {
  message: CopilotMessageResponse;
  onTriggerAction: (act: CopilotUIAction) => void;
  onRegenerate?: () => void;
  onSelectFollowup?: (q: string) => void;
}) {
  const [copied, setCopied] = React.useState(false);

  if (message.role === "user") {
    return (
      <div className="flex justify-end">
        <div className="max-w-[88%] rounded-lg bg-[var(--axiom-accent-primary)] px-3 py-2 text-xs text-white">
          <p className="whitespace-pre-wrap leading-relaxed">{message.content}</p>
        </div>
      </div>
    );
  }

  const lines = parseSafeMarkdownLines(message.content);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(message.content);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      // clipboard unavailable
    }
  };

  const toolSummaries = message.tool_summaries ?? [];
  const blocks = (message.blocks ?? []).filter(
    (b) =>
      b.block_type !== "action_bar" &&
      !(
        b.block_type === "warning" &&
        (b.title === "External AI Model Blocked by Privacy Mode" ||
          b.title === "AI Provider Fallback to Deterministic Engine")
      )
  );
  const unresolvedList = message.unresolved_information ?? [];
  const citations = message.citations ?? [];
  const actions = message.actions ?? [];
  const followups = message.suggested_followups ?? [];

  return (
    <div className="space-y-2 rounded-lg border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-surface)] p-3 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-1.5">
        <div className="flex flex-wrap items-center gap-1">
          <Badge
            variant={
              message.verification_status === "incomplete_cancelled" ||
              message.verification_status === "failed"
                ? "critical"
                : message.verification_status === "partially_verified"
                ? "warning"
                : "healthy"
            }
            className="gap-1 text-[9px]"
          >
            <ShieldCheck className="h-2.5 w-2.5" />
            <span>{message.verification_status.replaceAll("_", " ")}</span>
          </Badge>
          {typeof message.applicable_revision === "number" ? (
            <Badge variant="default" className="tabular-nums-engineering text-[9px]">
              Rev #{message.applicable_revision}
            </Badge>
          ) : null}
          {message.model_id ? (
            <Badge variant="info" className="text-[9px]">
              {message.provider_id}:{message.model_id}
            </Badge>
          ) : null}
        </div>
        <div className="flex items-center gap-0.5">
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="h-6 w-6"
            aria-label="Copy assistant response"
            onClick={() => void handleCopy()}
          >
            {copied ? <Check className="h-3 w-3 text-[var(--axiom-status-healthy)]" /> : <Copy className="h-3 w-3" />}
          </Button>
          {onRegenerate ? (
            <Button
              type="button"
              variant="ghost"
              size="icon"
              className="h-6 w-6"
              aria-label="Regenerate response"
              onClick={onRegenerate}
            >
              <RefreshCw className="h-3 w-3" />
            </Button>
          ) : null}
        </div>
      </div>

      {message.revision_warning ? (
        <div className="flex items-start gap-1.5 rounded border border-[var(--axiom-status-warning)]/40 bg-[var(--axiom-status-warning-tint)] p-2 text-[10px]">
          <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0 text-[var(--axiom-status-warning)]" />
          <span>{message.revision_warning}</span>
        </div>
      ) : null}

      <CopilotToolStatus tools={toolSummaries} />

      <div className="space-y-1.5 leading-relaxed text-[var(--axiom-text-primary)]">
        {lines.map((line, i) =>
          line.kind === "heading" ? (
            <div key={i} className="pt-1 text-xs font-bold text-[var(--axiom-text-primary)]">
              <SafeInlineText text={line.text} idPrefix={`h-${i}`} />
            </div>
          ) : line.kind === "bullet" ? (
            <div key={i} className="flex items-start gap-1.5 pl-1">
              <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-[var(--axiom-accent-secondary)]" />
              <span>
                <SafeInlineText text={line.text} idPrefix={`b-${i}`} />
              </span>
            </div>
          ) : (
            <p key={i}>
              <SafeInlineText text={line.text} idPrefix={`p-${i}`} />
            </p>
          )
        )}
      </div>

      {blocks.map((blk, idx) => (
        <ResponseBlockRenderer key={`${blk.block_type}-${idx}`} block={blk} />
      ))}

      {unresolvedList.length > 0 ? (
        <div className="rounded border border-[var(--axiom-status-warning)]/30 bg-[var(--axiom-bg-canvas)] p-2 text-[10px]">
          <span className="font-semibold text-[var(--axiom-status-warning)]">Unresolved / Missing: </span>
          {unresolvedList.join("; ")}
        </div>
      ) : null}

      <CopilotSourceCitations citations={citations} tenderId={message.tender_pack_id} />
      <CopilotActionCard actions={actions} onTrigger={onTriggerAction} />

      {followups.length > 0 && onSelectFollowup ? (
        <div className="flex flex-wrap gap-1 border-t border-[var(--axiom-border-subtle)] pt-2">
          {followups.slice(0, 2).map((q) => (
            <button
              key={q}
              type="button"
              onClick={() => onSelectFollowup(q)}
              className="rounded border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-canvas)] px-2 py-0.5 text-[10px] text-[var(--axiom-text-secondary)] hover:text-[var(--axiom-text-primary)]"
            >
              {q}
            </button>
          ))}
        </div>
      ) : null}

      {message.status === "completed" && message.id ? (
        <CopilotDiagnosticsDrawer messageId={message.id} workspaceId={message.workspace_id} />
      ) : null}
    </div>
  );
}
