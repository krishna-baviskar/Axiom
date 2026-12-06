"""Native PDF text quality and OCR sufficiency assessment."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

_CID_GARBLE_RE = re.compile(r"\(cid:\d+\)|\ufffd")


@dataclass(frozen=True, slots=True)
class NativePageAssessment:
    page_number: int
    char_count: int
    word_count: int
    alnum_ratio: float
    garble_ratio: float
    image_coverage_ratio: float
    page_mode: Literal["digital", "scanned", "hybrid_needs_ocr", "empty"]
    needs_ocr: bool
    reasons: tuple[str, ...]


def assess_native_pdf_page(
    *,
    page_number: int,
    text: str,
    image_coverage_ratio: float,
    has_drawings_or_vectors: bool = False,
) -> NativePageAssessment:
    """Judge whether native PDF text is trustworthy or requires OCR fallback/augmentation.

    Explicitly avoids classifying a scanned page as digital merely because it carries
    a small native header, page footer, or OCR watermark.
    """
    stripped = text.strip()
    char_count = len(stripped)
    words = stripped.split()
    word_count = len(words)

    if char_count == 0:
        alnum_ratio = 0.0
        garble_ratio = 0.0
    else:
        alnum_count = sum(1 for ch in stripped if ch.isalnum())
        alnum_ratio = alnum_count / char_count
        garble_matches = _CID_GARBLE_RE.findall(stripped)
        garble_ratio = min(1.0, (len(garble_matches) * 5) / char_count)

    reasons: list[str] = []

    if char_count == 0:
        if image_coverage_ratio > 0.02 or has_drawings_or_vectors:
            reasons.append("No extractable native text; page contains raster/vector imagery.")
            return NativePageAssessment(
                page_number=page_number,
                char_count=0,
                word_count=0,
                alnum_ratio=0.0,
                garble_ratio=0.0,
                image_coverage_ratio=round(image_coverage_ratio, 4),
                page_mode="scanned",
                needs_ocr=True,
                reasons=tuple(reasons),
            )
        reasons.append("Page contains neither extractable text nor visual regions.")
        return NativePageAssessment(
            page_number=page_number,
            char_count=0,
            word_count=0,
            alnum_ratio=0.0,
            garble_ratio=0.0,
            image_coverage_ratio=round(image_coverage_ratio, 4),
            page_mode="empty",
            needs_ocr=False,
            reasons=tuple(reasons),
        )

    if garble_ratio >= 0.15 or (char_count >= 20 and alnum_ratio < 0.35):
        reasons.append(
            f"Native text appears corrupted/non-unicode (alnum_ratio={alnum_ratio:.2f}, garble={garble_ratio:.2f})."
        )
        return NativePageAssessment(
            page_number=page_number,
            char_count=char_count,
            word_count=word_count,
            alnum_ratio=round(alnum_ratio, 3),
            garble_ratio=round(garble_ratio, 3),
            image_coverage_ratio=round(image_coverage_ratio, 4),
            page_mode="scanned",
            needs_ocr=True,
            reasons=tuple(reasons),
        )

    # Small native header/footer/watermark alongside dominant raster scan MUST still trigger OCR
    if image_coverage_ratio >= 0.25 and word_count < 80:
        reasons.append(
            f"Large raster region ({image_coverage_ratio:.0%}) with sparse native text ({word_count} words); hybrid OCR required."
        )
        return NativePageAssessment(
            page_number=page_number,
            char_count=char_count,
            word_count=word_count,
            alnum_ratio=round(alnum_ratio, 3),
            garble_ratio=round(garble_ratio, 3),
            image_coverage_ratio=round(image_coverage_ratio, 4),
            page_mode="hybrid_needs_ocr",
            needs_ocr=True,
            reasons=tuple(reasons),
        )

    if image_coverage_ratio >= 0.45:
        reasons.append(
            f"Page has embedded diagram/table image ({image_coverage_ratio:.0%}); selective image-region OCR required."
        )
        return NativePageAssessment(
            page_number=page_number,
            char_count=char_count,
            word_count=word_count,
            alnum_ratio=round(alnum_ratio, 3),
            garble_ratio=round(garble_ratio, 3),
            image_coverage_ratio=round(image_coverage_ratio, 4),
            page_mode="hybrid_needs_ocr",
            needs_ocr=True,
            reasons=tuple(reasons),
        )

    return NativePageAssessment(
        page_number=page_number,
        char_count=char_count,
        word_count=word_count,
        alnum_ratio=round(alnum_ratio, 3),
        garble_ratio=round(garble_ratio, 3),
        image_coverage_ratio=round(image_coverage_ratio, 4),
        page_mode="digital",
        needs_ocr=False,
        reasons=("Sufficient clean native vector text.",),
    )
