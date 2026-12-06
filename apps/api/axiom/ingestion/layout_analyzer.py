"""Multi-column layout analysis, heading hierarchy, and repeated header/footer detection."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

from axiom.documents.coordinates import BoundingBox
from axiom.documents.fragments import FragmentType

_CLAUSE_RE = re.compile(r"^\s*((?:SECTION|CLAUSE|ARTICLE|ANNEXURE|APPENDIX)?\s*\d+(?:\.\d+){0,4})\b", re.I)
_ALL_CAPS_HEADING_RE = re.compile(r"^[A-Z0-9][A-Z0-9\s\-/&(),.:]{3,70}$")


@dataclass(slots=True)
class RawTextBlock:
    page_number: int
    text: str
    bbox: BoundingBox
    avg_font_size: float = 10.0
    is_bold: bool = False
    is_rotated: bool = False


@dataclass(slots=True)
class AnalyzedLayoutBlock:
    page_number: int
    text: str
    bbox: BoundingBox
    reading_order: int
    fragment_type: FragmentType
    heading_hierarchy: list[str]
    clause_ref: str | None


def _normalize_band_text(text: str) -> str:
    # Collapse page numbers so "Page 1 of 10" and "Page 2 of 10" match as repeated headers/footers
    collapsed = re.sub(r"\b\d+\b", "#", text.strip().lower())
    return re.sub(r"\s+", " ", collapsed)


def detect_repeated_margin_lines(
    pages_blocks: dict[int, list[RawTextBlock]],
    min_pages_threshold: int = 3,
) -> set[str]:
    """Identify normalized top/bottom band strings that repeat across multiple pages."""
    if len(pages_blocks) < min_pages_threshold:
        return set()

    counts: Counter[str] = Counter()
    for blocks in pages_blocks.values():
        seen_on_page: set[str] = set()
        for blk in blocks:
            page_h = blk.bbox.page_height or 842.0
            rel_y0 = blk.bbox.y0 / page_h
            rel_y1 = blk.bbox.y1 / page_h
            if rel_y0 <= 0.12 or rel_y1 >= 0.88:
                norm = _normalize_band_text(blk.text)
                if 4 <= len(norm) <= 120 and norm not in seen_on_page:
                    counts[norm] += 1
                    seen_on_page.add(norm)
    return {text for text, cnt in counts.items() if cnt >= min_pages_threshold}


def _detect_column_split_x(blocks: list[RawTextBlock], page_width: float) -> float | None:
    """Detect whether a page uses a clear 2-column layout by checking vertical gutter clearance."""
    narrow = [b for b in blocks if (b.bbox.x1 - b.bbox.x0) < page_width * 0.48]
    if len(narrow) < 4:
        return None
    mid = page_width * 0.5
    left = [b for b in narrow if b.bbox.x1 <= mid + page_width * 0.03]
    right = [b for b in narrow if b.bbox.x0 >= mid - page_width * 0.03]
    crossing = [
        b for b in blocks if b.bbox.x0 < mid - page_width * 0.05 and b.bbox.x1 > mid + page_width * 0.05
    ]
    if len(left) >= 2 and len(right) >= 2 and len(crossing) <= 2:
        return mid
    return None


def order_and_classify_blocks(
    pages_blocks: dict[int, list[RawTextBlock]],
    *,
    body_font_size: float = 10.5,
) -> dict[int, list[AnalyzedLayoutBlock]]:
    """Sort blocks in multi-column reading order and track heading hierarchy & headers/footers."""
    repeated_margins = detect_repeated_margin_lines(pages_blocks)
    heading_stack: list[str] = []
    result: dict[int, list[AnalyzedLayoutBlock]] = {}

    for page_num in sorted(pages_blocks):
        blocks = pages_blocks[page_num]
        if not blocks:
            result[page_num] = []
            continue

        page_w = blocks[0].bbox.page_width or 595.0
        page_h = blocks[0].bbox.page_height or 842.0
        col_split = _detect_column_split_x(blocks, page_w)

        def _sort_key(blk: RawTextBlock) -> tuple[int, float, float]:
            if col_split is None:
                return (0, round(blk.bbox.y0, 1), round(blk.bbox.x0, 1))
            # Full-width top/bottom spans keep span band 0 or 3; left col=1; right col=2
            if blk.bbox.x0 < col_split * 0.65 and blk.bbox.x1 > col_split * 1.35:
                band = 0 if blk.bbox.y0 < page_h * 0.35 else 3
                return (band, round(blk.bbox.y0, 1), round(blk.bbox.x0, 1))
            col_idx = 1 if (blk.bbox.x0 + blk.bbox.x1) * 0.5 < col_split else 2
            return (col_idx, round(blk.bbox.y0, 1), round(blk.bbox.x0, 1))

        ordered = sorted(blocks, key=_sort_key)
        analyzed: list[AnalyzedLayoutBlock] = []

        for idx, blk in enumerate(ordered):
            text = blk.text.strip()
            if not text:
                continue

            norm_margin = _normalize_band_text(text)
            rel_y0 = blk.bbox.y0 / page_h
            rel_y1 = blk.bbox.y1 / page_h

            frag_type = FragmentType.PARAGRAPH
            clause_ref: str | None = None
            clause_match = _CLAUSE_RE.match(text)
            if clause_match:
                clause_ref = clause_match.group(1).strip()

            if norm_margin in repeated_margins:
                frag_type = FragmentType.HEADER if rel_y0 <= 0.2 else FragmentType.FOOTER
            elif (
                len(text) <= 100
                and (blk.avg_font_size >= body_font_size + 1.5 or (blk.is_bold and len(text.split()) <= 12))
                and not text.endswith(".")
            ) or (len(text) <= 70 and _ALL_CAPS_HEADING_RE.match(text) and len(text.split()) >= 2):
                frag_type = FragmentType.HEADING
                heading_stack = [*heading_stack[:2], text] if clause_ref and "." in clause_ref else [text]
            elif text.startswith(("•", "-", "*")) or re.match(r"^\(?[a-z0-9]{1,3}\)\s+", text):
                frag_type = FragmentType.LIST_ITEM
            elif rel_y1 >= 0.86 and text.lower().startswith(("note", "footnote", "*")):
                frag_type = FragmentType.FOOTNOTE

            analyzed.append(
                AnalyzedLayoutBlock(
                    page_number=page_num,
                    text=text,
                    bbox=blk.bbox,
                    reading_order=idx,
                    fragment_type=frag_type,
                    heading_hierarchy=list(heading_stack),
                    clause_ref=clause_ref,
                )
            )
        result[page_num] = analyzed

    return result
