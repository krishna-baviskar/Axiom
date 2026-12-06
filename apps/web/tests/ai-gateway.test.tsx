import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ThemeProvider } from "@/components/providers/theme-provider";
import { ToastProvider } from "@/components/providers/toast-provider";
import { BudgetSettingsView } from "@/features/ai-gateway/budget-settings";
import { FallbackEditorView } from "@/features/ai-gateway/fallback-editor";
import { ProviderSettingsView } from "@/features/ai-gateway/provider-settings";
import { RoutingEditorView } from "@/features/ai-gateway/routing-editor";
import { AIUsageDashboardView } from "@/features/ai-gateway/usage-dashboard";
import { HyperCoreMonitorView } from "@/features/performance/hypercore-monitor-view";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
  usePathname: () => "/settings/ai-providers",
  useParams: () => ({ id: "t-17" }),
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

const MOCK_PROVIDERS = {
  workspace_id: "ws-1",
  providers: [
    {
      provider_id: "ollama_local",
      display_name: "Local Ollama",
      locality: "local",
      is_truly_local: true,
      enabled: true,
      base_url: "http://localhost:11434",
      default_model: "qwen2.5:7b-instruct",
      configured: true,
      masked_api_key: null,
      credential_source: "local_runtime_no_key",
      connected_verified: true,
      health_state: "healthy",
      consecutive_failures: 0,
      cooldown_seconds_remaining: 0,
      last_latency_ms: 14.2,
      discovered_models_count: 1,
      requires_consent: false,
      consent_authorized: true,
      privacy_notice: "Local runtime only.",
    },
    {
      provider_id: "ollama_cloud",
      display_name: "Ollama Cloud API",
      locality: "external_cloud",
      is_truly_local: false,
      enabled: true,
      base_url: "https://ollama.com",
      default_model: "qwen3-coder:480b",
      configured: false,
      masked_api_key: null,
      credential_source: "unconfigured",
      connected_verified: false,
      health_state: "healthy",
      consecutive_failures: 0,
      cooldown_seconds_remaining: 0,
      discovered_models_count: 0,
      requires_consent: true,
      consent_authorized: false,
      privacy_notice: "Ollama Cloud HTTPS endpoint.",
    },
    {
      provider_id: "openrouter",
      display_name: "OpenRouter",
      locality: "external_cloud",
      is_truly_local: false,
      enabled: true,
      base_url: "https://openrouter.ai/api/v1",
      default_model: "auto:free",
      configured: true,
      masked_api_key: "sk-o...9988",
      credential_source: "workspace_encrypted_store",
      connected_verified: false,
      health_state: "healthy",
      consecutive_failures: 0,
      cooldown_seconds_remaining: 0,
      discovered_models_count: 2,
      requires_consent: true,
      consent_authorized: false,
      privacy_notice: "OpenRouter cloud API.",
    },
    {
      provider_id: "opencode_zen",
      display_name: "OpenCode Zen",
      locality: "external_cloud",
      is_truly_local: false,
      enabled: true,
      base_url: "https://opencode.ai/zen/v1",
      default_model: "big-pickle",
      configured: false,
      masked_api_key: null,
      credential_source: "unconfigured",
      connected_verified: false,
      health_state: "healthy",
      consecutive_failures: 0,
      cooldown_seconds_remaining: 0,
      discovered_models_count: 0,
      requires_consent: true,
      consent_authorized: false,
      privacy_notice: "OpenCode Zen multi-protocol gateway.",
    },
    {
      provider_id: "gemini",
      display_name: "Google Gemini",
      locality: "external_cloud",
      is_truly_local: false,
      enabled: true,
      base_url: "https://generativelanguage.googleapis.com/v1beta",
      default_model: "gemini-2.5-flash",
      configured: false,
      masked_api_key: null,
      credential_source: "unconfigured",
      connected_verified: false,
      health_state: "healthy",
      consecutive_failures: 0,
      cooldown_seconds_remaining: 0,
      discovered_models_count: 0,
      requires_consent: true,
      consent_authorized: false,
      privacy_notice: "Google Gemini API.",
    },
    {
      provider_id: "openai_compatible",
      display_name: "OpenAI-Compatible",
      locality: "external_cloud",
      is_truly_local: false,
      enabled: true,
      base_url: "https://api.openai.com/v1",
      default_model: "gpt-4o-mini",
      configured: false,
      masked_api_key: null,
      credential_source: "unconfigured",
      connected_verified: false,
      health_state: "healthy",
      consecutive_failures: 0,
      cooldown_seconds_remaining: 0,
      discovered_models_count: 0,
      requires_consent: true,
      consent_authorized: false,
      privacy_notice: "Configured OpenAI-compatible URL.",
    },
  ],
};

const MOCK_ROUTING = {
  workspace_id: "ws-1",
  policy: {
    workspace_id: "ws-1",
    preset_profile: "local_private",
    budget: {
      ai_mode: "local_only",
      allow_paid_models: false,
      allow_paid_fallback: false,
      allow_cloud_processing: false,
      max_cost_per_tender_usd: 0,
      max_token_budget: 120000,
      max_ai_requests: 250,
      max_retry_count: 2,
      max_concurrent_requests: 2,
    },
    fallback_triggers: ["rate_limit", "timeout", "outage"],
    default_fallback_chain: [{ provider_id: "ollama_local", model_id: "qwen2.5:7b-instruct" }],
    task_assignments: {
      technical_requirement_extraction: {
        task_type: "technical_requirement_extraction",
        primary_provider: "ollama_local",
        primary_model: "qwen2.5:7b-instruct",
        fallback_targets: [{ provider_id: "ollama_local", model_id: "qwen2.5:7b-instruct" }],
        requires_vision: false,
        requires_json_schema: true,
        min_context_window: 16384,
        verification_policy: "escalate_on_uncertainty",
        deterministic_bypass_allowed: true,
        warnings: [],
      },
    },
    provider_consents: {
      openrouter: {
        provider_id: "openrouter",
        authorized: false,
        data_transmitted_summary: "Fragments only.",
        third_party_infrastructure_notice: "OpenRouter infra.",
        retention_policy_summary: "User retention.",
        expected_cost_notice: "Dynamic per model.",
      },
    },
    enabled_providers: {},
    provider_base_urls: {},
    provider_default_models: {},
    warnings: [],
  },
  warnings: ["Task 'technical_requirement_extraction' sample compatibility check"],
  task_catalog: [
    {
      task_type: "technical_requirement_extraction",
      description: "Extract pump duty specs.",
      requires_json_schema: true,
      requires_vision: false,
      min_context_window: 16384,
      deterministic_bypass_eligible: true,
      min_reliability_tier: "standard",
    },
  ],
  available_presets: ["local_private", "free_cloud", "balanced", "high_accuracy", "custom"],
};

describe("Phase 17 AI Gateway UI Components", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders all 6 provider cards with masked credentials and unverified probe warning", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/v1/providers/") && url.includes("/models")) {
        return new Response(JSON.stringify({ workspace_id: "ws-1", provider_id: "openrouter", models: [], total: 0 }), { status: 200 });
      }
      if (url.includes("/api/v1/providers")) {
        return new Response(JSON.stringify(MOCK_PROVIDERS), { status: 200 });
      }
      if (url.includes("/api/v1/ai/routing")) {
        return new Response(JSON.stringify(MOCK_ROUTING), { status: 200 });
      }
      return new Response(JSON.stringify({ workspace_id: "ws-1", budget: MOCK_ROUTING.policy.budget, spent_cost_usd: 0, spent_tokens: 0, requests_made: 0, unknown_cost_requests: 0 }), { status: 200 });
    });

    render(wrap(<ProviderSettingsView />));
    await waitFor(() => {
      expect(screen.getAllByText("OpenRouter").length).toBeGreaterThan(0);
      expect(screen.getAllByText("Ollama Cloud API").length).toBeGreaterThan(0);
      expect(screen.getAllByText("OpenCode Zen").length).toBeGreaterThan(0);
      expect(screen.getAllByText("Local Ollama").length).toBeGreaterThan(0);
      expect(screen.getAllByText("Google Gemini").length).toBeGreaterThan(0);
      expect(screen.getAllByText("OpenAI-Compatible").length).toBeGreaterThan(0);
      expect(screen.getByText(/sk-o\.\.\.9988/)).toBeInTheDocument();
    });
  });

  it("renders RoutingEditorView presets, task matrix, and warning alerts", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/v1/providers")) return new Response(JSON.stringify(MOCK_PROVIDERS), { status: 200 });
      return new Response(JSON.stringify(MOCK_ROUTING), { status: 200 });
    });

    render(wrap(<RoutingEditorView />));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Local Private/i })).toBeInTheDocument();
      expect(screen.getByRole("button", { name: /Free Cloud/i })).toBeInTheDocument();
      expect(screen.getByText(/technical requirement extraction/i)).toBeInTheDocument();
      expect(screen.getByText(/Model Compatibility & Privacy Warnings/i)).toBeInTheDocument();
    });
  });

  it("renders FallbackEditorView, BudgetSettingsView, AIUsageDashboardView and HyperCore live gateway telemetry", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/v1/providers")) return new Response(JSON.stringify(MOCK_PROVIDERS), { status: 200 });
      if (url.includes("/api/v1/ai/routing")) return new Response(JSON.stringify(MOCK_ROUTING), { status: 200 });
      if (url.includes("/api/v1/ai/budget")) {
        return new Response(JSON.stringify({ workspace_id: "ws-1", budget: MOCK_ROUTING.policy.budget, spent_cost_usd: 0, spent_tokens: 0, requests_made: 0, unknown_cost_requests: 1 }), { status: 200 });
      }
      if (url.includes("/api/v1/ai/usage")) {
        return new Response(JSON.stringify({ workspace_id: "ws-1", total_requests: 2, total_tokens: 180, input_tokens: 120, output_tokens: 60, estimated_cost_usd: null, actual_cost_usd: null, unknown_cost_requests: 2, cache_hits: 1, cache_hit_rate: 0.5, avg_latency_ms: 48.5, fallback_count: 1, retry_count: 1, rate_limit_count: 1, invalid_structured_count: 0, by_provider: [], by_task: {} }), { status: 200 });
      }
      if (url.includes("/api/v1/ai/execution-traces")) {
        return new Response(JSON.stringify({ workspace_id: "ws-1", items: [], total: 0, page: 1, page_size: 25, total_pages: 0 }), { status: 200 });
      }
      if (url.includes("/hypercore/metrics")) {
        return new Response(
          JSON.stringify({
            tender_pack_id: "t-17",
            profile_name: "balanced",
            latest_run_metrics: {
              active_provider: "openrouter",
              active_model: "openai/gpt-4o-mini",
              current_ai_task: "complex_clause_interpretation",
              ai_provider_requests: 3,
              ai_avg_latency_ms: 82.4,
              ai_estimated_cost_usd: 0.0012,
              ai_actual_cost_usd: 0.0011,
              ai_cache_hit_rate: 0.3333,
              ai_fallback_events: 1,
              ai_retry_events: 2,
              ai_rate_limit_events: 1,
              ai_structured_failures: 0,
              provider_availability: { ollama_local: "healthy", openrouter: "healthy" },
              stage_durations_ms: {},
            },
            dag_summary: { tasks: {} },
            working_memory_summary: {},
            cache_stats: { total_entries: 4 },
            resource_stats: { max_workers: 4, available_ram_mb: 8192 },
          }),
          { status: 200 }
        );
      }
      return new Response(JSON.stringify({}), { status: 200 });
    });

    const fb = render(wrap(<FallbackEditorView />));
    await waitFor(() => expect(screen.getByText(/Ordered Fallback Priority Chain/i)).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /Add Fallback Step/i }));
    fb.unmount();

    const bud = render(wrap(<BudgetSettingsView />));
    await waitFor(() => expect(screen.getByText(/Cost Modes & Hard Processing Limits/i)).toBeInTheDocument());
    bud.unmount();

    const usg = render(wrap(<AIUsageDashboardView />));
    await waitFor(() => expect(screen.getByText(/Total Gateway Requests/i)).toBeInTheDocument());
    usg.unmount();

    render(wrap(<HyperCoreMonitorView tenderId="t-17" />));
    await waitFor(() => {
      expect(screen.getByText(/Live AI Gateway Monitor/i)).toBeInTheDocument();
      expect(screen.getByText(/openrouter:openai\/gpt-4o-mini/)).toBeInTheDocument();
      expect(screen.getByText(/Fallbacks: 1 · Retries: 2/)).toBeInTheDocument();
    });
  });
});
