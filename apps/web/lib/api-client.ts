import type {
  AIBudgetResponse,
  AIBudgetUpdateRequest,
  AIExecutionTraceListResponse,
  AIProviderId,
  AIRoutingResponse,
  AIRoutingUpdateRequest,
  AIUsageSummaryResponse,
  AuditEventListResponse,
  ProviderCredentialUpdateRequest,
  ProviderHealthDetailResponse,
  ProviderListResponse,
  ProviderModelsResponse,
  ProviderSummaryResponse,
  ProviderTestResult,
  AuthLoginRequest,
  AuthLogoutResponse,
  AuthRegisterRequest,
  AuthSessionResponse,
  BatchDocumentUploadResponse,
  BenchmarkListResponse,
  BenchmarkMetricResponse,
  BenchmarkRunRequest,
  ClarificationListResponse,
  ClarificationResolutionRequest,
  ComplianceReportResponse,
  CounterfactualScenarioRequest,
  CredentialDeleteResponse,
  DashboardSummaryResponse,
  DocumentDeleteResponse,
  DocumentListResponse,
  DocumentSpreadsheetResponse,
  DocumentUploadResponse,
  EngineeringCounterfactualResponse,
  EngineeringReportResponse,
  ErrorResponse,
  EvidenceListResponse,
  ExportArtifactDeleteResponse,
  ExportArtifactListResponse,
  ExportSchemaManifestResponse,
  FragmentListResponse,
  GraphNeighborhoodResponse,
  GraphSummaryResponse,
  HealthResponse,
  HumanReviewCreateRequest,
  HumanReviewListResponse,
  HumanReviewResponse,
  HyperCoreCacheInvalidateRequest,
  HyperCoreCacheInvalidateResponse,
  HyperCoreIncrementalRunRequest,
  HyperCoreIncrementalRunResponse,
  MarketIntelligenceReport,
  HyperCoreMetricsResponse,
  HyperCoreSearchResponse,
  ManufacturerProfileRequest,
  ManufacturerProfileResponse,
  OllamaTestRequest,
  OllamaTestResponse,
  PreBidClarificationResponse,
  PrivacyCleanupRequest,
  PrivacyCleanupResponse,
  PrivacyDisclosureResponse,
  ProcessingEventListResponse,
  ProcessingJobListResponse,
  ProcessingJobResponse,
  PumpDetailResponse,
  PumpEntityListResponse,
  ReadinessResponse,
  RelationshipListResponse,
  RequirementListResponse,
  ResidualMaskListResponse,
  RuntimeSettingsResponse,
  RuntimeSettingsUpdateRequest,
  StartAnalysisRequest,
  SystemInfoResponse,
  TenderDeleteResponse,
  TenderJsonExportResponse,
  TenderOverviewResponse,
  TenderPackCreateRequest,
  TenderPackListResponse,
  TenderPackResponse,
  TenderTimelineResponse,
  ValidationFindingListResponse,
  WorkspaceCreateRequest,
  WorkspaceListResponse,
  WorkspaceMemberAddRequest,
  WorkspaceMemberListResponse,
  WorkspaceMemberResponse,
  WorkspaceResponse,
  ZeroLossReportResponse,
} from "@axiom/contracts";

export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL?.replace(/\/+$/, "") || "http://127.0.0.1:8000";

// Strictly in-memory CSRF token tied to the server-issued HttpOnly session cookie (never persisted to localStorage)
let inMemoryCsrfToken: string | null = null;

export function setInMemoryCsrfToken(token: string | null | undefined): void {
  inMemoryCsrfToken = token ? String(token) : null;
}

export function getInMemoryCsrfToken(): string | null {
  return inMemoryCsrfToken;
}

export class AxiomApiError extends Error {
  public readonly status: number;
  public readonly errorCode: string;
  public readonly requestId: string | null;

  constructor(
    message: string,
    status: number,
    errorCode = "api_error",
    requestId: string | null = null
  ) {
    super(message);
    this.name = "AxiomApiError";
    this.status = status;
    this.errorCode = errorCode;
    this.requestId = requestId;
  }
}

const MUTATING_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);

export async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const method = (init?.method ?? "GET").toUpperCase();
  const csrfHeaders: Record<string, string> =
    MUTATING_METHODS.has(method) && inMemoryCsrfToken
      ? { "X-CSRF-Token": inMemoryCsrfToken }
      : {};

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    credentials: "include",
    headers: {
      ...(init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...csrfHeaders,
      ...(init?.headers ?? {}),
    },
    cache: "no-store",
  });

  if (!response.ok) {
    const requestId = response.headers.get("X-Request-ID");
    let message = `Request failed with status ${response.status}`;
    let errorCode = "http_error";
    try {
      const errBody = (await response.json()) as Partial<ErrorResponse>;
      if (errBody.message) message = errBody.message;
      if (errBody.error_code) errorCode = errBody.error_code;
    } catch {
      // keep default HTTP status message when error payload is non-JSON
    }
    throw new AxiomApiError(message, response.status, errorCode, requestId);
  }

  return (await response.json()) as T;
}

export const axiomApi = {
  getHealth: () => requestJson<HealthResponse>("/health"),
  getReadiness: () => requestJson<ReadinessResponse>("/ready"),
  getSystemInfo: () => requestJson<SystemInfoResponse>("/api/v1/system/info"),
  listWorkspaces: () => requestJson<WorkspaceListResponse>("/api/v1/workspaces"),
  createWorkspace: (payload: WorkspaceCreateRequest) =>
    requestJson<WorkspaceResponse>("/api/v1/workspaces", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listTenders: (workspaceId?: string, search?: string) => {
    const params = new URLSearchParams();
    if (workspaceId) params.set("workspace_id", workspaceId);
    if (search) params.set("search", search);
    const qs = params.toString();
    return requestJson<TenderPackListResponse>(`/api/v1/tenders${qs ? `?${qs}` : ""}`);
  },
  getDashboardSummary: (workspaceId?: string) => {
    const qs = workspaceId ? `?workspace_id=${encodeURIComponent(workspaceId)}` : "";
    return requestJson<DashboardSummaryResponse>(`/api/v1/dashboard${qs}`);
  },
  getTender: (tenderId: string) =>
    requestJson<TenderPackResponse>(`/api/v1/tenders/${encodeURIComponent(tenderId)}`),
  getTenderOverview: (tenderId: string) =>
    requestJson<TenderOverviewResponse>(`/api/v1/tenders/${encodeURIComponent(tenderId)}/overview`),
  createTender: (payload: TenderPackCreateRequest) =>
    requestJson<TenderPackResponse>("/api/v1/tenders", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listDocuments: (tenderId: string) =>
    requestJson<DocumentListResponse>(`/api/v1/tenders/${encodeURIComponent(tenderId)}/documents`),
  uploadDocument: (tenderId: string, file: File, documentRole = "unknown") => {
    const formData = new FormData();
    formData.append("file", file);
    formData.append("document_role", documentRole);
    return requestJson<DocumentUploadResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/documents`,
      {
        method: "POST",
        body: formData,
      }
    );
  },
  uploadDocumentsBatchWithProgress: (
    tenderId: string,
    files: File[],
    documentRole = "unknown",
    options?: {
      onProgress?: (loaded: number, total: number) => void;
      signal?: AbortSignal;
    }
  ): Promise<BatchDocumentUploadResponse> => {
    return new Promise((resolve, reject) => {
      const formData = new FormData();
      for (const file of files) {
        formData.append("files", file);
      }
      formData.append("document_role", documentRole);

      const xhr = new XMLHttpRequest();
      xhr.withCredentials = true;
      xhr.open(
        "POST",
        `${API_BASE_URL}/api/v1/tenders/${encodeURIComponent(tenderId)}/documents/batch`,
        true
      );
      if (inMemoryCsrfToken) {
        xhr.setRequestHeader("X-CSRF-Token", inMemoryCsrfToken);
      }

      const abortHandler = () => xhr.abort();
      if (options?.signal) {
        if (options.signal.aborted) {
          reject(new AxiomApiError("Upload cancelled by user.", 499, "upload_cancelled"));
          return;
        }
        options.signal.addEventListener("abort", abortHandler, { once: true });
      }

      xhr.upload.onprogress = (ev) => {
        if (ev.lengthComputable && options?.onProgress) {
          options.onProgress(ev.loaded, ev.total);
        }
      };

      xhr.onload = () => {
        if (options?.signal) options.signal.removeEventListener("abort", abortHandler);
        const requestId = xhr.getResponseHeader("X-Request-ID");
        if (xhr.status >= 200 && xhr.status < 300) {
          try {
            resolve(JSON.parse(xhr.responseText) as BatchDocumentUploadResponse);
          } catch {
            reject(new AxiomApiError("Invalid JSON response from server.", xhr.status, "parse_error", requestId));
          }
          return;
        }
        let message = `Upload failed with status ${xhr.status}`;
        let errorCode = "upload_error";
        try {
          const parsed = JSON.parse(xhr.responseText) as Partial<ErrorResponse>;
          if (parsed.message) message = parsed.message;
          if (parsed.error_code) errorCode = parsed.error_code;
        } catch {
          // retain fallback
        }
        reject(new AxiomApiError(message, xhr.status, errorCode, requestId));
      };

      xhr.onerror = () => {
        if (options?.signal) options.signal.removeEventListener("abort", abortHandler);
        reject(new AxiomApiError("Network error during upload.", 0, "network_error"));
      };

      xhr.onabort = () => {
        if (options?.signal) options.signal.removeEventListener("abort", abortHandler);
        reject(new AxiomApiError("Upload cancelled by user.", 499, "upload_cancelled"));
      };

      xhr.send(formData);
    });
  },
  deleteDocument: (tenderId: string, documentId: string) =>
    requestJson<DocumentDeleteResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/documents/${encodeURIComponent(documentId)}`,
      { method: "DELETE" }
    ),
  getDocumentContentUrl: (tenderId: string, documentId: string) =>
    `${API_BASE_URL}/api/v1/tenders/${encodeURIComponent(tenderId)}/documents/${encodeURIComponent(documentId)}/content`,
  getDocumentSpreadsheet: (tenderId: string, documentId: string) =>
    requestJson<DocumentSpreadsheetResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/documents/${encodeURIComponent(documentId)}/spreadsheet`
    ),
  uploadDocumentsBatch: (tenderId: string, files: File[], documentRole = "unknown") => {
    const formData = new FormData();
    for (const file of files) {
      formData.append("files", file);
    }
    formData.append("document_role", documentRole);
    return requestJson<BatchDocumentUploadResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/documents/batch`,
      {
        method: "POST",
        body: formData,
      }
    );
  },
  listDocumentFragments: (tenderId: string, documentId: string, page = 1, pageSize = 50) =>
    requestJson<FragmentListResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/documents/${encodeURIComponent(documentId)}/fragments?page=${page}&page_size=${pageSize}`
    ),
  listPumps: (tenderId: string, search?: string, lifecycleClass?: string) => {
    const params = new URLSearchParams({ page_size: "100" });
    if (search) params.set("search", search);
    if (lifecycleClass) params.set("lifecycle_class", lifecycleClass);
    return requestJson<PumpEntityListResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/pumps?${params.toString()}`
    );
  },
  getPumpDetail: (tenderId: string, pumpId: string) =>
    requestJson<PumpDetailResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/pumps/${encodeURIComponent(pumpId)}`
    ),
  listEvidence: (tenderId: string, params?: { requirementId?: string; documentId?: string; fragmentId?: string }) => {
    const sp = new URLSearchParams({ page_size: "200" });
    if (params?.requirementId) sp.set("requirement_id", params.requirementId);
    if (params?.documentId) sp.set("document_id", params.documentId);
    if (params?.fragmentId) sp.set("fragment_id", params.fragmentId);
    return requestJson<EvidenceListResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/evidence?${sp.toString()}`
    );
  },
  listHumanReviews: (tenderId: string, targetType?: string) => {
    const sp = new URLSearchParams({ page_size: "100" });
    if (targetType) sp.set("target_type", targetType);
    return requestJson<HumanReviewListResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/reviews?${sp.toString()}`
    );
  },
  submitHumanReview: (tenderId: string, payload: HumanReviewCreateRequest) =>
    requestJson<HumanReviewResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/reviews`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),
  listRequirements: (tenderId: string) =>
    requestJson<RequirementListResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/requirements?page_size=200`
    ),
  listCommercialConditions: (tenderId: string) =>
    requestJson<RequirementListResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/commercial-conditions?page_size=200`
    ),
  listFindings: (tenderId: string) =>
    requestJson<ValidationFindingListResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/findings?page_size=100`
    ),
  listRelationships: (tenderId: string, page = 1, pageSize = 50) =>
    requestJson<RelationshipListResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/relationships?page=${page}&page_size=${pageSize}`
    ),
  getGraphNeighborhood: (tenderId: string, nodeId: string, depth = 1) =>
    requestJson<GraphNeighborhoodResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/graph/neighborhood?node_id=${encodeURIComponent(nodeId)}&depth=${depth}`
    ),
  getGraphSummary: (tenderId: string, nodeType?: string, search?: string, limit = 40) => {
    const sp = new URLSearchParams({ limit: String(limit) });
    if (nodeType) sp.set("node_type", nodeType);
    if (search) sp.set("search", search);
    return requestJson<GraphSummaryResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/graph/summary?${sp.toString()}`
    );
  },
  getTimeline: (tenderId: string, checkpointIndex?: number) => {
    const params = new URLSearchParams();
    if (checkpointIndex !== undefined) params.set("checkpoint_index", String(checkpointIndex));
    const qs = params.toString();
    return requestJson<TenderTimelineResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/timeline${qs ? `?${qs}` : ""}`
    );
  },
  getZeroLossReport: (tenderId: string) =>
    requestJson<ZeroLossReportResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/zero-loss/report`
    ),
  listZeroLossResiduals: (tenderId: string, onlyUncovered = false, page = 1, pageSize = 25) =>
    requestJson<ResidualMaskListResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/zero-loss/residuals?only_uncovered=${onlyUncovered ? "true" : "false"}&page=${page}&page_size=${pageSize}`
    ),
  getEngineeringReport: (tenderId: string) =>
    requestJson<EngineeringReportResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/engineering/report`
    ),
  runCounterfactual: (tenderId: string, payload: CounterfactualScenarioRequest) =>
    requestJson<EngineeringCounterfactualResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/engineering/counterfactual`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),
  getComplianceReport: (tenderId: string) =>
    requestJson<ComplianceReportResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/compliance/report`
    ),
  getManufacturerProfile: (tenderId: string) =>
    requestJson<ManufacturerProfileResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/compliance/profile`
    ),
  upsertManufacturerProfile: (tenderId: string, payload: ManufacturerProfileRequest) =>
    requestJson<ManufacturerProfileResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/compliance/profile`,
      {
        method: "PUT",
        body: JSON.stringify(payload),
      }
    ),
  listPreBidClarifications: (tenderId: string, statusFilter?: "open" | "resolved") => {
    const qs = statusFilter ? `?status_filter=${encodeURIComponent(statusFilter)}` : "";
    return requestJson<ClarificationListResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/clarifications${qs}`
    );
  },
  resolvePreBidClarification: (
    tenderId: string,
    clarificationId: string,
    payload: ClarificationResolutionRequest
  ) =>
    requestJson<PreBidClarificationResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/clarifications/${encodeURIComponent(clarificationId)}/resolve`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),
  getHyperCoreMetrics: (tenderId: string) =>
    requestJson<HyperCoreMetricsResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/hypercore/metrics`
    ),
  searchHyperCoreIndex: (tenderId: string, query: string, limit = 15) =>
    requestJson<HyperCoreSearchResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/hypercore/search?q=${encodeURIComponent(query)}&limit=${limit}`
    ),
  runHyperCoreIncremental: (tenderId: string, payload: HyperCoreIncrementalRunRequest) =>
    requestJson<HyperCoreIncrementalRunResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/hypercore/incremental-run`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),
  invalidateHyperCoreCache: (tenderId: string, payload: HyperCoreCacheInvalidateRequest) =>
    requestJson<HyperCoreCacheInvalidateResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/hypercore/cache/invalidate`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),
  startAnalysis: (tenderId: string, payload: StartAnalysisRequest) =>
    requestJson<ProcessingJobResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/jobs`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),
  listProcessingJobs: (tenderId: string) =>
    requestJson<ProcessingJobListResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/jobs?page=1&page_size=25`
    ),
  getProcessingJob: (tenderId: string, jobId: string) =>
    requestJson<ProcessingJobResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/jobs/${encodeURIComponent(jobId)}`
    ),
  cancelProcessingJob: (tenderId: string, jobId: string, reason?: string) =>
    requestJson<ProcessingJobResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/jobs/${encodeURIComponent(jobId)}/cancel`,
      {
        method: "POST",
        body: JSON.stringify({ reason }),
      }
    ),
  retryProcessingJob: (tenderId: string, jobId: string, externalDataAuthorized = false) =>
    requestJson<ProcessingJobResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/jobs/${encodeURIComponent(jobId)}/retry?external_data_authorized=${externalDataAuthorized ? "true" : "false"}`,
      { method: "POST" }
    ),
  listJobEvents: (tenderId: string, jobId: string) =>
    requestJson<ProcessingEventListResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/jobs/${encodeURIComponent(jobId)}/events?page=1&page_size=200`
    ),
  getJobEventsStreamUrl: (tenderId: string, jobId: string) =>
    `${API_BASE_URL}/api/v1/tenders/${encodeURIComponent(tenderId)}/jobs/${encodeURIComponent(jobId)}/events/stream`,
  exportTenderJsonData: (tenderId: string) =>
    requestJson<TenderJsonExportResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/exports/json`
    ),
  getExcelExportUrl: (tenderId: string) =>
    `${API_BASE_URL}/api/v1/tenders/${encodeURIComponent(tenderId)}/exports/excel`,
  getPdfExportUrl: (tenderId: string) =>
    `${API_BASE_URL}/api/v1/tenders/${encodeURIComponent(tenderId)}/exports/pdf`,
  getHtmlReportExportUrl: (tenderId: string) =>
    `${API_BASE_URL}/api/v1/tenders/${encodeURIComponent(tenderId)}/exports/report`,
  getJsonExportUrl: (tenderId: string) =>
    `${API_BASE_URL}/api/v1/tenders/${encodeURIComponent(tenderId)}/exports/json`,
  getJsonDownloadUrl: (tenderId: string) =>
    `${API_BASE_URL}/api/v1/tenders/${encodeURIComponent(tenderId)}/exports/json/download`,
  getExportSchemaManifest: () =>
    requestJson<ExportSchemaManifestResponse>("/api/v1/exports/schema"),
  getMarketIntelligence: (workspaceId?: string) => {
    const qs = workspaceId ? `?workspace_id=${encodeURIComponent(workspaceId)}` : "";
    return requestJson<MarketIntelligenceReport>(`/api/v1/market-intelligence${qs}`);
  },
  getClarificationsExportUrl: (tenderId: string, format: "csv" | "txt" | "json", ids?: string[]) => {
    const sp = new URLSearchParams({ format });
    if (ids && ids.length > 0) sp.set("ids", ids.join(","));
    return `${API_BASE_URL}/api/v1/tenders/${encodeURIComponent(tenderId)}/clarifications/export?${sp.toString()}`;
  },
  getRuntimeSettings: () => requestJson<RuntimeSettingsResponse>("/api/v1/settings"),
  updateRuntimeSettings: (payload: RuntimeSettingsUpdateRequest) =>
    requestJson<RuntimeSettingsResponse>("/api/v1/settings", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  testOllamaConnection: (payload?: OllamaTestRequest) =>
    requestJson<OllamaTestResponse>("/api/v1/settings/test-ollama", {
      method: "POST",
      body: JSON.stringify(payload ?? {}),
    }),
  listBenchmarks: (workspaceId?: string) => {
    const qs = workspaceId ? `?workspace_id=${encodeURIComponent(workspaceId)}` : "";
    return requestJson<BenchmarkListResponse>(`/api/v1/benchmarks${qs}`);
  },
  runSyntheticBenchmarks: (payload: BenchmarkRunRequest) =>
    requestJson<BenchmarkMetricResponse[]>("/api/v1/benchmarks/run", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getAuthSession: async () => {
    const res = await requestJson<AuthSessionResponse>("/api/v1/auth/session");
    setInMemoryCsrfToken(res.csrf_token);
    return res;
  },
  getCurrentUser: async () => {
    const res = await requestJson<AuthSessionResponse>("/api/v1/auth/me");
    setInMemoryCsrfToken(res.csrf_token);
    return res;
  },
  registerUser: async (payload: AuthRegisterRequest) => {
    const res = await requestJson<AuthSessionResponse>("/api/v1/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    setInMemoryCsrfToken(res.csrf_token);
    return res;
  },
  loginUser: async (payload: AuthLoginRequest) => {
    const res = await requestJson<AuthSessionResponse>("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    setInMemoryCsrfToken(res.csrf_token);
    return res;
  },
  logoutUser: async () => {
    const res = await requestJson<AuthLogoutResponse>("/api/v1/auth/logout", {
      method: "POST",
    });
    setInMemoryCsrfToken(null);
    return res;
  },
  deleteTender: (tenderId: string) =>
    requestJson<TenderDeleteResponse>(`/api/v1/tenders/${encodeURIComponent(tenderId)}`, {
      method: "DELETE",
    }),
  listExportArtifacts: (tenderId: string) =>
    requestJson<ExportArtifactListResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/exports`
    ),
  getExportArtifactDownloadUrl: (tenderId: string, exportId: string) =>
    `${API_BASE_URL}/api/v1/tenders/${encodeURIComponent(tenderId)}/exports/${encodeURIComponent(exportId)}/download`,
  deleteExportArtifact: (tenderId: string, exportId: string) =>
    requestJson<ExportArtifactDeleteResponse>(
      `/api/v1/tenders/${encodeURIComponent(tenderId)}/exports/${encodeURIComponent(exportId)}`,
      { method: "DELETE" }
    ),
  deleteProviderCredential: (provider: "openai" | "gemini") =>
    requestJson<CredentialDeleteResponse>(
      `/api/v1/settings/credentials/${encodeURIComponent(provider)}`,
      { method: "DELETE" }
    ),
  getPrivacyDisclosure: () =>
    requestJson<PrivacyDisclosureResponse>("/api/v1/privacy/disclosure"),
  runPrivacyCleanup: (payload: PrivacyCleanupRequest) =>
    requestJson<PrivacyCleanupResponse>("/api/v1/privacy/cleanup", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listAuditEvents: (params?: { workspaceId?: string; eventType?: string; outcome?: string; page?: number }) => {
    const sp = new URLSearchParams();
    if (params?.workspaceId) sp.set("workspace_id", params.workspaceId);
    if (params?.eventType) sp.set("event_type", params.eventType);
    if (params?.outcome) sp.set("outcome", params.outcome);
    if (params?.page) sp.set("page", String(params.page));
    const qs = sp.toString();
    return requestJson<AuditEventListResponse>(`/api/v1/audit-events${qs ? `?${qs}` : ""}`);
  },
  listWorkspaceMembers: (workspaceId: string) =>
    requestJson<WorkspaceMemberListResponse>(
      `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/members`
    ),
  addWorkspaceMember: (workspaceId: string, payload: WorkspaceMemberAddRequest) =>
    requestJson<WorkspaceMemberResponse>(
      `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/members`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),
  listAIProviders: (workspaceId?: string) => {
    const qs = workspaceId ? `?workspace_id=${encodeURIComponent(workspaceId)}` : "";
    return requestJson<ProviderListResponse>(`/api/v1/providers${qs}`);
  },
  discoverProviderModels: (
    providerId: AIProviderId,
    params?: {
      workspaceId?: string;
      freeOnly?: boolean;
      paidOnly?: boolean;
      supportsVision?: boolean;
      supportsJsonSchema?: boolean;
      minContextWindow?: number;
      trulyLocalOnly?: boolean;
      search?: string;
      refresh?: boolean;
    }
  ) => {
    const sp = new URLSearchParams();
    if (params?.workspaceId) sp.set("workspace_id", params.workspaceId);
    if (params?.freeOnly) sp.set("free_only", "true");
    if (params?.paidOnly) sp.set("paid_only", "true");
    if (params?.supportsVision !== undefined) sp.set("supports_vision", String(params.supportsVision));
    if (params?.supportsJsonSchema !== undefined) sp.set("supports_json_schema", String(params.supportsJsonSchema));
    if (params?.minContextWindow) sp.set("min_context_window", String(params.minContextWindow));
    if (params?.trulyLocalOnly) sp.set("truly_local_only", "true");
    if (params?.search) sp.set("search", params.search);
    if (params?.refresh) sp.set("refresh", "true");
    const qs = sp.toString();
    return requestJson<ProviderModelsResponse>(
      `/api/v1/providers/${encodeURIComponent(providerId)}/models${qs ? `?${qs}` : ""}`
    );
  },
  updateProviderCredentials: (providerId: AIProviderId, payload: ProviderCredentialUpdateRequest) =>
    requestJson<ProviderSummaryResponse>(
      `/api/v1/providers/${encodeURIComponent(providerId)}/credentials`,
      { method: "POST", body: JSON.stringify(payload) }
    ),
  deleteGatewayCredential: (providerId: AIProviderId, workspaceId?: string) => {
    const qs = workspaceId ? `?workspace_id=${encodeURIComponent(workspaceId)}` : "";
    return requestJson<ProviderSummaryResponse>(
      `/api/v1/providers/${encodeURIComponent(providerId)}/credentials${qs}`,
      { method: "DELETE" }
    );
  },
  testGatewayProvider: (providerId: AIProviderId, workspaceId?: string) => {
    const qs = workspaceId ? `?workspace_id=${encodeURIComponent(workspaceId)}` : "";
    return requestJson<ProviderTestResult>(
      `/api/v1/providers/${encodeURIComponent(providerId)}/test${qs}`,
      { method: "POST" }
    );
  },
  getProviderHealth: (providerId: AIProviderId, workspaceId?: string) => {
    const qs = workspaceId ? `?workspace_id=${encodeURIComponent(workspaceId)}` : "";
    return requestJson<ProviderHealthDetailResponse>(
      `/api/v1/providers/${encodeURIComponent(providerId)}/health${qs}`
    );
  },
  getAIRouting: (workspaceId?: string) => {
    const qs = workspaceId ? `?workspace_id=${encodeURIComponent(workspaceId)}` : "";
    return requestJson<AIRoutingResponse>(`/api/v1/ai/routing${qs}`);
  },
  updateAIRouting: (payload: AIRoutingUpdateRequest) =>
    requestJson<AIRoutingResponse>("/api/v1/ai/routing", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  getAIUsage: (params?: { workspaceId?: string; tenderPackId?: string }) => {
    const sp = new URLSearchParams();
    if (params?.workspaceId) sp.set("workspace_id", params.workspaceId);
    if (params?.tenderPackId) sp.set("tender_pack_id", params.tenderPackId);
    const qs = sp.toString();
    return requestJson<AIUsageSummaryResponse>(`/api/v1/ai/usage${qs ? `?${qs}` : ""}`);
  },
  getAIBudget: (workspaceId?: string) => {
    const qs = workspaceId ? `?workspace_id=${encodeURIComponent(workspaceId)}` : "";
    return requestJson<AIBudgetResponse>(`/api/v1/ai/budget${qs}`);
  },
  updateAIBudget: (payload: AIBudgetUpdateRequest) =>
    requestJson<AIBudgetResponse>("/api/v1/ai/budget", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  listAIExecutionTraces: (params?: {
    workspaceId?: string;
    tenderPackId?: string;
    providerId?: string;
    status?: string;
    page?: number;
    pageSize?: number;
  }) => {
    const sp = new URLSearchParams();
    if (params?.workspaceId) sp.set("workspace_id", params.workspaceId);
    if (params?.tenderPackId) sp.set("tender_pack_id", params.tenderPackId);
    if (params?.providerId) sp.set("provider_id", params.providerId);
    if (params?.status) sp.set("status", params.status);
    if (params?.page) sp.set("page", String(params.page));
    if (params?.pageSize) sp.set("page_size", String(params.pageSize));
    const qs = sp.toString();
    return requestJson<AIExecutionTraceListResponse>(
      `/api/v1/ai/execution-traces${qs ? `?${qs}` : ""}`
    );
  },
};
