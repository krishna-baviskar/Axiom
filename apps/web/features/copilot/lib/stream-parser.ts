import type {
  CopilotParsedStreamEvent,
  CopilotStreamEventType,
} from "@/features/copilot/types/copilot";

const KNOWN_EVENTS = new Set<CopilotStreamEventType>([
  "message_started",
  "context_resolved",
  "tool_started",
  "tool_completed",
  "evidence_found",
  "text_delta",
  "response_block",
  "warning",
  "usage_update",
  "message_completed",
  "message_failed",
  "cancelled",
]);

export function parseCopilotSseEvent(
  eventType: string,
  rawData: string,
  lastEventId?: string
): CopilotParsedStreamEvent | null {
  const safeType = KNOWN_EVENTS.has(eventType as CopilotStreamEventType)
    ? (eventType as CopilotStreamEventType)
    : "warning";
  try {
    const parsed = JSON.parse(rawData) as Record<string, unknown>;
    const seqNum = lastEventId && /^\d+$/.test(lastEventId) ? Number(lastEventId) : undefined;
    return { seq: seqNum, eventType: safeType, payload: parsed };
  } catch {
    return null;
  }
}
