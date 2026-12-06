"""Typed SSE streaming & cooperative per-message cancellation for AXIOM Copilot."""

from __future__ import annotations

import json
import threading
from typing import Any


class CopilotCancellationRegistry:
    """Thread-safe cooperative cancellation tokens keyed by assistant message ID."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: dict[str, threading.Event] = {}

    def register(self, message_id: str) -> threading.Event:
        with self._lock:
            ev = self._events.get(message_id)
            if ev is None:
                ev = threading.Event()
                self._events[message_id] = ev
            return ev

    def cancel(self, message_id: str) -> bool:
        with self._lock:
            ev = self._events.get(message_id)
            if ev is None:
                ev = threading.Event()
                ev.set()
                self._events[message_id] = ev
                return False
            ev.set()
            return True

    def is_cancelled(self, message_id: str) -> bool:
        with self._lock:
            ev = self._events.get(message_id)
            return bool(ev and ev.is_set())

    def release(self, message_id: str) -> None:
        with self._lock:
            self._events.pop(message_id, None)


_GLOBAL_COPILOT_CANCEL_REGISTRY = CopilotCancellationRegistry()


def get_copilot_cancel_registry() -> CopilotCancellationRegistry:
    return _GLOBAL_COPILOT_CANCEL_REGISTRY


def format_sse_frame(event_type: str, payload: dict[str, Any], *, event_id: str | int | None = None) -> str:
    """Format a deterministic typed SSE frame compatible with EventSource."""
    lines: list[str] = []
    if event_id is not None:
        lines.append(f"id: {event_id}")
    lines.append(f"event: {event_type}")
    lines.append(f"data: {json.dumps(payload, default=str)}")
    return "\n".join(lines) + "\n\n"
