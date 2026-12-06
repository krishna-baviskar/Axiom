import dynamic from "next/dynamic";
import { MarketingHero } from "@/components/marketing/hero";
import { ProductPreviewSection } from "@/components/marketing/product-preview";
import { WorkflowSection } from "@/components/marketing/workflow-section";
import { InnovationSection } from "@/components/marketing/innovation-section";
import { HyperCoreSection } from "@/components/marketing/hypercore-section";
import { SecuritySection } from "@/components/marketing/security-section";
import { FaqSection } from "@/components/marketing/faq";

const LazyZeroLossDemo = dynamic(
  () =>
    import("@/components/marketing/zero-loss-demo").then((m) => m.ZeroLossDemoSection),
  {
    loading: () => (
      <section className="border-b py-16" style={{ borderColor: "var(--axiom-border-subtle)" }}>
        <div className="mx-auto max-w-7xl px-4 text-xs" style={{ color: "var(--axiom-text-muted)" }}>
          Loading interactive Zero-Loss reconciliation demo…
        </div>
      </section>
    ),
  }
);

const LazyEngineeringDemo = dynamic(
  () =>
    import("@/components/marketing/engineering-demo").then((m) => m.EngineeringDemoSection),
  {
    loading: () => (
      <section className="border-b py-16" style={{ borderColor: "var(--axiom-border-subtle)" }}>
        <div className="mx-auto max-w-7xl px-4 text-xs" style={{ color: "var(--axiom-text-muted)" }}>
          Loading deterministic hydraulic power calculator…
        </div>
      </section>
    ),
  }
);

export default function MarketingLandingPage() {
  return (
    <>
      <MarketingHero />
      <ProductPreviewSection />
      <WorkflowSection />
      <InnovationSection />
      <LazyZeroLossDemo />
      <LazyEngineeringDemo />
      <HyperCoreSection />
      <SecuritySection />
      <FaqSection />
    </>
  );
}
