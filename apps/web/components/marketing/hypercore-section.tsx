"use client";

import { Cpu, Database, FileDiff, Gauge, ScanText } from "lucide-react";
import { MotionSectionReveal } from "@/components/marketing/motion-primitives";

const HYPERCORE_PILLARS = [
  {
    icon: ScanText,
    title: "Adaptive Selective OCR",
    detail:
      "Evaluates native PDF text density before invoking raster OCR engines. Dense digital pages bypass full-page rendering in Fast and Balanced modes while low-confidence scanned zones trigger cropped upscale retries.",
  },
  {
    icon: Gauge,
    title: "5-Tier Selective Model Routing",
    detail:
      "Routes straightforward clauses to deterministic rules (Tier 0) and lightweight classification (Tier 1), reserving compact local semantic models (Tier 2), stronger models (Tier 3), and Human Review (Tier 4) strictly for unresolved risk.",
  },
  {
    icon: Database,
    title: "Tenant-Isolated Content Caching",
    detail:
      "SHA-256 keys scoped strictly to workspace_id, parser version, schema version, model identifier, and rule version reuse valid parsed documents, fragments, OCR crops, and Z3/engineering proofs without caching failures.",
  },
  {
    icon: FileDiff,
    title: "Incremental Amendment Compilation",
    detail:
      "Hashes newly uploaded corrigenda against prior tender documents, detects localized vs tender-wide scope using O(1) dependency maps and SQLite FTS5 indexing, invalidates dirty nodes, and preserves untouched work.",
  },
  {
    icon: Cpu,
    title: "Workstation-Bounded Execution",
    detail:
      "Monitors host memory before heavy dispatches, releases temporary page image buffers, serializes local heavy model loading to fit 12 GB RAM / 4 GB VRAM machines cleanly, and records measured telemetry per stage.",
  },
] as const;

export function HyperCoreSection() {
  return (
    <section
      id="hypercore"
      aria-labelledby="hypercore-heading"
      className="border-b py-16 sm:py-20"
      style={{
        backgroundColor: "var(--axiom-bg-canvas)",
        borderColor: "var(--axiom-border-subtle)",
      }}
    >
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <MotionSectionReveal className="flex flex-wrap items-end justify-between gap-6">
          <div className="max-w-3xl space-y-3">
            <div className="text-xs font-semibold tracking-wider uppercase" style={{ color: "var(--axiom-accent-secondary)" }}>
              HyperCore Execution Architecture
            </div>
            <h2
              id="hypercore-heading"
              className="text-2xl font-bold tracking-tight sm:text-3xl"
              style={{ color: "var(--axiom-text-primary)" }}
            >
              Incremental execution under strict reliability &amp; memory constraints
            </h2>
            <p className="text-sm sm:text-base" style={{ color: "var(--axiom-text-secondary)" }}>
              Fast, Balanced, and Forensic execution profiles adjust semantic depth and OCR retries
              explicitly—never silently dropping mandatory conservation checks or unresolved warnings.
            </p>
          </div>

          <div className="grid grid-cols-3 gap-2 text-center text-xs">
            {[
              { name: "Fast", desc: "Baseline + Mandatory" },
              { name: "Balanced", desc: "Adaptive + Residual" },
              { name: "Forensic", desc: "Expanded Challenge" },
            ].map((prof) => (
              <div
                key={prof.name}
                className="rounded-lg border px-3 py-2"
                style={{
                  backgroundColor: "var(--axiom-bg-surface)",
                  borderColor: "var(--axiom-border-subtle)",
                }}
              >
                <div className="font-bold" style={{ color: "var(--axiom-accent-primary)" }}>
                  {prof.name}
                </div>
                <div className="mt-0.5 text-[11px]" style={{ color: "var(--axiom-text-muted)" }}>
                  {prof.desc}
                </div>
              </div>
            ))}
          </div>
        </MotionSectionReveal>

        <div className="mt-10 grid gap-5 md:grid-cols-2 lg:grid-cols-3">
          {HYPERCORE_PILLARS.map((item) => {
            const Icon = item.icon;
            return (
              <div
                key={item.title}
                className="rounded-xl border p-5"
                style={{
                  backgroundColor: "var(--axiom-bg-surface)",
                  borderColor: "var(--axiom-border-subtle)",
                }}
              >
                <div
                  className="inline-flex h-9 w-9 items-center justify-center rounded-md border"
                  style={{
                    backgroundColor: "var(--axiom-bg-elevated)",
                    borderColor: "var(--axiom-border-strong)",
                    color: "var(--axiom-accent-secondary)",
                  }}
                >
                  <Icon className="h-4 w-4" />
                </div>
                <h3 className="mt-3.5 text-base font-bold" style={{ color: "var(--axiom-text-primary)" }}>
                  {item.title}
                </h3>
                <p className="mt-2 text-xs leading-relaxed" style={{ color: "var(--axiom-text-secondary)" }}>
                  {item.detail}
                </p>
              </div>
            );
          })}

          <div
            className="flex flex-col justify-between rounded-xl border p-5"
            style={{
              backgroundColor: "var(--axiom-bg-elevated)",
              borderColor: "var(--axiom-border-strong)",
            }}
          >
            <div>
              <div className="text-xs font-semibold uppercase tracking-wider" style={{ color: "var(--axiom-accent-primary)" }}>
                Measured Instrumentation Only
              </div>
              <h3 className="mt-2 text-base font-bold" style={{ color: "var(--axiom-text-primary)" }}>
                Real Runtime &amp; Cache Accounting
              </h3>
              <p className="mt-2 text-xs leading-relaxed" style={{ color: "var(--axiom-text-secondary)" }}>
                Every job persists observed stage latencies, time to first usable result, traced
                peak memory, actual provider token counts, OCR page/retry counts, and cache hit
                ratios—without synthetic multiplier estimates.
              </p>
            </div>
            <div className="mt-4 font-mono text-[11px]" style={{ color: "var(--axiom-text-muted)" }}>
              /api/v1/tenders/&#123;id&#125;/hypercore/metrics
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
