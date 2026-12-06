"""Token-budgeted conversation memory compression and context compaction helpers."""

from __future__ import annotations

from typing import Any


def estimate_tokens(text: str) -> int:
    return max(1, len(text or "") // 4)


def compress_older_messages(
    messages: list[dict[str, Any]],
    *,
    existing_summary: str | None = None,
    recent_verbatim_count: int = 6,
    max_total_tokens: int = 4000,
) -> tuple[str | None, list[dict[str, str]]]:
    """Keep recent turns verbatim within budget; compress older turns strictly as non-authoritative context."""
    if not messages:
        return existing_summary, []

    recent = messages[-recent_verbatim_count:]
    older = messages[:-recent_verbatim_count]

    summary_lines: list[str] = []
    if existing_summary:
        summary_lines.append(existing_summary.strip())
    for msg in older[-10:]:
        role = str(msg.get("role") or "user")
        content = " ".join(str(msg.get("content") or "").split())[:220]
        if content:
            summary_lines.append(f"- [{role}] {content}")

    merged_summary = "\n".join(summary_lines[-12:]) if summary_lines else None
    if merged_summary and len(merged_summary) > 1600:
        merged_summary = merged_summary[-1600:]

    verbatim: list[dict[str, str]] = []
    running_tokens = estimate_tokens(merged_summary or "")
    for msg in reversed(recent):
        role = "assistant" if msg.get("role") == "assistant" else "user"
        content = str(msg.get("content") or "")
        cost = estimate_tokens(content)
        if running_tokens + cost > max_total_tokens and verbatim:
            break
        running_tokens += cost
        verbatim.append({"role": role, "content": content})
    verbatim.reverse()
    return merged_summary, verbatim
