"""Confirmation & execution policy for Copilot tools and UI navigation actions."""

from __future__ import annotations

from axiom.copilot.models import CopilotToolSpec, CopilotUIAction
from axiom.copilot.permission_guard import is_safe_internal_route
from axiom.security.auth import AuthPrincipal

_ROLE_RANK = {"viewer": 1, "editor": 2, "owner": 3}


def can_execute_tool(spec: CopilotToolSpec, principal: AuthPrincipal) -> tuple[bool, str | None]:
    """Verify principal role satisfies the registered tool's minimum permission."""
    caller_rank = _ROLE_RANK.get(principal.role, 1)
    if principal.is_local_single_user or principal.auth_mode == "disabled":
        return True, None
    needed = min((_ROLE_RANK.get(r, 1) for r in spec.required_permissions), default=1)
    if caller_rank < needed:
        return False, f"Insufficient role '{principal.role}' for tool '{spec.name}'."
    return True, None


def sanitize_ui_actions(actions: list[CopilotUIAction]) -> list[CopilotUIAction]:
    """Filter UI action buttons strictly to allowlisted internal routes & enforce confirmations."""
    safe: list[CopilotUIAction] = []
    seen: set[tuple[str, str]] = set()
    for act in actions:
        if not is_safe_internal_route(act.target_route):
            continue
        key = (act.action_type, act.target_route)
        if key in seen:
            continue
        seen.add(key)
        needs_confirm = bool(act.requires_confirmation or act.is_destructive or act.action_type == "confirm_action")
        safe.append(
            act.model_copy(
                update={
                    "requires_confirmation": needs_confirm,
                    "confirmation_prompt": act.confirmation_prompt or (
                        f"Confirm {act.label}?" if needs_confirm else None
                    ),
                }
            )
        )
    return safe[:8]
