"""Phase 8 tests: executable ASTs, 3-valued compliance, company profiles, conflicts, clarifications & API."""

from __future__ import annotations

import hashlib
import uuid
from decimal import Decimal
from pathlib import Path

import pymupdf
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from axiom.authority.conflict_resolver import AuthorityConflictFinding
from axiom.compliance import (
    CommercialCategory,
    CommercialConditionModel,
    CommercialCriticality,
    CompletedProjectRecord,
    ExecutableNodeKind,
    ManufacturerProfile,
    TruthValue,
    build_compliance_report,
    build_submission_checklist,
    classify_compliance_criticality,
    detect_commercial_conflicts,
    evaluate_condition_ast,
    evaluate_eligibility,
    generate_prebid_clarifications,
    parse_condition_ast,
    track_tender_deadlines,
)
from axiom.core.config import Settings
from axiom.documents import DocumentCoordinate, TextSpanOffset
from axiom.documents.fragments import CanonicalFragment
from axiom.documents.models import (
    CanonicalDocument,
    DocumentProcessingStatus,
    DocumentRole,
    OcrQualityIndicators,
)
from axiom.engineering.engineering_models import (
    EngineeringValidationReport,
    FindingCategory,
    ProofFinding,
)
from axiom.main import create_app
from axiom.requirements.evidence import EvidenceRef, EvidenceSupportKind, ExtractionMethod
from axiom.requirements.models import (
    ParameterValueType,
    RequirementCategory,
    TechnicalRequirementIR,
)
from axiom.requirements.statuses import (
    DataOriginKind,
    EffectiveState,
    ResolutionStatus,
    VerificationStatus,
)


def _ev(
    doc_id: str,
    frag_id: str,
    clause_ref: str,
    excerpt: str,
    page: int = 1,
) -> EvidenceRef:
    return EvidenceRef(
        evidence_id=f"ev_{uuid.uuid4().hex[:10]}",
        source_fragment_id=frag_id,
        document_id=doc_id,
        coordinate=DocumentCoordinate(
            document_id=doc_id,
            page_number=page,
            clause_ref=clause_ref,
        ),
        text_span=TextSpanOffset(char_start=0, char_end=max(len(excerpt), 1)),
        exact_supporting_text=excerpt,
        extraction_method=ExtractionMethod.RULES_DETERMINISTIC,
        support_kind=EvidenceSupportKind.EXACT_SOURCE_MATCH,
        source_content_hash=hashlib.sha256(excerpt.encode("utf-8")).hexdigest(),
    )


def _cond(
    text: str,
    *,
    category: CommercialCategory = CommercialCategory.FINANCIAL_ELIGIBILITY,
    doc_id: str = "doc-itb",
    clause_ref: str = "ITB 4.1",
    required_document: str | None = None,
    deadline: str | None = None,
    effective_state: EffectiveState = EffectiveState.EFFECTIVE,
) -> CommercialConditionModel:
    cid = f"cond_{uuid.uuid4().hex[:8]}"
    fid = f"frag_{uuid.uuid4().hex[:8]}"
    return CommercialConditionModel(
        condition_id=cid,
        tender_id="t-phase8",
        category=category,
        original_obligation=text,
        responsible_party="Bidder",
        required_action=text[:140],
        required_document=required_document,
        deadline=deadline,
        criticality_reason="Compliance evaluation clause",
        evidence=[_ev(doc_id, fid, clause_ref, text)],
        effective_state=effective_state,
    )


def test_ast_preserves_or_alternatives_for_experience_tiers() -> None:
    clause = (
        "Bidder must have completed three projects each >= USD 500,000 OR "
        "two projects each >= USD 800,000 OR one project >= USD 1,500,000 in the last 7 years."
    )
    cond = _cond(clause, category=CommercialCategory.TECHNICAL_EXPERIENCE, clause_ref="PQ 3.2")
    ast = parse_condition_ast(clause, condition=cond)

    # Critical invariant: top-level OR MUST NOT be flattened into AND!
    assert ast.node_kind == ExecutableNodeKind.OR
    assert len(ast.children) == 3

    # Only 1 project >= 1.5M satisfies the third branch -> overall SATISFIED
    one_large = ManufacturerProfile(
        workspace_id="ws-1",
        tender_pack_id="t-phase8",
        completed_projects=[
            CompletedProjectRecord(
                project_name="Mega Station Pumps",
                value_usd=Decimal("1650000"),
                completion_year=2024,
            )
        ],
    )
    res_one = evaluate_condition_ast(
        condition_id=cond.condition_id,
        category=cond.category.value,
        original_obligation=clause,
        ast=ast,
        profile=one_large,
        reference_year=2026,
    )
    assert res_one.truth_value == TruthValue.SATISFIED

    # 2 medium projects >= 800k satisfies the second branch -> overall SATISFIED
    two_med = ManufacturerProfile(
        workspace_id="ws-1",
        tender_pack_id="t-phase8",
        completed_projects=[
            CompletedProjectRecord(project_name="Plant A", value_usd=Decimal("900000"), completion_year=2025),
            CompletedProjectRecord(project_name="Plant B", value_usd=Decimal("850000"), completion_year=2023),
        ],
    )
    res_two = evaluate_condition_ast(
        condition_id=cond.condition_id,
        category=cond.category.value,
        original_obligation=clause,
        ast=ast,
        profile=two_med,
        reference_year=2026,
    )
    assert res_two.truth_value == TruthValue.SATISFIED

    # Small / outdated project satisfies zero branches -> overall UNSATISFIED
    insufficient = ManufacturerProfile(
        workspace_id="ws-1",
        tender_pack_id="t-phase8",
        completed_projects=[
            CompletedProjectRecord(project_name="Tiny Job", value_usd=Decimal("200000"), completion_year=2025),
        ],
    )
    res_fail = evaluate_condition_ast(
        condition_id=cond.condition_id,
        category=cond.category.value,
        original_obligation=clause,
        ast=ast,
        profile=insufficient,
        reference_year=2026,
    )
    assert res_fail.truth_value == TruthValue.UNSATISFIED


def test_three_valued_evaluation_missing_profile_data_never_assumed_satisfied() -> None:
    conditions = [
        _cond(
            "Bidder average annual turnover shall be at least USD 5,000,000.",
            category=CommercialCategory.FINANCIAL_ELIGIBILITY,
            clause_ref="PQ 2.1",
        ),
        _cond(
            "Bidder must possess valid ISO 9001 certification.",
            category=CommercialCategory.EVALUATION_CRITERIA,
            clause_ref="PQ 2.2",
        ),
        _cond(
            "Bidder must submit signed Integrity Pact with technical bid.",
            category=CommercialCategory.ARBITRARY_CUSTOM,
            clause_ref="ITB 12.4",
            required_document="Signed Integrity Pact",
        ),
    ]

    summary_missing = evaluate_eligibility(
        tender_id="t-phase8",
        conditions=conditions,
        profile=None,
    )
    assert summary_missing.overall_status == "indeterminate_missing_profile_data"
    assert summary_missing.satisfied_count == 0
    assert summary_missing.unknown_count == len(conditions)
    assert len(summary_missing.missing_profile_inputs) >= 1

    # Complete qualifying profile -> eligible
    qualifying = ManufacturerProfile(
        workspace_id="ws-1",
        tender_pack_id="t-phase8",
        company_name="Apex Pumps Ltd",
        average_annual_turnover_usd=Decimal("7500000"),
        certifications=["ISO 9001"],
        available_documents=["Signed Integrity Pact", "ISO 9001 Certificate"],
    )
    summary_ok = evaluate_eligibility(
        tender_id="t-phase8",
        conditions=conditions,
        profile=qualifying,
    )
    assert summary_ok.overall_status == "eligible"
    assert summary_ok.satisfied_count == len(conditions)
    assert summary_ok.unsatisfied_count == 0

    # Below-threshold profile -> ineligible with blocking condition ID
    failing = ManufacturerProfile(
        workspace_id="ws-1",
        tender_pack_id="t-phase8",
        company_name="Small Pumps Co",
        average_annual_turnover_usd=Decimal("1200000"),
        certifications=["ISO 9001"],
        available_documents=["Signed Integrity Pact"],
    )
    summary_bad = evaluate_eligibility(
        tender_id="t-phase8",
        conditions=conditions,
        profile=failing,
    )
    assert summary_bad.overall_status == "ineligible"
    assert conditions[0].condition_id in summary_bad.blocking_condition_ids


def test_exemption_rule_only_applies_when_exemption_condition_satisfied() -> None:
    clause = "Earnest Money Deposit (EMD) of USD 50,000 is mandatory unless bidder holds valid MSME exemption status."
    cond = _cond(clause, category=CommercialCategory.BID_BOND_EMD, clause_ref="ITB 9.1")
    ast = parse_condition_ast(clause, condition=cond)

    # When msme_or_exempt_status and bid_security_ready are missing -> UNKNOWN
    partial = ManufacturerProfile(workspace_id="ws-1", tender_pack_id="t-phase8")
    res_unk = evaluate_condition_ast(
        condition_id=cond.condition_id,
        category=cond.category.value,
        original_obligation=clause,
        ast=ast,
        profile=partial,
    )
    assert res_unk.truth_value == TruthValue.UNKNOWN
    assert res_unk.exemption_applied is False

    # MSME certified even with bid_security_ready=False -> SATISFIED via exemption!
    exempt_profile = ManufacturerProfile(
        workspace_id="ws-1",
        tender_pack_id="t-phase8",
        bid_security_ready=False,
        msme_or_exempt_status=True,
    )
    res_exempt = evaluate_condition_ast(
        condition_id=cond.condition_id,
        category=cond.category.value,
        original_obligation=clause,
        ast=ast,
        profile=exempt_profile,
    )
    assert res_exempt.truth_value == TruthValue.SATISFIED
    assert res_exempt.exemption_applied is True


def test_criticality_deadlines_checklist_and_commercial_conflicts() -> None:
    cond_reject = _cond(
        "Bids without signed Integrity Pact shall be summarily rejected.",
        category=CommercialCategory.ARBITRARY_CUSTOM,
        clause_ref="ITB 11.2",
        required_document="Signed Integrity Pact",
    )
    crit = classify_compliance_criticality(cond_reject)
    assert crit.criticality == CommercialCriticality.DEALBREAKER
    assert "not a legal" in crit.disclaimer.lower()

    # Contradictory closing dates, EMD validity mismatch, EMD amount conflict, PBG conflict
    c_dl_1 = _cond(
        "Bid submission closing date is 2026-12-20.",
        category=CommercialCategory.VALIDITY_PERIOD,
        doc_id="doc-itb",
        clause_ref="ITB 1.1",
        deadline="2026-12-20",
    )
    c_dl_2 = _cond(
        "Closing date of tender is 2026-12-28.",
        category=CommercialCategory.VALIDITY_PERIOD,
        doc_id="doc-scc",
        clause_ref="SCC 2.1",
        deadline="2026-12-28",
    )
    c_bid_val = _cond(
        "Bid validity shall be 180 days from bid opening.",
        category=CommercialCategory.VALIDITY_PERIOD,
        doc_id="doc-itb",
        clause_ref="ITB 14.1",
    )
    c_emd_val = _cond(
        "EMD bank guarantee validity must be 90 days.",
        category=CommercialCategory.BID_BOND_EMD,
        doc_id="doc-scc",
        clause_ref="SCC 4.2",
    )
    c_emd_1 = _cond(
        "Bidder shall furnish EMD of USD 25,000.",
        category=CommercialCategory.BID_BOND_EMD,
        doc_id="doc-itb",
        clause_ref="ITB 9.0",
    )
    c_emd_2 = _cond(
        "Earnest money deposit amount is USD 40,000.",
        category=CommercialCategory.BID_BOND_EMD,
        doc_id="doc-scc",
        clause_ref="SCC 4.0",
    )
    c_emd_superseded = _cond(
        "Earnest money deposit amount is USD 99,000.",
        category=CommercialCategory.BID_BOND_EMD,
        doc_id="doc-old",
        clause_ref="OLD 1.0",
        effective_state=EffectiveState.SUPERSEDED,
    )
    c_pbg_1 = _cond(
        "Performance Bank Guarantee (PBG) of 10% of contract value.",
        category=CommercialCategory.PERFORMANCE_SECURITY,
        doc_id="doc-itb",
        clause_ref="GCC 7.1",
    )
    c_pbg_2 = _cond(
        "Performance security PBG shall be 5% of PO value.",
        category=CommercialCategory.PERFORMANCE_SECURITY,
        doc_id="doc-scc",
        clause_ref="SCC 7.1",
    )

    all_conds = [cond_reject, c_dl_1, c_dl_2, c_bid_val, c_emd_val, c_emd_1, c_emd_2, c_emd_superseded, c_pbg_1, c_pbg_2]
    dl_res = track_tender_deadlines(conditions=all_conds)
    assert any(c.conflict_id == "dlc_closing_date_mismatch" for c in dl_res.conflicts)
    assert any(c.conflict_id == "dlc_emd_shorter_than_bid_validity" for c in dl_res.conflicts)

    comm_conflicts = detect_commercial_conflicts(all_conds)
    titles = {c.title for c in comm_conflicts}
    assert "Conflicting EMD / Bid Security Amounts" in titles
    assert "Conflicting Performance Security Percentage" in titles
    # Superseded USD 99,000 must NOT leak into conflict description
    emd_conf = next(c for c in comm_conflicts if "EMD" in c.title)
    assert "99,000" not in emd_conf.description

    chk = build_submission_checklist(
        conditions=[cond_reject, c_pbg_1],
        profile=ManufacturerProfile(
            workspace_id="ws-1",
            tender_pack_id="t-phase8",
            available_documents=["Signed Integrity Pact"],
        ),
    )
    by_name = {i.document_name: i.status for i in chk.items}
    assert by_name["Signed Integrity Pact"] == "satisfied"


def test_clarifications_cite_sources_skip_verified_and_track_resolution() -> None:
    doc1 = CanonicalDocument(
        document_id="doc-ds-01",
        tender_pack_id="t-phase8",
        workspace_id="ws-1",
        original_filename="Pump_Datasheet_RevA.pdf",
        sanitized_filename="Pump_Datasheet_RevA.pdf",
        content_hash="b" * 64,
        mime_type="application/pdf",
        detected_type="pdf",
        byte_size=1024,
        document_role=DocumentRole.DATASHEET,
        processing_status=DocumentProcessingStatus.CANONICALIZED,
    )
    docs_by_id = {doc1.document_id: doc1}

    # Verified stated requirement -> MUST NOT create a clarification!
    verified_req = TechnicalRequirementIR(
        requirement_id="req-flow-ok",
        tender_id="t-phase8",
        associated_pump_id="p-1",
        category=RequirementCategory.HYDRAULIC,
        canonical_parameter_name="rated_flow",
        original_wording="Pump P-101 rated flow: 150 m3/h.",
        original_value="150",
        original_unit="m3/h",
        value_type=ParameterValueType.SCALAR,
        evidence_references=[_ev(doc1.document_id, "frag-1", "DS Table 1", "Rated flow 150 m3/h")],
        resolution_status=ResolutionStatus.VERIFIED,
        verification_status=VerificationStatus.EVIDENCE_VERIFIED,
    )
    # Missing critical parameter -> MUST generate a clarification citing doc1 & clause!
    missing_npsha = TechnicalRequirementIR(
        requirement_id="req-npsha-miss",
        tender_id="t-phase8",
        associated_pump_id="p-1",
        category=RequirementCategory.HYDRAULIC,
        canonical_parameter_name="npsha",
        original_wording="NPSHa at pump suction nozzle: TBD.",
        original_value="TBD",
        value_type=ParameterValueType.SCALAR,
        evidence_references=[_ev(doc1.document_id, "frag-2", "DS Note 4", "NPSHa: TBD", page=2)],
        resolution_status=ResolutionStatus.NOT_STATED_AFTER_SEARCH,
        verification_status=VerificationStatus.UNVERIFIED,
    )
    # Unreadable scanned OCR fragment
    unreadable_frag = CanonicalFragment(
        fragment_id="frag-ocr-bad",
        document_id=doc1.document_id,
        tender_pack_id="t-phase8",
        workspace_id="ws-1",
        page_number=3,
        text_offsets=TextSpanOffset(char_start=0, char_end=22),
        original_text="[garbled scanned table]",
        normalized_text="[garbled scanned table]",
        reading_order=0,
        clause_ref="Scan Region p.3",
        ocr_quality=OcrQualityIndicators(ocr_used=True, is_unreadable_suspect=True),
    )

    eng_rep = EngineeringValidationReport(
        tender_id="t-phase8",
        findings=[
            ProofFinding(
                finding_id="pf-qty-1",
                rule_id="QNT-001",
                rule_version="v1",
                pump_id="p-1",
                pump_tag="P-101",
                finding_category=FindingCategory.DEFINITE_CONTRADICTION,
                severity="critical",
                title="Pump Supply Quantity Mismatch",
                description="BOQ states 2 Nos while Datasheet states 3 Nos.",
                input_requirement_ids=[verified_req.requirement_id],
                equation="boq_qty == datasheet_qty",
                result="conflict",
                suggested_clarification="Confirm whether P-101 quantity is 2 or 3 pumps.",
            )
        ],
    )
    auth_conf = [
        AuthorityConflictFinding(
            finding_type="unresolved_authority_conflict",
            severity="high",
            title="Head discrepancy across equal-rank specs",
            description="Spec 1 states 50 m while Spec 2 states 65 m.",
            entity_id="p-1",
            involved_requirement_ids=[missing_npsha.requirement_id],
            minimal_core_descriptions=["50 m vs 65 m"],
        )
    ]

    initial = generate_prebid_clarifications(
        requirements=[verified_req, missing_npsha],
        documents_by_id=docs_by_id,
        fragments=[unreadable_frag],
        authority_conflicts=auth_conf,
        engineering_report=eng_rep,
    )

    cats = {c.category for c in initial}
    assert "missing_critical_parameter" in cats
    assert "unreadable_ocr_region" in cats
    assert "quantity_discrepancy" in cats
    assert "unresolved_authority_conflict" in cats
    # Verified rated_flow MUST NOT appear as missing_critical_parameter!
    assert not any(
        c.category == "missing_critical_parameter" and "rated_flow" in c.title
        for c in initial
    )
    # Every clarification cites source doc & clause ref!
    for clr in initial:
        assert clr.source_document_id == doc1.document_id
        assert clr.source_document_name == "Pump_Datasheet_RevA.pdf"
        assert clr.clause_ref

    # Now mark one resolved via existing_resolutions
    target_id = initial[0].clarification_id
    after_res = generate_prebid_clarifications(
        requirements=[verified_req, missing_npsha],
        documents_by_id=docs_by_id,
        fragments=[unreadable_frag],
        authority_conflicts=auth_conf,
        engineering_report=eng_rep,
        existing_resolutions={target_id: ("Confirmed in pre-bid minutes.", "sales-eng", "2026-12-05T10:00:00Z")},
    )
    resolved_item = next(c for c in after_res if c.clarification_id == target_id)
    assert resolved_item.status == "resolved"
    assert resolved_item.resolution_notes == "Confirmed in pre-bid minutes."
    assert resolved_item.requires_user_action is False


def test_end_to_end_phase8_api_compliance_profile_and_clarification_flow(tmp_path: Path) -> None:
    db_path = tmp_path / "phase8.db"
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

    itb_pdf = tmp_path / "ITB_Commercial.pdf"
    pdoc = pymupdf.open()
    pg = pdoc.new_page()
    pg.insert_text(
        (40, 55),
        "INVITATION TO BID - COMMERCIAL & ELIGIBILITY\n"
        "Clause 4.1 Financial Eligibility: Bidder average annual turnover shall be at least USD 5,000,000.\n"
        "Clause 4.2 Technical Experience: Bidder must have completed three projects each >= USD 500,000 OR "
        "two projects each >= USD 800,000 OR one project >= USD 1,500,000 in the last 7 years.\n"
        "Clause 5.1 EMD: Earnest money deposit of USD 25,000 is mandatory unless bidder holds valid MSME exemption.\n"
        "Clause 6.1 PBG: Performance Bank Guarantee of 10% of contract value.\n"
        "Clause 7.1 Integrity: Bidder must submit signed Integrity Pact or bid shall be summarily rejected.\n"
        "Clause 8.1 Closing Date: Bid submission closing date is 2026-12-20.\n",
        fontsize=9.5,
    )
    pdoc.save(str(itb_pdf))
    pdoc.close()

    scc_pdf = tmp_path / "SCC_Schedule_Addendum.pdf"
    sdoc = pymupdf.open()
    spg = sdoc.new_page()
    spg.insert_text(
        (40, 55),
        "SPECIAL CONDITIONS OF CONTRACT\n"
        "SCC 6.1: Performance Bank Guarantee PBG shall be 5% of contract value.\n"
        "SCC 8.1: Closing date of tender is 2026-12-28.\n"
        "Pump P-202 Rated Flow: 200 m3/h.\n",
        fontsize=9.5,
    )
    sdoc.save(str(scc_pdf))
    sdoc.close()

    with TestClient(app) as client:
        tender = client.post(
            "/api/v1/tenders",
            json={"title": "Phase 8 Executable Compliance Tender", "processing_profile": "balanced"},
        ).json()
        tender_id = tender["id"]

        for fpath, role in ((itb_pdf, "commercial_terms"), (scc_pdf, "corrigendum")):
            up = client.post(
                f"/api/v1/tenders/{tender_id}/documents",
                data={"document_role": role},
                files={"file": (fpath.name, fpath.read_bytes(), "application/pdf")},
            )
            assert up.status_code == 201

        job = client.post(
            f"/api/v1/tenders/{tender_id}/jobs",
            json={"profile": "balanced", "trigger_type": "initial", "execution_mode": "run_extraction"},
        )
        assert job.status_code == 202

        # 1. Before saving ManufacturerProfile: MUST be indeterminate (never guessed!)
        prof_empty = client.get(f"/api/v1/tenders/{tender_id}/compliance/profile")
        assert prof_empty.status_code == 200
        assert prof_empty.json()["profile_present"] is False

        rep_initial = client.get(f"/api/v1/tenders/{tender_id}/compliance/report")
        assert rep_initial.status_code == 200
        rj = rep_initial.json()
        assert rj["profile_present"] is False
        assert rj["overall_eligibility_status"] == "indeterminate_missing_profile_data"
        assert len(rj["clarifications"]) >= 1
        assert rj["open_clarifications_count"] >= 1
        for clr in rj["clarifications"]:
            assert clr["source_document_name"]
            assert clr["clause_ref"]

        # Capture original extracted commercial obligation count & wording for immutability check
        comm_before = client.get(f"/api/v1/tenders/{tender_id}/commercial-conditions").json()["items"]
        assert len(comm_before) >= 1

        # 2. Save qualifying isolated ManufacturerProfile -> updates evaluation without altering tender facts!
        prof_put = client.put(
            f"/api/v1/tenders/{tender_id}/compliance/profile",
            json={
                "company_name": "HydroForge Pumps",
                "average_annual_turnover_usd": 9000000,
                "certifications": ["ISO 9001"],
                "available_documents": ["Signed Integrity Pact", "Performance Bank Guarantee (Post-Award)"],
                "completed_projects": [
                    {
                        "project_name": "Coastal Lift Station",
                        "value_usd": 1800000,
                        "completion_year": 2025,
                    }
                ],
                "bid_security_ready": True,
                "msme_or_exempt_status": False,
                "is_joint_venture": False,
            },
        )
        assert prof_put.status_code == 200
        pj = prof_put.json()
        assert pj["profile_present"] is True
        assert pj["origin_kind"] == DataOriginKind.HUMAN_REVIEW_DECISION.value

        rep_qualified = client.get(f"/api/v1/tenders/{tender_id}/compliance/report").json()
        assert rep_qualified["profile_present"] is True
        assert rep_qualified["overall_eligibility_status"] == "eligible"
        assert rep_qualified["satisfied_count"] >= 1

        # Original extracted tender commercial obligations remain unchanged
        comm_after = client.get(f"/api/v1/tenders/{tender_id}/commercial-conditions").json()["items"]
        assert [c["original_wording"] for c in comm_after] == [c["original_wording"] for c in comm_before]

        # 3. Resolve a pre-bid clarification with notes and verify persistence
        clrs = client.get(f"/api/v1/tenders/{tender_id}/clarifications?status_filter=open").json()
        assert clrs["open_count"] >= 1
        target_clr_id = clrs["items"][0]["clarification_id"]

        resolved_res = client.post(
            f"/api/v1/tenders/{tender_id}/clarifications/{target_clr_id}/resolve",
            json={
                "resolution_notes": "Confirmed via client Addendum #2 email dated 2026-12-04.",
                "resolved_by": "sales-engineer-1",
            },
        )
        assert resolved_res.status_code == 200
        rj_clr = resolved_res.json()
        assert rj_clr["status"] == "resolved"
        assert "Addendum #2" in rj_clr["resolution_notes"]
        assert rj_clr["requires_user_action"] is False

        rep_after_resolve = client.get(f"/api/v1/tenders/{tender_id}/compliance/report").json()
        assert rep_after_resolve["resolved_clarifications_count"] >= 1
        assert rep_after_resolve["open_clarifications_count"] == clrs["open_count"] - 1


def test_non_usd_turnover_remains_unknown_against_usd_profile() -> None:
    text = "Average annual turnover for the last 3 years shall be at least INR 2 crore."
    condition = _cond(text)
    ast = parse_condition_ast(text, condition=condition)
    assert ast.unit == "INR"
    assert Decimal(str(ast.threshold_value)) == Decimal("20000000")
    profile = ManufacturerProfile(
        workspace_id="ws-synthetic", tender_pack_id=condition.tender_id,
        average_annual_turnover_usd=Decimal("30000000"),
    )
    result = evaluate_condition_ast(
        condition_id=condition.condition_id, category=condition.category.value,
        original_obligation=text, ast=ast, profile=profile,
    )
    assert result.truth_value == TruthValue.UNKNOWN
    assert "currency_compatible_profile:INR" in result.missing_inputs


def test_project_percentage_is_not_parsed_as_a_usd_amount() -> None:
    text = "Bidder shall have completed two similar projects each worth at least 60% of the estimated contract value."
    condition = _cond(text, category=CommercialCategory.TECHNICAL_EXPERIENCE)
    ast = parse_condition_ast(text, condition=condition)
    assert ast.unit != "USD"
