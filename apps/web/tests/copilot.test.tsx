import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ThemeProvider } from "@/components/providers/theme-provider";
import { ToastProvider } from "@/components/providers/toast-provider";
import { WorkspaceShell } from "@/components/layout/workspace-shell";
import { CopilotMessage } from "@/features/copilot/components/copilot-message";
import { validateActionForExecution } from "@/features/copilot/lib/action-registry";
import { copilotStore } from "@/features/copilot/stores/copilot-store";
import { copilotContextStore } from "@/features/copilot/stores/context-store";
import type { CopilotMessageResponse } from "@/features/copilot/types/copilot";

const pushMock = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: pushMock, replace: vi.fn(), refresh: vi.fn() }),
  usePathname: () => "/tenders/t-1/pumps",
  useParams: () => ({ id: "t-1" }),
  useSearchParams: () => new URLSearchParams(),
}));

function wrap(ui: React.ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return (
    <ThemeProvider>
      <ToastProvider>
        <QueryClientProvider client={client}>{ui}</QueryClientProvider>
      </ToastProvider>
    </ThemeProvider>
  );
}

describe("Phase 18 AXIOM Copilot UI & Security", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    pushMock.mockReset();
    copilotStore.setPanelMode("open");
    copilotStore.setDraftPrompt("");
  });

  it("mounts global Copilot sidebar inside WorkspaceShell, toggles collapse/open, and reflects page/pump context", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/auth/session")) {
        return new Response(
          JSON.stringify({ authenticated: true, auth_mode: "disabled", deployment_mode: "local", is_local_single_user: true, allow_self_registration: true, workspaces: [] }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      if (url.includes("/copilot/context")) {
        return new Response(
          JSON.stringify({
            workspace_id: "ws-1",
            workspace_name: "Default",
            tender_id: "t-1",
            tender_title: "Pump Pack 1",
            current_revision_num: 2,
            scope_mode: "current_tender",
            page_context: { route: "/tenders/t-1/pumps", page_type: "pumps", workspace_id: "ws-1", tender_id: "t-1" },
            active_entity_summary: {},
            dashboard_metrics: [],
            charts: [],
            tables: [],
            privacy_mode: "local_only",
            cloud_processing_allowed: false,
            ai_provider_active: "rules_only",
            security_notes: [],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      if (url.includes("/copilot/suggestions")) {
        return new Response(
          JSON.stringify({ workspace_id: "ws-1", tender_id: "t-1", suggestions: ["How many pumps are required?"] }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      if (url.includes("/copilot/conversations")) {
        return new Response(JSON.stringify({ workspace_id: "ws-1", items: [], total: 0 }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/providers")) {
        return new Response(JSON.stringify({ workspace_id: "ws-1", providers: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/health")) {
        return new Response(JSON.stringify({ status: "ok" }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.includes("/ready")) {
        return new Response(JSON.stringify({ database_ready: true }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      return new Response(JSON.stringify({ items: [], total: 0, tender_count: 0, active_processing_jobs: 0 }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    copilotContextStore.updatePageContext({ pageType: "pumps", tenderId: "t-1" });
    render(
      wrap(
        <WorkspaceShell>
          <div>Active Pump Explorer View</div>
        </WorkspaceShell>
      )
    );

    await waitFor(() => {
      expect(screen.getByTestId("copilot-panel")).toBeInTheDocument();
      expect(screen.getByTestId("copilot-context-bar")).toHaveTextContent("Pump Explorer");
      expect(screen.queryByText(/Suggested Context Questions/i)).not.toBeInTheDocument();
      expect(screen.getByLabelText("Ask AXIOM Copilot")).toBeInTheDocument();
    });

    // Collapse & re-open cleanly with accessible keyboard/button trigger
    fireEvent.click(screen.getByRole("button", { name: /Close Copilot panel/i }));
    expect(screen.queryByTestId("copilot-panel")).not.toBeInTheDocument();

    fireEvent.click(screen.getByTestId("copilot-trigger"));
    expect(screen.getByTestId("copilot-panel")).toBeInTheDocument();
  });

  it("renders typed blocks, strips script injection, navigates safely on citations, and blocks external URLs", async () => {
    const mockMsg: CopilotMessageResponse = {
      id: "m-1",
      conversation_id: "c-1",
      workspace_id: "ws-1",
      tender_pack_id: "t-1",
      role: "assistant",
      content: "### Quantity Check\n- **Total requested units:** **`3`** in `free_only` mode.<script>alert('xss')</script>",
      status: "completed",
      intent: "exact_factual",
      scope_mode: "current_tender",
      applicable_revision: 2,
      revision_warning: "Earlier turns referenced Rev #1.",
      verification_status: "verified_deterministic",
      blocks: [
        {
          block_type: "table",
          title: "Pump Quantities",
          fact_kind: "effective_requirement",
          payload: { columns: ["Tag", "Qty"], rows: [["P-101A/B", "2"], ["P-102", "1"]] },
        },
      ],
      citations: [
        {
          evidence_id: "ev-99",
          requirement_id: "req-99",
          document_id: "doc-99",
          fragment_id: "frag-99",
          original_filename: "spec_main.pdf",
          page_number: 1,
          excerpt: "Quantity 2 units",
          fact_kind: "extracted_fact",
        },
      ],
      tool_summaries: [
        {
          tool_name: "calculate_total_quantity",
          family: "pump",
          status: "completed",
          summary: "Calculated 3 units",
          latency_ms: 4.2,
          cache_hit: false,
          record_count: 2,
        },
      ],
      actions: [],
      assumptions: [],
      unresolved_information: [],
      suggested_followups: ["Compare P-101A/B and P-102"],
      created_at: new Date().toISOString(),
    };

    const { container } = render(
      wrap(
        <CopilotMessage
          message={mockMsg}
          onTriggerAction={vi.fn()}
          onRegenerate={vi.fn()}
        />
      )
    );

    expect(container.querySelector("script")).toBeNull();
    expect(container.querySelector("strong")?.textContent).toContain("Total requested units:");
    expect(container.querySelector("code")?.textContent).toBe("3");
    expect(container.textContent).not.toContain("**");
    expect(screen.getByText(/Earlier turns referenced Rev #1/i)).toBeInTheDocument();
    expect(screen.getByText(/Pump Quantities/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /spec_main\.pdf/i }));
    expect(pushMock).toHaveBeenCalledWith(
      "/tenders/t-1/evidence?doc=doc-99&page=1&evidence=ev-99&req=req-99"
    );

    // Phase 19: Developer Diagnostics drawer stays collapsed until explicitly clicked
    const diagBtn = screen.getByRole("button", { name: /Diagnostics/i });
    expect(diagBtn).toHaveAttribute("aria-expanded", "false");
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          workspace_id: "ws-1",
          conversation_id: "conv-1",
          message_id: "msg-99",
          diagnostics: {
            message_id: "msg-99",
            conversation_id: "conv-1",
            detected_intent: { primary_intent: "pump_quantity", user_objective: "pump_quantity", complexity: "simple" },
            subqueries: [{ tool_name: "calculate_total_quantity", rationale: "Sum supply units" }],
            tools_executed: [],
            retrieval_queries: [],
            retrieval_hits_count: 2,
            retrieval_hits_preview: [],
            sufficiency_checks: [{ iteration: 1, is_sufficient: true, notes: ["All required evidence found"] }],
            answer_plan: {},
            verification_outcome: { status: "verified_deterministic" },
            model_route: { provider_id: "rules_only", model_id: "deterministic", input_tokens: 0, output_tokens: 0 },
            focus_state_after: {},
            total_latency_ms: 14.5,
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );
    fireEvent.click(diagBtn);
    await waitFor(() => {
      expect(screen.getByText(/intent: pump_quantity/i)).toBeInTheDocument();
      expect(screen.getByText(/calculate_total_quantity/i)).toBeInTheDocument();
    });

    // Unsafe URLs must be rejected by action registry
    expect(
      validateActionForExecution({
        action_id: "bad-1",
        label: "Bad",
        action_type: "navigate",
        target_route: "https://evil.example/steal",
        requires_confirmation: false,
        is_destructive: false,
      }).allowed
    ).toBe(false);
    expect(
      validateActionForExecution({
        action_id: "bad-2",
        label: "XSS",
        action_type: "navigate",
        target_route: "javascript:alert(1)",
        requires_confirmation: false,
        is_destructive: false,
      }).allowed
    ).toBe(false);
  });
});
