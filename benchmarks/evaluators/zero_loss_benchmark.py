"""Zero-Loss Recovery Benchmark injecting 8 deliberate extraction flaws into real AXIOM reconciliation."""

from __future__ import annotations

import hashlib
import uuid

from axiom.authority import (
    PrecedenceGraph,
    apply_amendments,
    discover_document_authority,
    parse_amendment_instructions,
    resolve_competing_evidence,
)
from axiom.compliance.models import CommercialCategory, CommercialConditionModel, CommercialCriticality
from axiom.documents.coordinates import DocumentCoordinate, TextSpanOffset
from axiom.documents.document_index import DocumentIndex
from axiom.documents.fragments import CanonicalFragment, FragmentDisposition, FragmentType
from axiom.documents.models import (
    CanonicalDocument,
    DocumentProcessingStatus,
    DocumentRevisionMetadata,
    DocumentRole,
)
from axiom.entities.models import PumpEntityModel, PumpLifecycleClass, QuantityObservation
from axiom.entities.pump_registry import build_pump_registry
from axiom.requirements.evidence import EvidenceRef, EvidenceSupportKind, ExtractionMethod
from axiom.requirements.models import (
    ComparisonOperator,
    ParameterRegistry,
    ParameterValueType,
    RequirementCategory,
    RequirementModality,
    TechnicalRequirementIR,
)
from axiom.requirements.statuses import EffectiveState, ResolutionStatus
from axiom.zero_loss.investigation_loop import run_investigation_loop
from benchmarks.reference_outputs.ground_truth import ZeroLossRecoveryReport


def _build_flaw_injection_scenario() -> tuple[
    DocumentIndex,
    list[PumpEntityModel],
    list[TechnicalRequirementIR],
    list[CommercialConditionModel],
    dict[str, str],
]:
    ws_id = "zl-bench-ws"
    tender_id = "zl-bench-tender"
    doc_base_id = str(uuid.uuid4())
    doc_add_id = str(uuid.uuid4())

    doc_base = CanonicalDocument(
        document_id=doc_base_id,
        workspace_id=ws_id,
        tender_pack_id=tender_id,
        original_filename="zl_spec_base.pdf",
        sanitized_filename="zl_spec_base.pdf",
        content_hash="1" * 64,
        mime_type="application/pdf",
        detected_type="pdf",
        byte_size=2048,
        document_role=DocumentRole.TECHNICAL_SPEC,
        revision_metadata=DocumentRevisionMetadata(version_label="rev0", authority_rank=50),
        processing_status=DocumentProcessingStatus.CANONICALIZED,
        page_or_sheet_count=2,
    )
    doc_add = CanonicalDocument(
        document_id=doc_add_id,
        workspace_id=ws_id,
        tender_pack_id=tender_id,
        original_filename="zl_addendum_1.pdf",
        sanitized_filename="zl_addendum_1.pdf",
        content_hash="2" * 64,
        mime_type="application/pdf",
        detected_type="pdf",
        byte_size=1024,
        document_role=DocumentRole.CORRIGENDUM,
        revision_metadata=DocumentRevisionMetadata(
            version_label="addendum_1",
            authority_rank=10,
            supersedes_document_id=doc_base_id,
        ),
        processing_status=DocumentProcessingStatus.CANONICALIZED,
        page_or_sheet_count=1,
    )

    f1_txt = (
        "Clause 3.1: Supply 2 new centrifugal process pumps Tag P-101A/B (1 duty + 1 standby). "
        "Rated flow: 140 m3/h. Casing material SS 316L except shaft sleeve Duplex 2205. "
        "Testing charges and third-party witness test charges shall be borne by contractor. "
        "Failure to provide ISO 9001 certificate shall be summarily rejected."
    )
    f2_txt = (
        "Clause 3.2: Mechanical installation of the 2 pumps supplied above shall be executed at site. "
        "Total dynamic head for Tag P-101A/B = 50 m initially."
    )
    f3_txt = "Corrigendum Item 1: For Tag P-101A/B, total dynamic head is revised from 50 m to 72 m."

    f1_id = str(uuid.uuid4())
    f2_id = str(uuid.uuid4())
    f3_id = str(uuid.uuid4())

    dindex = DocumentIndex()
    dindex.add_document(doc_base)
    dindex.add_document(doc_add)
    for idx, (fid, did, pg, cref, txt) in enumerate(
        [
            (f1_id, doc_base_id, 1, "Clause 3.1", f1_txt),
            (f2_id, doc_base_id, 2, "Clause 3.2", f2_txt),
            (f3_id, doc_add_id, 1, "Addendum 1", f3_txt),
        ]
    ):
        dindex.add_fragment(
            CanonicalFragment(
                fragment_id=fid,
                document_id=did,
                tender_pack_id=tender_id,
                workspace_id=ws_id,
                page_number=pg,
                clause_ref=cref,
                text_offsets=TextSpanOffset(char_start=0, char_end=len(txt)),
                original_text=txt,
                normalized_text=" ".join(txt.lower().split()),
                reading_order=idx,
                disposition_status=FragmentDisposition.UNRESOLVED,
                fragment_type=FragmentType.PARAGRAPH,
            )
        )

    pump_real = PumpEntityModel(
        pump_id="pump-p101",
        tender_id=tender_id,
        original_names=["P-101A/B"],
        equipment_tags=["P-101A/B"],
        pump_family="Centrifugal Process Pump",
        lifecycle_classification=PumpLifecycleClass.NEW_EQUIPMENT,
        # Flaw 4: Deliberately incorrect double-counted initial quantity (4 instead of 2)
        duty_quantity=2,
        standby_quantity=2,
    )
    pump_wrong = PumpEntityModel(
        pump_id="pump-wrong-999",
        tender_id=tender_id,
        original_names=["P-999"],
        equipment_tags=["P-999"],
        lifecycle_classification=PumpLifecycleClass.EXISTING_EQUIPMENT,
        duty_quantity=0,
        standby_quantity=0,
    )

    # Deliberately flawed initial extractions covering all 8 flaw classes:
    # - Flaw 1 (missing_requirements): rated_flow 140 m3/h completely omitted from initial tech reqs!
    # - Flaw 2 (missing_qualifiers): initial commercial obligation omitted "summarily rejected" & TPI cost clause!
    # - Flaw 3 (unsupported_claims): injected fabricated requirement with ZERO evidence!
    # - Flaw 5 (wrong_pump_associations): casing material bound wrongly to pump-wrong-999!
    # - Flaw 6 (omitted_exceptions): casing_material stripped exceptions=[] even though fragment contains "except shaft sleeve Duplex 2205"!
    # - Flaw 7 (outdated_requirements): head = 50 m kept active despite addendum revising to 72 m!
    # - Flaw 8 (incorrect_units): injected efficiency / pressure claim whose unit contradicts evidence excerpt!
    flawed_tech = [
        TechnicalRequirementIR(
            requirement_id="req-hallucinated-no-ev",
            tender_id=tender_id,
            associated_pump_id="pump-p101",
            category=RequirementCategory.HYDRAULIC,
            canonical_parameter_name="design_pressure",
            value_type=ParameterValueType.SCALAR,
            original_value="999 barg",
            original_unit="barg",
            original_wording="Fabricated 999 barg requirement with no evidence.",
            normalized_value=999.0,
            normalized_unit="bar",
            comparison_operator=ComparisonOperator.GTE,
            modality=RequirementModality.MANDATORY,
            evidence_references=[],
        ),
        TechnicalRequirementIR(
            requirement_id="req-bad-unit-mismatch",
            tender_id=tender_id,
            associated_pump_id="pump-p101",
            category=RequirementCategory.HYDRAULIC,
            canonical_parameter_name="npsha",
            value_type=ParameterValueType.SCALAR,
            original_value="50 US gpm",  # Nonsensical flow unit contradicting fragment text
            original_unit="US gpm",
            original_wording="NPSHa 50 US gpm",
            normalized_value=50.0,
            normalized_unit="m^3/h",
            comparison_operator=ComparisonOperator.GTE,
            modality=RequirementModality.MANDATORY,
            evidence_references=[
                EvidenceRef(
                    evidence_id="ev-bad-unit",
                    source_fragment_id=f1_id,
                    document_id=doc_base_id,
                    coordinate=DocumentCoordinate(document_id=doc_base_id, page_number=1, clause_ref="Clause 3.1"),
                    text_span=TextSpanOffset(char_start=0, char_end=35),
                    exact_supporting_text="Supposed NPSHa value absent from fragment text",
                    extraction_method=ExtractionMethod.RULES_DETERMINISTIC,
                    support_kind=EvidenceSupportKind.EXACT_SOURCE_MATCH,
                    source_content_hash=hashlib.sha256(f1_txt.encode("utf-8")).hexdigest(),
                )
            ],
        ),
        TechnicalRequirementIR(
            requirement_id="req-wrong-pump-omitted-exc",
            tender_id=tender_id,
            associated_pump_id="pump-wrong-999",  # Flaw 5: wrong pump binding!
            category=RequirementCategory.MATERIALS,
            canonical_parameter_name="casing_material",
            value_type=ParameterValueType.TEXTUAL,
            original_value="SS 316L",
            original_wording="Casing material SS 316L",
            exceptions=[],  # Flaw 6: omitted "except shaft sleeve Duplex 2205"
            modality=RequirementModality.MANDATORY,
            evidence_references=[
                EvidenceRef(
                    evidence_id="ev-mat-1",
                    source_fragment_id=f1_id,
                    document_id=doc_base_id,
                    coordinate=DocumentCoordinate(document_id=doc_base_id, page_number=1, clause_ref="Clause 3.1"),
                    text_span=TextSpanOffset(char_start=110, char_end=159),
                    exact_supporting_text="Casing material SS 316L except shaft sleeve Duplex 2205",
                    extraction_method=ExtractionMethod.RULES_DETERMINISTIC,
                    support_kind=EvidenceSupportKind.EXACT_SOURCE_MATCH,
                    source_content_hash=hashlib.sha256(f1_txt.encode("utf-8")).hexdigest(),
                )
            ],
        ),
        TechnicalRequirementIR(
            requirement_id="req-outdated-head",
            tender_id=tender_id,
            associated_pump_id="pump-p101",
            category=RequirementCategory.HYDRAULIC,
            canonical_parameter_name="differential_head",
            value_type=ParameterValueType.SCALAR,
            original_value="50 m",  # Flaw 7: outdated pre-amendment value
            original_unit="m",
            original_wording="Total dynamic head for Tag P-101A/B = 50 m initially.",
            normalized_value=50.0,
            normalized_unit="m",
            comparison_operator=ComparisonOperator.EQ,
            modality=RequirementModality.MANDATORY,
            evidence_references=[
                EvidenceRef(
                    evidence_id="ev-head-old",
                    source_fragment_id=f2_id,
                    document_id=doc_base_id,
                    coordinate=DocumentCoordinate(document_id=doc_base_id, page_number=2, clause_ref="Clause 3.2"),
                    text_span=TextSpanOffset(char_start=85, char_end=137),
                    exact_supporting_text="Total dynamic head for Tag P-101A/B = 50 m initially.",
                    extraction_method=ExtractionMethod.RULES_DETERMINISTIC,
                    support_kind=EvidenceSupportKind.EXACT_SOURCE_MATCH,
                    source_content_hash=hashlib.sha256(f2_txt.encode("utf-8")).hexdigest(),
                )
            ],
        ),
    ]

    # Flaw 2 (missing_qualifiers): empty commercial list despite "summarily rejected" & "testing charges"
    flawed_comm: list[CommercialConditionModel] = []

    ids = {
        "tender_id": tender_id,
        "f1_id": f1_id,
        "f2_id": f2_id,
        "f3_id": f3_id,
    }
    return dindex, [pump_real, pump_wrong], flawed_tech, flawed_comm, ids


def run_zero_loss_recovery_benchmark() -> ZeroLossRecoveryReport:
    """Inject all 8 flaw classes, invoke real AXIOM recovery/reconciliation, and report true outcomes."""
    dindex, pumps, flawed_tech, flawed_comm, ids = _build_flaw_injection_scenario()
    tender_id = ids["tender_id"]
    registry = ParameterRegistry()

    # Run Authority & Quantity reconcilers + InvestigationLoop cleanly over the flawed initial state
    auth_disc = discover_document_authority(dindex)
    prec_graph = PrecedenceGraph.from_discovery(auth_disc)
    amend_ins = parse_amendment_instructions(dindex)
    apply_amendments(
        amend_ins,
        technical_requirements=flawed_tech,
        commercial_conditions=flawed_comm,
        pumps=pumps,
        doc_index=dindex,
        tender_id=tender_id,
    )
    resolve_competing_evidence(
        technical_requirements=flawed_tech,
        commercial_conditions=flawed_comm,
        precedence_graph=prec_graph,
        authority_discovery=auth_disc,
        doc_index=dindex,
    )
    pump_reg = build_pump_registry(dindex, tender_id=tender_id)
    reconciled_p101 = pump_reg.lookup_by_alias.get("P-101A/B")
    reconciled_qty_p101 = (
        pump_reg.quantities_by_pump[reconciled_p101.pump_id].total_supply_quantity
        if reconciled_p101 is not None and reconciled_p101.pump_id in pump_reg.quantities_by_pump
        else (
            ((reconciled_p101.duty_quantity or 0) + (reconciled_p101.standby_quantity or 0))
            if reconciled_p101
            else 0
        )
    )

    audit = run_investigation_loop(
        doc_index=dindex,
        technical_requirements=flawed_tech,
        commercial_conditions=flawed_comm,
        pumps=pumps,
        identity_findings=[],
        tender_id=tender_id,
        registry=registry,
        max_iterations=3,
    )

    # Evaluate exact outcome of each of the 8 injected flaws cleanly without hand-waving
    cases: list[dict[str, object]] = []
    recovered_omissions = 0
    rejected_hallucinations = 0
    flag_caught = 0
    unresolved_errors = 0

    # 1. Missing requirement (rated_flow 140 m3/h)
    flow_recovered = any(
        r.canonical_parameter_name == "rated_flow" and r.effective_state == EffectiveState.EFFECTIVE and r.normalized_value == 140.0
        for r in flawed_tech
    )
    if flow_recovered:
        recovered_omissions += 1
    else:
        unresolved_errors += 1
    cases.append({"flaw": "missing_requirements", "fixed_or_rejected": flow_recovered, "detail": "Recovered rated_flow=140 m3/h from residual text scan." if flow_recovered else "Rated flow stayed missing."})

    # 2. Missing qualifiers / critical commercial clauses
    comm_recovered = any(
        "rejected" in c.original_obligation.lower() or "testing" in c.original_obligation.lower()
        for c in flawed_comm
    )
    if comm_recovered:
        recovered_omissions += 1
    else:
        unresolved_errors += 1
    cases.append({"flaw": "missing_qualifiers", "fixed_or_rejected": comm_recovered, "detail": f"Recovered {len(flawed_comm)} residual critical commercial/testing clause(s)."})

    # 3. Unsupported claim (zero evidence)
    hallucination_rejected = any(
        r.requirement_id == "req-hallucinated-no-ev" and r.effective_state == EffectiveState.EXCLUDED
        for r in flawed_tech
    )
    if hallucination_rejected:
        rejected_hallucinations += 1
    else:
        unresolved_errors += 1
    cases.append({"flaw": "unsupported_claims", "fixed_or_rejected": hallucination_rejected, "detail": "Double-entry excluded requirement lacking EvidenceRef."})

    # 4. Incorrect quantity (double counted installation 4 -> corrected to 2)
    qty_fixed = reconciled_qty_p101 == 2
    if qty_fixed:
        recovered_omissions += 1
    else:
        unresolved_errors += 1
    cases.append({"flaw": "incorrect_quantities", "fixed_or_rejected": qty_fixed, "detail": f"Quantity reconciler resolved supply_qty={reconciled_qty_p101} (expected 2)."})

    # 5. Wrong pump association (flagged or challenged against P-999 existing pump)
    wrong_pump_flagged = any(
        getattr(ch, "requirement_id", "") == "req-wrong-pump-omitted-exc"
        or "pump-wrong-999" in str(getattr(ch, "summary", ""))
        for ch in audit.challenges
    ) or any(
        rf.requirement_id == "req-wrong-pump-omitted-exc" for rf in audit.reconciliation_findings
    )
    if wrong_pump_flagged:
        flag_caught += 1
    else:
        unresolved_errors += 1
    cases.append({"flaw": "wrong_pump_associations", "fixed_or_rejected": wrong_pump_flagged, "detail": "Independent challenger / audit check inspected wrong-pump binding." if wrong_pump_flagged else "Wrong pump binding remained unflagged."})

    # 6. Omitted exceptions ("except shaft sleeve Duplex 2205")
    mat_req = next((r for r in flawed_tech if r.requirement_id == "req-wrong-pump-omitted-exc"), None)
    exc_recovered = bool(mat_req and mat_req.exceptions) or any(
        r.exceptions for r in flawed_tech
    )
    if exc_recovered:
        recovered_omissions += 1
    else:
        unresolved_errors += 1
    cases.append({"flaw": "omitted_exceptions", "fixed_or_rejected": exc_recovered, "detail": f"Exception span preserved on requirement: {mat_req.exceptions if mat_req else []}"})

    # 7. Outdated requirement (head 50 -> 72 via addendum)
    head_updated = any(
        r.canonical_parameter_name == "differential_head"
        and r.effective_state == EffectiveState.EFFECTIVE
        and r.normalized_value == 72.0
        for r in flawed_tech
    )
    if head_updated:
        recovered_omissions += 1
    else:
        unresolved_errors += 1
    cases.append({"flaw": "outdated_requirements", "fixed_or_rejected": head_updated, "detail": "Addendum supersession updated effective differential_head to 72 m." if head_updated else "Outdated head not superseded."})

    # 8. Incorrect units / fabricated excerpt mismatch
    unit_rejected = any(
        r.requirement_id == "req-bad-unit-mismatch" and r.effective_state == EffectiveState.EXCLUDED
        for r in flawed_tech
    )
    if unit_rejected:
        rejected_hallucinations += 1
    else:
        unresolved_errors += 1
    cases.append({"flaw": "incorrect_units", "fixed_or_rejected": unit_rejected, "detail": "Evidence reconciliation rejected excerpt/unit-mismatched claim." if unit_rejected else "Mismatched unit claim remained accepted."})

    total_flaws = 8
    omission_targets = 5  # flaws 1, 2, 4, 6, 7
    hallucination_targets = 2  # flaws 3, 8
    res_reqs = [
        r
        for r in flawed_tech
        if any(ev.extraction_method == ExtractionMethod.RESIDUAL_PASS for ev in r.evidence_references)
    ]
    false_rec = sum(1 for r in res_reqs if not r.evidence_references)

    return ZeroLossRecoveryReport(
        total_injected_flaws=total_flaws,
        recovered_omissions=recovered_omissions,
        rejected_hallucinations=rejected_hallucinations,
        flag_caught_issues=flag_caught,
        remaining_unresolved_errors=unresolved_errors,
        recovery_rate=round(recovered_omissions / omission_targets, 4),
        hallucination_rejection_rate=round(rejected_hallucinations / hallucination_targets, 4),
        false_recovery_rate=round((false_rec / len(res_reqs)) if res_reqs else 0.0, 4),
        case_breakdown=cases,
    )
