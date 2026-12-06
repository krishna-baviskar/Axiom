"use client";

import * as React from "react";
import { BarChart3, ShieldCheck } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert } from "@/components/ui/feedback";
import { PanelLoadingSkeleton } from "@/components/common/loading-states";
import { useMarketIntelligenceQuery } from "@/hooks/use-axiom";

function formatRangeValue(val: number | null | undefined, unit: string): string {
  if (val === null || val === undefined) return "Not stated";
  return `${val.toLocaleString(undefined, { maximumFractionDigits: 2 })} ${unit}`;
}

export function MarketIntelligencePanel({ workspaceId }: { workspaceId?: string }) {
  const market = useMarketIntelligenceQuery(workspaceId);

  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <CardTitle className="flex items-center gap-2 text-base">
              <BarChart3 className="h-4 w-4 text-[var(--axiom-accent-secondary)]" />
              Workspace Market Intelligence Projection
            </CardTitle>
            <CardDescription>
              Real-time product demand, duty envelopes, materials, standards, and recurring commercial gates aggregated strictly from authorized real tenders.
            </CardDescription>
          </div>
          {market.data && (
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant="info">{market.data.authorized_tender_count} Real Tender(s)</Badge>
              <Badge variant="default">
                {market.data.real_pumps_requested_total} Requested Unit(s)
              </Badge>
              {market.data.synthetic_records_excluded > 0 && (
                <Badge variant="warning">
                  {market.data.synthetic_records_excluded} Synthetic Excluded
                </Badge>
              )}
            </div>
          )}
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        {market.isLoading ? (
          <PanelLoadingSkeleton rows={3} />
        ) : market.isError ? (
          <Alert variant="warning" title="Market Intelligence Unavailable">
            {market.error instanceof Error ? market.error.message : "Could not load workspace market projection."}
          </Alert>
        ) : !market.data || market.data.authorized_tender_count === 0 ? (
          <Alert variant="info" title="No Authorized Real Tenders Indexed Yet">
            Market projections are computed strictly from real uploaded workspace tenders and never invent historical baseline data. Upload and extract a tender pack to populate live demand analytics.
          </Alert>
        ) : (
          <>
            <div className="grid gap-3 md:grid-cols-2">
              <div className="rounded-[var(--radius-md)] border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-elevated)]/40 p-3">
                <div className="flex items-center justify-between text-xs font-semibold">
                  <span>Flow Design Limit Envelope ({market.data.flow_range.canonical_unit})</span>
                  <Badge variant="default">
                    {market.data.flow_range.design_sample_count} design spec(s)
                  </Badge>
                </div>
                <div className="mt-2 grid grid-cols-3 gap-2 text-xs">
                  <div>
                    <div className="text-[11px] text-[var(--axiom-text-muted)]">Min</div>
                    <div className="tabular-nums-engineering font-semibold">
                      {formatRangeValue(market.data.flow_range.design_min, market.data.flow_range.canonical_unit)}
                    </div>
                  </div>
                  <div>
                    <div className="text-[11px] text-[var(--axiom-text-muted)]">Median</div>
                    <div className="tabular-nums-engineering font-semibold">
                      {formatRangeValue(market.data.flow_range.design_median, market.data.flow_range.canonical_unit)}
                    </div>
                  </div>
                  <div>
                    <div className="text-[11px] text-[var(--axiom-text-muted)]">Max</div>
                    <div className="tabular-nums-engineering font-semibold">
                      {formatRangeValue(market.data.flow_range.design_max, market.data.flow_range.canonical_unit)}
                    </div>
                  </div>
                </div>
                <p className="mt-2 text-[11px] text-[var(--axiom-text-muted)]">
                  Field observations kept separate: {market.data.flow_range.observed_field_readings_count} reading(s).
                </p>
              </div>

              <div className="rounded-[var(--radius-md)] border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-elevated)]/40 p-3">
                <div className="flex items-center justify-between text-xs font-semibold">
                  <span>Head Design Limit Envelope ({market.data.head_range.canonical_unit})</span>
                  <Badge variant="default">
                    {market.data.head_range.design_sample_count} design spec(s)
                  </Badge>
                </div>
                <div className="mt-2 grid grid-cols-3 gap-2 text-xs">
                  <div>
                    <div className="text-[11px] text-[var(--axiom-text-muted)]">Min</div>
                    <div className="tabular-nums-engineering font-semibold">
                      {formatRangeValue(market.data.head_range.design_min, market.data.head_range.canonical_unit)}
                    </div>
                  </div>
                  <div>
                    <div className="text-[11px] text-[var(--axiom-text-muted)]">Median</div>
                    <div className="tabular-nums-engineering font-semibold">
                      {formatRangeValue(market.data.head_range.design_median, market.data.head_range.canonical_unit)}
                    </div>
                  </div>
                  <div>
                    <div className="text-[11px] text-[var(--axiom-text-muted)]">Max</div>
                    <div className="tabular-nums-engineering font-semibold">
                      {formatRangeValue(market.data.head_range.design_max, market.data.head_range.canonical_unit)}
                    </div>
                  </div>
                </div>
                <p className="mt-2 text-[11px] text-[var(--axiom-text-muted)]">
                  Field observations kept separate: {market.data.head_range.observed_field_readings_count} reading(s).
                </p>
              </div>
            </div>

            <div className="grid gap-3 md:grid-cols-3">
              <div className="rounded-[var(--radius-md)] border border-[var(--axiom-border-subtle)] p-3">
                <div className="mb-2 text-xs font-semibold">Pump Family Demand</div>
                {(market.data.pump_family_demand ?? []).length === 0 ? (
                  <p className="text-xs text-[var(--axiom-text-muted)]">No new requested pump entities recorded.</p>
                ) : (
                  <ul className="space-y-1.5 text-xs">
                    {(market.data.pump_family_demand ?? []).slice(0, 6).map((item) => (
                      <li key={item.label} className="flex items-center justify-between gap-2">
                        <span className="truncate font-medium">{item.label}</span>
                        <span className="tabular-nums-engineering text-[var(--axiom-text-secondary)]">
                          {item.total_requested_units} qty · {item.tender_count} tender(s)
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <div className="rounded-[var(--radius-md)] border border-[var(--axiom-border-subtle)] p-3">
                <div className="mb-2 text-xs font-semibold">Top Requested Materials &amp; Standards</div>
                {(market.data.material_frequency ?? []).length === 0 &&
                (market.data.common_standards ?? []).length === 0 ? (
                  <p className="text-xs text-[var(--axiom-text-muted)]">No metallurgical or standard codes extracted yet.</p>
                ) : (
                  <div className="flex flex-wrap gap-1.5">
                    {(market.data.material_frequency ?? []).slice(0, 5).map((m) => (
                      <Badge key={`mat-${m.term}`} variant="default">
                        {m.term} ({m.tender_count})
                      </Badge>
                    ))}
                    {(market.data.common_standards ?? []).slice(0, 5).map((s) => (
                      <Badge key={`std-${s.term}`} variant="info">
                        {s.term} ({s.tender_count})
                      </Badge>
                    ))}
                  </div>
                )}
              </div>

              <div className="rounded-[var(--radius-md)] border border-[var(--axiom-border-subtle)] p-3">
                <div className="mb-2 text-xs font-semibold">Recurring Commercial Clauses</div>
                {(market.data.recurring_commercial_conditions ?? []).length === 0 ? (
                  <p className="text-xs text-[var(--axiom-text-muted)]">No commercial gate patterns indexed yet.</p>
                ) : (
                  <ul className="space-y-1.5 text-xs">
                    {(market.data.recurring_commercial_conditions ?? []).slice(0, 6).map((c) => (
                      <li key={c.term} className="flex items-center justify-between gap-2">
                        <span className="truncate">{c.term}</span>
                        <span className="tabular-nums-engineering text-[var(--axiom-text-secondary)]">
                          {c.tender_count} tender(s)
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>

            <div className="flex items-start gap-2 rounded-[var(--radius-sm)] border border-[var(--axiom-border-subtle)] px-3 py-2 text-[11px] text-[var(--axiom-text-muted)]">
              <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--axiom-status-healthy)]" />
              <span>{market.data.disclaimer}</span>
            </div>
          </>
        )}
      </CardContent>
    </Card>
  );
}
