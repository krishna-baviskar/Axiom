"""HyperCore selective adaptive OCR controller with region caching and buffer release."""

from __future__ import annotations

import hashlib
from typing import Any

import numpy as np

from axiom.hypercore.cache_keys import build_cache_key
from axiom.hypercore.cache_store import HyperCoreCacheStore
from axiom.hypercore.execution_profiles import HyperCoreProfileConfig
from axiom.hypercore.profiler import HyperCoreProfiler
from axiom.hypercore.resource_controller import ResourceController
from axiom.ingestion.ocr_adapter import AdaptiveOcrOutput, AdaptiveOcrRunner, OcrEngineProtocol


class HyperCoreAdaptiveOcrController:
    """Routes native vs rasterized pages selectively, caches OCR regions, and releases page arrays."""

    ENGINE_VERSION = "axiom-ocr-adapter-v4"

    def __init__(
        self,
        *,
        engine: OcrEngineProtocol,
        profile: HyperCoreProfileConfig,
        cache_store: HyperCoreCacheStore | None = None,
        resource_controller: ResourceController | None = None,
        profiler: HyperCoreProfiler | None = None,
    ) -> None:
        self._profile = profile
        self._cache = cache_store
        self._rc = resource_controller
        self._profiler = profiler
        self._runner = AdaptiveOcrRunner(
            engine=engine,
            dpi_base=profile.ocr_dpi_base,
            dpi_forensic=profile.ocr_dpi_escalated,
        )

    @staticmethod
    def should_run_page_ocr(
        *,
        native_text_char_count: int,
        embedded_image_count: int,
        is_drawing_hint: bool,
        profile: HyperCoreProfileConfig,
    ) -> bool:
        """Skip redundant full-page raster OCR on dense digital PDF pages in Fast/Balanced profiles."""
        if is_drawing_hint or embedded_image_count > 0:
            return True
        if native_text_char_count >= 120 and profile.ocr_skip_native_text_pages:
            return False
        return profile.enable_adaptive_ocr

    def process_image_region(
        self,
        *,
        workspace_id: str,
        image_bgr: np.ndarray,
        page_number: int = 1,
        is_drawing: bool = False,
    ) -> AdaptiveOcrOutput:
        img_bytes = image_bgr.tobytes()
        img_hash = hashlib.sha256(img_bytes).hexdigest()
        cache_key = build_cache_key(
            workspace_id=workspace_id,
            namespace="ocr_regions",
            input_content_hash=img_hash,
            parser_version=self.ENGINE_VERSION,
            processing_settings={
                "profile": self._profile.profile_name,
                "dpi_base": self._profile.ocr_dpi_base,
                "dpi_esc": self._profile.ocr_dpi_escalated,
                "is_drawing": is_drawing,
                "page_number": page_number,
                "image_shape": list(image_bgr.shape),
                "retry": self._profile.ocr_retry_low_confidence_regions,
            },
        )
        if self._cache is not None:
            cached = self._cache.get(
                workspace_id=workspace_id,
                namespace="ocr_regions",
                cache_key=cache_key,
            )
            if isinstance(cached, dict):
                if self._profiler is not None:
                    self._profiler.record_cache_hit("ocr_regions")
                return _deserialize_ocr_output(cached)

        if self._profiler is not None:
            self._profiler.record_cache_miss("ocr_regions")

        output = self._runner.process_image(
            image_bgr,
            page_number=page_number,
            is_drawing=is_drawing,
            enable_escalation=self._profile.ocr_retry_low_confidence_regions,
            dpi_current=self._profile.ocr_dpi_base,
        )
        if self._profiler is not None:
            self._profiler.record_ocr(pages=1, retries=output.escalations_performed)

        if self._cache is not None and output.lines and not output.warnings:
            self._cache.put(
                workspace_id=workspace_id,
                namespace="ocr_regions",
                cache_key=cache_key,
                payload=_serialize_ocr_output(output),
                status="ok",
            )
        if self._rc is not None:
            self._rc.release_buffers(img_bytes)
        return output


def _serialize_ocr_output(out: AdaptiveOcrOutput) -> dict[str, Any]:
    return {
        "lines": [
            {
                "text": ln.text,
                "confidence": ln.confidence,
                "original_bbox": ln.original_bbox.model_dump(mode="json"),
                "dpi_used": ln.dpi_used,
                "rotation_ccw_deg": ln.rotation_ccw_deg,
                "retry_escalated": ln.retry_escalated,
            }
            for ln in out.lines
        ],
        "quality": out.quality.model_dump(mode="json"),
        "escalations_performed": out.escalations_performed,
        "unreadable_regions": [r.model_dump(mode="json") for r in out.unreadable_regions],
        "warnings": list(out.warnings),
    }


def _deserialize_ocr_output(raw: dict[str, Any]) -> AdaptiveOcrOutput:
    from axiom.documents.coordinates import BoundingBox, ImageRegionRef
    from axiom.documents.models import OcrQualityIndicators
    from axiom.ingestion.ocr_adapter import AdaptiveOcrLine

    lines = [
        AdaptiveOcrLine(
            text=str(it["text"]),
            confidence=float(it["confidence"]),
            original_bbox=BoundingBox.model_validate(it["original_bbox"]),
            region_ref=None,
            dpi_used=int(it["dpi_used"]),
            rotation_ccw_deg=int(it["rotation_ccw_deg"]),
            retry_escalated=bool(it["retry_escalated"]),
        )
        for it in raw.get("lines", [])
    ]
    return AdaptiveOcrOutput(
        lines=lines,
        quality=OcrQualityIndicators.model_validate(raw["quality"]),
        escalations_performed=int(raw.get("escalations_performed", 0)),
        unreadable_regions=[
            ImageRegionRef.model_validate(r) for r in raw.get("unreadable_regions", [])
        ],
        warnings=list(raw.get("warnings", [])),
    )
