"""Content-based cross-reference resolver matching clauses, annexures, sheets, datasheets, and tags."""

from __future__ import annotations

import re
import uuid
from collections import defaultdict

from axiom.documents.document_index import DocumentIndex
from axiom.documents.reference_index import (
    CrossReferenceEntry,
    CrossReferenceKind,
    CrossReferenceStatus,
    ReferenceIndex,
)

_CITATION_PATTERNS: list[tuple[CrossReferenceKind, re.Pattern[str]]] = [
    (CrossReferenceKind.CLAUSE, re.compile(r"\b(?:Clause|Section|Article)\s+(\d+(?:\.\d+){0,4})\b", re.I)),
    (CrossReferenceKind.APPENDIX, re.compile(r"\b(Annexure|Appendix)\s+([A-Z0-9\-]+)\b", re.I)),
    (CrossReferenceKind.DATASHEET, re.compile(r"\b(?:Datasheet|DS)[-\s#]*([A-Z0-9\-]{2,24})\b", re.I)),
    (CrossReferenceKind.DRAWING, re.compile(r"\b(?:Drawing|DWG)[-\s#]*([A-Z0-9\-]{2,24})\b", re.I)),
    (CrossReferenceKind.BOQ_ITEM, re.compile(r"\b(?:BOQ|Item)[-\s#]*(\d+(?:\.\d+)?)\b", re.I)),
    (CrossReferenceKind.TABLE, re.compile(r"\b(?:Table|Schedule|Sheet)\s+([A-Z0-9_\- ]{1,30}?)(?=[.,;\n]|$)", re.I)),
    (CrossReferenceKind.EXTERNAL_STANDARD, re.compile(r"\b((?:API|ISO|ANSI|ASME|IEC|HI|ASTM)[-\s]?\d{2,5}(?:-[A-Z0-9]+)?)\b", re.I)),
]

_TARGET_ANNEX_HDR_RE = re.compile(r"^\s*(Annexure|Appendix)\s+([A-Z0-9\-]+)\b", re.I)
_TARGET_DS_HDR_RE = re.compile(r"\b(?:Datasheet|DS)[-\s#]*([A-Z0-9\-]{2,24})\b", re.I)
_TARGET_DWG_HDR_RE = re.compile(r"\b(?:Drawing|DWG)[-\s#]*([A-Z0-9\-]{2,24})\b", re.I)


def resolve_cross_references(doc_index: DocumentIndex) -> ReferenceIndex:
    """Resolve internal and cross-document references using content titles, headings, clauses, and IDs."""
    ref_index = ReferenceIndex()

    clause_targets: dict[str, list[tuple[str, str]]] = defaultdict(list)
    annex_targets: dict[str, list[tuple[str, str]]] = defaultdict(list)
    ds_targets: dict[str, list[tuple[str, str]]] = defaultdict(list)
    dwg_targets: dict[str, list[tuple[str, str]]] = defaultdict(list)
    sheet_targets: dict[str, list[tuple[str, str]]] = defaultdict(list)

    for doc in doc_index.list_documents():
        for frag in doc_index.fragments_for_document(doc.document_id):
            if frag.clause_ref:
                clause_key = re.sub(r"^(?:section|clause|article)\s+", "", frag.clause_ref, flags=re.I).strip()
                clause_targets[clause_key].append((doc.document_id, frag.fragment_id))

            ann_m = _TARGET_ANNEX_HDR_RE.match(frag.original_text)
            if ann_m:
                key = f"{ann_m.group(1).lower()} {ann_m.group(2).lower()}"
                annex_targets[key].append((doc.document_id, frag.fragment_id))
                annex_targets[ann_m.group(2).lower()].append((doc.document_id, frag.fragment_id))

            for m in _TARGET_DS_HDR_RE.finditer(frag.original_text):
                if frag.reading_order <= 2 or "title" in frag.fragment_type.value or doc.document_role.value == "datasheet":
                    ds_targets[m.group(1).upper()].append((doc.document_id, frag.fragment_id))

            for m in _TARGET_DWG_HDR_RE.finditer(frag.original_text):
                if frag.reading_order <= 2 or "title" in frag.fragment_type.value or doc.document_role.value == "drawing":
                    dwg_targets[m.group(1).upper()].append((doc.document_id, frag.fragment_id))

            if frag.sheet_name:
                sheet_targets[frag.sheet_name.lower()].append((doc.document_id, frag.fragment_id))
            for h in frag.heading_hierarchy:
                sheet_targets[h.lower()].append((doc.document_id, frag.fragment_id))

    for doc in doc_index.list_documents():
        for frag in doc_index.fragments_for_document(doc.document_id):
            for kind, pat in _CITATION_PATTERNS:
                for m in pat.finditer(frag.original_text):
                    raw_citation = m.group(0).strip()
                    if kind == CrossReferenceKind.EXTERNAL_STANDARD:
                        ref_index.add(
                            CrossReferenceEntry(
                                reference_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"{frag.fragment_id}:{raw_citation}")),
                                source_document_id=doc.document_id,
                                source_fragment_id=frag.fragment_id,
                                raw_citation=raw_citation,
                                target_kind=kind,
                                target_identifier=m.group(1).upper(),
                                resolution_status=CrossReferenceStatus.EXTERNAL_STANDARD,
                            )
                        )
                        continue

                    if kind == CrossReferenceKind.APPENDIX:
                        target_id = f"{m.group(1).lower()} {m.group(2).lower()}"
                        matches = annex_targets.get(target_id) or annex_targets.get(m.group(2).lower(), [])
                    elif kind == CrossReferenceKind.CLAUSE:
                        target_id = m.group(1).strip()
                        matches = clause_targets.get(target_id, [])
                    elif kind == CrossReferenceKind.DATASHEET:
                        target_id = m.group(1).upper()
                        matches = ds_targets.get(target_id, [])
                    elif kind == CrossReferenceKind.DRAWING:
                        target_id = m.group(1).upper()
                        matches = dwg_targets.get(target_id, [])
                    elif kind == CrossReferenceKind.TABLE:
                        target_id = m.group(1).strip().lower()
                        matches = sheet_targets.get(target_id, [])
                    else:
                        target_id = m.group(1).strip()
                        matches = []

                    # Exclude self-citation to the exact same fragment
                    filtered = [(d_id, f_id) for d_id, f_id in matches if f_id != frag.fragment_id]
                    distinct_docs = sorted({d_id for d_id, _ in filtered})

                    if len(distinct_docs) == 1:
                        status = CrossReferenceStatus.RESOLVED
                        resolved_doc = distinct_docs[0]
                    elif len(distinct_docs) > 1:
                        # Prefer same document when clause exists locally
                        same_doc = [(d_id, f_id) for d_id, f_id in filtered if d_id == doc.document_id]
                        if same_doc and kind == CrossReferenceKind.CLAUSE:
                            status = CrossReferenceStatus.RESOLVED
                            resolved_doc = doc.document_id
                            filtered = same_doc
                        else:
                            status = CrossReferenceStatus.AMBIGUOUS
                            resolved_doc = None
                    else:
                        status = CrossReferenceStatus.UNRESOLVED
                        resolved_doc = None

                    ref_index.add(
                        CrossReferenceEntry(
                            reference_id=str(
                                uuid.uuid5(uuid.NAMESPACE_URL, f"{frag.fragment_id}:{kind.value}:{raw_citation}")
                            ),
                            source_document_id=doc.document_id,
                            source_fragment_id=frag.fragment_id,
                            raw_citation=raw_citation,
                            target_kind=kind,
                            target_identifier=target_id,
                            resolved_document_id=resolved_doc,
                            resolved_fragment_ids=[f_id for _, f_id in filtered[:10]],
                            resolution_status=status,
                        )
                    )

    return ref_index
