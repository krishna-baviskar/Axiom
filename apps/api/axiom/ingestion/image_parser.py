"""Engineering image and scanned drawing parser preserving spatial nodes and conservative relations."""

from __future__ import annotations

import math
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import cv2

from axiom.documents.coordinates import BoundingBox, ImageRegionRef, TextSpanOffset
from axiom.documents.fragments import (
    CanonicalFragment,
    FragmentDisposition,
    FragmentType,
    NeighborReferences,
)
from axiom.documents.models import (
    DrawingSpatialNode,
    DrawingSpatialRelation,
    IngestionWarning,
    OcrQualityIndicators,
)
from axiom.ingestion.ocr_adapter import AdaptiveOcrLine, AdaptiveOcrRunner
from axiom.security.prompt_guard import scan_untrusted_text_flags

PARSER_VERSION = "axiom-image-v1"

_TAG_RE = re.compile(r"\b([A-Z]{1,4}-\d{1,5}[A-Z]?(?:/[A-Z0-9]{1,4}){0,4})\b")
_VAL_UNIT_RE = re.compile(
    r"([-+]?\d+(?:[.,]\d+)?)\s*(mm|cm|m|in|inch|bar|barg|psi|kpa|mpa|m3/h|gpm|usgpm|kw|hp|rpm|hz|v|c|f|kg)\b",
    re.I,
)


@dataclass(slots=True)
class DrawingCoverageRecord:
    width: int
    height: int
    detected_regions: int
    ocr_used: bool
    spatial_node_count: int
    spatial_relation_count: int
    unreadable_region_count: int


@dataclass(slots=True)
class ParsedImageOutput:
    width: int
    height: int
    fragments: list[CanonicalFragment]
    drawing_coverage: DrawingCoverageRecord
    warnings: list[IngestionWarning]
    sample_text: str


def _detect_drawing_zones(width: int, height: int) -> list[ImageRegionRef]:
    """Identify standard title block and main schematic zones cleanly without hardcoding drawing text."""
    title_block = ImageRegionRef(
        region_id="zone-title-block",
        page_number=1,
        region_kind="title_block",
        bbox=BoundingBox(
            x0=round(width * 0.55, 1),
            y0=round(height * 0.72, 1),
            x1=float(width),
            y1=float(height),
            unit="px",
            page_width=float(width),
            page_height=float(height),
        ),
        dpi=300,
    )
    main_canvas = ImageRegionRef(
        region_id="zone-diagram-field",
        page_number=1,
        region_kind="diagram_zone",
        bbox=BoundingBox(
            x0=0.0,
            y0=0.0,
            x1=float(width),
            y1=float(height),
            unit="px",
            page_width=float(width),
            page_height=float(height),
        ),
        dpi=300,
    )
    return [main_canvas, title_block]


def _bbox_center(bbox: BoundingBox) -> tuple[float, float]:
    return ((bbox.x0 + bbox.x1) * 0.5, (bbox.y0 + bbox.y1) * 0.5)


def _edge_distance(a: BoundingBox, b: BoundingBox) -> float:
    dx = max(0.0, max(a.x0 - b.x1, b.x0 - a.x1))
    dy = max(0.0, max(a.y0 - b.y1, b.y0 - a.y1))
    return math.hypot(dx, dy)


def _build_spatial_nodes_and_relations(
    lines: list[AdaptiveOcrLine],
    *,
    width: int,
    height: int,
) -> tuple[list[DrawingSpatialNode], list[DrawingSpatialRelation], list[str]]:
    nodes: list[DrawingSpatialNode] = []
    relations: list[DrawingSpatialRelation] = []
    ambiguity_notes: list[str] = []

    title_x0, title_y0 = width * 0.55, height * 0.72
    for idx, ln in enumerate(lines):
        tag_match = _TAG_RE.search(ln.text)
        val_match = _VAL_UNIT_RE.search(ln.text)
        in_title_block = ln.original_bbox.x0 >= title_x0 and ln.original_bbox.y0 >= title_y0

        if in_title_block:
            kind = "title_field"
        elif tag_match:
            kind = "equipment_tag"
        elif val_match:
            kind = "dimension"
        else:
            kind = "callout"

        nodes.append(
            DrawingSpatialNode(
                node_id=f"dn-{idx}",
                label_text=ln.text,
                extracted_value=val_match.group(1) if val_match else (tag_match.group(1) if tag_match else None),
                unit=val_match.group(2) if val_match else None,
                node_kind=kind,  # type: ignore[arg-type]
                bbox=ln.original_bbox,
                confidence=ln.confidence,
            )
        )

    # Conservative spatial association: associate a value/callout to an equipment tag ONLY when
    # clearly closest (< 14% of diagonal) and unambiguously closer than second-nearest tag (ratio < 0.6)
    diag = math.hypot(width, height)
    close_threshold = max(40.0, diag * 0.14)
    tag_nodes = [n for n in nodes if n.node_kind == "equipment_tag"]
    value_nodes = [n for n in nodes if n.node_kind in {"dimension", "callout"}]

    for vnode in value_nodes:
        if not tag_nodes:
            break
        dists = sorted(
            ((_edge_distance(vnode.bbox, tnode.bbox), tnode) for tnode in tag_nodes),
            key=lambda item: item[0],
        )
        nearest_dist, nearest_tag = dists[0]
        if nearest_dist > close_threshold:
            continue
        if len(dists) >= 2:
            second_dist, second_tag = dists[1]
            if second_dist > 0 and nearest_dist / second_dist > 0.65:
                ambiguity_notes.append(
                    f"Ambiguous proximity between '{vnode.label_text}' and tags "
                    f"'{nearest_tag.extracted_value or nearest_tag.label_text}' / "
                    f"'{second_tag.extracted_value or second_tag.label_text}'; association withheld."
                )
                continue
        relations.append(
            DrawingSpatialRelation(
                source_node_id=vnode.node_id,
                target_node_id=nearest_tag.node_id,
                relation_kind="callout_for",
                distance_px=round(nearest_dist, 2),
            )
        )

    return nodes, relations, ambiguity_notes


def parse_image_document(
    *,
    image_path: Path,
    document_id: str,
    tender_pack_id: str,
    workspace_id: str,
    ocr_enabled: bool = True,
    ocr_runner: AdaptiveOcrRunner | None = None,
    dpi_base: int = 150,
    dpi_forensic: int = 300,
) -> ParsedImageOutput:
    """Parse PNG/JPG engineering drawings preserving dimensions, regions, and spatial annotations."""
    warnings: list[IngestionWarning] = []
    img_bgr = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
    if img_bgr is None:
        raise ValueError(f"OpenCV failed to decode image '{image_path.name}'.")

    try:
        height, width = img_bgr.shape[:2]
        zones = _detect_drawing_zones(width, height)

        if not ocr_enabled:
            warnings.append(
                IngestionWarning(
                    code="ocr_disabled_for_drawing",
                    severity="warning",
                    message="OCR disabled; image dimensions preserved without text extraction.",
                    page_number=1,
                )
            )
            return ParsedImageOutput(
                width=width,
                height=height,
                fragments=[],
                drawing_coverage=DrawingCoverageRecord(
                    width=width,
                    height=height,
                    detected_regions=len(zones),
                    ocr_used=False,
                    spatial_node_count=0,
                    spatial_relation_count=0,
                    unreadable_region_count=0,
                ),
                warnings=warnings,
                sample_text="",
            )

        runner = ocr_runner or AdaptiveOcrRunner(dpi_base=dpi_base, dpi_forensic=dpi_forensic)
        ocr_out = runner.process_image(
            img_bgr,
            page_number=1,
            is_drawing=True,
            enable_escalation=True,
            dpi_current=dpi_forensic,
        )
    finally:
        del img_bgr

    for msg in ocr_out.warnings:
        warnings.append(
            IngestionWarning(code="ocr_degraded", severity="warning", message=msg, page_number=1)
        )
    if ocr_out.unreadable_regions:
        warnings.append(
            IngestionWarning(
                code="unreadable_drawing_regions",
                severity="warning",
                message=f"Drawing contains {len(ocr_out.unreadable_regions)} low-confidence/unreadable region(s).",
                page_number=1,
            )
        )

    nodes, relations, ambiguity_notes = _build_spatial_nodes_and_relations(
        ocr_out.lines, width=width, height=height
    )
    for note in ambiguity_notes:
        warnings.append(
            IngestionWarning(
                code="ambiguous_drawing_proximity",
                severity="info",
                message=note,
                page_number=1,
            )
        )

    fragments: list[CanonicalFragment] = []
    running_offset = 0
    title_x0, title_y0 = width * 0.55, height * 0.72

    for idx, (ln, node) in enumerate(zip(ocr_out.lines, nodes, strict=False)):
        in_title = ln.original_bbox.x0 >= title_x0 and ln.original_bbox.y0 >= title_y0
        frag_type = FragmentType.TITLE_BLOCK if in_title else FragmentType.CALLOUT
        node_rels = [r for r in relations if r.source_node_id == node.node_id or r.target_node_id == node.node_id]

        frag = CanonicalFragment(
            fragment_id=str(uuid.uuid4()),
            document_id=document_id,
            tender_pack_id=tender_pack_id,
            workspace_id=workspace_id,
            page_number=1,
            bbox=ln.original_bbox,
            text_offsets=TextSpanOffset(
                char_start=running_offset, char_end=running_offset + len(ln.text)
            ),
            original_text=ln.text,
            normalized_text=" ".join(ln.text.lower().split()),
            reading_order=idx,
            heading_hierarchy=["Title Block" if in_title else "Drawing Field"],
            ocr_quality=OcrQualityIndicators(
                ocr_used=ocr_out.quality.ocr_used,
                engine_name=ocr_out.quality.engine_name,
                dpi=ln.dpi_used,
                mean_confidence=ln.confidence,
                min_confidence=ln.confidence,
                is_low_confidence=ln.confidence < 0.72,
                is_unreadable_suspect=ln.confidence < 0.45,
                skew_angle_deg=ocr_out.quality.skew_angle_deg,
                preprocessing_steps=ocr_out.quality.preprocessing_steps,
            ),
            parser_version=PARSER_VERSION,
            disposition_status=FragmentDisposition.UNRESOLVED,
            fragment_type=frag_type,
            drawing_spatial_nodes=[node],
            drawing_spatial_relations=node_rels,
            security_flags=scan_untrusted_text_flags(ln.text),
        )
        running_offset += len(ln.text) + 1
        fragments.append(frag)

    for i, frag in enumerate(fragments):
        prev_id = fragments[i - 1].fragment_id if i > 0 else None
        next_id = fragments[i + 1].fragment_id if i + 1 < len(fragments) else None
        object.__setattr__(
            frag,
            "neighbor_refs",
            NeighborReferences(prev_fragment_id=prev_id, next_fragment_id=next_id),
        )

    sample_text = " ".join(ln.text for ln in ocr_out.lines)[:3000]
    return ParsedImageOutput(
        width=width,
        height=height,
        fragments=fragments,
        drawing_coverage=DrawingCoverageRecord(
            width=width,
            height=height,
            detected_regions=len(zones),
            ocr_used=ocr_out.quality.ocr_used,
            spatial_node_count=len(nodes),
            spatial_relation_count=len(relations),
            unreadable_region_count=len(ocr_out.unreadable_regions),
        ),
        warnings=warnings,
        sample_text=sample_text,
    )
