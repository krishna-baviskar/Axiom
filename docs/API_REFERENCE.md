# API reference

[Run a synthetic tender through the API](API_WALKTHROUGH.md).

[Documentation](README.md) | [Start AXIOM](../QUICKSTART.md) | [Security](SECURITY.md)

Use the running application's [Swagger UI](http://127.0.0.1:8000/docs) and [OpenAPI JSON](http://127.0.0.1:8000/openapi.json) for full field definitions, media types and examples. The inventory below was generated from the current FastAPI source using an app instance without running its lifespan. The running local instance inspected during this pass used an older PDF route schema, so restart an older instance before using the executive-summary parameter. [Contract artifact](../packages/contracts/openapi.json) | [API router](../apps/api/axiom/api/router.py).

## Requests and permissions

Public system diagnostics differ from workspace and tender operations. On a protected deployment, sign in and use its session or configured bearer mode. Session-authenticated mutations require the CSRF header when applicable. The route policy and workspace membership determine whether the caller can read, mutate, or administer a tender. Use authorized synthetic data when experimenting. The OpenAPI response codes describe the declared schema. Middleware may reject unauthenticated, forbidden, invalid, rate-limited or oversized requests before a handler runs.

### Native local examples

```powershell
Invoke-RestMethod http://127.0.0.1:8000/ready
$pack = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/v1/tenders -ContentType application/json -Body '{"title":"Synthetic pump review","processing_profile":"balanced"}'
$pack.id
Invoke-RestMethod "http://127.0.0.1:8000/api/v1/tenders/$($pack.id)/documents"
```

The ready response includes status, database and storage fields. Creating a tender returns the assigned ID and record metadata. Documents use multipart upload. Add authorized files and process the tender before requesting an export.

```powershell
$root = "http://127.0.0.1:8000/api/v1/tenders/$($pack.id)"
Invoke-WebRequest "$root/exports/pdf?executive_summary=true&persist=false" -OutFile executive.pdf
```

## Operations


### Ai Gateway

| Method and path | Purpose | Inputs | Success response |
| --- | --- | --- | --- |
| `GET /api/v1/ai/budget` | Get Ai Budget Config | workspace_id (query) | 200 AIBudgetResponse |
| `PUT /api/v1/ai/budget` | Update Ai Budget Config | Body: AIBudgetUpdateRequest | 200 AIBudgetResponse |
| `GET /api/v1/ai/execution-traces` | List Ai Execution Traces | workspace_id (query), tender_pack_id (query), provider_id (query), status (query), page (query), page_size (query) | 200 AIExecutionTraceListResponse |
| `GET /api/v1/ai/routing` | Get Ai Routing Policy | workspace_id (query) | 200 AIRoutingResponse |
| `PUT /api/v1/ai/routing` | Update Ai Routing Policy | Body: AIRoutingUpdateRequest | 200 AIRoutingResponse |
| `GET /api/v1/ai/usage` | Get Ai Usage Summary | workspace_id (query), tender_pack_id (query) | 200 AIUsageSummaryResponse |
| `GET /api/v1/providers` | List Ai Providers | workspace_id (query) | 200 ProviderListResponse |
| `POST /api/v1/providers/{provider_id}/credentials` | Update Provider Credentials | provider_id (path, required); Body: ProviderCredentialUpdateRequest | 200 ProviderSummaryResponse |
| `DELETE /api/v1/providers/{provider_id}/credentials` | Delete Gateway Provider Credential | provider_id (path, required), workspace_id (query) | 200 ProviderSummaryResponse |
| `GET /api/v1/providers/{provider_id}/health` | Get Provider Health Status | provider_id (path, required), workspace_id (query) | 200 ProviderHealthDetailResponse |
| `GET /api/v1/providers/{provider_id}/models` | Discover Provider Models | provider_id (path, required), workspace_id (query), free_only (query), paid_only (query), supports_vision (query), supports_json_schema (query), min_context_window (query), truly_local_only (query), search (query), refresh (query) | 200 ProviderModelsResponse |
| `POST /api/v1/providers/{provider_id}/test` | Test Provider Connection Route | provider_id (path, required), workspace_id (query) | 200 ProviderTestResult |

### Authentication

| Method and path | Purpose | Inputs | Success response |
| --- | --- | --- | --- |
| `POST /api/v1/auth/login` | Login User | Body: AuthLoginRequest | 200 AuthSessionResponse |
| `POST /api/v1/auth/logout` | Logout User | ? | 200 AuthLogoutResponse |
| `GET /api/v1/auth/me` | Get Current User | ? | 200 AuthSessionResponse |
| `POST /api/v1/auth/register` | Register User | Body: AuthRegisterRequest | 201 AuthSessionResponse |
| `GET /api/v1/auth/session` | Get Auth Session | ? | 200 AuthSessionResponse |

### Benchmarks

| Method and path | Purpose | Inputs | Success response |
| --- | --- | --- | --- |
| `GET /api/v1/benchmarks` | List Benchmarks | workspace_id (query), limit (query) | 200 BenchmarkListResponse |
| `POST /api/v1/benchmarks/run` | Run Benchmarks | Body: BenchmarkRunRequest | 200 array of BenchmarkMetricResponse |

### Copilot

| Method and path | Purpose | Inputs | Success response |
| --- | --- | --- | --- |
| `GET /api/v1/copilot/capabilities` | Get Copilot Capabilities | workspace_id (query) | 200 CopilotCapabilitiesResponse |
| `GET /api/v1/copilot/context` | Get Copilot Context | route (query), page_type (query), workspace_id (query), tender_id (query), selected_pump_id (query), selected_requirement_id (query), selected_evidence_id (query), selected_document_id (query), selected_finding_id (query), scope_mode (query) | 200 SemanticContextEnvelope |
| `POST /api/v1/copilot/conversations` | Create Copilot Conversation | Body: CopilotConversationCreateRequest | 200 CopilotConversationSummaryResponse |
| `GET /api/v1/copilot/conversations` | List Copilot Conversations | workspace_id (query), tender_id (query) | 200 CopilotConversationListResponse |
| `GET /api/v1/copilot/conversations/{conversation_id}` | Get Copilot Conversation | conversation_id (path, required), workspace_id (query) | 200 CopilotConversationDetailResponse |
| `PATCH /api/v1/copilot/conversations/{conversation_id}` | Update Copilot Conversation | conversation_id (path, required); Body: CopilotConversationUpdateRequest | 200 CopilotConversationSummaryResponse |
| `DELETE /api/v1/copilot/conversations/{conversation_id}` | Delete Copilot Conversation | conversation_id (path, required), workspace_id (query) | 200 CopilotCancelResponse |
| `GET /api/v1/copilot/conversations/{conversation_id}/diagnostics` | Get Copilot Conversation Diagnostics | conversation_id (path, required), workspace_id (query) | 200 CopilotConversationDiagnosticsResponse |
| `POST /api/v1/copilot/conversations/{conversation_id}/messages` | Post Copilot Message | conversation_id (path, required); Body: CopilotMessageCreateRequest | 200 CopilotMessageTurnResponse |
| `POST /api/v1/copilot/messages/{message_id}/cancel` | Cancel Copilot Message | message_id (path, required), workspace_id (query) | 200 CopilotCancelResponse |
| `GET /api/v1/copilot/messages/{message_id}/diagnostics` | Get Copilot Message Diagnostics | message_id (path, required), workspace_id (query) | 200 CopilotDiagnosticsResponse |
| `GET /api/v1/copilot/messages/{message_id}/stream` | Stream Copilot Message | message_id (path, required), workspace_id (query), after_seq (query) | 200 application/json |
| `POST /api/v1/copilot/suggestions` | Get Copilot Suggestions | Body: CopilotSuggestionsRequest | 200 CopilotSuggestionsResponse |
| `GET /api/v1/copilot/usage` | Get Copilot Usage | workspace_id (query), tender_id (query) | 200 CopilotUsageResponse |

### Dashboard

| Method and path | Purpose | Inputs | Success response |
| --- | --- | --- | --- |
| `GET /api/v1/dashboard` | Get Dashboard Summary | workspace_id (query) | 200 DashboardSummaryResponse |

### Exports And Market

| Method and path | Purpose | Inputs | Success response |
| --- | --- | --- | --- |
| `GET /api/v1/exports/schema` | Get Published Export Schema | ? | 200 ExportSchemaManifestResponse |
| `GET /api/v1/market-intelligence` | Get Market Intelligence | workspace_id (query) | 200 MarketIntelligenceReport |

### Privacy

| Method and path | Purpose | Inputs | Success response |
| --- | --- | --- | --- |
| `GET /api/v1/audit-events` | List Audit Events | workspace_id (query), event_type (query), outcome (query), page (query), page_size (query) | 200 AuditEventListResponse |
| `POST /api/v1/privacy/cleanup` | Trigger Privacy Cleanup | Body: PrivacyCleanupRequest | 200 PrivacyCleanupResponse |
| `GET /api/v1/privacy/disclosure` | Get Privacy Disclosure | ? | 200 PrivacyDisclosureResponse |

### Settings

| Method and path | Purpose | Inputs | Success response |
| --- | --- | --- | --- |
| `GET /api/v1/settings` | Get Runtime Settings | ? | 200 RuntimeSettingsResponse |
| `PUT /api/v1/settings` | Update Runtime Settings | Body: RuntimeSettingsUpdateRequest | 200 RuntimeSettingsResponse |
| `DELETE /api/v1/settings/credentials/{provider}` | Delete Runtime Credential | provider (path, required) | 200 CredentialDeleteResponse |
| `POST /api/v1/settings/test-ollama` | Test Ollama Connection | Body: OllamaTestRequest / null | 200 OllamaTestResponse |

### System

| Method and path | Purpose | Inputs | Success response |
| --- | --- | --- | --- |
| `GET /api/v1/system/info` | Get System Info | ? | 200 SystemInfoResponse |
| `GET /health` | Get Health | ? | 200 HealthResponse |
| `GET /ready` | Get Readiness | ? | 200 ReadinessResponse |

### Tenders

| Method and path | Purpose | Inputs | Success response |
| --- | --- | --- | --- |
| `GET /api/v1/tenders` | List Tenders | workspace_id (query), status (query), search (query), page (query), page_size (query) | 200 TenderPackListResponse |
| `POST /api/v1/tenders` | Create Tender | Body: TenderPackCreateRequest | 201 TenderPackResponse |
| `GET /api/v1/tenders/{tender_id}` | Get Tender | tender_id (path, required) | 200 TenderPackResponse |
| `GET /api/v1/tenders/{tender_id}/clarifications` | List Prebid Clarifications | tender_id (path, required), status_filter (query) | 200 ClarificationListResponse |
| `POST /api/v1/tenders/{tender_id}/clarifications/{clarification_id}/resolve` | Resolve Prebid Clarification | tender_id (path, required), clarification_id (path, required); Body: ClarificationResolutionRequest | 200 PreBidClarificationResponse |
| `GET /api/v1/tenders/{tender_id}/commercial-conditions` | List Commercial Conditions | tender_id (path, required), domain (query), effective_status (query), parameter_key (query), search (query), page (query), page_size (query) | 200 RequirementListResponse |
| `GET /api/v1/tenders/{tender_id}/compliance/profile` | Get Manufacturer Profile | tender_id (path, required) | 200 ManufacturerProfileResponse |
| `PUT /api/v1/tenders/{tender_id}/compliance/profile` | Upsert Manufacturer Profile | tender_id (path, required); Body: ManufacturerProfileRequest | 200 ManufacturerProfileResponse |
| `GET /api/v1/tenders/{tender_id}/compliance/report` | Get Compliance Report | tender_id (path, required) | 200 ComplianceReportResponse |
| `POST /api/v1/tenders/{tender_id}/documents` | Upload Tender Document | tender_id (path, required); Body: Body_uploadTenderDocument | 201 DocumentUploadResponse |
| `GET /api/v1/tenders/{tender_id}/documents` | List Tender Documents | tender_id (path, required), role (query), status (query), page (query), page_size (query) | 200 DocumentListResponse |
| `POST /api/v1/tenders/{tender_id}/documents/batch` | Upload Tender Documents Batch | tender_id (path, required); Body: Body_uploadTenderDocumentsBatch | 201 BatchDocumentUploadResponse |
| `GET /api/v1/tenders/{tender_id}/documents/{document_id}/fragments` | List Document Fragments | tender_id (path, required), document_id (path, required), page_number (query), disposition (query), fragment_type (query), search (query), page (query), page_size (query) | 200 FragmentListResponse |
| `POST /api/v1/tenders/{tender_id}/engineering/counterfactual` | Run Engineering Counterfactual | tender_id (path, required); Body: CounterfactualScenarioRequest | 200 EngineeringCounterfactualResponse |
| `GET /api/v1/tenders/{tender_id}/engineering/report` | Get Engineering Report | tender_id (path, required) | 200 EngineeringReportResponse |
| `GET /api/v1/tenders/{tender_id}/evidence` | List Tender Evidence | tender_id (path, required), requirement_id (query), fragment_id (query), document_id (query), page (query), page_size (query) | 200 EvidenceListResponse |
| `GET /api/v1/tenders/{tender_id}/exports/json` | Export Tender Json | tender_id (path, required) | 200 TenderJsonExportResponse |
| `GET /api/v1/tenders/{tender_id}/findings` | List Validation Findings | tender_id (path, required), finding_type (query), severity (query), source_kind (query), resolution_status (query), page (query), page_size (query) | 200 ValidationFindingListResponse |
| `GET /api/v1/tenders/{tender_id}/graph/neighborhood` | Get Graph Neighborhood | tender_id (path, required), node_id (query, required), depth (query) | 200 GraphNeighborhoodResponse |
| `POST /api/v1/tenders/{tender_id}/hypercore/cache/invalidate` | Invalidate Hypercore Cache | tender_id (path, required); Body: HyperCoreCacheInvalidateRequest / null | 200 HyperCoreCacheInvalidateResponse |
| `POST /api/v1/tenders/{tender_id}/hypercore/incremental-run` | Run Hypercore Incremental | tender_id (path, required); Body: HyperCoreIncrementalRunRequest | 200 HyperCoreIncrementalRunResponse |
| `GET /api/v1/tenders/{tender_id}/hypercore/metrics` | Get Hypercore Metrics | tender_id (path, required) | 200 HyperCoreMetricsResponse |
| `GET /api/v1/tenders/{tender_id}/hypercore/search` | Search Hypercore Index | tender_id (path, required), q (query, required), limit (query), item_kind (query) | 200 HyperCoreSearchResponse |
| `POST /api/v1/tenders/{tender_id}/jobs` | Start Analysis Job | tender_id (path, required); Body: StartAnalysisRequest | 202 ProcessingJobResponse |
| `GET /api/v1/tenders/{tender_id}/jobs/{job_id}` | Get Processing Job | tender_id (path, required), job_id (path, required) | 200 ProcessingJobResponse |
| `POST /api/v1/tenders/{tender_id}/jobs/{job_id}/cancel` | Cancel Processing Job | tender_id (path, required), job_id (path, required); Body: CancelJobRequest / null | 200 ProcessingJobResponse |
| `GET /api/v1/tenders/{tender_id}/jobs/{job_id}/events` | List Job Events | tender_id (path, required), job_id (path, required), page (query), page_size (query) | 200 ProcessingEventListResponse |
| `GET /api/v1/tenders/{tender_id}/jobs/{job_id}/events/stream` | Stream Job Events | tender_id (path, required), job_id (path, required) | 200 application/json, text/event-stream |
| `GET /api/v1/tenders/{tender_id}/ledger` | List Ledger Entries | tender_id (path, required), entry_type (query), disposition (query), status (query), page (query), page_size (query) | 200 LedgerEntryListResponse |
| `GET /api/v1/tenders/{tender_id}/metrics` | Get Tender Metrics | tender_id (path, required) | 200 TenderMetricsResponse |
| `GET /api/v1/tenders/{tender_id}/pumps` | List Tender Pumps | tender_id (path, required), lifecycle_class (query), search (query), page (query), page_size (query) | 200 PumpEntityListResponse |
| `GET /api/v1/tenders/{tender_id}/relationships` | List Tender Relationships | tender_id (path, required), node_id (query), relation_type (query), page (query), page_size (query) | 200 RelationshipListResponse |
| `GET /api/v1/tenders/{tender_id}/requirements` | List Technical Requirements | tender_id (path, required), pump_id (query), domain (query), effective_status (query), parameter_key (query), search (query), page (query), page_size (query) | 200 RequirementListResponse |
| `GET /api/v1/tenders/{tender_id}/requirements/{requirement_id}/revisions` | List Requirement Revisions | tender_id (path, required), requirement_id (path, required) | 200 array of RequirementRevisionResponse |
| `POST /api/v1/tenders/{tender_id}/reviews` | Submit Human Review | tender_id (path, required); Body: HumanReviewCreateRequest | 201 HumanReviewResponse |
| `GET /api/v1/tenders/{tender_id}/reviews` | List Human Reviews | tender_id (path, required), target_type (query), page (query), page_size (query) | 200 HumanReviewListResponse |
| `GET /api/v1/tenders/{tender_id}/timeline` | Get Tender Timeline | tender_id (path, required), checkpoint_index (query), revision_num (query) | 200 TenderTimelineResponse |
| `GET /api/v1/tenders/{tender_id}/zero-loss/report` | Get Zero Loss Report | tender_id (path, required) | 200 ZeroLossReportResponse |
| `GET /api/v1/tenders/{tender_id}/zero-loss/residuals` | List Zero Loss Residuals | tender_id (path, required), only_uncovered (query), disposition (query), page (query), page_size (query) | 200 ResidualMaskListResponse |

### Tenders Workspace

| Method and path | Purpose | Inputs | Success response |
| --- | --- | --- | --- |
| `DELETE /api/v1/tenders/{tender_id}` | Delete Tender Pack | tender_id (path, required) | 200 TenderDeleteResponse |
| `GET /api/v1/tenders/{tender_id}/clarifications/export` | Export Prebid Clarifications | tender_id (path, required), format (query), ids (query), persist (query) | 200 application/json |
| `DELETE /api/v1/tenders/{tender_id}/documents/{document_id}` | Delete Tender Document | tender_id (path, required), document_id (path, required) | 200 DocumentDeleteResponse |
| `GET /api/v1/tenders/{tender_id}/documents/{document_id}/content` | Get Tender Document Content | tender_id (path, required), document_id (path, required) | 200 application/json |
| `GET /api/v1/tenders/{tender_id}/documents/{document_id}/spreadsheet` | Get Tender Document Spreadsheet | tender_id (path, required), document_id (path, required), max_rows_per_sheet (query) | 200 DocumentSpreadsheetResponse |
| `GET /api/v1/tenders/{tender_id}/exports` | List Export Artifacts | tender_id (path, required) | 200 ExportArtifactListResponse |
| `GET /api/v1/tenders/{tender_id}/exports/excel` | Export Tender Excel | tender_id (path, required), persist (query) | 200 XLSX (actual handler media type) |
| `GET /api/v1/tenders/{tender_id}/exports/json/download` | Download Tender Json Report | tender_id (path, required), persist (query) | 200 application/json |
| `GET /api/v1/tenders/{tender_id}/exports/pdf` | Export Tender Pdf | tender_id (path, required), persist (query), executive_summary (query) | 200 application/pdf (actual handler media type) |
| `GET /api/v1/tenders/{tender_id}/exports/report` | Export Tender Html Report | tender_id (path, required), persist (query) | 200 text/html (actual handler media type) |
| `DELETE /api/v1/tenders/{tender_id}/exports/{export_id}` | Delete Export Artifact | tender_id (path, required), export_id (path, required) | 200 ExportArtifactDeleteResponse |
| `GET /api/v1/tenders/{tender_id}/exports/{export_id}/download` | Download Export Artifact | tender_id (path, required), export_id (path, required) | 200 application/json |
| `GET /api/v1/tenders/{tender_id}/graph/summary` | Get Graph Summary | tender_id (path, required), node_type (query), search (query), limit (query) | 200 GraphSummaryResponse |
| `GET /api/v1/tenders/{tender_id}/jobs` | List Processing Jobs | tender_id (path, required), page (query), page_size (query) | 200 ProcessingJobListResponse |
| `POST /api/v1/tenders/{tender_id}/jobs/{job_id}/retry` | Retry Processing Job | tender_id (path, required), job_id (path, required), external_data_authorized (query) | 202 ProcessingJobResponse |
| `GET /api/v1/tenders/{tender_id}/overview` | Get Tender Overview | tender_id (path, required) | 200 TenderOverviewResponse |
| `GET /api/v1/tenders/{tender_id}/pumps/{pump_id}` | Get Tender Pump Detail | tender_id (path, required), pump_id (path, required) | 200 PumpDetailResponse |

### Workspaces

| Method and path | Purpose | Inputs | Success response |
| --- | --- | --- | --- |
| `GET /api/v1/workspaces` | List Workspaces | ? | 200 WorkspaceListResponse |
| `POST /api/v1/workspaces` | Create Workspace | Body: WorkspaceCreateRequest | 201 WorkspaceResponse |
| `GET /api/v1/workspaces/{workspace_id}` | Get Workspace | workspace_id (path, required) | 200 WorkspaceResponse |
| `GET /api/v1/workspaces/{workspace_id}/members` | List Workspace Members | workspace_id (path, required) | 200 WorkspaceMemberListResponse |
| `POST /api/v1/workspaces/{workspace_id}/members` | Add Workspace Member | workspace_id (path, required); Body: WorkspaceMemberAddRequest | 201 WorkspaceMemberResponse |
| `GET /api/v1/workspaces/{workspace_id}/tenders` | List Workspace Tenders | workspace_id (path, required), page (query), page_size (query) | 200 TenderPackListResponse |
| `POST /api/v1/workspaces/{workspace_id}/tenders` | Create Workspace Tender | workspace_id (path, required); Body: TenderPackCreateRequest | 201 TenderPackResponse |
