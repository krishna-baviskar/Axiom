"""Revision-, privacy-, and workspace-aware Copilot answer caching via HyperCoreCacheStore."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from axiom.copilot.models import CopilotAnswerEnvelope, PageContext
from axiom.hypercore.cache_keys import build_cache_key, hash_canonical_json
from axiom.hypercore.cache_store import HyperCoreCacheStore


class CopilotAnswerCache:
    """Stores verified Copilot answers keyed by tender state + revision + context + privacy scope."""

    def __init__(self, cache_root: Path) -> None:
        self._store = HyperCoreCacheStore(cache_root)

    def _make_key(
        self,
        *,
        workspace_id: str,
        tender_id: str | None,
        tender_state_digest: str,
        revision_num: int,
        scope_mode: str,
        question: str,
        page_context: PageContext,
        provider_id: str,
        model_id: str,
        privacy_scope: str,
    ) -> str:
        norm_q = " ".join(question.lower().split())
        input_hash = hash_canonical_json(
            {
                "question": norm_q,
                "tender_id": tender_id,
                "state_digest": tender_state_digest,
                "revision_num": revision_num,
                "scope_mode": scope_mode,
                "page_type": page_context.page_type,
                "selected_pump_id": page_context.selected_pump_id,
                "selected_requirement_id": page_context.selected_requirement_id,
                "selected_document_id": page_context.selected_document_id,
                "selected_finding_id": page_context.selected_finding_id,
                "active_filters": page_context.active_filters,
            }
        )
        return build_cache_key(
            workspace_id=workspace_id,
            namespace="ai_outputs",
            input_content_hash=input_hash,
            schema_version="axiom-copilot-v2",
            prompt_version="copilot-v2.2-output-quality",
            model_identifier=f"{provider_id}:{model_id}",
            processing_settings={
                "privacy_scope": privacy_scope,
                "tender_state_digest": tender_state_digest,
            },
        )

    def get(
        self,
        *,
        workspace_id: str,
        tender_id: str | None,
        tender_state_digest: str,
        revision_num: int,
        scope_mode: str,
        question: str,
        page_context: PageContext,
        provider_id: str,
        model_id: str,
        privacy_scope: str,
    ) -> CopilotAnswerEnvelope | None:
        key = self._make_key(
            workspace_id=workspace_id,
            tender_id=tender_id,
            tender_state_digest=tender_state_digest,
            revision_num=revision_num,
            scope_mode=scope_mode,
            question=question,
            page_context=page_context,
            provider_id=provider_id,
            model_id=model_id,
            privacy_scope=privacy_scope,
        )
        cached = self._store.get(workspace_id=workspace_id, namespace="ai_outputs", cache_key=key)
        if not isinstance(cached, dict):
            return None
        try:
            return CopilotAnswerEnvelope.model_validate(cached)
        except Exception:
            return None

    def put(
        self,
        *,
        workspace_id: str,
        tender_id: str | None,
        tender_state_digest: str,
        revision_num: int,
        scope_mode: str,
        question: str,
        page_context: PageContext,
        provider_id: str,
        model_id: str,
        privacy_scope: str,
        envelope: CopilotAnswerEnvelope,
    ) -> None:
        if envelope.verification_status not in {"verified_deterministic", "verified_grounded", "partially_verified"}:
            return
        key = self._make_key(
            workspace_id=workspace_id,
            tender_id=tender_id,
            tender_state_digest=tender_state_digest,
            revision_num=revision_num,
            scope_mode=scope_mode,
            question=question,
            page_context=page_context,
            provider_id=provider_id,
            model_id=model_id,
            privacy_scope=privacy_scope,
        )
        self._store.put(
            workspace_id=workspace_id,
            namespace="ai_outputs",
            cache_key=key,
            payload=envelope.model_dump(mode="json"),
            status="ok",
        )


def compute_tender_state_digest(
    *,
    tender_updated_at: Any,
    revision_num: int,
    doc_hashes: list[str],
    req_count: int,
    finding_count: int,
) -> str:
    """Produce a deterministic state fingerprint so any amendment or re-extraction auto-invalidates cache."""
    return hash_canonical_json(
        {
            "updated_at": str(tender_updated_at or ""),
            "revision_num": revision_num,
            "doc_hashes": sorted(doc_hashes),
            "req_count": req_count,
            "finding_count": finding_count,
        }
    )
