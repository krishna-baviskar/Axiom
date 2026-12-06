# AXIOM Copilot Typed Tool Registry (`docs/COPILOT_TOOLS.md`)

Every AXIOM Copilot tool is explicitly registered in `apps/api/axiom/copilot/tool_registry.py` and executed via `CopilotToolExecutor` with RBAC checks, cooperative cancellation, latency tracking, and schema validation. Arbitrary shell commands, filesystem traversal, and raw SQL execution are strictly disabled.

| Family | Module | Registered Tools |
|---|---|---|
| **Tender** | `tools/tender_tools.py` | `get_tender_overview`, `list_authorized_tenders`, `compare_tenders`, `get_tender_metadata`, `get_document_manifest`, `get_current_revision` |
| **Pump** | `tools/pump_tools.py` | `list_requested_pumps`, `get_pump_details`, `compare_pumps`, `filter_pumps`, `calculate_total_quantity`, `get_pump_requirement`, `list_pump_validation_findings`, `get_pump_quantity_breakdown`, `get_pump_source_evidence` |
| **Document** | `tools/document_tools.py` | `search_document_content`, `get_document_page`, `get_spreadsheet_cells`, `get_document_fragment`, `resolve_document_reference`, `search_original_clause`, `list_unreadable_regions` |
| **Evidence** | `tools/evidence_tools.py` | `get_requirement_evidence`, `validate_evidence_reference`, `find_supporting_evidence`, `find_conflicting_evidence`, `get_evidence_coordinates` |
| **Compliance** | `tools/compliance_tools.py` | `list_commercial_conditions`, `list_critical_conditions`, `get_submission_deadlines`, `get_required_documents`, `evaluate_eligibility`, `explain_eligibility_condition`, `get_unresolved_compliance_conditions` |
| **Engineering** | `tools/engineering_tools.py` | `calculate_hydraulic_power`, `calculate_shaft_power`, `validate_motor_requirement`, `compare_operating_points`, `normalize_engineering_units`, `run_supported_constraint_check`, `explain_engineering_finding`, `simulate_counterfactual`, `identify_conflicting_constraints` |
| **Revision** | `tools/revision_tools.py` | `list_amendments`, `compare_revisions`, `explain_effective_requirement`, `get_requirement_history`, `get_amendment_impact`, `list_superseded_requirements` |
| **Zero-Loss** | `tools/zero_loss_tools.py` | `get_conservation_ledger`, `get_fragment_accounting_status`, `list_residual_fragments`, `list_recovered_requirements`, `list_unsupported_claims`, `get_reconstruction_findings`, `investigate_missing_requirement`, `explain_unresolved_fragment`, `get_coverage_metrics` |
| **Knowledge Graph** | `tools/graph_tools.py` | `get_entity_neighbors`, `find_requirement_relationships`, `trace_cross_document_reference`, `explain_requirement_dependencies`, `get_affected_dependency_nodes` |
| **HyperCore Performance** | `tools/performance_tools.py` | `get_processing_status`, `get_processing_metrics`, `get_stage_runtime`, `get_cache_statistics`, `get_provider_usage`, `get_fallback_history`, `explain_processing_bottleneck` |
| **Benchmarks** | `tools/benchmark_tools.py` | `list_benchmark_runs`, `compare_benchmark_profiles` |
| **Exports** | `tools/export_tools.py` | `prepare_filtered_json_export`, `prepare_filtered_excel_export`, `prepare_clarification_report`, `prepare_compliance_checklist`, `prepare_pump_comparison_report` |
| **Navigation** | `tools/navigation_tools.py` | `open_pump_details`, `open_evidence`, `open_document_page`, `open_compliance_condition`, `open_engineering_finding`, `open_revision`, `open_zero_loss_fragment`, `apply_supported_dashboard_filter` |

All tools delegate cleanly to existing AXIOM domain repositories and proof engines:
- **Zero-Loss `investigate_missing_requirement`**: Executes `build_conservation_ledger` + `recover_from_residuals` strictly in **read-only advisory mode** — never mutating `Requirement` records silently.
- **Engineering calculations**: Use `Decimal` and `Pint` normalization; missing inputs (such as fluid density or pump efficiency) are returned explicitly in `unresolved` rather than guessed.
- **Export & Navigation actions**: Generate validated `CopilotUIAction` buttons guarded by internal route allowlists (`action_policy.py` & `action-registry.ts`).
