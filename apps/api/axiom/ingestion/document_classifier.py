"""Evidence-based document role and authority classification."""

from __future__ import annotations

import re

from axiom.documents.models import DocumentRole

_ROLE_PATTERNS: list[tuple[DocumentRole, int, tuple[re.Pattern[str], ...]]] = [
    (
        DocumentRole.CORRIGENDUM,
        10,
        (
            re.compile(r"\bcorrigend(um|a)\b", re.I),
            re.compile(r"\bamendment\s+(no\.?|number|#)?\s*\d+", re.I),
        ),
    ),
    (
        DocumentRole.ADDENDUM,
        15,
        (
            re.compile(r"\baddend(um|a)\b", re.I),
            re.compile(r"\bsupplemental\s+notice\b", re.I),
        ),
    ),
    (
        DocumentRole.CLARIFICATION_RESPONSE,
        18,
        (
            re.compile(r"\bpre[-\s]?bid\s+clarification", re.I),
            re.compile(r"\bbidder\s+queries?\s+and\s+replies\b", re.I),
        ),
    ),
    (
        DocumentRole.DATASHEET,
        25,
        (
            re.compile(r"\bpump\s+data\s*sheet\b", re.I),
            re.compile(r"\bmechanical\s+data\s*sheet\b", re.I),
            re.compile(r"\bhydraulic\s+data\b", re.I),
        ),
    ),
    (
        DocumentRole.BOQ_SCHEDULE,
        35,
        (
            re.compile(r"\bbill\s+of\s+quantities\b", re.I),
            re.compile(r"\bschedule\s+of\s+(prices|quantities|rates|equipment)\b", re.I),
            re.compile(r"\bequipment\s+schedule\b", re.I),
        ),
    ),
    (
        DocumentRole.TECHNICAL_SPEC,
        40,
        (
            re.compile(r"\btechnical\s+specification", re.I),
            re.compile(r"\bparticular\s+specification", re.I),
            re.compile(r"\bcentrifugal\s+pump.*api\s*610\b", re.I),
        ),
    ),
    (
        DocumentRole.COMMERCIAL_TERMS,
        45,
        (
            re.compile(r"\bspecial\s+conditions\s+of\s+contract\b", re.I),
            re.compile(r"\bcommercial\s+terms\b", re.I),
            re.compile(r"\binstructions\s+to\s+bidders\b", re.I),
            re.compile(r"\beligibility\s+criteria\b", re.I),
        ),
    ),
    (
        DocumentRole.DRAWING,
        50,
        (
            re.compile(r"\bgeneral\s+arrangement\b", re.I),
            re.compile(r"\bp\s*&\s*id\b", re.I),
            re.compile(r"\bnozzle\s+schedule\b", re.I),
            re.compile(r"\bscale\s*:\s*1\s*:\s*\d+", re.I),
        ),
    ),
    (
        DocumentRole.GENERAL_TERMS,
        70,
        (
            re.compile(r"\bgeneral\s+conditions\s+of\s+contract\b", re.I),
            re.compile(r"\bstandard\s+terms\b", re.I),
        ),
    ),
]


_AMENDMENT_MASTHEAD_RE = re.compile(
    r"(?:^|\n)\s*(?:corrigend(?:um|a)|addend(?:um|a)|amendment)\s*(?:no\.?|#|:|\-|$)",
    re.I | re.M,
)
_AMENDMENT_TABLE_MARKER_RE = re.compile(
    r"\b(?:original\s+provision|revised\s+provision|instead\s+of\b.{1,80}\bread\s+as|following\s+amendments\s+are\s+hereby\s+issued)\b",
    re.I | re.S,
)


def classify_document_role(
    *,
    filename: str,
    detected_type: str,
    sample_text: str,
    user_hint: str = "unknown",
) -> tuple[DocumentRole, int]:
    """Classify document role and authority rank primarily from textual & structural evidence."""
    scores: dict[DocumentRole, tuple[int, int]] = {}
    excerpt = sample_text[:12_000]
    masthead = sample_text[:1_200]
    lowered_name = filename.lower()

    for role, rank, patterns in _ROLE_PATTERNS:
        if role in {DocumentRole.CORRIGENDUM, DocumentRole.ADDENDUM}:
            # Prevent main NIT / specifications that merely say "any corrigendum will be posted"
            # from being misclassified as a binding Corrigendum/Addendum document.
            fname_match = (
                ("corrigend" in lowered_name or "amend" in lowered_name)
                if role == DocumentRole.CORRIGENDUM
                else "addend" in lowered_name
            )
            masthead_hits = sum(len(pat.findall(masthead)) for pat in patterns)
            explicit_amend_signal = bool(
                fname_match
                or _AMENDMENT_MASTHEAD_RE.search(masthead)
                or _AMENDMENT_TABLE_MARKER_RE.search(excerpt)
            )
            if not explicit_amend_signal:
                continue
            hits = masthead_hits + (3 if fname_match else 0) + (2 if _AMENDMENT_TABLE_MARKER_RE.search(excerpt) else 0)
        else:
            hits = sum(len(pat.findall(excerpt)) for pat in patterns)
        if hits > 0:
            scores[role] = (hits * 10, rank)

    if scores:
        best_role = max(scores.items(), key=lambda item: (item[1][0], -item[1][1]))[0]
        return best_role, scores[best_role][1]

    if detected_type in {"png", "jpg"}:
        return DocumentRole.DRAWING, 50

    if user_hint and user_hint != "unknown":
        try:
            role_enum = DocumentRole(user_hint)
            rank_map = {r: rk for r, rk, _ in _ROLE_PATTERNS}
            return role_enum, rank_map.get(role_enum, 50)
        except ValueError:
            pass

    lowered_name = filename.lower()
    if "corrigend" in lowered_name or "amend" in lowered_name:
        return DocumentRole.CORRIGENDUM, 10
    if "addend" in lowered_name:
        return DocumentRole.ADDENDUM, 15
    if "datasheet" in lowered_name:
        return DocumentRole.DATASHEET, 25
    if "boq" in lowered_name or detected_type == "xlsx":
        return DocumentRole.BOQ_SCHEDULE, 35

    return DocumentRole.UNKNOWN, 50
