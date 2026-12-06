"use client";

import * as React from "react";
import { ChevronDown } from "lucide-react";
import { MotionSectionReveal } from "@/components/marketing/motion-primitives";

const FAQ_ITEMS = [
  {
    q: "Does AXIOM use LLMs to compute flow, head, or shaft power numbers?",
    a: "No. Unit conversions run through a controlled Pint + Decimal registry, hydraulic and mechanical checks execute deterministically in Python, and conflicting constraints are solved via Z3 to extract minimal unsatisfiable subsets.",
  },
  {
    q: "What happens if a tender datasheet omits fluid density or efficiency?",
    a: "AXIOM never substitutes unstated engineering defaults into tender facts. Missing values are recorded explicitly as not_stated, unresolved, or indeterminate with supporting document context.",
  },
  {
    q: "How does AXIOM handle company eligibility clauses when no manufacturer profile is entered?",
    a: "Compliance ASTs use three-valued Kleene logic (satisfied, unsatisfied, unknown). Missing company turnover, certifications, or completed project data yield unknown—blocking premature eligible verdicts while listing the exact inputs needed.",
  },
  {
    q: "How are corrigenda and addenda handled after a base tender pack is analyzed?",
    a: "HyperCore hashes uploaded documents, detects newly added or changed files, checks whether amendments alter global precedence or specific tags, invalidates only truly impacted dependency nodes, and preserves untouched document caches.",
  },
  {
    q: "Can AXIOM run without sending files to external AI APIs?",
    a: "Yes. Extraction defaults to deterministic rules (`AXIOM_AI_PROVIDER=rules_only`) and supports local Ollama models, requiring explicit per-request authorization for external providers.",
  },
] as const;

export function FaqSection() {
  const [openIndex, setOpenIndex] = React.useState<number | null>(0);

  return (
    <section
      id="faq"
      aria-labelledby="faq-heading"
      className="py-16 sm:py-20"
      style={{ backgroundColor: "var(--axiom-bg-canvas)" }}
    >
      <div className="mx-auto max-w-4xl px-4 sm:px-6 lg:px-8">
        <MotionSectionReveal className="space-y-2 text-center">
          <div className="text-xs font-semibold tracking-wider uppercase" style={{ color: "var(--axiom-accent-secondary)" }}>
            Technical FAQ
          </div>
          <h2
            id="faq-heading"
            className="text-2xl font-bold tracking-tight sm:text-3xl"
            style={{ color: "var(--axiom-text-primary)" }}
          >
            Engineering &amp; Architecture Questions
          </h2>
        </MotionSectionReveal>

        <div className="mt-8 space-y-3">
          {FAQ_ITEMS.map((item, idx) => {
            const isOpen = openIndex === idx;
            return (
              <div
                key={item.q}
                className="overflow-hidden rounded-lg border"
                style={{
                  backgroundColor: "var(--axiom-bg-surface)",
                  borderColor: isOpen ? "var(--axiom-accent-primary)" : "var(--axiom-border-subtle)",
                }}
              >
                <button
                  type="button"
                  aria-expanded={isOpen}
                  aria-controls={`faq-answer-${idx}`}
                  onClick={() => setOpenIndex(isOpen ? null : idx)}
                  className="flex w-full items-center justify-between gap-4 px-5 py-4 text-left text-sm font-semibold"
                  style={{ color: "var(--axiom-text-primary)" }}
                >
                  <span>{item.q}</span>
                  <ChevronDown
                    className={`h-4 w-4 shrink-0 transition-transform duration-200 ${
                      isOpen ? "rotate-180" : ""
                    }`}
                    style={{ color: "var(--axiom-text-muted)" }}
                  />
                </button>
                {isOpen ? (
                  <div
                    id={`faq-answer-${idx}`}
                    className="border-t px-5 py-3.5 text-xs leading-relaxed sm:text-sm"
                    style={{
                      borderColor: "var(--axiom-border-subtle)",
                      color: "var(--axiom-text-secondary)",
                    }}
                  >
                    {item.a}
                  </div>
                ) : null}
              </div>
            );
          })}
        </div>
      </div>
    </section>
  );
}
