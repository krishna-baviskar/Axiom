"""Strict Pydantic/JSON-Schema validation with strictly syntactic bounded JSON extraction/repair."""

from __future__ import annotations

import json
import re
from typing import Any, TypeVar

from pydantic import BaseModel
from pydantic import ValidationError as PydanticValidationError

from axiom.providers.base import StructuredOutputValidationError
from axiom.providers.contracts import ValidationStatus

TModel = TypeVar("TModel", bound=BaseModel)

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*\}|\[.*\])\s*```", re.DOTALL | re.I)
_TRAILING_COMMA_RE = re.compile(r",(\s*[}\]])")


def _extract_balanced_json_object(text: str) -> str | None:
    start = text.find("{")
    if start == -1:
        return None
    depth = 0
    in_string = False
    escaped = False
    for idx in range(start, len(text)):
        ch = text[idx]
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_string:
            escaped = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start : idx + 1]
    return None


def _apply_bounded_syntax_repair(candidate: str) -> str:
    """Apply ONLY safe, syntactic cleanups (smart quotes & trailing commas); never invent values."""
    repaired = candidate.replace("\u201c", '"').replace("\u201d", '"').strip()
    repaired = _TRAILING_COMMA_RE.sub(r"\1", repaired)
    return repaired


def parse_json_payload_with_repair(
    raw_text: str,
    *,
    allow_repair: bool = True,
) -> tuple[dict[str, Any] | None, ValidationStatus, list[str]]:
    """Parse raw model text into dict safely, separating valid, repaired_valid, and invalid_json."""
    text = raw_text.strip()
    if not text:
        return (None, "invalid_json", ["Provider returned empty response content."])

    warnings: list[str] = []
    # Pass 1: direct strict parse if raw JSON object
    try:
        direct = json.loads(text)
        if isinstance(direct, dict):
            return (direct, "valid", warnings)
    except json.JSONDecodeError:
        pass

    if not allow_repair:
        return (None, "invalid_json", ["Output was not strict JSON and repair disabled."])

    # Pass 2: bounded extraction from markdown fences or prose + trailing-comma fix
    fence_match = _JSON_FENCE_RE.search(text)
    candidate = fence_match.group(1).strip() if fence_match else text
    if not candidate.startswith("{"):
        extracted = _extract_balanced_json_object(candidate)
        if extracted:
            candidate = extracted

    try:
        parsed = json.loads(candidate)
        if isinstance(parsed, dict):
            warnings.append("Extracted JSON object from surrounding markdown/prose.")
            return (parsed, "repaired_valid", warnings)
    except json.JSONDecodeError:
        pass

    syntax_fixed = _apply_bounded_syntax_repair(candidate)
    try:
        parsed = json.loads(syntax_fixed)
        if isinstance(parsed, dict):
            warnings.append("Applied single-pass trailing-comma/quote syntax repair before validation.")
            return (parsed, "repaired_valid", warnings)
    except json.JSONDecodeError as exc:
        return (None, "invalid_json", [f"Invalid JSON after bounded syntax repair ({exc.msg})."])

    return (None, "invalid_json", ["Top-level JSON value must be an object."])


def validate_against_schema(
    payload: dict[str, Any],
    schema: dict[str, Any] | None,
) -> tuple[bool, list[str]]:
    """Lightweight Draft-compatible structural check without heavy external schema runtime traps."""
    if not schema:
        return (True, [])
    errors: list[str] = []
    req_fields = schema.get("required") or []
    for key in req_fields:
        if key not in payload:
            errors.append(f"Missing required field '{key}'.")
    props = schema.get("properties") or {}
    for key, prop_def in props.items():
        if key not in payload or not isinstance(prop_def, dict):
            continue
        expected_type = prop_def.get("type")
        val = payload[key]
        if expected_type == "array" and not isinstance(val, list):
            errors.append(f"Field '{key}' expected array.")
        elif expected_type == "object" and not isinstance(val, dict):
            errors.append(f"Field '{key}' expected object.")
        elif expected_type == "boolean" and not isinstance(val, bool):
            errors.append(f"Field '{key}' expected boolean.")
        elif expected_type == "string" and val is not None and not isinstance(val, str):
            errors.append(f"Field '{key}' expected string.")
        elif expected_type in {"number", "integer"} and isinstance(val, bool):
            errors.append(f"Field '{key}' expected numeric.")
    return (len(errors) == 0, errors)


def parse_structured_response(
    raw_text: str,
    response_model: type[TModel],
    *,
    allow_bounded_repair: bool = False,
) -> TModel:
    """Validate untrusted model output strictly against a Pydantic schema.

    Never manufactures fallback/empty success objects on invalid JSON or schema mismatch.
    """
    text = raw_text.strip()
    if not text:
        raise StructuredOutputValidationError("AI provider returned empty output.")

    fence_match = _JSON_FENCE_RE.search(text)
    candidate = fence_match.group(1).strip() if fence_match else text
    if not candidate.startswith("{"):
        extracted = _extract_balanced_json_object(candidate)
        if extracted:
            candidate = extracted

    try:
        parsed_json = json.loads(candidate)
    except json.JSONDecodeError as exc:
        if not allow_bounded_repair:
            raise StructuredOutputValidationError(
                f"AI provider output is not valid JSON ({exc.msg})."
            ) from exc
        try:
            parsed_json = json.loads(_apply_bounded_syntax_repair(candidate))
        except json.JSONDecodeError as exc2:
            raise StructuredOutputValidationError(
                f"AI provider output is not valid JSON ({exc2.msg})."
            ) from exc2

    try:
        return response_model.model_validate(parsed_json)
    except PydanticValidationError as exc:
        raise StructuredOutputValidationError(
            f"AI provider JSON failed {response_model.__name__} schema validation.",
            details={"error_count": exc.error_count()},
        ) from exc
