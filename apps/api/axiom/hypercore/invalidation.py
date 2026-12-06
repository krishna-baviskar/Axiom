"""Dependency-aware cache & DAG node invalidation honoring global vs localized amendments."""

from __future__ import annotations

from pydantic import BaseModel, Field

from axiom.authority.amendment_parser import AmendmentInstruction
from axiom.documents.models import CanonicalDocument, DocumentRole
from axiom.hypercore.cache_keys import CacheNamespace
from axiom.hypercore.cache_store import HyperCoreCacheStore
from axiom.hypercore.dependency_index import HyperCoreDependencyIndex
from axiom.hypercore.task_graph import TaskDependencyGraph


class InvalidationScopeResult(BaseModel):
    global_invalidation: bool = False
    reasons: list[str] = Field(default_factory=list)
    invalidated_document_ids: list[str] = Field(default_factory=list)
    invalidated_requirement_ids: list[str] = Field(default_factory=list)
    invalidated_commercial_ids: list[str] = Field(default_factory=list)
    invalidated_entity_ids: list[str] = Field(default_factory=list)
    invalidated_task_ids: list[str] = Field(default_factory=list)
    invalidated_cache_namespaces: list[CacheNamespace] = Field(default_factory=list)
    cache_entries_removed: int = 0


_GLOBAL_AMENDMENT_MARKERS = (
    "entire tender",
    "all pumps",
    "all sections",
    "order of precedence",
    "prevails over all",
    "supersedes all",
    "general terms",
    "special conditions",
    "applicable to all",
    "closing date",
    "earnest money",
    "bid security",
)


class InvalidationEngine:
    """Determines whether new docs/version changes require targeted or global invalidation."""

    @staticmethod
    def is_global_scope_amendment(
        *,
        new_docs: list[CanonicalDocument],
        amendment_instructions: list[AmendmentInstruction],
        precedence_changed: bool = False,
    ) -> tuple[bool, list[str]]:
        reasons: list[str] = []
        if precedence_changed:
            reasons.append("global_document_precedence_changed")

        for doc in new_docs:
            if doc.document_role in {
                DocumentRole.CORRIGENDUM,
                DocumentRole.ADDENDUM,
                DocumentRole.CLARIFICATION_RESPONSE,
                DocumentRole.COMMERCIAL_TERMS,
                DocumentRole.GENERAL_TERMS,
            }:
                if not amendment_instructions:
                    # Corrigendum with no parsed entity-specific target could override broad tender sections!
                    reasons.append(f"broad_amendment_doc:{doc.original_filename}")

        for ins in amendment_instructions:
            low = ins.original_wording.lower()
            if (
                ins.is_global_scope
                or not ins.target_equipment_tags
                or any(m in low for m in _GLOBAL_AMENDMENT_MARKERS)
            ):
                reasons.append(f"global_or_unscoped_amendment:{ins.amendment_id}")

        return (len(reasons) > 0, list(dict.fromkeys(reasons)))

    @classmethod
    def compute_and_apply_invalidation(
        cls,
        *,
        workspace_id: str,
        changed_doc_ids: set[str],
        new_docs: list[CanonicalDocument],
        amendment_instructions: list[AmendmentInstruction],
        dep_index: HyperCoreDependencyIndex,
        cache_store: HyperCoreCacheStore,
        task_graph: TaskDependencyGraph | None = None,
        precedence_changed: bool = False,
        version_bump_namespaces: list[CacheNamespace] | None = None,
    ) -> InvalidationScopeResult:
        is_global, reasons = cls.is_global_scope_amendment(
            new_docs=new_docs,
            amendment_instructions=amendment_instructions,
            precedence_changed=precedence_changed,
        )
        req_ids, comm_ids, ent_ids = dep_index.affected_requirements_for_documents(
            changed_doc_ids,
            include_global_scope=is_global,
        )

        # Collect downstream DAG nodes tied to impacted requirements or entities
        seed_tasks: set[str] = set()
        for obj_id in (*changed_doc_ids, *req_ids, *comm_ids, *ent_ids):
            seed_tasks.update(dep_index.downstream_nodes_by_source.get(obj_id, set()))

        if task_graph is not None:
            invalid_tasks = task_graph.affected_descendants(seed_tasks)
            if is_global and not invalid_tasks:
                invalid_tasks = [n.task_id for n in task_graph.all_nodes() if "ingest" not in n.stage_name]
        else:
            invalid_tasks = sorted(seed_tasks)

        ns_to_clear: list[CacheNamespace] = list(version_bump_namespaces or [])
        if is_global:
            for ns in ("ai_outputs", "entity_matching", "engineering_proofs", "semantic_verification"):
                if ns not in ns_to_clear:
                    ns_to_clear.append(ns)
        elif changed_doc_ids:
            for ns in ("engineering_proofs", "semantic_verification", "entity_matching"):
                if ns not in ns_to_clear:
                    ns_to_clear.append(ns)

        removed = 0
        for ns in ns_to_clear:
            removed += cache_store.invalidate_namespace(workspace_id=workspace_id, namespace=ns)

        return InvalidationScopeResult(
            global_invalidation=is_global,
            reasons=reasons or ["localized_document_change"],
            invalidated_document_ids=sorted(changed_doc_ids),
            invalidated_requirement_ids=sorted(req_ids),
            invalidated_commercial_ids=sorted(comm_ids),
            invalidated_entity_ids=sorted(ent_ids),
            invalidated_task_ids=invalid_tasks,
            invalidated_cache_namespaces=ns_to_clear,
            cache_entries_removed=removed,
        )
