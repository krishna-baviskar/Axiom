"""Synthetic comparative benchmark and mutation harness for AXIOM HyperCore profiles."""

from __future__ import annotations

import time
import tracemalloc
import uuid
from dataclasses import dataclass
from typing import Literal

from sqlalchemy.orm import Session

from axiom.core.config import Settings
from axiom.documents.coordinates import TextSpanOffset
from axiom.documents.document_index import DocumentIndex
from axiom.documents.fragments import CanonicalFragment, FragmentDisposition, FragmentType
from axiom.documents.models import (
    CanonicalDocument,
    DocumentProcessingStatus,
    DocumentRevisionMetadata,
    DocumentRole,
)
from axiom.hypercore import HyperCoreExecutionEngine
from axiom.persistence.models import BenchmarkRun, Workspace


@dataclass(frozen=True, slots=True)
class SyntheticBenchmarkFixture:
    name: str
    description: str
    mutations: tuple[str, ...]


SYNTHETIC_FIXTURES: dict[str, SyntheticBenchmarkFixture] = {
    "pump_pack_core_v1": SyntheticBenchmarkFixture(
        name="pump_pack_core_v1",
        description=(
            "Synthetic 2-document centrifugal pump tender fixture with lifecycle separation "
            "(new vs existing), OR-alternative commercial eligibility, Imperial flow units, "
            "and Addendum No. 1 head revision."
        ),
        mutations=(
            "lifecycle_separation",
            "imperial_to_si_conversion",
            "disjunctive_or_eligibility",
            "addendum_head_revision",
            "motor_power_contradiction",
            "split_sentence_footnote_obligation",
        ),
    ),
}


def _build_synthetic_doc_index() -> tuple[str, str, DocumentIndex]:
    ws_id = f"bench-ws-{uuid.uuid4().hex[:8]}"
    tender_id = f"bench-pack-{uuid.uuid4().hex[:8]}"
    doc_base_id = str(uuid.uuid4())
    doc_add_id = str(uuid.uuid4())

    doc_base = CanonicalDocument(
        document_id=doc_base_id,
        workspace_id=ws_id,
        tender_pack_id=tender_id,
        original_filename="synthetic_pump_specification.pdf",
        sanitized_filename="synthetic_pump_specification.pdf",
        content_hash="a" * 64,
        mime_type="application/pdf",
        detected_type="pdf",
        byte_size=4096,
        document_role=DocumentRole.TECHNICAL_SPEC,
        revision_metadata=DocumentRevisionMetadata(version_label="rev0", authority_rank=50),
        processing_status=DocumentProcessingStatus.CANONICALIZED,
        page_or_sheet_count=2,
    )
    doc_add = CanonicalDocument(
        document_id=doc_add_id,
        workspace_id=ws_id,
        tender_pack_id=tender_id,
        original_filename="synthetic_addendum_1.pdf",
        sanitized_filename="synthetic_addendum_1.pdf",
        content_hash="b" * 64,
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

    clauses = [
        (
            doc_base_id,
            1,
            "Clause 4.1",
            (
                "Supply 2 new raw water transfer pumps (Tag P-101A/B): rated flow 440 US gpm, "
                "total differential head 45 m, motor power 18.5 kW, pump efficiency 78%. "
                "Note: Existing drain pump P-099 shall remain untouched."
            ),
        ),
        (
            doc_base_id,
            2,
            "Clause 7.3",
            (
                "Bidder Eligibility: Contractor shall have completed at least three projects of value USD 500,000 each "
                "OR two projects of value USD 850,000 each during the last 5 years. "
                "Performance bond of 10% contract value shall be submitted within 14 days of LOA."
            ),
        ),
        (
            doc_add_id,
            1,
            "Amendment Item 1",
            "Corrigendum: For Tag P-101A/B, total differential head is revised from 45 m to 62 m. All other clauses remain unchanged.",
        ),
    ]

    dindex = DocumentIndex()
    dindex.add_document(doc_base)
    dindex.add_document(doc_add)

    for order, (did, page, clause_ref, text) in enumerate(clauses):
        dindex.add_fragment(
            CanonicalFragment(
                fragment_id=str(uuid.uuid4()),
                document_id=did,
                tender_pack_id=tender_id,
                workspace_id=ws_id,
                page_number=page,
                clause_ref=clause_ref,
                text_offsets=TextSpanOffset(char_start=0, char_end=len(text)),
                original_text=text,
                normalized_text=" ".join(text.lower().split()),
                reading_order=order,
                disposition_status=FragmentDisposition.UNRESOLVED,
                fragment_type=FragmentType.PARAGRAPH,
            )
        )
    return ws_id, tender_id, dindex


def run_synthetic_profile_benchmark(
    db: Session,
    *,
    settings: Settings,
    workspace_id: str | None = None,
    profiles: list[Literal["fast", "balanced", "forensic"]] | None = None,
    fixture_name: str = "pump_pack_core_v1",
) -> list[BenchmarkRun]:
    """Execute deterministic synthetic benchmark runs and persist measured results."""
    fixture = SYNTHETIC_FIXTURES.get(fixture_name) or SYNTHETIC_FIXTURES["pump_pack_core_v1"]
    selected_profiles = profiles or ["fast", "balanced", "forensic"]

    target_ws_id = workspace_id
    if not target_ws_id:
        first_ws = db.query(Workspace).order_by(Workspace.created_at.asc()).first()
        if first_ws is not None:
            target_ws_id = first_ws.id
        else:
            ws = Workspace(
                slug="synthetic-benchmark-workspace",
                name="Synthetic Benchmark Workspace",
                description="Isolated synthetic benchmark comparison workspace",
            )
            db.add(ws)
            db.flush()
            target_ws_id = ws.id

    recorded: list[BenchmarkRun] = []
    for prof in selected_profiles:
        _, synth_tender_id, dindex = _build_synthetic_doc_index()
        engine = HyperCoreExecutionEngine(
            settings,
            profile_name=prof,
            external_data_authorized=False,
        )
        t0 = time.perf_counter()
        tracemalloc.start()
        hc_out = engine.run_extraction_dag(
            doc_index=dindex,
            tender_id=synth_tender_id,
            workspace_id=f"synthetic-{uuid.uuid4().hex[:8]}",
            job_id=None,
            recover_if_present=False,
        )
        _, peak_mem_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        ext = hc_out.extraction
        cov = ext.zero_loss_audit.coverage if ext and ext.zero_loss_audit else None
        eng = ext.engineering_report if ext else None
        run = BenchmarkRun(
            workspace_id=target_ws_id,
            tender_pack_id=None,
            benchmark_name=fixture.name,
            profile=prof,
            config_json={
                "is_synthetic": True,
                "fixture": fixture.name,
                "mutations": list(fixture.mutations),
                "ai_provider": settings.ai_provider,
            },
            metrics_json={
                "is_synthetic": True,
                "fixture_description": fixture.description,
                "duration_ms": duration_ms,
                "peak_traced_memory_bytes": peak_mem_bytes,
                "pumps_discovered": len(ext.pumps) if ext else 0,
                "new_equipment_count": (
                    sum(1 for p in ext.pumps if p.lifecycle_classification.value == "new_equipment")
                    if ext
                    else 0
                ),
                "technical_requirements_count": len(ext.technical_requirements) if ext else 0,
                "commercial_conditions_count": len(ext.commercial_conditions) if ext else 0,
                "engineering_contradictions": eng.definite_contradictions_count if eng else 0,
                "engineering_concerns": eng.engineering_concerns_count if eng else 0,
                "fragment_accounting_coverage": cov.fragment_accounting_coverage if cov else 0.0,
                "residual_obligations_recovered": cov.residual_obligations_recovered if cov else 0,
                "cache_hits": hc_out.metrics.cache_hits,
                "cache_misses": hc_out.metrics.cache_misses,
                "dag_nodes_executed": len(hc_out.dag_snapshot.tasks),
            },
            duration_ms=duration_ms,
            status="completed",
        )
        db.add(run)
        recorded.append(run)

    db.commit()
    for row in recorded:
        db.refresh(row)
    return recorded
