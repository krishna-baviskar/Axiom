"use client";

import * as React from "react";
import { motion, useInView, useReducedMotion } from "motion/react";
import { Pause, Play, RotateCcw } from "lucide-react";
import { AXIOM_EASE } from "@/components/marketing/motion-primitives";

interface CompilerStage {
  step: number;
  label: string;
  detail: string;
}

const FALLBACK_STAGE: CompilerStage = {
  step: 8,
  label: "Compiled record emerges",
  detail: "Audited Pump P-101 datasheet & commercial record finalized.",
};

const COMPILER_STAGES: readonly CompilerStage[] = [
  { step: 1, label: "Documents enter", detail: "PDF spec, Excel BOQ schedule & scanned corrigendum ingested." },
  { step: 2, label: "Fragments separate", detail: "Clauses, table cells, and drawing callouts split into immutable spans." },
  { step: 3, label: "Bind to pump entity", detail: "Pump tag P-101 resolves across specification and BOQ rows." },
  { step: 4, label: "Evidence links appear", detail: "Every structured parameter binds directly to source offsets." },
  { step: 5, label: "Conflict highlighted", detail: "Spec (150 m3/h) conflicts with BOQ addendum signal (180 m3/h)." },
  { step: 6, label: "Amendment resolves", detail: "Higher-rank Corrigendum overrides baseline -> effective 180 m3/h." },
  { step: 7, label: "Residual obligation", detail: "Coverage mask uncovers omitted runout bypass exception clause." },
  FALLBACK_STAGE,
];

export function TenderCompilerAnimation() {
  const prefersReduced = useReducedMotion();
  const containerRef = React.useRef<HTMLDivElement>(null);
  const inView = useInView(containerRef, { amount: 0.25 });

  const [step, setStep] = React.useState<number>(prefersReduced ? 8 : 1);
  const [paused, setPaused] = React.useState(false);

  React.useEffect(() => {
    if (prefersReduced) {
      setStep(8);
      return;
    }
    if (!inView || paused) return;

    const timer = window.setInterval(() => {
      setStep((prev) => (prev >= 8 ? 1 : prev + 1));
    }, 2200);
    return () => window.clearInterval(timer);
  }, [inView, paused, prefersReduced]);

  const currentStage = COMPILER_STAGES[step - 1] ?? FALLBACK_STAGE;

  return (
    <div
      ref={containerRef}
      className="rounded-xl border p-4 sm:p-5"
      style={{
        backgroundColor: "var(--axiom-bg-surface)",
        borderColor: "var(--axiom-border-subtle)",
        boxShadow: "var(--axiom-shadow-md)",
      }}
    >
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b pb-3" style={{ borderColor: "var(--axiom-border-subtle)" }}>
        <div className="flex items-center gap-2">
          <span
            className="rounded px-2 py-0.5 text-[10px] font-semibold tracking-wider uppercase"
            style={{
              backgroundColor: "var(--axiom-accent-secondary-tint)",
              color: "var(--axiom-accent-secondary)",
            }}
          >
            Conceptual Pipeline Simulation
          </span>
          <span className="tabular-nums-engineering text-xs" style={{ color: "var(--axiom-text-muted)" }}>
            Stage {step}/8
          </span>
        </div>

        <div className="flex items-center gap-1.5">
          {!prefersReduced ? (
            <button
              type="button"
              onClick={() => setPaused((p) => !p)}
              aria-label={paused ? "Resume pipeline animation" : "Pause pipeline animation"}
              className="inline-flex h-7 items-center gap-1 rounded border px-2 text-xs font-medium"
              style={{
                backgroundColor: "var(--axiom-bg-elevated)",
                borderColor: "var(--axiom-border-subtle)",
                color: "var(--axiom-text-secondary)",
              }}
            >
              {paused ? <Play className="h-3 w-3" /> : <Pause className="h-3 w-3" />}
              <span>{paused ? "Play" : "Pause"}</span>
            </button>
          ) : null}
          <button
            type="button"
            onClick={() => {
              setStep(1);
              setPaused(false);
            }}
            aria-label="Restart pipeline animation"
            className="inline-flex h-7 items-center justify-center rounded border px-2 text-xs"
            style={{
              backgroundColor: "var(--axiom-bg-elevated)",
              borderColor: "var(--axiom-border-subtle)",
              color: "var(--axiom-text-secondary)",
            }}
          >
            <RotateCcw className="h-3 w-3" />
          </button>
        </div>
      </div>

      {/* Original SVG Architecture Compiler Sequence */}
      <div className="overflow-hidden rounded-lg border p-2" style={{ backgroundColor: "var(--axiom-bg-canvas)", borderColor: "var(--axiom-border-subtle)" }}>
        <svg
          viewBox="0 0 640 310"
          role="img"
          aria-label="Conceptual AXIOM tender requirement compiler flow from multi-document inputs through evidence binding, conflict resolution, and residual recovery"
          className="h-auto w-full"
        >
          {/* Subtle grid backdrop */}
          <defs>
            <pattern id="axiom-grid" width="24" height="24" patternUnits="userSpaceOnUse">
              <path
                d="M 24 0 L 0 0 0 24"
                fill="none"
                stroke="var(--axiom-border-subtle)"
                strokeWidth="0.6"
                strokeOpacity="0.45"
              />
            </pattern>
          </defs>
          <rect width="640" height="310" fill="url(#axiom-grid)" rx="6" />

          {/* Column headers */}
          <text x="20" y="22" fontSize="9.5" fontWeight="600" fill="var(--axiom-text-muted)">
            1. UNSTRUCTURED PACK
          </text>
          <text x="195" y="22" fontSize="9.5" fontWeight="600" fill="var(--axiom-text-muted)">
            2. CANONICAL SPANS
          </text>
          <text x="415" y="22" fontSize="9.5" fontWeight="600" fill="var(--axiom-text-muted)">
            3. RESOLVED RECORD
          </text>

          {/* Document objects (Step >= 1) */}
          {[
            { y: 42, title: "ITB_Spec.pdf", tag: "PDF", accent: "var(--axiom-accent-primary)" },
            { y: 118, title: "BOQ_Schedule.xlsx", tag: "XLSX", accent: "var(--axiom-accent-secondary)" },
            { y: 194, title: "Corrigendum_1.pdf", tag: "REV", accent: "var(--axiom-status-warning)" },
          ].map((doc, idx) => (
            <motion.g
              key={doc.title}
              initial={false}
              animate={{ opacity: step >= 1 ? 1 : 0.25, x: step >= 1 ? 0 : -12 }}
              transition={{ duration: 0.35, delay: idx * 0.06, ease: AXIOM_EASE }}
            >
              <rect
                x="18"
                y={doc.y}
                width="130"
                height="58"
                rx="6"
                fill="var(--axiom-bg-surface)"
                stroke={step === 6 && idx === 2 ? "var(--axiom-accent-primary)" : "var(--axiom-border-strong)"}
                strokeWidth={step === 6 && idx === 2 ? "1.8" : "1"}
              />
              <rect x="28" y={doc.y + 11} width="32" height="14" rx="3" fill={doc.accent} fillOpacity="0.18" />
              <text x="33" y={doc.y + 21} fontSize="8" fontWeight="700" fill={doc.accent}>
                {doc.tag}
              </text>
              <text x="28" y={doc.y + 42} fontSize="10.5" fontWeight="600" fill="var(--axiom-text-primary)">
                {doc.title}
              </text>
            </motion.g>
          ))}

          {/* Fragments separate (Step >= 2) */}
          <motion.g
            initial={false}
            animate={{ opacity: step >= 2 ? 1 : 0.15, x: step >= 2 ? 0 : -8 }}
            transition={{ duration: 0.35, ease: AXIOM_EASE }}
          >
            {/* Frag A: Base Flow */}
            <rect
              x="192"
              y="40"
              width="174"
              height="48"
              rx="6"
              fill="var(--axiom-bg-surface)"
              stroke={step === 5 ? "var(--axiom-status-warning)" : "var(--axiom-border-subtle)"}
              strokeWidth={step === 5 ? "1.8" : "1"}
            />
            <text x="202" y="57" fontSize="9" fontWeight="600" fill="var(--axiom-text-secondary)">
              §3.1 P-101 Rated Flow
            </text>
            <text
              x="202"
              y="74"
              fontSize="10.5"
              fontWeight="700"
              fill={step >= 6 ? "var(--axiom-text-muted)" : "var(--axiom-text-primary)"}
              textDecoration={step >= 6 ? "line-through" : undefined}
            >
              150 m3/h (Base Spec)
            </text>

            {/* Frag B: Entity / BOQ */}
            <rect
              x="192"
              y="102"
              width="174"
              height="48"
              rx="6"
              fill="var(--axiom-bg-surface)"
              stroke={step === 5 ? "var(--axiom-status-warning)" : "var(--axiom-border-subtle)"}
              strokeWidth={step === 5 ? "1.8" : "1"}
            />
            <text x="202" y="119" fontSize="9" fontWeight="600" fill="var(--axiom-text-secondary)">
              BOQ Row 4 · Entity P-101
            </text>
            <text x="202" y="136" fontSize="10.5" fontWeight="700" fill="var(--axiom-text-primary)">
              Qty: 2 Nos (1 Duty + 1 Standby)
            </text>

            {/* Frag C: Amendment / Override */}
            <rect
              x="192"
              y="164"
              width="174"
              height="48"
              rx="6"
              fill="var(--axiom-bg-surface)"
              stroke={step >= 6 ? "var(--axiom-accent-primary)" : "var(--axiom-border-subtle)"}
              strokeWidth={step >= 6 ? "1.8" : "1"}
            />
            <text x="202" y="181" fontSize="9" fontWeight="600" fill="var(--axiom-accent-secondary)">
              Corrigendum #1 · Effective
            </text>
            <text x="202" y="198" fontSize="10.5" fontWeight="700" fill="var(--axiom-text-primary)">
              Read P-101 Flow: 180 m3/h
            </text>

            {/* Frag D: Residual Obligation (Step >= 7 highlighted!) */}
            <rect
              x="192"
              y="226"
              width="174"
              height="54"
              rx="6"
              fill={step >= 7 ? "var(--axiom-status-warning-tint)" : "var(--axiom-bg-surface)"}
              stroke={step >= 7 ? "var(--axiom-status-warning)" : "var(--axiom-border-subtle)"}
              strokeWidth={step >= 7 ? "1.8" : "1"}
            />
            <text
              x="202"
              y="244"
              fontSize="8.5"
              fontWeight="700"
              fill={step >= 7 ? "var(--axiom-status-warning)" : "var(--axiom-text-muted)"}
            >
              {step >= 7 ? "RESIDUAL RECOVERED (§3.1b)" : "Uninspected footnote tail"}
            </text>
            <text x="202" y="264" fontSize="10" fontWeight="600" fill="var(--axiom-text-primary)">
              Except bypass ≥ 30 m3/h min
            </text>
          </motion.g>

          {/* Connectors Doc -> Fragments (Step >= 2) */}
          <motion.g
            initial={false}
            animate={{ opacity: step >= 2 ? 0.8 : 0.1 }}
            transition={{ duration: 0.3 }}
            stroke="var(--axiom-border-strong)"
            strokeWidth="1.4"
            fill="none"
          >
            <path d="M148 70 C 170 70, 170 64, 192 64" />
            <path d="M148 145 C 170 145, 170 126, 192 126" />
            <path d="M148 223 C 170 223, 170 188, 192 188" />
          </motion.g>

          {/* Evidence Links Fragments -> Pump Record (Step >= 4) */}
          <motion.g
            initial={false}
            animate={{ opacity: step >= 4 ? 1 : 0.08 }}
            transition={{ duration: 0.35 }}
            fill="none"
          >
            <path
              d="M366 126 C 390 126, 390 95, 415 95"
              stroke="var(--axiom-accent-secondary)"
              strokeWidth="1.7"
              strokeDasharray="4 3"
            />
            <path
              d="M366 188 C 390 188, 390 128, 415 128"
              stroke={step >= 6 ? "var(--axiom-accent-primary)" : "var(--axiom-status-warning)"}
              strokeWidth="2"
            />
            <path
              d="M366 253 C 392 253, 392 178, 415 178"
              stroke={step >= 7 ? "var(--axiom-status-warning)" : "var(--axiom-border-subtle)"}
              strokeWidth="1.7"
            />
          </motion.g>

          {/* Final Emergent Pump & Compliance Record (Steps 3 -> 8) */}
          <motion.g
            initial={false}
            animate={{
              opacity: step >= 3 ? 1 : 0.15,
              scale: step === 8 ? 1 : 0.985,
            }}
            transition={{ duration: 0.35, ease: AXIOM_EASE }}
          >
            <rect
              x="415"
              y="42"
              width="206"
              height="238"
              rx="8"
              fill="var(--axiom-bg-surface)"
              stroke={step === 8 ? "var(--axiom-accent-primary)" : "var(--axiom-border-strong)"}
              strokeWidth={step === 8 ? "2" : "1.2"}
            />
            <rect
              x="415"
              y="42"
              width="206"
              height="34"
              rx="8"
              fill="var(--axiom-bg-elevated)"
            />
            <text x="427" y="63" fontSize="11" fontWeight="700" fill="var(--axiom-text-primary)">
              PUMP ENTITY · P-101
            </text>

            {/* Rated Flow Effective Row */}
            <text x="427" y="96" fontSize="9.5" fill="var(--axiom-text-muted)">
              Effective Rated Flow
            </text>
            <text
              x="427"
              y="112"
              fontSize="12"
              fontWeight="700"
              fill={
                step === 5
                  ? "var(--axiom-status-warning)"
                  : step >= 6
                  ? "var(--axiom-accent-primary)"
                  : "var(--axiom-text-primary)"
              }
            >
              {step >= 6 ? "180 m3/h (Corrigendum)" : step === 5 ? "150 vs 180 m3/h Conflict" : "150 m3/h (Base)"}
            </text>

            {/* Evidence count */}
            <text x="427" y="136" fontSize="9.5" fill="var(--axiom-text-muted)">
              Quantity &amp; Role
            </text>
            <text x="427" y="151" fontSize="11" fontWeight="600" fill="var(--axiom-text-primary)">
              2 Supplied (1D + 1S)
            </text>

            {/* Residual row */}
            <text x="427" y="176" fontSize="9.5" fill="var(--axiom-text-muted)">
              Recovered Exception
            </text>
            <text
              x="427"
              y="191"
              fontSize="10.5"
              fontWeight="600"
              fill={step >= 7 ? "var(--axiom-status-warning)" : "var(--axiom-text-muted)"}
            >
              {step >= 7 ? "Bypass ≥ 30 m3/h Verified" : "Pending residual check"}
            </text>

            {/* Final Ledger & Feasibility status */}
            <line x1="427" y1="210" x2="609" y2="210" stroke="var(--axiom-border-subtle)" />
            <rect
              x="427"
              y="222"
              width="182"
              height="44"
              rx="5"
              fill={
                step === 8
                  ? "var(--axiom-status-healthy-tint)"
                  : "var(--axiom-bg-elevated)"
              }
            />
            <text
              x="437"
              y="241"
              fontSize="9.5"
              fontWeight="700"
              fill={step === 8 ? "var(--axiom-status-healthy)" : "var(--axiom-text-secondary)"}
            >
              {step === 8 ? "100% FRAGMENTS ACCOUNTED" : "CONSERVATION AUDIT ACTIVE"}
            </text>
            <text x="437" y="256" fontSize="9" fill="var(--axiom-text-secondary)">
              {step === 8 ? "3 Evidence Links · Proof Checked" : currentStage.label}
            </text>
          </motion.g>
        </svg>
      </div>

      {/* Stage narrative + manual step buttons */}
      <div className="mt-3 space-y-2.5">
        <p className="text-xs font-medium" style={{ color: "var(--axiom-text-primary)" }}>
          {currentStage.step}. {currentStage.label}:{" "}
          <span className="font-normal" style={{ color: "var(--axiom-text-secondary)" }}>
            {currentStage.detail}
          </span>
        </p>

        <div className="grid grid-cols-4 gap-1 sm:grid-cols-8">
          {COMPILER_STAGES.map((st) => {
            const active = st.step === step;
            return (
              <button
                key={st.step}
                type="button"
                onClick={() => {
                  setStep(st.step);
                  setPaused(true);
                }}
                aria-label={`Inspect stage ${st.step}: ${st.label}`}
                className="tabular-nums-engineering rounded border py-1 text-[11px] font-semibold transition-colors"
                style={{
                  backgroundColor: active ? "var(--axiom-accent-primary-tint)" : "var(--axiom-bg-elevated)",
                  borderColor: active ? "var(--axiom-accent-primary)" : "var(--axiom-border-subtle)",
                  color: active ? "var(--axiom-accent-primary)" : "var(--axiom-text-muted)",
                }}
              >
                0{st.step}
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
}
