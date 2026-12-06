import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ThemeProvider } from "@/components/providers/theme-provider";
import { MarketingNavbar } from "@/components/marketing/navbar";
import { MarketingHero } from "@/components/marketing/hero";
import { ProductPreviewSection } from "@/components/marketing/product-preview";
import { WorkflowSection } from "@/components/marketing/workflow-section";
import { InnovationSection } from "@/components/marketing/innovation-section";
import { ZeroLossDemoSection } from "@/components/marketing/zero-loss-demo";
import {
  EngineeringDemoSection,
  computeHypotheticalPumpPower,
} from "@/components/marketing/engineering-demo";
import { HyperCoreSection } from "@/components/marketing/hypercore-section";
import { SecuritySection } from "@/components/marketing/security-section";
import { FaqSection } from "@/components/marketing/faq";
import { MarketingFooter } from "@/components/marketing/footer";

describe("Phase 10 AXIOM SaaS Landing Page & Interactive Demos", () => {
  it("renders navbar navigation, routes, accessible mobile drawer, and theme toggle", () => {
    render(
      <ThemeProvider>
        <MarketingNavbar />
      </ThemeProvider>
    );

    expect(screen.getByRole("link", { name: /^Product$/i })).toHaveAttribute(
      "href",
      "/#product-preview"
    );
    expect(screen.getByRole("link", { name: /^How it works$/i })).toHaveAttribute(
      "href",
      "/#how-it-works"
    );
    expect(screen.getByRole("link", { name: /^Innovations$/i })).toHaveAttribute(
      "href",
      "/#innovations"
    );
    expect(screen.getByRole("link", { name: /^Architecture$/i })).toHaveAttribute(
      "href",
      "/#hypercore"
    );
    expect(screen.getByRole("link", { name: /^Security$/i })).toHaveAttribute(
      "href",
      "/#security"
    );
    expect(screen.getByRole("link", { name: /^Documentation$/i })).toHaveAttribute("href", "/docs");
    expect(screen.getByRole("link", { name: /Launch AXIOM/i })).toHaveAttribute(
      "href",
      "/workspace"
    );

    // Theme toggle switches dark <-> light mode attribute on documentElement
    const themeBtns = screen.getAllByRole("button", { name: /Switch to light mode/i });
    fireEvent.click(themeBtns[0]!);
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");

    // Accessible mobile drawer opens
    const menuBtn = screen.getByRole("button", { name: /Open navigation menu/i });
    expect(menuBtn).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(menuBtn);
    expect(menuBtn).toHaveAttribute("aria-expanded", "true");
  });

  it("renders hero messaging, CTAs, and interactive pipeline compiler simulation", () => {
    render(<MarketingHero />);

    expect(
      screen.getByRole("heading", { name: /Every requirement accounted for\./i })
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Industrial tender intelligence that verifies what it extracts and investigates what it misses\./i)
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Analyze a Tender/i })).toHaveAttribute(
      "href",
      "/tenders"
    );
    expect(screen.getByRole("link", { name: /Explore Interactive Demo/i })).toHaveAttribute(
      "href",
      "#zero-loss-demo"
    );
    expect(screen.getByText(/Conceptual Pipeline Simulation/i)).toBeInTheDocument();

    const step5Btn = screen.getByRole("button", { name: /Inspect stage 5: Conflict highlighted/i });
    fireEvent.click(step5Btn);
    expect(screen.getByText(/Stage 5\/8/i)).toBeInTheDocument();
  });

  it("renders problem contrast, 4-step interactive workflow, and all 6 signature innovations", () => {
    render(
      <>
        <ProductPreviewSection />
        <WorkflowSection />
        <InnovationSection />
      </>
    );

    expect(screen.getByText(/Unorganized Multi-Document Pack/i)).toBeInTheDocument();
    expect(screen.getByText(/AXIOM Compiled Engineering Output/i)).toBeInTheDocument();

    // Switch workflow tab to Verify
    fireEvent.click(screen.getByRole("tab", { name: /Verify/i }));
    expect(screen.getByText(/Zero-Loss Ledger Balance/i)).toBeInTheDocument();

    // All 6 signature innovations rendered with real mechanism names
    expect(screen.getByText(/Conservation of Requirements/i)).toBeInTheDocument();
    expect(screen.getByText(/Residual Semantic Extraction/i)).toBeInTheDocument();
    expect(screen.getByText(/Double-Entry Accounting/i)).toBeInTheDocument();
    expect(screen.getByText(/Reverse Tender Reconstruction/i)).toBeInTheDocument();
    expect(screen.getByText(/Information-Debt Scheduling/i)).toBeInTheDocument();
    expect(screen.getByText(/Engineering Feasibility Proofs/i)).toBeInTheDocument();
  });

  it("masks accounted spans and recovers intentionally omitted obligation in synthetic Zero-Loss demo", () => {
    render(<ZeroLossDemoSection />);

    expect(screen.getByText(/Isolated Synthetic Demonstration/i)).toBeInTheDocument();
    expect(screen.getByText(/2 \/ 3 Balanced/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Mask Accounted Spans/i }));
    expect(screen.getAllByText(/\[MASKED/i).length).toBeGreaterThanOrEqual(2);

    fireEvent.click(screen.getByRole("button", { name: /Investigate Unmasked Residual/i }));
    expect(screen.getByText(/3 \/ 3 Balanced/i)).toBeInTheDocument();
    expect(screen.getByText(/RECOVERED · BALANCED/i)).toBeInTheDocument();
  });

  it("computes deterministic pump hydraulic and shaft power accurately in hypothetical engineering demo", () => {
    const out = computeHypotheticalPumpPower({
      flowM3h: 240,
      headM: 75,
      motorKw: 55,
      densityKgM3: 1000,
      efficiencyPct: 78,
    });
    expect(out.hydraulicPowerKw).toBeCloseTo(49.03325, 3);
    expect(out.shaftPowerKw).toBeCloseTo(62.86314, 3);
    expect(out.isMotorAdequate).toBe(false);

    render(<EngineeringDemoSection />);

    expect(screen.getByText(/Hypothetical Simulation Only/i)).toBeInTheDocument();
    expect(screen.getByText(/Contradiction: Motor Undersized/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Feasible 75 kW Frame/i }));
    expect(screen.getByText(/^Satisfied$/i)).toBeInTheDocument();
  });

  it("renders HyperCore, Security, accessible FAQ accordion, and Footer without unverified claims", () => {
    render(
      <>
        <HyperCoreSection />
        <SecuritySection />
        <FaqSection />
        <MarketingFooter />
      </>
    );

    expect(screen.getByText(/Adaptive Selective OCR/i)).toBeInTheDocument();
    expect(screen.getByText(/Local-First Processing Defaults/i)).toBeInTheDocument();
    expect(screen.getByText(/should not be read as third-party regulatory certifications/i)).toBeInTheDocument();

    const firstQ = screen.getByRole("button", {
      name: /Does AXIOM use LLMs to compute flow, head, or shaft power numbers\?/i,
    });
    expect(firstQ).toHaveAttribute("aria-expanded", "true");
    fireEvent.click(firstQ);
    expect(firstQ).toHaveAttribute("aria-expanded", "false");
  });
});
