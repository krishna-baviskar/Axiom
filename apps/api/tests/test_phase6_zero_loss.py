"""Phase 6 Zero-Loss Engine tests: atomization, masking, residual recovery, reverse diff, challenger, scheduler, loop, and API."""

from __future__ import annotations

import hashlib
import threading
import uuid
from decimal import Decimal
from pathlib import Path

import pymupdf
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from axiom.compliance.models import (
    CommercialCategory,
    CommercialConditionModel,
    CommercialCriticality,
)
from axiom.core.config import Settings
from axiom.documents import (
    CanonicalDocument,
    CanonicalFragment,
    DocumentCoordinate,
    DocumentIndex,
    DocumentRole,
    FragmentDisposition,
    FragmentType,
    TextSpanOffset,
)
from axiom.documents.models import DocumentProcessingStatus, DocumentRevisionMetadata, OcrQualityIndicators
from axiom.entities.identity_resolver import IdentityAmbiguityFinding
from axiom.entities.models import PumpEntityModel, PumpLifecycleClass
from axiom.main import create_app
from axiom.requirements.evidence import EvidenceRef, EvidenceSupportKind, ExtractionMethod
from axiom.requirements.models import (
    ComparisonOperator,
    LogicalConditionNode,
    ParameterRegistry,
    ParameterValueType,
    RequirementCategory,
    RequirementModality,
    TechnicalRequirementIR,
)
from axiom.requirements.statuses import EffectiveState, ResolutionStatus
from axiom.zero_loss import (
    ChallengeCategory,
    DriftCategory,
    InformationDebtScheduler,
    InformationDebtTask,
    ReconciliationIssueKind,
    SchedulerTaskStatus,
    build_conservation_ledger,
    compare_commercial_reconstruction,
    compare_technical_reconstruction,
    compute_fragment_span_mask,
    compute_zero_loss_coverage,
    decompose_fragment_into_atoms,
    reconcile_double_entry,
    reconstruct_commercial_obligation,
    reconstruct_technical_obligation,
    run_independent_challenger,
    run_investigation_loop,
)


def _sha(txt: str) -> str:
    return hashlib.sha256(txt.encode("utf-8")).hexdigest()


def _make_doc(doc_id: str, name: str, status: DocumentProcessingStatus = DocumentProcessingStatus.CANONICALIZED) -> CanonicalDocument:
    return CanonicalDocument(
        document_id=doc_id,
        workspace_id="ws-p6",
        tender_pack_id="pack-p6",
        original_filename=name,
        sanitized_filename=name,
        content_hash=_sha(f"{name}:{doc_id}"),
        mime_type="application/pdf",
        detected_type="pdf",
        byte_size=1024,
        document_role=DocumentRole.TECHNICAL_SPEC,
        processing_status=status,
        page_or_sheet_count=1,
        revision_metadata=DocumentRevisionMetadata(authority_rank=30),
    )


def _make_frag(
    frag_id: str,
    doc_id: str,
    text: str,
    *,
    order: int = 0,
    disposition: FragmentDisposition = FragmentDisposition.UNRESOLVED,
    unreadable: bool = False,
    clause_ref: str | None = None,
) -> CanonicalFragment:
    return CanonicalFragment(
        fragment_id=frag_id,
        document_id=doc_id,
        tender_pack_id="pack-p6",
        workspace_id="ws-p6",
        page_number=1,
        reading_order=order,
        fragment_type=FragmentType.PARAGRAPH,
        clause_ref=clause_ref,
        heading_hierarchy=["Section 4", f"Clause {clause_ref}"] if clause_ref else ["Section 4"],
        coordinate=DocumentCoordinate(
            document_id=doc_id,
            page_number=1,
            text_span=TextSpanOffset(char_start=0, char_end=len(text)),
        ),
        text_offsets=TextSpanOffset(char_start=0, char_end=len(text)),
        original_text=text,
        normalized_text=text,
        disposition_status=disposition,
        ocr_quality=OcrQualityIndicators(is_unreadable_suspect=unreadable),
        content_hash=_sha(text),
    )


def _make_ev(frag: CanonicalFragment, excerpt: str, *, start: int = 0) -> EvidenceRef:
    end = min(len(frag.original_text), start + len(excerpt))
    return EvidenceRef(
        evidence_id=str(uuid.uuid4()),
        source_fragment_id=frag.fragment_id,
        document_id=frag.document_id,
        coordinate=DocumentCoordinate(
            document_id=frag.document_id,
            page_number=frag.page_number,
            text_span=TextSpanOffset(char_start=start, char_end=end),
        ),
        text_span=TextSpanOffset(char_start=start, char_end=end),
        exact_supporting_text=excerpt,
        extraction_method=ExtractionMethod.RULES_DETERMINISTIC,
        support_kind=EvidenceSupportKind.EXACT_SOURCE_MATCH,
        source_content_hash=frag.content_hash,
    )


def test_semantic_atomizer_and_partial_span_masking_preserve_qualifiers() -> None:
    text = (
        "Pump P-101 Rated Flow: 150 m3/h; "
        "except during bypass flushing when flow shall not exceed 80 m3/h unless approved by Purchaser; "
        "witnessed testing charges shall be borne by Contractor within 14 days of notice."
    )
    frag = _make_frag("f-multi", "d-1", text, clause_ref="4.5")
    atoms = decompose_fragment_into_atoms(frag)
    assert len(atoms) >= 3
    assert all(a.parent_fragment_id == "f-multi" and a.parent_clause_ref == "4.5" for a in atoms)
    assert any(a.exception for a in atoms)
    assert any(a.time_condition for a in atoms)

    # Simulate partial initial extraction capturing ONLY "Rated Flow: 150 m3/h"
    partial_req = TechnicalRequirementIR(
        requirement_id="req-flow-partial",
        tender_id="pack-p6",
        project_scope="project_wide",
        category=RequirementCategory.HYDRAULIC,
        canonical_parameter_name="rated_flow",
        original_wording="Pump P-101 Rated Flow: 150 m3/h",
        original_value="150",
        original_unit="m3/h",
        normalized_value=Decimal("150"),
        normalized_unit="m^3/h",
        value_type=ParameterValueType.SCALAR,
        comparison_operator=ComparisonOperator.EQ,
        evidence_references=[_make_ev(frag, "Pump P-101 Rated Flow: 150 m3/h")],
    )
    covered, uncovered, ratio, preview = compute_fragment_span_mask(
        frag,
        atoms=atoms,
        tech_reqs=[partial_req],
        comm_conds=[],
    )
    assert len(covered) == 1
    assert 0.05 < ratio < 0.45  # NEVER masks the entire multi-obligation paragraph!
    assert len(uncovered) >= 1
    assert any(iv.protected_qualifier for iv in uncovered)
    assert "«COVERED:" in preview
    assert "shall not exceed" in preview  # Negation/exception remains exposed in residual mask


def test_residual_recovery_benchmark_recovers_all_six_missed_obligation_classes() -> None:
    idx = DocumentIndex()
    doc = _make_doc("d-bench", "Comprehensive_Spec.pdf")
    idx.add_document(doc)

    # Construct 6 realistic tender fragments covering the 6 required blindspots:
    f_rej = _make_frag("f-rej", "d-bench", "Failure to submit the signed Integrity Pact shall cause the bid to be summarily rejected.", order=1)
    f_test = _make_frag("f-test", "d-bench", "All factory acceptance and witnessed testing charges shall be borne by Contractor.", order=2)
    f_war = _make_frag("f-war", "d-bench", "Equipment warranty period shall be 24 months from commissioning, except normal wear and tear of mechanical seal faces.", order=3)
    f_fin = _make_frag("f-fin", "d-bench", "Bidder must demonstrate minimum annual turnover of at least USD 5,000,000 over last 3 years.", order=4)
    f_or = _make_frag("f-or", "d-bench", "Drive Motor P-101 Efficiency: 96% IE4; alternatively IE3 with owner approved VFD.", order=5)
    f_dl = _make_frag("f-dl", "d-bench", "Performance Bank Guarantee of 10 % order value shall be submitted; within 14 calendar days of PO award.", order=6)
    for f in (f_rej, f_test, f_war, f_fin, f_or, f_dl):
        idx.add_fragment(f)

    # Intentionally start with INCOMPLETE initial extractions (missing rejection, testing cost, warranty exception,
    # minimum financial threshold, OR branch, and deadline qualifier):
    partial_warranty = CommercialConditionModel(
        condition_id="c-war",
        tender_id="pack-p6",
        category=CommercialCategory.WARRANTY_DEFECT_LIABILITY,
        original_obligation="Equipment warranty period shall be 24 months from commissioning.",
        responsible_party="Bidder / Contractor",
        required_action="24 months warranty",
        threshold="24",
        measurement_unit="months",
        criticality=CommercialCriticality.HIGH,
        criticality_reason="Warranty baseline without exception.",
        evidence=[_make_ev(f_war, "Equipment warranty period shall be 24 months from commissioning")],
    )
    partial_eff = TechnicalRequirementIR(
        requirement_id="t-eff",
        tender_id="pack-p6",
        project_scope="project_wide",
        category=RequirementCategory.HYDRAULIC,
        canonical_parameter_name="efficiency",
        original_wording="Drive Motor P-101 Efficiency: 96% IE4",
        original_value="96",
        original_unit="%",
        normalized_value=Decimal("96"),
        normalized_unit="%",
        value_type=ParameterValueType.SCALAR,
        comparison_operator=ComparisonOperator.GTE,
        evidence_references=[_make_ev(f_or, "Drive Motor P-101 Efficiency: 96% IE4")],
    )
    partial_pbg = CommercialConditionModel(
        condition_id="c-pbg",
        tender_id="pack-p6",
        category=CommercialCategory.PERFORMANCE_SECURITY,
        original_obligation="Performance Bank Guarantee of 10 % order value shall be submitted.",
        responsible_party="Bidder / Contractor",
        required_action="PBG 10%",
        threshold="10",
        measurement_unit="%",
        criticality=CommercialCriticality.DEALBREAKER,
        criticality_reason="PBG baseline without deadline.",
        evidence=[_make_ev(f_dl, "Performance Bank Guarantee of 10 % order value shall be submitted")],
    )

    tech_list = [partial_eff]
    comm_list = [partial_warranty, partial_pbg]
    audit = run_investigation_loop(
        doc_index=idx,
        technical_requirements=tech_list,
        commercial_conditions=comm_list,
        pumps=[],
        identity_findings=[],
        tender_id="pack-p6",
        registry=ParameterRegistry(),
        max_iterations=3,
    )

    # Verify all 6 injected blindspots were recovered cleanly on the tested fixture (6/6 = 100% fixture recovery):
    recovered_rejection = any("summarily rejected" in (c.consequence_of_noncompliance or "").lower() for c in comm_list)
    recovered_testing = any(c.category == CommercialCategory.EVALUATION_CRITERIA and "testing" in c.original_obligation.lower() for c in comm_list)
    recovered_war_exc = any("normal wear and tear" in exc.lower() for exc in partial_warranty.exceptions)
    recovered_fin_min = any(c.category == CommercialCategory.FINANCIAL_ELIGIBILITY and c.operator == ComparisonOperator.GTE for c in comm_list)
    recovered_or_logic = partial_eff.logical_expression is not None and partial_eff.logical_expression.node_type == "or"
    recovered_deadline = partial_pbg.deadline is not None and "14 calendar days" in partial_pbg.deadline.lower()

    results = [
        recovered_rejection,
        recovered_testing,
        recovered_war_exc,
        recovered_fin_min,
        recovered_or_logic,
        recovered_deadline,
    ]
    assert all(results), f"Benchmark recovery vector: {results}"
    assert audit.coverage.residual_obligations_recovered >= 4


def test_double_entry_reconciliation_rejects_injected_unsupported_requirements() -> None:
    idx = DocumentIndex()
    doc = _make_doc("d-rec", "Spec.pdf")
    idx.add_document(doc)
    f_ok = _make_frag("f-ok", "d-rec", "Pump P-101 Rated Flow: 200 m3/h.", order=1)
    f_sup = _make_frag("f-sup", "d-rec", "Obsolete Sheet Value Head: 40 m.", order=2, disposition=FragmentDisposition.SUPERSEDED)
    idx.add_fragment(f_ok)
    idx.add_fragment(f_sup)

    # 1. Missing evidence completely
    r_missing = TechnicalRequirementIR(
        requirement_id="r-miss",
        tender_id="pack-p6",
        canonical_parameter_name="npsha",
        category=RequirementCategory.HYDRAULIC,
        original_wording="NPSHa assumed 5 m",
        original_value="5",
        original_unit="m",
        value_type=ParameterValueType.SCALAR,
        evidence_references=[],
    )
    # 2. Invalid reference (fragment does not exist)
    r_invalid = TechnicalRequirementIR(
        requirement_id="r-inv",
        tender_id="pack-p6",
        canonical_parameter_name="design_pressure",
        category=RequirementCategory.HYDRAULIC,
        original_wording="Design Pressure 16 barg",
        original_value="16",
        original_unit="barg",
        value_type=ParameterValueType.SCALAR,
        evidence_references=[
            EvidenceRef(
                evidence_id="ev-ghost",
                source_fragment_id="non-existent-frag",
                document_id="d-rec",
                coordinate=DocumentCoordinate(document_id="d-rec", page_number=1, text_span=TextSpanOffset(char_start=0, char_end=10)),
                text_span=TextSpanOffset(char_start=0, char_end=10),
                exact_supporting_text="Design Pressure 16 barg",
                extraction_method=ExtractionMethod.RULES_DETERMINISTIC,
                support_kind=EvidenceSupportKind.EXACT_SOURCE_MATCH,
                source_content_hash=_sha("deadbeef"),
            )
        ],
    )
    # 3. Unsupported hallucinated value not in cited fragment
    r_hallucinated = TechnicalRequirementIR(
        requirement_id="r-halluc",
        tender_id="pack-p6",
        canonical_parameter_name="rated_flow",
        category=RequirementCategory.HYDRAULIC,
        original_wording="Pump P-101 Rated Flow: 999 m3/h.",
        original_value="999",
        original_unit="m3/h",
        value_type=ParameterValueType.SCALAR,
        evidence_references=[_make_ev(f_ok, "Pump P-101 Rated Flow: 200 m3/h.")],
    )
    # 4. Effective requirement linked solely to SUPERSEDED fragment
    r_sup_only = TechnicalRequirementIR(
        requirement_id="r-suponly",
        tender_id="pack-p6",
        canonical_parameter_name="differential_head",
        category=RequirementCategory.HYDRAULIC,
        original_wording="Obsolete Sheet Value Head: 40 m.",
        original_value="40",
        original_unit="m",
        value_type=ParameterValueType.SCALAR,
        effective_state=EffectiveState.EFFECTIVE,
        evidence_references=[_make_ev(f_sup, "Obsolete Sheet Value Head: 40 m.")],
    )

    techs = [r_missing, r_invalid, r_hallucinated, r_sup_only]
    audit = run_investigation_loop(
        doc_index=idx,
        technical_requirements=techs,
        commercial_conditions=[],
        pumps=[],
        identity_findings=[],
        tender_id="pack-p6",
        registry=ParameterRegistry(),
        max_iterations=2,
    )
    kinds = {f.issue_kind for f in audit.reconciliation_findings}
    assert ReconciliationIssueKind.REQUIREMENT_MISSING_EVIDENCE in kinds
    assert ReconciliationIssueKind.INVALID_EVIDENCE_REFERENCE in kinds
    assert ReconciliationIssueKind.UNSUPPORTED_INFERRED_VALUE in kinds
    assert ReconciliationIssueKind.SUPERSEDED_ONLY_EVIDENCE in kinds
    assert audit.unsupported_rejected_count == 4
    assert all(r.effective_state == EffectiveState.EXCLUDED for r in techs)


def test_reverse_reconstruction_detects_semantic_drift_without_copying_prose() -> None:
    # Intentionally corrupted structured IR (drops negation, reverses operator, drops deadline/consequence)
    req_bad = TechnicalRequirementIR(
        requirement_id="r-drift",
        tender_id="pack-p6",
        project_scope="pump",
        associated_pump_id="P-101",
        category=RequirementCategory.HYDRAULIC,
        canonical_parameter_name="npsha",
        original_wording="NPSHa shall NOT be less than 4.5 m unless booster installed OR elevated tank used.",
        original_value="4.5",
        original_unit="m",
        normalized_value=Decimal("4.5"),
        normalized_unit="m",
        value_type=ParameterValueType.SCALAR,
        comparison_operator=ComparisonOperator.LT,  # wrong operator!
        modality=RequirementModality.PREFERRED,     # lost mandatory/prohibition!
    )
    rec_t = reconstruct_technical_obligation(req_bad)
    assert "NPSHa shall NOT" not in rec_t  # Never copies raw wording verbatim
    diff_t = compare_technical_reconstruction(req_bad)
    assert not diff_t.passed_deterministic_check
    assert DriftCategory.CHANGED_OPERATOR in diff_t.drifts
    assert DriftCategory.LOST_NEGATION in diff_t.drifts
    assert DriftCategory.MISSING_EXCEPTION in diff_t.drifts
    assert DriftCategory.INCORRECT_BOOLEAN_LOGIC in diff_t.drifts

    cond_bad = CommercialConditionModel(
        condition_id="c-drift",
        tender_id="pack-p6",
        category=CommercialCategory.BID_BOND_EMD,
        original_obligation="Purchaser shall return EMD; bidder must submit USD 10,000 within 10 days or bid shall be summarily rejected.",
        responsible_party="Bidder / Vendor",  # drifted Purchaser obligation!
        required_action="dummy",
        threshold=None,  # dropped threshold + unit!
        criticality=CommercialCriticality.LOW,
        criticality_reason="downgraded",
    )
    rec_c = reconstruct_commercial_obligation(cond_bad)
    assert "or bid shall be summarily rejected" not in rec_c
    diff_c = compare_commercial_reconstruction(cond_bad)
    assert not diff_c.passed_deterministic_check
    assert {
        DriftCategory.MISSING_NUMERICAL_THRESHOLD,
        DriftCategory.MISSING_DEADLINE_QUALIFIER,
        DriftCategory.MISSING_CONSEQUENCE,
        DriftCategory.MISSING_RESPONSIBLE_PARTY,
        DriftCategory.CHANGED_MODALITY,
    }.issubset(set(diff_c.drifts))


def test_independent_challenger_and_information_debt_scheduler_bounds() -> None:
    idx = DocumentIndex()
    doc = _make_doc("d-ch", "Tender_Pack.pdf")
    idx.add_document(doc)
    f1 = _make_frag("f-emd", "d-ch", "Bidder shall furnish Bid Security / EMD of USD 25,000.", order=1)
    f2 = _make_frag("f-ex", "d-ch", "Clause 9.4: Micro and Small Enterprises (MSMEs) are exempt from submission of EMD / Bid Security except when applying as JV.", order=2)
    idx.add_fragment(f1)
    idx.add_fragment(f2)

    emd_cond = CommercialConditionModel(
        condition_id="c-emd",
        tender_id="pack-p6",
        category=CommercialCategory.BID_BOND_EMD,
        original_obligation="Bidder shall furnish Bid Security / EMD of USD 25,000.",
        responsible_party="Bidder / Contractor",
        required_action="EMD USD 25,000",
        threshold=Decimal("25000"),
        measurement_unit="USD",
        criticality=CommercialCriticality.DEALBREAKER,
        criticality_reason="EMD gate",
        evidence=[_make_ev(f1, f1.original_text)],
    )
    ambig_pump = PumpEntityModel(
        pump_id="p-ambig",
        tender_id="pack-p6",
        equipment_tags=["P-101"],
        lifecycle_classification=PumpLifecycleClass.NEW_EQUIPMENT,
    )
    ambig_finding = IdentityAmbiguityFinding(
        title="Ambiguous tag",
        description="Uncertain merge",
        entity_id="p-ambig",
        candidate_tag="P-101",
        similarity_score=0.65,
    )
    req_on_ambig = TechnicalRequirementIR(
        requirement_id="r-p",
        tender_id="pack-p6",
        project_scope="pump",
        associated_pump_id="p-ambig",
        category=RequirementCategory.HYDRAULIC,
        canonical_parameter_name="rated_flow",
        original_wording="Rated Flow: 100 m3/h",
        original_value="100",
        original_unit="m3/h",
        normalized_value=Decimal("100"),
        normalized_unit="m^3/h",
        value_type=ParameterValueType.SCALAR,
        modality=RequirementModality.MANDATORY,
        evidence_references=[_make_ev(f1, "Bidder shall furnish")],
    )
    challenges = run_independent_challenger(
        doc_index=idx,
        technical_requirements=[req_on_ambig],
        commercial_conditions=[emd_cond],
        pumps=[ambig_pump],
        identity_findings=[ambig_finding],
    )
    cats = {c.category for c in challenges}
    assert ChallengeCategory.MISSED_EXCEPTION in cats
    assert ChallengeCategory.ENTITY_IDENTITY_AMBIGUITY in cats

    # Scheduler test: protected mandatory budget, dependency blocking, starvation aging, retry bounds
    sched = InformationDebtScheduler(total_compute_budget=2.0, protected_mandatory_fraction=0.5)
    t_opt = sched.enqueue(
        InformationDebtTask(
            task_id="t-opt",
            target_id="f-1",
            target_kind="fragment",
            task_type="low_risk",
            description="Optional higher-gain scan",
            uncertainty=0.5,
            estimated_business_risk=0.5,
            expected_information_gain=0.5,
            estimated_cost=0.8,
            mandatory_review=False,
        )
    )
    t_mand = sched.enqueue(
        InformationDebtTask(
            task_id="t-mand",
            target_id="f-2",
            target_kind="requirement",
            task_type="critical_check",
            description="Mandatory risk check",
            uncertainty=0.9,
            estimated_business_risk=0.95,
            expected_information_gain=0.9,
            estimated_cost=0.9,
            mandatory_review=True,
            max_retries=2,
        )
    )
    assert t_mand.priority_score > t_opt.priority_score
    # Second optional task exceeding remaining non-mandatory budget (1.0) gets skipped rather than starving mandatory reserve!
    sched.enqueue(
        InformationDebtTask(
            task_id="t-opt-2",
            target_id="f-3",
            target_kind="fragment",
            task_type="excess_optional",
            description="Exceeds optional budget",
            uncertainty=0.2,
            estimated_business_risk=0.2,
            expected_information_gain=0.2,
            estimated_cost=0.95,
            mandatory_review=False,
        )
    )
    popped1 = sched.pop_next_executable()
    assert popped1 is not None and popped1.task_id == "t-mand"
    sched.complete_task("t-mand", resolved=False, can_retry=True)  # retry 1
    popped2 = sched.pop_next_executable()
    assert popped2 is not None and popped2.task_id == "t-mand"
    sched.complete_task("t-mand", resolved=False, can_retry=True)  # retry 2 -> MAX_RETRIES_EXHAUSTED
    # Now optional t-opt fits in non-mandatory 1.0 budget while t-opt-2 (cost 0.95) gets SKIPPED_BUDGET
    popped3 = sched.pop_next_executable()
    assert popped3 is not None and popped3.task_id == "t-opt"
    sched.complete_task("t-opt", resolved=True)
    assert sched.pop_next_executable() is None
    statuses = {t.task_id: t.status for t in sched.all_tasks()}
    assert statuses["t-mand"] == SchedulerTaskStatus.MAX_RETRIES_EXHAUSTED
    assert statuses["t-opt-2"] == SchedulerTaskStatus.SKIPPED_BUDGET


def test_investigation_loop_cancellation_and_coverage_completion_block() -> None:
    idx = DocumentIndex()
    failed_doc = _make_doc("d-fail", "Corrupt_Scan.pdf", status=DocumentProcessingStatus.FAILED)
    idx.add_document(failed_doc)
    unread_frag = _make_frag("f-unread", "d-fail", "Blurry unreadable section", unreadable=True)
    idx.add_fragment(unread_frag)

    cancel_ev = threading.Event()
    cancel_ev.set()
    cancelled_audit = run_investigation_loop(
        doc_index=idx,
        technical_requirements=[],
        commercial_conditions=[],
        pumps=[],
        identity_findings=[],
        tender_id="pack-p6",
        registry=ParameterRegistry(),
        cancel_event=cancel_ev,
    )
    assert cancelled_audit.termination_reason == "cancelled_by_user"

    f_rec, _, _ = build_conservation_ledger(doc_index=idx, technical_requirements=[], commercial_conditions=[])
    assert f_rec[0].primary_disposition == FragmentDisposition.UNRESOLVED
    assert f_rec[0].review_status == "incomplete_region"

    cov = compute_zero_loss_coverage(
        doc_index=idx,
        fragment_records=f_rec,
        requirement_ledger=[],
        residual_recovered=0,
        unsupported_rejected=0,
    )
    assert cov.document_completion_blocked is True
    assert cov.unreadable_region_count == 1
    assert "not a measure of unlabelled extraction recall" in cov.disclaimer.lower()


def test_end_to_end_phase6_api_zero_loss_report_and_residual_masks(tmp_path: Path) -> None:
    db_path = tmp_path / "phase6.db"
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

    pdf_path = tmp_path / "zero_loss_tender.pdf"
    pdoc = pymupdf.open()
    pg = pdoc.new_page()
    pg.insert_text(
        (40, 60),
        "TECHNICAL & COMMERCIAL SPECIFICATION\n"
        "Supply of Centrifugal Transfer Pump P-101 Qty: 2 Nos (1 Duty + 1 Standby).\n"
        "Pump P-101 Rated Flow: 180 m3/h.\n"
        "Equipment warranty period is 24 months, except normal wear and tear of seal rings.\n"
        "Bid Security of USD 30,000 mandatory; failure to attach EMD shall be summarily rejected.",
        fontsize=10,
    )
    pdoc.save(str(pdf_path))
    pdoc.close()

    with TestClient(app) as client:
        tender = client.post(
            "/api/v1/tenders",
            json={"title": "Phase 6 Zero-Loss Tender Pack", "processing_profile": "balanced"},
        ).json()
        tender_id = tender["id"]

        up = client.post(
            f"/api/v1/tenders/{tender_id}/documents",
            data={"document_role": "technical_spec"},
            files={"file": ("zero_loss_tender.pdf", pdf_path.read_bytes(), "application/pdf")},
        )
        assert up.status_code == 201

        job_res = client.post(
            f"/api/v1/tenders/{tender_id}/jobs",
            json={"profile": "balanced", "trigger_type": "initial", "execution_mode": "run_extraction"},
        )
        assert job_res.status_code == 202
        job_data = job_res.json()
        assert "zero_loss" in job_data["telemetry_json"]

        # Verify /zero-loss/report endpoint returns 8-axis coverage, ledger counts, and non-accuracy disclaimer
        rep = client.get(f"/api/v1/tenders/{tender_id}/zero-loss/report")
        assert rep.status_code == 200
        rep_json = rep.json()
        assert rep_json["coverage"]["total_documents"] == 1
        assert rep_json["coverage"]["total_fragments"] >= 1
        assert rep_json["ledger_source_count"] >= 1
        assert rep_json["ledger_requirement_count"] >= 1
        assert "not a measure" in rep_json["coverage"]["disclaimer"].lower()

        # Verify /zero-loss/residuals exposes original_text alongside non-destructive masked_preview
        res = client.get(f"/api/v1/tenders/{tender_id}/zero-loss/residuals?page=1&page_size=20")
        assert res.status_code == 200
        res_json = res.json()
        assert res_json["total"] >= 1
        assert any("«COVERED:" in item["masked_preview"] for item in res_json["items"])
