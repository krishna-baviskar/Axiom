"""Cross-reference indexing across clauses, tables, datasheets, drawings, and corrigenda."""

from __future__ import annotations

from collections import defaultdict
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class CrossReferenceKind(StrEnum):
    CLAUSE = "clause"
    SECTION = "section"
    TABLE = "table"
    DATASHEET = "datasheet"
    DRAWING = "drawing"
    BOQ_ITEM = "boq_item"
    AMENDMENT = "amendment"
    APPENDIX = "appendix"
    EXTERNAL_STANDARD = "external_standard"


class CrossReferenceStatus(StrEnum):
    RESOLVED = "resolved"
    AMBIGUOUS = "ambiguous"
    UNRESOLVED = "unresolved"
    EXTERNAL_STANDARD = "external_standard"


class CrossReferenceEntry(BaseModel):
    model_config = ConfigDict(frozen=True)

    reference_id: str
    source_document_id: str
    source_fragment_id: str
    raw_citation: str
    target_kind: CrossReferenceKind
    target_identifier: str
    resolved_document_id: str | None = None
    resolved_fragment_ids: list[str] = Field(default_factory=list)
    resolution_status: CrossReferenceStatus = CrossReferenceStatus.UNRESOLVED


class ReferenceIndex:
    """Bidirectional index tracking resolved and unresolved cross-document citations."""

    def __init__(self) -> None:
        self._entries: dict[str, CrossReferenceEntry] = {}
        self._by_source_fragment: dict[str, list[str]] = defaultdict(list)
        self._by_target_fragment: dict[str, list[str]] = defaultdict(list)

    def add(self, entry: CrossReferenceEntry) -> None:
        self._entries[entry.reference_id] = entry
        if entry.reference_id not in self._by_source_fragment[entry.source_fragment_id]:
            self._by_source_fragment[entry.source_fragment_id].append(entry.reference_id)
        for target_id in entry.resolved_fragment_ids:
            if entry.reference_id not in self._by_target_fragment[target_id]:
                self._by_target_fragment[target_id].append(entry.reference_id)

    def citations_from_fragment(self, fragment_id: str) -> list[CrossReferenceEntry]:
        return [self._entries[ref_id] for ref_id in self._by_source_fragment.get(fragment_id, [])]

    def citations_to_fragment(self, fragment_id: str) -> list[CrossReferenceEntry]:
        return [self._entries[ref_id] for ref_id in self._by_target_fragment.get(fragment_id, [])]

    def unresolved_references(self) -> list[CrossReferenceEntry]:
        return [
            entry
            for entry in self._entries.values()
            if entry.resolution_status in {CrossReferenceStatus.UNRESOLVED, CrossReferenceStatus.AMBIGUOUS}
        ]
