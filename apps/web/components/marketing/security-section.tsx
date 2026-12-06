"use client";

import { FileKey2, Lock, Server, Shield } from "lucide-react";
import { MotionSectionReveal } from "@/components/marketing/motion-primitives";

const SECURITY_CONTROLS = [
  {
    icon: Server,
    title: "Local-First Processing Defaults",
    description:
      "Runs deterministic extraction, physics proofs, and compliance evaluation locally by default (`rules_only` or local Ollama models). No confidential tender documents leave your environment without explicit action.",
  },
  {
    icon: Lock,
    title: "Explicit External-Provider Gate",
    description:
      "Cloud LLM calls via OpenAI-compatible or Gemini adapters remain blocked unless an authorized user explicitly sets `external_data_authorized=True` per analysis or provider setting.",
  },
  {
    icon: FileKey2,
    title: "Untrusted Document & Archive Hardening",
    description:
      "All uploaded files pass real MIME magic-byte verification, ZIP traversal/symlink/bomb limits, workbook cell bounds, path-confined storage IDs, and strict delimited untrusted-text prompt blocks.",
  },
  {
    icon: Shield,
    title: "Immutable Traceability & Origin Isolation",
    description:
      "Separates extracted tender facts (`EXTRACTED_OBSERVATION`), computed engineering derivations, hypothetical counterfactuals (`HYPOTHETICAL_SIMULATION`), and user profile inputs (`HUMAN_REVIEW_DECISION`).",
  },
] as const;

export function SecuritySection() {
  return (
    <section
      id="security"
      aria-labelledby="security-heading"
      className="border-b py-16 sm:py-20"
      style={{
        backgroundColor: "var(--axiom-bg-surface)",
        borderColor: "var(--axiom-border-subtle)",
      }}
    >
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <MotionSectionReveal className="max-w-3xl space-y-3">
          <div className="text-xs font-semibold tracking-wider uppercase" style={{ color: "var(--axiom-accent-secondary)" }}>
            Security, Privacy &amp; Governance
          </div>
          <h2
            id="security-heading"
            className="text-2xl font-bold tracking-tight sm:text-3xl"
            style={{ color: "var(--axiom-text-primary)" }}
          >
            Built to keep confidential industrial tenders under your control
          </h2>
          <p className="text-sm sm:text-base" style={{ color: "var(--axiom-text-secondary)" }}>
            Tenders contain proprietary pricing structures, client specifications, and vendor
            terms. AXIOM isolates untrusted inputs and documents every external transmission boundary.
          </p>
        </MotionSectionReveal>

        <div className="mt-10 grid gap-5 sm:grid-cols-2">
          {SECURITY_CONTROLS.map((ctrl) => {
            const Icon = ctrl.icon;
            return (
              <div
                key={ctrl.title}
                className="rounded-xl border p-5"
                style={{
                  backgroundColor: "var(--axiom-bg-canvas)",
                  borderColor: "var(--axiom-border-subtle)",
                }}
              >
                <div className="flex items-center gap-2.5">
                  <Icon className="h-5 w-5" style={{ color: "var(--axiom-accent-primary)" }} />
                  <h3 className="text-base font-bold" style={{ color: "var(--axiom-text-primary)" }}>
                    {ctrl.title}
                  </h3>
                </div>
                <p className="mt-2.5 text-xs leading-relaxed" style={{ color: "var(--axiom-text-secondary)" }}>
                  {ctrl.description}
                </p>
              </div>
            );
          })}
        </div>

        <p className="mt-6 text-xs" style={{ color: "var(--axiom-text-muted)" }}>
          Engineering note: Descriptions above reflect enforced software controls in the AXIOM
          codebase and should not be read as third-party regulatory certifications or formal security audits.
        </p>
      </div>
    </section>
  );
}
