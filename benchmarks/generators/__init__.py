"""Synthetic multi-modal pump tender generators with known reproducible ground truth."""

from benchmarks.generators.tender_generator import (
    TERMINOLOGY_VARIANTS,
    generate_synthetic_tender_pack,
    ingest_generated_pack_to_doc_index,
)

__all__ = [
    "TERMINOLOGY_VARIANTS",
    "generate_synthetic_tender_pack",
    "ingest_generated_pack_to_doc_index",
]
