"""Semantic atomizer decomposing multi-clause paragraphs into context-linked atomic obligations."""

from __future__ import annotations

import re
import uuid

from axiom.documents.fragments import CanonicalFragment, FragmentType
from axiom.zero_loss.audit_models import AtomicObligation

_CLAUSE_SPLIT_RE = re.compile(r"(?<=[.;])\s+|\n+")
_OR_BRANCH_RE = re.compile(r"\b(or|alternatively|either\b|\bequivalent\b)", re.I)
_AND_CONNECTOR_RE = re.compile(r"\b(and|as\s+well\s+as|together\s+with)\b", re.I)
_ACTOR_RE = re.compile(
    r"\b(contractor|bidder|vendor|supplier|manufacturer|oem|purchaser|owner|client|engineer)\b",
    re.I,
)
_MODALITY_PROHIBITION_RE = re.compile(r"\b(shall\s+not|must\s+not|prohibited|never|no\s+deviation)\b", re.I)
_MODALITY_MANDATORY_RE = re.compile(r"\b(shall|must|mandatory|required|compulsory|liable\s+for\s+rejection)\b", re.I)
_MODALITY_PREFERRED_RE = re.compile(r"\b(should|preferred|desirable|recommended|optional|may)\b", re.I)
_VAL_UNIT_RE = re.compile(
    r"(<=|>=|!=|=|<|>|minimum|min\.?|maximum|max\.?|not\s+less\s+than|at\s+least)?\s*"
    r"(?P<val>(?:USD|EUR|INR|GBP|\$|Rs\.?)?\s*\d+(?:,\d{3})*(?:\.\d+)?)\s*"
    r"(?P<unit>m3/h|m³/h|gpm|usgpm|l/s|barg|bar|mpa|kpa|kw|mw|rpm|degc|degf|°c|°f|mm/s|mm|cm|m|ft|cp|ppm|dba|%|days?|weeks?|months?|years?)?",
    re.I,
)
_TIME_COND_RE = re.compile(
    r"\b(within\s+\d+\s+(?:days?|weeks?|months?|hours?)|prior\s+to\s+[^.;,]{3,40}|no\s+later\s+than\s+[^.;,]{3,40}|valid\s+for\s+\d+\s+\w+)\b",
    re.I,
)
_EXCEPTION_RE = re.compile(
    r"\b(except(?:\s+for)?|unless|excluding|other\s+than|save\s+for|provided\s+that|subject\s+to|exempt\s+from)\b([^.;\n]{3,120})",
    re.I,
)
_CONSEQUENCE_RE = re.compile(
    r"\b(summarily\s+rejected|liable\s+for\s+rejection|shall\s+be\s+rejected|disqualif\w*|forfeit\w*[^.;]*|liquidated\s+damages[^.;]*|penalt(?:y|ies)[^.;]*)\b",
    re.I,
)
_APPLICABILITY_RE = re.compile(
    r"\b(for\s+(?:pump|tag|duty|standby|services|slurry|hazardous|zone)\s+[^.;,]{2,50}|where\s+[^.;,]{3,60}|in\s+case\s+of\s+[^.;,]{3,60})\b",
    re.I,
)
_ACTION_OR_OBLIGATION_SIGNALS = re.compile(
    r"\b(shall|must|required|mandatory|minimum|maximum|at\s+least|not\s+less\s+than|warranty|"
    r"emd|bid\s+security|turnover|testing|inspection|witnessed|rejected|forfeit|within\s+\d+|"
    r"except|unless|provided\s+that|rated\s+flow|head|npsh|pressure|temperature|casing|impeller|seal|motor|qty|nos)\b",
    re.I,
)
_PROTECTED_QUALIFIER_RE = re.compile(
    r"\b(not|no|never|without|neither|nor|except|unless|excluding|other\s+than|provided\s+that|"
    r"subject\s+to|within\s+\d+|prior\s+to|no\s+later\s+than|valid\s+for|rejected|disqualif\w*|"
    r"forfeit\w*|testing\s+charges|at\s+supplier\s+cost|or\s+equivalent|alternatively|if|where)\b",
    re.I,
)


def _split_subclauses_preserving_offsets(text: str) -> list[tuple[int, int, str]]:
    """Return non-overlapping [(start, end, slice_text)] respecting sentence/newline/compound boundaries."""
    spans: list[tuple[int, int, str]] = []
    pos = 0
    n = len(text)
    # First split on sentence punctuation or newlines while computing exact offsets
    for m in _CLAUSE_SPLIT_RE.finditer(text):
        end = m.start()
        if end > pos:
            piece = text[pos:end]
            spans.append((pos, end, piece))
        pos = m.end()
    if pos < n:
        spans.append((pos, n, text[pos:n]))

    # Decompose long clauses with explicit ", unless ..." / "; provided that" / " or alternatively " when meaningful
    refined: list[tuple[int, int, str]] = []
    sub_split_re = re.compile(r"(?:;\s*|\s+(?=(?:unless|except\s+for|provided\s+that|alternatively|or\s+equivalent)\b))", re.I)
    for st, en, chunk in spans:
        sub_pos = 0
        has_sub = False
        for sm in sub_split_re.finditer(chunk):
            if sm.start() > sub_pos and len(chunk[sub_pos : sm.start()].strip()) >= 12 and len(chunk[sm.start() :].strip()) >= 12:
                refined.append((st + sub_pos, st + sm.start(), chunk[sub_pos : sm.start()]))
                sub_pos = sm.start()
                has_sub = True
        if has_sub:
            refined.append((st + sub_pos, en, chunk[sub_pos:]))
        else:
            refined.append((st, en, chunk))

    result: list[tuple[int, int, str]] = []
    for st, en, raw in refined:
        l_strip = len(raw) - len(raw.lstrip())
        r_strip = len(raw) - len(raw.rstrip())
        c_start = st + l_strip
        c_end = max(c_start, en - r_strip)
        clean = text[c_start:c_end]
        if len(clean) >= 5:
            result.append((c_start, c_end, clean))
    return result


def decompose_fragment_into_atoms(frag: CanonicalFragment) -> list[AtomicObligation]:
    """Decompose a single canonical fragment into context-linked AtomicObligation units."""
    if frag.fragment_type in {FragmentType.HEADER, FragmentType.FOOTER}:
        return []
    text = frag.original_text
    if not text.strip():
        return []

    raw_spans = _split_subclauses_preserving_offsets(text)
    atoms: list[AtomicObligation] = []
    for idx, (st, en, sub) in enumerate(raw_spans):
        actor_m = _ACTOR_RE.search(sub)
        if _MODALITY_PROHIBITION_RE.search(sub):
            modality = "prohibition"
        elif _MODALITY_MANDATORY_RE.search(sub):
            modality = "mandatory"
        elif _MODALITY_PREFERRED_RE.search(sub):
            modality = "preferred"
        else:
            modality = "informational"

        val_m = _VAL_UNIT_RE.search(sub)
        op_raw = val_m.group(1).strip() if (val_m and val_m.group(1)) else None
        val_raw = val_m.group("val").strip() if (val_m and val_m.group("val")) else None
        unit_raw = val_m.group("unit").strip() if (val_m and val_m.group("unit")) else None

        time_m = _TIME_COND_RE.search(sub)
        exc_m = _EXCEPTION_RE.search(sub)
        cons_m = _CONSEQUENCE_RE.search(sub)
        app_m = _APPLICABILITY_RE.search(sub)

        if _OR_BRANCH_RE.search(sub):
            connector = "or"
        elif _AND_CONNECTOR_RE.search(sub):
            connector = "and"
        else:
            connector = "none"

        has_protected = bool(_PROTECTED_QUALIFIER_RE.search(sub))
        is_meaningful = bool(
            _ACTION_OR_OBLIGATION_SIGNALS.search(sub)
            or has_protected
            or frag.fragment_type in {FragmentType.TABLE_ROW, FragmentType.CALLOUT, FragmentType.LIST_ITEM}
        )
        # Skip single-line section titles that carry no requirement or qualifier
        if frag.fragment_type == FragmentType.HEADING and not val_raw and not _MODALITY_MANDATORY_RE.search(sub):
            is_meaningful = False

        atoms.append(
            AtomicObligation(
                atom_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"atom:{frag.fragment_id}:{st}:{en}:{idx}")),
                parent_fragment_id=frag.fragment_id,
                document_id=frag.document_id,
                char_start=st,
                char_end=en,
                text=sub,
                actor=actor_m.group(1) if actor_m else None,
                required_action=sub[:180],
                target=", ".join(frag.heading_hierarchy[-1:]) if frag.heading_hierarchy else None,
                modality=modality,
                value=val_raw,
                unit=unit_raw,
                operator=op_raw,
                time_condition=time_m.group(0).strip() if time_m else None,
                exception=exc_m.group(0).strip() if exc_m else None,
                consequence=cons_m.group(0).strip() if cons_m else None,
                applicability=app_m.group(0).strip() if app_m else None,
                logic_connector=connector,
                parent_clause_ref=frag.clause_ref,
                parent_heading_path=list(frag.heading_hierarchy),
                contains_protected_qualifier=has_protected,
                is_meaningful_obligation=is_meaningful,
            )
        )
    return atoms
