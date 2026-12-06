"""Locale-safe Decimal parsing, Pint conversion, tolerance preservation, and density-gated head conversion."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from axiom.engineering.unit_registry import (
    CANONICAL_FAMILY_TARGET,
    ENGINEERING_UNIT_MAP,
    get_engineering_unit_registry,
)
from axiom.requirements.models import ToleranceSpec

_GRAVITY_M_S2 = Decimal("9.80665")


@dataclass(frozen=True, slots=True)
class EngineeringNormalizedValue:
    original_value: str
    original_unit: str | None
    decimal_value: Decimal | None
    canonical_unit: str | None
    family: str | None
    conversion_applied: bool
    ambiguous_unit_note: str | None = None
    error_note: str | None = None


@dataclass(frozen=True, slots=True)
class NormalizedRangeAndTolerance:
    lower_decimal: Decimal | None
    upper_decimal: Decimal | None
    canonical_unit: str | None
    tolerance_plus_abs: Decimal | None
    tolerance_minus_abs: Decimal | None


@dataclass(frozen=True, slots=True)
class PressureHeadConversionResult:
    head_m: Decimal | None
    density_used_kg_m3: Decimal | None
    convention_note: str
    blocked_missing_density: bool = False


def parse_decimal_safely(raw_text: str) -> Decimal | None:
    """Safely parse English/European thousands and decimal separators without guessing magnitudes."""
    s = raw_text.strip().replace("\u00a0", "").replace(" ", "")
    if not s:
        return None
    # Handle European '1.250,75' vs English '1,250.75' vs simple decimal comma '45,5'
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            # 1.250,75 -> dot is thousands, comma is decimal
            s = s.replace(".", "").replace(",", ".")
        else:
            # 1,250.75 -> comma is thousands
            s = s.replace(",", "")
    elif "," in s:
        # '1,250' vs '12,5' vs '1,250,000'
        parts = s.split(",")
        if len(parts) > 2 or (len(parts) == 2 and len(parts[1]) == 3 and parts[0].lstrip("+-").isdigit()):
            s = s.replace(",", "")
        else:
            s = s.replace(",", ".")
    elif s.count(".") > 1:
        s = s.replace(".", "")

    try:
        return Decimal(s)
    except InvalidOperation:
        m = re.search(r"[-+]?\d+(?:\.\d+)?", s)
        if m:
            try:
                return Decimal(m.group(0))
            except InvalidOperation:
                return None
        return None


def normalize_engineering_quantity(
    raw_value: str,
    raw_unit: str | None,
    *,
    target_unit: str | None = None,
) -> EngineeringNormalizedValue:
    """Normalize arbitrary engineering units via controlled Pint registry while preserving original input."""
    dec_val = parse_decimal_safely(raw_value)
    if dec_val is None:
        return EngineeringNormalizedValue(
            original_value=raw_value,
            original_unit=raw_unit,
            decimal_value=None,
            canonical_unit=raw_unit,
            family=None,
            conversion_applied=False,
            error_note="Non-numeric value cannot be converted mathematically.",
        )

    if not raw_unit or not raw_unit.strip():
        return EngineeringNormalizedValue(
            original_value=raw_value,
            original_unit=None,
            decimal_value=dec_val,
            canonical_unit=target_unit,
            family=None,
            conversion_applied=False,
        )

    u_clean = raw_unit.strip()
    compact = re.sub(r"[\s_\-]+", "", u_clean.lower())
    entry = ENGINEERING_UNIT_MAP.get(compact) or ENGINEERING_UNIT_MAP.get(u_clean.lower().replace(" ", ""))
    if entry is None:
        return EngineeringNormalizedValue(
            original_value=raw_value,
            original_unit=u_clean,
            decimal_value=dec_val,
            canonical_unit=u_clean,
            family=None,
            conversion_applied=False,
            error_note=f"Unregistered unit '{u_clean}'; kept un-converted for safety.",
        )

    src_expr, default_canon, family, ambig_note = entry
    chosen_canon = target_unit or default_canon
    target_expr = CANONICAL_FAMILY_TARGET.get(chosen_canon)
    if target_expr is None:
        return EngineeringNormalizedValue(
            original_value=raw_value,
            original_unit=u_clean,
            decimal_value=dec_val,
            canonical_unit=default_canon,
            family=family,
            conversion_applied=False,
            ambiguous_unit_note=ambig_note,
        )

    ureg = get_engineering_unit_registry()
    try:
        qty = ureg.Quantity(float(dec_val), src_expr)
        conv = qty.to(target_expr)
        norm_dec = dec_val if src_expr == target_expr else Decimal(f"{conv.magnitude:.8g}").normalize()
        return EngineeringNormalizedValue(
            original_value=raw_value,
            original_unit=u_clean,
            decimal_value=norm_dec,
            canonical_unit=chosen_canon,
            family=family,
            conversion_applied=(u_clean != chosen_canon),
            ambiguous_unit_note=ambig_note,
        )
    except Exception as exc:
        return EngineeringNormalizedValue(
            original_value=raw_value,
            original_unit=u_clean,
            decimal_value=dec_val,
            canonical_unit=u_clean,
            family=family,
            conversion_applied=False,
            ambiguous_unit_note=ambig_note,
            error_note=f"Incompatible conversion from '{u_clean}' to '{chosen_canon}': {exc}",
        )


def normalize_range_and_tolerance(
    *,
    lower_raw: str | None,
    upper_raw: str | None,
    raw_unit: str | None,
    tolerance: ToleranceSpec | None = None,
    target_unit: str | None = None,
) -> NormalizedRangeAndTolerance:
    lo_n = normalize_engineering_quantity(lower_raw, raw_unit, target_unit=target_unit) if lower_raw else None
    hi_n = normalize_engineering_quantity(upper_raw, raw_unit, target_unit=target_unit) if upper_raw else None
    canon_u = (lo_n.canonical_unit if lo_n else None) or (hi_n.canonical_unit if hi_n else raw_unit)

    plus_abs: Decimal | None = None
    minus_abs: Decimal | None = None
    if tolerance is not None:
        if tolerance.basis == "absolute":
            if tolerance.plus is not None:
                p_conv = normalize_engineering_quantity(str(tolerance.plus), tolerance.unit or raw_unit, target_unit=canon_u)
                plus_abs = p_conv.decimal_value
            if tolerance.minus is not None:
                m_conv = normalize_engineering_quantity(str(tolerance.minus), tolerance.unit or raw_unit, target_unit=canon_u)
                minus_abs = m_conv.decimal_value
        elif tolerance.basis == "percentage" and hi_n and hi_n.decimal_value is not None:
            if tolerance.plus is not None:
                plus_abs = (hi_n.decimal_value * tolerance.plus / Decimal("100")).normalize()
            if tolerance.minus is not None:
                minus_abs = (hi_n.decimal_value * tolerance.minus / Decimal("100")).normalize()

    return NormalizedRangeAndTolerance(
        lower_decimal=lo_n.decimal_value if lo_n else None,
        upper_decimal=hi_n.decimal_value if hi_n else None,
        canonical_unit=canon_u,
        tolerance_plus_abs=plus_abs,
        tolerance_minus_abs=minus_abs,
    )


def convert_pressure_to_head(
    pressure_val: Decimal,
    pressure_unit: str,
    *,
    stated_density_kg_m3: Decimal | None = None,
    explicit_reference_density_kg_m3: Decimal | None = None,
    explicit_convention_label: str | None = None,
) -> PressureHeadConversionResult:
    """Never convert pressure to fluid head unless fluid density or explicit reference convention exists."""
    density = stated_density_kg_m3 or explicit_reference_density_kg_m3
    if density is None or density <= 0:
        return PressureHeadConversionResult(
            head_m=None,
            density_used_kg_m3=None,
            convention_note="Pressure-to-head conversion blocked: fluid density not stated and no explicit reference convention provided.",
            blocked_missing_density=True,
        )

    bar_conv = normalize_engineering_quantity(str(pressure_val), pressure_unit, target_unit="bar")
    if bar_conv.decimal_value is None or bar_conv.error_note:
        return PressureHeadConversionResult(
            head_m=None,
            density_used_kg_m3=density,
            convention_note=bar_conv.error_note or "Unsupported pressure unit.",
            blocked_missing_density=False,
        )

    pascals = bar_conv.decimal_value * Decimal("100000")
    head_m = (pascals / (density * _GRAVITY_M_S2)).quantize(Decimal("0.001"))
    src_note = (
        f"Using stated fluid density {density} kg/m^3"
        if stated_density_kg_m3 is not None
        else f"Using explicit reference convention ({explicit_convention_label or 'water ref'} = {density} kg/m^3)"
    )
    return PressureHeadConversionResult(
        head_m=head_m,
        density_used_kg_m3=density,
        convention_note=f"H = P / (rho * g); {src_note}.",
        blocked_missing_density=False,
    )
