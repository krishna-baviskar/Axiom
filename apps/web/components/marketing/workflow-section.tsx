"use client";

import * as React from "react";
import { motion, useReducedMotion } from "motion/react";
import { CheckCircle2, FileSpreadsheet, FileText, GitCommitHorizontal, SearchCheck, UploadCloud } from "lucide-react";
import { AXIOM_EASE, MotionSectionReveal } from "@/components/marketing/motion-primitives";

interface WorkflowStep {
  id: string;
  index: string;
  title: string;
  summary: string;
  details: readonly string[];
}

const WORKFLOW_STEPS: readonly WorkflowStep[] = [
  {
    id: "upload",
    index: "01",
    title: "Upload",
    summary: "Ingest ZIP packs, multi-page specs, spreadsheets, and scanned engineering drawings.",
    details: [
      "Magic-byte MIME validation and archive path/bomb confinement",
      "Content-addressed SHA-256 deduplication across workspace packs",
      "Mixed native text vs adaptive region OCR escalation",
    ],
  },
  {
    id: "understand",
    index: "02",
    title: "Understand",
    summary: "Resolve pump identities, lifecycle roles, Pint/Decimal units, and corrigendum precedence.",
    details: [
      "Distinguishes new supply pumps from existing, dismantle, spare, or installation lines",
      "Normalizes m3/h, USGPM, IGPM, bar, m TDH, and kW alongside original prose",
      "Rebuilds surgical revision checkpoints in the Tender Time Machine",
    ],
  },
  {
    id: "verify",
    index: "03",
    title: "Verify",
    summary: "Run Zero-Loss conservation audits, Z3 physics proofs, and 3-valued bidder compliance.",
    details: [
      "Span-level coverage masks surface residual omitted clauses",
      "Subset-minimal Z3 conflict cores pinpoint incompatible flow/head/motor bounds",
      "3-valued ASTs return unknown instead of guessing missing company profile inputs",
    ],
  },
  {
    id: "export",
    index: "04",
    title: "Export",
    summary: "Deliver auditable requirement matrices, pre-bid clarification logs, and checklist reports.",
    details: [
      "Every extracted obligation links directly to document ID, page, and clause offset",
      "Document-cited pre-bid clarification questions skip resolved items cleanly",
      "Deterministic JSON & structured telemetry persisted per job revision",
    ],
  },
];

export function WorkflowSection() {
  const prefersReduced = useReducedMotion();
  const [activeId, setActiveId] = React.useState<string>("upload");
  const active = WORKFLOW_STEPS.find((s) => s.id === activeId) ?? WORKFLOW_STEPS[0]!;

  return (
    <section
      id="how-it-works"
      aria-labelledby="workflow-heading"
      className="border-b py-16 sm:py-20"
      style={{
        backgroundColor: "var(--axiom-bg-canvas)",
        borderColor: "var(--axiom-border-subtle)",
      }}
    >
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <MotionSectionReveal className="max-w-3xl space-y-3">
          <div className="text-xs font-semibold tracking-wider uppercase" style={{ color: "var(--axiom-accent-secondary)" }}>
            How AXIOM Works
          </div>
          <h2
            id="workflow-heading"
            className="text-2xl font-bold tracking-tight sm:text-3xl"
            style={{ color: "var(--axiom-text-primary)" }}
          >
            Four-stage deterministic tender compilation workflow
          </h2>
          <p className="text-sm sm:text-base" style={{ color: "var(--axiom-text-secondary)" }}>
            Inspect each stage from raw archive ingestion through audited compliance sign-off.
          </p>
        </MotionSectionReveal>

        {/* Horizontal step selector with subtle connector flow */}
        <div
          role="tablist"
          aria-label="Workflow Stages"
          className="mt-8 grid gap-3 sm:grid-cols-2 lg:grid-cols-4"
        >
          {WORKFLOW_STEPS.map((st, idx) => {
            const isSelected = st.id === active.id;
            return (
              <button
                key={st.id}
                role="tab"
                type="button"
                aria-selected={isSelected}
                onClick={() => setActiveId(st.id)}
                className="relative rounded-lg border p-4 text-left transition-colors"
                style={{
                  backgroundColor: isSelected ? "var(--axiom-bg-elevated)" : "var(--axiom-bg-surface)",
                  borderColor: isSelected ? "var(--axiom-accent-primary)" : "var(--axiom-border-subtle)",
                }}
              >
                <div className="flex items-center justify-between">
                  <span className="tabular-nums-engineering text-xs font-bold" style={{ color: "var(--axiom-accent-secondary)" }}>
                    STEP {st.index}
                  </span>
                  {idx < WORKFLOW_STEPS.length - 1 ? (
                    <span className="hidden text-xs lg:inline" style={{ color: "var(--axiom-text-muted)" }}>
                      →
                    </span>
                  ) : null}
                </div>
                <div className="mt-1.5 text-base font-bold" style={{ color: "var(--axiom-text-primary)" }}>
                  {st.title}
                </div>
                <p className="mt-1 text-xs leading-relaxed" style={{ color: "var(--axiom-text-secondary)" }}>
                  {st.summary}
                </p>
              </button>
            );
          })}
        </div>

        {/* Active Step Interactive Architectural Panel */}
        <motion.div
          key={active.id}
          initial={prefersReduced ? false : { opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.25, ease: AXIOM_EASE }}
          role="tabpanel"
          className="mt-6 grid items-center gap-6 rounded-xl border p-6 lg:grid-cols-12"
          style={{
            backgroundColor: "var(--axiom-bg-surface)",
            borderColor: "var(--axiom-border-subtle)",
          }}
        >
          <div className="space-y-4 lg:col-span-5">
            <div className="text-xs font-semibold uppercase tracking-wider" style={{ color: "var(--axiom-accent-primary)" }}>
              Stage {active.index} · {active.title}
            </div>
            <h3 className="text-xl font-bold" style={{ color: "var(--axiom-text-primary)" }}>
              {active.summary}
            </h3>
            <ul className="space-y-2.5 text-sm">
              {active.details.map((line) => (
                <li key={line} className="flex items-start gap-2" style={{ color: "var(--axiom-text-secondary)" }}>
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" style={{ color: "var(--axiom-accent-primary)" }} />
                  <span>{line}</span>
                </li>
              ))}
            </ul>
          </div>

          <div
            className="rounded-lg border p-5 lg:col-span-7"
            style={{
              backgroundColor: "var(--axiom-bg-canvas)",
              borderColor: "var(--axiom-border-subtle)",
            }}
          >
            {active.id === "upload" ? (
              <div className="grid gap-3 sm:grid-cols-3">
                {[
                  { icon: UploadCloud, label: "Tender_Pack.zip", status: "Magic Verified · SHA-256", tone: "var(--axiom-accent-primary)" },
                  { icon: FileText, label: "Specs_Rev2.pdf", status: "Native Text + Adaptive OCR", tone: "var(--axiom-accent-secondary)" },
                  { icon: FileSpreadsheet, label: "Pump_BOQ.xlsx", status: "Merged Cells Mapped", tone: "var(--axiom-status-healthy)" },
                ].map((f) => {
                  const Icon = f.icon;
                  return (
                    <div key={f.label} className="rounded-lg border p-3.5" style={{ borderColor: "var(--axiom-border-subtle)", backgroundColor: "var(--axiom-bg-surface)" }}>
                      <Icon className="h-5 w-5" style={{ color: f.tone }} />
                      <div className="mt-2 font-mono text-xs font-semibold" style={{ color: "var(--axiom-text-primary)" }}>
                        {f.label}
                      </div>
                      <div className="mt-1 text-[11px]" style={{ color: "var(--axiom-text-secondary)" }}>
                        {f.status}
                      </div>
                    </div>
                  );
                })}
              </div>
            ) : null}

            {active.id === "understand" ? (
              <div className="space-y-3 font-mono text-xs">
                <div className="flex items-center justify-between rounded border p-3" style={{ borderColor: "var(--axiom-border-subtle)", backgroundColor: "var(--axiom-bg-surface)" }}>
                  <span className="flex items-center gap-2 font-semibold" style={{ color: "var(--axiom-text-primary)" }}>
                    <GitCommitHorizontal className="h-4 w-4 text-[#14b8a6]" />
                    <span>P-101 · Feed Water Booster Pump</span>
                  </span>
                  <span style={{ color: "var(--axiom-accent-secondary)" }}>lifecycle: new_equipment</span>
                </div>
                <div className="grid gap-3 sm:grid-cols-2">
                  <div className="rounded border p-3" style={{ borderColor: "var(--axiom-border-subtle)", backgroundColor: "var(--axiom-bg-surface)" }}>
                    <div style={{ color: "var(--axiom-text-muted)" }}>Original Prose</div>
                    <div className="mt-1" style={{ color: "var(--axiom-text-primary)" }}>
                      &ldquo;792.5 USGPM @ 197 ft TDH&rdquo;
                    </div>
                  </div>
                  <div className="rounded border p-3" style={{ borderColor: "var(--axiom-border-subtle)", backgroundColor: "var(--axiom-bg-surface)" }}>
                    <div style={{ color: "var(--axiom-text-muted)" }}>Pint / Decimal Normalized</div>
                    <div className="mt-1 font-semibold" style={{ color: "var(--axiom-accent-primary)" }}>
                      180.0 m^3/h @ 60.05 m
                    </div>
                  </div>
                </div>
              </div>
            ) : null}

            {active.id === "verify" ? (
              <div className="space-y-2.5 text-xs">
                <div className="flex items-center justify-between rounded border p-3" style={{ borderColor: "var(--axiom-border-subtle)", backgroundColor: "var(--axiom-bg-surface)" }}>
                  <span className="flex items-center gap-2 font-semibold" style={{ color: "var(--axiom-text-primary)" }}>
                    <SearchCheck className="h-4 w-4 text-[#22d3ee]" />
                    <span>Zero-Loss Ledger Balance</span>
                  </span>
                  <span className="tabular-nums-engineering font-semibold" style={{ color: "var(--axiom-status-healthy)" }}>
                    100% Fragments Accounted
                  </span>
                </div>
                <div className="flex items-center justify-between rounded border p-3" style={{ borderColor: "var(--axiom-border-subtle)", backgroundColor: "var(--axiom-bg-surface)" }}>
                  <span style={{ color: "var(--axiom-text-secondary)" }}>Z3 Minimal Conflict Core (`P_shaft &gt; P_motor`)</span>
                  <span className="font-semibold" style={{ color: "var(--axiom-status-critical)" }}>2 Conflicting Assertions</span>
                </div>
                <div className="flex items-center justify-between rounded border p-3" style={{ borderColor: "var(--axiom-border-subtle)", backgroundColor: "var(--axiom-bg-surface)" }}>
                  <span style={{ color: "var(--axiom-text-secondary)" }}>3-Valued Eligibility AST (missing company data)</span>
                  <span className="font-semibold" style={{ color: "var(--axiom-status-warning)" }}>UNKNOWN (Never Guessed)</span>
                </div>
              </div>
            ) : null}

            {active.id === "export" ? (
              <div className="space-y-2.5 text-xs">
                <div className="rounded border p-3" style={{ borderColor: "var(--axiom-border-subtle)", backgroundColor: "var(--axiom-bg-surface)" }}>
                  <div className="font-semibold" style={{ color: "var(--axiom-text-primary)" }}>
                    Pre-Bid Clarification Package Ready
                  </div>
                  <p className="mt-1" style={{ color: "var(--axiom-text-secondary)" }}>
                    Question #04 (BOQ_Schedule.xlsx · Cell E14): Stated 37 kW motor cannot drive
                    180 m3/h @ 60 m at 78% efficiency (~37.7 kW shaft power). Confirm motor rating or head.
                  </p>
                </div>
                <div className="flex flex-wrap gap-2">
                  <span className="rounded border px-2.5 py-1 font-mono" style={{ borderColor: "var(--axiom-border-strong)", color: "var(--axiom-text-primary)" }}>
                    Compliance Matrix JSON
                  </span>
                  <span className="rounded border px-2.5 py-1 font-mono" style={{ borderColor: "var(--axiom-border-strong)", color: "var(--axiom-text-primary)" }}>
                    Evidence Ledger Trail
                  </span>
                  <span className="rounded border px-2.5 py-1 font-mono" style={{ borderColor: "var(--axiom-border-strong)", color: "var(--axiom-text-primary)" }}>
                    Submission Checklist
                  </span>
                </div>
              </div>
            ) : null}
          </div>
        </motion.div>
      </div>
    </section>
  );
}
