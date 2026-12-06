"use client";

import * as React from "react";
import { motion, useReducedMotion } from "motion/react";

export interface MetricBarDatum {
  label: string;
  value: number;
  unit?: string;
  color?: string;
}

export function MetricBarChart({
  title,
  subtitle,
  data,
  emptyLabel = "No measured stage timings recorded yet.",
}: {
  title: string;
  subtitle?: string;
  data: MetricBarDatum[];
  emptyLabel?: string;
}) {
  const reduced = useReducedMotion();
  const maxVal = Math.max(0, ...data.map((d) => d.value));

  return (
    <div className="space-y-3 rounded-lg border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-surface)] p-4">
      <div>
        <h4 className="text-sm font-semibold text-[var(--axiom-text-primary)]">{title}</h4>
        {subtitle ? (
          <p className="text-xs text-[var(--axiom-text-secondary)]">{subtitle}</p>
        ) : null}
      </div>
      {data.length === 0 ? (
        <p className="py-6 text-center text-xs text-[var(--axiom-text-muted)]">{emptyLabel}</p>
      ) : (
        <div className="space-y-2.5">
          {data.map((item) => {
            const pct = maxVal > 0 ? Math.max(2, Math.min(100, (item.value / maxVal) * 100)) : 0;
            return (
              <div key={item.label} className="space-y-1">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-medium text-[var(--axiom-text-secondary)]">{item.label}</span>
                  <span className="tabular-nums-engineering font-semibold text-[var(--axiom-text-primary)]">
                    {Number.isInteger(item.value) ? item.value : item.value.toFixed(2)}
                    {item.unit ? ` ${item.unit}` : ""}
                  </span>
                </div>
                <div className="h-2.5 w-full overflow-hidden rounded-full bg-[var(--axiom-bg-elevated)]">
                  <motion.div
                    initial={reduced ? { width: `${pct}%` } : { width: 0 }}
                    animate={{ width: `${pct}%` }}
                    transition={{ duration: reduced ? 0 : 0.45, ease: [0.22, 1, 0.36, 1] }}
                    className="h-full rounded-full"
                    style={{
                      backgroundColor: item.color ?? "var(--axiom-chart-1)",
                    }}
                  />
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

export interface HydraulicCurveProps {
  flowM3h: number;
  headM: number;
  efficiencyPct: number;
  densityKgM3: number;
  motorLimitKw: number | null;
}

const GRAVITY = 9.80665;

export function HydraulicOperatingCurveChart({
  flowM3h,
  headM,
  efficiencyPct,
  densityKgM3,
  motorLimitKw,
}: HydraulicCurveProps) {
  const safeFlow = Math.max(1, flowM3h);
  const safeHead = Math.max(1, headM);
  const safeEff = Math.max(0.05, Math.min(1.0, efficiencyPct / 100));
  const maxFlowPlot = safeFlow * 1.45;
  const maxPowerCurve =
    (densityKgM3 * GRAVITY * (maxFlowPlot / 3600) * safeHead) / (1000 * safeEff);
  const yMax = Math.max(
    maxPowerCurve * 1.15,
    motorLimitKw ? motorLimitKw * 1.25 : maxPowerCurve * 1.2,
    5
  );

  const width = 560;
  const height = 220;
  const padL = 52;
  const padR = 20;
  const padT = 18;
  const padB = 34;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;

  const toX = (q: number) => padL + (q / maxFlowPlot) * plotW;
  const toY = (kw: number) => padT + plotH - (kw / yMax) * plotH;

  const points: string[] = [];
  for (let i = 0; i <= 20; i += 1) {
    const q = (maxFlowPlot * i) / 20;
    const kw = (densityKgM3 * GRAVITY * (q / 3600) * safeHead) / (1000 * safeEff);
    points.push(`${toX(q).toFixed(1)},${toY(kw).toFixed(1)}`);
  }

  const operatingShaftKw =
    (densityKgM3 * GRAVITY * (safeFlow / 3600) * safeHead) / (1000 * safeEff);
  const opX = toX(safeFlow);
  const opY = toY(operatingShaftKw);
  const exceedsMotor = motorLimitKw !== null && operatingShaftKw > motorLimitKw;

  return (
    <div className="rounded-lg border border-[var(--axiom-border-subtle)] bg-[var(--axiom-bg-surface)] p-4">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h4 className="text-sm font-semibold text-[var(--axiom-text-primary)]">
            Shaft Power Boundary Curve (at H = {safeHead.toFixed(1)} m, η = {efficiencyPct.toFixed(1)}%)
          </h4>
          <p className="text-xs text-[var(--axiom-text-secondary)]">
            P_shaft = (ρ · g · Q · H) / (3.6 × 10⁶ · η) vs rated motor ceiling
          </p>
        </div>
        <span className="tabular-nums-engineering text-xs font-semibold text-[var(--axiom-accent-secondary)]">
          Operating Point: {operatingShaftKw.toFixed(2)} kW @ {safeFlow.toFixed(1)} m³/h
        </span>
      </div>

      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="w-full max-w-full"
        role="img"
        aria-label="Required shaft power curve relative to motor power limit"
      >
        <line
          x1={padL}
          y1={padT + plotH}
          x2={padL + plotW}
          y2={padT + plotH}
          stroke="var(--axiom-border-strong)"
          strokeWidth={1}
        />
        <line
          x1={padL}
          y1={padT}
          x2={padL}
          y2={padT + plotH}
          stroke="var(--axiom-border-strong)"
          strokeWidth={1}
        />

        {motorLimitKw !== null ? (
          <>
            <line
              x1={padL}
              y1={toY(motorLimitKw)}
              x2={padL + plotW}
              y2={toY(motorLimitKw)}
              stroke="var(--axiom-status-warning)"
              strokeDasharray="5 4"
              strokeWidth={1.5}
            />
            <text
              x={padL + plotW - 4}
              y={Math.max(12, toY(motorLimitKw) - 6)}
              textAnchor="end"
              fill="var(--axiom-status-warning)"
              fontSize={10}
              fontFamily="var(--axiom-font-mono)"
            >
              Motor ceiling: {motorLimitKw.toFixed(1)} kW
            </text>
          </>
        ) : null}

        <polyline
          fill="none"
          stroke="var(--axiom-chart-1)"
          strokeWidth={2.5}
          points={points.join(" ")}
        />

        <circle
          cx={opX}
          cy={opY}
          r={5.5}
          fill={exceedsMotor ? "var(--axiom-status-critical)" : "var(--axiom-status-healthy)"}
          stroke="var(--axiom-bg-surface)"
          strokeWidth={2}
        />

        <text
          x={padL - 8}
          y={padT + 8}
          textAnchor="end"
          fill="var(--axiom-text-muted)"
          fontSize={10}
          fontFamily="var(--axiom-font-mono)"
        >
          {yMax.toFixed(0)} kW
        </text>
        <text
          x={padL - 8}
          y={padT + plotH}
          textAnchor="end"
          fill="var(--axiom-text-muted)"
          fontSize={10}
          fontFamily="var(--axiom-font-mono)"
        >
          0 kW
        </text>
        <text
          x={padL + plotW / 2}
          y={height - 6}
          textAnchor="middle"
          fill="var(--axiom-text-secondary)"
          fontSize={10}
        >
          Flow Rate Q (m³/h) — 0 to {maxFlowPlot.toFixed(0)} m³/h
        </text>
      </svg>
    </div>
  );
}
