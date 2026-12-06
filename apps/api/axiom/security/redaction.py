"""Sensitive-data redaction helpers for logs, telemetry, and error payloads."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from pydantic import SecretStr

_SENSITIVE_KEY_TOKENS = (
    "api_key",
    "apikey",
    "secret",
    "password",
    "passwd",
    "token",
    "authorization",
    "credential",
    "private_key",
    "cookie",
    "csrf",
    "master_key",
    "session_id",
)

_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-~+/]+=*"), r"\1[REDACTED]"),
    (re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_\-]{12,}\b"), "[REDACTED]"),
    (re.compile(r"\bAIza[0-9A-Za-z_\-]{20,}\b"), "[REDACTED]"),
    (
        re.compile(r"(?i)([a-z][a-z0-9+.\-]*://[^:\s/]+:)([^@\s/]+)(@)"),
        r"\1[REDACTED]\3",
    ),
    (
        re.compile(
            r"(?i)\b(api_key|openai_api_key|gemini_api_key|token|secret|password|axiom_session|axiom_csrf|x-goog-api-key|x-csrf-token)\s*[:=]\s*(['\"]?)[^\s,'\";]+(['\"]?)"
        ),
        r"\1=\2[REDACTED]\3",
    ),
)


def redact_sensitive_text(value: str) -> str:
    """Scrub secret-like substrings from log lines or error descriptions."""
    redacted = value
    for pattern, replacement in _PATTERNS:
        redacted = pattern.sub(replacement, redacted)
    return redacted


def _is_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    return any(token in lowered for token in _SENSITIVE_KEY_TOKENS)


def redact_mapping(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Recursively redact secret values from a mapping without mutating the input."""
    result: dict[str, Any] = {}
    for key, value in payload.items():
        if isinstance(value, SecretStr) or _is_sensitive_key(str(key)):
            result[str(key)] = "[REDACTED]" if value not in (None, "") else ""
        elif isinstance(value, Mapping):
            result[str(key)] = redact_mapping(value)
        elif isinstance(value, list):
            result[str(key)] = [
                redact_mapping(item)
                if isinstance(item, Mapping)
                else (redact_sensitive_text(item) if isinstance(item, str) else item)
                for item in value
            ]
        elif isinstance(value, str):
            result[str(key)] = redact_sensitive_text(value)
        else:
            result[str(key)] = value
    return result
