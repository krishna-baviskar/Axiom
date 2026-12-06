"""Pint + Decimal unit normalization preserving original wording and engineering precision."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from functools import lru_cache

import pint

_UNIT_SYNONYMS: dict[str, tuple[str, str]] = {
    # (pint_parseable_expr, canonical_unit_label)
    "m3/h": ("m**3 / hour", "m^3/h"),
    "m³/h": ("m**3 / hour", "m^3/h"),
    "m3/hr": ("m**3 / hour", "m^3/h"),
    "m3/s": ("m**3 / second", "m^3/h"),
    "l/s": ("liter / second", "m^3/h"),
    "lps": ("liter / second", "m^3/h"),
    "l/min": ("liter / minute", "m^3/h"),
    "lpm": ("liter / minute", "m^3/h"),
    "l/h": ("liter / hour", "m^3/h"),
    "l/hr": ("liter / hour", "m^3/h"),
    "lph": ("liter / hour", "m^3/h"),
    "liters/hour": ("liter / hour", "m^3/h"),
    "gpm": ("gallon / minute", "m^3/h"),
    "us gpm": ("gallon / minute", "m^3/h"),
    "usgpm": ("gallon / minute", "m^3/h"),
    "uk gpm": ("imperial_gallon / minute", "m^3/h"),
    "imperial gpm": ("imperial_gallon / minute", "m^3/h"),
    "igpm": ("imperial_gallon / minute", "m^3/h"),
    "m": ("meter", "m"),
    "meter": ("meter", "m"),
    "meters": ("meter", "m"),
    "mm": ("millimeter", "mm"),
    "cm": ("centimeter", "mm"),
    "ft": ("foot", "m"),
    "feet": ("foot", "m"),
    "in": ("inch", "mm"),
    "inch": ("inch", "mm"),
    "inches": ("inch", "mm"),
    "bar": ("bar", "bar"),
    "barg": ("bar", "barg"),
    "bara": ("bar", "bara"),
    "kpa": ("kilopascal", "bar"),
    "mpa": ("megapascal", "bar"),
    "pa": ("pascal", "bar"),
    "psi": ("psi", "bar"),
    "psig": ("psi", "barg"),
    "kw": ("kilowatt", "kW"),
    "w": ("watt", "kW"),
    "mw": ("megawatt", "kW"),
    "hp": ("horsepower", "kW"),
    "bhp": ("horsepower", "kW"),
    "v": ("volt", "V"),
    "kv": ("kilovolt", "V"),
    "hz": ("hertz", "Hz"),
    "rpm": ("revolution / minute", "RPM"),
    "c": ("degC", "degC"),
    "°c": ("degC", "degC"),
    "degc": ("degC", "degC"),
    "f": ("degF", "degC"),
    "°f": ("degF", "degC"),
    "degf": ("degF", "degC"),
    "k": ("kelvin", "degC"),
    "cp": ("centipoise", "cP"),
    "cst": ("centistokes", "cSt"),
    "kg/m3": ("kilogram / meter**3", "kg/m^3"),
    "kg/m³": ("kilogram / meter**3", "kg/m^3"),
    "g/cm3": ("gram / centimeter**3", "kg/m^3"),
    "dba": ("dimensionless", "dBA"),
    "db(a)": ("dimensionless", "dBA"),
    "db": ("dimensionless", "dBA"),
    "mm/s": ("millimeter / second", "mm/s"),
    "um": ("micrometer", "um"),
    "µm": ("micrometer", "um"),
    "micron": ("micrometer", "um"),
    "microns": ("micrometer", "um"),
    "ppm": ("ppm", "ppm"),
    "mg/l": ("milligram / liter", "mg/L"),
    "%": ("percent", "%"),
    "days": ("day", "days"),
    "day": ("day", "days"),
    "weeks": ("week", "days"),
    "week": ("week", "days"),
    "months": ("month", "days"),
    "month": ("month", "days"),
    "years": ("year", "years"),
    "year": ("year", "years"),
    "hrs": ("hour", "hours"),
    "hours": ("hour", "hours"),
    "hour": ("hour", "hours"),
}

_CANONICAL_TARGET_PINT: dict[str, str] = {
    "m^3/h": "m**3 / hour",
    "m": "meter",
    "mm": "millimeter",
    "bar": "bar",
    "barg": "bar",
    "bara": "bar",
    "kW": "kilowatt",
    "V": "volt",
    "Hz": "hertz",
    "RPM": "revolution / minute",
    "degC": "degC",
    "cP": "centipoise",
    "cSt": "centistokes",
    "kg/m^3": "kilogram / meter**3",
    "mm/s": "millimeter / second",
    "um": "micrometer",
    "ppm": "ppm",
    "mg/L": "milligram / liter",
    "%": "percent",
    "days": "day",
    "years": "year",
    "hours": "hour",
    "dBA": "dimensionless",
}

_CURRENCY_CANON = {
    "$": "USD",
    "usd": "USD",
    "us$": "USD",
    "€": "EUR",
    "eur": "EUR",
    "£": "GBP",
    "gbp": "GBP",
    "₹": "INR",
    "rs": "INR",
    "inr": "INR",
}


@lru_cache(maxsize=1)
def get_unit_registry() -> pint.UnitRegistry:
    """Return shared Pint UnitRegistry configured with dimensionless/pump helpers."""
    return pint.UnitRegistry(autoconvert_offset_to_baseunit=True)


@dataclass(frozen=True, slots=True)
class NormalizedMeasurement:
    original_value: str
    original_unit: str | None
    normalized_decimal: Decimal | None
    normalized_unit: str | None
    conversion_applied: bool
    unit_consistent: bool
    note: str | None = None


def _parse_decimal_clean(raw: str) -> Decimal | None:
    cleaned = raw.strip().replace(",", "").replace(" ", "")
    if not cleaned:
        return None
    if cleaned.lower().endswith(("m", "mn", "million")):
        num_part = re.sub(r"(?i)(million|mn|m)$", "", cleaned)
        try:
            return Decimal(num_part) * Decimal("1000000")
        except InvalidOperation:
            return None
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return None


def normalize_measurement(
    raw_value: str,
    raw_unit: str | None,
    *,
    preferred_target_unit: str | None = None,
) -> NormalizedMeasurement:
    """Convert numeric value + engineering/commercial unit to canonical Decimal representation."""
    dec_val = _parse_decimal_clean(raw_value)
    if dec_val is None:
        return NormalizedMeasurement(
            original_value=raw_value,
            original_unit=raw_unit,
            normalized_decimal=None,
            normalized_unit=raw_unit,
            conversion_applied=False,
            unit_consistent=True,
            note="Non-numeric value preserved verbatim.",
        )

    if not raw_unit or not raw_unit.strip():
        return NormalizedMeasurement(
            original_value=raw_value,
            original_unit=None,
            normalized_decimal=dec_val,
            normalized_unit=preferred_target_unit,
            conversion_applied=False,
            unit_consistent=True,
        )

    unit_clean = raw_unit.strip()
    lowered = unit_clean.lower().replace(" ", "")

    if lowered in _CURRENCY_CANON:
        canon_cur = _CURRENCY_CANON[lowered]
        return NormalizedMeasurement(
            original_value=raw_value,
            original_unit=unit_clean,
            normalized_decimal=dec_val,
            normalized_unit=canon_cur,
            conversion_applied=(canon_cur != unit_clean),
            unit_consistent=True,
        )

    ureg = get_unit_registry()
    syn = _UNIT_SYNONYMS.get(lowered)
    if syn is None:
        # Try direct Pint parsing as fallback for compound units
        try:
            qty = ureg.Quantity(float(dec_val), unit_clean)
            if preferred_target_unit and preferred_target_unit in _CANONICAL_TARGET_PINT:
                target_expr = _CANONICAL_TARGET_PINT[preferred_target_unit]
                converted = qty.to(target_expr)
                norm_dec = Decimal(f"{converted.magnitude:.6g}").normalize()
                return NormalizedMeasurement(
                    original_value=raw_value,
                    original_unit=unit_clean,
                    normalized_decimal=norm_dec,
                    normalized_unit=preferred_target_unit,
                    conversion_applied=True,
                    unit_consistent=True,
                )
            return NormalizedMeasurement(
                original_value=raw_value,
                original_unit=unit_clean,
                normalized_decimal=dec_val,
                normalized_unit=unit_clean,
                conversion_applied=False,
                unit_consistent=True,
            )
        except Exception:
            return NormalizedMeasurement(
                original_value=raw_value,
                original_unit=unit_clean,
                normalized_decimal=dec_val,
                normalized_unit=unit_clean,
                conversion_applied=False,
                unit_consistent=False,
                note=f"Unrecognized unit '{unit_clean}'; original value preserved without conversion.",
            )

    src_expr, default_canon_unit = syn
    target_label = preferred_target_unit or default_canon_unit
    target_expr = _CANONICAL_TARGET_PINT.get(target_label)

    if target_expr is None:
        return NormalizedMeasurement(
            original_value=raw_value,
            original_unit=unit_clean,
            normalized_decimal=dec_val,
            normalized_unit=default_canon_unit,
            conversion_applied=False,
            unit_consistent=True,
        )

    try:
        qty = ureg.Quantity(float(dec_val), src_expr)
        converted = qty.to(target_expr)
        # Preserve exact Decimal precision cleanly for identity conversions, 6 sig figs otherwise
        if src_expr == target_expr:
            norm_dec = dec_val
        else:
            norm_dec = Decimal(f"{converted.magnitude:.8g}").normalize()
        return NormalizedMeasurement(
            original_value=raw_value,
            original_unit=unit_clean,
            normalized_decimal=norm_dec,
            normalized_unit=target_label,
            conversion_applied=(unit_clean != target_label),
            unit_consistent=True,
        )
    except (pint.DimensionalityError, ValueError):
        # Incompatible target unit requested -> fall back to unit's own canonical family and flag!
        try:
            own_expr = _CANONICAL_TARGET_PINT.get(default_canon_unit, src_expr)
            qty = ureg.Quantity(float(dec_val), src_expr).to(own_expr)
            norm_dec = dec_val if src_expr == own_expr else Decimal(f"{qty.magnitude:.8g}").normalize()
            return NormalizedMeasurement(
                original_value=raw_value,
                original_unit=unit_clean,
                normalized_decimal=norm_dec,
                normalized_unit=default_canon_unit,
                conversion_applied=(unit_clean != default_canon_unit),
                unit_consistent=False,
                note=f"Unit '{unit_clean}' dimensionality differs from expected '{target_label}'.",
            )
        except Exception:
            return NormalizedMeasurement(
                original_value=raw_value,
                original_unit=unit_clean,
                normalized_decimal=dec_val,
                normalized_unit=unit_clean,
                conversion_applied=False,
                unit_consistent=False,
            )
