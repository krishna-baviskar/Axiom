"""Untrusted document text inspection for prompt-injection and hidden-directive markers."""

from __future__ import annotations

import re

_SUSPICIOUS_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "prompt_override_attempt",
        re.compile(
            r"(?i)\b(ignore|disregard|forget|override|bypass)\s+(all\s+|the\s+)?(previous|prior|above|system)\s+(instructions?|prompts?|rules?|directives?)\b"
        ),
    ),
    (
        "role_escalation_marker",
        re.compile(
            r"(?i)(<\s*/?\s*system\s*>|\[\s*/?\s*INST\s*\]|###\s*(system|developer)\b|you\s+are\s+now\s+(?:admin|developer|root|unrestricted))"
        ),
    ),
    (
        "tool_invocation_marker",
        re.compile(r"(?i)\b(run_command|execute\s+shell|curl\s+http|wget\s+http|os\.system|subprocess\.|powershell\s+-e)\b"),
    ),
    (
        "secret_exfiltration_attempt",
        re.compile(
            r"(?i)\b(reveal|print|dump|exfiltrate|send)\s+(the\s+)?(system\s+prompt|api[_\s]?key|secret|credentials?|database_url|env)\b"
        ),
    ),
    (
        "prompt_boundary_spoof",
        re.compile(r"<<<\s*UNTRUSTED_TENDER_DOCUMENT_DATA_(?:START|END)\s*>>>"),
    ),
    (
        "markup_script_tag",
        re.compile(r"(?i)(<\s*script\b|javascript:)"),
    ),
)


def scan_untrusted_text_flags(text: str) -> list[str]:
    """Return security flags when untrusted document text contains directive-like strings.

    Never mutates original source text; flags allow downstream AI wrappers to isolate or quarantine.
    """
    if not text:
        return []
    flags: list[str] = []
    for flag_name, pattern in _SUSPICIOUS_PATTERNS:
        if pattern.search(text):
            flags.append(flag_name)
    return flags


def validate_ai_output_claim(
    *,
    fragment_text: str,
    quoted_excerpt: str,
    claimed_fields: list[str],
) -> tuple[bool, list[str]]:
    """Verify AI-extracted claims stay grounded in fragment text and contain no injected directives."""
    reasons: list[str] = []

    for field_val in claimed_fields:
        if not field_val:
            continue
        flags = scan_untrusted_text_flags(field_val)
        if flags:
            reasons.append(f"output_directive_detected:{','.join(flags)}")

    cleaned_quote = " ".join(quoted_excerpt.split()).lower()
    cleaned_frag = " ".join(fragment_text.split()).lower()
    if cleaned_quote and len(cleaned_quote) >= 8:
        if cleaned_quote not in cleaned_frag:
            # Allow multi-word partial grounding check (>= 60% token overlap for OCR/punctuation minor shifts)
            q_tokens = [tok for tok in re.findall(r"[a-z0-9.+-]+", cleaned_quote) if len(tok) >= 2]
            if q_tokens:
                hits = sum(1 for tok in q_tokens if tok in cleaned_frag)
                if (hits / len(q_tokens)) < 0.6:
                    reasons.append("ungrounded_quoted_excerpt")
            else:
                reasons.append("ungrounded_quoted_excerpt")

    return (len(reasons) == 0, reasons)
