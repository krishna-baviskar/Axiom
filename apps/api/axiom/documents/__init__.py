"""Canonical document representation, coordinates, fragments, tables, and indexes."""

from axiom.documents.coordinates import (
    BoundingBox,
    CellRangeRef,
    DocumentCoordinate,
    ImageRegionRef,
    TextSpanOffset,
)
from axiom.documents.document_index import DocumentIndex
from axiom.documents.fragments import (
    CanonicalFragment,
    FragmentDisposition,
    FragmentType,
    NeighborReferences,
)
from axiom.documents.models import (
    CanonicalDocument,
    DocumentProcessingStatus,
    DocumentRevisionMetadata,
    DocumentRole,
    DrawingSpatialNode,
    DrawingSpatialRelation,
    IngestionWarning,
    OcrQualityIndicators,
)
from axiom.documents.reference_index import (
    CrossReferenceEntry,
    CrossReferenceKind,
    CrossReferenceStatus,
    ReferenceIndex,
)
from axiom.documents.table_models import (
    CanonicalTable,
    TableCellModel,
    TableHeaderPath,
    TableRowModel,
)

__all__ = [
    "BoundingBox",
    "CanonicalDocument",
    "CanonicalFragment",
    "CanonicalTable",
    "CellRangeRef",
    "CrossReferenceEntry",
    "CrossReferenceKind",
    "CrossReferenceStatus",
    "DocumentCoordinate",
    "DocumentIndex",
    "DocumentProcessingStatus",
    "DocumentRevisionMetadata",
    "DocumentRole",
    "DrawingSpatialNode",
    "DrawingSpatialRelation",
    "FragmentDisposition",
    "FragmentType",
    "ImageRegionRef",
    "IngestionWarning",
    "NeighborReferences",
    "OcrQualityIndicators",
    "ReferenceIndex",
    "TableCellModel",
    "TableHeaderPath",
    "TableRowModel",
    "TextSpanOffset",
]
