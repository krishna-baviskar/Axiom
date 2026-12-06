"""Interval-based sub-clause span accounting and non-destructive residual masking."""

from __future__ import annotations

import re

from axiom.compliance.models import CommercialConditionModel
from axiom.documents.fragments import CanonicalFragment
from axiom.requirements.models import TechnicalRequirementIR
from axiom.zero_loss.audit_models import AtomicObligation, SpanInterval

_NEGATION_RE = re.compile(r"\b(not|no|never|without|neither|nor|prohibited|forbidden)\b", re.I)
_EXCEPTION_WORD_RE = re.compile(r"\b(except(?:\s+for)?|unless|excluding|other\s+than|provided\s+that|subject\s+to)\b", re.I)
_DEADLINE_WORD_RE = re.compile(r"\b(within\s+\d+\s+(?:days?|weeks?|months?)|prior\s+to|no\s+later\s+than|valid\s+for\s+\d+)\b", re.I)
_CONSEQUENCE_WORD_RE = re.compile(r"\b(summarily\s+rejected|liable\s+for\s+rejection|shall\s+be\s+rejected|disqualif\w*|forfeit\w*|penalt(?:y|ies))\b", re.I)
_OR_ALT_RE = re.compile(r"\b(alternatively|or\s+equivalent|either\s+.+?\s+or)\b", re.I)
_TESTING_COST_RE = re.compile(r"\b(witnessed\s+test\w*|third[-\s]?party\s+inspection|testing\s+charges?|cost\s+of\s+testing)\b", re.I)


def merge_intervals(intervals: list[SpanInterval]) -> list[SpanInterval]:
    """Merge overlapping or adjacent intervals cleanly."""
    clean = sorted((iv for iv in intervals if iv.end > iv.start), key=lambda x: (x.start, x.end))
    if not clean:
        return []
    merged: list[SpanInterval] = [clean[0]]
    for iv in clean[1:]:
        prev = merged[-1]
        if iv.start <= prev.end:
            merged[-1] = SpanInterval(
                start=prev.start,
                end=max(prev.end, iv.end),
                label=prev.label,
                requirement_id=prev.requirement_id or iv.requirement_id,
                protected_qualifier=prev.protected_qualifier or iv.protected_qualifier,
            )
        else:
            merged.append(iv)
    return merged


def subtract_intervals(total_len: int, covered: list[SpanInterval]) -> list[tuple[int, int]]:
    """Return sorted uncovered half-open intervals inside [0, total_len)."""
    if total_len <= 0:
        return []
    merged = merge_intervals(covered)
    uncovered: list[tuple[int, int]] = []
    cursor = 0
    for iv in merged:
        st = max(0, min(total_len, iv.start))
        en = max(0, min(total_len, iv.end))
        if st > cursor:
            uncovered.append((cursor, st))
        cursor = max(cursor, en)
    if cursor < total_len:
        uncovered.append((cursor, total_len))
    return uncovered


def _qualifier_protected_from_masking(
    span_text: str,
    supporting_reqs: list[TechnicalRequirementIR],
    supporting_comms: list[CommercialConditionModel],
) -> bool:
    """Return True if a sub-span contains qualifiers NOT captured by the covering claims."""
    if _NEGATION_WORD_MISSING(span_text, supporting_reqs):
        return True
    if _EXCEPTION_WORD_RE.search(span_text):
        has_exc = any(r.exceptions for r in supporting_reqs) or any(c.exceptions for c in supporting_comms)
        if not has_exc:
            return True
    if _DEADLINE_WORD_RE.search(span_text):
        has_deadline = any(c.deadline for c in supporting_comms)
        if not has_deadline:
            return True
    if _CONSEQUENCE_WORD_RE.search(span_text):
        has_cons = any(c.consequence_of_noncompliance for c in supporting_comms)
        if not has_cons:
            return True
    if _OR_ALT_RE.search(span_text):
        has_or = any(
            r.logical_expression is not None and r.logical_expression.node_type == "or"
            for r in supporting_reqs
        ) or any(
            c.logical_condition_tree is not None and c.logical_condition_tree.node_type == "or"
            for c in supporting_comms
        )
        if not has_or:
            return True
    if _TESTING_COST_RE.search(span_text):
        has_test_or_eval = any(r.canonical_parameter_name in {"performance_testing", "hydrostatic_testing"} for r in supporting_reqs) or any(
            c.category.value == "evaluation_criteria" for c in supporting_comms
        )
        if not has_test_or_eval:
            return True
    return False


def _NEGATION_WORD_MISSING(span_text: str, supporting_reqs: list[TechnicalRequirementIR]) -> bool:
    if not _NEGATION_RE.search(span_text):
        return False
    return not any(
        r.modality.value == "prohibition" or "not" in str(r.normalized_value or "").lower()
        for r in supporting_reqs
    )


def _locate_narrow_claim_span(
    frag_text: str,
    *,
    excerpt: str,
    value_hint: str | None,
    unit_hint: str | None,
    atom_bounds: list[tuple[int, int]],
) -> tuple[int, int] | None:
    """Locate the sub-clause span supported by one claim without masking unrelated sibling clauses."""
    # Prefer finding the atom containing the extracted value + unit/excerpt cleanly
    needle = f"{value_hint or ''} {unit_hint or ''}".strip()
    if atom_bounds:
        matching_atoms: list[tuple[int, int]] = []
        for st, en in atom_bounds:
            slice_txt = frag_text[st:en]
            if needle and needle.lower() in slice_txt.lower():
                matching_atoms.append((st, en))
            elif excerpt and len(excerpt) >= 12 and excerpt.strip()[:40].lower() in slice_txt.lower():
                matching_atoms.append((st, en))
        if len(matching_atoms) == 1:
            return matching_atoms[0]

    # Exact substring match of narrow excerpt (avoid matching entire multi-clause fragment blindly)
    if excerpt:
        ex_clean = excerpt.strip()
        pos = frag_text.find(ex_clean)
        if pos >= 0:
            # Never mask across multiple atoms unless the claim excerpt itself only lives inside one atom
            if atom_bounds:
                for st, en in atom_bounds:
                    if st <= pos and pos + min(len(ex_clean), 40) <= en:
                        # Only mask up to `end` if value/key only covers that sub-span
                        sub_slice = frag_text[st:en]
                        if ";" in sub_slice or ", unless" in sub_slice.lower() or " except " in sub_slice.lower():
                            if needle:
                                v_pos = sub_slice.lower().find(needle.lower())
                                if v_pos >= 0:
                                    return (st + max(0, v_pos - 24), min(en, st + v_pos + len(needle) + 8))
                        return (st, en)
            return (pos, pos + len(ex_clean))

    # Fallback: narrow window around extracted value inside fragment
    if value_hint:
        vp = frag_text.lower().find(value_hint.lower())
        if vp >= 0:
            left = max(0, vp - 28)
            right = min(len(frag_text), vp + len(value_hint) + len(unit_hint or "") + 8)
            return (left, right)
    return None


def compute_fragment_span_mask(
    frag: CanonicalFragment,
    *,
    atoms: list[AtomicObligation],
    tech_reqs: list[TechnicalRequirementIR],
    comm_conds: list[CommercialConditionModel],
) -> tuple[list[SpanInterval], list[SpanInterval], float, str]:
    """Compute covered spans, residual uncovered spans, coverage ratio, and non-destructive masked preview."""
    text = frag.original_text
    n = len(text)
    if n == 0:
        return ([], [], 1.0, "")

    atom_bounds = [(a.char_start, a.char_end) for a in atoms]
    raw_covered: list[SpanInterval] = []

    req_by_id = {r.requirement_id: r for r in tech_reqs}
    comm_by_id = {c.condition_id: c for c in comm_conds}

    for req in tech_reqs:
        for ev in req.evidence_references:
            if ev.source_fragment_id != frag.fragment_id:
                continue
            loc = _locate_narrow_claim_span(
                text,
                excerpt=ev.exact_supporting_text,
                value_hint=req.original_value,
                unit_hint=req.original_unit,
                atom_bounds=atom_bounds,
            )
            if loc is None:
                continue
            st, en = loc
            # Guard: trim trailing exception/unless/negation qualifiers if not captured by req!
            sub_txt = text[st:en]
            qual_m = re.search(
                r"\s*(?:,\s*)?\b(unless|except(?:\s+for)?|excluding|provided\s+that|subject\s+to|otherwise\s+rejected)\b",
                sub_txt,
                re.I,
            )
            if qual_m and not req.exceptions:
                en = st + qual_m.start()
            if en > st and not _qualifier_protected_from_masking(text[st:en], [req], []):
                raw_covered.append(
                    SpanInterval(
                        start=st,
                        end=en,
                        label=f"tech:{req.canonical_parameter_name}",
                        requirement_id=req.requirement_id,
                    )
                )

    for cond in comm_conds:
        for ev in cond.evidence:
            if ev.source_fragment_id != frag.fragment_id:
                continue
            loc = _locate_narrow_claim_span(
                text,
                excerpt=ev.exact_supporting_text,
                value_hint=str(cond.threshold) if cond.threshold is not None else None,
                unit_hint=cond.measurement_unit,
                atom_bounds=atom_bounds,
            )
            if loc is None:
                continue
            st, en = loc
            sub_txt = text[st:en]
            qual_m = re.search(
                r"\s*(?:,\s*)?\b(unless|except(?:\s+for)?|excluding|other\s+than)\b",
                sub_txt,
                re.I,
            )
            if qual_m and not cond.exceptions:
                en = st + qual_m.start()
            if en > st and not _qualifier_protected_from_masking(text[st:en], [], [cond]):
                raw_covered.append(
                    SpanInterval(
                        start=st,
                        end=en,
                        label=f"comm:{cond.category.value}",
                        requirement_id=cond.condition_id,
                    )
                )

    merged_covered = merge_intervals(raw_covered)
    uncovered_raw = subtract_intervals(n, merged_covered)

    uncovered_spans: list[SpanInterval] = []
    for ust, uen in uncovered_raw:
        snippet = text[ust:uen].strip()
        if len(snippet) < 4:
            continue
        protected = _qualifier_protected_from_masking(
            snippet,
            list(req_by_id.values()),
            list(comm_by_id.values()),
        )
        uncovered_spans.append(
            SpanInterval(
                start=ust,
                end=uen,
                label="protected_qualifier_residual" if protected else "uncovered_residual",
                protected_qualifier=protected,
            )
        )

    covered_chars = sum(iv.end - iv.start for iv in merged_covered)
    ratio = round(min(1.0, max(0.0, covered_chars / max(1, n))), 4)

    # Render non-destructive masked preview for side-by-side UI inspection
    pieces: list[str] = []
    cursor = 0
    for iv in merged_covered:
        if iv.start > cursor:
            pieces.append(text[cursor : iv.start])
        tag = iv.label
        pieces.append(f"«COVERED:{tag}»")
        cursor = iv.end
    if cursor < n:
        pieces.append(text[cursor:])
    masked_preview = "".join(pieces)
    return (merged_covered, uncovered_spans, ratio, masked_preview)
