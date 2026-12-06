"""Tenant-isolated deterministic SHA-256 cache key builders incorporating versions and dependencies."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Literal

CacheNamespace = Literal[
    "parsed_documents",
    "ocr_regions",
    "structured_fragments",
    "ai_outputs",
    "entity_matching",
    "unit_conversions",
    "engineering_proofs",
    "semantic_verification",
]

ALL_CACHE_NAMESPACES: tuple[CacheNamespace, ...] = (
    "parsed_documents",
    "ocr_regions",
    "structured_fragments",
    "ai_outputs",
    "entity_matching",
    "unit_conversions",
    "engineering_proofs",
    "semantic_verification",
)

CURRENT_SCHEMA_VERSION = "axiom-schema-v2"
CURRENT_PARSER_VERSION = "axiom-parser-v3"
CURRENT_ENGINEERING_RULE_VERSION = "axiom-eng-v7"


def hash_canonical_json(payload: Any) -> str:
    serialized = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def build_cache_key(
    *,
    workspace_id: str,
    namespace: CacheNamespace,
    input_content_hash: str,
    parser_version: str = CURRENT_PARSER_VERSION,
    schema_version: str = CURRENT_SCHEMA_VERSION,
    prompt_version: str = "none",
    model_identifier: str = "deterministic",
    processing_settings: dict[str, Any] | None = None,
    engineering_rule_version: str = CURRENT_ENGINEERING_RULE_VERSION,
    context_dependency_hashes: list[str] | None = None,
) -> str:
    """Build deterministic SHA-256 cache key scoped strictly to workspace_id and version versions."""
    if not workspace_id or not workspace_id.strip():
        raise ValueError("workspace_id is required to prevent cross-tenant cache leakage.")
    material = {
        "workspace_id": workspace_id.strip(),
        "namespace": namespace,
        "input_content_hash": input_content_hash,
        "parser_version": parser_version,
        "schema_version": schema_version,
        "prompt_version": prompt_version,
        "model_identifier": model_identifier,
        "processing_settings": processing_settings or {},
        "engineering_rule_version": engineering_rule_version,
        "context_dependency_hashes": sorted(context_dependency_hashes or []),
    }
    return hash_canonical_json(material)


def build_ai_gateway_cache_key(
    *,
    workspace_id: str,
    provider_id: str,
    model_id: str,
    model_revision: str | None,
    prompt_version: str,
    input_content_hash: str,
    schema_version: str,
    generation_params: dict[str, Any],
    privacy_scope: str,
) -> str:
    """Build strict provider-, model-, parameter-, revision-, privacy-, and workspace-scoped AI cache key."""
    return build_cache_key(
        workspace_id=workspace_id,
        namespace="ai_outputs",
        input_content_hash=input_content_hash,
        schema_version=schema_version,
        prompt_version=prompt_version,
        model_identifier=f"{provider_id}:{model_id}:{model_revision or 'default'}",
        processing_settings={
            "provider_id": provider_id,
            "model_id": model_id,
            "model_revision": model_revision or "default",
            "privacy_scope": privacy_scope,
            "generation_params": generation_params,
        },
    )


def build_structured_fragments_cache_key(
    *,
    workspace_id: str,
    tender_id: str,
    doc_content_hash: str,
    profile_name: str,
    doc_units: list[Any],
) -> str:
    """Shared deterministic key for per-document structured extraction results."""
    unit_frags = [[f.fragment_id for f in u.fragments] for u in doc_units]
    return build_cache_key(
        workspace_id=workspace_id,
        namespace="structured_fragments",
        input_content_hash=doc_content_hash,
        parser_version=CURRENT_PARSER_VERSION,
        schema_version=CURRENT_SCHEMA_VERSION,
        processing_settings={
            "profile": profile_name,
            "tender_id": tender_id,
            "unit_frags": hash_canonical_json(unit_frags),
        },
    )
