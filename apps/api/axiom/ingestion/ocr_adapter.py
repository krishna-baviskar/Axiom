"""Pluggable adaptive OCR interface with lazy singleton loading and resolution escalation."""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
from typing import Protocol

import cv2
import numpy as np

from axiom.documents.coordinates import BoundingBox, ImageRegionRef
from axiom.documents.models import OcrQualityIndicators
from axiom.ingestion.preprocessing import (
    PreprocessingProfile,
    inspect_image_profile,
    preprocess_region,
)


@dataclass(frozen=True, slots=True)
class OcrTextDetection:
    text: str
    confidence: float
    bbox_px: tuple[float, float, float, float]  # x0, y0, x1, y1 in input image space


@dataclass(frozen=True, slots=True)
class OcrEngineRunResult:
    detections: list[OcrTextDetection]
    engine_name: str
    degraded_reason: str | None = None


class OcrEngineProtocol(Protocol):
    engine_name: str

    def recognize(self, image_bgr: np.ndarray) -> OcrEngineRunResult: ...


DEFAULT_OCR_ENGINE = "rapidocr-onnxruntime"


class RapidOcrEngine:
    """Run OCR locally using the ONNX models bundled with RapidOCR."""

    engine_name = DEFAULT_OCR_ENGINE
    _lock = threading.Lock()
    _instance = None

    def recognize(self, image_bgr: np.ndarray) -> OcrEngineRunResult:
        try:
            with self._lock:
                if type(self)._instance is None:
                    from rapidocr import RapidOCR

                    type(self)._instance = RapidOCR(params={
                        "EngineConfig.onnxruntime.intra_op_num_threads": 2,
                        "EngineConfig.onnxruntime.inter_op_num_threads": 1,
                    })
                result = type(self)._instance(image_bgr)
            detections = []
            if result.boxes is not None:
                for text, score, box in zip(result.txts, result.scores, result.boxes, strict=True):
                    if text.strip():
                        x, y = box.T
                        detections.append(OcrTextDetection(
                            text.strip(), float(score),
                            (float(x.min()), float(y.min()), float(x.max()), float(y.max())),
                        ))
            return OcrEngineRunResult(detections, self.engine_name)
        except Exception as exc:
            return OcrEngineRunResult(
                [], self.engine_name, f"OCR runtime unavailable ({type(exc).__name__})."
            )


@dataclass(frozen=True, slots=True)
class AdaptiveOcrLine:
    text: str
    confidence: float
    original_bbox: BoundingBox
    region_ref: ImageRegionRef | None
    dpi_used: int
    rotation_ccw_deg: int
    retry_escalated: bool


@dataclass(slots=True)
class AdaptiveOcrOutput:
    lines: list[AdaptiveOcrLine]
    quality: OcrQualityIndicators
    escalations_performed: int = 0
    unreadable_regions: list[ImageRegionRef] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def detect_candidate_regions(
    image_bgr: np.ndarray,
    *,
    max_regions: int = 12,
) -> list[tuple[int, int, int, int]]:
    """Locate dense text/callout bounding regions via morphological grouping without destroying thin lines."""
    h, w = image_bgr.shape[:2]
    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY) if image_bgr.ndim == 3 else image_bgr
    grad_x = cv2.Sobel(gray, cv2.CV_8U, 1, 0, ksize=3)
    _, thresh = cv2.threshold(grad_x, 30, 255, cv2.THRESH_BINARY)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(15, w // 40), max(5, h // 100)))
    dilated = cv2.dilate(thresh, kernel, iterations=2)
    contours, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    boxes: list[tuple[int, int, int, int]] = []
    min_area = max(400, (w * h) // 2500)
    for cnt in contours:
        x, y, bw, bh = cv2.boundingRect(cnt)
        if bw * bh < min_area or bw < 20 or bh < 10:
            continue
        pad = 10
        boxes.append((max(0, x - pad), max(0, y - pad), min(w, x + bw + pad), min(h, y + bh + pad)))

    boxes.sort(key=lambda b: (b[1], b[0]))
    return boxes[:max_regions]


class AdaptiveOcrRunner:
    """Runs orientation-aware, selective-region, progressively escalated OCR."""

    def __init__(
        self,
        engine: OcrEngineProtocol | None = None,
        *,
        dpi_base: int = 150,
        dpi_forensic: int = 300,
        low_confidence_threshold: float = 0.72,
        unreadable_threshold: float = 0.45,
        lang: str = "en",
    ) -> None:
        self._engine = engine or RapidOcrEngine()
        self._dpi_base = dpi_base
        self._dpi_forensic = max(dpi_base, dpi_forensic)
        self._low_conf = low_confidence_threshold
        self._unreadable_conf = unreadable_threshold

    def _detect_best_orientation(
        self,
        image_bgr: np.ndarray,
        profile_hint: PreprocessingProfile,
    ) -> int:
        """Test 0 vs 90/270 CCW orientation using quick edge aspect + optional probe."""
        gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY) if image_bgr.ndim == 3 else image_bgr
        # Horizontal vs vertical Sobel energy indicates text baseline direction
        gx = float(np.sum(np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3))))
        gy = float(np.sum(np.abs(cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3))))
        if gy > gx * 1.45 or profile_hint == "engineering_drawing":
            return 0
        # Strong vertical edge dominance in text scans often indicates 90/270 rotated page
        if gx > gy * 1.8:
            # Probe 90 CCW vs 270 CCW using OCR confidence if available
            best_rot = 0
            best_score = -1.0
            for rot in (0, 90, 270):
                prep = preprocess_region(image_bgr, profile=profile_hint, rotation_ccw_deg=rot)
                probe = self._engine.recognize(prep.image)
                score = sum(d.confidence * len(d.text) for d in probe.detections)
                if score > best_score:
                    best_score = score
                    best_rot = rot
            return best_rot
        return 0

    def process_image(
        self,
        image_bgr: np.ndarray,
        *,
        page_number: int = 1,
        is_drawing: bool = False,
        enable_escalation: bool = True,
        dpi_current: int | None = None,
    ) -> AdaptiveOcrOutput:
        """Process full page or drawing with adaptive preprocessing and targeted low-confidence retry."""
        active_dpi = dpi_current or (self._dpi_forensic if is_drawing else self._dpi_base)
        orig_h, orig_w = image_bgr.shape[:2]
        profile_info = inspect_image_profile(image_bgr, is_drawing_hint=is_drawing)
        rot_deg = self._detect_best_orientation(image_bgr, profile_info.recommended_profile)

        prep = preprocess_region(
            image_bgr,
            profile=profile_info.recommended_profile,
            is_drawing_hint=is_drawing,
            rotation_ccw_deg=rot_deg,
        )
        base_run = self._engine.recognize(prep.image)

        warnings: list[str] = []
        if base_run.degraded_reason:
            warnings.append(base_run.degraded_reason)

        lines: list[AdaptiveOcrLine] = []
        low_conf_regions: list[tuple[int, int, int, int]] = []
        unreadable_regions: list[ImageRegionRef] = []
        escalations = 0

        coord_map = prep.coord_map
        assert coord_map is not None

        for det in base_run.detections:
            orig_bbox = coord_map.map_bbox_to_original(*det.bbox_px)
            if enable_escalation and det.confidence < self._low_conf:
                pad = 12
                cx0 = max(0, int(orig_bbox.x0) - pad)
                cy0 = max(0, int(orig_bbox.y0) - pad)
                cx1 = min(orig_w, int(orig_bbox.x1) + pad)
                cy1 = min(orig_h, int(orig_bbox.y1) + pad)
                low_conf_regions.append((cx0, cy0, cx1, cy1))
                # Retry targeted region with upscale + safe adaptive threshold
                escalations += 1
                upscale = max(1.5, self._dpi_forensic / max(72, active_dpi))
                retry_prep = preprocess_region(
                    image_bgr,
                    profile="low_contrast_scan" if not is_drawing else "engineering_drawing",
                    is_drawing_hint=is_drawing,
                    crop_bbox=(cx0, cy0, cx1, cy1),
                    rotation_ccw_deg=rot_deg,
                    upscale_factor=upscale,
                    apply_adaptive_threshold=not is_drawing,
                )
                retry_run = self._engine.recognize(retry_prep.image)
                del retry_prep.image
                if retry_run.detections:
                    best_retry = max(retry_run.detections, key=lambda r: r.confidence)
                    if best_retry.confidence > det.confidence:
                        assert retry_prep.coord_map is not None
                        mapped_retry = retry_prep.coord_map.map_bbox_to_original(*best_retry.bbox_px)
                        if best_retry.confidence < self._unreadable_conf:
                            unreadable_regions.append(
                                ImageRegionRef(
                                    region_id=str(uuid.uuid4()),
                                    page_number=page_number,
                                    region_kind="callout" if is_drawing else "general_region",
                                    bbox=mapped_retry,
                                    dpi=self._dpi_forensic,
                                    rotation_deg=float(rot_deg),
                                )
                            )
                        lines.append(
                            AdaptiveOcrLine(
                                text=best_retry.text,
                                confidence=best_retry.confidence,
                                original_bbox=mapped_retry,
                                region_ref=None,
                                dpi_used=self._dpi_forensic,
                                rotation_ccw_deg=rot_deg,
                                retry_escalated=True,
                            )
                        )
                        continue

            if det.confidence < self._unreadable_conf:
                unreadable_regions.append(
                    ImageRegionRef(
                        region_id=str(uuid.uuid4()),
                        page_number=page_number,
                        region_kind="callout" if is_drawing else "general_region",
                        bbox=orig_bbox,
                        dpi=active_dpi,
                        rotation_deg=float(rot_deg),
                    )
                )

            lines.append(
                AdaptiveOcrLine(
                    text=det.text,
                    confidence=det.confidence,
                    original_bbox=orig_bbox,
                    region_ref=None,
                    dpi_used=active_dpi,
                    rotation_ccw_deg=rot_deg,
                    retry_escalated=False,
                )
            )

        # If full-page base pass returned nothing but candidate regions exist, probe selective regions
        if not lines and not base_run.degraded_reason and enable_escalation:
            for rx0, ry0, rx1, ry1 in detect_candidate_regions(image_bgr, max_regions=6):
                escalations += 1
                reg_prep = preprocess_region(
                    image_bgr,
                    profile="low_contrast_scan" if not is_drawing else "engineering_drawing",
                    is_drawing_hint=is_drawing,
                    crop_bbox=(rx0, ry0, rx1, ry1),
                    upscale_factor=2.0,
                )
                reg_run = self._engine.recognize(reg_prep.image)
                del reg_prep.image
                assert reg_prep.coord_map is not None
                for det in reg_run.detections:
                    mapped = reg_prep.coord_map.map_bbox_to_original(*det.bbox_px)
                    lines.append(
                        AdaptiveOcrLine(
                            text=det.text,
                            confidence=det.confidence,
                            original_bbox=mapped,
                            region_ref=None,
                            dpi_used=self._dpi_forensic,
                            rotation_ccw_deg=0,
                            retry_escalated=True,
                        )
                    )

        del prep.image

        if not lines and not warnings:
            warnings.append(f"OCR found no readable text on page {page_number}.")
        confs = [ln.confidence for ln in lines]
        mean_conf = round(sum(confs) / len(confs), 3) if confs else (0.0 if base_run.degraded_reason else None)
        min_conf = round(min(confs), 3) if confs else None

        quality = OcrQualityIndicators(
            ocr_used=(base_run.degraded_reason is None),
            engine_name=base_run.engine_name,
            dpi=self._dpi_forensic if escalations > 0 else active_dpi,
            mean_confidence=mean_conf,
            min_confidence=min_conf,
            is_low_confidence=bool(mean_conf is not None and mean_conf < self._low_conf),
            is_unreadable_suspect=bool(unreadable_regions or not lines),
            skew_angle_deg=profile_info.estimated_skew_deg,
            preprocessing_steps=list(prep.steps_applied),
        )
        return AdaptiveOcrOutput(
            lines=lines,
            quality=quality,
            escalations_performed=escalations,
            unreadable_regions=unreadable_regions,
            warnings=warnings,
        )
