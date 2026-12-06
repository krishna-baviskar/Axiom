"use client";

import Link from "next/link";
import { motion, useReducedMotion } from "motion/react";
import { ArrowRight, PlayCircle } from "lucide-react";
import { AXIOM_EASE } from "@/components/marketing/motion-primitives";
import { TenderCompilerAnimation } from "@/components/marketing/tender-compiler-animation";

export function MarketingHero() {
  const prefersReduced = useReducedMotion();

  return (
    <section
      aria-labelledby="hero-heading"
      className="border-b py-12 sm:py-16 lg:py-20"
      style={{
        backgroundColor: "var(--axiom-bg-canvas)",
        borderColor: "var(--axiom-border-subtle)",
      }}
    >
      <div className="mx-auto grid max-w-7xl items-center gap-10 px-4 sm:px-6 lg:grid-cols-12 lg:gap-12 lg:px-8">
        <motion.div
          initial={prefersReduced ? false : { opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.4, ease: AXIOM_EASE }}
          className="space-y-6 lg:col-span-5"
        >
          <div
            className="inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-medium"
            style={{
              backgroundColor: "var(--axiom-bg-surface)",
              borderColor: "var(--axiom-border-subtle)",
              color: "var(--axiom-accent-secondary)",
            }}
          >
            <span
              className="h-2 w-2 rounded-full"
              style={{ backgroundColor: "var(--axiom-accent-primary)" }}
            />
            <span>Zero-Loss Industrial Tender Compiler</span>
          </div>

          <div className="space-y-4">
            <h1
              id="hero-heading"
              className="text-3xl font-bold tracking-tight sm:text-4xl lg:text-5xl"
              style={{ color: "var(--axiom-text-primary)", lineHeight: 1.1 }}
            >
              Every requirement accounted for.
            </h1>

            <p
              className="text-base font-medium sm:text-lg"
              style={{ color: "var(--axiom-text-primary)" }}
            >
              Industrial tender intelligence that verifies what it extracts and investigates what it
              misses.
            </p>

            <p className="text-sm leading-relaxed sm:text-base" style={{ color: "var(--axiom-text-secondary)" }}>
              Transform complex pump tender packs into structured engineering requirements, bidding
              conditions, evidence and feasibility findings.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-3 pt-1">
            <Link
              href="/tenders"
              className="inline-flex items-center gap-2 rounded-md px-5 py-2.5 text-sm font-semibold text-white transition-colors"
              style={{ backgroundColor: "var(--axiom-accent-primary)" }}
            >
              <span>Analyze a Tender</span>
              <ArrowRight className="h-4 w-4" />
            </Link>

            <Link
              href="#zero-loss-demo"
              className="inline-flex items-center gap-2 rounded-md border px-4 py-2.5 text-sm font-semibold transition-colors"
              style={{
                backgroundColor: "var(--axiom-bg-surface)",
                borderColor: "var(--axiom-border-strong)",
                color: "var(--axiom-text-primary)",
              }}
            >
              <PlayCircle className="h-4 w-4" style={{ color: "var(--axiom-accent-secondary)" }} />
              <span>Explore Interactive Demo</span>
            </Link>
          </div>

          <dl
            className="grid grid-cols-3 gap-4 border-t pt-5 text-xs"
            style={{ borderColor: "var(--axiom-border-subtle)" }}
          >
            <div>
              <dt style={{ color: "var(--axiom-text-muted)" }}>Accounting</dt>
              <dd className="mt-0.5 font-semibold" style={{ color: "var(--axiom-text-primary)" }}>
                Span-Level Masks
              </dd>
            </div>
            <div>
              <dt style={{ color: "var(--axiom-text-muted)" }}>Feasibility</dt>
              <dd className="mt-0.5 font-semibold" style={{ color: "var(--axiom-text-primary)" }}>
                Pint + Z3 Proofs
              </dd>
            </div>
            <div>
              <dt style={{ color: "var(--axiom-text-muted)" }}>Runtime</dt>
              <dd className="mt-0.5 font-semibold" style={{ color: "var(--axiom-text-primary)" }}>
                Local-First Option
              </dd>
            </div>
          </dl>
        </motion.div>

        <div className="lg:col-span-7">
          <TenderCompilerAnimation />
        </div>
      </div>
    </section>
  );
}
