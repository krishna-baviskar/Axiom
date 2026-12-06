"""Deterministic discovery of numbers, ranges, units, tags, quantities, dates, currency, and refs."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from axiom.requirements.models import ComparisonOperator

_TAG_RE = re.compile(r"\b([A-Z]{1,4}-\d{1,5}[A-Z]?(?:/[A-Z0-9]{1,4}){0,4})\b")
_PUMP_PHRASE_RE = re.compile(
    r"\b([A-Z][A-Za-z0-9\-/]*(?:\s+[A-Z][A-Za-z0-9\-/]*){0,4}\s+Pump(?:s)?)\b"
)
_RANGE_UNIT_RE = re.compile(
    r"(?<![A-Za-z0-9./-])(?P<lo>[-+]?\d+(?:[.,]\d+)?)\s*(?:-|to|–)\s*(?P<hi>[-+]?\d+(?:[.,]\d+)?)\s*"
    r"(?P<unit>m3/h|m³/h|m3/hr|l/s|l/min|l/h|l/hr|lph|us\s*gpm|uk\s*gpm|imperial\s*gpm|usgpm|igpm|gpm|m|mm|cm|ft|barg|bara|bar|kpa|mpa|psi|psig|"
    r"kw|hp|mw|rpm|hz|kv|v|°c|degc|°f|degf|c|f|cp|cst|kg/m3|kg/m³|dba|db\(a\)|mm/s|um|µm|ppm|mg/l|%)(?![A-Za-z0-9_/])",
    re.I,
)
_SCALAR_UNIT_RE = re.compile(
    r"(?P<op>>=|<=|>|<|min\.?|max\.?|minimum|maximum|at\s+least|not\s+exceeding|approx\.?|up\s+to)?\s*"
    r"(?<![A-Za-z0-9./-])(?P<val>[-+]?\d+(?:,\d{3})*(?:\.\d+)?)\s*"
    r"(?P<tol>±\s*\d+(?:\.\d+)?%?)?\s*"
    r"(?P<unit>m3/h|m³/h|m3/hr|l/s|l/min|l/h|l/hr|lph|us\s*gpm|uk\s*gpm|imperial\s*gpm|usgpm|igpm|gpm|m|mm|cm|ft|barg|bara|bar|kpa|mpa|psi|psig|"
    r"kw|hp|mw|rpm|hz|kv|v|°c|degc|°f|degf|c|f|cp|cst|kg/m3|kg/m³|dba|db\(a\)|mm/s|um|µm|ppm|mg/l|%|"
    r"days?|weeks?|months?|years?|hrs?|hours?)(?![A-Za-z0-9_/])",
    re.I,
)
_CURRENCY_RE = re.compile(
    r"(?P<cur>USD|EUR|INR|GBP|US\$|\$|€|₹|Rs\.?)\s*(?P<amt>\d+(?:,\d{3})*(?:\.\d+)?(?:\s*(?:million|mn|m|lakh|crore))?)"
    r"|(?P<amt2>\d+(?:,\d{3})*(?:\.\d+)?(?:\s*(?:million|mn|m|lakh|crore))?)\s*(?P<cur2>USD|EUR|INR|GBP)\b",
    re.I,
)
_DATE_RE = re.compile(
    r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|"
    r"\d{1,2}\s+(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+\d{4})\b",
    re.I,
)
_QTY_RE = re.compile(
    r"\b(?P<total>\d+)\s*(?:nos\.?|units?|sets?|off|pumps?)\b"
    r"|\b(?P<duty>\d+)\s*(?:duty|working|w)\s*(?:\+|and|/)\s*(?P<standby>\d+)\s*(?:standby|s)\b"
    r"|\b(?P<n>\d+)\s*x\s*(?P<pct>\d+%)\b",
    re.I,
)
_TABLE_UNIT_COL_RE = re.compile(r"\bunit(?:\s*\([^)]*\))?\s*[:=]\s*(?P<tunit>[^|\n]+)", re.I)
_TABLE_QTY_COL_RE = re.compile(
    r"\b(?:quantity|qty\.?)(?:\s*\([^)]*\))?\s*[:=]\s*(?P<tqty>\d+)(?!\s*(?:\.\d|%|mt\b|kg\b|rmt\b|km\b|mm\b|cm\b|m\b|m3\b|lph\b|kw\b|bar\b|hrs?\b|hours?\b|days?\b|months?\b|years?\b))",
    re.I,
)
_NON_COUNT_TABLE_UNITS = {"mt", "kg", "rmt", "km", "m", "mm", "cm", "ls", "lump", "month", "months", "year", "years", "hr", "hrs", "hour", "hours", "lot"}
_REF_RE = re.compile(
    r"\b(?:Clause|Section|Drawing|DWG|Datasheet|DS|Annexure|Appendix|Table)\s+[A-Z0-9\-./]{1,24}\b",
    re.I,
)


@dataclass(frozen=True, slots=True)
class DiscoveredQuantity:
    total: int | None
    duty: int | None
    standby: int | None
    raw_text: str


@dataclass(frozen=True, slots=True)
class DiscoveredNumeric:
    raw_value: str
    raw_unit: str
    operator: ComparisonOperator
    lower_str: str | None = None
    upper_str: str | None = None
    tolerance_str: str | None = None
    is_range: bool = False


@dataclass(slots=True)
class CandidateSignals:
    equipment_tags: list[str] = field(default_factory=list)
    pump_phrases: list[str] = field(default_factory=list)
    ranges: list[DiscoveredNumeric] = field(default_factory=list)
    scalars: list[DiscoveredNumeric] = field(default_factory=list)
    currencies: list[tuple[str, str]] = field(default_factory=list)  # (amount, currency)
    dates: list[str] = field(default_factory=list)
    quantities: list[DiscoveredQuantity] = field(default_factory=list)
    references: list[str] = field(default_factory=list)


def _map_operator(op_text: str | None, surrounding_text: str = "") -> ComparisonOperator:
    raw = (op_text or "").strip().lower()
    if raw in {">=", "min", "min.", "minimum", "at least"}:
        return ComparisonOperator.GTE
    if raw == ">":
        return ComparisonOperator.GT
    if raw in {"<=", "max", "max.", "maximum", "not exceeding", "up to"}:
        return ComparisonOperator.LTE
    if raw == "<":
        return ComparisonOperator.LT
    low_ctx = surrounding_text.lower()
    if "not less than" in low_ctx or "minimum" in low_ctx or "at least" in low_ctx:
        return ComparisonOperator.GTE
    if "not more than" in low_ctx or "not exceed" in low_ctx or "maximum" in low_ctx:
        return ComparisonOperator.LTE
    return ComparisonOperator.EQ


def discover_candidates(text: str) -> CandidateSignals:
    """Extract deterministic lexical/numeric/unit/entity candidates from text."""
    signals = CandidateSignals()

    for m in _TAG_RE.finditer(text):
        tag = m.group(1)
        # Filter out pure standard/pipe/form/document/bidder-rank identifiers
        upper_tag = tag.upper()
        if not upper_tag.startswith(
            (
                "ISO-",
                "API-",
                "RFQ-",
                "DIN-",
                "IEC-",
                "ASTM-",
                "ASME-",
                "ANSI-",
                "IS-",
                "BS-",
                "EN-",
                "STD-",
                "FORM-",
                "ANNEX-",
                "ANX-",
                "SEC-",
                "CL-",
                "REV-",
                "FIG-",
                "TBL-",
                "DS-",
                "DN-",
                "PN-",
                "NB-",
                "RL-",
                "EL-",
                "FY-",
                "NIT-",
                "BID-",
                "WTP-",
                "STP-",
                "ETP-",
                "L-1",
                "L-2",
                "L-3",
                "T-1",
                "T-2",
            )
        ):
            if tag not in signals.equipment_tags:
                signals.equipment_tags.append(tag)

    for m in _PUMP_PHRASE_RE.finditer(text):
        phrase = " ".join(m.group(1).split())
        if len(phrase) >= 5 and phrase not in signals.pump_phrases:
            signals.pump_phrases.append(phrase)

    range_spans: list[tuple[int, int]] = []
    for m in _RANGE_UNIT_RE.finditer(text):
        range_spans.append((m.start(), m.end()))
        signals.ranges.append(
            DiscoveredNumeric(
                raw_value=f"{m.group('lo')} - {m.group('hi')}",
                raw_unit=m.group("unit"),
                operator=ComparisonOperator.BETWEEN,
                lower_str=m.group("lo"),
                upper_str=m.group("hi"),
                is_range=True,
            )
        )

    for m in _SCALAR_UNIT_RE.finditer(text):
        # Avoid re-emitting range upper endpoints
        if any(s <= m.start() < e for s, e in range_spans):
            continue
        op = _map_operator(m.group("op"), text[max(0, m.start() - 25) : m.end() + 15])
        signals.scalars.append(
            DiscoveredNumeric(
                raw_value=m.group("val"),
                raw_unit=m.group("unit"),
                operator=op,
                tolerance_str=m.group("tol"),
            )
        )

    for m in _CURRENCY_RE.finditer(text):
        amt = m.group("amt") or m.group("amt2")
        cur = m.group("cur") or m.group("cur2")
        if amt and cur:
            signals.currencies.append((amt.strip(), cur.strip()))

    for m in _DATE_RE.finditer(text):
        val = m.group(0).strip()
        if val not in signals.dates:
            signals.dates.append(val)

    for m in _QTY_RE.finditer(text):
        if m.group("duty") and m.group("standby"):
            d, s = int(m.group("duty")), int(m.group("standby"))
            signals.quantities.append(
                DiscoveredQuantity(total=d + s, duty=d, standby=s, raw_text=m.group(0))
            )
        elif m.group("total"):
            signals.quantities.append(
                DiscoveredQuantity(
                    total=int(m.group("total")), duty=None, standby=None, raw_text=m.group(0)
                )
            )
        elif m.group("n"):
            signals.quantities.append(
                DiscoveredQuantity(
                    total=int(m.group("n")), duty=None, standby=None, raw_text=m.group(0)
                )
            )

    if not signals.quantities:
        um = _TABLE_UNIT_COL_RE.search(text)
        t_unit = (um.group("tunit").strip().split()[0].lower().rstrip(".")) if (um and um.group("tunit").strip()) else None
        is_non_count = t_unit in _NON_COUNT_TABLE_UNITS if t_unit else False
        if not is_non_count:
            for qm in _TABLE_QTY_COL_RE.finditer(text):
                signals.quantities.append(
                    DiscoveredQuantity(
                        total=int(qm.group("tqty")),
                        duty=None,
                        standby=None,
                        raw_text=qm.group(0),
                    )
                )

    for m in _REF_RE.finditer(text):
        ref = " ".join(m.group(0).split())
        if ref not in signals.references:
            signals.references.append(ref)

    return signals
