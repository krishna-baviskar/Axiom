"""Reproducible seed-driven generator creating multi-modal tender files + exact ground truth."""

from __future__ import annotations

import hashlib
import io
import random
import re
import time
import uuid
from pathlib import Path
from typing import Any

import openpyxl
import pymupdf
from PIL import Image, ImageDraw
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from axiom.core.config import Settings
from axiom.documents.document_index import DocumentIndex
from axiom.documents.models import (
    CanonicalDocument,
    DocumentProcessingStatus,
    DocumentRevisionMetadata,
    DocumentRole,
)
from axiom.entities.reference_resolver import resolve_cross_references
from axiom.hypercore.execution_profiles import get_execution_profile
from axiom.ingestion.cache import IngestionCache
from axiom.ingestion.document_classifier import classify_document_role
from axiom.ingestion.image_parser import PARSER_VERSION as IMAGE_PARSER_VERSION
from axiom.ingestion.image_parser import parse_image_document
from axiom.ingestion.ocr_adapter import AdaptiveOcrRunner
from axiom.ingestion.pipeline import _build_ocr_runner
from axiom.ingestion.pdf_parser import PARSER_VERSION as PDF_PARSER_VERSION
from axiom.ingestion.pdf_parser import parse_pdf_document
from axiom.ingestion.spreadsheet_parser import PARSER_VERSION as XLSX_PARSER_VERSION
from axiom.ingestion.spreadsheet_parser import parse_spreadsheet_document
from benchmarks.reference_outputs.ground_truth import (
    ExpectedCommercialGT,
    ExpectedPumpGT,
    ExpectedRequirementGT,
    GeneratedFileSpec,
    GeneratedTenderArtifact,
    GroundTruthBundle,
)

TERMINOLOGY_VARIANTS: list[dict[str, str]] = [
    {
        "flow_label": "Rated Flow",
        "head_label": "Differential Head",
        "power_label": "Motor Power",
        "efficiency_label": "Pump Efficiency",
        "npsh_label": "NPSH Available",
    },
    {
        "flow_label": "Flow Rate",
        "head_label": "Total Dynamic Head",
        "power_label": "Driver Power",
        "efficiency_label": "Hydraulic Efficiency",
        "npsh_label": "NPSHa",
    },
]

_SERVICES = (
    ("Boiler Feed Water", "Centrifugal Multistage Pump"),
    ("Brine Circulation", "End-Suction Process Pump"),
    ("Cooling Tower Makeup", "Horizontal Split-Case Pump"),
    ("Condensate Extraction", "Vertical Turbine Pump"),
)


def _write_pdf_pages(path: Path, pages: list[list[str]]) -> None:
    """Render clean multi-page text PDF using ReportLab for reliable native PyMuPDF text extraction."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    width, height = A4
    for page_lines in pages:
        y = height - 48
        c.setFont("Helvetica", 10)
        for block in page_lines:
            words = block.split(" ")
            line = ""
            for w in words:
                candidate = f"{line} {w}".strip()
                if len(candidate) > 88:
                    c.drawString(42, y, line)
                    y -= 15
                    line = w
                    if y < 56:
                        c.showPage()
                        c.setFont("Helvetica", 10)
                        y = height - 48
                else:
                    line = candidate
            if line:
                c.drawString(42, y, line)
                y -= 18
        c.showPage()
    c.save()
    path.write_bytes(buf.getvalue())


def _render_schematic_image(
    path: Path,
    *,
    tag: str,
    flow_str: str,
    head_str: str,
    power_str: str,
    title: str,
    noisy: bool = False,
    seed: int = 0,
    rotate_deg: int = 0,
) -> None:
    """Create engineering-style raster schematic / scanned sheet PNG via Pillow."""
    img = Image.new("RGB", (1100, 720), color=(248, 250, 252))
    draw = ImageDraw.Draw(img)

    # Outer engineering border & title block
    draw.rectangle([(18, 18), (1082, 702)], outline=(30, 41, 59), width=3)
    draw.rectangle([(620, 540), (1076, 696)], outline=(30, 41, 59), width=2)
    draw.text((636, 556), f"TITLE BLOCK: {title[:36]}", fill=(15, 23, 42))
    draw.text((636, 588), f"PUMP TAG: {tag}", fill=(13, 148, 136))
    draw.text((636, 616), f"Q = {flow_str} | H = {head_str}", fill=(15, 23, 42))
    draw.text((636, 644), "UNIT SYSTEM: METRIC / SI (DWG NO: PID-101)", fill=(71, 85, 105))

    # Piping lines and pump circle
    draw.line([(120, 320), (340, 320)], fill=(15, 23, 42), width=4)
    draw.ellipse([(340, 250), (480, 390)], outline=(13, 148, 136), width=4)
    draw.line([(410, 250), (650, 250)], fill=(15, 23, 42), width=4)
    draw.text((370, 310), tag, fill=(15, 23, 42))

    # Leader callouts
    draw.line([(450, 270), (540, 170)], fill=(71, 85, 105), width=2)
    draw.text((548, 148), f"NEW SUPPLY UNIT {tag}", fill=(15, 23, 42))
    draw.text((548, 174), f"Rated Flow: {flow_str}", fill=(15, 23, 42))
    draw.text((548, 200), f"Differential Head: {head_str}", fill=(15, 23, 42))
    draw.text((548, 226), f"Motor Power: {power_str}", fill=(15, 23, 42))

    if noisy:
        rng = random.Random(seed)
        px = img.load()
        assert px is not None
        for _ in range(9500):
            rx = rng.randint(0, 1099)
            ry = rng.randint(0, 719)
            px[rx, ry] = (140, 145, 152) if rng.random() > 0.4 else (210, 214, 220)

    if rotate_deg:
        img = img.rotate(rotate_deg, expand=True)

    img.save(path, format="PNG")


def _write_scanned_pdf(pdf_path: Path, png_path: Path) -> None:
    """Wrap raster image into a PDF page containing no native text stream (forces OCR path)."""
    doc = pymupdf.open()
    page = doc.new_page(width=842, height=595)
    page.insert_image(pymupdf.Rect(24, 24, 818, 571), filename=str(png_path))
    pdf_path.write_bytes(doc.tobytes())
    doc.close()


def generate_synthetic_tender_pack(
    output_dir: Path,
    *,
    seed: int = 42,
    use_imperial: bool = False,
) -> GeneratedTenderArtifact:
    """Generate a complete multi-modal synthetic industrial tender pack with known ground truth."""
    rng = random.Random(seed)
    terms = TERMINOLOGY_VARIANTS[seed % len(TERMINOLOGY_VARIANTS)]
    svc_name, pump_family = _SERVICES[seed % len(_SERVICES)]
    qty_new = rng.choice([2, 3])
    tag_num = 100 + (seed % 70) + 1
    primary_tag = f"P-{tag_num}A/B" if qty_new == 2 else f"P-{tag_num}A/B/C"
    existing_tag = f"P-9{seed % 9 + 1}9"

    base_flow_m3h = float(rng.choice([80, 100, 120, 150, 180]))
    initial_head_m = float(rng.choice([45, 55, 60]))
    revised_head_m = initial_head_m + float(rng.choice([15, 20, 22]))
    motor_kw = round((base_flow_m3h * revised_head_m * 1000 * 9.80665) / (3600 * 1000 * 0.72), 1)
    # Bump motor rating to realistic standard IEC frame cleanly above shaft requirement
    for frame in (22.0, 30.0, 37.0, 45.0, 55.0, 75.0, 90.0, 110.0, 132.0):
        if frame >= motor_kw * 1.15:
            motor_kw = frame
            break

    npsha_m = round(rng.choice([4.5, 5.2, 6.0]), 1)
    sg = round(rng.choice([1.0, 1.03, 1.08]), 2)
    fluid_temp_c = float(rng.choice([35, 45, 65]))

    flow_disp = f"{round(base_flow_m3h * 4.4028675, 1)} US gpm" if use_imperial else f"{int(base_flow_m3h)} m3/h"
    flow_unit_disp = "US gpm" if use_imperial else "m3/h"
    init_head_disp = f"{round(initial_head_m * 3.28084, 1)} ft" if use_imperial else f"{int(initial_head_m)} m"
    rev_head_disp = f"{round(revised_head_m * 3.28084, 1)} ft" if use_imperial else f"{int(revised_head_m)} m"
    head_unit_disp = "ft" if use_imperial else "m"

    pack_dir = output_dir / f"synth_tender_seed_{seed}"
    pack_dir.mkdir(parents=True, exist_ok=True)
    tender_id = f"synth-pack-{seed}"
    title = f"Synthetic Industrial {svc_name} Package (Seed {seed})"

    # 1. Main Tender Invitation PDF (2 pages)
    p1_path = pack_dir / "01_main_tender_invitation.pdf"
    duty_text = "1 duty + 1 standby" if qty_new == 2 else "2 duty + 1 standby"
    _write_pdf_pages(
        p1_path,
        pages=[
            [
                f"SECTION 1.0 INVITATION & SCOPE SUMMARY - {title}",
                (
                    f"1.1 Scope of Supply: Contractor shall supply {qty_new} new {pump_family.lower()} units "
                    f"(Tag {primary_tag}, {duty_text}) for continuous {svc_name} duty per API 610."
                ),
                (
                    f"1.2 Existing Assets: Existing drain pump {existing_tag} (rated 25 m3/h at 14 m) "
                    "currently installed in Unit 2 shall remain untouched in service."
                ),
                (
                    f"1.3 Installation Work Note: Contractor shall also perform alignment and installation "
                    f"of the {qty_new} pumps supplied under Item 1 above."
                ),
            ],
            [
                "SECTION 9.0 COMMERCIAL ELIGIBILITY & OBLIGATIONS",
                (
                    "9.1 Past Experience Gate: Bidder shall have completed three projects of USD 500,000 each "
                    "OR two projects of USD 850,000 each during the last 5 years. Failure shall be summarily rejected."
                ),
                (
                    "9.2 Bid Security & Performance Bond: Earnest Money Deposit (EMD) of 2% and "
                    "Performance Bank Guarantee (PBG) of 10% contract value shall be submitted within 14 days of LOA."
                ),
                (
                    "9.3 Warranty & Liquidated Damages: Minimum warranty period 24 months from commissioning "
                    "except consumable elastomer gaskets; Liquidated damages 0.5% per week capped at 10%."
                ),
            ],
        ],
    )

    # 2. Technical Pump Datasheet PDF
    p2_path = pack_dir / "02_pump_technical_datasheet.pdf"
    _write_pdf_pages(
        p2_path,
        pages=[
            [
                f"TECHNICAL DATASHEET - EQUIPMENT TAG {primary_tag}",
                f"Equipment Tag: {primary_tag} | Service: {svc_name} | Quantity: {qty_new} new units ({duty_text}).",
                f"{terms['flow_label']}: {flow_disp}.",
                f"{terms['head_label']}: {init_head_disp}.",
                f"{terms['power_label']}: {motor_kw} kW | {terms['efficiency_label']}: 78% | Voltage: 400 V / 50 Hz.",
                "Metallurgy & Design: Casing material shall be SS 316L except shaft sleeve Duplex 2205. Design standard API 610.",
            ]
        ],
    )

    # 3. BOQ Excel Workbook
    p3_path = pack_dir / "03_boq_schedule.xlsx"
    wb_boq = openpyxl.Workbook()
    ws_boq = wb_boq.active
    ws_boq.title = "Pump Schedule"
    ws_boq.append(["Item", "Tag", "Service / Scope", terms["flow_label"], terms["head_label"], terms["power_label"], "Qty", "Status"])
    ws_boq.append(["1", primary_tag, f"Supply {pump_family} ({duty_text})", flow_disp, init_head_disp, f"{motor_kw} kW", str(qty_new), "New Supply"])
    ws_boq.append(["2", primary_tag, f"Installation and commissioning of {qty_new} pumps from Item 1", "-", "-", "-", str(qty_new), "Installation Service"])
    ws_boq.append(["3", existing_tag, f"Existing drain pump {existing_tag} remains untouched", "25 m3/h", "14 m", "3 kW", "1", "Existing"])
    wb_boq.save(p3_path)

    # 4. Site-Condition Annexure PDF
    p4_path = pack_dir / "04_site_conditions_annexure.pdf"
    _write_pdf_pages(
        p4_path,
        pages=[
            [
                "ANNEXURE A - SITE ENVIRONMENTAL & SUCTION CONDITIONS",
                f"A.1 Ambient site elevation 180 m above sea level; ambient temperature max 46 degC (informational site record).",
                f"A.2 Suction Hydraulic Condition for Tag {primary_tag}: {terms['npsh_label']} = {npsha_m} m minimum.",
            ]
        ],
    )

    # 5. Fluid-Property Spreadsheet (.xlsx)
    p5_path = pack_dir / "05_fluid_properties.xlsx"
    wb_fl = openpyxl.Workbook()
    ws_fl = wb_fl.active
    ws_fl.title = "Fluid Properties"
    ws_fl.append(["Fluid Service", "Pumped Medium", "Specific Gravity", "Pumping Temperature", "Viscosity"])
    ws_fl.append([svc_name, svc_name, f"{sg}", f"{int(fluid_temp_c)} degC", "1.1 cP"])
    wb_fl.save(p5_path)

    # 6. Synthetic Scanned Duty Page (.pdf containing raster PNG with mild noise)
    scan_png = pack_dir / "_tmp_scan.png"
    _render_schematic_image(
        scan_png,
        tag=primary_tag,
        flow_str=flow_disp,
        head_str=rev_head_disp,
        power_str=f"{motor_kw} kW",
        title=f"SCANNED SUPPLEMENT - {primary_tag}",
        noisy=True,
        seed=seed,
    )
    p6_path = pack_dir / "06_scanned_duty_sheet.pdf"
    _write_scanned_pdf(p6_path, scan_png)
    scan_png.unlink(missing_ok=True)

    # 7. Engineering-Style Schematic Image (.png)
    p7_path = pack_dir / "07_pid_equipment_sketch.png"
    _render_schematic_image(
        p7_path,
        tag=primary_tag,
        flow_str=flow_disp,
        head_str=rev_head_disp,
        power_str=f"{motor_kw} kW",
        title="P&ID PUMP PACKAGE SKETCH",
        noisy=False,
        seed=seed,
    )

    # 8. Corrigendum / Amendment PDF revising head upward cleanly
    p8_path = pack_dir / "08_addendum_corrigendum_01.pdf"
    _write_pdf_pages(
        p8_path,
        pages=[
            [
                "CORRIGENDUM / ADDENDUM NO. 1 (SUPERSEDES CONFLICTING PRIOR CLAUSES)",
                (
                    f"Amendment Item 1: For Tag {primary_tag}, {terms['head_label']} is revised "
                    f"from {init_head_disp} to {rev_head_disp}. All other clauses remain unchanged."
                ),
            ]
        ],
    )

    files = [
        GeneratedFileSpec(
            file_path=str(p1_path),
            filename=p1_path.name,
            document_role="main_tender",
            detected_type="pdf",
            authority_rank=50,
            version_label="rev0",
            page_count=2,
            description="Main tender scope & commercial eligibility PDF",
        ),
        GeneratedFileSpec(
            file_path=str(p2_path),
            filename=p2_path.name,
            document_role="datasheet",
            detected_type="pdf",
            authority_rank=30,
            version_label="rev0",
            page_count=1,
            description="Technical pump datasheet PDF",
        ),
        GeneratedFileSpec(
            file_path=str(p3_path),
            filename=p3_path.name,
            document_role="boq_schedule",
            detected_type="xlsx",
            authority_rank=40,
            version_label="rev0",
            page_count=1,
            description="BOQ schedule workbook with supply vs installation vs existing rows",
        ),
        GeneratedFileSpec(
            file_path=str(p4_path),
            filename=p4_path.name,
            document_role="annexure",
            detected_type="pdf",
            authority_rank=45,
            version_label="rev0",
            page_count=1,
            description="Site environmental and NPSHa annexure PDF",
        ),
        GeneratedFileSpec(
            file_path=str(p5_path),
            filename=p5_path.name,
            document_role="fluid_properties",
            detected_type="xlsx",
            authority_rank=45,
            version_label="rev0",
            page_count=1,
            description="Fluid properties Excel sheet",
        ),
        GeneratedFileSpec(
            file_path=str(p6_path),
            filename=p6_path.name,
            document_role="scanned_sheet",
            detected_type="pdf",
            authority_rank=60,
            version_label="scan0",
            page_count=1,
            description="Synthetic scanned raster PDF page",
        ),
        GeneratedFileSpec(
            file_path=str(p7_path),
            filename=p7_path.name,
            document_role="drawing_sketch",
            detected_type="png",
            authority_rank=65,
            version_label="dwg0",
            page_count=1,
            description="Engineering P&ID sketch PNG with annotations",
        ),
        GeneratedFileSpec(
            file_path=str(p8_path),
            filename=p8_path.name,
            document_role="corrigendum",
            detected_type="pdf",
            authority_rank=10,
            version_label="addendum_1",
            page_count=1,
            description="Corrigendum No. 1 revising differential head",
        ),
    ]

    gt = GroundTruthBundle(
        tender_id=tender_id,
        seed=seed,
        title=title,
        is_synthetic=True,
        scenario_variant="imperial_mixed" if use_imperial else "si_standard",
        expected_total_new_pump_units=qty_new,
        pumps=[
            ExpectedPumpGT(
                primary_tag=primary_tag,
                aliases=[primary_tag, re.sub(r"[^A-Z0-9]", "", primary_tag.upper())],
                service_name=svc_name,
                pump_family=pump_family,
                lifecycle_class="new_equipment",
                requested_quantity=qty_new,
                flow_value=base_flow_m3h if not use_imperial else round(base_flow_m3h * 4.4028675, 1),
                flow_unit=flow_unit_disp,
                flow_m3h=base_flow_m3h,
                head_value=revised_head_m if not use_imperial else round(revised_head_m * 3.28084, 1),
                head_unit=head_unit_disp,
                head_m=revised_head_m,
                motor_power_kw=motor_kw,
            ),
            ExpectedPumpGT(
                primary_tag=existing_tag,
                aliases=[existing_tag],
                service_name="Existing Drain Sump",
                pump_family="Sump Pump",
                lifecycle_class="existing_equipment",
                requested_quantity=0,
            ),
        ],
        requirements=[
            ExpectedRequirementGT(
                parameter_key="rated_flow",
                parameter_label=terms["flow_label"],
                pump_tag=primary_tag,
                expected_value=flow_disp,
                expected_unit=flow_unit_disp,
                canonical_value=base_flow_m3h,
                canonical_unit="m^3/h",
                source_clue="02_pump_technical_datasheet",
            ),
            ExpectedRequirementGT(
                parameter_key="differential_head",
                parameter_label=terms["head_label"],
                pump_tag=primary_tag,
                expected_value=rev_head_disp,
                expected_unit=head_unit_disp,
                canonical_value=revised_head_m,
                canonical_unit="m",
                source_clue="08_addendum_corrigendum_01",
                from_amendment=True,
            ),
            ExpectedRequirementGT(
                parameter_key="motor_power",
                parameter_label=terms["power_label"],
                pump_tag=primary_tag,
                expected_value=f"{motor_kw} kW",
                expected_unit="kW",
                canonical_value=motor_kw,
                canonical_unit="kW",
                source_clue="02_pump_technical_datasheet",
            ),
            ExpectedRequirementGT(
                parameter_key="efficiency",
                parameter_label=terms["efficiency_label"],
                pump_tag=primary_tag,
                expected_value="78 %",
                expected_unit="%",
                canonical_value=78.0,
                canonical_unit="%",
                source_clue="02_pump_technical_datasheet",
            ),
            ExpectedRequirementGT(
                parameter_key="npsha",
                parameter_label=terms["npsh_label"],
                pump_tag=primary_tag,
                expected_value=f"{npsha_m} m",
                expected_unit="m",
                canonical_value=npsha_m,
                canonical_unit="m",
                source_clue="04_site_conditions_annexure",
            ),
            ExpectedRequirementGT(
                parameter_key="casing_material",
                parameter_label="Casing Material",
                pump_tag=primary_tag,
                expected_value="SS 316L",
                expected_exceptions=["except shaft sleeve Duplex 2205"],
                source_clue="02_pump_technical_datasheet",
            ),
        ],
        commercial_conditions=[
            ExpectedCommercialGT(
                category="past_experience",
                title="Past Experience Qualification Gate",
                criticality="dealbreaker",
                is_nested_or=True,
                expected_branches=["three projects", "two projects"],
                source_clue="9.1",
            ),
            ExpectedCommercialGT(
                category="performance_guarantee",
                title="Performance Bank Guarantee (10%)",
                criticality="high",
                source_clue="9.2",
            ),
            ExpectedCommercialGT(
                category="warranty_defect_liability",
                title="24-Month Warranty With Consumable Exception",
                criticality="high",
                has_exception=True,
                source_clue="9.3",
            ),
            ExpectedCommercialGT(
                category="liquidated_damages",
                title="Liquidated Damages Cap (10%)",
                criticality="high",
                source_clue="9.3",
            ),
        ],
        expected_amendments=[
            {
                "parameter_key": "differential_head",
                "pump_tag": primary_tag,
                "previous_value": init_head_disp,
                "new_value": rev_head_disp,
            }
        ],
    )

    return GeneratedTenderArtifact(pack_dir=str(pack_dir), files=files, ground_truth=gt)


def ingest_generated_pack_to_doc_index(
    artifact: GeneratedTenderArtifact,
    *,
    cache_dir: Path,
    workspace_id: str | None = None,
    doc_id_namespace: str | None = None,
    profile_name: str = "balanced",
    ocr_enabled: bool = True,
) -> tuple[DocumentIndex, dict[str, Any]]:
    """Run AXIOM's real multi-modal parsers over generated files on disk without database mocks."""
    t0 = time.perf_counter()
    ws_id = workspace_id or f"bench-ws-{artifact.ground_truth.tender_id}"
    tender_id = artifact.ground_truth.tender_id
    id_ns = doc_id_namespace or tender_id
    cache = IngestionCache(cache_dir)
    prof_cfg = get_execution_profile(profile_name)
    settings = Settings(
        _env_file=None,
        cache_location=cache_dir,
        storage_location=Path(artifact.pack_dir),
        export_location=cache_dir / "exports",
        ocr_enabled=ocr_enabled,
        ai_provider="rules_only",
    )
    runner = _build_ocr_runner(settings, profile_name, None)

    dindex = DocumentIndex()
    doc_hashes: dict[str, str] = {}
    cache_hits = 0
    cache_misses = 0
    ocr_pages = 0
    warnings_count = 0

    for _idx_pos, fspec in enumerate(artifact.files):
        fpath = Path(fspec.file_path)
        raw_bytes = fpath.read_bytes()
        sha256 = hashlib.sha256(raw_bytes).hexdigest()
        doc_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"benchdoc:{id_ns}:{fspec.filename}:{sha256}"))

        if fspec.detected_type == "pdf":
            pver = PDF_PARSER_VERSION
        elif fspec.detected_type == "xlsx":
            pver = XLSX_PARSER_VERSION
        else:
            pver = IMAGE_PARSER_VERSION

        ckey = cache.compute_cache_key(
            file_sha256=sha256,
            parser_version=pver,
            config_params={
                "profile": profile_name,
                "ocr_enabled": ocr_enabled,
                "dpi_base": prof_cfg.ocr_dpi_base,
            },
            workspace_id=ws_id,
        )
        cached = cache.get(
            ckey,
            target_document_id=doc_id,
            target_tender_pack_id=tender_id,
            target_workspace_id=ws_id,
        )
        if cached is not None:
            cache_hits += 1
            frags = cached["fragments"]
            tables = cached["tables"]
            role_enum = DocumentRole(cached["detected_role"])
            auth_rank = int(cached["authority_rank"])
            warns = cached["warnings"]
            page_cnt = int(cached["page_or_sheet_count"])
            sheets = list(cached["sheet_names"])
        else:
            cache_misses += 1
            frags = []
            tables = []
            warns = []
            page_cnt = fspec.page_count
            sheets = []
            sample_text = ""

            if fspec.detected_type == "pdf":
                parsed_pdf = parse_pdf_document(
                    pdf_path=fpath,
                    document_id=doc_id,
                    tender_pack_id=tender_id,
                    workspace_id=ws_id,
                    max_pages=settings.max_pdf_pages,
                    ocr_enabled=ocr_enabled,
                    ocr_runner=runner,
                    dpi_base=prof_cfg.ocr_dpi_base,
                    dpi_forensic=prof_cfg.ocr_dpi_escalated,
                    enable_escalation=prof_cfg.ocr_retry_low_confidence_regions,
                    timeout_seconds=float(settings.processing_timeout_seconds),
                )
                frags = parsed_pdf.fragments
                tables = parsed_pdf.tables
                warns = parsed_pdf.warnings
                page_cnt = parsed_pdf.page_count
                sample_text = parsed_pdf.sample_text
                ocr_pages += sum(1 for c in parsed_pdf.page_coverage if getattr(c, "ocr_used", False))
            elif fspec.detected_type == "xlsx":
                parsed_xlsx = parse_spreadsheet_document(
                    xlsx_path=fpath,
                    document_id=doc_id,
                    tender_pack_id=tender_id,
                    workspace_id=ws_id,
                    max_cells_per_sheet=settings.max_xlsx_cells_per_sheet,
                )
                frags = parsed_xlsx.fragments
                tables = parsed_xlsx.tables
                warns = parsed_xlsx.warnings
                page_cnt = parsed_xlsx.sheet_count
                sheets = parsed_xlsx.sheet_names
                sample_text = parsed_xlsx.sample_text
            else:
                parsed_img = parse_image_document(
                    image_path=fpath,
                    document_id=doc_id,
                    tender_pack_id=tender_id,
                    workspace_id=ws_id,
                    ocr_enabled=ocr_enabled,
                    ocr_runner=runner,
                    dpi_base=prof_cfg.ocr_dpi_base,
                    dpi_forensic=prof_cfg.ocr_dpi_escalated,
                )
                frags = parsed_img.fragments
                warns = parsed_img.warnings
                page_cnt = 1
                sample_text = parsed_img.sample_text
                if parsed_img.drawing_coverage.ocr_used:
                    ocr_pages += 1

            role_enum, auth_rank = classify_document_role(
                filename=fspec.filename,
                detected_type=fspec.detected_type,
                sample_text=sample_text,
                user_hint=fspec.document_role,
            )
            # Keep deterministic corrigendum hierarchy for synthetic amendments even if renamed
            if "CORRIGENDUM" in sample_text.upper() or "ADDENDUM" in sample_text.upper():
                role_enum = DocumentRole.CORRIGENDUM
                auth_rank = min(auth_rank, 10)

            cache.put(
                ckey,
                page_or_sheet_count=page_cnt,
                sheet_names=sheets,
                fragments=frags,
                tables=tables,
                coverage=[],
                warnings=warns,
                sample_text=sample_text,
                detected_role=role_enum.value,
                authority_rank=auth_rank,
                workspace_id=ws_id,
                status="ok",
            )

        warnings_count += len(warns)
        cdoc = CanonicalDocument(
            document_id=doc_id,
            workspace_id=ws_id,
            tender_pack_id=tender_id,
            original_filename=fspec.filename,
            sanitized_filename=fspec.filename,
            content_hash=sha256,
            mime_type="application/pdf" if fspec.detected_type == "pdf" else "application/octet-stream",
            detected_type=fspec.detected_type,
            byte_size=len(raw_bytes),
            document_role=role_enum,
            revision_metadata=DocumentRevisionMetadata(
                version_label=fspec.version_label,
                authority_rank=auth_rank,
            ),
            processing_status=(
                DocumentProcessingStatus.DEGRADED if warns else DocumentProcessingStatus.CANONICALIZED
            ),
            page_or_sheet_count=page_cnt,
            sheet_names=sheets,
            ingestion_warnings=warns,
            parser_version=pver,
        )
        dindex.add_document(cdoc)
        for frag in frags:
            dindex.add_fragment(frag)
        doc_hashes[doc_id] = sha256

    ref_index = resolve_cross_references(dindex)
    duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    telemetry = {
        "ingestion_latency_ms": duration_ms,
        "cache_hits": cache_hits,
        "cache_misses": cache_misses,
        "ocr_pages": ocr_pages,
        "warnings_count": warnings_count,
        "document_hashes": doc_hashes,
        "total_fragments": sum(len(dindex.fragments_for_document(d.document_id)) for d in dindex.list_documents()),
        "cross_refs_resolved": len(ref_index._entries),
    }
    return dindex, telemetry
