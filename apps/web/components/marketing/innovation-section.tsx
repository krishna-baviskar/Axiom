"use client";

import { MotionSectionReveal } from "@/components/marketing/motion-primitives";

interface InnovationSpec {
  id: string;
  number: string;
  title: string;
  mechanism: string;
  summary: string;
  diagram: React.ReactNode;
}

const INNOVATIONS: readonly InnovationSpec[] = [
  {
    id: "conservation",
    number: "01",
    title: "Conservation of Requirements",
    mechanism: "100% Fragment Accounting",
    summary:
      "No text chunk disappears silently. Every fragment receives an audited disposition: technical, commercial, duplicate, superseded, excluded, or unresolved.",
    diagram: (
      <svg viewBox="0 0 280 88" className="h-auto w-full" aria-hidden="true">
        <rect x="6" y="14" width="66" height="58" rx="5" fill="var(--axiom-bg-surface)" stroke="var(--axiom-border-strong)" />
        <text x="15" y="38" fontSize="9" fontWeight="700" fill="var(--axiom-text-primary)">N = 48</text>
        <text x="15" y="53" fontSize="8" fill="var(--axiom-text-muted)">Fragments</text>
        <path d="M72 43 H 104" stroke="var(--axiom-accent-secondary)" strokeWidth="1.6" />
        <rect x="104" y="8" width="170" height="20" rx="4" fill="var(--axiom-accent-primary-tint)" />
        <text x="112" y="21" fontSize="8.5" fontWeight="600" fill="var(--axiom-accent-primary)">Technical / Commercial (29)</text>
        <rect x="104" y="33" width="170" height="20" rx="4" fill="var(--axiom-bg-elevated)" />
        <text x="112" y="46" fontSize="8.5" fill="var(--axiom-text-secondary)">Duplicate / Superseded (17)</text>
        <rect x="104" y="58" width="170" height="20" rx="4" fill="var(--axiom-status-warning-tint)" />
        <text x="112" y="71" fontSize="8.5" fontWeight="600" fill="var(--axiom-status-warning)">Unresolved Queue (2) · Sum = 48</text>
      </svg>
    ),
  },
  {
    id: "residual",
    number: "02",
    title: "Residual Semantic Extraction",
    mechanism: "Span-Level Coverage Masks",
    summary:
      "Tracked character spans mask already-extracted segments inside paragraphs so remaining unmasked clauses, exceptions, and footnotes are re-inspected.",
    diagram: (
      <svg viewBox="0 0 280 88" className="h-auto w-full" aria-hidden="true">
        <rect x="6" y="10" width="268" height="32" rx="5" fill="var(--axiom-bg-surface)" stroke="var(--axiom-border-subtle)" />
        <rect x="12" y="18" width="138" height="16" rx="3" fill="var(--axiom-bg-elevated)" />
        <text x="16" y="29" fontSize="8" fill="var(--axiom-text-muted)">MASKED: Rated flow 180 m3/h</text>
        <rect x="154" y="18" width="114" height="16" rx="3" fill="var(--axiom-status-warning-tint)" stroke="var(--axiom-status-warning)" strokeWidth="1" />
        <text x="159" y="29" fontSize="8" fontWeight="700" fill="var(--axiom-status-warning)">unless seawater T&gt;35C</text>
        <path d="M210 42 V 56" stroke="var(--axiom-status-warning)" strokeWidth="1.4" strokeDasharray="3 2" />
        <rect x="74" y="56" width="198" height="22" rx="4" fill="var(--axiom-status-warning-tint)" />
        <text x="84" y="70" fontSize="8.5" fontWeight="600" fill="var(--axiom-status-warning)">Recovered Conditional Exception Node</text>
      </svg>
    ),
  },
  {
    id: "double-entry",
    number: "03",
    title: "Double-Entry Accounting",
    mechanism: "Source ↔ Requirement Ledger",
    summary:
      "Links every extracted requirement back to verified source text spans while cross-auditing source atoms that lack representation.",
    diagram: (
      <svg viewBox="0 0 280 88" className="h-auto w-full" aria-hidden="true">
        <rect x="8" y="12" width="108" height="28" rx="4" fill="var(--axiom-bg-surface)" stroke="var(--axiom-accent-secondary)" />
        <text x="16" y="29" fontSize="8.5" fontWeight="600" fill="var(--axiom-text-primary)">Source Span Debit</text>
        <rect x="164" y="12" width="108" height="28" rx="4" fill="var(--axiom-bg-surface)" stroke="var(--axiom-accent-primary)" />
        <text x="172" y="29" fontSize="8.5" fontWeight="600" fill="var(--axiom-text-primary)">Requirement Credit</text>
        <path d="M116 26 H 164" stroke="var(--axiom-status-healthy)" strokeWidth="1.8" />
        <rect x="8" y="50" width="264" height="26" rx="4" fill="var(--axiom-status-critical-tint)" />
        <text x="18" y="66" fontSize="8.5" fontWeight="600" fill="var(--axiom-status-critical)">Unbacked AI Claim (no matching span) → REJECTED</text>
      </svg>
    ),
  },
  {
    id: "reverse-recon",
    number: "04",
    title: "Reverse Tender Reconstruction",
    mechanism: "Deterministic Structural Diff",
    summary:
      "Reconstructs obligation syntax solely from normalized structured fields—never raw prose copies—to catch dropped thresholds, OR branches, and negations.",
    diagram: (
      <svg viewBox="0 0 280 88" className="h-auto w-full" aria-hidden="true">
        <rect x="8" y="12" width="110" height="28" rx="4" fill="var(--axiom-bg-surface)" stroke="var(--axiom-border-strong)" />
        <text x="16" y="29" fontSize="8.5" fill="var(--axiom-text-primary)">Structured IR Fields</text>
        <path d="M118 26 H 158" stroke="var(--axiom-accent-secondary)" strokeWidth="1.6" />
        <rect x="158" y="12" width="114" height="28" rx="4" fill="var(--axiom-bg-surface)" stroke="var(--axiom-border-strong)" />
        <text x="166" y="29" fontSize="8.5" fill="var(--axiom-text-primary)">Synthetic Clause</text>
        <rect x="8" y="50" width="264" height="26" rx="4" fill="var(--axiom-accent-secondary-tint)" />
        <text x="16" y="66" fontSize="8.5" fontWeight="600" fill="var(--axiom-accent-secondary)">Diff Check: Modal · Unit · Operator · Negation Parity</text>
      </svg>
    ),
  },
  {
    id: "info-debt",
    number: "05",
    title: "Information-Debt Scheduling",
    mechanism: "Risk-Bounded Priority Heap",
    summary:
      "Scores ambiguities by business risk, uncertainty, expected information gain, and compute cost; mandatory high-risk gates cannot be skipped.",
    diagram: (
      <svg viewBox="0 0 280 88" className="h-auto w-full" aria-hidden="true">
        <rect x="8" y="10" width="264" height="20" rx="4" fill="var(--axiom-status-critical-tint)" stroke="var(--axiom-status-critical)" strokeWidth="0.9" />
        <text x="16" y="23" fontSize="8" fontWeight="700" fill="var(--axiom-status-critical)">[MANDATORY] Unreadable NPSHa OCR Region (Protected Reserve)</text>
        <rect x="8" y="35" width="264" height="19" rx="4" fill="var(--axiom-bg-surface)" stroke="var(--axiom-border-subtle)" />
        <text x="16" y="48" fontSize="8" fill="var(--axiom-text-secondary)">[0.84 Score] Unlinked Addendum Tag Reference</text>
        <rect x="8" y="59" width="264" height="19" rx="4" fill="var(--axiom-bg-elevated)" />
        <text x="16" y="72" fontSize="8" fill="var(--axiom-text-muted)">Anti-Starvation Aging Escalates Deferred Items</text>
      </svg>
    ),
  },
  {
    id: "feasibility-proofs",
    number: "06",
    title: "Engineering Feasibility Proofs",
    mechanism: "Pint + Decimal + Z3 Conflict Cores",
    summary:
      "Computes hydraulic power, NPSH margins, driver limits, and Z3 subset-minimal conflict sets deterministically without using LLMs as calculators.",
    diagram: (
      <svg viewBox="0 0 280 88" className="h-auto w-full" aria-hidden="true">
        <rect x="8" y="10" width="124" height="32" rx="4" fill="var(--axiom-bg-surface)" stroke="var(--axiom-accent-primary)" />
        <text x="16" y="24" fontSize="8" fontWeight="600" fill="var(--axiom-text-primary)">C1: Q=250 m3/h, H=85m</text>
        <text x="16" y="36" fontSize="7.5" fill="var(--axiom-accent-secondary)">P_shaft ≈ 72.3 kW</text>
        <rect x="148" y="10" width="124" height="32" rx="4" fill="var(--axiom-bg-surface)" stroke="var(--axiom-status-critical)" />
        <text x="156" y="24" fontSize="8" fontWeight="600" fill="var(--axiom-text-primary)">C2: Motor ≤ 55 kW</text>
        <text x="156" y="36" fontSize="7.5" fill="var(--axiom-status-critical)">UNSAT Margin Violated</text>
        <rect x="8" y="50" width="264" height="26" rx="4" fill="var(--axiom-status-critical-tint)" />
        <text x="16" y="66" fontSize="8.5" fontWeight="600" fill="var(--axiom-status-critical)">Z3 Minimal Core: &#123;C1, C2&#125; → Trigger Counterfactual Lab</text>
      </svg>
    ),
  },
];

export function InnovationSection() {
  return (
    <section
      id="innovations"
      aria-labelledby="innovations-heading"
      className="border-b py-16 sm:py-20"
      style={{
        backgroundColor: "var(--axiom-bg-surface)",
        borderColor: "var(--axiom-border-subtle)",
      }}
    >
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <MotionSectionReveal className="max-w-3xl space-y-3">
          <div className="text-xs font-semibold tracking-wider uppercase" style={{ color: "var(--axiom-accent-secondary)" }}>
            Six Signature Innovations
          </div>
          <h2
            id="innovations-heading"
            className="text-2xl font-bold tracking-tight sm:text-3xl"
            style={{ color: "var(--axiom-text-primary)" }}
          >
            Self-reconciling architecture engineered against silent omissions
          </h2>
          <p className="text-sm sm:text-base" style={{ color: "var(--axiom-text-secondary)" }}>
            Every invariant runs as verifiable backend computation—not decorative percentages.
          </p>
        </MotionSectionReveal>

        <div className="mt-10 grid gap-5 md:grid-cols-2 lg:grid-cols-3">
          {INNOVATIONS.map((inn) => (
            <article
              key={inn.id}
              className="flex flex-col justify-between rounded-xl border p-5 transition-colors hover:border-[var(--axiom-border-strong)]"
              style={{
                backgroundColor: "var(--axiom-bg-canvas)",
                borderColor: "var(--axiom-border-subtle)",
              }}
            >
              <div className="space-y-2.5">
                <div className="flex items-center justify-between text-xs">
                  <span className="tabular-nums-engineering font-bold" style={{ color: "var(--axiom-accent-primary)" }}>
                    INVARIANT {inn.number}
                  </span>
                  <span
                    className="rounded px-2 py-0.5 text-[10px] font-medium"
                    style={{
                      backgroundColor: "var(--axiom-bg-elevated)",
                      color: "var(--axiom-text-secondary)",
                    }}
                  >
                    {inn.mechanism}
                  </span>
                </div>
                <h3 className="text-base font-bold" style={{ color: "var(--axiom-text-primary)" }}>
                  {inn.title}
                </h3>
                <p className="text-xs leading-relaxed" style={{ color: "var(--axiom-text-secondary)" }}>
                  {inn.summary}
                </p>
              </div>

              <div className="mt-4 rounded-lg border p-2" style={{ borderColor: "var(--axiom-border-subtle)", backgroundColor: "var(--axiom-bg-surface)" }}>
                {inn.diagram}
              </div>
            </article>
          ))}
        </div>
      </div>
    </section>
  );
}
