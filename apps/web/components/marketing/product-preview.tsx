"use client";

import { AlertTriangle, CheckCircle2, FileWarning, GitCompare, Layers, ShieldAlert } from "lucide-react";
import { MotionSectionReveal } from "@/components/marketing/motion-primitives";

const PROBLEM_POINTS = [
  {
    icon: Layers,
    title: "Hundreds of heterogeneous pages",
    body: "Requirements span invitation-to-bid PDFs, multi-sheet Excel BOQs, equipment datasheets, and scanned P&ID callouts.",
  },
  {
    icon: FileWarning,
    title: "Scattered pump specifications",
    body: "New supply items, existing plant assets, dismantling scope, spares, and installation services appear in overlapping schedules.",
  },
  {
    icon: GitCompare,
    title: "Conflicting revisions & addenda",
    body: "Corrigenda modify operating points or submission dates piecemeal while leaving unamended baseline clauses active.",
  },
  {
    icon: ShieldAlert,
    title: "Missed rejection triggers",
    body: "Exceptions tucked into footnotes (unless, except for, mandatory Integrity Pact, or EMD validity windows) slip past manual scans.",
  },
] as const;

export function ProductPreviewSection() {
  return (
    <section
      id="product-preview"
      aria-labelledby="problem-heading"
      className="border-b py-16 sm:py-20"
      style={{
        backgroundColor: "var(--axiom-bg-surface)",
        borderColor: "var(--axiom-border-subtle)",
      }}
    >
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <MotionSectionReveal className="max-w-3xl space-y-3">
          <div className="text-xs font-semibold tracking-wider uppercase" style={{ color: "var(--axiom-accent-secondary)" }}>
            The Tender Compilation Problem
          </div>
          <h2
            id="problem-heading"
            className="text-2xl font-bold tracking-tight sm:text-3xl"
            style={{ color: "var(--axiom-text-primary)" }}
          >
            Why conventional keyword search and raw RAG drop critical bid constraints
          </h2>
          <p className="text-sm leading-relaxed sm:text-base" style={{ color: "var(--axiom-text-secondary)" }}>
            Sales and application engineers spend hours manually cross-checking tender binders to
            avoid under-sized motors, miscounted standby pumps, or overlooked commercial disqualifications.
          </p>
        </MotionSectionReveal>

        <div className="mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {PROBLEM_POINTS.map((pt) => {
            const Icon = pt.icon;
            return (
              <div
                key={pt.title}
                className="rounded-lg border p-5"
                style={{
                  backgroundColor: "var(--axiom-bg-canvas)",
                  borderColor: "var(--axiom-border-subtle)",
                }}
              >
                <Icon className="h-5 w-5" style={{ color: "var(--axiom-status-warning)" }} />
                <h3 className="mt-3 text-sm font-semibold" style={{ color: "var(--axiom-text-primary)" }}>
                  {pt.title}
                </h3>
                <p className="mt-1.5 text-xs leading-relaxed" style={{ color: "var(--axiom-text-secondary)" }}>
                  {pt.body}
                </p>
              </div>
            );
          })}
        </div>

        {/* Direct Structural Contrast: Unorganized Pack vs AXIOM Structured Compilation */}
        <div className="mt-10 grid gap-6 lg:grid-cols-2">
          <div
            className="rounded-xl border p-5"
            style={{
              backgroundColor: "var(--axiom-bg-canvas)",
              borderColor: "var(--axiom-border-subtle)",
            }}
          >
            <div className="flex items-center justify-between border-b pb-3" style={{ borderColor: "var(--axiom-border-subtle)" }}>
              <span className="text-xs font-semibold uppercase tracking-wider" style={{ color: "var(--axiom-status-warning)" }}>
                Unorganized Multi-Document Pack
              </span>
              <span
                className="inline-flex items-center gap-1 rounded px-2 py-0.5 text-[11px] font-medium"
                style={{
                  backgroundColor: "var(--axiom-status-warning-tint)",
                  color: "var(--axiom-status-warning)",
                }}
              >
                <AlertTriangle className="h-3 w-3" />
                Manual Cross-Check Risk
              </span>
            </div>

            <div className="mt-4 space-y-2.5 font-mono text-xs">
              <div className="rounded border p-3" style={{ borderColor: "var(--axiom-border-subtle)", backgroundColor: "var(--axiom-bg-surface)" }}>
                <div style={{ color: "var(--axiom-text-muted)" }}>[Vol_2_TechSpec.pdf · p.48]</div>
                <div className="mt-1" style={{ color: "var(--axiom-text-secondary)" }}>
                  &ldquo;Clean water feed pumps P-101A/B rated 150 m3/h @ 65 m TDH; existing P-001
                  shall remain in service during tie-in.&rdquo;
                </div>
              </div>
              <div className="rounded border p-3" style={{ borderColor: "var(--axiom-border-subtle)", backgroundColor: "var(--axiom-bg-surface)" }}>
                <div style={{ color: "var(--axiom-text-muted)" }}>[Corrigendum_Rev2.pdf · Scanned p.2]</div>
                <div className="mt-1" style={{ color: "var(--axiom-text-secondary)" }}>
                  &ldquo;For Clause 4.2 flow read 180 m3/h; bidder without signed Integrity Pact
                  shall be summarily rejected.&rdquo;
                </div>
              </div>
              <div className="rounded border p-3" style={{ borderColor: "var(--axiom-border-subtle)", backgroundColor: "var(--axiom-bg-surface)" }}>
                <div style={{ color: "var(--axiom-text-muted)" }}>[BOQ_Pricing_Rev0.xlsx · Superseded Tab]</div>
                <div className="mt-1" style={{ color: "var(--axiom-text-muted)" }}>
                  Row 14 (hidden formula error): =SUM(C4:C11) #REF! · 45 kW Motor Specified
                </div>
              </div>
            </div>
          </div>

          <div
            className="rounded-xl border p-5"
            style={{
              backgroundColor: "var(--axiom-bg-canvas)",
              borderColor: "var(--axiom-accent-primary)",
            }}
          >
            <div className="flex items-center justify-between border-b pb-3" style={{ borderColor: "var(--axiom-border-subtle)" }}>
              <span className="text-xs font-semibold uppercase tracking-wider" style={{ color: "var(--axiom-accent-primary)" }}>
                AXIOM Compiled Engineering Output
              </span>
              <span
                className="inline-flex items-center gap-1 rounded px-2 py-0.5 text-[11px] font-medium"
                style={{
                  backgroundColor: "var(--axiom-status-healthy-tint)",
                  color: "var(--axiom-status-healthy)",
                }}
              >
                <CheckCircle2 className="h-3 w-3" />
                Audited &amp; Provenance-Pinned
              </span>
            </div>

            <div className="mt-4 space-y-2.5 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2 rounded border p-3" style={{ borderColor: "var(--axiom-border-subtle)", backgroundColor: "var(--axiom-bg-surface)" }}>
                <div>
                  <div className="font-semibold" style={{ color: "var(--axiom-text-primary)" }}>
                    P-101 · New Equipment (1 Duty + 1 Standby)
                  </div>
                  <div className="mt-0.5" style={{ color: "var(--axiom-text-secondary)" }}>
                    Existing P-001 isolated under <code style={{ color: "var(--axiom-accent-secondary)" }}>existing_equipment</code> (excluded from supply count)
                  </div>
                </div>
                <span className="tabular-nums-engineering rounded px-2 py-0.5 font-semibold" style={{ backgroundColor: "var(--axiom-accent-primary-tint)", color: "var(--axiom-accent-primary)" }}>
                  180 m3/h · Effective
                </span>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 rounded border p-3" style={{ borderColor: "var(--axiom-border-subtle)", backgroundColor: "var(--axiom-bg-surface)" }}>
                <div>
                  <div className="font-semibold" style={{ color: "var(--axiom-text-primary)" }}>
                    Z3 Feasibility Finding · Motor Power Boundary
                  </div>
                  <div className="mt-0.5" style={{ color: "var(--axiom-text-secondary)" }}>
                    Hydraulic/shaft requirement at 180 m3/h exceeds 45 kW motor spec (raises pre-bid query)
                  </div>
                </div>
                <span className="rounded px-2 py-0.5 font-semibold" style={{ backgroundColor: "var(--axiom-status-critical-tint)", color: "var(--axiom-status-critical)" }}>
                  Contradiction
                </span>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 rounded border p-3" style={{ borderColor: "var(--axiom-border-subtle)", backgroundColor: "var(--axiom-bg-surface)" }}>
                <div>
                  <div className="font-semibold" style={{ color: "var(--axiom-text-primary)" }}>
                    Submission Gate · Signed Integrity Pact
                  </div>
                  <div className="mt-0.5" style={{ color: "var(--axiom-text-secondary)" }}>
                    Classified <code style={{ color: "var(--axiom-status-critical)" }}>dealbreaker</code> · linked to Corrigendum_Rev2.pdf p.2
                  </div>
                </div>
                <span className="rounded px-2 py-0.5 font-semibold" style={{ backgroundColor: "var(--axiom-status-warning-tint)", color: "var(--axiom-status-warning)" }}>
                  Mandatory Gate
                </span>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
