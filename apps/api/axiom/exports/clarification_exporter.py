"""Local export formatters for source-cited pre-bid clarifications (never sent externally)."""

from __future__ import annotations

import csv
import io
import json
from typing import Any


def _safe_csv_value(value: Any) -> str:
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@"):
        return f"'{text}"
    return text


def export_clarifications_bytes(
    clarifications: list[dict[str, Any]],
    *,
    fmt: str = "csv",
    tender_title: str = "Tender Pack",
) -> tuple[bytes, str, str]:
    """Serialize selected clarifications into CSV, TXT, or JSON bytes."""
    normalized = fmt.lower().strip()
    if normalized == "json":
        payload = {
            "tender_title": tender_title,
            "count": len(clarifications),
            "note": "Exported locally for manual buyer review. Never auto-transmitted externally.",
            "clarifications": clarifications,
        }
        return (
            json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8"),
            "application/json",
            "clarifications.json",
        )

    if normalized == "txt":
        lines = [
            f"PRE-BID CLARIFICATIONS — {tender_title}",
            "Prepared locally via AXIOM (never auto-transmitted).",
            "=" * 72,
            "",
        ]
        for idx, item in enumerate(clarifications, start=1):
            lines.extend(
                [
                    f"{idx}. [{str(item.get('severity', '')).upper()}] {item.get('title', '')}",
                    f"   Source: {item.get('source_document_name', '')} | Clause: {item.get('clause_ref', '')}",
                    f"   Status: {item.get('status', 'open')}",
                    f"   Question: {item.get('question_text', '')}",
                    f"   Rationale: {item.get('rationale', '')}",
                    *(
                        [f"   Resolution Notes: {item.get('resolution_notes')}"]
                        if item.get("resolution_notes")
                        else []
                    ),
                    "",
                ]
            )
        return "\n".join(lines).encode("utf-8"), "text/plain; charset=utf-8", "clarifications.txt"

    # Default: CSV
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Clarification ID",
            "Severity",
            "Category",
            "Status",
            "Source Document",
            "Clause",
            "Title",
            "Question",
            "Rationale",
            "Resolution Notes",
            "Resolved By",
        ]
    )
    for item in clarifications:
        writer.writerow(
            [
                _safe_csv_value(item.get("clarification_id")),
                _safe_csv_value(item.get("severity")),
                _safe_csv_value(item.get("category")),
                _safe_csv_value(item.get("status")),
                _safe_csv_value(item.get("source_document_name")),
                _safe_csv_value(item.get("clause_ref")),
                _safe_csv_value(item.get("title")),
                _safe_csv_value(item.get("question_text")),
                _safe_csv_value(item.get("rationale")),
                _safe_csv_value(item.get("resolution_notes")),
                _safe_csv_value(item.get("resolved_by")),
            ]
        )
    return buf.getvalue().encode("utf-8"), "text/csv; charset=utf-8", "clarifications.csv"
