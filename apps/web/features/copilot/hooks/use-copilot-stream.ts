"use client";

import * as React from "react";
import { copilotApi } from "@/features/copilot/lib/chat-api";
import { parseCopilotSseEvent } from "@/features/copilot/lib/stream-parser";
import { useCopilotStore } from "@/features/copilot/stores/copilot-store";

export function useCopilotStream() {
  const {
    streamingMessageId,
    liveText,
    liveOperations,
    setStreamingProgress,
    appendLiveText,
    pushLiveOperation,
  } = useCopilotStore();
  const esRef = React.useRef<EventSource | null>(null);

  const stopStream = React.useCallback(() => {
    if (esRef.current) {
      esRef.current.close();
      esRef.current = null;
    }
    setStreamingProgress(null, "", []);
  }, [setStreamingProgress]);

  const startEventReplay = React.useCallback(
    (messageId: string, workspaceId?: string | null, onDone?: () => void) => {
      if (typeof EventSource === "undefined") {
        onDone?.();
        return;
      }
      if (esRef.current) {
        esRef.current.close();
      }
      setStreamingProgress(messageId, "", ["Connecting Copilot stream"]);
      const url = copilotApi.getStreamUrl(messageId, workspaceId);
      const es = new EventSource(url, { withCredentials: true });
      esRef.current = es;

      const handleEvent = (type: string) => (ev: MessageEvent) => {
        const parsed = parseCopilotSseEvent(type, String(ev.data || "{}"), ev.lastEventId);
        if (!parsed) return;
        if (parsed.eventType === "tool_started") {
          const toolName = String(parsed.payload.tool_name || "tool");
          const rat = String(parsed.payload.rationale || toolName);
          pushLiveOperation(rat || `Running ${toolName}`);
        } else if (parsed.eventType === "retrieval_progress") {
          const msg = String(parsed.payload.message || parsed.payload.stage || "Inspecting documents");
          pushLiveOperation(msg);
        } else if (parsed.eventType === "verification_completed") {
          const status = String(parsed.payload.verification_status || "verified");
          pushLiveOperation(`Verification: ${status}`);
        } else if (parsed.eventType === "warning" && parsed.payload.kind === "operation_status") {
          pushLiveOperation(String(parsed.payload.message || "Analyzing"));
        } else if (parsed.eventType === "text_delta") {
          appendLiveText(String(parsed.payload.delta || ""));
        } else if (
          parsed.eventType === "message_completed" ||
          parsed.eventType === "message_failed" ||
          parsed.eventType === "cancelled"
        ) {
          es.close();
          esRef.current = null;
          setStreamingProgress(null, "", []);
          onDone?.();
        }
      };

      const eventNames = [
        "message_started",
        "context_resolved",
        "tool_started",
        "tool_completed",
        "retrieval_progress",
        "evidence_found",
        "verification_completed",
        "text_delta",
        "response_block",
        "warning",
        "usage_update",
        "message_completed",
        "message_failed",
        "cancelled",
      ];
      for (const name of eventNames) {
        es.addEventListener(name, handleEvent(name));
      }
      es.onerror = () => {
        es.close();
        esRef.current = null;
        setStreamingProgress(null, "", []);
        onDone?.();
      };
    },
    [appendLiveText, pushLiveOperation, setStreamingProgress]
  );

  React.useEffect(() => {
    return () => {
      if (esRef.current) {
        esRef.current.close();
      }
    };
  }, []);

  return {
    streamingMessageId,
    liveText,
    liveOperations,
    startEventReplay,
    stopStream,
  };
}
