"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type {
  AIBudgetUpdateRequest,
  AIProviderId,
  AIRoutingUpdateRequest,
  AuthLoginRequest,
  AuthRegisterRequest,
  AuthSessionResponse,
  BenchmarkRunRequest,
  ClarificationResolutionRequest,
  CounterfactualScenarioRequest,
  HumanReviewCreateRequest,
  HyperCoreCacheInvalidateRequest,
  HyperCoreIncrementalRunRequest,
  ManufacturerProfileRequest,
  PrivacyCleanupRequest,
  ProviderCredentialUpdateRequest,
  RuntimeSettingsUpdateRequest,
  StartAnalysisRequest,
  TenderPackCreateRequest,
  WorkspaceCreateRequest,
} from "@axiom/contracts";
import { axiomApi } from "@/lib/api-client";

export const queryKeys = {
  authSession: ["auth", "session"] as const,
  privacyDisclosure: ["privacy", "disclosure"] as const,
  auditEvents: (workspaceId?: string) => ["audit-events", workspaceId ?? "all"] as const,
  exportArtifacts: (tenderId: string) => ["export-artifacts", tenderId] as const,
  exportSchemaManifest: ["exports", "schema-manifest"] as const,
  marketIntelligence: (workspaceId?: string) => ["market-intelligence", workspaceId ?? "all"] as const,
  health: ["system", "health"] as const,
  readiness: ["system", "readiness"] as const,
  systemInfo: ["system", "info"] as const,
  dashboard: (workspaceId?: string) => ["dashboard", workspaceId ?? "all"] as const,
  settings: ["runtime-settings"] as const,
  benchmarks: (workspaceId?: string) => ["benchmarks", workspaceId ?? "all"] as const,
  workspaces: ["workspaces"] as const,
  tenders: (workspaceId?: string, search?: string) =>
    ["tenders", workspaceId ?? "all", search ?? ""] as const,
  tender: (tenderId: string) => ["tender", tenderId] as const,
  tenderOverview: (tenderId: string) => ["tender-overview", tenderId] as const,
  documents: (tenderId: string) => ["tender-documents", tenderId] as const,
  spreadsheet: (tenderId: string, documentId: string) =>
    ["document-spreadsheet", tenderId, documentId] as const,
  fragments: (tenderId: string, documentId: string) =>
    ["document-fragments", tenderId, documentId] as const,
  jobs: (tenderId: string) => ["tender-jobs", tenderId] as const,
  job: (tenderId: string, jobId: string) => ["tender-job", tenderId, jobId] as const,
  jobEvents: (tenderId: string, jobId: string) => ["tender-job-events", tenderId, jobId] as const,
  pumps: (tenderId: string) => ["tender-pumps", tenderId] as const,
  pumpDetail: (tenderId: string, pumpId: string) => ["tender-pump-detail", tenderId, pumpId] as const,
  requirements: (tenderId: string) => ["tender-requirements", tenderId] as const,
  commercial: (tenderId: string) => ["tender-commercial", tenderId] as const,
  evidence: (tenderId: string, reqId?: string) => ["tender-evidence", tenderId, reqId ?? "all"] as const,
  findings: (tenderId: string) => ["tender-findings", tenderId] as const,
  reviews: (tenderId: string) => ["tender-reviews", tenderId] as const,
  relationships: (tenderId: string) => ["tender-relationships", tenderId] as const,
  graphSummary: (tenderId: string, nodeType?: string, search?: string) =>
    ["tender-graph-summary", tenderId, nodeType ?? "all", search ?? ""] as const,
  timeline: (tenderId: string, checkpointIndex?: number) =>
    ["tender-timeline", tenderId, checkpointIndex ?? "latest"] as const,
  zeroLossReport: (tenderId: string) => ["tender-zero-loss-report", tenderId] as const,
  zeroLossResiduals: (tenderId: string, onlyUncovered: boolean) =>
    ["tender-zero-loss-residuals", tenderId, onlyUncovered] as const,
  engineeringReport: (tenderId: string) => ["tender-engineering-report", tenderId] as const,
  complianceReport: (tenderId: string) => ["tender-compliance-report", tenderId] as const,
  manufacturerProfile: (tenderId: string) => ["tender-manufacturer-profile", tenderId] as const,
  clarifications: (tenderId: string) => ["tender-clarifications", tenderId] as const,
  hypercoreMetrics: (tenderId: string) => ["tender-hypercore-metrics", tenderId] as const,
  hypercoreSearch: (tenderId: string, q: string) => ["tender-hypercore-search", tenderId, q] as const,
  aiProviders: (workspaceId?: string) => ["ai-providers", workspaceId ?? "default"] as const,
  aiProviderModels: (providerId: AIProviderId, workspaceId?: string, key?: string) =>
    ["ai-provider-models", providerId, workspaceId ?? "default", key ?? "base"] as const,
  aiProviderHealth: (providerId: AIProviderId, workspaceId?: string) =>
    ["ai-provider-health", providerId, workspaceId ?? "default"] as const,
  aiRouting: (workspaceId?: string) => ["ai-routing", workspaceId ?? "default"] as const,
  aiUsage: (workspaceId?: string, tenderId?: string) =>
    ["ai-usage", workspaceId ?? "default", tenderId ?? "all"] as const,
  aiBudget: (workspaceId?: string) => ["ai-budget", workspaceId ?? "default"] as const,
  aiTraces: (workspaceId?: string, tenderId?: string, page?: number) =>
    ["ai-traces", workspaceId ?? "default", tenderId ?? "all", page ?? 1] as const,
};

export function useHealthQuery() {
  return useQuery({
    queryKey: queryKeys.health,
    queryFn: axiomApi.getHealth,
    refetchInterval: 30_000,
  });
}

export function useReadinessQuery() {
  return useQuery({
    queryKey: queryKeys.readiness,
    queryFn: axiomApi.getReadiness,
    refetchInterval: 30_000,
  });
}

export function useSystemInfoQuery() {
  return useQuery({
    queryKey: queryKeys.systemInfo,
    queryFn: axiomApi.getSystemInfo,
  });
}

export function useWorkspacesQuery() {
  return useQuery({
    queryKey: queryKeys.workspaces,
    queryFn: axiomApi.listWorkspaces,
  });
}

export function useCreateWorkspaceMutation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (payload: WorkspaceCreateRequest) => axiomApi.createWorkspace(payload),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: queryKeys.workspaces }),
        client.invalidateQueries({ queryKey: queryKeys.systemInfo }),
      ]);
    },
  });
}

export function useTendersQuery(workspaceId?: string, search?: string) {
  return useQuery({
    queryKey: queryKeys.tenders(workspaceId, search),
    queryFn: () => axiomApi.listTenders(workspaceId, search),
  });
}

export function useDashboardSummaryQuery(workspaceId?: string) {
  return useQuery({
    queryKey: queryKeys.dashboard(workspaceId),
    queryFn: () => axiomApi.getDashboardSummary(workspaceId),
    refetchInterval: 15_000,
  });
}

export function useTenderQuery(tenderId: string | null) {
  return useQuery({
    queryKey: queryKeys.tender(tenderId ?? ""),
    queryFn: () => axiomApi.getTender(tenderId ?? ""),
    enabled: Boolean(tenderId),
  });
}

export function useTenderOverviewQuery(tenderId: string | null) {
  return useQuery({
    queryKey: queryKeys.tenderOverview(tenderId ?? ""),
    queryFn: () => axiomApi.getTenderOverview(tenderId ?? ""),
    enabled: Boolean(tenderId),
  });
}

export function useCreateTenderMutation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (payload: TenderPackCreateRequest) => axiomApi.createTender(payload),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: ["tenders"] }),
        client.invalidateQueries({ queryKey: queryKeys.workspaces }),
      ]);
    },
  });
}

export function useDocumentsQuery(tenderId: string | null) {
  return useQuery({
    queryKey: queryKeys.documents(tenderId ?? ""),
    queryFn: () => axiomApi.listDocuments(tenderId ?? ""),
    enabled: Boolean(tenderId),
  });
}

export function useUploadDocumentsBatchMutation(tenderId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ files, role }: { files: File[]; role: string }) =>
      axiomApi.uploadDocumentsBatch(tenderId, files, role),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: queryKeys.documents(tenderId) }),
        client.invalidateQueries({ queryKey: ["tenders"] }),
      ]);
    },
  });
}

export function useDocumentFragmentsQuery(tenderId: string | null, documentId: string | null) {
  return useQuery({
    queryKey: queryKeys.fragments(tenderId ?? "", documentId ?? ""),
    queryFn: () => axiomApi.listDocumentFragments(tenderId ?? "", documentId ?? ""),
    enabled: Boolean(tenderId && documentId),
  });
}

export function usePumpsQuery(tenderId: string | null) {
  return useQuery({
    queryKey: queryKeys.pumps(tenderId ?? ""),
    queryFn: () => axiomApi.listPumps(tenderId ?? ""),
    enabled: Boolean(tenderId),
  });
}

export function useRequirementsQuery(tenderId: string | null) {
  return useQuery({
    queryKey: queryKeys.requirements(tenderId ?? ""),
    queryFn: () => axiomApi.listRequirements(tenderId ?? ""),
    enabled: Boolean(tenderId),
  });
}

export function useCommercialQuery(tenderId: string | null) {
  return useQuery({
    queryKey: queryKeys.commercial(tenderId ?? ""),
    queryFn: () => axiomApi.listCommercialConditions(tenderId ?? ""),
    enabled: Boolean(tenderId),
  });
}

export function useFindingsQuery(tenderId: string | null) {
  return useQuery({
    queryKey: queryKeys.findings(tenderId ?? ""),
    queryFn: () => axiomApi.listFindings(tenderId ?? ""),
    enabled: Boolean(tenderId),
  });
}

export function useRelationshipsQuery(tenderId: string | null) {
  return useQuery({
    queryKey: queryKeys.relationships(tenderId ?? ""),
    queryFn: () => axiomApi.listRelationships(tenderId ?? "", 1, 50),
    enabled: Boolean(tenderId),
  });
}

export function useTimelineQuery(tenderId: string | null, checkpointIndex?: number) {
  return useQuery({
    queryKey: queryKeys.timeline(tenderId ?? "", checkpointIndex),
    queryFn: () => axiomApi.getTimeline(tenderId ?? "", checkpointIndex),
    enabled: Boolean(tenderId),
  });
}

export function useZeroLossReportQuery(tenderId: string | null) {
  return useQuery({
    queryKey: queryKeys.zeroLossReport(tenderId ?? ""),
    queryFn: () => axiomApi.getZeroLossReport(tenderId ?? ""),
    enabled: Boolean(tenderId),
  });
}

export function useZeroLossResidualsQuery(tenderId: string | null, onlyUncovered = false) {
  return useQuery({
    queryKey: queryKeys.zeroLossResiduals(tenderId ?? "", onlyUncovered),
    queryFn: () => axiomApi.listZeroLossResiduals(tenderId ?? "", onlyUncovered, 1, 25),
    enabled: Boolean(tenderId),
  });
}

export function useEngineeringReportQuery(tenderId: string | null) {
  return useQuery({
    queryKey: queryKeys.engineeringReport(tenderId ?? ""),
    queryFn: () => axiomApi.getEngineeringReport(tenderId ?? ""),
    enabled: Boolean(tenderId),
  });
}

export function useCounterfactualMutation(tenderId: string) {
  return useMutation({
    mutationFn: (payload: CounterfactualScenarioRequest) => axiomApi.runCounterfactual(tenderId, payload),
  });
}

export function useComplianceReportQuery(tenderId: string | null) {
  return useQuery({
    queryKey: queryKeys.complianceReport(tenderId ?? ""),
    queryFn: () => axiomApi.getComplianceReport(tenderId ?? ""),
    enabled: Boolean(tenderId),
  });
}

export function useManufacturerProfileQuery(tenderId: string | null) {
  return useQuery({
    queryKey: queryKeys.manufacturerProfile(tenderId ?? ""),
    queryFn: () => axiomApi.getManufacturerProfile(tenderId ?? ""),
    enabled: Boolean(tenderId),
  });
}

export function useUpsertManufacturerProfileMutation(tenderId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (payload: ManufacturerProfileRequest) =>
      axiomApi.upsertManufacturerProfile(tenderId, payload),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: queryKeys.manufacturerProfile(tenderId) }),
        client.invalidateQueries({ queryKey: queryKeys.complianceReport(tenderId) }),
      ]);
    },
  });
}

export function useClarificationsQuery(tenderId: string | null) {
  return useQuery({
    queryKey: queryKeys.clarifications(tenderId ?? ""),
    queryFn: () => axiomApi.listPreBidClarifications(tenderId ?? ""),
    enabled: Boolean(tenderId),
  });
}

export function useResolveClarificationMutation(tenderId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({
      clarificationId,
      payload,
    }: {
      clarificationId: string;
      payload: ClarificationResolutionRequest;
    }) => axiomApi.resolvePreBidClarification(tenderId, clarificationId, payload),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: queryKeys.complianceReport(tenderId) }),
        client.invalidateQueries({ queryKey: queryKeys.clarifications(tenderId) }),
        client.invalidateQueries({ queryKey: queryKeys.findings(tenderId) }),
      ]);
    },
  });
}

export function useHyperCoreMetricsQuery(tenderId: string | null) {
  return useQuery({
    queryKey: queryKeys.hypercoreMetrics(tenderId ?? ""),
    queryFn: () => axiomApi.getHyperCoreMetrics(tenderId ?? ""),
    enabled: Boolean(tenderId),
  });
}

export function useHyperCoreSearchQuery(tenderId: string | null, query: string) {
  return useQuery({
    queryKey: queryKeys.hypercoreSearch(tenderId ?? "", query),
    queryFn: () => axiomApi.searchHyperCoreIndex(tenderId ?? "", query),
    enabled: Boolean(tenderId) && query.trim().length > 0,
  });
}

export function useRunHyperCoreIncrementalMutation(tenderId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (payload: HyperCoreIncrementalRunRequest) =>
      axiomApi.runHyperCoreIncremental(tenderId, payload),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: queryKeys.hypercoreMetrics(tenderId) }),
        client.invalidateQueries({ queryKey: queryKeys.pumps(tenderId) }),
        client.invalidateQueries({ queryKey: queryKeys.requirements(tenderId) }),
        client.invalidateQueries({ queryKey: queryKeys.complianceReport(tenderId) }),
        client.invalidateQueries({ queryKey: queryKeys.zeroLossReport(tenderId) }),
      ]);
    },
  });
}

export function useInvalidateHyperCoreCacheMutation(tenderId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (payload: HyperCoreCacheInvalidateRequest) =>
      axiomApi.invalidateHyperCoreCache(tenderId, payload),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: queryKeys.hypercoreMetrics(tenderId) });
    },
  });
}

export function useStartAnalysisMutation(tenderId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (payload: StartAnalysisRequest) => axiomApi.startAnalysis(tenderId, payload),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: queryKeys.documents(tenderId) }),
        client.invalidateQueries({ queryKey: queryKeys.tenderOverview(tenderId) }),
        client.invalidateQueries({ queryKey: ["tenders"] }),
        client.invalidateQueries({ queryKey: ["dashboard"] }),
        client.invalidateQueries({ queryKey: ["document-fragments"] }),
        client.invalidateQueries({ queryKey: queryKeys.jobs(tenderId) }),
        client.invalidateQueries({ queryKey: queryKeys.pumps(tenderId) }),
        client.invalidateQueries({ queryKey: queryKeys.requirements(tenderId) }),
        client.invalidateQueries({ queryKey: queryKeys.commercial(tenderId) }),
        client.invalidateQueries({ queryKey: queryKeys.findings(tenderId) }),
        client.invalidateQueries({ queryKey: queryKeys.relationships(tenderId) }),
        client.invalidateQueries({ queryKey: ["tender-graph-summary", tenderId] }),
        client.invalidateQueries({ queryKey: ["tender-timeline", tenderId] }),
        client.invalidateQueries({ queryKey: queryKeys.zeroLossReport(tenderId) }),
        client.invalidateQueries({ queryKey: ["tender-zero-loss-residuals", tenderId] }),
        client.invalidateQueries({ queryKey: queryKeys.engineeringReport(tenderId) }),
        client.invalidateQueries({ queryKey: queryKeys.complianceReport(tenderId) }),
        client.invalidateQueries({ queryKey: queryKeys.clarifications(tenderId) }),
        client.invalidateQueries({ queryKey: queryKeys.hypercoreMetrics(tenderId) }),
      ]);
    },
  });
}

export function useDeleteDocumentMutation(tenderId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (documentId: string) => axiomApi.deleteDocument(tenderId, documentId),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: queryKeys.documents(tenderId) }),
        client.invalidateQueries({ queryKey: queryKeys.tender(tenderId) }),
        client.invalidateQueries({ queryKey: queryKeys.tenderOverview(tenderId) }),
        client.invalidateQueries({ queryKey: ["tenders"] }),
      ]);
    },
  });
}

export function useDocumentSpreadsheetQuery(tenderId: string | null, documentId: string | null) {
  return useQuery({
    queryKey: queryKeys.spreadsheet(tenderId ?? "", documentId ?? ""),
    queryFn: () => axiomApi.getDocumentSpreadsheet(tenderId ?? "", documentId ?? ""),
    enabled: Boolean(tenderId && documentId),
  });
}

export function useProcessingJobsQuery(tenderId: string | null) {
  return useQuery({
    queryKey: queryKeys.jobs(tenderId ?? ""),
    queryFn: () => axiomApi.listProcessingJobs(tenderId ?? ""),
    enabled: Boolean(tenderId),
  });
}

export function useProcessingJobQuery(tenderId: string | null, jobId: string | null, refetchMs: number | false = false) {
  return useQuery({
    queryKey: queryKeys.job(tenderId ?? "", jobId ?? ""),
    queryFn: () => axiomApi.getProcessingJob(tenderId ?? "", jobId ?? ""),
    enabled: Boolean(tenderId && jobId),
    refetchInterval: refetchMs,
  });
}

export function useJobEventsQuery(tenderId: string | null, jobId: string | null, refetchMs: number | false = false) {
  return useQuery({
    queryKey: queryKeys.jobEvents(tenderId ?? "", jobId ?? ""),
    queryFn: () => axiomApi.listJobEvents(tenderId ?? "", jobId ?? ""),
    enabled: Boolean(tenderId && jobId),
    refetchInterval: refetchMs,
  });
}

export function useCancelJobMutation(tenderId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ jobId, reason }: { jobId: string; reason?: string }) =>
      axiomApi.cancelProcessingJob(tenderId, jobId, reason),
    onSuccess: async (_, vars) => {
      await Promise.all([
        client.invalidateQueries({ queryKey: queryKeys.jobs(tenderId) }),
        client.invalidateQueries({ queryKey: queryKeys.job(tenderId, vars.jobId) }),
        client.invalidateQueries({ queryKey: queryKeys.jobEvents(tenderId, vars.jobId) }),
        client.invalidateQueries({ queryKey: ["dashboard"] }),
      ]);
    },
  });
}

export function useRetryJobMutation(tenderId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ jobId, externalDataAuthorized = false }: { jobId: string; externalDataAuthorized?: boolean }) =>
      axiomApi.retryProcessingJob(tenderId, jobId, externalDataAuthorized),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: queryKeys.jobs(tenderId) }),
        client.invalidateQueries({ queryKey: ["dashboard"] }),
      ]);
    },
  });
}

export function usePumpDetailQuery(tenderId: string | null, pumpId: string | null) {
  return useQuery({
    queryKey: queryKeys.pumpDetail(tenderId ?? "", pumpId ?? ""),
    queryFn: () => axiomApi.getPumpDetail(tenderId ?? "", pumpId ?? ""),
    enabled: Boolean(tenderId && pumpId),
  });
}

export function useEvidenceQuery(tenderId: string | null, requirementId?: string) {
  return useQuery({
    queryKey: queryKeys.evidence(tenderId ?? "", requirementId),
    queryFn: () => axiomApi.listEvidence(tenderId ?? "", { requirementId }),
    enabled: Boolean(tenderId),
  });
}

export function useHumanReviewsQuery(tenderId: string | null) {
  return useQuery({
    queryKey: queryKeys.reviews(tenderId ?? ""),
    queryFn: () => axiomApi.listHumanReviews(tenderId ?? ""),
    enabled: Boolean(tenderId),
  });
}

export function useSubmitHumanReviewMutation(tenderId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (payload: HumanReviewCreateRequest) => axiomApi.submitHumanReview(tenderId, payload),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: queryKeys.reviews(tenderId) }),
        client.invalidateQueries({ queryKey: queryKeys.zeroLossReport(tenderId) }),
        client.invalidateQueries({ queryKey: ["tender-zero-loss-residuals", tenderId] }),
        client.invalidateQueries({ queryKey: queryKeys.tenderOverview(tenderId) }),
        client.invalidateQueries({ queryKey: ["document-fragments"] }),
      ]);
    },
  });
}

export function useGraphSummaryQuery(tenderId: string | null, nodeType?: string, search?: string) {
  return useQuery({
    queryKey: queryKeys.graphSummary(tenderId ?? "", nodeType, search),
    queryFn: () => axiomApi.getGraphSummary(tenderId ?? "", nodeType, search),
    enabled: Boolean(tenderId),
  });
}

export function useRuntimeSettingsQuery() {
  return useQuery({
    queryKey: queryKeys.settings,
    queryFn: axiomApi.getRuntimeSettings,
  });
}

export function useUpdateRuntimeSettingsMutation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (payload: RuntimeSettingsUpdateRequest) => axiomApi.updateRuntimeSettings(payload),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: queryKeys.settings }),
        client.invalidateQueries({ queryKey: queryKeys.systemInfo }),
      ]);
    },
  });
}

export function useBenchmarksQuery(workspaceId?: string) {
  return useQuery({
    queryKey: queryKeys.benchmarks(workspaceId),
    queryFn: () => axiomApi.listBenchmarks(workspaceId),
  });
}

export function useRunBenchmarksMutation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (payload: BenchmarkRunRequest) => axiomApi.runSyntheticBenchmarks(payload),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["benchmarks"] });
    },
  });
}

export function useAuthSessionQuery() {
  return useQuery({
    queryKey: queryKeys.authSession,
    queryFn: axiomApi.getAuthSession,
    staleTime: 30_000,
    retry: false,
  });
}

export function useLoginMutation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (payload: AuthLoginRequest) => axiomApi.loginUser(payload),
    onSuccess: async (session) => {
      client.setQueryData(queryKeys.authSession, session);
      await Promise.all([
        client.invalidateQueries({ queryKey: queryKeys.workspaces }),
        client.invalidateQueries({ queryKey: ["dashboard"] }),
        client.invalidateQueries({ queryKey: ["tenders"] }),
      ]);
    },
  });
}

export function useRegisterMutation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (payload: AuthRegisterRequest) => axiomApi.registerUser(payload),
    onSuccess: async (session) => {
      client.setQueryData(queryKeys.authSession, session);
      await Promise.all([
        client.invalidateQueries({ queryKey: queryKeys.workspaces }),
        client.invalidateQueries({ queryKey: ["dashboard"] }),
        client.invalidateQueries({ queryKey: ["tenders"] }),
      ]);
    },
  });
}

export function useLogoutMutation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: axiomApi.logoutUser,
    onSuccess: async () => {
      client.removeQueries({ predicate: (q) => q.queryKey[0] !== "auth" });
      client.setQueryData<AuthSessionResponse | undefined>(queryKeys.authSession, (prev) =>
        prev
          ? {
              ...prev,
              authenticated: false,
              csrf_token: null,
              access_token: null,
              user: null,
              workspaces: [],
            }
          : prev
      );
      await client.invalidateQueries({ queryKey: queryKeys.authSession });
    },
  });
}

export function useDeleteTenderMutation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (tenderId: string) => axiomApi.deleteTender(tenderId),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: ["tenders"] }),
        client.invalidateQueries({ queryKey: ["dashboard"] }),
        client.invalidateQueries({ queryKey: ["benchmarks"] }),
        client.invalidateQueries({ queryKey: ["market-intelligence"] }),
      ]);
    },
  });
}

export function useExportArtifactsQuery(tenderId: string | null) {
  return useQuery({
    queryKey: queryKeys.exportArtifacts(tenderId ?? ""),
    queryFn: () => axiomApi.listExportArtifacts(tenderId ?? ""),
    enabled: Boolean(tenderId),
  });
}

export function useDeleteExportArtifactMutation(tenderId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (exportId: string) => axiomApi.deleteExportArtifact(tenderId, exportId),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: queryKeys.exportArtifacts(tenderId) });
    },
  });
}

export function useDeleteCredentialMutation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (provider: "openai" | "gemini") => axiomApi.deleteProviderCredential(provider),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: queryKeys.settings }),
        client.invalidateQueries({ queryKey: queryKeys.auditEvents() }),
      ]);
    },
  });
}

export function usePrivacyDisclosureQuery() {
  return useQuery({
    queryKey: queryKeys.privacyDisclosure,
    queryFn: axiomApi.getPrivacyDisclosure,
  });
}

export function usePrivacyCleanupMutation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (payload: PrivacyCleanupRequest) => axiomApi.runPrivacyCleanup(payload),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: ["tenders"] }),
        client.invalidateQueries({ queryKey: ["dashboard"] }),
        client.invalidateQueries({ queryKey: queryKeys.auditEvents() }),
      ]);
    },
  });
}

export function useAuditEventsQuery(workspaceId?: string) {
  return useQuery({
    queryKey: queryKeys.auditEvents(workspaceId),
    queryFn: () => axiomApi.listAuditEvents({ workspaceId }),
  });
}

export function useExportSchemaManifestQuery() {
  return useQuery({
    queryKey: queryKeys.exportSchemaManifest,
    queryFn: axiomApi.getExportSchemaManifest,
  });
}

export function useMarketIntelligenceQuery(workspaceId?: string) {
  return useQuery({
    queryKey: queryKeys.marketIntelligence(workspaceId),
    queryFn: () => axiomApi.getMarketIntelligence(workspaceId),
  });
}

export function useAIProvidersQuery(workspaceId?: string) {
  return useQuery({
    queryKey: queryKeys.aiProviders(workspaceId),
    queryFn: () => axiomApi.listAIProviders(workspaceId),
  });
}

export function useProviderModelsQuery(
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
    enabled?: boolean;
  }
) {
  return useQuery({
    queryKey: queryKeys.aiProviderModels(providerId, params?.workspaceId, JSON.stringify(params ?? {})),
    queryFn: () => axiomApi.discoverProviderModels(providerId, params),
    enabled: params?.enabled ?? true,
  });
}

export function useUpdateProviderCredentialsMutation(workspaceId?: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ providerId, payload }: { providerId: AIProviderId; payload: ProviderCredentialUpdateRequest }) =>
      axiomApi.updateProviderCredentials(providerId, { ...payload, workspace_id: payload.workspace_id ?? workspaceId }),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: ["ai-providers"] }),
        client.invalidateQueries({ queryKey: ["ai-provider-models"] }),
        client.invalidateQueries({ queryKey: ["ai-routing"] }),
      ]);
    },
  });
}

export function useDeleteGatewayCredentialMutation(workspaceId?: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (providerId: AIProviderId) => axiomApi.deleteGatewayCredential(providerId, workspaceId),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: ["ai-providers"] }),
        client.invalidateQueries({ queryKey: ["ai-routing"] }),
      ]);
    },
  });
}

export function useTestProviderConnectionMutation(workspaceId?: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (providerId: AIProviderId) => axiomApi.testGatewayProvider(providerId, workspaceId),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: ["ai-providers"] }),
        client.invalidateQueries({ queryKey: ["ai-provider-health"] }),
        client.invalidateQueries({ queryKey: ["ai-provider-models"] }),
      ]);
    },
  });
}

export function useProviderHealthQuery(providerId: AIProviderId, workspaceId?: string) {
  return useQuery({
    queryKey: queryKeys.aiProviderHealth(providerId, workspaceId),
    queryFn: () => axiomApi.getProviderHealth(providerId, workspaceId),
  });
}

export function useAIRoutingQuery(workspaceId?: string) {
  return useQuery({
    queryKey: queryKeys.aiRouting(workspaceId),
    queryFn: () => axiomApi.getAIRouting(workspaceId),
  });
}

export function useUpdateAIRoutingMutation(workspaceId?: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (payload: AIRoutingUpdateRequest) =>
      axiomApi.updateAIRouting({ ...payload, workspace_id: payload.workspace_id ?? workspaceId }),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: ["ai-routing"] }),
        client.invalidateQueries({ queryKey: ["ai-providers"] }),
        client.invalidateQueries({ queryKey: ["ai-budget"] }),
      ]);
    },
  });
}

export function useAIUsageQuery(workspaceId?: string, tenderPackId?: string) {
  return useQuery({
    queryKey: queryKeys.aiUsage(workspaceId, tenderPackId),
    queryFn: () => axiomApi.getAIUsage({ workspaceId, tenderPackId }),
  });
}

export function useAIBudgetQuery(workspaceId?: string) {
  return useQuery({
    queryKey: queryKeys.aiBudget(workspaceId),
    queryFn: () => axiomApi.getAIBudget(workspaceId),
  });
}

export function useUpdateAIBudgetMutation(workspaceId?: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (payload: AIBudgetUpdateRequest) =>
      axiomApi.updateAIBudget({ ...payload, workspace_id: payload.workspace_id ?? workspaceId }),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: ["ai-budget"] }),
        client.invalidateQueries({ queryKey: ["ai-routing"] }),
      ]);
    },
  });
}

export function useAIExecutionTracesQuery(params?: {
  workspaceId?: string;
  tenderPackId?: string;
  page?: number;
}) {
  return useQuery({
    queryKey: queryKeys.aiTraces(params?.workspaceId, params?.tenderPackId, params?.page),
    queryFn: () => axiomApi.listAIExecutionTraces(params),
  });
}
