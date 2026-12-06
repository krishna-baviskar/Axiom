"""Indexed lookup structure for canonical documents, pages, sheets, and fragments."""

from __future__ import annotations

from collections import defaultdict

from axiom.documents.fragments import CanonicalFragment
from axiom.documents.models import CanonicalDocument


class DocumentIndex:
    """In-memory deterministic index over canonical documents and their fragments."""

    def __init__(self) -> None:
        self._documents: dict[str, CanonicalDocument] = {}
        self._fragments: dict[str, CanonicalFragment] = {}
        self._by_doc: dict[str, list[str]] = defaultdict(list)
        self._by_doc_page: dict[tuple[str, int], list[str]] = defaultdict(list)
        self._by_doc_sheet: dict[tuple[str, str], list[str]] = defaultdict(list)
        self._by_hash: dict[str, list[str]] = defaultdict(list)

    def add_document(self, doc: CanonicalDocument) -> None:
        self._documents[doc.document_id] = doc
        if doc.document_id not in self._by_hash[doc.content_hash]:
            self._by_hash[doc.content_hash].append(doc.document_id)

    def add_fragment(self, fragment: CanonicalFragment) -> None:
        self._fragments[fragment.fragment_id] = fragment
        if fragment.fragment_id not in self._by_doc[fragment.document_id]:
            self._by_doc[fragment.document_id].append(fragment.fragment_id)
        page_key = (fragment.document_id, fragment.page_number)
        if fragment.fragment_id not in self._by_doc_page[page_key]:
            self._by_doc_page[page_key].append(fragment.fragment_id)
        if fragment.sheet_name:
            sheet_key = (fragment.document_id, fragment.sheet_name)
            if fragment.fragment_id not in self._by_doc_sheet[sheet_key]:
                self._by_doc_sheet[sheet_key].append(fragment.fragment_id)

    def get_document(self, document_id: str) -> CanonicalDocument | None:
        return self._documents.get(document_id)

    def get_fragment(self, fragment_id: str) -> CanonicalFragment | None:
        return self._fragments.get(fragment_id)

    def list_documents(self) -> list[CanonicalDocument]:
        return sorted(
            self._documents.values(),
            key=lambda d: (
                d.revision_metadata.authority_rank,
                d.original_filename,
                d.content_hash,
                d.document_id,
            ),
        )

    def fragments_for_document(self, document_id: str) -> list[CanonicalFragment]:
        ids = self._by_doc.get(document_id, [])
        return sorted(
            (self._fragments[fid] for fid in ids),
            key=lambda f: (f.page_number, f.reading_order, f.fragment_id),
        )

    def fragments_for_page(self, document_id: str, page_number: int) -> list[CanonicalFragment]:
        ids = self._by_doc_page.get((document_id, page_number), [])
        return sorted(
            (self._fragments[fid] for fid in ids),
            key=lambda f: (f.reading_order, f.fragment_id),
        )

    def fragments_for_sheet(self, document_id: str, sheet_name: str) -> list[CanonicalFragment]:
        ids = self._by_doc_sheet.get((document_id, sheet_name), [])
        return sorted(
            (self._fragments[fid] for fid in ids),
            key=lambda f: (f.reading_order, f.fragment_id),
        )

    def get_neighbors(
        self, fragment_id: str
    ) -> tuple[CanonicalFragment | None, CanonicalFragment | None]:
        frag = self._fragments.get(fragment_id)
        if frag is None:
            return (None, None)
        prev_frag = (
            self._fragments.get(frag.neighbor_refs.prev_fragment_id)
            if frag.neighbor_refs.prev_fragment_id
            else None
        )
        next_frag = (
            self._fragments.get(frag.neighbor_refs.next_fragment_id)
            if frag.neighbor_refs.next_fragment_id
            else None
        )
        return (prev_frag, next_frag)

    def documents_by_hash(self, content_hash: str) -> list[CanonicalDocument]:
        return [self._documents[doc_id] for doc_id in self._by_hash.get(content_hash, [])]
