"""Baseline B: Conventional SQLite FTS5 chunked retrieval + structured extraction."""

from __future__ import annotations

import time
from typing import Any

from axiom.core.config import Settings
from axiom.documents.document_index import DocumentIndex
from axiom.hypercore.dependency_index import HyperCoreDependencyIndex
from benchmarks.baselines.baseline_a import extract_naive_from_text_chunks
from benchmarks.baselines.baseline_models import BenchmarkPredictionBundle

_RETRIEVAL_QUERIES = (
    "pump tag supply flow head power efficiency",
    "corrigendum addendum revised",
    "eligibility experience bid security warranty liquidated damages",
    "npsha material stainless steel",
)


def run_baseline_b(
    doc_index: DocumentIndex,
    *,
    tender_id: str,
    settings: Settings,
    ingestion_telemetry: dict[str, Any] | None = None,
    top_k_per_query: int = 4,
) -> BenchmarkPredictionBundle:
    """Run Baseline B: FTS5 BM25 retrieval over indexed fragments + single-pass structured extraction."""
    t_ret = time.perf_counter()
    dep_idx = HyperCoreDependencyIndex(tender_pack_id=tender_id)
    all_frags = [
        f
        for doc in doc_index.list_documents()
        for f in doc_index.fragments_for_document(doc.document_id)
    ]
    doc_names = {d.document_id: d.original_filename for d in doc_index.list_documents()}
    dep_idx.build_index(
        fragments=all_frags,
        pumps=[],
        technical_requirements=[],
        commercial_conditions=[],
    )

    retrieved_blocks: list[tuple[str, str]] = []
    seen_frag_ids: set[str] = set()
    for q in _RETRIEVAL_QUERIES:
        hits = dep_idx.search_fts(q, limit=top_k_per_query)
        for h in hits:
            if h.item_id in seen_frag_ids:
                continue
            seen_frag_ids.add(h.item_id)
            frag = dep_idx.fragment_by_id.get(h.item_id)
            if frag is not None:
                retrieved_blocks.append((doc_names.get(frag.document_id, h.document_id), frag.original_text))

    dep_idx.close()
    retrieval_ms = round((time.perf_counter() - t_ret) * 1000.0, 2)

    tel = ingestion_telemetry or {}
    bundle = extract_naive_from_text_chunks(
        retrieved_blocks,
        system_name="Baseline B (Indexed FTS5 Retrieval + Structured)",
        tender_id=tender_id,
        settings=settings,
        ingestion_latency_ms=float(tel.get("ingestion_latency_ms", 0.0)),
        ocr_pages=int(tel.get("ocr_pages", 0)),
        fairness_note=(
            f"Conventional SQLite FTS5 BM25 retrieval (top_k={top_k_per_query} per domain query, "
            f"{len(retrieved_blocks)}/{len(all_frags)} fragments retrieved) paired with identical single-pass extractor; "
            "no Zero-Loss residual scan, authority precedence graph, or physics verification."
        ),
        include_doc_order=False,
    )
    bundle.stage_latencies_ms["fts5_retrieval"] = retrieval_ms
    bundle.end_to_end_latency_ms = round(bundle.end_to_end_latency_ms + retrieval_ms, 2)
    bundle.telemetry_extra["retrieved_fragments"] = len(retrieved_blocks)
    bundle.telemetry_extra["total_fragments"] = len(all_frags)
    return bundle
