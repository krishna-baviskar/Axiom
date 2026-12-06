"""Workspace-authorized market intelligence projection across real non-synthetic tenders."""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime, timezone
from statistics import median
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from axiom.engineering.unit_registry import ENGINEERING_UNIT_MAP, get_engineering_unit_registry
from axiom.exports.export_models import (
    MarketDemandBucket,
    MarketIntelligenceReport,
    MarketNumericRange,
    MarketTermFrequency,
)
from axiom.persistence.models import (
    BenchmarkRun,
    PumpEntity,
    Requirement,
    TenderPack,
    Workspace,
)

_STANDARD_CODE_RE = re.compile(
    r"\b(?:API|ISO|ASME|IEC|EN|ASTM|NACE|ATEX|UL|DIN|NFPA|AWWA)\s*[-/]?\s*\d+(?:\.\d+)?\b",
    re.IGNORECASE,
)

_MATERIAL_TERMS: tuple[tuple[str, str], ...] = (
    ("super duplex", "Super Duplex Stainless Steel"),
    ("duplex", "Duplex Stainless Steel"),
    ("ss 316l", "SS 316L"),
    ("316l", "SS 316L"),
    ("ss 316", "SS 316"),
    ("ss316", "SS 316"),
    ("cf8m", "CF8M (SS 316)"),
    ("ss 304", "SS 304"),
    ("ss304", "SS 304"),
    ("cf8", "CF8 (SS 304)"),
    ("carbon steel", "Carbon Steel"),
    ("wcb", "ASTM A216 WCB"),
    ("cast iron", "Cast Iron"),
    ("ductile iron", "Ductile Iron"),
    ("bronze", "Bronze"),
    ("hastelloy", "Hastelloy"),
    ("titanium", "Titanium"),
    ("ptfe", "PTFE"),
    ("viton", "Viton / FKM"),
)

_COMM_CATEGORY_LABELS = {
    "emd": "EMD / Bid Security",
    "performance_guarantee": "Performance Guarantee / PBG",
    "turnover": "Turnover Requirement",
    "past_experience": "Past Experience Qualification",
    "warranty": "Warranty & Defects Liability",
    "liquidated_damages": "Liquidated Damages / LD",
    "delivery": "Delivery & Lead Time",
    "payment_terms": "Payment Terms",
    "validity": "Bid Validity Window",
}


def _is_observed_measurement(req: Requirement) -> bool:
    lg = req.logic_group_json or {}
    key = (req.parameter_key or "").lower()
    return bool(
        req.modality == "informational"
        or lg.get("is_environmental_observation")
        or lg.get("observation_only")
        or "ambient" in key
        or "observed" in key
        or "measured_field" in key
    )


def _convert_to_canonical_float(val: float | None, unit: str | None, target_unit: str) -> float | None:
    if val is None or not unit:
        return None
    ureg = get_engineering_unit_registry()
    compact = re.sub(r"\s+", "", unit.strip().lower()).replace("³", "3")
    mapped = ENGINEERING_UNIT_MAP.get(compact)
    unit_expr = mapped[0] if mapped is not None else unit.strip().replace("³", "^3").replace("^", "**")
    target_mapped = ENGINEERING_UNIT_MAP.get(re.sub(r"\s+", "", target_unit.lower()))
    target_expr = target_mapped[0] if target_mapped is not None else target_unit.replace("^", "**")
    try:
        q = ureg.Quantity(float(val), unit_expr)
        converted = q.to(target_expr)
        return round(float(converted.magnitude), 4)
    except Exception:
        return None


def _numeric_range_stats(
    *,
    parameter_key: str,
    canonical_unit: str,
    design_vals: list[float],
    observed_count: int,
    note: str,
) -> MarketNumericRange:
    if not design_vals:
        return MarketNumericRange(
            parameter_key=parameter_key,
            canonical_unit=canonical_unit,
            design_sample_count=0,
            design_min=None,
            design_max=None,
            design_median=None,
            observed_field_readings_count=observed_count,
            note=note,
        )
    return MarketNumericRange(
        parameter_key=parameter_key,
        canonical_unit=canonical_unit,
        design_sample_count=len(design_vals),
        design_min=round(min(design_vals), 4),
        design_max=round(max(design_vals), 4),
        design_median=round(float(median(design_vals)), 4),
        observed_field_readings_count=observed_count,
        note=note,
    )


def _synthetic_excluded_ids(db: Session, workspace_ids: list[str] | None) -> tuple[set[str], set[str], int]:
    """Return synthetic workspace IDs, synthetic tender pack IDs, and synthetic benchmark run count."""
    ws_excl = set(
        db.scalars(select(Workspace.id).where(Workspace.slug == "synthetic-benchmark-workspace")).all()
    )
    bench_stmt = select(BenchmarkRun)
    if workspace_ids is not None:
        bench_stmt = bench_stmt.where(BenchmarkRun.workspace_id.in_(workspace_ids or ["__none__"]))
    synth_runs = list(db.scalars(bench_stmt).all())
    tender_excl: set[str] = set()
    synth_bench_count = 0
    for br in synth_runs:
        is_synth = bool((br.config_json or {}).get("is_synthetic", True))
        if is_synth:
            synth_bench_count += 1
        if br.tender_pack_id and is_synth:
            tender_excl.add(br.tender_pack_id)
    return ws_excl, tender_excl, synth_bench_count


def build_market_intelligence_report(
    db: Session,
    *,
    workspace_ids: list[str] | None = None,
    single_tender_id: str | None = None,
) -> MarketIntelligenceReport:
    """Aggregate market-ready insights strictly from authorized real non-synthetic tenders."""
    ws_excl, tender_excl, synth_bench_count = _synthetic_excluded_ids(db, workspace_ids)
    pack_stmt = select(TenderPack)
    if single_tender_id:
        pack_stmt = pack_stmt.where(TenderPack.id == single_tender_id)
    elif workspace_ids is not None:
        pack_stmt = pack_stmt.where(TenderPack.workspace_id.in_(workspace_ids or ["__none__"]))

    candidate_packs = list(db.scalars(pack_stmt).all())
    real_packs: list[TenderPack] = []
    synthetic_excluded = synth_bench_count if single_tender_id is None else 0
    for pack in candidate_packs:
        lower_title = (pack.title or "").lower()
        if (
            pack.id in tender_excl
            or pack.workspace_id in ws_excl
            or lower_title.startswith("[synthetic]")
        ):
            synthetic_excluded += 1
            continue
        real_packs.append(pack)

    if not real_packs:
        return MarketIntelligenceReport(
            generated_at=datetime.now(timezone.utc),
            authorized_tender_count=0,
            real_pumps_requested_total=0,
            synthetic_records_excluded=synthetic_excluded,
            pump_family_demand=[],
            flow_range=_numeric_range_stats(
                parameter_key="rated_flow",
                canonical_unit="m^3/h",
                design_vals=[],
                observed_count=0,
                note="No real authorized tenders available yet.",
            ),
            head_range=_numeric_range_stats(
                parameter_key="differential_head",
                canonical_unit="m",
                design_vals=[],
                observed_count=0,
                note="No real authorized tenders available yet.",
            ),
            material_frequency=[],
            common_standards=[],
            recurring_commercial_conditions=[],
            disclaimer="Strictly aggregates real authorized workspace tenders; no synthetic or fabricated market history.",
        )

    pack_ids = [p.id for p in real_packs]
    pumps = list(db.scalars(select(PumpEntity).where(PumpEntity.tender_pack_id.in_(pack_ids))).all())
    reqs = list(
        db.scalars(
            select(Requirement).where(
                Requirement.tender_pack_id.in_(pack_ids),
                Requirement.effective_status == "effective",
            )
        ).all()
    )

    # 1. Pump family demand (separates new equipment requested supply from existing/dismantled mentions)
    family_tenders: dict[str, set[str]] = defaultdict(set)
    family_units: dict[str, int] = defaultdict(int)
    family_mentions: dict[str, int] = defaultdict(int)
    total_requested_units = 0

    for pump in pumps:
        label = (pump.pump_type or pump.service_name or "Centrifugal / Industrial Pump").strip()
        family_tenders[label].add(pump.tender_pack_id)
        family_mentions[label] += 1
        if pump.lifecycle_class == "new_equipment" and pump.quantity_requested:
            qty = int(pump.quantity_requested)
            family_units[label] += qty
            total_requested_units += qty

    pump_family_demand = [
        MarketDemandBucket(
            label=label,
            tender_count=len(tids),
            total_requested_units=family_units[label],
            mention_count=family_mentions[label],
        )
        for label, tids in sorted(
            family_tenders.items(),
            key=lambda kv: (-family_units[kv[0]], -len(kv[1]), kv[0]),
        )
    ]

    # 2. Design limits vs observed field measurements for Flow & Head
    flow_design: list[float] = []
    flow_obs = 0
    head_design: list[float] = []
    head_obs = 0

    # 3. Materials, standards & commercial frequency
    mat_tenders: dict[str, set[str]] = defaultdict(set)
    mat_counts: dict[str, int] = defaultdict(int)
    std_tenders: dict[str, set[str]] = defaultdict(set)
    std_counts: dict[str, int] = defaultdict(int)
    comm_tenders: dict[str, set[str]] = defaultdict(set)
    comm_counts: dict[str, int] = defaultdict(int)

    for r in reqs:
        if r.source_kind in {"engineering_calculation", "hypothetical_simulation"}:
            continue
        key = (r.parameter_key or "").lower()
        dom = (r.domain or "").lower()
        is_obs = _is_observed_measurement(r)
        text_blob = f"{r.original_value or ''} {r.original_wording or ''} {r.normalized_text or ''}"

        if dom in {"commercial", "eligibility"}:
            cat = str((r.logic_group_json or {}).get("category") or r.parameter_key or "commercial_clause").lower()
            label = _COMM_CATEGORY_LABELS.get(cat, r.parameter_label or cat.replace("_", " ").title())
            comm_tenders[label].add(r.tender_pack_id)
            comm_counts[label] += 1
            continue

        if any(tok in key for tok in ("flow", "capacity")):
            if is_obs:
                flow_obs += 1
            else:
                val = _convert_to_canonical_float(r.normalized_value_float, r.normalized_unit or r.original_unit, "m^3/h")
                if val is not None:
                    flow_design.append(val)
        elif any(tok in key for tok in ("head", "tdh")) and "npsha" not in key:
            if is_obs:
                head_obs += 1
            else:
                val = _convert_to_canonical_float(r.normalized_value_float, r.normalized_unit or r.original_unit, "m")
                if val is not None:
                    head_design.append(val)

        lowered_blob = text_blob.lower()
        for needle, canonical_mat in _MATERIAL_TERMS:
            if needle in lowered_blob:
                mat_tenders[canonical_mat].add(r.tender_pack_id)
                mat_counts[canonical_mat] += 1

        for match in _STANDARD_CODE_RE.findall(text_blob):
            code = " ".join(match.upper().split())
            std_tenders[code].add(r.tender_pack_id)
            std_counts[code] += 1

    return MarketIntelligenceReport(
        generated_at=datetime.now(timezone.utc),
        authorized_tender_count=len(real_packs),
        real_pumps_requested_total=total_requested_units,
        synthetic_records_excluded=synthetic_excluded,
        pump_family_demand=pump_family_demand[:20],
        flow_range=_numeric_range_stats(
            parameter_key="rated_flow",
            canonical_unit="m^3/h",
            design_vals=flow_design,
            observed_count=flow_obs,
            note="Aggregates mandatory/design limits in m^3/h; measured field readings counted separately.",
        ),
        head_range=_numeric_range_stats(
            parameter_key="differential_head",
            canonical_unit="m",
            design_vals=head_design,
            observed_count=head_obs,
            note="Aggregates mandatory/design differential head in m; site observations counted separately.",
        ),
        material_frequency=[
            MarketTermFrequency(term=t, tender_count=len(tids), requirement_count=mat_counts[t])
            for t, tids in sorted(mat_tenders.items(), key=lambda kv: (-len(kv[1]), -mat_counts[kv[0]], kv[0]))[:20]
        ],
        common_standards=[
            MarketTermFrequency(term=s, tender_count=len(tids), requirement_count=std_counts[s])
            for s, tids in sorted(std_tenders.items(), key=lambda kv: (-len(kv[1]), -std_counts[kv[0]], kv[0]))[:20]
        ],
        recurring_commercial_conditions=[
            MarketTermFrequency(term=c, tender_count=len(tids), requirement_count=comm_counts[c])
            for c, tids in sorted(comm_tenders.items(), key=lambda kv: (-len(kv[1]), -comm_counts[kv[0]], kv[0]))[:20]
        ],
        disclaimer=(
            "Computed solely from authorized real workspace tenders. Synthetic benchmarks are excluded, "
            "existing/dismantled assets are omitted from requested supply quantities, and measured site observations are isolated from design limits."
        ),
    )
