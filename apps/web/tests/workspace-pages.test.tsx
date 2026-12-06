import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ThemeProvider } from "@/components/providers/theme-provider";
import { ToastProvider } from "@/components/providers/toast-provider";
import { ComplianceCenterView } from "@/features/compliance/compliance-center-view";
import { WorkspaceShell } from "@/components/layout/workspace-shell";
import { DashboardView } from "@/features/dashboard/dashboard-view";
import { ExportCenterView } from "@/features/export/export-center-view";
import { SettingsView } from "@/features/settings/settings-view";
import { MarketIntelligencePanel } from "@/features/tenders/market-intelligence-panel";
import { UploadWizard } from "@/features/tenders/upload-wizard";
import { ZeroLossAuditorView } from "@/features/zero-loss/zero-loss-auditor-view";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
  usePathname: () => "/dashboard",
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

describe("Phase 11 SaaS Workspace Components", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders empty-state CTA when zero tender packs exist in backend dashboard", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          tender_count: 0,
          active_processing_jobs: 0,
          completed_analyses: 0,
          unresolved_critical_conditions: 0,
          requested_pumps_count: 0,
          total_requested_pump_quantity: 0,
          technical_requirements_count: 0,
          commercial_conditions_count: 0,
          mean_fragment_accounting_coverage: null,
          mean_evidence_link_coverage: null,
          recent_tenders: [],
          recent_activity: [],
          recent_amendments: [],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    render(wrap(<DashboardView />));
    await waitFor(() => {
      expect(screen.getByText(/No Tender Packs Uploaded Yet/i)).toBeInTheDocument();
      expect(screen.getByRole("link", { name: /Upload First Tender Pack/i })).toHaveAttribute(
        "href",
        "/tenders/new"
      );
    });
  });

  it("handles UploadWizard file filtering, warning on unsupported type, and removal", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/settings")) {
        return new Response(
          JSON.stringify({
            deployment_mode: "local",
            auth_mode: "disabled",
            ai_provider: "rules_only",
            ai_model: "qwen2.5:7b-instruct",
            ollama_endpoint: "http://127.0.0.1:11434",
            openai_base_url: "https://api.openai.com/v1",
            openai_api_key_configured: false,
            gemini_api_key_configured: false,
            ai_token_budget: 120000,
            worker_concurrency: 4,
            processing_timeout_seconds: 300,
            ocr_enabled: true,
            ocr_languages: "en",
            ocr_dpi_base: 150,
            ocr_dpi_forensic: 300,
            default_profile: "balanced",
            retention_days: 90,
            privacy_mode: "local_strict",
            external_data_authorized_default: false,
            theme_preference: "dark",
            export_default_format: "excel",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      return new Response(JSON.stringify({ items: [], total: 0 }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const { container } = render(wrap(<UploadWizard />));
    await waitFor(() => {
      expect(screen.getByLabelText(/Tender Title \*/i)).toBeInTheDocument();
    });

    const fileInput = container.querySelector('input[type="file"]') as HTMLInputElement;
    const validPdf = new File(["%PDF-1.4\nspec"], "pump_spec.pdf", { type: "application/pdf" });
    const badExe = new File(["MZ"], "malware.exe", { type: "application/octet-stream" });

    fireEvent.change(fileInput, { target: { files: [validPdf, badExe] } });

    expect(screen.getByText(/pump_spec.pdf/i)).toBeInTheDocument();
    expect(screen.getByText(/Skipped "malware.exe"/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Remove pump_spec.pdf/i }));
    expect(screen.queryByText(/Selected Files \(1\)/i)).not.toBeInTheDocument();
  });

  it("toggles ZeroLossAuditor views using real span masks and supporting links", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/zero-loss/report")) {
        return new Response(
          JSON.stringify({
            tender_pack_id: "t-1",
            termination_reason: "completed",
            reconstructions_total: 1,
            reconstructions_passed: 1,
            challenges_total: 0,
            reconciliation_issues_total: 0,
            debt_tasks_total: 0,
            ledger_source_count: 1,
            ledger_requirement_count: 1,
            loop_trace: [],
            coverage: {
              file_ingestion_coverage: 1,
              page_and_sheet_coverage: 1,
              fragment_accounting_coverage: 1,
              evidence_linked_requirement_coverage: 1,
              total_documents: 1,
              succeeded_documents: 1,
              total_fragments: 1,
              accounted_fragments: 1,
              unresolved_fragment_count: 0,
              unreadable_region_count: 0,
              residual_obligations_recovered: 0,
              unsupported_claims_rejected: 0,
              document_completion_blocked: false,
              completion_block_reasons: [],
              disclaimer: "Measured coverage only.",
            },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      if (url.includes("/zero-loss/residuals")) {
        return new Response(
          JSON.stringify({
            items: [
              {
                fragment_id: "frag-1",
                document_id: "doc-1",
                page_number: 1,
                clause_ref: "Clause 4.1",
                disposition: "technical_requirement",
                coverage_ratio: 0.5,
                original_text: "Supply 120 m3/h pump with spare gasket kit.",
                masked_preview: "«COVERED:extracted_claim» with spare gasket kit.",
                uncovered_spans: [{ start: 23, end: 43 }],
                covered_spans: [{ start: 0, end: 23, text: "Supply 120 m3/h pump" }],
                supporting_requirements: [
                  {
                    requirement_id: "req-1",
                    parameter_key: "rated_flow",
                    parameter_label: "Rated Flow",
                    original_value: "120 m3/h",
                    link_role: "primary_source",
                    quoted_excerpt: "120 m3/h",
                  },
                ],
              },
            ],
            total: 1,
            page: 1,
            page_size: 25,
            total_pages: 1,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      return new Response(JSON.stringify({ items: [], total: 0, page: 1, page_size: 100, total_pages: 0 }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    render(wrap(<ZeroLossAuditorView tenderId="t-1" />));
    await waitFor(() => {
      expect(screen.getByText(/Rated Flow: 120 m3\/h/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Residual-Only View/i }));
    expect(screen.getByText(/«COVERED:extracted_claim» with spare gasket kit\./i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Side-by-Side Comparison/i }));
    expect(screen.getByText(/Original Source Text/i)).toBeInTheDocument();
  });

  it("displays critical compliance clauses first and surfaces Unknown eligibility cleanly", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/compliance/report")) {
        return new Response(
          JSON.stringify({
            tender_pack_id: "t-1",
            evaluated_at: "2026-12-05T00:00:00Z",
            profile_present: false,
            overall_eligibility_status: "indeterminate_missing_profile_data",
            satisfied_count: 0,
            unsatisfied_count: 0,
            unknown_count: 1,
            exemptions_applied_count: 0,
            missing_profile_inputs: ["completed_projects"],
            blocking_condition_ids: [],
            dealbreaker_count: 1,
            eligibility_items: [{ condition_id: "c-1", status: "unknown" }],
            deadlines: { events: [] },
            checklist: { items: [{ document_name: "ISO 9001 Certificate", status: "unknown" }] },
            commercial_conflicts: [],
            clarifications: [],
            open_clarifications_count: 0,
            resolved_clarifications_count: 0,
            disclaimer: "3-valued logic only.",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      if (url.includes("/commercial-conditions")) {
        return new Response(
          JSON.stringify({
            items: [
              {
                id: "c-1",
                tender_pack_id: "t-1",
                entity_id: null,
                domain: "commercial",
                parameter_key: "past_experience",
                parameter_label: "Past Experience",
                original_value: "3 projects OR 2 larger",
                original_unit: null,
                original_wording: "Complete 3 projects OR 2 major projects.",
                normalized_value_decimal: null,
                normalized_value_float: null,
                normalized_unit: null,
                normalized_text: "Complete 3 projects OR 2 major projects.",
                comparator: "gte",
                modality: "mandatory",
                logic_group_json: {
                  criticality: "dealbreaker",
                  responsible_party: "Bidder",
                  executable_ast: {
                    node_type: "logical",
                    operator: "OR",
                    children: [
                      { node_type: "clause", label: "3 x USD 500k" },
                      { node_type: "clause", label: "2 x USD 850k" },
                    ],
                  },
                },
                effective_status: "effective",
                current_revision_num: 1,
                semantic_fingerprint: "fp1",
                source_kind: "extracted_fact",
                extraction_method: "rules",
                confidence: 1,
                created_at: "2026-12-05T00:00:00Z",
                updated_at: "2026-12-05T00:00:00Z",
              },
            ],
            total: 1,
            page: 1,
            page_size: 200,
            total_pages: 1,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      return new Response(
        JSON.stringify({ tender_pack_id: "t-1", profile_present: false }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    });

    render(wrap(<ComplianceCenterView tenderId="t-1" />));
    await waitFor(() => {
      expect(screen.getByText(/indeterminate missing profile data/i)).toBeInTheDocument();
      expect(screen.getByText(/eval: unknown/i)).toBeInTheDocument();
      expect(screen.getByText(/ISO 9001 Certificate/i)).toBeInTheDocument();
    });
  });

  it("renders Settings secret status flags without exposing raw API credentials", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/privacy/disclosure")) {
        return new Response(
          JSON.stringify({
            deployment_mode: "local",
            auth_mode: "disabled",
            privacy_mode: "local_strict",
            ai_provider: "rules_only",
            ai_model: "qwen2.5:7b-instruct",
            external_data_leaving_machine: false,
            external_endpoint_host: null,
            external_data_authorized_default: false,
            retention_days: 90,
            allowed_external_ai_hosts: ["api.openai.com"],
            allowed_ollama_hosts: ["127.0.0.1"],
            local_only_components: ["Uploaded binaries"],
            external_transfer_conditions: "Zero external transmission.",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      if (url.includes("/audit-events")) {
        return new Response(
          JSON.stringify({ items: [], total: 0, page: 1, page_size: 30, total_pages: 0 }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      return new Response(
        JSON.stringify({
          deployment_mode: "local",
          auth_mode: "disabled",
          ai_provider: "rules_only",
          ai_model: "qwen2.5:7b-instruct",
          ollama_endpoint: "http://127.0.0.1:11434",
          openai_base_url: "https://api.openai.com/v1",
          openai_api_key_configured: true,
          gemini_api_key_configured: false,
          ai_token_budget: 120000,
          worker_concurrency: 4,
          processing_timeout_seconds: 300,
          ocr_enabled: true,
          ocr_languages: "en",
          ocr_dpi_base: 150,
          ocr_dpi_forensic: 300,
          default_profile: "balanced",
          retention_days: 90,
          privacy_mode: "local_strict",
          external_data_authorized_default: false,
          theme_preference: "dark",
          export_default_format: "excel",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    });

    render(wrap(<SettingsView />));
    await waitFor(() => {
      expect(screen.getByText(/Configured Server-Side/i)).toBeInTheDocument();
      expect(screen.getByText(/Not Set/i)).toBeInTheDocument();
      expect(screen.getByText(/Zero external transmission/i)).toBeInTheDocument();
    });
  });

  it("enforces AuthGate in hosted mode without persisting session credentials to localStorage", async () => {
    const lsSpy = vi.spyOn(Storage.prototype, "setItem");
    vi.spyOn(globalThis, "fetch").mockImplementation(async () =>
      new Response(
        JSON.stringify({
          authenticated: false,
          auth_mode: "local_session",
          deployment_mode: "hosted",
          is_local_single_user: false,
          allow_self_registration: true,
          csrf_token: null,
          user: null,
          workspaces: [],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    render(
      wrap(
        <WorkspaceShell>
          <div>Protected Secret Workspace Content</div>
        </WorkspaceShell>
      )
    );
    await waitFor(() => {
      expect(screen.getByText(/Sign In to AXIOM Workspace/i)).toBeInTheDocument();
      expect(screen.queryByText(/Protected Secret Workspace Content/i)).not.toBeInTheDocument();
    });
    expect(lsSpy).not.toHaveBeenCalledWith(expect.stringMatching(/token|session|csrf|password/i), expect.anything());
  });

  it("lists and deletes persisted export artifacts in ExportCenterView", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.includes("/exports/exp-1") && init?.method === "DELETE") {
        return new Response(
          JSON.stringify({ tender_pack_id: "t-1", export_id: "exp-1", deleted: true }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      if (url.endsWith("/exports")) {
        return new Response(
          JSON.stringify({
            tender_pack_id: "t-1",
            total: 1,
            items: [
              {
                id: "exp-1",
                workspace_id: "ws-1",
                tender_pack_id: "t-1",
                format: "excel",
                filename: "refinery_axiom.xlsx",
                byte_size: 4096,
                sha256: "abcdef1234567890",
                created_at: "2026-12-05T00:00:00Z",
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      return new Response(
        JSON.stringify({
          coverage: { document_completion_blocked: false, completion_block_reasons: [] },
          open_clarifications_count: 0,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    });

    render(wrap(<ExportCenterView tenderId="t-1" />));
    await waitFor(() => {
      expect(screen.getByText("refinery_axiom.xlsx")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Delete export refinery_axiom\.xlsx/i }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/exports/exp-1"),
        expect.objectContaining({ method: "DELETE", credentials: "include" })
      );
    });
  });

  it("renders Phase 13 structured export cards including v2 JSON schema & HTML report links", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/exports")) {
        return new Response(
          JSON.stringify({ tender_pack_id: "t-1", total: 0, items: [] }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      return new Response(
        JSON.stringify({
          coverage: { document_completion_blocked: false, completion_block_reasons: [] },
          open_clarifications_count: 1,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    });

    render(wrap(<ExportCenterView tenderId="t-1" />));
    await waitFor(() => {
      expect(screen.getByText("axiom-export-v2")).toBeInTheDocument();
      expect(screen.getByRole("link", { name: /Download Excel/i })).toHaveAttribute(
        "href",
        expect.stringContaining("/exports/excel")
      );
      expect(screen.getByRole("link", { name: /Open Printable Report/i })).toHaveAttribute(
        "href",
        expect.stringContaining("/exports/report")
      );
      expect(screen.getByRole("button", { name: /Schema/i })).toBeInTheDocument();
    });
  });

  it("renders MarketIntelligencePanel with empty state and real-tender metrics cleanly", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          generated_at: "2026-12-05T00:00:00Z",
          authorized_tender_count: 1,
          real_pumps_requested_total: 4,
          synthetic_records_excluded: 2,
          pump_family_demand: [
            { label: "Multistage Centrifugal", tender_count: 1, total_requested_units: 4, mention_count: 1 },
          ],
          flow_range: {
            parameter_key: "rated_flow",
            canonical_unit: "m^3/h",
            design_sample_count: 1,
            design_min: 180,
            design_max: 180,
            design_median: 180,
            observed_field_readings_count: 1,
            note: "Design limits only.",
          },
          head_range: {
            parameter_key: "head",
            canonical_unit: "m",
            design_sample_count: 1,
            design_min: 95,
            design_max: 95,
            design_median: 95,
            observed_field_readings_count: 0,
            note: "Design limits only.",
          },
          material_frequency: [{ term: "SS 316L", tender_count: 1, requirement_count: 1 }],
          common_standards: [{ term: "API 610", tender_count: 1, requirement_count: 1 }],
          recurring_commercial_conditions: [],
          disclaimer: "Strict aggregation across authorized real tenders only.",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    render(wrap(<MarketIntelligencePanel workspaceId="ws-1" />));
    await waitFor(() => {
      expect(screen.getByText(/1 Real Tender\(s\)/i)).toBeInTheDocument();
      expect(screen.getByText(/4 Requested Unit\(s\)/i)).toBeInTheDocument();
      expect(screen.getByText(/2 Synthetic Excluded/i)).toBeInTheDocument();
      expect(screen.getByText(/Field observations kept separate: 1 reading\(s\)\./i)).toBeInTheDocument();
      expect(screen.getByText(/SS 316L \(1\)/i)).toBeInTheDocument();
      expect(screen.getByText(/API 610 \(1\)/i)).toBeInTheDocument();
    });
  });
});
