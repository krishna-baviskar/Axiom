"""Typed Copilot ToolRegistry enforcing strict allowlists, permissions, and metadata."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from axiom.copilot.models import CopilotToolResult, CopilotToolSpec, SemanticContextEnvelope
from axiom.core.config import Settings
from axiom.core.errors import ValidationError
from axiom.security.auth import AuthPrincipal


@dataclass(slots=True)
class CopilotToolRuntime:
    db: Session
    settings: Settings
    principal: AuthPrincipal
    workspace_id: str
    tender_id: str | None
    context: SemanticContextEnvelope


ToolHandler = Callable[[CopilotToolRuntime, dict[str, Any]], CopilotToolResult]


@dataclass(slots=True)
class RegisteredTool:
    spec: CopilotToolSpec
    handler: ToolHandler


class CopilotToolRegistry:
    """Explicit allowlisted registry of all AXIOM Copilot tools across 13 families."""

    def __init__(self) -> None:
        self._tools: dict[str, RegisteredTool] = {}

    def register(self, spec: CopilotToolSpec, handler: ToolHandler) -> None:
        self._tools[spec.name] = RegisteredTool(spec=spec, handler=handler)

    def get(self, name: str) -> RegisteredTool:
        if name not in self._tools:
            raise ValidationError(f"Requested tool '{name}' is not in the AXIOM Copilot allowlist.")
        return self._tools[name]

    def has_tool(self, name: str) -> bool:
        return name in self._tools

    def list_specs(self) -> list[CopilotToolSpec]:
        return [entry.spec for entry in self._tools.values()]

    def list_specs_by_family(self) -> dict[str, list[CopilotToolSpec]]:
        grouped: dict[str, list[CopilotToolSpec]] = {}
        for entry in self._tools.values():
            grouped.setdefault(entry.spec.family, []).append(entry.spec)
        return grouped

    def to_openai_tool_schemas(self) -> list[dict[str, Any]]:
        """Render JSON Schema declarations suitable for native AI Gateway tool calling or validation."""
        out: list[dict[str, Any]] = []
        for entry in self._tools.values():
            out.append(
                {
                    "type": "function",
                    "function": {
                        "name": entry.spec.name,
                        "description": f"[{entry.spec.family}] {entry.spec.description}",
                        "parameters": entry.spec.input_schema,
                    },
                }
            )
        return out
