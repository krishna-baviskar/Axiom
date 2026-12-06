"""Phase 5 tests: entity resolution, lifecycle classification, quantities, authority, amendments, and determinism."""

from __future__ import annotations

import hashlib
from pathlib import Path

import openpyxl
import pymupdf
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from axiom.authority import (
    AmendmentChangeType,
    PrecedenceGraph,
    apply_amendments,
    build_effective_view_at_revision,
    build_revision_checkpoints,
    discover_document_authority,
    parse_amendment_instructions,
    resolve_competing_evidence,
)
from axiom.core.config import Settings
from axiom.documents import (
    CanonicalDocument,
    CanonicalFragment,
    DocumentCoordinate,
    DocumentIndex,
    DocumentRole,
    FragmentType,
    TextSpanOffset,
)
from axiom.documents.models import DocumentRevisionMetadata
from axiom.entities import PumpLifecycleClass, RelationType, build_pump_registry, resolve_cross_references
from axiom.intelligence import HybridExtractionPipeline
from axiom.main import create_app
from axiom.requirements.statuses import EffectiveState, ResolutionStatus


def _sha(txt: str) -> str:
    return hashlib.sha256(txt.encode("utf-8")).hexdigest()


def _make_doc(
    doc_id: str,
    filename: str,
    role: DocumentRole,
    rank: int,
    *,
    is_amendment: bool = False,
    amendment_seq: int | None = None,
    issue_date: str | None = None,
) -> CanonicalDocument:
    return CanonicalDocument(
        document_id=doc_id,
        workspace_id="ws-p5",
        tender_pack_id="pack-p5",
        original_filename=filename,
        sanitized_filename=filename,
        content_hash=_sha(f"{filename}:{doc_id}"),
        mime_type="application/pdf",
        detected_type="pdf",
        byte_size=512,
        document_role=role,
        revision_metadata=DocumentRevisionMetadata(
            authority_rank=rank,
            is_amendment=is_amendment,
            amendment_number=amendment_seq,
            issue_date_str=issue_date,
        ),
    )


def _make_frag(
    frag_id: str,
    doc_id: str,
    text: str,
    *,
    page: int = 1,
    order: int = 0,
    sheet_name: str | None = None,
    clause_ref: str | None = None,
    headings: list[str] | None = None,
    table_headers: list[str] | None = None,
) -> CanonicalFragment:
    return CanonicalFragment(
        fragment_id=frag_id,
        document_id=doc_id,
        tender_pack_id="pack-p5",
        workspace_id="ws-p5",
        page_number=page,
        sheet_name=sheet_name,
        reading_order=order,
        fragment_type=FragmentType.TABLE_ROW if table_headers else FragmentType.PARAGRAPH,
        clause_ref=clause_ref,
        heading_hierarchy=headings or ([] if not clause_ref else [f"Clause {clause_ref}"]),
        associated_table_headers=table_headers or [],
        coordinate=DocumentCoordinate(
            document_id=doc_id,
            page_number=page,
            sheet_name=sheet_name,
            text_span=TextSpanOffset(char_start=0, char_end=len(text)),
        ),
        text_offsets=TextSpanOffset(char_start=0, char_end=len(text)),
        original_text=text,
        normalized_text=text,
        content_hash=_sha(text),
    )


def test_aliases_merge_while_similar_distinct_pumps_avoid_transitive_merge() -> None:
    idx = DocumentIndex()
    spec = _make_doc("d1", "Spec.pdf", DocumentRole.TECHNICAL_SPEC, 40)
    ds = _make_doc("d2", "Datasheet.xlsx", DocumentRole.DATASHEET, 30)
    idx.add_document(spec)
    idx.add_document(ds)

    # Same pump P-101A referenced via tag + name + datasheet + location
    idx.add_fragment(_make_frag("f1", "d1", "Boiler Feed Water Pump P-101A (DS-BFW-01) in Area 100. Rated Flow: 180 m3/h.", order=1))
    idx.add_fragment(_make_frag("f2", "d2", "Service: Boiler Feed Water Pump | Datasheet: DS-BFW-01 | Area 100 | Qty: 2 Nos", order=2, sheet_name="BFW"))

    # Distinct pumps P-201A and P-201B with identical family phrase + incompatible duty flow -> MUST NOT merge transitively
    idx.add_fragment(_make_frag("f3", "d1", "Centrifugal Transfer Pump P-201A in Area 200. Rated Flow: 60 m3/h.", order=3))
    idx.add_fragment(_make_frag("f4", "d1", "Centrifugal Transfer Pump P-201B in Area 200. Rated Flow: 250 m3/h.", order=4))
    # Uncertain untagged description similar to both -> preserved separately with ambiguity finding
    idx.add_fragment(_make_frag("f5", "d2", "Transfer Centrifugal Pump unit standby skid in Area 200.", order=5, sheet_name="Notes"))

    reg = build_pump_registry(idx, tender_id="pack-p5")
    bfw_pumps = [p for p in reg.pumps if "P-101A" in p.equipment_tags]
    assert len(bfw_pumps) == 1
    assert any("Boiler Feed Water Pump" in nm for nm in bfw_pumps[0].original_names)

    tags_found = {t for p in reg.pumps for t in p.equipment_tags}
    assert {"P-101A", "P-201A", "P-201B"}.issubset(tags_found)

    p201a = next(p for p in reg.pumps if "P-201A" in p.equipment_tags)
    p201b = next(p for p in reg.pumps if "P-201B" in p.equipment_tags)
    assert p201a.pump_id != p201b.pump_id
    # Anti-transitivity + uncertainty isolation: uncertain mention did NOT collapse P-201A and P-201B
    assert len(reg.pumps) >= 4
    assert len(reg.ambiguity_findings) >= 1


def test_quantity_reconciliation_existing_dismantle_installation_and_superseded_sheet() -> None:
    idx = DocumentIndex()
    boq = _make_doc("d-boq", "BOQ.xlsx", DocumentRole.BOQ_SCHEDULE, 35)
    services = _make_doc("d-srv", "Services_Scope.pdf", DocumentRole.TECHNICAL_SPEC, 45)
    idx.add_document(boq)
    idx.add_document(services)

    # Supply vs installation separation for P-301
    idx.add_fragment(
        _make_frag(
            "f-sup",
            "d-boq",
            "BOQ Item 1.1: Supply of Centrifugal Booster Pump P-301 Qty: 2 Nos (1 Duty + 1 Standby).",
            order=1,
            sheet_name="BOQ_Supply",
        )
    )
    idx.add_fragment(
        _make_frag(
            "f-ins",
            "d-srv",
            "Erection, installation and commissioning of Centrifugal Booster Pump P-301 Qty: 2 Nos.",
            order=2,
        )
    )
    # Superseded sheet must NOT inflate supplied quantity
    idx.add_fragment(
        _make_frag(
            "f-obs",
            "d-boq",
            "Superseded preliminary estimate: Booster Pump P-301 Qty: 6 Nos.",
            order=3,
            sheet_name="Schedule (Superseded)",
        )
    )
    # Existing & dismantle pumps vs proposed replacement pump
    idx.add_fragment(
        _make_frag(
            "f-ex",
            "d-srv",
            "Existing Cooling Water Pump P-901 is currently installed on north deck (Qty: 2 Nos).",
            order=4,
        )
    )
    idx.add_fragment(
        _make_frag(
            "f-dis",
            "d-srv",
            "Dismantling and removal of old Slurry Pump P-900 Qty: 1 Nos.",
            order=5,
        )
    )
    idx.add_fragment(
        _make_frag(
            "f-new",
            "d-boq",
            "Supply of Replacement Cooling Water Pump P-902 Qty: 1 Nos.",
            order=6,
            sheet_name="BOQ_Supply",
        )
    )

    reg = build_pump_registry(idx, tender_id="pack-p5")
    p301 = next(p for p in reg.pumps if "P-301" in p.equipment_tags and p.lifecycle_classification == PumpLifecycleClass.NEW_EQUIPMENT)
    rec = reg.quantities_by_pump[p301.pump_id]
    assert rec.total_supply_quantity == 2  # Never 2 + 2 (installation) and never 6 (superseded)
    assert rec.operating_quantity == 1
    assert rec.standby_quantity == 1
    assert rec.installation_quantity == 2

    p901 = next(p for p in reg.pumps if "P-901" in p.equipment_tags)
    p900 = next(p for p in reg.pumps if "P-900" in p.equipment_tags)
    p902 = next(p for p in reg.pumps if "P-902" in p.equipment_tags)
    assert p901.lifecycle_classification == PumpLifecycleClass.EXISTING_EQUIPMENT
    assert p900.lifecycle_classification == PumpLifecycleClass.DISMANTLE
    assert p902.lifecycle_classification == PumpLifecycleClass.NEW_EQUIPMENT
    assert reg.quantities_by_pump[p902.pump_id].total_supply_quantity == 1


def test_multiple_and_partial_amendments_preserve_unaffected_clauses() -> None:
    idx = DocumentIndex()
    spec = _make_doc("d-spec", "Spec.pdf", DocumentRole.TECHNICAL_SPEC, 40)
    corr1 = _make_doc("d-c1", "Corrigendum_1.pdf", DocumentRole.CORRIGENDUM, 10, is_amendment=True, amendment_seq=1, issue_date="2026-10-05")
    corr2 = _make_doc("d-c2", "Corrigendum_2.pdf", DocumentRole.CORRIGENDUM, 10, is_amendment=True, amendment_seq=2, issue_date="2026-10-12")
    idx.add_document(spec)
    idx.add_document(corr1)
    idx.add_document(corr2)

    idx.add_fragment(_make_frag("fs-1", "d-spec", "Clause 4.1: Chemical Dosing Pump P-501 Rated Flow: 100 m3/h.", page=1, order=1, clause_ref="4.1"))
    idx.add_fragment(_make_frag("fs-2", "d-spec", "Clause 4.2: Chemical Dosing Pump P-501 Total Dynamic Head: 50 m.", page=1, order=2, clause_ref="4.2"))
    idx.add_fragment(_make_frag("fs-3", "d-spec", "Clause 4.3: Chemical Dosing Pump P-501 Casing Material: SS316L.", page=1, order=3, clause_ref="4.3"))
    idx.add_fragment(_make_frag("fc-1", "d-c1", "CORRIGENDUM NO. 1: Clause 4.1 on P-501 - For '100 m3/h', please read as '140 m3/h'.", page=1, order=1))
    idx.add_fragment(_make_frag("fc-2", "d-c2", "CORRIGENDUM NO. 2: Clause 4.1 on P-501 revised from 140 m3/h to 165 m3/h.", page=1, order=1))

    res = HybridExtractionPipeline(Settings(_env_file=None)).extract(doc_index=idx, tender_id="pack-amend")

    flow_reqs = [r for r in res.technical_requirements if r.canonical_parameter_name == "rated_flow" and r.effective_state == EffectiveState.EFFECTIVE]
    assert len(flow_reqs) == 1
    assert flow_reqs[0].original_value == "165"
    assert len(flow_reqs[0].revision_history) == 3
    assert [rv.new_value_summary for rv in flow_reqs[0].revision_history] == ["100 m3/h", "140 m3/h", "165 m3/h"]

    # Partial amendment guarantee: Clauses 4.2 and 4.3 untouched
    head_req = next(r for r in res.technical_requirements if r.canonical_parameter_name == "differential_head")
    mat_req = next(r for r in res.technical_requirements if r.canonical_parameter_name == "casing_material")
    assert head_req.original_value == "50"
    assert head_req.effective_state == EffectiveState.EFFECTIVE
    assert "SS316L" in mat_req.original_value

    # Time Machine reconstructs Rev 1 vs latest Rev 3
    view_rev1 = build_effective_view_at_revision(
        technical_requirements=res.technical_requirements,
        commercial_conditions=res.commercial_conditions,
        checkpoints=res.revision_checkpoints,
        doc_index=idx,
        graph=res.relationship_graph,
        checkpoint_index=0,
    )
    flow_rev1 = next(i for i in view_rev1.items if i.parameter_or_category == "rated_flow")
    assert flow_rev1.effective_value_at_revision == "100 m3/h"


def test_unresolved_authority_conflicts_and_precedence_cycles() -> None:
    idx = DocumentIndex()
    doc_a = _make_doc("d-a", "Spec_A.pdf", DocumentRole.TECHNICAL_SPEC, 40)
    doc_b = _make_doc("d-b", "Datasheet_B.pdf", DocumentRole.DATASHEET, 40)
    idx.add_document(doc_a)
    idx.add_document(doc_b)

    # Equal rank without hierarchy AND contradictory precedence declarations -> cycle conflict!
    idx.add_fragment(_make_frag("fa-1", "d-a", "Technical Specification supersedes Datasheet in the event of conflict. Pump P-601 Rated Flow: 120 m3/h."))
    idx.add_fragment(_make_frag("fb-1", "d-b", "Datasheet governs over Technical Specification in case of ambiguity. Pump P-601 Rated Flow: 185 m3/h."))

    res = HybridExtractionPipeline(Settings(_env_file=None)).extract(doc_index=idx, tender_id="pack-cycle")
    assert any(f.finding_type == "authority_cycle_conflict" for f in res.authority_findings)
    conflicting = [r for r in res.technical_requirements if r.resolution_status == ResolutionStatus.CONFLICTING]
    assert len(conflicting) == 2

    # Separate check: same equal rank with NO precedence rule anywhere -> unresolved_authority_conflict
    idx2 = DocumentIndex()
    idx2.add_document(_make_doc("d-1", "Spec_1.pdf", DocumentRole.UNKNOWN, 50))
    idx2.add_document(_make_doc("d-2", "Spec_2.pdf", DocumentRole.UNKNOWN, 50))
    idx2.add_fragment(_make_frag("f-1", "d-1", "Pump P-701 Total Dynamic Head: 40 m."))
    idx2.add_fragment(_make_frag("f-2", "d-2", "Pump P-701 Total Dynamic Head: 85 m."))
    res2 = HybridExtractionPipeline(Settings(_env_file=None)).extract(doc_index=idx2, tender_id="pack-tie")
    assert any(f.finding_type == "unresolved_authority_conflict" for f in res2.authority_findings)
    assert all(r.resolution_status == ResolutionStatus.CONFLICTING for r in res2.technical_requirements)


def test_upload_order_independence_determinism() -> None:
    docs = [
        _make_doc("d1", "01_NIT.pdf", DocumentRole.COMMERCIAL_TERMS, 30),
        _make_doc("d2", "02_Spec.pdf", DocumentRole.TECHNICAL_SPEC, 40),
        _make_doc("d3", "03_BOQ.xlsx", DocumentRole.BOQ_SCHEDULE, 35),
        _make_doc("d4", "04_Corr1.pdf", DocumentRole.CORRIGENDUM, 10, is_amendment=True, amendment_seq=1),
    ]
    frags = [
        _make_frag("x1", "d1", "Bid Security / EMD of USD 50,000 is mandatory.", order=1),
        _make_frag("x2", "d2", "Process Pump P-801 Rated Flow: 210 m3/h. Casing Material: CF8M.", order=1, clause_ref="5.1"),
        _make_frag("x3", "d3", "Supply of Process Pump P-801 Qty: 3 Nos (2 Duty + 1 Standby).", order=1, sheet_name="BOQ"),
        _make_frag("x4", "d4", "CORRIGENDUM NO. 1: For '210 m3/h', read as '240 m3/h' on P-801 Clause 5.1.", order=1),
    ]

    def run_for_order(doc_order: list[CanonicalDocument], frag_order: list[CanonicalFragment]) -> tuple:
        idx = DocumentIndex()
        for d in doc_order:
            idx.add_document(d)
        for f in frag_order:
            idx.add_fragment(f)
        out = HybridExtractionPipeline(Settings(_env_file=None)).extract(doc_index=idx, tender_id="pack-det")
        pump_sig = tuple(
            sorted(
                (tuple(p.equipment_tags), out.quantities_by_pump[p.pump_id].total_supply_quantity)
                for p in out.pumps
            )
        )
        req_sig = tuple(
            sorted(
                (r.canonical_parameter_name, r.original_value, r.effective_state.value, len(r.revision_history))
                for r in out.technical_requirements
            )
        )
        edge_sig = tuple(
            sorted(
                (e.relation_type.value, e.source_type, e.target_type)
                for e in out.relationship_graph.edges
            )
        )
        return (pump_sig, req_sig, edge_sig, len(out.authority_findings), len(out.revision_checkpoints))

    sig_forward = run_for_order(docs, frags)
    sig_reverse = run_for_order(list(reversed(docs)), list(reversed(frags)))
    assert sig_forward == sig_reverse


def test_cross_reference_resolution_by_headings_not_filenames() -> None:
    idx = DocumentIndex()
    doc_main = _make_doc("d-m", "upload_guid_001.pdf", DocumentRole.TECHNICAL_SPEC, 40)
    doc_att = _make_doc("d-a", "upload_guid_002.pdf", DocumentRole.DATASHEET, 30)
    idx.add_document(doc_main)
    idx.add_document(doc_att)

    idx.add_fragment(_make_frag("fm", "d-m", "See Clause 6.2 and Annexure B and DS-PUMP-99 for seal details.", page=1, order=1, clause_ref="3.1"))
    idx.add_fragment(_make_frag("fa1", "d-a", "Annexure B - Mechanical Seal Plan 21 for DS-PUMP-99.", page=1, order=1, clause_ref="6.2", headings=["Annexure B", "Clause 6.2"]))

    refs = resolve_cross_references(idx)
    resolved = refs.citations_to_fragment("fa1")
    assert len(resolved) >= 2  # Clause 6.2 + Annexure B resolved purely via headings/content, not filename


def test_end_to_end_phase5_api_time_machine_and_relationship_graph(tmp_path: Path) -> None:
    db_path = tmp_path / "phase5.db"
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

    base_pdf = tmp_path / "base_spec.pdf"
    pdoc = pymupdf.open()
    pg = pdoc.new_page()
    pg.insert_text(
        (40, 60),
        "TECHNICAL SPECIFICATION\n"
        "Clause 4.1: Supply of Centrifugal Feed Pump P-101 Qty: 2 Nos (1 Duty + 1 Standby).\n"
        "Clause 4.1: Pump P-101 Rated Flow: 100 m3/h.\n"
        "Clause 4.2: Pump P-101 Total Dynamic Head: 75 m.\n"
        "Installation and commissioning of Pump P-101 Qty: 2 Nos.",
        fontsize=10,
    )
    pdoc.save(str(base_pdf))
    pdoc.close()

    corr_pdf = tmp_path / "corrigendum_1.pdf"
    cdoc = pymupdf.open()
    cpg = cdoc.new_page()
    cpg.insert_text(
        (40, 60),
        "CORRIGENDUM NO. 1\n"
        "Clause 4.1 on P-101: For '100 m3/h', please read as '145 m3/h'.",
        fontsize=10,
    )
    cdoc.save(str(corr_pdf))
    cdoc.close()

    with TestClient(app) as client:
        tender = client.post(
            "/api/v1/tenders",
            json={"title": "Phase 5 Authority & Time Machine Pack", "processing_profile": "balanced"},
        ).json()
        tender_id = tender["id"]

        up1 = client.post(
            f"/api/v1/tenders/{tender_id}/documents",
            data={"document_role": "technical_spec"},
            files={"file": ("base_spec.pdf", base_pdf.read_bytes(), "application/pdf")},
        )
        assert up1.status_code == 201

        up2 = client.post(
            f"/api/v1/tenders/{tender_id}/documents",
            data={"document_role": "corrigendum"},
            files={"file": ("corrigendum_1.pdf", corr_pdf.read_bytes(), "application/pdf")},
        )
        assert up2.status_code == 201

        job_res = client.post(
            f"/api/v1/tenders/{tender_id}/jobs",
            json={"profile": "balanced", "trigger_type": "initial", "execution_mode": "run_extraction"},
        )
        assert job_res.status_code == 202

        # Pump quantity should NOT include installation duplicate (stays 2, not 4)
        pumps = client.get(f"/api/v1/tenders/{tender_id}/pumps").json()
        p101 = next(p for p in pumps["items"] if "P-101" in p["primary_tag"])
        assert p101["quantity_requested"] == 2

        # Relationship graph endpoint returns paginated persisted edges
        rels = client.get(f"/api/v1/tenders/{tender_id}/relationships?page=1&page_size=25").json()
        assert rels["total"] >= 1
        assert any(
            e["relation_type"] in {RelationType.AMENDMENT_SUPERSEDES_REQUIREMENT.value, RelationType.REQUIREMENT_APPLIES_TO_PUMP.value}
            for e in rels["items"]
        )

        # Graph neighborhood around pump node
        hood = client.get(f"/api/v1/tenders/{tender_id}/graph/neighborhood?node_id={p101['id']}&depth=1").json()
        assert hood["center"] == p101["id"]
        assert len(hood["nodes"]) >= 1

        # Time Machine: latest checkpoint has 145 m3/h; checkpoint 0 has 100 m3/h; head stays 75 m
        tl_latest = client.get(f"/api/v1/tenders/{tender_id}/timeline").json()
        assert len(tl_latest["checkpoints"]) >= 2
        flow_latest = next(i for i in tl_latest["effective_items"] if i["parameter_or_category"] == "rated_flow")
        assert "145" in flow_latest["effective_value_at_revision"]
        assert "hydraulic_power_kw" in flow_latest["impacted_calculations"]

        tl_base = client.get(f"/api/v1/tenders/{tender_id}/timeline?checkpoint_index=0").json()
        flow_base = next(i for i in tl_base["effective_items"] if i["parameter_or_category"] == "rated_flow")
        assert "100" in flow_base["effective_value_at_revision"]
