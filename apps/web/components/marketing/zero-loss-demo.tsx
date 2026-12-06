"use client";

import * as React from "react";
import { AlertCircle, CheckCircle2, Eye, EyeOff, RotateCcw, Sparkles } from "lucide-react";
import { MotionSectionReveal } from "@/components/marketing/motion-primitives";

interface SpanSegment {
  id: string;
  text: string;
  initialStatus: "covered" | "omitted";
  dispositionLabel: string;
  reqId: string | null;
  paramName: string | null;
  normalizedValue: string | null;
}

const SYNTHETIC_SPANS: readonly SpanSegment[] = [
  {
    id: "span-1",
    text: "Centrifugal feed pumps P-201A/B shall deliver 240 m3/h rated flow at 72 m total dynamic head",
    initialStatus: "covered",
    dispositionLabel: "technical_requirement",
    reqId: "SYN-REQ-001 / 002",
    paramName: "rated_flow + differential_head",
    normalizedValue: "240 m^3/h @ 72 m",
  },
  {
    id: "span-2",
    text: " with minimum NPSHa of 5.2 m at the suction flange and witnessed hydrostatic testing, ",
    initialStatus: "covered",
    dispositionLabel: "technical_requirement",
    reqId: "SYN-REQ-003 / 004",
    paramName: "npsha + hydrotest",
    normalizedValue: "5.2 m · witnessed",
  },
  {
    id: "span-3",
    text: "except for emergency bypass duty where intermittent runout operation up to 285 m3/h shall remain cavitation-free without seal failure.",
    initialStatus: "omitted",
    dispositionLabel: "residual_exception_recovered",
    reqId: "SYN-REQ-005 (Residual)",
    paramName: "maximum_flow (bypass exception)",
    normalizedValue: "<= 285 m^3/h · Zero-Cavitation",
  },
];

export function ZeroLossDemoSection() {
  const [maskAccounted, setMaskAccounted] = React.useState(false);
  const [residualRecovered, setResidualRecovered] = React.useState(false);

  const accountedChars = SYNTHETIC_SPANS.reduce((acc, seg) => {
    if (seg.initialStatus === "covered" || residualRecovered) {
      return acc + seg.text.length;
    }
    return acc;
  }, 0);
  const totalChars = SYNTHETIC_SPANS.reduce((acc, seg) => acc + seg.text.length, 0);
  const coveragePct = Math.round((accountedChars / totalChars) * 100);

  return (
    <section
      id="zero-loss-demo"
      aria-labelledby="zeroloss-demo-heading"
      className="border-b py-16 sm:py-20"
      style={{
        backgroundColor: "var(--axiom-bg-canvas)",
        borderColor: "var(--axiom-border-subtle)",
      }}
    >
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <MotionSectionReveal className="flex flex-wrap items-end justify-between gap-4">
          <div className="max-w-3xl space-y-2.5">
            <div className="inline-flex items-center gap-2">
              <span
                className="rounded border px-2 py-0.5 text-[10px] font-bold tracking-wider uppercase"
                style={{
                  backgroundColor: "var(--axiom-accent-secondary-tint)",
                  borderColor: "var(--axiom-accent-secondary)",
                  color: "var(--axiom-accent-secondary)",
                }}
              >
                Isolated Synthetic Demonstration · Not Live Tender Data
              </span>
            </div>
            <h2
              id="zeroloss-demo-heading"
              className="text-2xl font-bold tracking-tight sm:text-3xl"
              style={{ color: "var(--axiom-text-primary)" }}
            >
              Interactive Zero-Loss Residual Recovery &amp; Ledger Audit
            </h2>
            <p className="text-sm sm:text-base" style={{ color: "var(--axiom-text-secondary)" }}>
              Toggle accounted-span masking on a synthetic tender clause to expose the deliberately
              omitted exception phrase, then inspect how AXIOM&apos;s residual pass reconciles the ledger.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setMaskAccounted((m) => !m)}
              aria-pressed={maskAccounted}
              className="inline-flex items-center gap-1.5 rounded-md border px-3.5 py-2 text-xs font-semibold transition-colors"
              style={{
                backgroundColor: maskAccounted ? "var(--axiom-bg-elevated)" : "var(--axiom-bg-surface)",
                borderColor: maskAccounted ? "var(--axiom-accent-secondary)" : "var(--axiom-border-strong)",
                color: "var(--axiom-text-primary)",
              }}
            >
              {maskAccounted ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
              <span>{maskAccounted ? "Show Accounted Text" : "Mask Accounted Spans"}</span>
            </button>

            <button
              type="button"
              onClick={() => setResidualRecovered(true)}
              disabled={residualRecovered}
              className="inline-flex items-center gap-1.5 rounded-md px-3.5 py-2 text-xs font-semibold text-white transition-opacity disabled:opacity-60"
              style={{ backgroundColor: "var(--axiom-accent-primary)" }}
            >
              <Sparkles className="h-3.5 w-3.5" />
              <span>{residualRecovered ? "Residual Recovered" : "Investigate Unmasked Residual"}</span>
            </button>

            {residualRecovered || maskAccounted ? (
              <button
                type="button"
                onClick={() => {
                  setMaskAccounted(false);
                  setResidualRecovered(false);
                }}
                aria-label="Reset synthetic Zero-Loss demonstration"
                className="inline-flex items-center gap-1 rounded-md border px-2.5 py-2 text-xs"
                style={{
                  backgroundColor: "var(--axiom-bg-surface)",
                  borderColor: "var(--axiom-border-subtle)",
                  color: "var(--axiom-text-secondary)",
                }}
              >
                <RotateCcw className="h-3.5 w-3.5" />
                <span>Reset</span>
              </button>
            ) : null}
          </div>
        </MotionSectionReveal>

        <div className="mt-8 grid gap-6 lg:grid-cols-12">
          {/* Synthetic Source Fragment Box */}
          <div
            className="rounded-xl border p-5 lg:col-span-6"
            style={{
              backgroundColor: "var(--axiom-bg-surface)",
              borderColor: "var(--axiom-border-subtle)",
            }}
          >
            <div className="flex items-center justify-between border-b pb-3" style={{ borderColor: "var(--axiom-border-subtle)" }}>
              <div>
                <div className="text-xs font-semibold uppercase tracking-wider" style={{ color: "var(--axiom-text-muted)" }}>
                  Synthetic Source Fragment · §4.11
                </div>
                <div className="text-xs" style={{ color: "var(--axiom-text-secondary)" }}>
                  Span Accounting Coverage:{" "}
                  <strong className="tabular-nums-engineering" style={{ color: "var(--axiom-text-primary)" }}>
                    {coveragePct}% ({accountedChars}/{totalChars} chars)
                  </strong>
                </div>
              </div>
              <span
                className="rounded px-2 py-0.5 text-[11px] font-semibold"
                style={{
                  backgroundColor: residualRecovered
                    ? "var(--axiom-status-healthy-tint)"
                    : "var(--axiom-status-warning-tint)",
                  color: residualRecovered ? "var(--axiom-status-healthy)" : "var(--axiom-status-warning)",
                }}
              >
                {residualRecovered ? "Balanced" : "Residual Gap Detected"}
              </span>
            </div>

            <div
              className="mt-4 rounded-lg border p-4 font-mono text-xs leading-relaxed"
              style={{
                backgroundColor: "var(--axiom-bg-canvas)",
                borderColor: "var(--axiom-border-subtle)",
              }}
            >
              {SYNTHETIC_SPANS.map((seg) => {
                const isAccounted = seg.initialStatus === "covered" || residualRecovered;
                if (isAccounted && maskAccounted) {
                  return (
                    <span
                      key={seg.id}
                      className="mr-1 inline-block rounded px-1.5 py-0.5 text-[11px]"
                      style={{
                        backgroundColor: "var(--axiom-bg-elevated)",
                        color: "var(--axiom-text-muted)",
                      }}
                    >
                      [MASKED · {seg.reqId}]
                    </span>
                  );
                }
                const highlightOmitted = seg.initialStatus === "omitted";
                return (
                  <span
                    key={seg.id}
                    className={highlightOmitted ? "rounded px-1 py-0.5" : ""}
                    style={
                      highlightOmitted
                        ? {
                            backgroundColor: residualRecovered
                              ? "var(--axiom-status-healthy-tint)"
                              : "var(--axiom-status-warning-tint)",
                            color: residualRecovered
                              ? "var(--axiom-status-healthy)"
                              : "var(--axiom-status-warning)",
                            fontWeight: 600,
                          }
                        : { color: "var(--axiom-text-primary)" }
                    }
                  >
                    {seg.text}
                  </span>
                );
              })}
            </div>

            <p className="mt-3 text-xs" style={{ color: "var(--axiom-text-muted)" }}>
              In initial rules pass, the trailing &ldquo;except for emergency bypass duty...&rdquo; clause remains
              unmasked. Residual inspection flags the non-zero remainder until extracted and balanced.
            </p>
          </div>

          {/* Synthetic Reconciliation Ledger */}
          <div
            className="rounded-xl border p-5 lg:col-span-6"
            style={{
              backgroundColor: "var(--axiom-bg-surface)",
              borderColor: "var(--axiom-border-subtle)",
            }}
          >
            <div className="flex items-center justify-between border-b pb-3" style={{ borderColor: "var(--axiom-border-subtle)" }}>
              <span className="text-xs font-semibold uppercase tracking-wider" style={{ color: "var(--axiom-text-muted)" }}>
                Reconciliation Ledger (Debit Span → Credit Requirement)
              </span>
              <span className="tabular-nums-engineering text-xs" style={{ color: "var(--axiom-text-secondary)" }}>
                {residualRecovered ? "3 / 3 Balanced" : "2 / 3 Balanced"}
              </span>
            </div>

            <div className="mt-4 space-y-2.5 text-xs">
              {SYNTHETIC_SPANS.map((seg) => {
                const isResolved = seg.initialStatus === "covered" || residualRecovered;
                return (
                  <div
                    key={seg.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg border p-3"
                    style={{
                      backgroundColor: "var(--axiom-bg-canvas)",
                      borderColor: isResolved ? "var(--axiom-border-subtle)" : "var(--axiom-status-warning)",
                    }}
                  >
                    <div className="space-y-0.5">
                      <div className="flex items-center gap-1.5 font-semibold" style={{ color: "var(--axiom-text-primary)" }}>
                        {isResolved ? (
                          <CheckCircle2 className="h-3.5 w-3.5" style={{ color: "var(--axiom-status-healthy)" }} />
                        ) : (
                          <AlertCircle className="h-3.5 w-3.5" style={{ color: "var(--axiom-status-warning)" }} />
                        )}
                        <span>{isResolved ? seg.reqId : "UNACCOUNTED SOURCE SPAN"}</span>
                      </div>
                      <div style={{ color: "var(--axiom-text-secondary)" }}>
                        {isResolved
                          ? `${seg.paramName}: ${seg.normalizedValue}`
                          : "Remaining unmasked exception clause requires investigation"}
                      </div>
                    </div>

                    <span
                      className="rounded px-2 py-0.5 font-mono text-[10px] font-semibold"
                      style={{
                        backgroundColor: isResolved
                          ? seg.initialStatus === "omitted"
                            ? "var(--axiom-accent-primary-tint)"
                            : "var(--axiom-status-healthy-tint)"
                          : "var(--axiom-status-warning-tint)",
                        color: isResolved
                          ? seg.initialStatus === "omitted"
                            ? "var(--axiom-accent-primary)"
                            : "var(--axiom-status-healthy)"
                          : "var(--axiom-status-warning)",
                      }}
                    >
                      {isResolved
                        ? seg.initialStatus === "omitted"
                          ? "RECOVERED · BALANCED"
                          : "BALANCED"
                        : "DEBT OPEN"}
                    </span>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
