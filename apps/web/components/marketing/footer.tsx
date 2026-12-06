import Link from "next/link";
import { AxiomLogoMark } from "@/components/marketing/motion-primitives";

export function MarketingFooter() {
  return (
    <footer
      className="border-t py-12"
      style={{
        backgroundColor: "var(--axiom-bg-surface)",
        borderColor: "var(--axiom-border-subtle)",
      }}
    >
      <div className="mx-auto grid max-w-7xl gap-8 px-4 sm:px-6 md:grid-cols-4 lg:px-8">
        <div className="space-y-3 md:col-span-2">
          <Link href="/" className="flex items-center gap-2.5">
            <AxiomLogoMark className="h-7 w-7" />
            <span className="text-sm font-bold tracking-wider" style={{ color: "var(--axiom-text-primary)" }}>
              AXIOM
            </span>
          </Link>
          <p className="max-w-md text-xs leading-relaxed" style={{ color: "var(--axiom-text-secondary)" }}>
            Zero-Loss Industrial Tender Intelligence for industrial pump manufacturers. Evidence-pinned
            extraction, self-reconciling conservation audits, deterministic hydraulic proofs, and
            incremental amendment compilation.
          </p>
        </div>

        <div className="space-y-2 text-xs">
          <h3 className="font-semibold uppercase tracking-wider" style={{ color: "var(--axiom-text-muted)" }}>
            Platform
          </h3>
          <ul className="space-y-1.5" style={{ color: "var(--axiom-text-secondary)" }}>
            <li>
              <Link href="/workspace" className="hover:underline">
                Command Center
              </Link>
            </li>
            <li>
              <Link href="/tenders" className="hover:underline">
                Tender Packs
              </Link>
            </li>
            <li>
              <Link href="/docs" className="hover:underline">
                Documentation
              </Link>
            </li>
            <li>
              <Link href="#zero-loss-demo" className="hover:underline">
                Interactive Zero-Loss Demo
              </Link>
            </li>
            <li>
              <Link href="#engineering-demo" className="hover:underline">
                Hydraulic Power Calculator
              </Link>
            </li>
          </ul>
        </div>

        <div className="space-y-2 text-xs">
          <h3 className="font-semibold uppercase tracking-wider" style={{ color: "var(--axiom-text-muted)" }}>
            Architecture
          </h3>
          <ul className="space-y-1.5" style={{ color: "var(--axiom-text-secondary)" }}>
            <li>
              <Link href="#how-it-works" className="hover:underline">
                4-Step Workflow
              </Link>
            </li>
            <li>
              <Link href="#innovations" className="hover:underline">
                Six Zero-Loss Invariants
              </Link>
            </li>
            <li>
              <Link href="#hypercore" className="hover:underline">
                HyperCore Engine
              </Link>
            </li>
            <li>
              <Link href="#security" className="hover:underline">
                Privacy &amp; External Controls
              </Link>
            </li>
            <li>
              <Link href="#faq" className="hover:underline">
                Engineering FAQ
              </Link>
            </li>
          </ul>
        </div>
      </div>

      <div
        className="mx-auto mt-10 flex max-w-7xl flex-wrap items-center justify-between gap-2 border-t px-4 pt-6 text-xs sm:px-6 lg:px-8"
        style={{
          borderColor: "var(--axiom-border-subtle)",
          color: "var(--axiom-text-muted)",
        }}
      >
        <span>AXIOM Core &amp; HyperCore</span>
        <span>Deterministic verification · Explicit missing-data states · Zero-Loss provenance</span>
      </div>
    </footer>
  );
}
