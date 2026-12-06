"""Document authority discovery extracting explicit precedence rules from tender text."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from axiom.documents.document_index import DocumentIndex
from axiom.documents.models import CanonicalDocument, DocumentRole

_ROLE_LABELS: list[tuple[re.Pattern[str], DocumentRole]] = [
    (re.compile(r"\bcorrigend(?:um|a)|amendment\b", re.I), DocumentRole.CORRIGENDUM),
    (re.compile(r"\baddend(?:um|a)\b", re.I), DocumentRole.ADDENDUM),
    (re.compile(r"\bclarification(?:s|\s+response)?\b", re.I), DocumentRole.CLARIFICATION_RESPONSE),
    (re.compile(r"\b(?:pump\s+)?data\s*sheet(?:s)?\b", re.I), DocumentRole.DATASHEET),
    (re.compile(r"\b(?:special\s+conditions|scc|commercial\s+terms|itb)\b", re.I), DocumentRole.COMMERCIAL_TERMS),
    (re.compile(r"\b(?:boq|bill\s+of\s+quantities|price\s+schedule|equipment\s+schedule)\b", re.I), DocumentRole.BOQ_SCHEDULE),
    (re.compile(r"\b(?:particular\s+|technical\s+)?specification(?:s)?\b", re.I), DocumentRole.TECHNICAL_SPEC),
    (re.compile(r"\b(?:general\s+arrangement|drawing(?:s)?|p\s*&\s*id)\b", re.I), DocumentRole.DRAWING),
    (re.compile(r"\b(?:general\s+conditions|gcc)\b", re.I), DocumentRole.GENERAL_TERMS),
]

_PAIRWISE_OVERRIDE_RE = re.compile(
    r"\b(?P<high>[A-Za-z0-9\s\-]{3,45}?)\s+(?:shall\s+)?(?:prevail(?:s)?\s+over|override(?:s)?|supersede(?:s)?|govern(?:s)?\s+over|take(?:s)?\s+precedence\s+over)\s+(?P<low>[A-Za-z0-9\s\-]{3,45}?)(?=[.,;\n]|$)",
    re.I,
)
_PRECEDENCE_LIST_RE = re.compile(
    r"(?:order\s+of\s+precedence|priority\s+of\s+documents?)[^:\n]*:\s*(?P<items>[^\n]+(?:\n\s*\d+[.)][^\n]+)*)",
    re.I,
)
_AMENDMENT_SEQ_RE = re.compile(r"\b(?:corrigendum|amendment|addendum)\s*(?:no\.?|#)?\s*(\d+)\b", re.I)
_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4})\b")


@dataclass(frozen=True, slots=True)
class AuthorityRule:
    higher_role: DocumentRole
    lower_role: DocumentRole
    source_document_id: str
    source_fragment_id: str
    evidence_excerpt: str
    explicit: bool = True


@dataclass(slots=True)
class DocumentAuthorityMetadata:
    document_id: str
    role: DocumentRole
    amendment_sequence: int | None = None
    issue_date_str: str | None = None


@dataclass(slots=True)
class AuthorityDiscoveryResult:
    rules: list[AuthorityRule] = field(default_factory=list)
    document_metadata: dict[str, DocumentAuthorityMetadata] = field(default_factory=dict)
    has_explicit_precedence_rules: bool = False


def _match_role_from_phrase(phrase: str) -> DocumentRole | None:
    for pat, role in _ROLE_LABELS:
        if pat.search(phrase):
            return role
    return None


def _extract_doc_sequence_and_date(doc: CanonicalDocument, sample_text: str) -> tuple[int | None, str | None]:
    seq: int | None = None
    m = _AMENDMENT_SEQ_RE.search(f"{doc.original_filename} {sample_text[:800]}")
    if m:
        seq = int(m.group(1))
    dm = _DATE_RE.search(sample_text[:1000])
    date_str = dm.group(1) if dm else doc.revision_metadata.issue_date_str
    return seq, date_str


def discover_document_authority(doc_index: DocumentIndex) -> AuthorityDiscoveryResult:
    """Discover explicit precedence instructions and amendment metadata without hardcoding fixed order."""
    res = AuthorityDiscoveryResult()

    for doc in doc_index.list_documents():
        frags = doc_index.fragments_for_document(doc.document_id)
        sample_text = "\n".join(f.original_text for f in frags[:5])
        seq, date_str = _extract_doc_sequence_and_date(doc, sample_text)
        res.document_metadata[doc.document_id] = DocumentAuthorityMetadata(
            document_id=doc.document_id,
            role=doc.document_role,
            amendment_sequence=seq,
            issue_date_str=date_str,
        )

        for frag in frags:
            txt = frag.original_text
            # 1. Ordered precedence lists: 1. A, 2. B, 3. C
            for lm in _PRECEDENCE_LIST_RE.finditer(txt):
                raw_items = lm.group("items")
                chunks = re.split(r"(?:^|\s*[,;]\s*|\n)\s*\d+[.)]?\s*|\s*>\s*", raw_items)
                ordered_roles: list[DocumentRole] = []
                for chunk in chunks:
                    role = _match_role_from_phrase(chunk.strip())
                    if role and role not in ordered_roles:
                        ordered_roles.append(role)
                for idx in range(len(ordered_roles) - 1):
                    res.rules.append(
                        AuthorityRule(
                            higher_role=ordered_roles[idx],
                            lower_role=ordered_roles[idx + 1],
                            source_document_id=doc.document_id,
                            source_fragment_id=frag.fragment_id,
                            evidence_excerpt=lm.group(0)[:240],
                            explicit=True,
                        )
                    )
                    res.has_explicit_precedence_rules = True

            # 2. Pairwise override declarations ("Datasheet shall prevail over Technical Spec")
            for pm in _PAIRWISE_OVERRIDE_RE.finditer(txt):
                hi = _match_role_from_phrase(pm.group("high"))
                lo = _match_role_from_phrase(pm.group("low"))
                if hi and lo and hi != lo:
                    res.rules.append(
                        AuthorityRule(
                            higher_role=hi,
                            lower_role=lo,
                            source_document_id=doc.document_id,
                            source_fragment_id=frag.fragment_id,
                            evidence_excerpt=pm.group(0)[:240],
                            explicit=True,
                        )
                    )
                    res.has_explicit_precedence_rules = True

    return res
