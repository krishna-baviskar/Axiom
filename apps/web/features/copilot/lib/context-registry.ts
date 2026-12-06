import type { CopilotPageType } from "@/features/copilot/types/copilot";

export function inferPageTypeFromPathname(pathname: string): CopilotPageType {
  if (!pathname || pathname === "/dashboard") return "dashboard";
  if (pathname === "/tenders") return "tenders_list";
  if (pathname === "/tenders/new") return "tender_upload";
  if (pathname.startsWith("/benchmarks")) return "benchmarks";
  if (pathname.startsWith("/workspace")) return "workspaces";
  if (pathname.startsWith("/hypercore/ai-usage")) return "ai_usage";
  if (pathname === "/settings/ai-providers") return "ai_providers";
  if (pathname === "/settings/model-routing") return "model_routing";
  if (pathname === "/settings/fallback") return "fallback";
  if (pathname === "/settings/budgets") return "budgets";
  if (pathname.startsWith("/settings")) return "settings";
  if (pathname.startsWith("/docs")) return "docs";

  const tenderMatch = /^\/tenders\/([^/]+)(?:\/(.*))?$/.exec(pathname);
  if (tenderMatch) {
    const sub = (tenderMatch[2] || "").split("/")[0];
    if (!sub) return "tender_overview";
    if (sub === "processing") return "processing";
    if (sub === "pumps") {
      return /^\/tenders\/[^/]+\/pumps\/[^/]+/.test(pathname) ? "pump_detail" : "pumps";
    }
    if (sub === "compliance") return "compliance";
    if (sub === "evidence") return "evidence";
    if (sub === "zero-loss") return "zero_loss";
    if (sub === "engineering") return "engineering";
    if (sub === "revisions") return "revisions";
    if (sub === "graph") return "graph";
    if (sub === "clarifications") return "clarifications";
    if (sub === "performance") return "performance";
    if (sub === "export") return "export";
  }
  return "other";
}

export function formatPageLabel(pageType: CopilotPageType): string {
  const labels: Record<CopilotPageType, string> = {
    dashboard: "Dashboard",
    tenders_list: "Tender Packs",
    tender_upload: "Upload Wizard",
    tender_overview: "Tender Overview",
    processing: "Processing Monitor",
    pumps: "Pump Explorer",
    pump_detail: "Pump Details",
    compliance: "Compliance Center",
    evidence: "Evidence Explorer",
    zero_loss: "Zero-Loss Auditor",
    engineering: "Engineering Lab",
    revisions: "Tender Time Machine",
    graph: "Knowledge Graph",
    clarifications: "Clarifications",
    performance: "HyperCore Monitor",
    benchmarks: "Benchmark Center",
    export: "Export Center",
    settings: "Settings",
    ai_providers: "AI Providers",
    model_routing: "Model Routing",
    fallback: "Fallback Chains",
    budgets: "AI Budgets",
    ai_usage: "AI Usage",
    workspaces: "Workspaces",
    docs: "Architecture Docs",
    other: "Workspace",
  };
  return labels[pageType] ?? "Workspace";
}
