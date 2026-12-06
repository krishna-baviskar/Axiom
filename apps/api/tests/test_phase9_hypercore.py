"""Phase 9 tests: HyperCore DAG recovery, versioned caches, model router, working memory, fingerprints, FTS5, incremental parity & API."""

from __future__ import annotations

import hashlib
import threading
import uuid
from decimal import Decimal
from pathlib import Path

import numpy as np
import pymupdf
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from axiom.authority.amendment_parser import AmendmentChangeType, AmendmentInstruction
from axiom.core.config import Settings
from axiom.documents import DocumentCoordinate, TextSpanOffset
from axiom.documents.document_index import DocumentIndex
from axiom.documents.fragments import CanonicalFragment
from axiom.documents.models import (
    CanonicalDocument,
    DocumentProcessingStatus,
    DocumentRevisionMetadata,
    DocumentRole,
)
from axiom.hypercore import (
    CURRENT_PARSER_VERSION,
    ComputeTier,
    ExecutionCancelledError,
    HyperCoreAdaptiveOcrController,
    HyperCoreBudgetController,
    HyperCoreCacheStore,
    HyperCoreDependencyIndex,
    HyperCoreExecutionEngine,
    HyperCoreScheduler,
    InvalidationEngine,
    ModelRouter,
    ResourceController,
    SemanticWorkingMemory,
    TaskDependencyGraph,
    TaskNode,
    TaskState,
    build_cache_key,
    compile_incremental_tender,
    compute_semantic_fingerprint,
    get_execution_profile,
    load_snapshot_from_disk,
    merge_preserving_evidence,
)
from axiom.ingestion.ocr_adapter import OcrEngineRunResult, OcrTextDetection
from axiom.main import create_app
from axiom.requirements.evidence import EvidenceRef, EvidenceSupportKind, ExtractionMethod
from axiom.requirements.models import (
    ComparisonOperator,
    OperatingCondition,
    ParameterValueType,
    RequirementCategory,
    RequirementModality,
    TechnicalRequirementIR,
)


def _make_ev(doc_id: str, frag_id: str, excerpt: str) -> EvidenceRef:
    return EvidenceRef(
        evidence_id=f"ev_{uuid.uuid4().hex[:10]}",
        source_fragment_id=frag_id,
        document_id=doc_id,
        coordinate=DocumentCoordinate(document_id=doc_id, page_number=1, clause_ref="Spec 1.1"),
        text_span=TextSpanOffset(char_start=0, char_end=max(len(excerpt), 1)),
        exact_supporting_text=excerpt,
        extraction_method=ExtractionMethod.RULES_DETERMINISTIC,
        support_kind=EvidenceSupportKind.EXACT_SOURCE_MATCH,
        source_content_hash=hashlib.sha256(excerpt.encode("utf-8")).hexdigest(),
    )


def test_dag_dependency_order_persistence_and_safe_recovery(tmp_path: Path) -> None:
    ckpt = tmp_path / "dag_ckpt.json"
    graph = TaskDependencyGraph(
        job_id="job-rec-1",
        tender_pack_id="t-1",
        workspace_id="ws-1",
        profile_name="balanced",
    )
    graph.add_task(TaskNode(task_id="A", stage_name="ingest", dependency_ids=[]))
    graph.add_task(TaskNode(task_id="B", stage_name="extract", dependency_ids=["A"]))
    graph.add_task(TaskNode(task_id="C", stage_name="verify", dependency_ids=["B"]))
    graph.add_task(TaskNode(task_id="D", stage_name="index", dependency_ids=["A"]))

    # Execute full DAG first and verify dependency ordering
    exec_seq: list[str] = []
    rc = ResourceController(max_workers=2)
    sched = HyperCoreScheduler(
        resource_controller=rc,
        budget_controller=HyperCoreBudgetController(),
        checkpoint_path=ckpt,
    )
    sched.execute_graph(
        graph,
        {
            "A": lambda n: exec_seq.append(n.task_id) or "okA",
            "B": lambda n: exec_seq.append(n.task_id) or "okB",
            "C": lambda n: exec_seq.append(n.task_id) or "okC",
            "D": lambda n: exec_seq.append(n.task_id) or "okD",
        },
    )
    rc.shutdown()
    assert exec_seq.index("A") < exec_seq.index("B") < exec_seq.index("C")
    assert exec_seq.index("A") < exec_seq.index("D")

    # Simulate interruption where A finished, B was RUNNING when process died, and C/D pending
    snap = load_snapshot_from_disk(ckpt)
    assert snap is not None
    snap.tasks["A"].processing_state = TaskState.COMPLETED
    snap.tasks["B"].processing_state = TaskState.RUNNING
    snap.tasks["C"].processing_state = TaskState.COMPLETED  # downstream of RUNNING B must be invalidated!
    snap.tasks["D"].processing_state = TaskState.PENDING

    recovered = TaskDependencyGraph.recover_from_snapshot(snap)
    assert recovered.get("A") is not None and recovered.get("A").processing_state == TaskState.COMPLETED
    assert recovered.get("B") is not None and recovered.get("B").processing_state == TaskState.PENDING
    assert recovered.get("C") is not None and recovered.get("C").processing_state == TaskState.PENDING

    re_ran: list[str] = []
    rc2 = ResourceController(max_workers=2)
    sched2 = HyperCoreScheduler(
        resource_controller=rc2,
        budget_controller=HyperCoreBudgetController(),
    )
    sched2.execute_graph(
        recovered,
        {
            "A": lambda n: re_ran.append(n.task_id),
            "B": lambda n: re_ran.append(n.task_id),
            "C": lambda n: re_ran.append(n.task_id),
            "D": lambda n: re_ran.append(n.task_id),
        },
    )
    rc2.shutdown()
    assert "A" not in re_ran  # Already completed node safely reused!
    assert set(re_ran) == {"B", "C", "D"}


def test_content_addressed_cache_isolation_versions_and_failure_rejection(tmp_path: Path) -> None:
    store = HyperCoreCacheStore(tmp_path / "cache", max_entries_per_namespace=4, max_total_bytes=2 * 1024 * 1024)
    k_ws1 = build_cache_key(
        workspace_id="ws-alpha",
        namespace="engineering_proofs",
        input_content_hash="abc123",
        parser_version=CURRENT_PARSER_VERSION,
        model_identifier="qwen2.5:7b",
        engineering_rule_version="eng-v7",
    )
    k_ws2 = build_cache_key(
        workspace_id="ws-beta",
        namespace="engineering_proofs",
        input_content_hash="abc123",
        parser_version=CURRENT_PARSER_VERSION,
        model_identifier="qwen2.5:7b",
        engineering_rule_version="eng-v7",
    )
    k_new_model = build_cache_key(
        workspace_id="ws-alpha",
        namespace="engineering_proofs",
        input_content_hash="abc123",
        parser_version=CURRENT_PARSER_VERSION,
        model_identifier="qwen2.5:14b",
        engineering_rule_version="eng-v7",
    )
    assert k_ws1 != k_ws2
    assert k_ws1 != k_new_model

    assert store.put(
        workspace_id="ws-alpha",
        namespace="engineering_proofs",
        cache_key=k_ws1,
        payload={"feasible": True},
        status="ok",
    )
    # Cross-tenant isolation: ws-beta CANNOT read ws-alpha key even if passed k_ws1!
    assert store.get(workspace_id="ws-beta", namespace="engineering_proofs", cache_key=k_ws1) is None
    assert store.get(workspace_id="ws-alpha", namespace="engineering_proofs", cache_key=k_ws1) == {"feasible": True}

    # Failed payloads are NEVER cached
    assert (
        store.put(
            workspace_id="ws-alpha",
            namespace="ai_outputs",
            cache_key="bad-key",
            payload={"error": "provider timeout"},
            status="failed",
        )
        is False
    )
    assert store.get(workspace_id="ws-alpha", namespace="ai_outputs", cache_key="bad-key") is None


def test_adaptive_model_router_confidence_guard_and_spot_audits() -> None:
    router_bal = ModelRouter(profile=get_execution_profile("balanced"), audit_seed=7)
    router_fast = ModelRouter(profile=get_execution_profile("fast"), audit_seed=7)

    # Low ambiguity deterministic -> Tier 0
    d0 = router_bal.route_task(
        item_id="i0",
        complexity="low",
        evidence_quality=0.9,
        uncertainty=0.1,
        business_risk=0.2,
        has_deterministic_match=True,
    )
    assert d0.selected_tier == ComputeTier.TIER_0_DETERMINISTIC

    # High risk unreadable OCR -> Tier 4 human review
    d4 = router_bal.route_task(
        item_id="i4",
        complexity="high",
        evidence_quality=0.2,
        uncertainty=0.95,
        business_risk=0.9,
        unreadable_ocr=True,
    )
    assert d4.selected_tier == ComputeTier.TIER_4_HUMAN_REVIEW
    assert d4.requires_human_review is True

    # Fast mode high uncertainty high risk must escalate to Human Review rather than silent drop
    d_fast = router_fast.route_task(
        item_id="ifast",
        complexity="high",
        evidence_quality=0.5,
        uncertainty=0.8,
        business_risk=0.85,
    )
    assert d_fast.selected_tier == ComputeTier.TIER_4_HUMAN_REVIEW

    # Uncalibrated overconfidence guard: high raw score (0.98) with poor evidence alignment -> NOT trusted!
    conf = router_bal.assess_effective_confidence(
        item_id="c1",
        raw_model_confidence=0.98,
        evidence_alignment_score=0.25,
        ocr_quality_score=0.9,
        deterministic_verified=False,
        business_risk=0.85,
    )
    assert conf.trusted is False
    assert conf.calibrated_effective_confidence < 0.60
    assert conf.recommended_tier == ComputeTier.TIER_4_HUMAN_REVIEW

    # Seeded spot audit
    sample = router_bal.select_spot_audit_sample([f"req-{i}" for i in range(40)], sample_rate_override=0.10)
    assert len(sample) == 4


def test_working_memory_hydration_and_semantic_fingerprint_precision() -> None:
    req_motor = TechnicalRequirementIR(
        requirement_id="r-motor",
        tender_id="t-1",
        associated_pump_id="P-101",
        category=RequirementCategory.DRIVER_ELECTRICAL,
        canonical_parameter_name="motor_power",
        original_wording="Pump P-101 motor rating 45 kW except when ambient exceeds 50 degC.",
        original_value="45",
        original_unit="kW",
        normalized_value=Decimal("45"),
        normalized_unit="kW",
        value_type=ParameterValueType.SCALAR,
        comparison_operator=ComparisonOperator.EQ,
        modality=RequirementModality.MANDATORY,
        exceptions=["Ambient > 50 degC requires derating"],
        operating_condition=OperatingCondition(case_name="rated"),
        evidence_references=[_make_ev("d1", "f1", "motor rating 45 kW except when ambient exceeds 50 degC")],
    )
    # Same numeric value (45), DIFFERENT dimension (m head vs kW motor) -> MUST NOT collide!
    req_head = TechnicalRequirementIR(
        requirement_id="r-head",
        tender_id="t-1",
        associated_pump_id="P-101",
        category=RequirementCategory.HYDRAULIC,
        canonical_parameter_name="differential_head",
        original_wording="Pump P-101 differential head: 45 m.",
        original_value="45",
        original_unit="m",
        normalized_value=Decimal("45"),
        normalized_unit="m",
        value_type=ParameterValueType.SCALAR,
        comparison_operator=ComparisonOperator.EQ,
        modality=RequirementModality.MANDATORY,
        operating_condition=OperatingCondition(case_name="rated"),
        evidence_references=[_make_ev("d1", "f2", "differential head: 45 m")],
    )
    # Duplicate head in another document (same meaning, different EvidenceRef) -> merges preserving BOTH!
    req_head_dup = req_head.model_copy(
        update={
            "requirement_id": "r-head-dup",
            "evidence_references": [_make_ev("d2", "f9", "TDH 45 m in datasheet")],
        }
    )

    assert compute_semantic_fingerprint(req_motor) != compute_semantic_fingerprint(req_head)
    merged = merge_preserving_evidence([req_motor, req_head, req_head_dup])
    assert len(merged) == 2
    head_merged = next(r for r in merged if r.canonical_parameter_name == "differential_head")
    assert len(head_merged.evidence_references) == 2

    # WorkingMemory restores full original context when exceptions/negation present and blocks un-evidenced accept
    wmem = SemanticWorkingMemory()
    wmem.ingest_requirements([req_motor])
    compact = wmem.get_compact("r-motor")
    assert compact is not None and compact.has_exceptions is True and compact.requires_full_context is True
    hydrated = wmem.hydrate_full_context("r-motor")
    assert "except when ambient" in hydrated.original_wording
    wmem.assert_accept_has_full_evidence("r-motor")

    bad_req = req_head.model_copy(update={"requirement_id": "r-no-ev", "evidence_references": []})
    wmem.ingest_requirements([bad_req])
    with pytest.raises(ValueError):
        wmem.assert_accept_has_full_evidence("r-no-ev")


def test_fts5_index_adaptive_ocr_resource_limits_and_global_vs_local_invalidation(tmp_path: Path) -> None:
    # 1. SQLite FTS5 indexing & candidate search
    frag = CanonicalFragment(
        fragment_id="f-101",
        document_id="doc-1",
        tender_pack_id="t-1",
        workspace_id="ws-1",
        page_number=2,
        text_offsets=TextSpanOffset(char_start=0, char_end=60),
        original_text="Boiler feed pump P-301 requires cavitation NPSH3 margin and API 610 seal plan 23.",
        normalized_text="Boiler feed pump P-301 requires cavitation NPSH3 margin and API 610 seal plan 23.",
        reading_order=0,
        clause_ref="TS 4.3",
    )
    dep = HyperCoreDependencyIndex(tender_pack_id="t-1")
    dep.build_index(fragments=[frag], pumps=[], technical_requirements=[], commercial_conditions=[])
    hits = dep.search_fts("cavitation API 610")
    assert len(hits) >= 1 and hits[0].item_id == "f-101"

    # 2. Localized vs global amendment invalidation
    cstore = HyperCoreCacheStore(tmp_path / "inv_cache")
    cstore.put(workspace_id="ws-1", namespace="engineering_proofs", cache_key="k1", payload={"ok": 1}, status="ok")
    local_ins = AmendmentInstruction(
        amendment_id="am-loc",
        source_document_id="doc-2",
        source_fragment_id="f-2",
        amendment_sequence=1,
        effective_date_str="2026-12-01",
        change_type=AmendmentChangeType.REPLACEMENT,
        affected_clause_ref="4.1",
        target_equipment_tags=["P-301"],
        original_wording="For Pump P-301 read flow 120 m3/h.",
        is_global_scope=False,
    )
    doc_local = CanonicalDocument(
        document_id="doc-2",
        workspace_id="ws-1",
        tender_pack_id="t-1",
        original_filename="Addendum_P301.pdf",
        sanitized_filename="Addendum_P301.pdf",
        content_hash="c" * 64,
        mime_type="application/pdf",
        detected_type="pdf",
        byte_size=100,
        document_role=DocumentRole.TECHNICAL_SPEC,
        processing_status=DocumentProcessingStatus.CANONICALIZED,
    )
    inv_local = InvalidationEngine.compute_and_apply_invalidation(
        workspace_id="ws-1",
        changed_doc_ids={"doc-2"},
        new_docs=[doc_local],
        amendment_instructions=[local_ins],
        dep_index=dep,
        cache_store=cstore,
    )
    assert inv_local.global_invalidation is False

    global_ins = AmendmentInstruction(
        amendment_id="am-glob",
        source_document_id="doc-corr",
        source_fragment_id="f-3",
        amendment_sequence=2,
        effective_date_str="2026-12-02",
        change_type=AmendmentChangeType.CLARIFICATION,
        affected_clause_ref="1.0",
        original_wording="Order of precedence revised: Special Conditions supersedes all prior pump schedules.",
        is_global_scope=True,
    )
    inv_glob = InvalidationEngine.compute_and_apply_invalidation(
        workspace_id="ws-1",
        changed_doc_ids={"doc-corr"},
        new_docs=[doc_local],
        amendment_instructions=[global_ins],
        dep_index=dep,
        cache_store=cstore,
        precedence_changed=True,
    )
    assert inv_glob.global_invalidation is True
    dep.close()

    # 3. Selective OCR skips native digital text & caches region hits
    class _StubOcrEngine:
        engine_name = "stub-ocr"
        calls = 0

        def recognize(self, image_bgr):
            self.calls += 1
            return OcrEngineRunResult(
                detections=[OcrTextDetection(text="P-101 250 m3/h", confidence=0.95, bbox_px=(5, 5, 90, 25))],
                engine_name=self.engine_name,
            )

    eng = _StubOcrEngine()
    ocr_ctrl = HyperCoreAdaptiveOcrController(
        engine=eng,
        profile=get_execution_profile("balanced"),
        cache_store=cstore,
    )
    assert ocr_ctrl.should_run_page_ocr(
        native_text_char_count=600,
        embedded_image_count=0,
        is_drawing_hint=False,
        profile=get_execution_profile("balanced"),
    ) is False
    img = np.full((60, 120, 3), 255, dtype=np.uint8)
    out1 = ocr_ctrl.process_image_region(workspace_id="ws-1", image_bgr=img)
    out2 = ocr_ctrl.process_image_region(workspace_id="ws-1", image_bgr=img)
    assert eng.calls == 1  # Second identical crop reused cached OCR region!
    assert [ln.text for ln in out1.lines] == [ln.text for ln in out2.lines]

    # 4. Cancellation check
    cancel = threading.Event()
    cancel.set()
    budget = HyperCoreBudgetController(cancel_event=cancel)
    with pytest.raises(ExecutionCancelledError):
        budget.check_active(stage_name="unit_test")


def test_incremental_compilation_matches_full_recompilation_equivalence(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        database_url=f"sqlite:///{(tmp_path / 'inc.db').as_posix()}",
        storage_location=tmp_path / "storage",
        cache_location=tmp_path / "cache",
        export_location=tmp_path / "exports",
    )
    d1_text = "PUMP P-101 DATASHEET\nClause 4.1: Pump P-101 Rated Flow: 150 m3/h.\nPump P-101 Differential Head: 60 m.\nPump P-101 Motor Power: 55 kW."
    d2_text = "CORRIGENDUM NO. 1\nAmendment: Clause 4.1: For Pump P-101 rated flow 150 m3/h read as 180 m3/h."

    doc1 = CanonicalDocument(
        document_id="doc-1",
        workspace_id="ws-eq",
        tender_pack_id="t-eq",
        original_filename="Datasheet.pdf",
        sanitized_filename="Datasheet.pdf",
        content_hash=hashlib.sha256(d1_text.encode()).hexdigest(),
        mime_type="application/pdf",
        detected_type="pdf",
        byte_size=len(d1_text),
        document_role=DocumentRole.DATASHEET,
        revision_metadata=DocumentRevisionMetadata(authority_rank=50),
        processing_status=DocumentProcessingStatus.CANONICALIZED,
    )
    frag1 = CanonicalFragment(
        fragment_id="f-doc1",
        document_id="doc-1",
        tender_pack_id="t-eq",
        workspace_id="ws-eq",
        page_number=1,
        clause_ref="Clause 4.1",
        text_offsets=TextSpanOffset(char_start=0, char_end=len(d1_text)),
        original_text=d1_text,
        normalized_text=d1_text,
        reading_order=0,
    )
    doc2 = CanonicalDocument(
        document_id="doc-2",
        workspace_id="ws-eq",
        tender_pack_id="t-eq",
        original_filename="Corrigendum_1.pdf",
        sanitized_filename="Corrigendum_1.pdf",
        content_hash=hashlib.sha256(d2_text.encode()).hexdigest(),
        mime_type="application/pdf",
        detected_type="pdf",
        byte_size=len(d2_text),
        document_role=DocumentRole.CORRIGENDUM,
        revision_metadata=DocumentRevisionMetadata(authority_rank=10),
        processing_status=DocumentProcessingStatus.CANONICALIZED,
    )
    frag2 = CanonicalFragment(
        fragment_id="f-doc2",
        document_id="doc-2",
        tender_pack_id="t-eq",
        workspace_id="ws-eq",
        page_number=1,
        clause_ref="Amendment 1",
        text_offsets=TextSpanOffset(char_start=0, char_end=len(d2_text)),
        original_text=d2_text,
        normalized_text=d2_text,
        reading_order=0,
    )

    idx_base = DocumentIndex()
    idx_base.add_document(doc1)
    idx_base.add_fragment(frag1)

    idx_both = DocumentIndex()
    idx_both.add_document(doc1)
    idx_both.add_fragment(frag1)
    idx_both.add_document(doc2)
    idx_both.add_fragment(frag2)

    # Run 1 (Base doc only), then Run 2 (Incremental addition of Corrigendum 1)
    res_step1 = compile_incremental_tender(
        settings=settings,
        session=None,
        pack=None,
        prior_doc_index=None,
        updated_doc_index=idx_base,
        tender_id="t-eq",
        workspace_id="ws-eq",
        profile_name="balanced",
    )
    res_incremental = compile_incremental_tender(
        settings=settings,
        session=None,
        pack=None,
        prior_doc_index=idx_base,
        prior_extraction=res_step1.extraction,
        updated_doc_index=idx_both,
        tender_id="t-eq",
        workspace_id="ws-eq",
        profile_name="balanced",
    )

    # Full fresh recompilation from scratch using clean cache dir
    full_settings = Settings(
        _env_file=None,
        database_url=f"sqlite:///{(tmp_path / 'full.db').as_posix()}",
        storage_location=tmp_path / "full_storage",
        cache_location=tmp_path / "full_cache",
        export_location=tmp_path / "full_exports",
    )
    res_full = compile_incremental_tender(
        settings=full_settings,
        session=None,
        pack=None,
        prior_doc_index=None,
        updated_doc_index=idx_both,
        tender_id="t-eq",
        workspace_id="ws-eq",
        profile_name="balanced",
    )

    def _effective_signature(ext) -> set[tuple[str, str, str]]:
        return {
            (
                r.canonical_parameter_name,
                str(r.normalized_value or r.original_value),
                r.effective_state.value,
            )
            for r in ext.technical_requirements
        }

    assert res_incremental.unchanged_document_ids == ["doc-1"]
    assert res_incremental.changed_document_ids == ["doc-2"]
    assert _effective_signature(res_incremental.extraction) == _effective_signature(res_full.extraction)
    assert res_incremental.metrics.reused_cached_documents == 1
    assert res_incremental.metrics.total_runtime_ms > 0.0
    assert res_incremental.metrics.peak_memory_bytes > 0


def test_end_to_end_phase9_api_hypercore_metrics_search_incremental_and_cache(tmp_path: Path) -> None:
    db_path = tmp_path / "phase9.db"
    db_url = f"sqlite:///{db_path.as_posix()}"
    api_root = Path(__file__).resolve().parent.parent
    alembic_cfg = Config(str(api_root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(api_root / "migrations"))
    alembic_cfg.cmd_opts = type("CmdOpts", (), {"x": [f"db_url={db_url}"]})()
    command.upgrade(alembic_cfg, "head")

    settings = Settings(
        _env_file=None,
        database_url=db_url,
        storage_location=tmp_path / "storage",
        cache_location=tmp_path / "cache",
        export_location=tmp_path / "exports",
    )
    app = create_app(settings)

    base_pdf = tmp_path / "Datasheet_P401.pdf"
    bdoc = pymupdf.open()
    bpg = bdoc.new_page()
    bpg.insert_text(
        (40, 60),
        "PUMP DATASHEET P-401\n"
        "Clause 2.1: Pump P-401 Rated Flow: 220 m3/h.\n"
        "Clause 2.2: Pump P-401 Total Dynamic Head: 55 m.\n"
        "Clause 2.3: Mechanical Seal Plan 23 required for boiler feed water.\n",
        fontsize=10,
    )
    bdoc.save(str(base_pdf))
    bdoc.close()

    add_pdf = tmp_path / "Corrigendum_P401.pdf"
    adoc = pymupdf.open()
    apg = adoc.new_page()
    apg.insert_text(
        (40, 60),
        "CORRIGENDUM NO. 1\n"
        "Amendment: Clause 2.1: For Pump P-401 rated flow 220 m3/h read as 260 m3/h.\n",
        fontsize=10,
    )
    adoc.save(str(add_pdf))
    adoc.close()

    with TestClient(app) as client:
        tender = client.post(
            "/api/v1/tenders",
            json={"title": "Phase 9 HyperCore Incremental Pack", "processing_profile": "fast"},
        ).json()
        tender_id = tender["id"]

        up1 = client.post(
            f"/api/v1/tenders/{tender_id}/documents",
            data={"document_role": "datasheet"},
            files={"file": (base_pdf.name, base_pdf.read_bytes(), "application/pdf")},
        )
        assert up1.status_code == 201
        doc1_id = up1.json()["id"]

        # Run initial analysis through HyperCoreExecutionEngine DAG
        job = client.post(
            f"/api/v1/tenders/{tender_id}/jobs",
            json={"profile": "balanced", "trigger_type": "initial", "execution_mode": "run_extraction"},
        )
        assert job.status_code == 202

        # 1. Inspect measured HyperCore telemetry & DAG snapshot
        metrics_res = client.get(f"/api/v1/tenders/{tender_id}/hypercore/metrics")
        assert metrics_res.status_code == 200
        mj = metrics_res.json()
        assert mj["profile_name"] == "balanced"
        assert mj["latest_run_metrics"]["total_runtime_ms"] > 0
        assert mj["dag_summary"]["completed_tasks"] == 6
        assert mj["resource_stats"]["max_workers"] >= 1

        # 2. Rapid SQLite FTS5 Search
        fts_res = client.get(f"/api/v1/tenders/{tender_id}/hypercore/search?q=boiler+seal")
        assert fts_res.status_code == 200
        sj = fts_res.json()
        assert sj["total"] >= 1
        assert any("seal" in h["snippet"].lower() or "boiler" in h["snippet"].lower() for h in sj["hits"])

        # 3. Upload Corrigendum and trigger incremental recompile (reuses doc1 cleanly!)
        up2 = client.post(
            f"/api/v1/tenders/{tender_id}/documents",
            data={"document_role": "corrigendum"},
            files={"file": (add_pdf.name, add_pdf.read_bytes(), "application/pdf")},
        )
        assert up2.status_code == 201
        doc2_id = up2.json()["id"]

        inc_res = client.post(
            f"/api/v1/tenders/{tender_id}/hypercore/incremental-run",
            json={"profile": "balanced", "external_data_authorized": False},
        )
        assert inc_res.status_code == 200
        ij = inc_res.json()
        assert doc1_id in ij["unchanged_document_ids"]
        assert doc2_id in ij["changed_document_ids"]
        assert ij["metrics"]["reused_cached_documents"] == 1
        assert ij["metrics"]["cache_hits"] >= 1

        # 4. Invalidate workspace caches explicitly
        inv_res = client.post(
            f"/api/v1/tenders/{tender_id}/hypercore/cache/invalidate",
            json={"namespace": "structured_fragments"},
        )
        assert inv_res.status_code == 200
        assert inv_res.json()["removed_entries"] >= 1
