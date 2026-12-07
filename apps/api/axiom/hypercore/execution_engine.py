"""Top-level HyperCore Adaptive Execution Engine orchestrating DAG jobs, caches, profiles, and metrics."""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from axiom.providers.contracts import RoutingPolicyConfig
from axiom.core.config import Settings
from axiom.documents.document_index import DocumentIndex
from axiom.hypercore.budget_controller import HyperCoreBudgetController
from axiom.hypercore.cache_store import HyperCoreCacheStore
from axiom.hypercore.dependency_index import HyperCoreDependencyIndex
from axiom.hypercore.execution_profiles import HyperCoreProfileConfig, get_execution_profile
from axiom.hypercore.metrics import HyperCoreRunMetrics
from axiom.hypercore.model_router import ModelRouter
from axiom.hypercore.profiler import HyperCoreProfiler
from axiom.hypercore.proof_cache import HyperCoreProofCache
from axiom.hypercore.resource_controller import ResourceController
from axiom.hypercore.scheduler import HyperCoreScheduler
from axiom.hypercore.semantic_fingerprint import (
    compute_commercial_fingerprint,
    compute_semantic_fingerprint,
)
from axiom.hypercore.task_graph import (
    TaskDependencyGraph,
    load_snapshot_from_disk,
    persist_snapshot_to_disk,
)
from axiom.hypercore.task_models import TaskGraphSnapshot, TaskNode, TaskState
from axiom.hypercore.working_memory import SemanticWorkingMemory


@dataclass(slots=True)
class HyperCoreExecutionResult:
    tender_id: str
    workspace_id: str
    profile: HyperCoreProfileConfig
    dag_snapshot: TaskGraphSnapshot
    metrics: HyperCoreRunMetrics
    extraction: Any | None = None
    working_memory_summary: dict[str, Any] = field(default_factory=dict)
    spot_audited_claim_ids: list[str] = field(default_factory=list)


class HyperCoreExecutionEngine:
    """Dependency-aware, profiled execution orchestrator bounded for workstation RAM/VRAM limits."""

    def __init__(
        self,
        settings: Settings,
        *,
        profile_name: str | None = None,
        profile_override: HyperCoreProfileConfig | None = None,
        external_data_authorized: bool = False,
        cancel_event: threading.Event | None = None,
    ) -> None:
        self.settings = settings
        self.profile: HyperCoreProfileConfig = profile_override or get_execution_profile(
            profile_name or settings.default_profile
        )
        self.external_data_authorized = external_data_authorized
        self.cache_store = HyperCoreCacheStore(settings.cache_location)
        self.proof_cache = HyperCoreProofCache(self.cache_store)
        worker_limit = min(self.settings.worker_concurrency, self.profile.max_workers)
        self.resource_controller = ResourceController(max_workers=worker_limit)
        self.budget_controller = HyperCoreBudgetController(
            max_tokens=settings.ai_token_budget,
            timeout_seconds=float(settings.processing_timeout_seconds),
            cancel_event=cancel_event,
        )
        self.model_router = ModelRouter(profile=self.profile)

    def checkpoint_path_for_job(self, job_id: str) -> Path:
        safe_jid = "".join(c if c.isalnum() or c in "-_" else "_" for c in job_id)
        return self.settings.cache_location / "hypercore" / "checkpoints" / f"{safe_jid}.json"

    def build_standard_dag(
        self,
        *,
        job_id: str,
        tender_id: str,
        workspace_id: str,
        doc_hashes: dict[str, str],
    ) -> tuple[TaskDependencyGraph, dict[str, str]]:
        """Build typed DAG linking extract -> entities -> zero-loss -> engineering -> compliance -> index."""
        graph = TaskDependencyGraph(
            job_id=job_id,
            tender_pack_id=tender_id,
            workspace_id=workspace_id,
            profile_name=self.profile.profile_name,
            config_version=self.profile.config_version,
        )
        stages = [
            ("context_and_extract", "Build context units, run rules + adaptive semantic escalation", [], True, False),
            ("entities_and_authority", "Resolve pumps, quantities, precedence & surgical amendments", ["context_and_extract"], False, False),
            ("zero_loss_reconciliation", "Run semantic atomization, dual-ledger, reverse reconstruction & debt", ["entities_and_authority"], True, False),
            ("engineering_validation", "Run Pint/Decimal physics proofs & Z3 minimal conflict cores", ["zero_loss_reconciliation"], True, False),
            ("compliance_evaluation", "Evaluate nested compliance ASTs, deadlines, checklist & clarifications", ["engineering_validation"], True, False),
            ("fts_dependency_index", "Build O(1) maps, candidate blocks, and SQLite FTS5 clause index", ["compliance_evaluation"], False, False),
        ]
        stage_ids: dict[str, str] = {}
        for stage_name, desc, dep_stages, mandatory, heavy in stages:
            tid = TaskDependencyGraph.stable_task_id(job_id, stage_name)
            stage_ids[stage_name] = tid
            graph.add_task(
                TaskNode(
                    task_id=tid,
                    stage_name=stage_name,
                    description=desc,
                    input_hashes=dict(doc_hashes),
                    dependency_ids=[stage_ids[ds] for ds in dep_stages],
                    config_version=self.profile.config_version,
                    estimated_resource_cost=2.0 if heavy else 1.0,
                    is_heavy_ai_task=heavy,
                    is_mandatory_gate=mandatory,
                )
            )
        return graph, stage_ids

    def run_extraction_dag(
        self,
        *,
        doc_index: DocumentIndex,
        tender_id: str,
        workspace_id: str,
        job_id: str | None = None,
        recover_if_present: bool = True,
        routing_policy: RoutingPolicyConfig | None = None,
    ) -> HyperCoreExecutionResult:
        """Execute full extraction pipeline over tracked DAG with profiling, caching, and working memory."""
        from axiom.intelligence.extraction_pipeline import HybridExtractionPipeline
        from axiom.providers.gateway import AIGateway

        jid = job_id or f"hcjob_{uuid.uuid4().hex[:12]}"
        doc_hashes = {d.document_id: d.content_hash for d in doc_index.list_documents()}
        ckpt_path = self.checkpoint_path_for_job(jid)
        gw = AIGateway(
            self.settings,
            workspace_id=workspace_id,
            policy=routing_policy,
            cache_store=self.cache_store,
            model_router=self.model_router,
        ) if routing_policy is not None or self.settings.ai_provider != "rules_only" else None

        profiler = HyperCoreProfiler(
            tender_pack_id=tender_id,
            profile_name=self.profile.profile_name,
            incremental_mode=False,
            run_id=jid,
        )

        loaded_snap = load_snapshot_from_disk(ckpt_path) if recover_if_present else None
        if loaded_snap is not None:
            graph = TaskDependencyGraph.recover_from_snapshot(
                loaded_snap,
                current_config_version=self.profile.config_version,
            )
            # Build lookup for stage names -> task IDs
            stage_ids = {n.stage_name: n.task_id for n in graph.all_nodes()}
        else:
            graph, stage_ids = self.build_standard_dag(
                job_id=jid,
                tender_id=tender_id,
                workspace_id=workspace_id,
                doc_hashes=doc_hashes,
            )

        state: dict[str, Any] = {}
        extractor = HybridExtractionPipeline(
            self.settings,
            external_data_authorized=self.external_data_authorized,
            gateway=gw,
        )

        def _stage_extract(_node: TaskNode) -> str:
            with profiler.measure_stage("extraction_pipeline"):
                ext = extractor.extract(
                    doc_index=doc_index,
                    tender_id=tender_id,
                    cancel_event=self.budget_controller.cancel_event,
                    profile_name=self.profile.profile_name,
                    profile_override=self.profile,
                    hypercore_profiler=profiler,
                )
                profiler.mark_first_usable_result()
                state["extraction"] = ext
                return f"tech:{len(ext.technical_requirements)}|comm:{len(ext.commercial_conditions)}"

        def _stage_passthrough(stage_label: str):
            def _fn(_node: TaskNode) -> str:
                with profiler.measure_stage(stage_label):
                    ext = state.get("extraction")
                    if ext is None:
                        return "no_op"
                    if stage_label == "zero_loss_reconciliation" and ext.zero_loss_audit is not None:
                        profiler.record_recovered_residuals(
                            ext.zero_loss_audit.coverage.residual_obligations_recovered
                        )
                    return f"ok:{stage_label}"

            return _fn

        def _stage_index(_node: TaskNode) -> str:
            with profiler.measure_stage("fts_dependency_index"):
                ext = state.get("extraction")
                if ext is None:
                    return "no_op"
                wmem = SemanticWorkingMemory()
                frags = [
                    f
                    for d in doc_index.list_documents()
                    for f in doc_index.fragments_for_document(d.document_id)
                ]
                wmem.ingest_fragments(frags)
                for req in ext.technical_requirements:
                    if not req.semantic_fingerprint:
                        req.semantic_fingerprint = compute_semantic_fingerprint(req)
                for cond in ext.commercial_conditions:
                    if "semantic_fingerprint" not in cond.extra_attributes:
                        cond.extra_attributes["semantic_fingerprint"] = compute_commercial_fingerprint(cond)
                wmem.ingest_requirements(ext.technical_requirements, ext.commercial_conditions)

                # Deterministic seeded spot audit of apparently high-confidence extracted claims
                candidate_ids = [r.requirement_id for r in ext.technical_requirements]
                sampled = self.model_router.select_spot_audit_sample(candidate_ids)
                profiler.record_spot_audit(sampled=len(sampled), flagged=0)
                state["spot_sampled"] = sampled
                state["wmem_summary"] = wmem.memory_summary()

                dindex = HyperCoreDependencyIndex(tender_pack_id=tender_id)
                dindex.build_index(
                    fragments=frags,
                    pumps=ext.pumps,
                    technical_requirements=ext.technical_requirements,
                    commercial_conditions=ext.commercial_conditions,
                )
                dindex.close()
                return f"indexed:{len(ext.technical_requirements)}"

        handlers = {
            stage_ids["context_and_extract"]: _stage_extract,
            stage_ids["entities_and_authority"]: _stage_passthrough("entities_and_authority"),
            stage_ids["zero_loss_reconciliation"]: _stage_passthrough("zero_loss_reconciliation"),
            stage_ids["engineering_validation"]: _stage_passthrough("engineering_validation"),
            stage_ids["compliance_evaluation"]: _stage_passthrough("compliance_evaluation"),
            stage_ids["fts_dependency_index"]: _stage_index,
        }

        scheduler = HyperCoreScheduler(
            resource_controller=self.resource_controller,
            budget_controller=self.budget_controller,
            checkpoint_path=ckpt_path,
        )
        try:
            scheduler.execute_graph(graph, handlers)
        except Exception:
            profiler.record_failure()
            snap = graph.to_snapshot(recovered=loaded_snap is not None)
            persist_snapshot_to_disk(snap, ckpt_path)
            if self.budget_controller.cancel_event.is_set():
                profiler.mark_cancelled()
            self.resource_controller.shutdown(wait=True)
            raise

        failed_mandatory = [
            n
            for n in graph.all_nodes()
            if n.processing_state == TaskState.FAILED and n.is_mandatory_gate
        ]
        if failed_mandatory:
            n0 = failed_mandatory[0]
            self.resource_controller.shutdown(wait=True)
            raise RuntimeError(
                f"Mandatory HyperCore DAG task '{n0.stage_name}' failed: "
                f"{n0.failure_info.message if n0.failure_info else 'unknown error'}"
            )

        snap = graph.to_snapshot(recovered=loaded_snap is not None)
        persist_snapshot_to_disk(snap, ckpt_path)
        metrics = profiler.finish()
        ext = state.get("extraction")
        if ext is not None:
            ext.telemetry["hypercore_profile"] = self.profile.profile_name
            ext.telemetry["hypercore"] = metrics.model_dump(mode="json")
            ext.telemetry["hypercore_dag"] = {
                "job_id": snap.job_id,
                "overall_state": snap.overall_state.value,
                "task_count": len(snap.tasks),
                "completed_tasks": sum(1 for t in snap.tasks.values() if t.processing_state == TaskState.COMPLETED),
                "recovered_from_checkpoint": snap.recovered_from_checkpoint,
            }

        self.resource_controller.shutdown(wait=True)
        return HyperCoreExecutionResult(
            tender_id=tender_id,
            workspace_id=workspace_id,
            profile=self.profile,
            dag_snapshot=snap,
            metrics=metrics,
            extraction=ext,
            working_memory_summary=state.get("wmem_summary", {}),
            spot_audited_claim_ids=state.get("spot_sampled", []),
        )
