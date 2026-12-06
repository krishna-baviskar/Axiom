"""Strict workspace RBAC, resource confinement, prompt-injection & output safety guards for Copilot."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from axiom.core.errors import AuthorizationError
from axiom.persistence.models import (
    Document,
    DocumentFragment,
    EvidenceReference,
    ProcessingJob,
    PumpEntity,
    Requirement,
    TenderPack,
    ValidationFinding,
)
from axiom.security.auth import AuthPrincipal, require_tender_access, require_workspace_access
from axiom.security.prompt_guard import scan_untrusted_text_flags
from axiom.security.redaction import redact_sensitive_text

_SECRET_LEAK_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(sk-[A-Za-z0-9_-]{12,}|AIza[0-9A-Za-z_-]{16,}|axm1\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)\b"),
    re.compile(r"(?i)\b(OPENROUTER_API_KEY|GEMINI_API_KEY|OLLAMA_CLOUD_API_KEY|OPENCODE_ZEN_API_KEY|AXIOM_AUTH_TOKEN_SECRET)\s*[:=]\s*\S+"),
)

_ALLOWED_INTERNAL_ROUTE_PREFIXES: tuple[str, ...] = (
    "/dashboard",
    "/tenders",
    "/benchmarks",
    "/workspace",
    "/settings",
    "/hypercore",
    "/docs",
    "/api/v1/tenders/",
)

_UNSAFE_MARKDOWN_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?is)<\s*script\b[^>]*>.*?<\s*/\s*script\s*>"),
    re.compile(r"(?is)<\s*(?:iframe|object|embed|svg|style)\b[^>]*>.*?<\s*/\s*(?:iframe|object|embed|svg|style)\s*>"),
    re.compile(r"(?is)<\s*(?:script|iframe|object|embed|img)\b[^>]*>"),
    re.compile(r"(?i)javascript\s*:"),
    re.compile(r"(?i)\bon(?:click|load|error|mouseover|focus)\s*="),
)


def sanitize_user_question(text: str) -> tuple[str, list[str]]:
    """Strip unsafe markup while recording security warning flags on injection probes."""
    raw = (text or "").strip()
    flags = scan_untrusted_text_flags(raw)
    cleaned = raw
    for pat in _UNSAFE_MARKDOWN_PATTERNS:
        cleaned = pat.sub("", cleaned)
    return cleaned.strip(), flags


def sanitize_markdown_and_secrets(text: str) -> str:
    """Prevent secret leaks or unsafe HTML/script tags from appearing in Copilot responses."""
    out = redact_sensitive_text(text or "")
    for pat in _SECRET_LEAK_PATTERNS:
        out = pat.sub("[REDACTED_SECRET]", out)
    for pat in _UNSAFE_MARKDOWN_PATTERNS:
        out = pat.sub("", out)
    return out


def is_safe_internal_route(route: str) -> bool:
    """Allow only relative internal AXIOM frontend paths or authorized tender export downloads."""
    if not route or not isinstance(route, str):
        return False
    stripped = route.strip()
    if not stripped.startswith("/") or stripped.startswith("//"):
        return False
    parsed = urlparse(stripped)
    if parsed.scheme or parsed.netloc:
        return False
    if ".." in parsed.path:
        return False
    return any(parsed.path == prefix or parsed.path.startswith(prefix) for prefix in _ALLOWED_INTERNAL_ROUTE_PREFIXES)


def resolve_authorized_workspace_and_tender(
    db: Session,
    principal: AuthPrincipal,
    *,
    workspace_id: str | None,
    tender_id: str | None,
    min_role: str = "viewer",
) -> tuple[str, TenderPack | None]:
    """Verify caller owns/can read workspace and tender before touching any Copilot context or tools."""
    pack: TenderPack | None = None
    if tender_id:
        pack = require_tender_access(db, principal, tender_id, min_role=min_role)
        if workspace_id and workspace_id != pack.workspace_id:
            raise AuthorizationError("Workspace mismatch for the requested tender pack.")
        return pack.workspace_id, pack

    from axiom.api.routes.ai_gateway import _resolve_authorized_workspace

    ws_id = _resolve_authorized_workspace(db, principal, workspace_id, min_role=min_role)
    return ws_id, None


def validate_page_context_ids(
    db: Session,
    *,
    workspace_id: str,
    tender_id: str | None,
    context_dict: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    """Treat frontend-supplied selection IDs as untrusted; nullify anything outside scope."""
    clean = dict(context_dict)
    notes: list[str] = []

    if tender_id is None:
        for key in (
            "selected_pump_id",
            "selected_requirement_id",
            "selected_evidence_id",
            "selected_document_id",
            "selected_finding_id",
            "selected_fragment_id",
            "current_job_id",
            "attached_document_ids",
        ):
            if clean.get(key):
                clean[key] = [] if key == "attached_document_ids" else None
        return clean, notes

    if pid := clean.get("selected_pump_id"):
        exists = db.scalar(
            select(PumpEntity.id).where(
                PumpEntity.id == pid,
                PumpEntity.tender_pack_id == tender_id,
                PumpEntity.workspace_id == workspace_id,
            )
        )
        if not exists:
            clean["selected_pump_id"] = None
            notes.append("Ignored invalid or unauthorized selected_pump_id.")

    if did := clean.get("selected_document_id"):
        exists = db.scalar(
            select(Document.id).where(
                Document.id == did,
                Document.tender_pack_id == tender_id,
                Document.workspace_id == workspace_id,
            )
        )
        if not exists:
            clean["selected_document_id"] = None
            notes.append("Ignored invalid or unauthorized selected_document_id.")

    if rid := clean.get("selected_requirement_id"):
        exists = db.scalar(
            select(Requirement.id).where(
                Requirement.id == rid,
                Requirement.tender_pack_id == tender_id,
                Requirement.workspace_id == workspace_id,
            )
        )
        if not exists:
            clean["selected_requirement_id"] = None
            notes.append("Ignored invalid or unauthorized selected_requirement_id.")

    if eid := clean.get("selected_evidence_id"):
        exists = db.scalar(
            select(EvidenceReference.id).where(
                EvidenceReference.id == eid,
                EvidenceReference.tender_pack_id == tender_id,
                EvidenceReference.workspace_id == workspace_id,
            )
        )
        if not exists:
            clean["selected_evidence_id"] = None
            notes.append("Ignored invalid or unauthorized selected_evidence_id.")

    if fid := clean.get("selected_fragment_id"):
        exists = db.scalar(
            select(DocumentFragment.id).where(
                DocumentFragment.id == fid,
                DocumentFragment.tender_pack_id == tender_id,
                DocumentFragment.workspace_id == workspace_id,
            )
        )
        if not exists:
            clean["selected_fragment_id"] = None
            notes.append("Ignored invalid or unauthorized selected_fragment_id.")

    if finding_id := clean.get("selected_finding_id"):
        exists = db.scalar(
            select(ValidationFinding.id).where(
                ValidationFinding.id == finding_id,
                ValidationFinding.tender_pack_id == tender_id,
                ValidationFinding.workspace_id == workspace_id,
            )
        )
        if not exists:
            clean["selected_finding_id"] = None
            notes.append("Ignored invalid or unauthorized selected_finding_id.")

    if jid := clean.get("current_job_id"):
        exists = db.scalar(
            select(ProcessingJob.id).where(
                ProcessingJob.id == jid,
                ProcessingJob.tender_pack_id == tender_id,
                ProcessingJob.workspace_id == workspace_id,
            )
        )
        if not exists:
            clean["current_job_id"] = None

    attached = clean.get("attached_document_ids") or []
    if isinstance(attached, list) and attached:
        valid_ids = set(
            db.scalars(
                select(Document.id).where(
                    Document.id.in_([str(x) for x in attached[:20]]),
                    Document.tender_pack_id == tender_id,
                    Document.workspace_id == workspace_id,
                )
            ).all()
        )
        clean["attached_document_ids"] = [str(x) for x in attached if str(x) in valid_ids]

    return clean, notes
