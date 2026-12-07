"""9-step incremental tender recompilation engine reusing untouched cached work cleanly."""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from axiom.authority import (
    PrecedenceGraph,
    apply_amendments,
    build_effective_view_at_revision,
    build_revision_checkpoints,
    discover_document_authority,
    parse_amendment_instructions,
    resolve_competing_evidence,
)
from axiom.compliance import build_compliance_report
from axiom.core.config import Settings
from axiom.documents.document_index import DocumentIndex
from axiom.documents.models import CanonicalDocument, DocumentProcessingStatus
from axiom.engineering.validation_pipeline import run_engineering_validation
from axiom.entities import (
    GraphEdgeRecord,
    PumpEntityModel,
    RelationType,
    TenderRelationshipGraph,
    build_pump_registry,
    normalize_equipment_name,
    normalize_tag,
    resolve_cross_references,
)
from axiom.hypercore.budget_controller import HyperCoreBudgetController
from axiom.hypercore.cache_keys import build_structured_fragments_cache_key
from axiom.hypercore.cache_store import HyperCoreCacheStore
from axiom.hypercore.dependency_index import HyperCoreDependencyIndex
from axiom.hypercore.execution_profiles import HyperCoreProfileConfig, get_execution_profile
from axiom.hypercore.invalidation import InvalidationEngine, InvalidationScopeResult
from axiom.hypercore.metrics import HyperCoreRunMetrics
from axiom.hypercore.profiler import HyperCoreProfiler
from axiom.hypercore.proof_cache import HyperCoreProofCache
from axiom.hypercore.semantic_fingerprint import (
    compute_commercial_fingerprint,
    compute_semantic_fingerprint,
)
from axiom.hypercore.working_memory import SemanticWorkingMemory
from axiom.persistence.models import Document, TenderPack
from axiom.requirements.models import ParameterRegistry
from axiom.requirements.statuses import EffectiveState, MissingDataExplanation, ResolutionStatus
from axiom.zero_loss.investigation_loop import run_investigation_loop


@dataclass(slots=True)
class FingerprintDiffSummary:
    added_fingerprints: list[str] = field(default_factory=list)
    removed_fingerprints: list[str] = field(default_factory=list)
    unchanged_fingerprints: list[str] = field(default_factory=list)


@dataclass(slots=True)
class IncrementalCompileResult:
    extraction: Any  # PackExtractionResult
    document_index: DocumentIndex
    invalidation: InvalidationScopeResult
    fingerprint_diffs: FingerprintDiffSummary
    changed_document_ids: list[str]
    unchanged_document_ids: list[str]
    metrics: HyperCoreRunMetrics


def _add_doc_with_frags(idx: DocumentIndex, doc: CanonicalDocument, frags: list[Any]) -> None:
    idx.add_document(doc)
    for f in frags:
        idx.add_fragment(f)


def _merge_doc_indexes(
    *,
    prior_doc_index: DocumentIndex | None,
    new_doc_index: DocumentIndex,
    changed_doc_ids: set[str],
    all_target_doc_ids: set[str],
) -> DocumentIndex:
    merged = DocumentIndex()
    if prior_doc_index is not None:
        for doc in prior_doc_index.list_documents():
            if doc.document_id in all_target_doc_ids and doc.document_id not in changed_doc_ids:
                _add_doc_with_frags(merged, doc, prior_doc_index.fragments_for_document(doc.document_id))
    for doc in new_doc_index.list_documents():
        if doc.document_id in all_target_doc_ids and (
            doc.document_id in changed_doc_ids or merged.get_document(doc.document_id) is None
        ):
            _add_doc_with_frags(merged, doc, new_doc_index.fragments_for_document(doc.document_id))
    return merged


def compile_incremental_tender(
    *,
    settings: Settings,
    session: Session | None,
    pack: TenderPack | None,
    all_db_documents: list[Document] | None = None,
    prior_doc_index: DocumentIndex | None = None,
    prior_extraction: Any | None = None,
    updated_doc_index: DocumentIndex | None = None,
    tender_id: str,
    workspace_id: str,
    profile_name: str = "balanced",
    external_data_authorized: bool = False,
    cache_store: HyperCoreCacheStore | None = None,
    cancel_event: threading.Event | None = None,
) -> IncrementalCompileResult:
    """Execute 9-step incremental compilation preserving untouched caches while ensuring full parity."""
    from axiom.ingestion import IngestionPipeline
    from axiom.intelligence.chunk_builder import build_context_units
    from axiom.intelligence.extraction_contracts import (
        ExtractionTaskAudit,
        PackExtractionResult,
        VerifiedClaimIssue,
    )
    from axiom.intelligence.extraction_verifier import verify_extracted_claims
    from axiom.intelligence.semantic_extractor import run_semantic_escalation
    from axiom.intelligence.structured_extractor import run_deterministic_extraction

    profile: HyperCoreProfileConfig = get_execution_profile(profile_name)
    profiler = HyperCoreProfiler(
        tender_pack_id=tender_id,
        profile_name=profile.profile_name,
        incremental_mode=True,
    )
    budget = HyperCoreBudgetController(
        max_tokens=settings.ai_token_budget,
        timeout_seconds=float(settings.processing_timeout_seconds),
        cancel_event=cancel_event,
    )
    cstore = cache_store or HyperCoreCacheStore(settings.cache_location)
    proof_cache = HyperCoreProofCache(cstore)

    # Step 1: Hash & ingest only new or changed content
    with profiler.measure_stage("incremental_hash_and_ingest"):
        changed_doc_ids: set[str] = set()
        unchanged_doc_ids: set[str] = set()

        if updated_doc_index is None and session is not None and pack is not None and all_db_documents is not None:
            prior_hashes = (
                {d.document_id: d.content_hash for d in prior_doc_index.list_documents()}
                if prior_doc_index is not None
                else {}
            )
            to_ingest: list[Document] = []
            for d in all_db_documents:
                if d.id not in prior_hashes or prior_hashes[d.id] != d.sha256:
                    changed_doc_ids.add(d.id)
                    to_ingest.append(d)
                else:
                    unchanged_doc_ids.add(d.id)

            profiler.record_reused_docs(len(unchanged_doc_ids))
            if to_ingest:
                ing_res = IngestionPipeline(settings).run_for_tender_pack(
                    session,
                    pack,
                    to_ingest,
                    profile=profile.profile_name,
                    trigger_type="amendment",
                )
                new_part_index = ing_res.document_index
            else:
                new_part_index = DocumentIndex()
            merged_doc_index = _merge_doc_indexes(
                prior_doc_index=prior_doc_index,
                new_doc_index=new_part_index,
                changed_doc_ids=changed_doc_ids,
                all_target_doc_ids={d.id for d in all_db_documents},
            )
        elif updated_doc_index is not None:
            merged_doc_index = updated_doc_index
            prior_hashes = (
                {d.document_id: d.content_hash for d in prior_doc_index.list_documents()}
                if prior_doc_index is not None
                else {}
            )
            for d in merged_doc_index.list_documents():
                if d.document_id not in prior_hashes or prior_hashes[d.document_id] != d.content_hash:
                    changed_doc_ids.add(d.document_id)
                else:
                    unchanged_doc_ids.add(d.document_id)
            profiler.record_reused_docs(len(unchanged_doc_ids))
        else:
            merged_doc_index = prior_doc_index or DocumentIndex()

    budget.check_active(stage_name="incremental_dependency_index")

    # Step 2: Identify potentially affected entities & requirements from prior state
    with profiler.measure_stage("dependency_index_and_invalidation"):
        dep_index = HyperCoreDependencyIndex(tender_pack_id=tender_id)
        if prior_extraction is not None and prior_doc_index is not None:
            prior_frags = [
                f
                for d in prior_doc_index.list_documents()
                for f in prior_doc_index.fragments_for_document(d.document_id)
            ]
            dep_index.build_index(
                fragments=prior_frags,
                pumps=list(prior_extraction.pumps),
                technical_requirements=list(prior_extraction.technical_requirements),
                commercial_conditions=list(prior_extraction.commercial_conditions),
            )

        # Step 3: Evaluate amendment scope and authority
        prior_auth = discover_document_authority(prior_doc_index) if prior_doc_index is not None else None
        prior_rules_sig = (
            {(r.higher_role.value, r.lower_role.value) for r in prior_auth.rules}
            if prior_auth is not None
            else set()
        )
        prior_ranks = (
            {d.document_id: d.revision_metadata.authority_rank for d in prior_doc_index.list_documents()}
            if prior_doc_index is not None
            else {}
        )
        auth_discovery = discover_document_authority(merged_doc_index)
        new_ranks = {d.document_id: d.revision_metadata.authority_rank for d in merged_doc_index.list_documents()}
        new_rules_sig = {(r.higher_role.value, r.lower_role.value) for r in auth_discovery.rules}
        precedence_changed = (
            (prior_auth is not None and new_rules_sig != prior_rules_sig)
            or any(
                prior_ranks.get(did) != new_ranks.get(did)
                for did in set(prior_ranks) & set(new_ranks)
            )
        )
        prec_graph = PrecedenceGraph.from_discovery(auth_discovery)
        amend_instructions = parse_amendment_instructions(merged_doc_index)
        new_amend_instructions = [
            ins for ins in amend_instructions if ins.source_document_id in changed_doc_ids
        ]
        new_canonical_docs = [
            d for d in merged_doc_index.list_documents() if d.document_id in changed_doc_ids
        ]

        # Step 5: Invalidate affected dependency nodes & cache namespaces cleanly
        invalidation = InvalidationEngine.compute_and_apply_invalidation(
            workspace_id=workspace_id,
            changed_doc_ids=changed_doc_ids,
            new_docs=new_canonical_docs,
            amendment_instructions=new_amend_instructions,
            dep_index=dep_index,
            cache_store=cstore,
            precedence_changed=precedence_changed,
        )
        profiler.record_affected_nodes(
            len(invalidation.invalidated_requirement_ids)
            + len(invalidation.invalidated_commercial_ids)
            + len(invalidation.invalidated_entity_ids)
        )

    budget.check_active(stage_name="incremental_extraction")

    # Step 6 & 8: Recompute dirty docs / reuse cached structured extractions for untouched docs!
    registry = ParameterRegistry()
    resolved_refs = resolve_cross_references(merged_doc_index)
    all_units = build_context_units(merged_doc_index, ref_index=resolved_refs)
    units_by_doc: dict[str, list[Any]] = {}
    for unit in all_units:
        units_by_doc.setdefault(unit.document_id, []).append(unit)

    det_tech: list[Any] = []
    det_comm: list[Any] = []
    task_audits: list[ExtractionTaskAudit] = []

    with profiler.measure_stage("structured_extraction_incremental"):
        for doc in merged_doc_index.list_documents():
            doc_units = units_by_doc.get(doc.document_id, [])
            frag_key = build_structured_fragments_cache_key(
                workspace_id=workspace_id,
                tender_id=tender_id,
                doc_content_hash=doc.content_hash,
                profile_name=profile.profile_name,
                doc_units=doc_units,
            )
            cached_frag_out = (
                cstore.get(
                    workspace_id=workspace_id,
                    namespace="structured_fragments",
                    cache_key=frag_key,
                )
                if doc.document_id not in changed_doc_ids and not invalidation.global_invalidation
                else None
            )
            if isinstance(cached_frag_out, dict):
                profiler.record_cache_hit("structured_fragments")
                from axiom.compliance.models import CommercialConditionModel
                from axiom.requirements.models import TechnicalRequirementIR

                doc_tech = [
                    TechnicalRequirementIR.model_validate(r)
                    for r in cached_frag_out.get("technical", [])
                ]
                doc_comm = [
                    CommercialConditionModel.model_validate(c)
                    for c in cached_frag_out.get("commercial", [])
                ]
                escalated_ids = set(cached_frag_out.get("escalated_unit_ids", []))
                reasons_map = dict(cached_frag_out.get("escalation_reasons_by_unit", {}))
                for du in doc_units:
                    if du.unit_id in escalated_ids:
                        du.needs_semantic_escalation = True
                        du.escalation_reasons = list(reasons_map.get(du.unit_id, []))
                # Rebind document_id safely inside current tender
                det_tech.extend(doc_tech)
                det_comm.extend(doc_comm)
                task_audits.append(
                    ExtractionTaskAudit(
                        task_name=f"cached_structured:{doc.original_filename}",
                        mode="deterministic_rules",
                        context_unit_id=doc.document_id,
                        source_fragment_ids=[f.fragment_id for u in doc_units for f in u.fragments],
                        items_extracted=len(doc_tech) + len(doc_comm),
                        provider_used="hypercore_cache",
                        notes="Reused cached structured extraction for unchanged document.",
                    )
                )
            else:
                profiler.record_cache_miss("structured_fragments")
                sub_out = run_deterministic_extraction(doc_units, tender_id=tender_id, registry=registry)
                det_tech.extend(sub_out.technical_requirements)
                det_comm.extend(sub_out.commercial_conditions)
                task_audits.extend(sub_out.task_audits)
                cstore.put(
                    workspace_id=workspace_id,
                    namespace="structured_fragments",
                    cache_key=frag_key,
                    payload={
                        "technical": [r.model_dump(mode="json") for r in sub_out.technical_requirements],
                        "commercial": [c.model_dump(mode="json") for c in sub_out.commercial_conditions],
                        "escalated_unit_ids": [u.unit_id for u in doc_units if u.needs_semantic_escalation],
                        "escalation_reasons_by_unit": {
                            u.unit_id: list(u.escalation_reasons)
                            for u in doc_units
                            if u.needs_semantic_escalation
                        },
                    },
                    status="ok",
                )

    profiler.mark_first_usable_result()

    # Semantic AI escalation bounded by profile config via unified AIGateway
    from axiom.hypercore.model_router import ModelRouter
    from axiom.providers.gateway import AIGateway, load_saved_routing_policy

    policy = load_saved_routing_policy(session, workspace_id=workspace_id)
    gw = AIGateway(
        settings,
        workspace_id=workspace_id,
        policy=policy,
        cache_store=cache_store,
        model_router=ModelRouter(profile=profile),
    ) if policy is not None or settings.ai_provider != "rules_only" else None
    with profiler.measure_stage("semantic_escalation"):
        if profile.enable_semantic_escalation and gw is not None:
            sem_out = run_semantic_escalation(
                all_units,
                max_units=profile.max_semantic_units if profile.enable_adaptive_routing else None,
                doc_index=merged_doc_index,
                tender_id=tender_id,
                registry=registry,
                provider=None,
                budget_tracker=budget.token_tracker,
                external_data_authorized=external_data_authorized,
                timeout_seconds=budget.remaining_seconds,
                cancel_event=cancel_event,
                gateway=gw,
                workspace_id=workspace_id,
                settings=settings,
            )
            profiler.record_ai_usage(
                requests=budget.token_tracker.calls_made,
                tokens=budget.token_tracker.used_tokens,
            )
        else:
            from axiom.intelligence.semantic_extractor import SemanticEscalationResult

            sem_out = SemanticEscalationResult()

    with profiler.measure_stage("entities_and_authority_reconciliation"):
        pump_reg = build_pump_registry(merged_doc_index, tender_id=tender_id)
        pumps = list(pump_reg.pumps)
        pump_lookup: dict[str, PumpEntityModel] = dict(pump_reg.lookup_by_alias)
        all_tech = [*det_tech, *sem_out.technical_requirements]
        for req in all_tech:
            if req.associated_pump_id:
                ent = (
                    pump_lookup.get(req.associated_pump_id)
                    or pump_lookup.get(normalize_tag(req.associated_pump_id))
                    or pump_lookup.get(normalize_equipment_name(req.associated_pump_id))
                )
                if ent is not None:
                    req.associated_pump_id = ent.pump_id
                    if req.requirement_id not in ent.associated_requirement_ids:
                        ent.associated_requirement_ids.append(req.requirement_id)
                else:
                    if any(ev.extraction_method.value == "ai_structured" for ev in req.evidence_references):
                        req.resolution_status = ResolutionStatus.UNRESOLVED
                        req.effective_state = EffectiveState.TENTATIVE
                        sem_out.claim_issues.append(VerifiedClaimIssue(
                            claim_type="technical", parameter_or_category=req.canonical_parameter_name,
                            source_fragment_id=req.evidence_references[0].source_fragment_id,
                            reason="Semantic pump identity lacks independent entity evidence.",
                            quoted_excerpt=req.evidence_references[0].exact_supporting_text,
                        ))
                        continue
                    req.associated_pump_id = None
                    req.project_scope = "project_wide"

        by_pump_id = {p.pump_id: p for p in pumps}
        by_pump_id.update(pump_lookup)
        all_comm = [*det_comm, *sem_out.commercial_conditions]
        verified = verify_extracted_claims(
            technical_claims=all_tech,
            commercial_claims=all_comm,
            doc_index=merged_doc_index,
            pumps_by_key=by_pump_id,
        )
        verified.unresolved_or_rejected.extend(sem_out.claim_issues)

        # Compute full canonical semantic fingerprints cleanly before amendments & zero-loss
        for req in verified.accepted_technical:
            req.semantic_fingerprint = compute_semantic_fingerprint(req)
        for cond in verified.accepted_commercial:
            cond.extra_attributes["semantic_fingerprint"] = compute_commercial_fingerprint(cond)

        amend_res = apply_amendments(
            amend_instructions,
            technical_requirements=verified.accepted_technical,
            commercial_conditions=verified.accepted_commercial,
            pumps=pumps,
            doc_index=merged_doc_index,
            tender_id=tender_id,
        )
        conflict_res = resolve_competing_evidence(
            technical_requirements=verified.accepted_technical,
            commercial_conditions=verified.accepted_commercial,
            precedence_graph=prec_graph,
            authority_discovery=auth_discovery,
            doc_index=merged_doc_index,
        )

    # Step 4: Compare normalized semantic fingerprints against prior compilation
    prior_fps = (
        {compute_semantic_fingerprint(r) for r in prior_extraction.technical_requirements}
        if prior_extraction is not None
        else set()
    )
    current_fps = {compute_semantic_fingerprint(r) for r in verified.accepted_technical}
    fp_diffs = FingerprintDiffSummary(
        added_fingerprints=sorted(current_fps - prior_fps),
        removed_fingerprints=sorted(prior_fps - current_fps),
        unchanged_fingerprints=sorted(current_fps & prior_fps),
    )

    # Step 7: Reconcile source & requirement ledgers (enforcing Zero-Loss across all modes)
    with profiler.measure_stage("zero_loss_reconciliation"):
        zero_loss_audit = run_investigation_loop(
            doc_index=merged_doc_index,
            technical_requirements=verified.accepted_technical,
            commercial_conditions=verified.accepted_commercial,
            pumps=pumps,
            identity_findings=pump_reg.ambiguity_findings,
            tender_id=tender_id,
            registry=registry,
            cancel_event=cancel_event,
            max_iterations=profile.max_investigation_iterations,
        )
        profiler.record_recovered_residuals(zero_loss_audit.coverage.residual_obligations_recovered)
        for rej in [r for r in verified.accepted_technical if r.effective_state == EffectiveState.EXCLUDED]:
            verified.unresolved_or_rejected.append(
                VerifiedClaimIssue(
                    claim_type="technical",
                    parameter_or_category=rej.canonical_parameter_name,
                    source_fragment_id=rej.evidence_references[0].source_fragment_id if rej.evidence_references else "",
                    reason="Rejected by Zero-Loss double-entry reconciliation.",
                    quoted_excerpt=rej.original_wording[:200],
                )
            )
        verified.accepted_technical = [
            r for r in verified.accepted_technical if r.effective_state != EffectiveState.EXCLUDED
        ]
        verified.accepted_commercial = [
            c for c in verified.accepted_commercial if c.effective_state != EffectiveState.EXCLUDED
        ]

    # Engineering proofs with HyperCoreProofCache check
    with profiler.measure_stage("engineering_validation"):
        proof_payload = {
            "tender_id": tender_id,
            "pump_sigs": [(p.pump_id, p.lifecycle_classification.value) for p in pumps],
            "req_fps": sorted(
                f"{r.requirement_id}:{compute_semantic_fingerprint(r)}:{r.effective_state.value}"
                for r in verified.accepted_technical
            ),
        }
        cached_eng = proof_cache.get_engineering_report(
            workspace_id=workspace_id,
            payload=proof_payload,
        )
        if cached_eng is not None:
            profiler.record_cache_hit("engineering_proofs")
            engineering_report = cached_eng
        else:
            profiler.record_cache_miss("engineering_proofs")
            engineering_report = run_engineering_validation(
                tender_id=tender_id,
                pumps=pumps,
                quantities_by_pump=pump_reg.quantities_by_pump,
                technical_requirements=verified.accepted_technical,
                commercial_conditions=verified.accepted_commercial,
            )
            proof_cache.put_engineering_report(
                workspace_id=workspace_id,
                payload=proof_payload,
                report=engineering_report,
            )

    # Compliance, graph, working memory & revision history (Step 9)
    with profiler.measure_stage("compliance_and_revisions"):
        all_docs_by_id = {d.document_id: d for d in merged_doc_index.list_documents()}
        all_frags_flat = [
            f
            for d in merged_doc_index.list_documents()
            for f in merged_doc_index.fragments_for_document(d.document_id)
        ]
        compliance_report = build_compliance_report(
            tender_id=tender_id,
            conditions=verified.accepted_commercial,
            requirements=verified.accepted_technical,
            documents_by_id=all_docs_by_id,
            fragments=all_frags_flat,
            profile=None,
            authority_conflicts=conflict_res.findings,
            engineering_report=engineering_report,
            zero_loss_audit=zero_loss_audit,
        )

        # Hydrate semantic working memory (compact view + safety check)
        wmem = SemanticWorkingMemory()
        wmem.ingest_fragments(all_frags_flat)
        wmem.ingest_requirements(verified.accepted_technical, verified.accepted_commercial)

        rel_graph = TenderRelationshipGraph()
        for doc in merged_doc_index.list_documents():
            for frag in merged_doc_index.fragments_for_document(doc.document_id):
                rel_graph.add_edge(
                    GraphEdgeRecord(
                        source_type="document",
                        source_id=doc.document_id,
                        target_type="fragment",
                        target_id=frag.fragment_id,
                        relation_type=RelationType.DOCUMENT_CONTAINS_FRAGMENT,
                    )
                )
        for edge in [*amend_res.applied_edges, *conflict_res.edges]:
            rel_graph.add_edge(edge)

        checkpoints = build_revision_checkpoints(
            technical_requirements=verified.accepted_technical,
            commercial_conditions=verified.accepted_commercial,
            doc_index=merged_doc_index,
        )
        effective_view = build_effective_view_at_revision(
            technical_requirements=verified.accepted_technical,
            commercial_conditions=verified.accepted_commercial,
            checkpoints=checkpoints,
            doc_index=merged_doc_index,
            graph=rel_graph,
        )

    dep_index.close()
    metrics = profiler.finish()

    extraction_out = PackExtractionResult(
        pumps=pumps,
        quantities_by_pump=pump_reg.quantities_by_pump,
        technical_requirements=verified.accepted_technical,
        commercial_conditions=verified.accepted_commercial,
        missing_records=[
            MissingDataExplanation(
                status=ResolutionStatus.NOT_STATED_AFTER_SEARCH,
                reason=f"Parameter checked across {len(all_docs_by_id)} document(s).",
                searched_document_ids=list(all_docs_by_id.keys()),
            )
        ]
        if any(d.processing_status == DocumentProcessingStatus.FAILED for d in all_docs_by_id.values())
        else [],
        rejected_or_unresolved=verified.unresolved_or_rejected,
        identity_findings=pump_reg.ambiguity_findings,
        authority_findings=conflict_res.findings,
        unresolved_reference_messages=[
            f"Unresolved {r.resolution_status.value} citation '{r.raw_citation}'."
            for r in resolved_refs.unresolved_references()
        ],
        revision_checkpoints=checkpoints,
        effective_view=effective_view,
        relationship_graph=rel_graph,
        zero_loss_audit=zero_loss_audit,
        engineering_report=engineering_report,
        compliance_report=compliance_report,
        task_audits=[*task_audits, *sem_out.task_audits],
        semantic_report=sem_out.report,
        telemetry={
            "hypercore_profile": profile.profile_name,
            "hypercore": metrics.model_dump(mode="json"),
            "working_memory": wmem.memory_summary(),
            "invalidation": invalidation.model_dump(mode="json"),
            "duration_ms": metrics.total_runtime_ms,
        },
    )

    return IncrementalCompileResult(
        extraction=extraction_out,
        document_index=merged_doc_index,
        invalidation=invalidation,
        fingerprint_diffs=fp_diffs,
        changed_document_ids=sorted(changed_doc_ids),
        unchanged_document_ids=sorted(unchanged_doc_ids),
        metrics=metrics,
    )
