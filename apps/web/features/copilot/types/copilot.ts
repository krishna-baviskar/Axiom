export type {
  CopilotAnswerEnvelope,
  CopilotCancelResponse,
  CopilotCapabilitiesResponse,
  CopilotCitation,
  CopilotConversationCreateRequest,
  CopilotConversationDetailResponse,
  CopilotConversationListResponse,
  CopilotConversationSummaryResponse,
  CopilotConversationUpdateRequest,
  CopilotMessageCreateRequest,
  CopilotMessageResponse,
  CopilotMessageTurnResponse,
  CopilotMetricDefinition,
  CopilotPageContext,
  CopilotPageType,
  CopilotResponseBlock,
  CopilotScopeMode,
  CopilotSemanticContextResponse,
  CopilotSuggestionsRequest,
  CopilotSuggestionsResponse,
  CopilotToolExecutionSummary,
  CopilotToolSpec,
  CopilotUIAction,
  CopilotUsageResponse,
} from "@axiom/contracts";

export type CopilotPanelMode = "collapsed" | "open" | "expanded";

export type CopilotStreamEventType =
  | "message_started"
  | "context_resolved"
  | "tool_started"
  | "tool_completed"
  | "evidence_found"
  | "text_delta"
  | "response_block"
  | "warning"
  | "usage_update"
  | "message_completed"
  | "message_failed"
  | "cancelled";

export interface CopilotParsedStreamEvent {
  seq?: number;
  eventType: CopilotStreamEventType;
  payload: Record<string, unknown>;
}
