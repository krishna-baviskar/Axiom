"""Phase 2 acceptance tests for canonical document, requirement, entity, commercial, and validation IRs."""

from __future__ import annotations

import hashlib
from decimal import Decimal

import pytest

from axiom.compliance.models import (
    CommercialCategory,
    CommercialConditionModel,
    CommercialCriticality,
)
from axiom.documents import (
    BoundingBox,
    CanonicalDocument,
    CanonicalFragment,
    CanonicalTable,
    CellRangeRef,
    CrossReferenceEntry,
    CrossReferenceKind,
    CrossReferenceStatus,
    DocumentCoordinate,
    DocumentIndex,
    DocumentRole,
    DrawingSpatialNode,
    DrawingSpatialRelation,
    FragmentDisposition,
    FragmentType,
    ImageRegionRef,
    NeighborReferences,
    OcrQualityIndicators,
    ReferenceIndex,
    TableCellModel,
    TableHeaderPath,
    TableRowModel,
    TextSpanOffset,
)
from axiom.engineering.models import DerivedEngineeringCalculation, HypotheticalSimulation
from axiom.entities.models import (
    PumpEntityModel,
    PumpLifecycleClass,
    QuantityObservation,
    UnresolvedIdentityCandidate,
)
from axiom.requirements import (
    ComparisonOperator,
    DataOriginKind,
    EffectiveState,
    EvidenceRef,
    EvidenceSupportKind,
    ExtractedObservation,
    ExtractionMethod,
    LogicalConditionNode,
    MissingDataExplanation,
    OperatingCondition,
    ParameterRegistry,
    ParameterValueType,
    RelevantContextRef,
    RequirementCategory,
    RequirementModality,
    RequirementRevisionRecord,
    ResolutionStatus,
    TechnicalRequirementIR,
    ToleranceSpec,
    VerificationStatus,
)
from axiom.zero_loss.models import HumanReviewDecisionModel


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _make_evidence(
    evidence_id: str,
    fragment_id: str,
    doc_id: str,
    excerpt: str,
    support_kind: EvidenceSupportKind = EvidenceSupportKind.EXACT_SOURCE_MATCH,
    entity_verified: bool = True,
) -> EvidenceRef:
    coord = DocumentCoordinate(
        document_id=doc_id,
        page_number=2,
        bbox=BoundingBox(x0=10.0, y0=20.0, x1=210.0, y1=45.0, unit="pt"),
        text_span=TextSpanOffset(char_start=0, char_end=len(excerpt)),
        clause_ref="4.2.1",
    )
    return EvidenceRef(
        evidence_id=evidence_id,
        source_fragment_id=fragment_id,
        document_id=doc_id,
        coordinate=coord,
        text_span=TextSpanOffset(char_start=0, char_end=len(excerpt)),
        exact_supporting_text=excerpt,
        bbox=coord.bbox,
        extraction_method=ExtractionMethod.RULES_DETERMINISTIC,
        support_kind=support_kind,
        source_content_hash=_sha256(excerpt),
        relevant_context_refs=[
            RelevantContextRef(
                context_kind="pump_tag_binding",
                fragment_id=fragment_id,
                document_id=doc_id,
                summary_text="Header row binds column to Tag P-101A/B",
            )
        ],
        entity_binding_verified=entity_verified,
        entity_binding_rationale="Tag column matches entity P-101A/B",
    )


def test_canonical_document_fragment_indexes_and_drawing_spatial() -> None:
    doc = CanonicalDocument(
        document_id="doc-1",
        workspace_id="ws-1",
        tender_pack_id="pack-1",
        original_filename="GA_Drawing_01.png",
        sanitized_filename="GA_Drawing_01.png",
        content_hash=_sha256("image-bytes"),
        mime_type="image/png",
        detected_type="png",
        byte_size=1024,
        document_role=DocumentRole.DRAWING,
        page_or_sheet_count=1,
    )
    region = ImageRegionRef(
        region_id="reg-title",
        page_number=1,
        region_kind="title_block",
        bbox=BoundingBox(x0=100, y0=200, x1=500, y1=320, unit="px", page_width=1000, page_height=800),
        dpi=300,
    )
    node1 = DrawingSpatialNode(
        node_id="n1",
        label_text="NOZZLE DISCHARGE",
        extracted_value="150",
        unit="mm",
        node_kind="nozzle",
        bbox=BoundingBox(x0=120, y0=210, x1=220, y1=240, unit="px"),
        image_region=region,
    )
    node2 = DrawingSpatialNode(
        node_id="n2",
        label_text="FLANGE RATING ANSI 300#",
        extracted_value="300#",
        node_kind="callout",
        bbox=BoundingBox(x0=230, y0=210, x1=360, y1=240, unit="px"),
        image_region=region,
    )
    rel = DrawingSpatialRelation(
        source_node_id="n2",
        target_node_id="n1",
        relation_kind="callout_for",
        distance_px=10.0,
    )
    frag1 = CanonicalFragment(
        fragment_id="frag-1",
        document_id="doc-1",
        tender_pack_id="pack-1",
        workspace_id="ws-1",
        page_number=1,
        bbox=region.bbox,
        text_offsets=TextSpanOffset(char_start=0, char_end=36, token_start=0, token_end=5),
        original_text="NOZZLE DISCHARGE 150 mm ANSI 300#",
        normalized_text="nozzle discharge 150 mm ansi 300#",
        reading_order=0,
        heading_hierarchy=["General Arrangement", "Nozzle Schedule"],
        neighbor_refs=NeighborReferences(next_fragment_id="frag-2"),
        ocr_quality=OcrQualityIndicators(
            ocr_used=True,
            engine_name="paddleocr",
            dpi=300,
            mean_confidence=0.92,
            min_confidence=0.84,
        ),
        fragment_type=FragmentType.CALLOUT,
        disposition_status=FragmentDisposition.TECHNICAL_REQUIREMENT,
        drawing_spatial_nodes=[node1, node2],
        drawing_spatial_relations=[rel],
    )
    frag2 = CanonicalFragment(
        fragment_id="frag-2",
        document_id="doc-1",
        tender_pack_id="pack-1",
        workspace_id="ws-1",
        page_number=1,
        cell_range=CellRangeRef(
            sheet_name="Schedule",
            start_row=2,
            start_col=1,
            end_row=2,
            end_col=4,
            a1_notation="Schedule!A2:D2",
        ),
        text_offsets=TextSpanOffset(char_start=0, char_end=15),
        original_text="See Clause 4.2.",
        normalized_text="see clause 4.2.",
        reading_order=1,
        neighbor_refs=NeighborReferences(prev_fragment_id="frag-1"),
        fragment_type=FragmentType.TABLE_ROW,
    )

    doc_idx = DocumentIndex()
    doc_idx.add_document(doc)
    doc_idx.add_fragment(frag2)
    doc_idx.add_fragment(frag1)

    ordered = doc_idx.fragments_for_document("doc-1")
    assert [f.fragment_id for f in ordered] == ["frag-1", "frag-2"]
    assert doc_idx.get_neighbors("frag-1")[1].fragment_id == "frag-2"
    assert frag1.drawing_spatial_relations[0].relation_kind == "callout_for"

    ref_idx = ReferenceIndex()
    ref_idx.add(
        CrossReferenceEntry(
            reference_id="ref-1",
            source_document_id="doc-1",
            source_fragment_id="frag-2",
            raw_citation="Clause 4.2",
            target_kind=CrossReferenceKind.CLAUSE,
            target_identifier="4.2",
            resolution_status=CrossReferenceStatus.UNRESOLVED,
        )
    )
    assert len(ref_idx.unresolved_references()) == 1

    table = CanonicalTable(
        table_id="tbl-1",
        document_id="doc-1",
        tender_pack_id="pack-1",
        sheet_name="Schedule",
        headers=[TableHeaderPath(col_index=0, header_levels=["Tag"], column_role="identifier")],
        rows=[
            TableRowModel(
                row_index=1,
                row_label="P-101A",
                cells=[TableCellModel(row_index=1, col_index=0, cell_ref="A2", raw_text="P-101A")],
            )
        ],
    )
    assert table.rows[0].cells[0].raw_text == "P-101A"


def test_original_and_normalized_coexist_multiple_evidence_and_revisions() -> None:
    ev_datasheet = _make_evidence("ev-1", "frag-ds", "doc-ds", "Rated Flow: 150 USGPM")
    ev_corrigendum = _make_evidence(
        "ev-2",
        "frag-corr",
        "doc-corr",
        "Corrigendum 1: Minimum continuous flow 150 USGPM verified",
        support_kind=EvidenceSupportKind.CORRIGENDUM_OVERRIDE,
    )
    rev1 = RequirementRevisionRecord(
        revision_num=1,
        source_document_id="doc-ds",
        source_fragment_id="frag-ds",
        change_type="created",
        new_value_summary="120 USGPM",
        rationale="Base datasheet specification",
    )
    rev2 = RequirementRevisionRecord(
        revision_num=2,
        source_document_id="doc-corr",
        source_fragment_id="frag-corr",
        change_type="amended",
        previous_value_summary="120 USGPM",
        new_value_summary="150 USGPM",
        rationale="Amended by Corrigendum 1",
        effective_date_str="2026-11-15",
    )

    req = TechnicalRequirementIR(
        requirement_id="req-flow-1",
        tender_id="pack-1",
        associated_pump_id="pump-1",
        category=RequirementCategory.HYDRAULIC,
        canonical_parameter_name="rated_flow",
        original_wording="Rated capacity shall be 150 USGPM minimum at rated head.",
        original_value="150",
        original_unit="USGPM",
        normalized_value=Decimal("34.0687"),
        normalized_unit="m^3/h",
        value_type=ParameterValueType.SCALAR,
        comparison_operator=ComparisonOperator.GTE,
        lower_bound=Decimal("34.0687"),
        tolerance=ToleranceSpec(plus=Decimal("5"), minus=Decimal("0"), unit="%", basis="percentage"),
        operating_condition=OperatingCondition(case_name="rated", temperature="65 C"),
        modality=RequirementModality.MANDATORY,
        evidence_references=[ev_datasheet, ev_corrigendum],
        resolution_status=ResolutionStatus.VERIFIED,
        verification_status=VerificationStatus.CROSS_CHECKED,
        current_revision_num=2,
        revision_metadata=rev2,
        revision_history=[rev1, rev2],
        effective_state=EffectiveState.EFFECTIVE,
    )

    assert req.original_value == "150"
    assert req.original_unit == "USGPM"
    assert req.normalized_value == Decimal("34.0687")
    assert req.normalized_unit == "m^3/h"
    assert len(req.evidence_references) == 2
    assert req.revision_history[0].new_value_summary == "120 USGPM"
    assert req.revision_history[1].previous_value_summary == "120 USGPM"


def test_one_fragment_supports_multiple_obligations_and_unknown_fields() -> None:
    registry = ParameterRegistry()
    custom_def = registry.register_custom_parameter(
        "acoustic_enclosure_db_limit",
        category=RequirementCategory.UNUSUAL_BESPOKE,
        expected_value_type=ParameterValueType.SCALAR,
        canonical_unit="dBA",
    )
    assert custom_def.is_core_pump_param is False

    shared_excerpt = "Pump skid shall meet API 610 12th Ed and noise <= 82 dBA at 1 m."
    ev_a = _make_evidence("ev-a", "frag-shared", "doc-spec", shared_excerpt)
    ev_b = _make_evidence(
        "ev-b",
        "frag-shared",
        "doc-spec",
        shared_excerpt,
        support_kind=EvidenceSupportKind.SEMANTIC_SUPPORT,
    )

    req_std = TechnicalRequirementIR(
        requirement_id="req-std",
        tender_id="pack-1",
        category=RequirementCategory.MECHANICAL,
        canonical_parameter_name="design_standard",
        original_wording=shared_excerpt,
        original_value="API 610 12th Ed",
        normalized_value="API_610_12",
        value_type=ParameterValueType.CATEGORICAL,
        evidence_references=[ev_a],
    )
    req_noise = TechnicalRequirementIR(
        requirement_id="req-noise",
        tender_id="pack-1",
        category=RequirementCategory.UNUSUAL_BESPOKE,
        canonical_parameter_name="acoustic_enclosure_db_limit",
        is_custom_unseen_parameter=True,
        original_wording=shared_excerpt,
        original_value="82",
        original_unit="dBA",
        normalized_value=Decimal("82"),
        normalized_unit="dBA",
        value_type=ParameterValueType.SCALAR,
        comparison_operator=ComparisonOperator.LTE,
        evidence_references=[ev_b],
    )
    assert req_std.evidence_references[0].source_fragment_id == "frag-shared"
    assert req_noise.evidence_references[0].source_fragment_id == "frag-shared"
    assert req_noise.is_custom_unseen_parameter is True


def test_compound_logical_conditions_and_commercial_serialization() -> None:
    logic = LogicalConditionNode(
        node_type="and",
        children=[
            LogicalConditionNode(
                node_type="predicate",
                field="annual_turnover",
                operator=ComparisonOperator.GTE,
                value="5000000",
                unit="USD",
                raw_clause="Average annual turnover >= 5,000,000 USD over 3 years",
            ),
            LogicalConditionNode(
                node_type="or",
                children=[
                    LogicalConditionNode(
                        node_type="predicate",
                        field="oem_experience_years",
                        operator=ComparisonOperator.GTE,
                        value=10,
                        unit="years",
                    ),
                    LogicalConditionNode(
                        node_type="not",
                        children=[
                            LogicalConditionNode(
                                node_type="predicate",
                                field="joint_venture_lead_share",
                                operator=ComparisonOperator.LT,
                                value=51,
                                unit="%",
                            )
                        ],
                    ),
                ],
            ),
        ],
    )
    ev = _make_evidence("ev-c", "frag-comm", "doc-comm", "Turnover >= 5M USD and 10y OEM or JV>=51%")
    cond = CommercialConditionModel(
        condition_id="comm-1",
        tender_id="pack-1",
        category=CommercialCategory.FINANCIAL_ELIGIBILITY,
        original_obligation="Bidder must show 5M USD turnover and either 10y OEM or JV lead >= 51%.",
        responsible_party="Bidder",
        required_action="Submit audited financial statements and OEM reference certificates",
        threshold=Decimal("5000000"),
        operator=ComparisonOperator.GTE,
        measurement_unit="USD",
        criticality=CommercialCriticality.DEALBREAKER,
        criticality_reason="Automatic bid disqualification if unmet",
        logical_condition_tree=logic,
        evidence=[ev],
    )
    raw_json = cond.model_dump_json()
    restored = CommercialConditionModel.model_validate_json(raw_json)
    assert restored.logical_condition_tree is not None
    assert restored.logical_condition_tree.node_type == "and"
    assert restored.logical_condition_tree.children[1].node_type == "or"
    assert restored.logical_condition_tree.children[1].children[1].node_type == "not"


def test_missing_vs_unreadable_and_separated_data_origins() -> None:
    not_stated_req = TechnicalRequirementIR(
        requirement_id="req-missing-npsha",
        tender_id="pack-1",
        category=RequirementCategory.HYDRAULIC,
        canonical_parameter_name="npsha",
        original_wording="No NPSHa value found across all uploaded documents.",
        original_value="not_stated_after_search",
        value_type=ParameterValueType.SCALAR,
        resolution_status=ResolutionStatus.NOT_STATED_AFTER_SEARCH,
        missing_explanation=MissingDataExplanation(
            status=ResolutionStatus.NOT_STATED_AFTER_SEARCH,
            reason="Exhaustive scan of datasheets and technical specs found no NPSHa value.",
            searched_document_ids=["doc-ds", "doc-spec"],
            recommended_action="Raise pre-bid technical clarification for suction NPSHa.",
        ),
    )
    unreadable_req = TechnicalRequirementIR(
        requirement_id="req-blurry-head",
        tender_id="pack-1",
        category=RequirementCategory.HYDRAULIC,
        canonical_parameter_name="differential_head",
        original_wording="[UNREADABLE SCAN REGION]",
        original_value="unreadable",
        value_type=ParameterValueType.SCALAR,
        resolution_status=ResolutionStatus.UNREADABLE,
        missing_explanation=MissingDataExplanation(
            status=ResolutionStatus.UNREADABLE,
            reason="Scanned drawing cell OCR confidence 0.18 below minimum threshold.",
            unreadable_region_ids=["reg-head-cell"],
            recommended_action="Request clean native vector PDF or higher resolution drawing.",
        ),
    )
    assert not_stated_req.resolution_status != unreadable_req.resolution_status
    assert not_stated_req.missing_explanation is not None
    assert unreadable_req.missing_explanation is not None

    ev = _make_evidence("ev-p", "frag-p", "doc-ds", "2 x 100% Crude Charge Pumps", entity_verified=True)
    pump = PumpEntityModel(
        pump_id="pump-1",
        tender_id="pack-1",
        original_names=["Crude Charge Pump"],
        equipment_tags=["TAG-A", "TAG-B"],
        lifecycle_classification=PumpLifecycleClass.NEW_EQUIPMENT,
        quantity_observations=[
            QuantityObservation(quantity_kind="duty", count=1, raw_text="1 duty", evidence=ev),
            QuantityObservation(quantity_kind="standby", count=1, raw_text="1 standby", evidence=ev),
        ],
        duty_quantity=1,
        standby_quantity=1,
        evidence=[ev],
        unresolved_identity_candidates=[
            UnresolvedIdentityCandidate(
                candidate_tag="CHARGE-AUX-1",
                similarity_score=0.61,
                matching_signals=["fluid=crude"],
                conflict_reason="Different pressure rating in appendix",
                evidence_refs=[ev],
            )
        ],
    )
    assert pump.duty_quantity == 1

    obs = ExtractedObservation(
        observation_id="obs-1",
        tender_id="pack-1",
        raw_parameter_name="flow",
        raw_wording="150 USGPM",
        raw_value="150",
        raw_unit="USGPM",
        evidence=ev,
        confidence=0.98,
    )
    calc = DerivedEngineeringCalculation(
        calculation_id="calc-1",
        tender_id="pack-1",
        pump_id="pump-1",
        calculation_name="hydraulic_power_kw",
        status="pass",
        input_requirement_ids=["req-flow-1"],
        inputs_used={"flow_m3_h": "34.0687"},
        explicit_assumptions={"pump_efficiency_pct": "75.0"},
        result_value=Decimal("12.4"),
        result_unit="kW",
        explanation="Calculated independently from extracted facts.",
    )
    sim = HypotheticalSimulation(
        simulation_id="sim-1",
        tender_id="pack-1",
        pump_id="pump-1",
        scenario_name="High Viscosity Crude What-If",
        overrides={"viscosity_cp": "45.0"},
        derived_calculations=[calc],
    )
    review = HumanReviewDecisionModel(
        decision_id="rev-1",
        tender_id="pack-1",
        target_type="requirement",
        target_id="req-flow-1",
        decision="approve",
        rationale="Verified against Corrigendum 1.",
    )
    assert obs.origin_kind == DataOriginKind.EXTRACTED_OBSERVATION
    assert calc.origin_kind == DataOriginKind.DERIVED_ENGINEERING_CALCULATION
    assert sim.origin_kind == DataOriginKind.HYPOTHETICAL_SIMULATION
    assert review.origin_kind == DataOriginKind.HUMAN_REVIEW_DECISION

    with pytest.raises(ValueError):
        LogicalConditionNode(node_type="not", children=[])
