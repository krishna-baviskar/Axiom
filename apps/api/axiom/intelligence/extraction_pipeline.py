"""Hybrid extraction pipeline combining deterministic rules, semantic AI, entity/authority compilation, and persistence."""

from __future__ import annotations

import threading
import time
import uuid
from datetime import datetime, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from axiom.authority import (
    apply_amendments,
    build_effective_view_at_revision,
    build_revision_checkpoints,
    discover_document_authority,
    parse_amendment_instructions,
    resolve_competing_evidence,
    PrecedenceGraph,
)
from axiom.core.config import Settings
from axiom.documents.document_index import DocumentIndex
from axiom.documents.models import DocumentProcessingStatus
from axiom.documents.reference_index import CrossReferenceKind, CrossReferenceStatus, ReferenceIndex
from axiom.entities import (
    GraphEdgeRecord,
    PumpEntityModel,
    PumpLifecycleClass,
    RelationType,
    TenderRelationshipGraph,
    build_pump_registry,
    normalize_equipment_name,
    normalize_tag,
    resolve_cross_references,
)
from axiom.intelligence.chunk_builder import build_context_units
from axiom.intelligence.extraction_contracts import (
    ExtractionTaskAudit,
    PackExtractionResult,
    VerifiedClaimIssue,
)
from axiom.intelligence.extraction_verifier import verify_extracted_claims
from axiom.intelligence.semantic_extractor import run_semantic_escalation
from axiom.intelligence.structured_extractor import run_deterministic_extraction
from axiom.persistence.models import (
    DocumentFragment,
    EvidenceReference,
    LedgerEntry,
    ProcessingEvent,
    ProcessingJob,
    PumpEntity,
    Requirement,
    RequirementRevision,
    TenderPack,
    ValidationFinding,
)
from axiom.providers.base import AIProvider
from axiom.providers.budget import TokenBudgetTracker
from axiom.providers.registry import ProviderRegistry
from axiom.requirements.models import ParameterRegistry
from axiom.requirements.statuses import DataOriginKind, EffectiveState, MissingDataExplanation, ResolutionStatus
from axiom.engineering.engineering_models import FindingCategory
from axiom.engineering.validation_pipeline import run_engineering_validation
from axiom.compliance import (
    ComplianceReportModel,
    build_compliance_report,
    parse_condition_ast,
)
from axiom.hypercore import (
    HyperCoreCacheStore,
    HyperCoreProfiler,
    HyperCoreProofCache,
    ModelRouter,
    SemanticWorkingMemory,
    build_structured_fragments_cache_key,
    compute_commercial_fingerprint,
    compute_semantic_fingerprint,
    get_execution_profile,
)
from axiom.zero_loss.investigation_loop import run_investigation_loop

_CORE_PUMP_PARAMS = (
    ("rated_flow", "Rated Flow"),
    ("differential_head", "Total Dynamic Head"),
    ("npsha", "NPSH Available"),
    ("fluid_type", "Fluid Type"),
    ("casing_material", "Casing Material"),
)


class HybridExtractionPipeline:
    """Runs extraction, entity/quantity resolution, authority compilation, and graph persistence."""

    def __init__(
        self,
        settings: Settings,
        *,
        provider: AIProvider | None = None,
        external_data_authorized: bool = False,
        gateway: object | None = None,
    ) -> None:
        self._settings = settings
        self._provider = provider if provider is not None else ProviderRegistry.resolve(settings)
        self._external_data_authorized = external_data_authorized
        self._gateway = gateway

    def extract(
        self,
        *,
        doc_index: DocumentIndex,
        tender_id: str,
        ref_index: ReferenceIndex | None = None,
        cancel_event: threading.Event | None = None,
        profile_name: str = "balanced",
        profile_override: object | None = None,
        hypercore_profiler: HyperCoreProfiler | None = None,
    ) -> PackExtractionResult:
        t0 = time.perf_counter()
        from axiom.hypercore.execution_profiles import HyperCoreProfileConfig

        prof_cfg = (
            profile_override
            if isinstance(profile_override, HyperCoreProfileConfig)
            else get_execution_profile(profile_name)
        )
        docs_list = doc_index.list_documents()
        workspace_id = docs_list[0].workspace_id if docs_list else f"ws_{tender_id}"
        owns_profiler = hypercore_profiler is None
        profiler = hypercore_profiler or HyperCoreProfiler(
            tender_pack_id=tender_id,
            profile_name=prof_cfg.profile_name,
        )
        cache_store = HyperCoreCacheStore(self._settings.cache_location)
        proof_cache = HyperCoreProofCache(cache_store)

        registry = ParameterRegistry()
        resolved_refs = ref_index or resolve_cross_references(doc_index)
        units = build_context_units(doc_index, ref_index=resolved_refs)

        with profiler.measure_stage("structured_extraction"):
            units_by_doc: dict[str, list] = {}
            for unit in units:
                units_by_doc.setdefault(unit.document_id, []).append(unit)
            det_tech_all = []
            det_comm_all = []
            det_audits_all = []
            for doc in docs_list:
                doc_units = units_by_doc.get(doc.document_id, [])
                frag_key = build_structured_fragments_cache_key(
                    workspace_id=workspace_id,
                    tender_id=tender_id,
                    doc_content_hash=doc.content_hash,
                    profile_name=prof_cfg.profile_name,
                    doc_units=doc_units,
                )
                cached_doc_ext = cache_store.get(
                    workspace_id=workspace_id,
                    namespace="structured_fragments",
                    cache_key=frag_key,
                )
                if isinstance(cached_doc_ext, dict):
                    from axiom.compliance.models import CommercialConditionModel
                    from axiom.requirements.models import TechnicalRequirementIR

                    profiler.record_cache_hit("structured_fragments")
                    c_tech = [TechnicalRequirementIR.model_validate(r) for r in cached_doc_ext.get("technical", [])]
                    c_comm = [CommercialConditionModel.model_validate(c) for c in cached_doc_ext.get("commercial", [])]
                    escalated_ids = set(cached_doc_ext.get("escalated_unit_ids", []))
                    reasons_map = dict(cached_doc_ext.get("escalation_reasons_by_unit", {}))
                    for du in doc_units:
                        if du.unit_id in escalated_ids:
                            du.needs_semantic_escalation = True
                            du.escalation_reasons = list(reasons_map.get(du.unit_id, []))
                    for tr in c_tech:
                        if is_custom := registry.get(tr.canonical_parameter_name) is None:
                            _ = is_custom
                            registry.register_custom_parameter(tr.canonical_parameter_name, category=tr.category)
                    det_tech_all.extend(c_tech)
                    det_comm_all.extend(c_comm)
                    det_audits_all.append(
                        ExtractionTaskAudit(
                            task_name=f"cached_structured:{doc.original_filename}",
                            mode="deterministic_rules",
                            context_unit_id=doc.document_id,
                            source_fragment_ids=[f.fragment_id for u in doc_units for f in u.fragments],
                            items_extracted=len(c_tech) + len(c_comm),
                            provider_used="hypercore_cache",
                            notes="Reused cached structured fragments.",
                        )
                    )
                else:
                    profiler.record_cache_miss("structured_fragments")
                    doc_det = run_deterministic_extraction(doc_units, tender_id=tender_id, registry=registry)
                    det_tech_all.extend(doc_det.technical_requirements)
                    det_comm_all.extend(doc_det.commercial_conditions)
                    det_audits_all.extend(doc_det.task_audits)
                    cache_store.put(
                        workspace_id=workspace_id,
                        namespace="structured_fragments",
                        cache_key=frag_key,
                        payload={
                            "technical": [r.model_dump(mode="json") for r in doc_det.technical_requirements],
                            "commercial": [c.model_dump(mode="json") for c in doc_det.commercial_conditions],
                            "escalated_unit_ids": [u.unit_id for u in doc_units if u.needs_semantic_escalation],
                            "escalation_reasons_by_unit": {
                                u.unit_id: list(u.escalation_reasons)
                                for u in doc_units
                                if u.needs_semantic_escalation
                            },
                        },
                        status="ok",
                    )

            from axiom.intelligence.structured_extractor import DeterministicExtractionOutput

            det_out = DeterministicExtractionOutput(
                technical_requirements=det_tech_all,
                commercial_conditions=det_comm_all,
                task_audits=det_audits_all,
            )
            profiler.mark_first_usable_result()

        budget_tracker = TokenBudgetTracker(self._settings.ai_token_budget)

        with profiler.measure_stage("semantic_escalation"):
            if prof_cfg.enable_semantic_escalation:
                from axiom.hypercore.model_router import ModelRouter as _HCModelRouter
                from axiom.providers.gateway import AIGateway

                selected_units = (
                    units[: prof_cfg.max_semantic_units]
                    if prof_cfg.enable_adaptive_routing
                    else units
                )
                gw = self._gateway
                if gw is None and self._provider is None and self._settings.ai_provider != "rules_only":
                    gw = AIGateway(
                        self._settings,
                        workspace_id=workspace_id,
                        cache_store=cache_store,
                        model_router=_HCModelRouter(profile=prof_cfg),
                    )
                sem_out = run_semantic_escalation(
                    selected_units,
                    doc_index=doc_index,
                    tender_id=tender_id,
                    registry=registry,
                    provider=self._provider,
                    budget_tracker=budget_tracker,
                    external_data_authorized=self._external_data_authorized,
                    timeout_seconds=float(self._settings.processing_timeout_seconds),
                    cancel_event=cancel_event,
                    gateway=gw,
                    workspace_id=workspace_id,
                    settings=self._settings,
                )
            else:
                from axiom.intelligence.semantic_extractor import SemanticEscalationResult
                from axiom.intelligence.extraction_contracts import SemanticEscalationReport

                sem_out = SemanticEscalationResult(
                    report=SemanticEscalationReport(
                        status="not_needed",
                        provider_name="rules_only",
                        message=f"Semantic escalation capped under '{prof_cfg.profile_name}' profile.",
                    )
                )
            profiler.record_ai_usage(
                requests=budget_tracker.calls_made,
                tokens=budget_tracker.used_tokens,
            )

        # Phase 5: Graph-backed pump registry, classification, identity & quantity reconciliation
        pump_reg = build_pump_registry(doc_index, tender_id=tender_id)
        pumps = list(pump_reg.pumps)
        pump_lookup: dict[str, PumpEntityModel] = dict(pump_reg.lookup_by_alias)

        for ai_name in sem_out.discovered_pump_names:
            norm_ai = normalize_equipment_name(ai_name)
            if ai_name.strip() and norm_ai not in pump_lookup:
                extra_pump = PumpEntityModel(
                    pump_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"axiom:{tender_id}:ai:{norm_ai}")),
                    tender_id=tender_id,
                    original_names=[ai_name.strip()],
                    pump_family=ai_name.strip(),
                    lifecycle_classification=PumpLifecycleClass.NEW_EQUIPMENT,
                    lifecycle_rationale="Discovered via semantic AI escalation.",
                )
                pumps.append(extra_pump)
                pump_lookup[ai_name.strip()] = extra_pump
                pump_lookup[norm_ai] = extra_pump

        all_tech = [*det_out.technical_requirements, *sem_out.technical_requirements]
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
                    # Demote unresolved raw text hints (e.g. generic section headings) to project_wide cleanly
                    req.associated_pump_id = None
                    req.project_scope = "project_wide"

        by_pump_id = {p.pump_id: p for p in pumps}
        by_pump_id.update(pump_lookup)

        verified = verify_extracted_claims(
            technical_claims=all_tech,
            commercial_claims=[*det_out.commercial_conditions, *sem_out.commercial_conditions],
            pumps_by_key=by_pump_id,
            doc_index=doc_index,
        )

        # Phase 5: Authority discovery, precedence graph, surgical amendments & competing-evidence conflicts
        auth_discovery = discover_document_authority(doc_index)
        prec_graph = PrecedenceGraph.from_discovery(auth_discovery)
        amend_instructions = parse_amendment_instructions(doc_index)
        amend_res = apply_amendments(
            amend_instructions,
            technical_requirements=verified.accepted_technical,
            commercial_conditions=verified.accepted_commercial,
            pumps=pumps,
            doc_index=doc_index,
            tender_id=tender_id,
        )
        conflict_res = resolve_competing_evidence(
            technical_requirements=verified.accepted_technical,
            commercial_conditions=verified.accepted_commercial,
            precedence_graph=prec_graph,
            authority_discovery=auth_discovery,
            doc_index=doc_index,
        )

        # Phase 6: AXIOM Zero-Loss self-reconciliation loop (conservation, residual recovery, reverse diff, challenger)
        with profiler.measure_stage("zero_loss_reconciliation"):
            zero_loss_audit = run_investigation_loop(
                doc_index=doc_index,
                technical_requirements=verified.accepted_technical,
                commercial_conditions=verified.accepted_commercial,
                pumps=pumps,
                identity_findings=pump_reg.ambiguity_findings,
                tender_id=tender_id,
                registry=registry,
                max_iterations=prof_cfg.max_investigation_iterations,
                cancel_event=cancel_event,
                enable_residual_recovery=prof_cfg.enable_residual_recovery,
                enable_reverse_reconstruction=prof_cfg.enable_reverse_reconstruction,
                enable_evidence_reconciliation=prof_cfg.enable_evidence_reconciliation,
            )
            profiler.record_recovered_residuals(
                zero_loss_audit.coverage.residual_obligations_recovered
            )
        # Filter any claims rejected by double-entry reconciliation out of accepted active outputs
        rejected_tech = [r for r in verified.accepted_technical if r.effective_state == EffectiveState.EXCLUDED]
        for rej in rejected_tech:
            verified.unresolved_or_rejected.append(
                VerifiedClaimIssue(
                    claim_type="technical",
                    parameter_or_category=rej.canonical_parameter_name,
                    source_fragment_id=rej.evidence_references[0].source_fragment_id if rej.evidence_references else "",
                    reason="Rejected by Zero-Loss double-entry reconciliation (missing/invalid/superseded evidence).",
                    quoted_excerpt=rej.original_wording[:200],
                )
            )
        verified.accepted_technical = [r for r in verified.accepted_technical if r.effective_state != EffectiveState.EXCLUDED]

        rejected_comm = [c for c in verified.accepted_commercial if c.effective_state == EffectiveState.EXCLUDED]
        for crej in rejected_comm:
            verified.unresolved_or_rejected.append(
                VerifiedClaimIssue(
                    claim_type="commercial",
                    parameter_or_category=crej.category.value,
                    source_fragment_id=crej.evidence[0].source_fragment_id if crej.evidence else "",
                    reason="Rejected by Zero-Loss double-entry reconciliation (missing/invalid/superseded evidence).",
                    quoted_excerpt=crej.original_obligation[:200],
                )
            )
        verified.accepted_commercial = [c for c in verified.accepted_commercial if c.effective_state != EffectiveState.EXCLUDED]

        for req in verified.accepted_technical:
            req.semantic_fingerprint = compute_semantic_fingerprint(req)
        for cond in verified.accepted_commercial:
            cond.extra_attributes["semantic_fingerprint"] = compute_commercial_fingerprint(cond)

        # Phase 7: Deterministic Physics, Fluid, Electrical, Mechanical, Quantity & Z3 Constraint Validation
        with profiler.measure_stage("engineering_validation"):
            proof_payload = {
                "tender_id": tender_id,
                "pump_sigs": [(p.pump_id, p.lifecycle_classification.value) for p in pumps],
                "qty_sigs": {
                    k: (
                        v.total_supply_quantity,
                        v.operating_quantity,
                        v.standby_quantity,
                        v.installation_quantity,
                    )
                    for k, v in sorted(pump_reg.quantities_by_pump.items())
                },
                "req_fps": sorted(
                    f"{r.requirement_id}:{r.semantic_fingerprint}:{r.effective_state.value}"
                    for r in verified.accepted_technical
                ),
            }
            cached_eng = (
                proof_cache.get_engineering_report(
                    workspace_id=workspace_id,
                    payload=proof_payload,
                )
                if prof_cfg.enable_proof_caching
                else None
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
                if prof_cfg.enable_proof_caching:
                    proof_cache.put_engineering_report(
                        workspace_id=workspace_id,
                        payload=proof_payload,
                        report=engineering_report,
                    )

        # Phase 8: Executable Commercial & Eligibility Compliance, Deadlines, Checklist & Clarifications
        all_docs_by_id = {d.document_id: d for d in doc_index.list_documents()}
        all_fragments_flat = [
            f
            for d in doc_index.list_documents()
            for f in doc_index.fragments_for_document(d.document_id)
        ]
        compliance_report = build_compliance_report(
            tender_id=tender_id,
            conditions=verified.accepted_commercial,
            requirements=verified.accepted_technical,
            documents_by_id=all_docs_by_id,
            fragments=all_fragments_flat,
            profile=None,
            authority_conflicts=conflict_res.findings,
            engineering_report=engineering_report,
            zero_loss_audit=zero_loss_audit,
        )

        # Build NetworkX relationship graph covering all required edge semantics
        rel_graph = TenderRelationshipGraph()
        for doc in doc_index.list_documents():
            for frag in doc_index.fragments_for_document(doc.document_id):
                rel_graph.add_edge(
                    GraphEdgeRecord(
                        source_type="document",
                        source_id=doc.document_id,
                        target_type="fragment",
                        target_id=frag.fragment_id,
                        relation_type=RelationType.DOCUMENT_CONTAINS_FRAGMENT,
                    )
                )
                for ref in resolved_refs.citations_from_fragment(frag.fragment_id):
                    if ref.target_kind == CrossReferenceKind.APPENDIX and ref.resolved_fragment_ids:
                        for target_frag_id in ref.resolved_fragment_ids:
                            rel_graph.add_edge(
                                GraphEdgeRecord(
                                    source_type="fragment",
                                    source_id=frag.fragment_id,
                                    target_type="fragment",
                                    target_id=target_frag_id,
                                    relation_type=RelationType.REQUIREMENT_DEPENDS_ON_ANNEXURE,
                                    metadata={"citation": ref.raw_citation},
                                )
                            )

        for boq_frag_id, pump_ids in pump_reg.boq_fragment_to_pump_ids.items():
            for pid in pump_ids:
                rel_graph.add_edge(
                    GraphEdgeRecord(
                        source_type="pump",
                        source_id=pid,
                        target_type="fragment",
                        target_id=boq_frag_id,
                        relation_type=RelationType.PUMP_REFERENCED_BY_BOQ_ROW,
                    )
                )

        for req in verified.accepted_technical:
            for ev in req.evidence_references:
                rel_graph.add_edge(
                    GraphEdgeRecord(
                        source_type="fragment",
                        source_id=ev.source_fragment_id,
                        target_type="requirement",
                        target_id=req.requirement_id,
                        relation_type=RelationType.FRAGMENT_SUPPORTS_REQUIREMENT,
                    )
                )
                for ref in resolved_refs.citations_from_fragment(ev.source_fragment_id):
                    if ref.target_kind == CrossReferenceKind.APPENDIX and ref.resolved_fragment_ids:
                        for target_frag_id in ref.resolved_fragment_ids:
                            rel_graph.add_edge(
                                GraphEdgeRecord(
                                    source_type="requirement",
                                    source_id=req.requirement_id,
                                    target_type="fragment",
                                    target_id=target_frag_id,
                                    relation_type=RelationType.REQUIREMENT_DEPENDS_ON_ANNEXURE,
                                    metadata={"citation": ref.raw_citation},
                                )
                            )
            if req.associated_pump_id and req.project_scope == "pump":
                rel_graph.add_edge(
                    GraphEdgeRecord(
                        source_type="requirement",
                        source_id=req.requirement_id,
                        target_type="pump",
                        target_id=req.associated_pump_id,
                        relation_type=RelationType.REQUIREMENT_APPLIES_TO_PUMP,
                    )
                )
            if req.exceptions or req.logical_expression is not None:
                rel_graph.add_edge(
                    GraphEdgeRecord(
                        source_type="requirement",
                        source_id=req.requirement_id,
                        target_type="condition",
                        target_id=f"cond:{req.requirement_id}",
                        relation_type=RelationType.REQUIREMENT_APPLIES_UNDER_CONDITION,
                        metadata={"exceptions": req.exceptions},
                    )
                )

        for cond in verified.accepted_commercial:
            for ev in cond.evidence:
                rel_graph.add_edge(
                    GraphEdgeRecord(
                        source_type="fragment",
                        source_id=ev.source_fragment_id,
                        target_type="commercial_condition",
                        target_id=cond.condition_id,
                        relation_type=RelationType.FRAGMENT_SUPPORTS_REQUIREMENT,
                    )
                )
            if cond.exceptions or cond.logical_condition_tree is not None:
                rel_graph.add_edge(
                    GraphEdgeRecord(
                        source_type="commercial_condition",
                        source_id=cond.condition_id,
                        target_type="condition",
                        target_id=f"cond:{cond.condition_id}",
                        relation_type=RelationType.REQUIREMENT_APPLIES_UNDER_CONDITION,
                        metadata={"exceptions": cond.exceptions},
                    )
                )

        for edge in [*amend_res.applied_edges, *conflict_res.edges]:
            rel_graph.add_edge(edge)

        checkpoints = build_revision_checkpoints(
            technical_requirements=verified.accepted_technical,
            commercial_conditions=verified.accepted_commercial,
            doc_index=doc_index,
        )
        effective_view = build_effective_view_at_revision(
            technical_requirements=verified.accepted_technical,
            commercial_conditions=verified.accepted_commercial,
            checkpoints=checkpoints,
            doc_index=doc_index,
            graph=rel_graph,
        )

        # Missing parameter diagnostics for active requested pumps (never guess values!)
        missing_records: list[MissingDataExplanation] = []
        searched_doc_ids = [d.document_id for d in doc_index.list_documents()]
        incomplete_docs = [
            d for d in doc_index.list_documents() if d.processing_status == DocumentProcessingStatus.FAILED
        ]
        unreadable_frags = [
            f
            for d in doc_index.list_documents()
            for f in doc_index.fragments_for_document(d.document_id)
            if f.ocr_quality.is_unreadable_suspect
        ]

        for pump in pumps:
            if pump.lifecycle_classification != PumpLifecycleClass.NEW_EQUIPMENT:
                continue
            present_keys = {
                r.canonical_parameter_name
                for r in verified.accepted_technical
                if r.associated_pump_id == pump.pump_id
            }
            pump_label = pump.equipment_tags[0] if pump.equipment_tags else pump.original_names[0]
            for param_key, param_label in _CORE_PUMP_PARAMS:
                if param_key not in present_keys:
                    if incomplete_docs:
                        status = ResolutionStatus.SEARCH_INCOMPLETE
                        reason = f"{param_label} for '{pump_label}' not found; {len(incomplete_docs)} document(s) failed ingestion."
                    elif unreadable_frags:
                        status = ResolutionStatus.UNREADABLE
                        reason = f"{param_label} for '{pump_label}' unreadable due to low-confidence OCR regions."
                    else:
                        status = ResolutionStatus.NOT_STATED_AFTER_SEARCH
                        reason = f"{param_label} for '{pump_label}' is not stated across ingested tender documents."
                    missing_records.append(
                        MissingDataExplanation(
                            status=status,
                            reason=reason,
                            searched_document_ids=searched_doc_ids,
                            unreadable_region_ids=[f.fragment_id for f in unreadable_frags[:5]],
                            recommended_action=f"Raise technical clarification for {param_label}.",
                        )
                    )

        unresolved_ref_msgs = [
            f"Unresolved {r.resolution_status.value} citation '{r.raw_citation}' in fragment {r.source_fragment_id}."
            for r in resolved_refs.unresolved_references()
            if r.resolution_status in {CrossReferenceStatus.UNRESOLVED, CrossReferenceStatus.AMBIGUOUS}
        ]

        audits: list[ExtractionTaskAudit] = [*det_out.task_audits, *sem_out.task_audits]
        det_tasks = sum(1 for a in audits if a.mode != "semantic_ai")
        sem_tasks = sum(1 for a in audits if a.mode == "semantic_ai")

        wmem = SemanticWorkingMemory()
        wmem.ingest_fragments(all_fragments_flat)
        wmem.ingest_requirements(verified.accepted_technical, verified.accepted_commercial)
        spot_samples = ModelRouter(profile=prof_cfg).select_spot_audit_sample(
            [r.requirement_id for r in verified.accepted_technical]
        )
        profiler.record_spot_audit(sampled=len(spot_samples), flagged=0)
        hc_metrics = profiler.finish() if owns_profiler else None

        telem_dict = {
            "duration_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "context_units": len(units),
            "deterministic_tasks": det_tasks,
            "semantic_ai_tasks": sem_tasks,
            "pumps_discovered": len(pumps),
            "technical_requirements": len(verified.accepted_technical),
            "commercial_conditions": len(verified.accepted_commercial),
            "missing_records": len(missing_records),
            "rejected_or_unresolved": len(verified.unresolved_or_rejected),
            "identity_ambiguities": len(pump_reg.ambiguity_findings),
            "authority_conflicts": conflict_res.unresolved_conflicts,
            "amendment_revisions": amend_res.revisions_recorded,
            "graph_edges": len(rel_graph.edges),
            "residual_obligations_recovered": zero_loss_audit.coverage.residual_obligations_recovered,
            "unsupported_claims_rejected": zero_loss_audit.coverage.unsupported_claims_rejected,
            "fragment_accounting_coverage": zero_loss_audit.coverage.fragment_accounting_coverage,
            "evidence_linked_requirement_coverage": zero_loss_audit.coverage.evidence_linked_requirement_coverage,
            "unresolved_fragments": zero_loss_audit.coverage.unresolved_fragment_count,
            "definite_engineering_contradictions": engineering_report.definite_contradictions_count,
            "engineering_concerns": engineering_report.engineering_concerns_count,
            "engineering_indeterminate_calculations": engineering_report.indeterminate_missing_count,
            "commercial_conflicts": len(compliance_report.commercial_conflicts),
            "deadline_conflicts": len(compliance_report.deadlines.conflicts),
            "open_clarifications": compliance_report.open_clarifications_count,
            "tokens_used": budget_tracker.used_tokens,
            "semantic_status": sem_out.report.status,
            "hypercore_profile": prof_cfg.profile_name,
            "hypercore_doc_hashes": {d.document_id: d.content_hash for d in docs_list},
            "working_memory": wmem.memory_summary(),
            "spot_audited_claim_ids": spot_samples,
        }
        if hc_metrics is not None:
            telem_dict["hypercore"] = hc_metrics.model_dump(mode="json")

        return PackExtractionResult(
            pumps=pumps,
            quantities_by_pump=pump_reg.quantities_by_pump,
            technical_requirements=verified.accepted_technical,
            commercial_conditions=verified.accepted_commercial,
            missing_records=missing_records,
            rejected_or_unresolved=verified.unresolved_or_rejected,
            identity_findings=pump_reg.ambiguity_findings,
            authority_findings=conflict_res.findings,
            unresolved_reference_messages=unresolved_ref_msgs,
            revision_checkpoints=checkpoints,
            effective_view=effective_view,
            relationship_graph=rel_graph,
            zero_loss_audit=zero_loss_audit,
            engineering_report=engineering_report,
            compliance_report=compliance_report,
            task_audits=audits,
            semantic_report=sem_out.report,
            telemetry=telem_dict,
        )

    def persist_extraction_result(
        self,
        session: Session,
        *,
        pack: TenderPack,
        job: ProcessingJob | None,
        extraction: PackExtractionResult,
    ) -> None:
        """Persist extracted pumps, quantities, requirements, revisions, graph edges, and findings."""
        session.execute(
            delete(RequirementRevision).where(
                RequirementRevision.requirement_id.in_(
                    select(Requirement.id).where(Requirement.tender_pack_id == pack.id)
                )
            )
        )
        for table_model in (LedgerEntry, EvidenceReference, Requirement, PumpEntity):
            session.execute(delete(table_model).where(table_model.tender_pack_id == pack.id))
        session.execute(
            delete(ValidationFinding).where(
                ValidationFinding.tender_pack_id == pack.id,
                ValidationFinding.finding_type.in_(
                    [
                        "missing_parameter",
                        "unverified_claim",
                        "semantic_escalation_degraded",
                        "ambiguous_pump_identity",
                        "unresolved_authority_conflict",
                        "authority_cycle_conflict",
                        "unresolved_cross_reference",
                        "zero_loss_reconciliation",
                        "reverse_reconstruction_drift",
                        "independent_challenge",
                        "unresolved_information_debt",
                        "engineering_contradiction",
                        "engineering_concern",
                        "engineering_advisory",
                        "engineering_missing_data",
                        "commercial_conflict",
                        "deadline_conflict",
                        "prebid_clarification",
                    ]
                ),
            )
        )
        session.flush()

        for pump in extraction.pumps:
            primary_tag = (
                pump.equipment_tags[0]
                if pump.equipment_tags
                else (pump.original_names[0] if pump.original_names else pump.pump_id[:12])
            )
            rec = extraction.quantities_by_pump.get(pump.pump_id)
            total_qty = rec.total_supply_quantity if rec else None
            qty_summary = (
                "; ".join(
                    bit
                    for bit in (
                        f"supply={rec.total_supply_quantity}" if rec and rec.total_supply_quantity is not None else "",
                        f"duty={rec.operating_quantity}" if rec and rec.operating_quantity is not None else "",
                        f"standby={rec.standby_quantity}" if rec and rec.standby_quantity is not None else "",
                        f"install={rec.installation_quantity}" if rec and rec.installation_quantity is not None else "",
                        f"existing={rec.existing_equipment_quantity}" if rec and rec.existing_equipment_quantity is not None else "",
                        f"spare={rec.spare_quantity}" if rec and rec.spare_quantity is not None else "",
                    )
                    if bit
                )
                or None
            )
            session.add(
                PumpEntity(
                    id=pump.pump_id,
                    workspace_id=pack.workspace_id,
                    tender_pack_id=pack.id,
                    primary_tag=primary_tag[:128],
                    service_name=pump.application or (pump.original_names[0] if pump.original_names else None),
                    aliases_json=pump.aliases,
                    pump_type=pump.pump_family,
                    quantity_requested=total_qty,
                    quantity_raw=qty_summary,
                    lifecycle_class=pump.lifecycle_classification.value,
                    lifecycle_rationale=pump.lifecycle_rationale,
                    completeness_status="partial" if extraction.missing_records else "complete",
                    attributes_summary_json={
                        "equipment_tags": pump.equipment_tags,
                        "duty_quantity": pump.duty_quantity,
                        "standby_quantity": pump.standby_quantity,
                        "reconciled_quantities": {
                            "total_supply_quantity": rec.total_supply_quantity if rec else None,
                            "operating_quantity": rec.operating_quantity if rec else None,
                            "standby_quantity": rec.standby_quantity if rec else None,
                            "installation_quantity": rec.installation_quantity if rec else None,
                            "existing_equipment_quantity": rec.existing_equipment_quantity if rec else None,
                            "spare_quantity": rec.spare_quantity if rec else None,
                            "package_or_set_quantity": rec.package_or_set_quantity if rec else None,
                        },
                        "unresolved_identity_candidates": [
                            c.model_dump(mode="json") for c in pump.unresolved_identity_candidates
                        ],
                    },
                )
            )

        session.flush()

        seen_evidence_ids: set[str] = set()
        seen_evidence_tuples: set[tuple[str, str, str]] = set()
        seen_rev_keys: set[tuple[str, int]] = set()

        def _append_evidence_row(target_req_id: str, ev: Any) -> None:
            uniq_key = (target_req_id, ev.source_fragment_id, ev.support_kind.value)
            if uniq_key in seen_evidence_tuples:
                return
            seen_evidence_tuples.add(uniq_key)
            ev_id = ev.evidence_id if ev.evidence_id not in seen_evidence_ids else str(uuid.uuid4())
            seen_evidence_ids.add(ev_id)
            session.add(
                EvidenceReference(
                    id=ev_id,
                    workspace_id=pack.workspace_id,
                    tender_pack_id=pack.id,
                    requirement_id=target_req_id,
                    fragment_id=ev.source_fragment_id,
                    document_id=ev.document_id,
                    link_role=ev.support_kind.value,
                    span_start=ev.text_span.char_start,
                    span_end=ev.text_span.char_end,
                    quoted_excerpt=ev.exact_supporting_text,
                    authority_rank=ev.authority_rank,
                    weight=ev.weight,
                )
            )

        def _append_revision_row(target_req_id: str, rev: Any) -> None:
            rkey = (target_req_id, int(rev.revision_num))
            if rkey in seen_rev_keys:
                return
            seen_rev_keys.add(rkey)
            session.add(
                RequirementRevision(
                    workspace_id=pack.workspace_id,
                    requirement_id=target_req_id,
                    revision_num=rev.revision_num,
                    source_document_id=rev.source_document_id,
                    source_fragment_id=rev.source_fragment_id,
                    change_type=rev.change_type,
                    previous_value=rev.previous_value_summary,
                    new_value=rev.new_value_summary,
                    change_rationale=rev.rationale,
                    effective_date_str=rev.effective_date_str,
                )
            )

        persisted_pump_ids = {p.pump_id for p in extraction.pumps}
        for req in extraction.technical_requirements:
            norm_str = str(req.normalized_value) if req.normalized_value is not None else None
            norm_float = None
            if req.normalized_value is not None:
                try:
                    norm_float = float(req.normalized_value)  # type: ignore[arg-type]
                except (ValueError, TypeError):
                    norm_float = None

            safe_entity_id = (
                req.associated_pump_id
                if req.project_scope == "pump" and req.associated_pump_id in persisted_pump_ids
                else None
            )
            session.add(
                Requirement(
                    id=req.requirement_id,
                    workspace_id=pack.workspace_id,
                    tender_pack_id=pack.id,
                    entity_id=safe_entity_id,
                    domain=req.category.value,
                    parameter_key=req.canonical_parameter_name,
                    parameter_label=req.canonical_parameter_name.replace("_", " ").title(),
                    original_value=req.original_value,
                    original_unit=req.original_unit,
                    original_wording=req.original_wording,
                    normalized_value_decimal=norm_str,
                    normalized_value_float=norm_float,
                    normalized_unit=req.normalized_unit,
                    normalized_text=f"{norm_str or req.original_value} {req.normalized_unit or ''}".strip(),
                    comparator=req.comparison_operator.value,
                    modality=req.modality.value,
                    logic_group_json=req.logical_expression.model_dump(mode="json") if req.logical_expression else {},
                    effective_status=req.effective_state.value,
                    current_revision_num=req.current_revision_num,
                    semantic_fingerprint=req.semantic_fingerprint,
                    source_kind=req.origin_kind.value,
                    extraction_method=(
                        req.evidence_references[0].extraction_method.value
                        if req.evidence_references
                        else "rules_deterministic"
                    ),
                    confidence=1.0,
                )
            )
            session.flush()
            for ev in req.evidence_references:
                _append_evidence_row(req.requirement_id, ev)
            for rev in req.revision_history:
                _append_revision_row(req.requirement_id, rev)

        for cond in extraction.commercial_conditions:
            thresh_str = str(cond.threshold) if cond.threshold is not None else cond.required_action[:120]
            thresh_float = float(cond.normalized_threshold) if cond.normalized_threshold is not None else None
            session.add(
                Requirement(
                    id=cond.condition_id,
                    workspace_id=pack.workspace_id,
                    tender_pack_id=pack.id,
                    entity_id=None,
                    domain="commercial",
                    parameter_key=cond.category.value,
                    parameter_label=cond.custom_category_label or cond.category.value.replace("_", " ").title(),
                    original_value=thresh_str,
                    original_unit=cond.measurement_unit,
                    original_wording=cond.original_obligation,
                    normalized_value_decimal=str(cond.normalized_threshold) if cond.normalized_threshold is not None else None,
                    normalized_value_float=thresh_float,
                    normalized_unit=cond.normalized_unit,
                    normalized_text=cond.required_action,
                    comparator=cond.operator.value,
                    modality="mandatory" if cond.criticality.value in {"dealbreaker", "high"} else "conditional",
                    logic_group_json={
                        "criticality": cond.criticality.value,
                        "criticality_reason": cond.criticality_reason,
                        "responsible_party": cond.responsible_party,
                        "consequence": cond.consequence_of_noncompliance,
                        "deadline": cond.deadline,
                        "required_document": cond.required_document,
                        "exceptions": cond.exceptions,
                        "logic_tree": cond.logical_condition_tree.model_dump(mode="json")
                        if cond.logical_condition_tree
                        else None,
                        "executable_ast": parse_condition_ast(cond.original_obligation, condition=cond).model_dump(mode="json"),
                    },
                    effective_status=cond.effective_state.value,
                    current_revision_num=cond.effective_version,
                    semantic_fingerprint=str(cond.extra_attributes.get("semantic_fingerprint") or ""),
                    source_kind=DataOriginKind.RESOLVED_EFFECTIVE_REQUIREMENT.value,
                    extraction_method=(
                        cond.evidence[0].extraction_method.value
                        if cond.evidence
                        else "rules_deterministic"
                    ),
                    confidence=1.0,
                )
            )
            session.flush()
            for ev in cond.evidence:
                _append_evidence_row(cond.condition_id, ev)
            for rev in cond.revision_history:
                _append_revision_row(cond.condition_id, rev)

        if extraction.relationship_graph is not None:
            extraction.relationship_graph.persist(
                session,
                workspace_id=pack.workspace_id,
                tender_pack_id=pack.id,
            )

        for id_find in extraction.identity_findings:
            session.add(
                ValidationFinding(
                    workspace_id=pack.workspace_id,
                    tender_pack_id=pack.id,
                    entity_id=id_find.entity_id,
                    finding_type="ambiguous_pump_identity",
                    severity="medium",
                    title=id_find.title,
                    description=id_find.description,
                    source_kind=DataOriginKind.RESOLVED_EFFECTIVE_REQUIREMENT.value,
                    results_json={"candidate_tag": id_find.candidate_tag, "similarity": id_find.similarity_score},
                )
            )

        for auth_find in extraction.authority_findings:
            session.add(
                ValidationFinding(
                    workspace_id=pack.workspace_id,
                    tender_pack_id=pack.id,
                    entity_id=auth_find.entity_id,
                    finding_type=auth_find.finding_type,
                    severity=auth_find.severity,
                    title=auth_find.title,
                    description=auth_find.description,
                    source_kind=DataOriginKind.RESOLVED_EFFECTIVE_REQUIREMENT.value,
                    involved_ids_json=auth_find.involved_requirement_ids,
                    minimal_unsat_core_json=auth_find.minimal_core_descriptions,
                )
            )

        for ref_msg in extraction.unresolved_reference_messages[:25]:
            session.add(
                ValidationFinding(
                    workspace_id=pack.workspace_id,
                    tender_pack_id=pack.id,
                    finding_type="unresolved_cross_reference",
                    severity="low",
                    title="Unresolved or ambiguous cross-reference",
                    description=ref_msg,
                    source_kind=DataOriginKind.RESOLVED_EFFECTIVE_REQUIREMENT.value,
                )
            )

        for miss in extraction.missing_records:
            session.add(
                ValidationFinding(
                    workspace_id=pack.workspace_id,
                    tender_pack_id=pack.id,
                    finding_type="missing_parameter",
                    severity="high" if miss.status == ResolutionStatus.UNREADABLE else "medium",
                    title=f"Missing parameter ({miss.status.value})",
                    description=miss.reason,
                    source_kind=DataOriginKind.RESOLVED_EFFECTIVE_REQUIREMENT.value,
                    results_json=miss.model_dump(mode="json"),
                )
            )

        if extraction.semantic_report.status in {
            "degraded_provider_unavailable",
            "degraded_unauthorized",
            "degraded_budget_exceeded",
            "failed_provider_error",
        }:
            session.add(
                ValidationFinding(
                    workspace_id=pack.workspace_id,
                    tender_pack_id=pack.id,
                    finding_type="semantic_escalation_degraded",
                    severity="medium" if extraction.semantic_report.status != "failed_provider_error" else "high",
                    title=f"Semantic AI escalation {extraction.semantic_report.status}",
                    description=extraction.semantic_report.message,
                    source_kind=DataOriginKind.RESOLVED_EFFECTIVE_REQUIREMENT.value,
                    results_json={"provider": extraction.semantic_report.provider_name},
                )
            )

        if extraction.zero_loss_audit is not None:
            zl = extraction.zero_loss_audit
            persisted_req_ids = {r.requirement_id for r in extraction.technical_requirements} | {
                c.condition_id for c in extraction.commercial_conditions
            }
            db_frags = {
                f.id: f
                for f in session.scalars(
                    select(DocumentFragment).where(DocumentFragment.tender_pack_id == pack.id)
                ).all()
            }
            for frec in zl.fragment_records:
                db_frag = db_frags.get(frec.fragment_id)
                if db_frag is not None:
                    db_frag.disposition = frec.primary_disposition.value
                    db_frag.coverage_ratio = frec.coverage_ratio
                    db_frag.uncovered_spans_json = [
                        {
                            "start": iv.start,
                            "end": iv.end,
                            "label": iv.label,
                            "protected_qualifier": iv.protected_qualifier,
                        }
                        for iv in frec.uncovered_spans
                    ]

            for srec in zl.source_ledger:
                req_link = srec.linked_requirement_id if srec.linked_requirement_id in persisted_req_ids else None
                frag_link = srec.fragment_id if srec.fragment_id in db_frags else None
                session.add(
                    LedgerEntry(
                        workspace_id=pack.workspace_id,
                        tender_pack_id=pack.id,
                        entry_type="source_disposition",
                        fragment_id=frag_link,
                        requirement_id=req_link,
                        disposition=srec.disposition.value,
                        debit_account=f"fragment:{srec.fragment_id}",
                        credit_account=(f"requirement:{req_link}" if req_link else f"disposition:{srec.disposition.value}"),
                        amount_units=1.0,
                        status="reconciled" if srec.is_balanced else "open_discrepancy",
                        notes=srec.unbalanced_reason or srec.excerpt[:180],
                    )
                )

            for rrec in zl.requirement_ledger:
                req_link = rrec.requirement_id if rrec.requirement_id in persisted_req_ids else None
                session.add(
                    LedgerEntry(
                        workspace_id=pack.workspace_id,
                        tender_pack_id=pack.id,
                        entry_type="requirement_evidence",
                        fragment_id=None,
                        requirement_id=req_link,
                        disposition="technical_requirement" if rrec.claim_kind == "technical" else "commercial_requirement",
                        debit_account=f"requirement:{rrec.requirement_id}",
                        credit_account=f"evidence_count:{rrec.valid_evidence_count}",
                        amount_units=float(max(1, rrec.valid_evidence_count)),
                        status="reconciled" if rrec.is_balanced else "rejected_unsupported",
                        notes="; ".join(rrec.issues) if rrec.issues else f"Grounded {rrec.parameter_or_category}",
                    )
                )

            for rf in zl.reconciliation_findings:
                session.add(
                    ValidationFinding(
                        workspace_id=pack.workspace_id,
                        tender_pack_id=pack.id,
                        requirement_id=rf.requirement_id if rf.requirement_id in persisted_req_ids else None,
                        finding_type="zero_loss_reconciliation",
                        severity=rf.severity,
                        title=rf.title[:250],
                        description=rf.description,
                        source_kind=DataOriginKind.RESOLVED_EFFECTIVE_REQUIREMENT.value,
                        results_json={"issue_kind": rf.issue_kind.value, "fragment_id": rf.fragment_id},
                    )
                )

            for rc in zl.reconstructions:
                if not rc.passed_deterministic_check:
                    session.add(
                        ValidationFinding(
                            workspace_id=pack.workspace_id,
                            tender_pack_id=pack.id,
                            requirement_id=rc.requirement_id if rc.requirement_id in persisted_req_ids else None,
                            finding_type="reverse_reconstruction_drift",
                            severity="high" if any(d.value in {"lost_negation", "missing_consequence", "missing_exception"} for d in rc.drifts) else "medium",
                            title=f"Reverse reconstruction drift on {rc.parameter_or_category}",
                            description="; ".join(rc.drift_details),
                            source_kind=DataOriginKind.RESOLVED_EFFECTIVE_REQUIREMENT.value,
                            results_json={
                                "drifts": [d.value for d in rc.drifts],
                                "reconstructed_text": rc.reconstructed_text,
                            },
                        )
                    )

            for ch in zl.challenges:
                session.add(
                    ValidationFinding(
                        workspace_id=pack.workspace_id,
                        tender_pack_id=pack.id,
                        requirement_id=ch.requirement_id if ch.requirement_id in persisted_req_ids else None,
                        finding_type="independent_challenge",
                        severity=ch.severity,
                        title=f"Challenger alert: {ch.category.value}",
                        description=ch.summary,
                        source_kind=DataOriginKind.RESOLVED_EFFECTIVE_REQUIREMENT.value,
                        results_json={
                            "category": ch.category.value,
                            "counter_fragment_id": ch.counter_fragment_id,
                            "counter_excerpt": ch.counter_excerpt,
                            "advisory_only": ch.advisory_only,
                        },
                    )
                )

            for task in zl.debt_tasks:
                if task.status.value in {"pending", "max_retries_exhausted", "blocked_by_dependency", "skipped_budget"}:
                    session.add(
                        ValidationFinding(
                            workspace_id=pack.workspace_id,
                            tender_pack_id=pack.id,
                            finding_type="unresolved_information_debt",
                            severity="high" if task.mandatory_review else "low",
                            title=f"Information debt ({task.status.value}): {task.task_type}",
                            description=f"{task.description} | {task.priority_rationale}",
                            source_kind=DataOriginKind.RESOLVED_EFFECTIVE_REQUIREMENT.value,
                            results_json=task.model_dump(mode="json"),
                        )
                    )

        if extraction.engineering_report is not None:
            eng = extraction.engineering_report
            persisted_pump_ids = {p.pump_id for p in extraction.pumps}
            persisted_req_ids = {r.requirement_id for r in extraction.technical_requirements} | {
                c.condition_id for c in extraction.commercial_conditions
            }
            for pf in eng.findings:
                if pf.finding_category == FindingCategory.DEFINITE_CONTRADICTION:
                    ftype = "engineering_contradiction"
                elif pf.finding_category == FindingCategory.ENGINEERING_CONCERN:
                    ftype = "engineering_concern"
                elif pf.finding_category == FindingCategory.ADVISORY:
                    ftype = "engineering_advisory"
                else:
                    ftype = "engineering_missing_data"
                req_link = next((rid for rid in pf.input_requirement_ids if rid in persisted_req_ids), None)
                pump_link = pf.pump_id if pf.pump_id in persisted_pump_ids else None
                session.add(
                    ValidationFinding(
                        workspace_id=pack.workspace_id,
                        tender_pack_id=pack.id,
                        entity_id=pump_link,
                        requirement_id=req_link,
                        finding_type=ftype,
                        severity=pf.severity,
                        title=pf.title[:250],
                        description=pf.description,
                        source_kind=DataOriginKind.DERIVED_ENGINEERING_CALCULATION.value,
                        involved_ids_json=[rid for rid in pf.input_requirement_ids if rid in persisted_req_ids],
                        minimal_unsat_core_json=(
                            [str(x) for x in pf.intermediate_calculation.get("conflicting_assertions", [])]
                            if isinstance(pf.intermediate_calculation.get("conflicting_assertions"), list)
                            else []
                        ),
                        inputs_json=pf.normalized_inputs,
                        assumptions_json={
                            "assumptions": pf.assumptions,
                            "applicability_limitations": pf.applicability_limitations,
                        },
                        results_json={
                            "rule_id": pf.rule_id,
                            "rule_version": pf.rule_version,
                            "equation": pf.equation,
                            "intermediate": pf.intermediate_calculation,
                            "result": pf.result,
                            "finding_category": pf.finding_category.value,
                            "suggested_clarification": pf.suggested_clarification,
                        },
                    )
                )

        if extraction.compliance_report is not None:
            comp = extraction.compliance_report
            persisted_pump_ids = {p.pump_id for p in extraction.pumps}
            persisted_req_ids = {r.requirement_id for r in extraction.technical_requirements} | {
                c.condition_id for c in extraction.commercial_conditions
            }
            for cc in comp.commercial_conflicts:
                session.add(
                    ValidationFinding(
                        workspace_id=pack.workspace_id,
                        tender_pack_id=pack.id,
                        finding_type="commercial_conflict",
                        severity=cc.severity,
                        title=cc.title[:250],
                        description=cc.description,
                        source_kind=DataOriginKind.RESOLVED_EFFECTIVE_REQUIREMENT.value,
                        involved_ids_json=[cid for cid in cc.involved_condition_ids if cid in persisted_req_ids],
                        results_json=cc.model_dump(mode="json"),
                    )
                )
            for dc in comp.deadlines.conflicts:
                session.add(
                    ValidationFinding(
                        workspace_id=pack.workspace_id,
                        tender_pack_id=pack.id,
                        finding_type="deadline_conflict",
                        severity=dc.severity,
                        title=dc.title[:250],
                        description=dc.description,
                        source_kind=DataOriginKind.RESOLVED_EFFECTIVE_REQUIREMENT.value,
                        results_json=dc.model_dump(mode="json"),
                    )
                )
            for clr in comp.clarifications:
                pump_link = clr.related_pump_id if clr.related_pump_id in persisted_pump_ids else None
                req_link = next((eid for eid in clr.related_entity_ids if eid in persisted_req_ids), None)
                session.add(
                    ValidationFinding(
                        workspace_id=pack.workspace_id,
                        tender_pack_id=pack.id,
                        entity_id=pump_link,
                        requirement_id=req_link,
                        finding_type="prebid_clarification",
                        severity=clr.severity,
                        title=clr.title[:250],
                        description=clr.question_text,
                        source_kind=DataOriginKind.RESOLVED_EFFECTIVE_REQUIREMENT.value,
                        resolution_status=clr.status,
                        results_json=clr.model_dump(mode="json"),
                    )
                )

        if job is not None:
            job.current_stage = "extraction"
            job.progress_pct = 100.0
            job.completed_at = datetime.now(timezone.utc)
            telem = dict(job.telemetry_json or {})
            telem["extraction"] = extraction.telemetry
            if extraction.engineering_report is not None:
                engr = extraction.engineering_report
                telem["engineering"] = {
                    "definite_contradictions_count": engr.definite_contradictions_count,
                    "engineering_concerns_count": engr.engineering_concerns_count,
                    "advisories_count": engr.advisories_count,
                    "indeterminate_missing_count": engr.indeterminate_missing_count,
                    "requires_pump_curve_and_oem_data": engr.requires_pump_curve_and_oem_data,
                    "operating_points": [op.model_dump(mode="json") for op in engr.operating_points],
                    "calculations": [c.model_dump(mode="json") for c in engr.calculations],
                    "conflict_cores": [cc.model_dump(mode="json") for cc in engr.conflict_cores],
                }
            if extraction.zero_loss_audit is not None:
                zla = extraction.zero_loss_audit
                telem["zero_loss"] = {
                    "termination_reason": zla.termination_reason,
                    "coverage": zla.coverage.model_dump(mode="json"),
                    "loop_trace": [t.model_dump(mode="json") for t in zla.loop_trace],
                    "reconstructions_total": len(zla.reconstructions),
                    "reconstructions_passed": sum(1 for r in zla.reconstructions if r.passed_deterministic_check),
                    "challenges_total": len(zla.challenges),
                    "reconciliation_issues_total": len(zla.reconciliation_findings),
                    "debt_tasks_total": len(zla.debt_tasks),
                }
            if extraction.compliance_report is not None:
                telem["compliance"] = extraction.compliance_report.model_dump(mode="json")
            if "hypercore" in extraction.telemetry:
                telem["hypercore"] = extraction.telemetry["hypercore"]
            if "hypercore_dag" in extraction.telemetry:
                telem["hypercore_dag"] = extraction.telemetry["hypercore_dag"]
            if "working_memory" in extraction.telemetry:
                telem["working_memory"] = extraction.telemetry["working_memory"]
            telem["task_audits"] = [
                {
                    "task_name": a.task_name,
                    "mode": a.mode,
                    "items_extracted": a.items_extracted,
                    "provider_used": a.provider_used,
                    "notes": a.notes,
                }
                for a in extraction.task_audits
            ]
            job.telemetry_json = telem
            session.add(
                ProcessingEvent(
                    workspace_id=pack.workspace_id,
                    tender_pack_id=pack.id,
                    job_id=job.id,
                    stage="extraction",
                    event_type="extraction_completed",
                    severity="warning"
                    if extraction.semantic_report.status.startswith(("degraded", "failed"))
                    else "info",
                    message=(
                        f"Cross-document compilation completed: {len(extraction.pumps)} pump(s), "
                        f"{len(extraction.technical_requirements)} technical req(s), "
                        f"{len(extraction.commercial_conditions)} commercial condition(s), "
                        f"{len(extraction.authority_findings)} authority conflict(s)."
                    ),
                    payload_json=extraction.telemetry,
                )
            )
            pack.status = "extracted"

        session.commit()
