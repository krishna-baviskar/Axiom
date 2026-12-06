"""Adaptive OpenCV image preprocessing with coordinate preservation for OCR and drawings."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Literal

import cv2
import numpy as np

from axiom.documents.coordinates import BoundingBox

PreprocessingProfile = Literal["document_clean", "low_contrast_scan", "engineering_drawing"]


@dataclass(frozen=True, slots=True)
class ImageQualityProfile:
    width: int
    height: int
    mean_luminance: float
    contrast_std: float
    blur_laplacian_var: float
    thin_edge_density: float
    estimated_skew_deg: float
    recommended_profile: PreprocessingProfile


@dataclass(frozen=True, slots=True)
class TransformCoordinateMap:
    """Maps bounding boxes from transformed/cropped/rotated OCR space back to original pixels."""

    orig_width: int
    orig_height: int
    transformed_width: int
    transformed_height: int
    rotation_ccw_deg: int = 0  # 0, 90, 180, 270
    skew_angle_deg: float = 0.0
    crop_x0: int = 0
    crop_y0: int = 0
    scale_x: float = 1.0
    scale_y: float = 1.0

    def map_bbox_to_original(self, x0: float, y0: float, x1: float, y1: float) -> BoundingBox:
        """Invert scale, rotation, and crop offsets back into original image pixel bounds."""
        ux0 = x0 / self.scale_x
        uy0 = y0 / self.scale_y
        ux1 = x1 / self.scale_x
        uy1 = y1 / self.scale_y

        w_rot = self.transformed_width / self.scale_x
        h_rot = self.transformed_height / self.scale_y

        pts = [(ux0, uy0), (ux1, uy0), (ux1, uy1), (ux0, uy1)]
        unrotated: list[tuple[float, float]] = []
        for px, py in pts:
            if self.rotation_ccw_deg == 90:
                # 90 CCW: (x_new, y_new) = (y_old, W_crop - x_old) -> inverse
                unrotated.append((h_rot - py, px))
            elif self.rotation_ccw_deg == 180:
                unrotated.append((w_rot - px, h_rot - py))
            elif self.rotation_ccw_deg == 270:
                unrotated.append((py, w_rot - px))
            else:
                unrotated.append((px, py))

        xs = [p[0] + self.crop_x0 for p in unrotated]
        ys = [p[1] + self.crop_y0 for p in unrotated]

        ox0 = max(0.0, min(xs))
        oy0 = max(0.0, min(ys))
        ox1 = min(float(self.orig_width), max(xs))
        oy1 = min(float(self.orig_height), max(ys))
        if ox1 < ox0:
            ox1 = ox0
        if oy1 < oy0:
            oy1 = oy0

        return BoundingBox(
            x0=round(ox0, 2),
            y0=round(oy0, 2),
            x1=round(ox1, 2),
            y1=round(oy1, 2),
            unit="px",
            page_width=float(self.orig_width),
            page_height=float(self.orig_height),
        )


@dataclass(slots=True)
class PreprocessedImage:
    image: np.ndarray
    profile_used: PreprocessingProfile
    steps_applied: list[str] = field(default_factory=list)
    coord_map: TransformCoordinateMap | None = None


def _estimate_skew_angle(gray: np.ndarray) -> float:
    """Estimate dominant near-horizontal text skew in [-15, +15] degrees without altering image."""
    edges = cv2.Canny(gray, 50, 150)
    lines = cv2.HoughLinesP(
        edges,
        rho=1.0,
        theta=math.pi / 180.0,
        threshold=60,
        minLineLength=max(30, min(gray.shape[1], 120)),
        maxLineGap=10,
    )
    if lines is None or len(lines) == 0:
        return 0.0

    angles: list[float] = []
    for line in lines[:200]:
        coords = line[0] if getattr(line, "ndim", 1) == 2 else line
        x1, y1, x2, y2 = int(coords[0]), int(coords[1]), int(coords[2]), int(coords[3])
        dx = x2 - x1
        dy = y2 - y1
        if dx == 0:
            continue
        angle = math.degrees(math.atan2(dy, dx))
        if -15.0 <= angle <= 15.0:
            angles.append(angle)
    if not angles:
        return 0.0
    return round(float(np.median(angles)), 2)


def inspect_image_profile(
    image_bgr: np.ndarray,
    *,
    is_drawing_hint: bool = False,
) -> ImageQualityProfile:
    """Inspect contrast, blur, thin-line density, and skew to pick tailored preprocessing."""
    height, width = image_bgr.shape[:2]
    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY) if image_bgr.ndim == 3 else image_bgr

    mean_lum = float(np.mean(gray))
    contrast_std = float(np.std(gray))
    blur_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    edges = cv2.Canny(gray, 40, 140)
    thin_edge_density = float(np.count_nonzero(edges)) / max(1, height * width)
    skew_deg = _estimate_skew_angle(gray)

    if is_drawing_hint or (width > height * 1.15 and thin_edge_density < 0.09 and contrast_std > 25):
        profile: PreprocessingProfile = "engineering_drawing"
    elif contrast_std < 38.0 or mean_lum < 145.0:
        profile = "low_contrast_scan"
    else:
        profile = "document_clean"

    return ImageQualityProfile(
        width=width,
        height=height,
        mean_luminance=round(mean_lum, 2),
        contrast_std=round(contrast_std, 2),
        blur_laplacian_var=round(blur_var, 2),
        thin_edge_density=round(thin_edge_density, 4),
        estimated_skew_deg=skew_deg,
        recommended_profile=profile,
    )


def _rotate_orthogonal(img: np.ndarray, ccw_deg: int) -> np.ndarray:
    if ccw_deg == 90:
        return cv2.rotate(img, cv2.ROTATE_90_COUNTERCLOCKWISE)
    if ccw_deg == 180:
        return cv2.rotate(img, cv2.ROTATE_180)
    if ccw_deg == 270:
        return cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE)
    return img


def preprocess_region(
    image_bgr: np.ndarray,
    *,
    profile: PreprocessingProfile | None = None,
    is_drawing_hint: bool = False,
    crop_bbox: tuple[int, int, int, int] | None = None,
    rotation_ccw_deg: int = 0,
    upscale_factor: float = 1.0,
    apply_adaptive_threshold: bool = False,
) -> PreprocessedImage:
    """Apply non-destructive tailored preprocessing while recording inverse coordinate maps."""
    orig_h, orig_w = image_bgr.shape[:2]
    crop_x0, crop_y0 = 0, 0
    working = image_bgr
    if crop_bbox is not None:
        cx0, cy0, cx1, cy1 = crop_bbox
        cx0 = max(0, min(orig_w - 1, cx0))
        cy0 = max(0, min(orig_h - 1, cy0))
        cx1 = max(cx0 + 1, min(orig_w, cx1))
        cy1 = max(cy0 + 1, min(orig_h, cy1))
        crop_x0, crop_y0 = cx0, cy0
        working = image_bgr[cy0:cy1, cx0:cx1].copy()

    if rotation_ccw_deg in {90, 180, 270}:
        working = _rotate_orthogonal(working, rotation_ccw_deg)

    quality = inspect_image_profile(working, is_drawing_hint=is_drawing_hint)
    chosen = profile or quality.recommended_profile
    steps: list[str] = []

    gray = cv2.cvtColor(working, cv2.COLOR_BGR2GRAY) if working.ndim == 3 else working.copy()
    steps.append("grayscale")

    if abs(quality.estimated_skew_deg) >= 0.7 and chosen != "engineering_drawing":
        h, w = gray.shape[:2]
        center = (w / 2.0, h / 2.0)
        mat = cv2.getRotationMatrix2D(center, quality.estimated_skew_deg, 1.0)
        gray = cv2.warpAffine(
            gray,
            mat,
            (w, h),
            flags=cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_REPLICATE,
        )
        steps.append(f"deskew({quality.estimated_skew_deg}deg)")

    if chosen == "low_contrast_scan":
        clahe = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8))
        gray = clahe.apply(gray)
        steps.append("clahe(2.2)")
        gray = cv2.bilateralFilter(gray, d=5, sigmaColor=35, sigmaSpace=35)
        steps.append("bilateral_denoise")
        if apply_adaptive_threshold:
            gray = cv2.adaptiveThreshold(
                gray,
                255,
                cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                cv2.THRESH_BINARY,
                blockSize=25,
                C=11,
            )
            steps.append("adaptive_threshold_safe")
    elif chosen == "engineering_drawing":
        # Preserve thin ticks, decimal dots, and symbols: mild CLAHE only, no erosion/binarization
        clahe = cv2.createCLAHE(clipLimit=1.5, tileGridSize=(8, 8))
        gray = clahe.apply(gray)
        steps.append("clahe_drawing_preserve(1.5)")
    else:
        steps.append("clean_passthrough")

    scale_x = 1.0
    scale_y = 1.0
    if upscale_factor > 1.01:
        new_w = max(1, int(round(gray.shape[1] * upscale_factor)))
        new_h = max(1, int(round(gray.shape[0] * upscale_factor)))
        scale_x = new_w / max(1, gray.shape[1])
        scale_y = new_h / max(1, gray.shape[0])
        gray = cv2.resize(gray, (new_w, new_h), interpolation=cv2.INTER_CUBIC)
        steps.append(f"upscale({upscale_factor:.2f}x)")

    rgb_out = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    coord_map = TransformCoordinateMap(
        orig_width=orig_w,
        orig_height=orig_h,
        transformed_width=rgb_out.shape[1],
        transformed_height=rgb_out.shape[0],
        rotation_ccw_deg=rotation_ccw_deg,
        skew_angle_deg=quality.estimated_skew_deg,
        crop_x0=crop_x0,
        crop_y0=crop_y0,
        scale_x=scale_x,
        scale_y=scale_y,
    )
    return PreprocessedImage(
        image=rgb_out,
        profile_used=chosen,
        steps_applied=steps,
        coord_map=coord_map,
    )
