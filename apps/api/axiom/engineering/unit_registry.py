"""Explicitly controlled Pint engineering-unit registry covering fluid, hydraulic, and driver units."""

from __future__ import annotations

from functools import lru_cache

import pint


@lru_cache(maxsize=1)
def get_engineering_unit_registry() -> pint.UnitRegistry:
    """Return shared Pint registry with explicit pump-engineering unit definitions."""
    ureg = pint.UnitRegistry(autoconvert_offset_to_baseunit=True)
    # Define explicit metric horsepower (cv/PS = 735.49875 W) and meter-of-head marker separately from pressure
    if "metric_hp" not in ureg:
        ureg.define("metric_hp = 735.49875 * watt = PS = cv")
    if "milligram_per_liter" not in ureg:
        ureg.define("milligram_per_liter = 1e-3 * kilogram / meter**3")
    if "wt_percent" not in ureg:
        ureg.define("wt_percent = 0.01 * dimensionless")
    return ureg


# Controlled engineering unit mapping: lowercase compact unit -> (pint_expr, canonical_label, family, ambiguous_note)
ENGINEERING_UNIT_MAP: dict[str, tuple[str, str, str, str | None]] = {
    # Volumetric flow
    "m3/h": ("m**3 / hour", "m^3/h", "volumetric_flow", None),
    "m³/h": ("m**3 / hour", "m^3/h", "volumetric_flow", None),
    "m3/hr": ("m**3 / hour", "m^3/h", "volumetric_flow", None),
    "cmh": ("m**3 / hour", "m^3/h", "volumetric_flow", None),
    "m3/s": ("m**3 / second", "m^3/h", "volumetric_flow", None),
    "l/s": ("liter / second", "m^3/h", "volumetric_flow", None),
    "lps": ("liter / second", "m^3/h", "volumetric_flow", None),
    "l/min": ("liter / minute", "m^3/h", "volumetric_flow", None),
    "lpm": ("liter / minute", "m^3/h", "volumetric_flow", None),
    "l/h": ("liter / hour", "m^3/h", "volumetric_flow", None),
    "lph": ("liter / hour", "m^3/h", "volumetric_flow", None),
    "usgpm": ("gallon / minute", "m^3/h", "volumetric_flow", None),
    "us_gpm": ("gallon / minute", "m^3/h", "volumetric_flow", None),
    "igpm": ("imperial_gallon / minute", "m^3/h", "volumetric_flow", None),
    "ukgpm": ("imperial_gallon / minute", "m^3/h", "volumetric_flow", None),
    "imperialgpm": ("imperial_gallon / minute", "m^3/h", "volumetric_flow", None),
    "gpm": (
        "gallon / minute",
        "m^3/h",
        "volumetric_flow",
        "Ambiguous 'gpm' assumed US liquid gallon/min; verify US vs Imperial convention.",
    ),
    # Head / Length (strictly separated from pressure!)
    "m": ("meter", "m", "length_head", None),
    "meter": ("meter", "m", "length_head", None),
    "meters": ("meter", "m", "length_head", None),
    "mwc": ("meter", "m", "length_head", None),
    "mhead": ("meter", "m", "length_head", None),
    "mlc": ("meter", "m", "length_head", None),
    "ft": ("foot", "m", "length_head", None),
    "feet": ("foot", "m", "length_head", None),
    "mm": ("millimeter", "mm", "length_small", None),
    "cm": ("centimeter", "mm", "length_small", None),
    "in": ("inch", "mm", "length_small", None),
    "inch": ("inch", "mm", "length_small", None),
    "inches": ("inch", "mm", "length_small", None),
    # Pressure
    "bar": ("bar", "bar", "pressure", None),
    "barg": ("bar", "barg", "pressure", None),
    "bara": ("bar", "bara", "pressure", None),
    "kpa": ("kilopascal", "bar", "pressure", None),
    "mpa": ("megapascal", "bar", "pressure", None),
    "pa": ("pascal", "bar", "pressure", None),
    "psi": ("psi", "bar", "pressure", None),
    "psig": ("psi", "barg", "pressure", None),
    "psia": ("psi", "bara", "pressure", None),
    "kg/cm2": ("kilogram_force / centimeter**2", "bar", "pressure", None),
    "kg/cm²": ("kilogram_force / centimeter**2", "bar", "pressure", None),
    # Power
    "kw": ("kilowatt", "kW", "power", None),
    "w": ("watt", "kW", "power", None),
    "mw": ("megawatt", "kW", "power", None),
    "bhp": ("horsepower", "kW", "power", None),
    "mhp": ("metric_hp", "kW", "power", None),
    "ps": ("metric_hp", "kW", "power", None),
    "hp": (
        "horsepower",
        "kW",
        "power",
        "Ambiguous 'hp' interpreted as mechanical HP (745.7 W); clarify if metric HP (735.5 W).",
    ),
    # Rotational speed
    "rpm": ("revolution / minute", "RPM", "rotational_speed", None),
    "1/min": ("revolution / minute", "RPM", "rotational_speed", None),
    "rev/min": ("revolution / minute", "RPM", "rotational_speed", None),
    # Density
    "kg/m3": ("kilogram / meter**3", "kg/m^3", "density", None),
    "kg/m³": ("kilogram / meter**3", "kg/m^3", "density", None),
    "g/cm3": ("gram / centimeter**3", "kg/m^3", "density", None),
    "g/ml": ("gram / milliliter", "kg/m^3", "density", None),
    "lb/ft3": ("pound / foot**3", "kg/m^3", "density", None),
    # Viscosity
    "cp": ("centipoise", "cP", "dynamic_viscosity", None),
    "mpa.s": ("millipascal * second", "cP", "dynamic_viscosity", None),
    "pa.s": ("pascal * second", "cP", "dynamic_viscosity", None),
    "cst": ("centistokes", "cSt", "kinematic_viscosity", None),
    "mm2/s": ("millimeter**2 / second", "cSt", "kinematic_viscosity", None),
    # Temperature
    "c": ("degC", "degC", "temperature", None),
    "°c": ("degC", "degC", "temperature", None),
    "degc": ("degC", "degC", "temperature", None),
    "f": ("degF", "degC", "temperature", None),
    "°f": ("degF", "degC", "temperature", None),
    "degf": ("degF", "degC", "temperature", None),
    "k": ("kelvin", "degC", "temperature", None),
    # Concentration / fraction
    "%": ("percent", "%", "percentage", None),
    "wt%": ("wt_percent", "wt%", "concentration", None),
    "ppm": ("ppm", "ppm", "concentration", None),
    "mg/l": ("milligram_per_liter", "mg/L", "concentration", None),
    # Electrical
    "v": ("volt", "V", "voltage", None),
    "kv": ("kilovolt", "V", "voltage", None),
    "hz": ("hertz", "Hz", "frequency", None),
}


CANONICAL_FAMILY_TARGET: dict[str, str] = {
    "m^3/h": "m**3 / hour",
    "m": "meter",
    "mm": "millimeter",
    "bar": "bar",
    "barg": "bar",
    "bara": "bar",
    "kW": "kilowatt",
    "RPM": "revolution / minute",
    "kg/m^3": "kilogram / meter**3",
    "cP": "centipoise",
    "cSt": "centistokes",
    "degC": "degC",
    "%": "percent",
    "V": "volt",
    "Hz": "hertz",
    "mg/L": "milligram_per_liter",
    "ppm": "ppm",
}
