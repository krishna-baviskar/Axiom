import { describe, expect, it, vi, afterEach } from "vitest";
import { AxiomApiError, axiomApi } from "@/lib/api-client";

describe("axiomApi OpenAPI-synchronized client", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("parses health payload cleanly", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          status: "ok",
          service: "AXIOM",
          version: "0.1.0",
          request_id: "req-1",
          timestamp: "2026-12-05T00:00:00Z",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    const health = await axiomApi.getHealth();
    expect(health.status).toBe("ok");
    expect(health.service).toBe("AXIOM");
  });

  it("raises AxiomApiError with errorCode and requestId on backend failure", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          error_code: "not_found",
          message: "Tender pack not found.",
          request_id: "req-404",
          details: {},
        }),
        {
          status: 404,
          headers: { "Content-Type": "application/json", "X-Request-ID": "req-404" },
        }
      )
    );

    await expect(axiomApi.listDocuments("missing")).rejects.toMatchObject({
      name: "AxiomApiError",
      status: 404,
      errorCode: "not_found",
      requestId: "req-404",
    });
    expect(AxiomApiError).toBeDefined();
  });

  it("queries Tender Time Machine timeline and paginated relationship graph", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            tender_pack_id: "t-1",
            selected_checkpoint_index: 0,
            selected_revision_num: 1,
            selected_label: "Base Tender Specification",
            checkpoints: [],
            effective_items: [],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            items: [],
            total: 0,
            page: 1,
            page_size: 25,
            total_pages: 1,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      );

    const tl = await axiomApi.getTimeline("t-1", 0);
    expect(tl.selected_label).toBe("Base Tender Specification");
    expect(fetchSpy.mock.calls[0]?.[0]).toContain("/api/v1/tenders/t-1/timeline?checkpoint_index=0");

    const rels = await axiomApi.listRelationships("t-1", 1, 25);
    expect(rels.total).toBe(0);
    expect(fetchSpy.mock.calls[1]?.[0]).toContain("/api/v1/tenders/t-1/relationships?page=1&page_size=25");
  });

  it("queries Zero-Loss audit report and residual fragment masks", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            tender_pack_id: "t-1",
            termination_reason: "no_actionable_tasks_remaining",
            coverage: {
              file_ingestion_coverage: 1,
              page_and_sheet_coverage: 1,
              fragment_accounting_coverage: 1,
              evidence_linked_requirement_coverage: 1,
              total_documents: 1,
              succeeded_documents: 1,
              total_fragments: 4,
              accounted_fragments: 4,
              unresolved_fragment_count: 0,
              unreadable_region_count: 0,
              residual_obligations_recovered: 1,
              unsupported_claims_rejected: 0,
              document_completion_blocked: false,
              completion_block_reasons: [],
              disclaimer: "Measured coverage only",
            },
            reconstructions_total: 3,
            reconstructions_passed: 3,
            challenges_total: 0,
            reconciliation_issues_total: 0,
            debt_tasks_total: 0,
            ledger_source_count: 4,
            ledger_requirement_count: 3,
            loop_trace: [],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            items: [],
            total: 0,
            page: 1,
            page_size: 25,
            total_pages: 1,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      );

    const zl = await axiomApi.getZeroLossReport("t-1");
    expect(zl.coverage.residual_obligations_recovered).toBe(1);
    expect(fetchSpy.mock.calls[0]?.[0]).toContain("/api/v1/tenders/t-1/zero-loss/report");

    const res = await axiomApi.listZeroLossResiduals("t-1", true, 1, 25);
    expect(res.total).toBe(0);
    expect(fetchSpy.mock.calls[1]?.[0]).toContain("/api/v1/tenders/t-1/zero-loss/residuals?only_uncovered=true");
  });

  it("queries Engineering Proof report and runs isolated hypothetical counterfactuals", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            tender_pack_id: "t-1",
            origin_kind: "derived_engineering_calculation",
            definite_contradictions_count: 1,
            engineering_concerns_count: 0,
            advisories_count: 0,
            indeterminate_missing_count: 0,
            requires_pump_curve_and_oem_data: true,
            operating_points: [],
            calculations: [],
            conflict_cores: [],
            findings: [],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            simulation_id: "sim-1",
            tender_pack_id: "t-1",
            pump_id: "p-1",
            scenario_name: "Test Upgrade",
            origin_kind: "hypothetical_simulation",
            overrides: { motor_power: "132 kW" },
            max_flow_at_fixed_head_and_power_m3h: "484.57",
            max_head_at_fixed_flow_and_power_m: "107.68",
            required_hydraulic_power_kw: "78.453",
            required_shaft_power_kw: "98.066",
            solver_satisfiable: true,
            conflicts_resolved: [],
            conflicts_introduced: [],
            derived_calculations: [],
            remaining_findings: [],
            disclaimer: "HYPOTHETICAL SIMULATION ONLY",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      );

    const eng = await axiomApi.getEngineeringReport("t-1");
    expect(eng.definite_contradictions_count).toBe(1);
    expect(fetchSpy.mock.calls[0]?.[0]).toContain("/api/v1/tenders/t-1/engineering/report");

    const sim = await axiomApi.runCounterfactual("t-1", {
      scenario_name: "Test Upgrade",
      motor_power_kw: 132,
    });
    expect(sim.origin_kind).toBe("hypothetical_simulation");
    expect(sim.solver_satisfiable).toBe(true);
    expect(fetchSpy.mock.calls[1]?.[0]).toContain("/api/v1/tenders/t-1/engineering/counterfactual");
  });

  it("queries Compliance report, saves isolated ManufacturerProfile, and resolves Clarifications", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            tender_pack_id: "t-1",
            evaluated_at: "2026-12-05T00:00:00Z",
            profile_present: false,
            overall_eligibility_status: "indeterminate_missing_profile_data",
            satisfied_count: 0,
            unsatisfied_count: 0,
            unknown_count: 2,
            exemptions_applied_count: 0,
            missing_profile_inputs: ["average_annual_turnover_usd"],
            blocking_condition_ids: [],
            dealbreaker_count: 1,
            eligibility_items: [],
            deadlines: { items: [], conflicts: [] },
            checklist: { items: [], total_required: 0, satisfied_count: 0, missing_count: 0, unknown_count: 0 },
            commercial_conflicts: [],
            clarifications: [],
            open_clarifications_count: 1,
            resolved_clarifications_count: 0,
            disclaimer: "Heuristic bid-risk assessment",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            profile_id: "prof-1",
            tender_pack_id: "t-1",
            profile_present: true,
            origin_kind: "human_review_decision",
            company_name: "Apex Pumps",
            average_annual_turnover_usd: 9000000,
            net_worth_usd: null,
            certifications: ["ISO 9001"],
            completed_projects: [],
            approved_manufacturer_status: null,
            approved_authorities: [],
            available_documents: ["Signed Integrity Pact"],
            bid_security_ready: true,
            msme_or_exempt_status: false,
            is_joint_venture: false,
            max_delivery_lead_time_days: null,
            custom_qualifications: {},
            updated_at: "2026-12-05T00:00:00Z",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            clarification_id: "clr-1",
            category: "commercial_conflict",
            severity: "critical",
            title: "Confirm Closing Date",
            question_text: "Which closing date governs?",
            rationale: "Conflict across ITB and SCC.",
            source_document_id: "doc-1",
            source_document_name: "ITB.pdf",
            clause_ref: "ITB 8.1",
            related_pump_id: null,
            related_entity_ids: [],
            status: "resolved",
            resolution_notes: "Confirmed Dec 28 via email.",
            resolved_by: "sales-engineer",
            resolved_at: "2026-12-05T01:00:00Z",
            requires_user_action: false,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      );

    const comp = await axiomApi.getComplianceReport("t-1");
    expect(comp.overall_eligibility_status).toBe("indeterminate_missing_profile_data");
    expect(fetchSpy.mock.calls[0]?.[0]).toContain("/api/v1/tenders/t-1/compliance/report");

    const prof = await axiomApi.upsertManufacturerProfile("t-1", {
      company_name: "Apex Pumps",
      average_annual_turnover_usd: 9000000,
      certifications: ["ISO 9001"],
      completed_projects: [],
      approved_authorities: [],
      available_documents: ["Signed Integrity Pact"],
      bid_security_ready: true,
      msme_or_exempt_status: false,
      is_joint_venture: false,
      custom_qualifications: {},
    });
    expect(prof.origin_kind).toBe("human_review_decision");
    expect(fetchSpy.mock.calls[1]?.[0]).toContain("/api/v1/tenders/t-1/compliance/profile");

    const clr = await axiomApi.resolvePreBidClarification("t-1", "clr-1", {
      resolution_notes: "Confirmed Dec 28 via email.",
      resolved_by: "sales-engineer",
    });
    expect(clr.status).toBe("resolved");
    expect(fetchSpy.mock.calls[2]?.[0]).toContain("/api/v1/tenders/t-1/clarifications/clr-1/resolve");
  });

  it("queries HyperCore metrics, FTS5 search, incremental recompile, and cache invalidation", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            tender_pack_id: "t-1",
            profile_name: "balanced",
            latest_run_metrics: { total_runtime_ms: 42.5, cache_hits: 3, cache_misses: 1 },
            dag_summary: { completed_tasks: 6 },
            working_memory_summary: { compact_records: 5 },
            cache_stats: { disk_bytes: 2048 },
            resource_stats: { max_workers: 4 },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            tender_pack_id: "t-1",
            query: "cavitation",
            total: 1,
            hits: [
              {
                item_id: "f-1",
                item_kind: "fragment",
                document_id: "d-1",
                title_or_param: "TS 4.3",
                snippet: "pump requires [cavitation] NPSH3 margin",
                bm25_score: -1.2,
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            tender_pack_id: "t-1",
            profile_name: "balanced",
            changed_document_ids: ["d-2"],
            unchanged_document_ids: ["d-1"],
            global_invalidation: false,
            invalidation_reasons: ["localized_document_change"],
            affected_dependency_nodes: 2,
            added_fingerprints_count: 1,
            removed_fingerprints_count: 0,
            unchanged_fingerprints_count: 4,
            metrics: { total_runtime_ms: 19.0, reused_cached_documents: 1 },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            tender_pack_id: "t-1",
            workspace_id: "ws-1",
            removed_entries: 4,
            cache_stats: { disk_bytes: 0 },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      );

    const m = await axiomApi.getHyperCoreMetrics("t-1");
    expect(m.profile_name).toBe("balanced");
    expect(fetchSpy.mock.calls[0]?.[0]).toContain("/api/v1/tenders/t-1/hypercore/metrics");

    const s = await axiomApi.searchHyperCoreIndex("t-1", "cavitation");
    expect(s.total).toBe(1);
    expect(fetchSpy.mock.calls[1]?.[0]).toContain("/api/v1/tenders/t-1/hypercore/search?q=cavitation");

    const inc = await axiomApi.runHyperCoreIncremental("t-1", {
      profile: "balanced",
      external_data_authorized: false,
    });
    expect(inc.unchanged_document_ids).toEqual(["d-1"]);
    expect(fetchSpy.mock.calls[2]?.[0]).toContain("/api/v1/tenders/t-1/hypercore/incremental-run");

    const inv = await axiomApi.invalidateHyperCoreCache("t-1", { namespace: null });
    expect(inv.removed_entries).toBe(4);
    expect(fetchSpy.mock.calls[3]?.[0]).toContain("/api/v1/tenders/t-1/hypercore/cache/invalidate");
  });
});
