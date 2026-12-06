import { API_BASE_URL, requestJson } from "@/lib/api-client";
import type {
  CopilotCancelResponse,
  CopilotCapabilitiesResponse,
  CopilotConversationCreateRequest,
  CopilotConversationDetailResponse,
  CopilotConversationDiagnosticsResponse,
  CopilotConversationListResponse,
  CopilotConversationSummaryResponse,
  CopilotConversationUpdateRequest,
  CopilotDiagnosticsResponse,
  CopilotMessageCreateRequest,
  CopilotMessageTurnResponse,
  CopilotPageContext,
  CopilotScopeMode,
  CopilotSemanticContextResponse,
  CopilotSuggestionsRequest,
  CopilotSuggestionsResponse,
  CopilotUsageResponse,
} from "@/features/copilot/types/copilot";

export const copilotApi = {
  createConversation: (payload: CopilotConversationCreateRequest) =>
    requestJson<CopilotConversationSummaryResponse>("/api/v1/copilot/conversations", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listConversations: (workspaceId?: string | null, tenderId?: string | null) => {
    const q = new URLSearchParams();
    if (workspaceId) q.set("workspace_id", workspaceId);
    if (tenderId) q.set("tender_id", tenderId);
    const suffix = q.toString() ? `?${q.toString()}` : "";
    return requestJson<CopilotConversationListResponse>(`/api/v1/copilot/conversations${suffix}`);
  },

  getConversation: (conversationId: string, workspaceId?: string | null) => {
    const suffix = workspaceId ? `?workspace_id=${encodeURIComponent(workspaceId)}` : "";
    return requestJson<CopilotConversationDetailResponse>(
      `/api/v1/copilot/conversations/${conversationId}${suffix}`
    );
  },

  updateConversation: (conversationId: string, payload: CopilotConversationUpdateRequest) =>
    requestJson<CopilotConversationSummaryResponse>(
      `/api/v1/copilot/conversations/${conversationId}`,
      { method: "PATCH", body: JSON.stringify(payload) }
    ),

  deleteConversation: (conversationId: string, workspaceId?: string | null) => {
    const suffix = workspaceId ? `?workspace_id=${encodeURIComponent(workspaceId)}` : "";
    return requestJson<CopilotCancelResponse>(
      `/api/v1/copilot/conversations/${conversationId}${suffix}`,
      { method: "DELETE" }
    );
  },

  postMessage: (conversationId: string, payload: CopilotMessageCreateRequest) =>
    requestJson<CopilotMessageTurnResponse>(
      `/api/v1/copilot/conversations/${conversationId}/messages`,
      { method: "POST", body: JSON.stringify(payload) }
    ),

  cancelMessage: (messageId: string, workspaceId?: string | null) => {
    const suffix = workspaceId ? `?workspace_id=${encodeURIComponent(workspaceId)}` : "";
    return requestJson<CopilotCancelResponse>(
      `/api/v1/copilot/messages/${messageId}/cancel${suffix}`,
      { method: "POST" }
    );
  },

  getStreamUrl: (messageId: string, workspaceId?: string | null, afterSeq = 0) => {
    const q = new URLSearchParams();
    if (workspaceId) q.set("workspace_id", workspaceId);
    if (afterSeq > 0) q.set("after_seq", String(afterSeq));
    const suffix = q.toString() ? `?${q.toString()}` : "";
    return `${API_BASE_URL}/api/v1/copilot/messages/${messageId}/stream${suffix}`;
  },

  getContext: (pageContext: CopilotPageContext, scopeMode?: CopilotScopeMode | null) => {
    const q = new URLSearchParams();
    if (pageContext.route) q.set("route", pageContext.route);
    if (pageContext.page_type) q.set("page_type", pageContext.page_type);
    if (pageContext.workspace_id) q.set("workspace_id", pageContext.workspace_id);
    if (pageContext.tender_id) q.set("tender_id", pageContext.tender_id);
    if (pageContext.selected_pump_id) q.set("selected_pump_id", pageContext.selected_pump_id);
    if (pageContext.selected_requirement_id)
      q.set("selected_requirement_id", pageContext.selected_requirement_id);
    if (pageContext.selected_evidence_id)
      q.set("selected_evidence_id", pageContext.selected_evidence_id);
    if (pageContext.selected_document_id)
      q.set("selected_document_id", pageContext.selected_document_id);
    if (pageContext.selected_finding_id)
      q.set("selected_finding_id", pageContext.selected_finding_id);
    if (scopeMode) q.set("scope_mode", scopeMode);
    return requestJson<CopilotSemanticContextResponse>(`/api/v1/copilot/context?${q.toString()}`);
  },

  getSuggestions: (payload: CopilotSuggestionsRequest) =>
    requestJson<CopilotSuggestionsResponse>("/api/v1/copilot/suggestions", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getCapabilities: (workspaceId?: string | null) => {
    const suffix = workspaceId ? `?workspace_id=${encodeURIComponent(workspaceId)}` : "";
    return requestJson<CopilotCapabilitiesResponse>(`/api/v1/copilot/capabilities${suffix}`);
  },

  getUsage: (workspaceId?: string | null, tenderId?: string | null) => {
    const q = new URLSearchParams();
    if (workspaceId) q.set("workspace_id", workspaceId);
    if (tenderId) q.set("tender_id", tenderId);
    const suffix = q.toString() ? `?${q.toString()}` : "";
    return requestJson<CopilotUsageResponse>(`/api/v1/copilot/usage${suffix}`);
  },

  getMessageDiagnostics: (messageId: string, workspaceId?: string | null) => {
    const suffix = workspaceId ? `?workspace_id=${encodeURIComponent(workspaceId)}` : "";
    return requestJson<CopilotDiagnosticsResponse>(
      `/api/v1/copilot/messages/${encodeURIComponent(messageId)}/diagnostics${suffix}`
    );
  },

  getConversationDiagnostics: (conversationId: string, workspaceId?: string | null) => {
    const suffix = workspaceId ? `?workspace_id=${encodeURIComponent(workspaceId)}` : "";
    return requestJson<CopilotConversationDiagnosticsResponse>(
      `/api/v1/copilot/conversations/${encodeURIComponent(conversationId)}/diagnostics${suffix}`
    );
  },
};
