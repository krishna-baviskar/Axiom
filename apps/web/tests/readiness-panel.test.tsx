import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ReadinessPanel } from "@/features/system/readiness-panel";

function renderWithQuery(ui: React.ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

describe("ReadinessPanel", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders live readiness checks and degraded mode alerts", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/ready")) {
        return new Response(
          JSON.stringify({
            status: "ready",
            database_ready: true,
            storage_ready: true,
            checks: [
              { name: "database", healthy: true, detail: "SQLite WAL ok" },
              { name: "storage", healthy: true, detail: "Writable" },
            ],
            request_id: "req-r1",
            timestamp: "2026-12-05T00:00:00Z",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      return new Response(
        JSON.stringify({
          app_name: "AXIOM",
          app_subtitle: "Zero-Loss Industrial Tender Intelligence",
          api_version: "0.1.0",
          deployment_mode: "local",
          auth_mode: "disabled",
          ai_provider: "rules_only",
          ai_model: "qwen2.5:7b-instruct",
          default_profile: "balanced",
          worker_concurrency: 4,
          processing_timeout_seconds: 300,
          ocr_enabled: true,
          ocr_languages: "en",
          max_upload_mb: 100,
          max_files_per_pack: 50,
          workspace_count: 1,
          degraded_modes: ["AI extraction configured in deterministic rules_only mode."],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    });

    renderWithQuery(<ReadinessPanel />);

    await waitFor(() => {
      expect(screen.getByText(/SQLite WAL ok/i)).toBeInTheDocument();
      expect(screen.getByText(/Explicit Degraded Modes/i)).toBeInTheDocument();
    });
  });
});
