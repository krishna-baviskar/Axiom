"""Deterministic rules-first extractor for technical pump parameters and commercial obligations."""

from __future__ import annotations

import hashlib
import re
import uuid
from dataclasses import dataclass, field

from axiom.compliance.deadline_tracker import match_schedule_label
from axiom.compliance.models import (
    CommercialCategory,
    CommercialConditionModel,
)
from axiom.documents.coordinates import DocumentCoordinate, TextSpanOffset
from axiom.documents.fragments import CanonicalFragment, FragmentDisposition, FragmentType
from axiom.documents.models import DocumentRole
from axiom.engineering.unit_registry import ENGINEERING_UNIT_MAP
from axiom.entities.equipment_classifier import EquipmentMentionClass, classify_equipment_mention
from axiom.intelligence.candidate_discovery import CandidateSignals, discover_candidates
from axiom.intelligence.chunk_builder import ContextUnit
from axiom.intelligence.extraction_contracts import ExtractionTaskAudit
from axiom.intelligence.modality_detector import (
    assess_commercial_criticality,
    detect_modality_and_observation,
)
from axiom.requirements.evidence import EvidenceRef, EvidenceSupportKind, ExtractionMethod, RelevantContextRef
from axiom.requirements.models import (
    ApplicabilityScope,
    ComparisonOperator,
    LogicalConditionNode,
    ParameterRegistry,
    ParameterValueType,
    RequirementCategory,
    RequirementModality,
    TechnicalRequirementIR,
)
from axiom.requirements.statuses import ResolutionStatus
from axiom.requirements.units import normalize_measurement

_KV_LINE_RE = re.compile(r"^\s*([A-Za-z0-9\s/()\-_.&]{2,70}?)\s*[:=]\s*(.+?)\s*$")
_CLAUSE_PREFIX_RE = re.compile(r"^(?:clause|section|article)\s+\d+(?:\.\d+)*\s*[:\-]\s*", re.I)
_SURGICAL_AMENDMENT_TEXT_RE = re.compile(
    r"(?:(?:for|instead\s+of|existing)\s+['\"]?[^'\"\n.;]{2,80}?['\"]?\s*,?\s*(?:please\s+)?read\s+(?:as\s+)?|"
    r"\b(?:revised|amended|changed|extended|increased|reduced)\s+from\s+[^.;]{2,60}?\s+to\s+|"
    r"\b(?:stand(?:s)?\s+deleted|hereby\s+deleted|omitted)\b)",
    re.I,
)
_AND_OR_SPLIT_RE = re.compile(r"\s+\b(AND|OR)\b\s+", re.I)

_TECH_KEYWORD_MAP: list[tuple[re.Pattern[str], str, RequirementCategory, str | None]] = [
    (re.compile(r"\b(rated\s+flow|flow\s+rate|capacity|rated\s+capacity|volumetric\s+capacity)\b", re.I), "rated_flow", RequirementCategory.HYDRAULIC, "m^3/h"),
    (re.compile(r"\b(min(?:imum)?\s+(?:continuous\s+)?(?:stable\s+)?flow|mcsf)\b", re.I), "minimum_flow", RequirementCategory.HYDRAULIC, "m^3/h"),
    (re.compile(r"\b(max(?:imum)?\s+flow|runout\s+flow)\b", re.I), "maximum_flow", RequirementCategory.HYDRAULIC, "m^3/h"),
    (re.compile(r"\b(total\s+dynamic\s+head|tdh|differential\s+head|total\s+differential\s+lift|differential\s+lift|rated\s+head|pump\s+head)\b", re.I), "differential_head", RequirementCategory.HYDRAULIC, "m"),
    (re.compile(r"\b(npsha|npsh\s+available|available\s+npsh)\b", re.I), "npsha", RequirementCategory.HYDRAULIC, "m"),
    (re.compile(r"\b(npshr|npsh3|npsh\s+required)\b", re.I), "npshr_limit", RequirementCategory.HYDRAULIC, "m"),
    (re.compile(r"\b(design\s+pressure|mawp|working\s+pressure|casing\s+pressure)\b", re.I), "design_pressure", RequirementCategory.HYDRAULIC, "barg"),
    (re.compile(r"\b(suction\s+(?:head|pressure))\b", re.I), "suction_head", RequirementCategory.HYDRAULIC, "m"),
    (re.compile(r"\b(discharge\s+(?:head|pressure))\b", re.I), "discharge_head", RequirementCategory.HYDRAULIC, "m"),
    (re.compile(r"\b(differential\s+pressure|delta\s*p)\b", re.I), "differential_pressure", RequirementCategory.HYDRAULIC, "bar"),
    (re.compile(r"\b(?:(?:pump|hydraulic|guaranteed|rated)\s+)?efficiency\b(?!\s+class)", re.I), "efficiency", RequirementCategory.HYDRAULIC, "%"),
    (re.compile(r"\b(rotational\s+speed|rated\s+speed|rpm|speed)\b", re.I), "rotational_speed", RequirementCategory.HYDRAULIC, "RPM"),
    (re.compile(r"\b(pumped\s+fluid|fluid\s+handled|liquid|medium)\b", re.I), "fluid_type", RequirementCategory.FLUID_PROPERTIES, None),
    (re.compile(r"\b(pumping\s+temperature|operating\s+temperature|fluid\s+temperature|design\s+temperature)\b", re.I), "pumping_temperature", RequirementCategory.FLUID_PROPERTIES, "degC"),
    (re.compile(r"\b(specific\s+gravity|density|sg)\b", re.I), "fluid_density", RequirementCategory.FLUID_PROPERTIES, "kg/m^3"),
    (re.compile(r"\b(viscosity)\b", re.I), "viscosity", RequirementCategory.FLUID_PROPERTIES, "cP"),
    (re.compile(r"\b(ph)\b", re.I), "fluid_ph", RequirementCategory.FLUID_PROPERTIES, None),
    (re.compile(r"\b(solids\s+concentration|suspended\s+solids|tss)\b", re.I), "solids_concentration", RequirementCategory.FLUID_PROPERTIES, "ppm"),
    (re.compile(r"\b(particle\s+size|max\s+solid\s+size)\b", re.I), "particle_size", RequirementCategory.FLUID_PROPERTIES, "mm"),
    (re.compile(r"\b(casing\s+(?:moc|material))\b", re.I), "casing_material", RequirementCategory.MATERIALS, None),
    (re.compile(r"\b(impeller\s+(?:moc|material))\b", re.I), "impeller_material", RequirementCategory.MATERIALS, None),
    (re.compile(r"\b(shaft\s+(?:moc|material))\b", re.I), "shaft_material", RequirementCategory.MATERIALS, None),
    (re.compile(r"\b(wetted\s+(?:components?|parts?|material))\b", re.I), "wetted_material", RequirementCategory.MATERIALS, None),
    (re.compile(r"\b(mechanical\s+seal|seal\s+type|api\s+plan|gland\s+packing)\b", re.I), "seal_type", RequirementCategory.SEALING_AUXILIARIES, None),
    (re.compile(r"\b(bearing(?:s|\s+life|\s+requirements?)?)\b", re.I), "bearing_requirements", RequirementCategory.MECHANICAL, None),
    (re.compile(r"\b(nozzle|flange|connection\s+size)\b", re.I), "connection_sizes", RequirementCategory.MECHANICAL, "mm"),
    (re.compile(r"\b(lubrication|oil\s+mist)\b", re.I), "lubrication", RequirementCategory.SEALING_AUXILIARIES, None),
    (re.compile(r"\b((?:driver\s+)?motor\s+(?:output|power|rating)|driver\s+(?:shaft\s+)?(?:power|rating))\b", re.I), "motor_power", RequirementCategory.DRIVER_ELECTRICAL, "kW"),
    (re.compile(r"\b(voltage|supply\s+voltage)\b", re.I), "motor_voltage", RequirementCategory.DRIVER_ELECTRICAL, "V"),
    (re.compile(r"\b(frequency|hz)\b", re.I), "motor_frequency", RequirementCategory.DRIVER_ELECTRICAL, "Hz"),
    (re.compile(r"\b(insulation\s+class)\b", re.I), "insulation_class", RequirementCategory.DRIVER_ELECTRICAL, None),
    (re.compile(r"\b(ip\s*\d{2}|ingress\s+protection|enclosure)\b", re.I), "ip_protection", RequirementCategory.DRIVER_ELECTRICAL, None),
    (re.compile(r"\b(ie[2345]|efficiency\s+class)\b", re.I), "motor_efficiency_class", RequirementCategory.DRIVER_ELECTRICAL, None),
    (re.compile(r"\b(vfd|vsd|soft\s+starter|dol|starting\s+method|drive\s+type)\b", re.I), "starting_method", RequirementCategory.DRIVER_ELECTRICAL, None),
    (re.compile(r"^\s*motor\s*$", re.I), "motor_power", RequirementCategory.DRIVER_ELECTRICAL, "kW"),
    (re.compile(r"\b(api\s*610|iso\s*5199|iso\s*2858|hi\s+standard|design\s+standard)\b", re.I), "design_standard", RequirementCategory.TESTING_INSPECTION, None),
    (re.compile(r"\b(performance\s+test(?:ing)?|witnessed\s+test(?:ing)?|npsh\s+test)\b", re.I), "performance_testing", RequirementCategory.TESTING_INSPECTION, None),
    (re.compile(r"\b(hydrostatic\s+test(?:ing)?|hydrotest)\b", re.I), "hydrostatic_testing", RequirementCategory.TESTING_INSPECTION, None),
    (re.compile(r"\b(noise|sound\s+pressure)\b", re.I), "noise_limit", RequirementCategory.UNUSUAL_BESPOKE, "dBA"),
    (re.compile(r"\b(vibration)\b", re.I), "vibration_limit", RequirementCategory.UNUSUAL_BESPOKE, "mm/s"),
    (re.compile(r"\b(altitude|elevation)\b", re.I), "site_altitude", RequirementCategory.UNUSUAL_BESPOKE, "m"),
    (re.compile(r"\b(ambient\s+temp(?:erature)?)\b", re.I), "ambient_temperature", RequirementCategory.UNUSUAL_BESPOKE, "degC"),
    (re.compile(r"\b(atex|iecex|zone\s*[012]|hazardous\s+area|explosion\s+proof)\b", re.I), "hazardous_area", RequirementCategory.UNUSUAL_BESPOKE, None),
    (re.compile(r"\b(approved\s+vendors?|manufacturer\s+restriction)\b", re.I), "approved_vendors", RequirementCategory.UNUSUAL_BESPOKE, None),
]

_COMMERCIAL_RULES: list[tuple[re.Pattern[str], CommercialCategory, str]] = [
    (re.compile(r"\b(emd\s+exemption|exempt\s+from\s+(?:emd|bid\s+security)|msme)\b", re.I), CommercialCategory.BID_BOND_EMD, "EMD exemption rule"),
    (re.compile(r"\b(earnest\s+money|emd|bid\s+(?:bond|security))\b", re.I), CommercialCategory.BID_BOND_EMD, "Bid security / EMD requirement"),
    (re.compile(r"\b(performance\s+(?:bank\s+guarantee|security|bond)|pbg)\b", re.I), CommercialCategory.PERFORMANCE_SECURITY, "Performance guarantee / PBG"),
    (re.compile(r"\b(average\s+annual\s+turnover|financial\s+capacity|bid(?:ding)?\s+capacity|net\s+worth|solvency)\b", re.I), CommercialCategory.FINANCIAL_ELIGIBILITY, "Financial eligibility criteria"),
    (re.compile(r"\b(similar\s+(?:work|project|experience)|oem\s+experience|past\s+performance|supplied\s+at\s+least)\b", re.I), CommercialCategory.TECHNICAL_EXPERIENCE, "Technical / OEM experience requirement"),
    (re.compile(r"\b(liquidated\s+damages|ld\s+@|delay\s+penalty)\b", re.I), CommercialCategory.LIQUIDATED_DAMAGES, "Liquidated damages"),
    (re.compile(r"\b(penalt(?:y|ies)|forfeiture|blacklisting)\b", re.I), CommercialCategory.PENALTIES_TERMINATION, "Penalties and sanctions"),
    (re.compile(r"\b(warranty|defect\s+liability|guarantee\s+period)\b", re.I), CommercialCategory.WARRANTY_DEFECT_LIABILITY, "Warranty / defect liability period"),
    (re.compile(r"\b(payment\s+terms|milestone\s+payment|letter\s+of\s+credit|within\s+\d+\s+days\s+of\s+invoice)\b", re.I), CommercialCategory.PAYMENT_TERMS, "Payment terms"),
    (re.compile(r"\b(delivery\s+(?:period|schedule|lead\s+time)|completion\s+period|weeks\s+from\s+po)\b", re.I), CommercialCategory.DELIVERY_SCHEDULE, "Delivery schedule"),
    (re.compile(r"\b(bid\s+submission\s+deadline|due\s+date|closing\s+date|bid\s+opening|tender\s+fee)\b", re.I), CommercialCategory.VALIDITY_PERIOD, "Tender deadline, fee, or bid opening"),
    (re.compile(r"\b(bid\s+validity|valid\s+for\s+\d+\s+days)\b", re.I), CommercialCategory.VALIDITY_PERIOD, "Bid validity period"),
    (re.compile(r"\b(joint\s+venture|consortium)\b", re.I), CommercialCategory.JOINT_VENTURE_CONSORTIUM, "Joint venture / consortium terms"),
    (re.compile(r"\b(local\s+content|make\s+in\s+|domestic\s+preference)\b", re.I), CommercialCategory.LOCAL_CONTENT, "Local content preference"),
    (re.compile(r"\b(site\s+visit|pre[-\s]?bid\s+meeting|inspection\s+cost|third[-\s]?party\s+inspection|tpi\s+charges)\b", re.I), CommercialCategory.EVALUATION_CRITERIA, "Site visit, TPI cost, or evaluation obligation"),
    (re.compile(r"\b(manufacturer\s+authorization|maf|iso\s*9001\s+certificate|submission\s+format|sealed\s+envelope|deviation|rejection)\b", re.I), CommercialCategory.ARBITRARY_CUSTOM, "Mandatory documentation, submission, or deviation rule"),
]


@dataclass(slots=True)
class DeterministicExtractionOutput:
    technical_requirements: list[TechnicalRequirementIR] = field(default_factory=list)
    commercial_conditions: list[CommercialConditionModel] = field(default_factory=list)
    task_audits: list[ExtractionTaskAudit] = field(default_factory=list)


def _slugify_param(raw_label: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", raw_label.strip().lower()).strip("_")
    return slug[:80] or "custom_parameter"


def _make_evidence(
    frag: CanonicalFragment,
    *,
    excerpt: str,
    method: ExtractionMethod,
    support_kind: EvidenceSupportKind,
    authority_rank: int,
    pump_tag_hint: str | None,
) -> EvidenceRef:
    clean_excerpt = excerpt.strip() or frag.original_text[:200]
    idx = frag.original_text.find(clean_excerpt)
    span_start = max(0, idx)
    span_end = span_start + len(clean_excerpt)
    context_refs: list[RelevantContextRef] = []
    if frag.associated_table_headers:
        context_refs.append(
            RelevantContextRef(
                context_kind="table_header",
                fragment_id=frag.fragment_id,
                document_id=frag.document_id,
                summary_text="; ".join(frag.associated_table_headers),
            )
        )
    if frag.heading_hierarchy:
        context_refs.append(
            RelevantContextRef(
                context_kind="section_heading",
                fragment_id=frag.fragment_id,
                document_id=frag.document_id,
                summary_text=" > ".join(frag.heading_hierarchy),
            )
        )
    return EvidenceRef(
        evidence_id=str(uuid.uuid4()),
        source_fragment_id=frag.fragment_id,
        document_id=frag.document_id,
        coordinate=DocumentCoordinate(
            document_id=frag.document_id,
            page_number=frag.page_number,
            sheet_name=frag.sheet_name,
            cell_range=frag.cell_range,
            bbox=frag.bbox,
            text_span=TextSpanOffset(char_start=span_start, char_end=span_end),
            section_path=" > ".join(frag.heading_hierarchy) if frag.heading_hierarchy else None,
            clause_ref=frag.clause_ref,
        ),
        text_span=TextSpanOffset(char_start=span_start, char_end=span_end),
        exact_supporting_text=clean_excerpt,
        bbox=frag.bbox,
        extraction_method=method,
        support_kind=support_kind,
        source_content_hash=frag.content_hash,
        relevant_context_refs=context_refs,
        entity_binding_verified=bool(pump_tag_hint),
        entity_binding_rationale=(
            f"Explicitly scoped to {pump_tag_hint} in fragment/context."
            if pump_tag_hint
            else "Project/section scope; awaiting entity cross-check."
        ),
        authority_rank=authority_rank,
        weight=1.0,
    )


def _match_technical_param(label_or_text: str, registry: ParameterRegistry) -> tuple[str, RequirementCategory, str | None, bool]:
    lowered = label_or_text.strip().lower()
    for pat, param_key, cat, canon_unit in _TECH_KEYWORD_MAP:
        if pat.search(lowered):
            return param_key, cat, canon_unit, False
    # Check existing registry aliases with word-boundary & specificity check so novel compound keys stay custom
    for entry in registry.list_all():
        canon_phrase = entry.canonical_name.replace("_", " ")
        if canon_phrase == lowered or any(a.lower() == lowered for a in entry.aliases):
            return entry.canonical_name, entry.category, entry.canonical_unit, not entry.is_core_pump_param
        for alias in entry.aliases:
            al = alias.lower()
            if len(al) >= 5 and re.search(rf"\b{re.escape(al)}\b", lowered) and len(al) / max(1, len(lowered)) >= 0.55:
                return entry.canonical_name, entry.category, entry.canonical_unit, not entry.is_core_pump_param
    return _slugify_param(label_or_text), RequirementCategory.UNUSUAL_BESPOKE, None, True


def _build_logic_tree(text: str, field_name: str, op: ComparisonOperator, val: str, unit: str | None) -> LogicalConditionNode | None:
    parts = [p.strip() for p in _AND_OR_SPLIT_RE.split(text) if p.strip()]
    if len(parts) < 3:
        return None
    connectors = [p.lower() for p in parts[1::2]]
    clauses = parts[0::2]
    if len(clauses) < 2:
        return None
    root_type = "or" if "or" in connectors and "and" not in connectors else "and"
    children = [
        LogicalConditionNode(
            node_type="predicate",
            field=field_name,
            operator=op,
            value=val if idx == 0 else clause,
            unit=unit if idx == 0 else None,
            raw_clause=clause[:200],
        )
        for idx, clause in enumerate(clauses)
    ]
    return LogicalConditionNode(node_type=root_type, children=children)


def _resolve_pump_scope(text: str, unit_pump_hint: str | None) -> str | None:
    sig = discover_candidates(text)
    if sig.equipment_tags:
        return sig.equipment_tags[0]
    if sig.pump_phrases:
        return sig.pump_phrases[0]
    return unit_pump_hint


def _target_family_for_unit(target_unit: str | None) -> str | None:
    if not target_unit:
        return None
    compact = re.sub(r"[\s_\-]+", "", target_unit.lower()).replace("^", "")
    entry = ENGINEERING_UNIT_MAP.get(compact) or ENGINEERING_UNIT_MAP.get(target_unit.lower())
    return entry[2] if entry else None


def _unit_matches_target_family(raw_unit: str | None, expected_family: str | None) -> bool:
    if not expected_family or not raw_unit:
        return True
    compact = re.sub(r"[\s_\-]+", "", raw_unit.lower()).replace("^", "")
    # Reject calendar durations and currencies when an engineering physical family is expected
    if compact in {"day", "days", "week", "weeks", "month", "months", "year", "years", "hr", "hrs", "hour", "hours", "rs", "inr", "usd", "eur", "gbp"}:
        return expected_family == "duration"
    entry = ENGINEERING_UNIT_MAP.get(compact) or ENGINEERING_UNIT_MAP.get(raw_unit.lower())
    if entry is None:
        return True
    return entry[2] == expected_family


_NON_PARAM_META_KEYS: set[str] = {
    "sr",
    "sl",
    "sl no",
    "sr no",
    "s no",
    "item",
    "item no",
    "item #",
    "row",
    "line no",
    "tag",
    "pump tag",
    "tag no",
    "tag nos",
    "tag numbers",
    "ds no",
    "equipment",
    "parameter",
    "particulars",
    "requirement",
    "description",
    "description of item",
    "reference",
    "ref ds cl",
    "ref",
    "original provision",
    "revised provision",
    "remarks",
    "approved makes",
    "make",
    "makes",
    "vendor",
    "tender no",
    "name of work",
    "activity",
    "date and time",
    "date",
    "unit",
    "rate",
    "rate rs",
    "amount",
    "amount rs",
    "to be filled by bidder",
    "note",
    "standard",
}

_QUALITATIVE_TEXT_PARAMS: set[str] = {
    "fluid_type",
    "fluid_characteristics",
    "pump_type",
    "driver_type",
    "suction_condition",
    "installation_location",
    "starting_method",
    "casing_material",
    "impeller_material",
    "shaft_material",
    "wetted_material",
    "seal_type",
    "bearing_requirements",
    "lubrication",
    "insulation_class",
    "ip_protection",
    "motor_efficiency_class",
    "design_standard",
    "performance_testing",
    "hydrostatic_testing",
    "approved_vendors",
    "hazardous_area",
}

_FLOW_UNITS = {
    "m3/h",
    "m³/h",
    "m3/hr",
    "l/s",
    "lps",
    "l/min",
    "lpm",
    "l/h",
    "l/hr",
    "lph",
    "gpm",
    "us gpm",
    "usgpm",
    "uk gpm",
    "imperial gpm",
    "igpm",
}
_HEAD_LEN_UNITS = {"m", "ft", "mm", "cm", "bar", "barg", "bara", "kpa", "mpa", "psi", "psig"}
_PARAM_ALLOWED_UNITS: dict[str, set[str]] = {
    "rated_flow": _FLOW_UNITS,
    "minimum_flow": _FLOW_UNITS,
    "maximum_flow": _FLOW_UNITS,
    "differential_head": _HEAD_LEN_UNITS,
    "operating_head_range": _HEAD_LEN_UNITS,
    "npsha": _HEAD_LEN_UNITS,
    "npshr_limit": _HEAD_LEN_UNITS,
    "suction_head": _HEAD_LEN_UNITS,
    "discharge_head": _HEAD_LEN_UNITS,
    "efficiency": {"%"},
    "motor_efficiency": {"%"},
    "motor_power": {"kw", "hp", "mw", "w"},
    "rotational_speed": {"rpm"},
    "motor_voltage": {"v", "kv"},
    "motor_frequency": {"hz"},
    "pumping_temperature": {"degc", "degf", "c", "f", "°c", "°f", "k"},
    "ambient_temperature": {"degc", "degf", "c", "f", "°c", "°f", "k"},
    "noise_limit": {"dba", "db(a)", "db"},
    "vibration_limit": {"mm/s", "um", "µm", "micron", "microns"},
}


def _is_unit_compatible(param_key: str, raw_unit: str | None) -> bool:
    if not raw_unit:
        return True
    allowed = _PARAM_ALLOWED_UNITS.get(param_key)
    if allowed is None:
        return True
    return raw_unit.strip().lower() in allowed


def _is_meta_chrome_key(key_clean: str) -> bool:
    slug = re.sub(r"[^a-z0-9]+", " ", key_clean.lower()).strip()
    if slug in _NON_PARAM_META_KEYS:
        return True
    if slug.startswith(("description ", "particulars ", "remarks ", "approved makes", "rate ", "amount ", "ref ", "to be filled by bidder", "no ")):
        return True
    if "date" in slug and re.search(r"\b(?:20\d{2}|19\d{2}|dept|doc|letter|memo|ref|tender|notice)\b", slug):
        return True
    return False


def _extract_from_key_value_or_table_pair(
    *,
    key_label: str,
    raw_val_part: str,
    full_sentence: str,
    frag: CanonicalFragment,
    tender_id: str,
    authority_rank: int,
    pump_scope: str | None,
    registry: ParameterRegistry,
    method: ExtractionMethod,
    support_kind: EvidenceSupportKind,
    in_driver_subsection: bool = False,
) -> TechnicalRequirementIR | None:
    key_clean = key_label.strip()
    val_clean = raw_val_part.strip()
    if (
        not key_clean
        or not val_clean
        or _is_meta_chrome_key(key_clean)
        or val_clean.lower() in {"-", "—", "–", "--", "---", "n/a", "na", "nil", "none", "tbd"}
        or len(key_clean) > 70
    ):
        return None
    if val_clean.startswith("<UNRESOLVED_FORMULA:"):
        return TechnicalRequirementIR(
            requirement_id=str(uuid.uuid4()),
            tender_id=tender_id,
            associated_pump_id=pump_scope,
            project_scope="pump" if pump_scope else "project_wide",
            category=RequirementCategory.UNUSUAL_BESPOKE,
            canonical_parameter_name=_slugify_param(key_clean),
            is_custom_unseen_parameter=True,
            original_wording=full_sentence,
            original_value=val_clean,
            value_type=ParameterValueType.TEXTUAL,
            evidence_references=[
                _make_evidence(
                    frag,
                    excerpt=full_sentence[:240],
                    method=method,
                    support_kind=support_kind,
                    authority_rank=authority_rank,
                    pump_tag_hint=pump_scope,
                )
            ],
            resolution_status=ResolutionStatus.UNRESOLVED,
            semantic_fingerprint=hashlib.sha256(f"{key_clean}|{val_clean}".encode()).hexdigest(),
        )

    param_key, category, target_unit, is_custom = _match_technical_param(key_clean, registry)
    if re.search(r"\b(?:liquid\s+characteristics|fluid\s+characteristics|fluid\s+properties)\b", key_clean, re.I):
        param_key = "fluid_characteristics"
        category = RequirementCategory.FLUID_PROPERTIES
        target_unit = None
        is_custom = False
    elif re.search(r"\b(?:moc|material)\b", key_clean, re.I):
        param_key = _slugify_param(key_clean) if param_key == "fluid_type" else param_key
        category = RequirementCategory.MATERIALS
        target_unit = None
    elif re.search(r"\b(?:operating\s+head\s+range|tdh\s+range)\b", key_clean, re.I):
        param_key = "operating_head_range"
        category = RequirementCategory.HYDRAULIC
        target_unit = "m"
        is_custom = False
    elif re.search(r"\b(?:rated\s+total\s+head|rated\s+head|total\s+dynamic\s+head|tdh)\b", key_clean, re.I):
        param_key = "differential_head"
        category = RequirementCategory.HYDRAULIC
        target_unit = "m"
        is_custom = False
    elif param_key == "efficiency" and (
        in_driver_subsection
        or re.search(r"\b(?:motor|driver)\b", key_clean, re.I)
        or re.search(r"\bIE[2345]\b", val_clean, re.I)
    ):
        if re.search(r"\bIE[2345]\b", val_clean, re.I):
            param_key = "motor_efficiency_class"
            category = RequirementCategory.DRIVER_ELECTRICAL
            target_unit = None
        else:
            param_key = "motor_efficiency"
            category = RequirementCategory.DRIVER_ELECTRICAL
            target_unit = "%"
        is_custom = False

    if is_custom:
        registry.register_custom_parameter(param_key, category=category)

    mod_info = detect_modality_and_observation(full_sentence)
    is_lab_observation = bool(
        re.search(r"\b(?:date\s+of\s+sampling|sampling\s+point|lab\s+report|month\s*:)\b", full_sentence, re.I)
    )
    eff_modality = (
        RequirementModality.INFORMATIONAL
        if (mod_info.is_environmental_observation or is_lab_observation)
        else mod_info.modality
    )
    # Scan ONLY the value portion for numeric values so header numbers (e.g. "100% / 75% load (%)") never leak
    signals = discover_candidates(val_clean)

    # Inherit minimum/maximum operator from the key label when the value itself omits >= / <=
    def _apply_key_op(base_op: ComparisonOperator) -> ComparisonOperator:
        if base_op != ComparisonOperator.EQ:
            return base_op
        kl = key_clean.lower()
        vl = val_clean.lower()
        if re.search(r"\b(minimum|min\.?|at\s+least|not\s+less\s+than)\b", kl) or re.search(
            r"\b(minimum|min\.?|at\s+least|not\s+less\s+than)\b", vl
        ):
            return ComparisonOperator.GTE
        if re.search(r"\b(maximum|max\.?|not\s+to\s+exceed|not\s+exceeding|up\s+to)\b", kl) or re.search(
            r"\b(maximum|max\.?|not\s+to\s+exceed|not\s+exceeding|up\s+to)\b", vl
        ):
            return ComparisonOperator.LTE
        return base_op

    if param_key not in _QUALITATIVE_TEXT_PARAMS and signals.ranges:
        rng = signals.ranges[0]
        if _is_unit_compatible(param_key, rng.raw_unit):
            lo_norm = normalize_measurement(rng.lower_str or "", rng.raw_unit, preferred_target_unit=target_unit)
            hi_norm = normalize_measurement(rng.upper_str or "", rng.raw_unit, preferred_target_unit=target_unit)
            return TechnicalRequirementIR(
                requirement_id=str(uuid.uuid4()),
                tender_id=tender_id,
                associated_pump_id=pump_scope,
                project_scope="pump" if pump_scope else "project_wide",
                category=category,
                canonical_parameter_name=param_key,
                is_custom_unseen_parameter=is_custom,
                original_wording=full_sentence,
                original_value=rng.raw_value,
                original_unit=rng.raw_unit,
                normalized_value=f"{lo_norm.normalized_decimal} - {hi_norm.normalized_decimal}",
                normalized_unit=lo_norm.normalized_unit,
                value_type=ParameterValueType.RANGE,
                comparison_operator=ComparisonOperator.BETWEEN,
                lower_bound=lo_norm.normalized_decimal,
                upper_bound=hi_norm.normalized_decimal,
                modality=eff_modality,
                exceptions=mod_info.exceptions,
                evidence_references=[
                    _make_evidence(
                        frag,
                        excerpt=full_sentence[:240],
                        method=method,
                        support_kind=support_kind,
                        authority_rank=authority_rank,
                        pump_tag_hint=pump_scope,
                    )
                ],
                resolution_status=ResolutionStatus.STATED,
                semantic_fingerprint=hashlib.sha256(f"{pump_scope}|{param_key}|{rng.raw_value}".encode()).hexdigest(),
            )

    if param_key not in _QUALITATIVE_TEXT_PARAMS and signals.scalars:
        sc = next((s for s in signals.scalars if _is_unit_compatible(param_key, s.raw_unit)), None)
        if sc is not None:
            norm = normalize_measurement(sc.raw_value, sc.raw_unit, preferred_target_unit=target_unit)
            eff_op = _apply_key_op(sc.operator)
            return TechnicalRequirementIR(
                requirement_id=str(uuid.uuid4()),
                tender_id=tender_id,
                associated_pump_id=pump_scope,
                project_scope="pump" if pump_scope else "project_wide",
                category=category,
                canonical_parameter_name=param_key,
                is_custom_unseen_parameter=is_custom,
                original_wording=full_sentence,
                original_value=sc.raw_value,
                original_unit=sc.raw_unit,
                normalized_value=norm.normalized_decimal,
                normalized_unit=norm.normalized_unit,
                value_type=ParameterValueType.SCALAR,
                comparison_operator=eff_op,
                modality=eff_modality,
                exceptions=mod_info.exceptions,
                evidence_references=[
                    _make_evidence(
                        frag,
                        excerpt=full_sentence[:240],
                        method=method,
                        support_kind=support_kind,
                        authority_rank=authority_rank,
                        pump_tag_hint=pump_scope,
                    )
                ],
                resolution_status=ResolutionStatus.STATED,
                semantic_fingerprint=hashlib.sha256(f"{pump_scope}|{param_key}|{norm.normalized_decimal}".encode()).hexdigest(),
            )

    return TechnicalRequirementIR(
        requirement_id=str(uuid.uuid4()),
        tender_id=tender_id,
        associated_pump_id=pump_scope,
        project_scope="pump" if pump_scope else "project_wide",
        category=category,
        canonical_parameter_name=param_key,
        is_custom_unseen_parameter=is_custom,
        original_wording=full_sentence,
        original_value=val_clean,
        normalized_value=val_clean,
        value_type=ParameterValueType.TEXTUAL,
        comparison_operator=ComparisonOperator.EQ,
        modality=RequirementModality.INFORMATIONAL if mod_info.is_environmental_observation else mod_info.modality,
        exceptions=mod_info.exceptions,
        evidence_references=[
            _make_evidence(
                frag,
                excerpt=full_sentence[:240],
                method=method,
                support_kind=support_kind,
                authority_rank=authority_rank,
                pump_tag_hint=pump_scope,
            )
        ],
        resolution_status=ResolutionStatus.STATED,
        semantic_fingerprint=hashlib.sha256(f"{pump_scope}|{param_key}|{val_clean}".encode()).hexdigest(),
    )


def _extract_commercial_sentence(
    *,
    sentence: str,
    frag: CanonicalFragment,
    tender_id: str,
    authority_rank: int,
) -> CommercialConditionModel | None:
    matched_cat: CommercialCategory | None = None
    matched_reason = ""
    for pat, cat, desc in _COMMERCIAL_RULES:
        if pat.search(sentence):
            matched_cat = cat
            matched_reason = desc
            break
    schedule = match_schedule_label(sentence)
    if matched_cat is None and schedule:
        matched_cat = CommercialCategory.ARBITRARY_CUSTOM
        matched_reason = schedule[1]
    if matched_cat is None:
        return None

    signals: CandidateSignals = discover_candidates(sentence)
    crit = assess_commercial_criticality(sentence, matched_cat.value)
    mod_info = detect_modality_and_observation(sentence)

    threshold_str: str | None = None
    unit_str: str | None = None
    op = ComparisonOperator.NONE
    norm_dec = None
    norm_unit: str | None = None

    if signals.currencies:
        amt, cur = signals.currencies[0]
        threshold_str = amt
        unit_str = cur
        op = ComparisonOperator.GTE if re.search(r"\b(min|at\s+least|>=)\b", sentence, re.I) else ComparisonOperator.EQ
        norm = normalize_measurement(amt, cur)
        norm_dec = norm.normalized_decimal
        norm_unit = norm.normalized_unit
    elif signals.scalars:
        sc = signals.scalars[0]
        threshold_str = sc.raw_value
        unit_str = sc.raw_unit
        op = sc.operator
        norm = normalize_measurement(sc.raw_value, sc.raw_unit)
        norm_dec = norm.normalized_decimal
        norm_unit = norm.normalized_unit

    consequence = None
    cons_match = re.search(
        r"(?i)\b(summarily\s+rejected|liable\s+for\s+rejection|disqualif\w*|forfeit\w*[^.;]*|penalty\s+of\s+[^.;]*)\b",
        sentence,
    )
    if cons_match:
        consequence = cons_match.group(0).strip()

    logic_tree = _build_logic_tree(
        sentence,
        matched_cat.value,
        op,
        threshold_str or sentence[:60],
        unit_str,
    )
    return CommercialConditionModel(
        condition_id=str(uuid.uuid4()),
        tender_id=tender_id,
        category=matched_cat,
        custom_category_label=matched_reason if matched_cat == CommercialCategory.ARBITRARY_CUSTOM else None,
        original_obligation=sentence.strip(),
        responsible_party="Purchaser / Owner" if re.search(r"\b(purchaser|owner|client)\s+shall\b", sentence, re.I) else "Bidder / Contractor",
        required_action=sentence.strip()[:220],
        threshold=norm_dec if norm_dec is not None else threshold_str,
        operator=op,
        measurement_unit=unit_str,
        normalized_threshold=norm_dec,
        normalized_unit=norm_unit,
        deadline=signals.dates[0] if signals.dates else None,
        exceptions=mod_info.exceptions,
        consequence_of_noncompliance=consequence,
        criticality=crit.criticality,
        criticality_reason=f"[{crit.criticality_basis}] {crit.reason}",
        logical_condition_tree=logic_tree,
        evidence=[
            _make_evidence(
                frag,
                excerpt=sentence.strip()[:240],
                method=ExtractionMethod.RULES_DETERMINISTIC,
                support_kind=EvidenceSupportKind.EXACT_SOURCE_MATCH,
                authority_rank=authority_rank,
                pump_tag_hint=None,
            )
        ],
        resolution_status=ResolutionStatus.STATED,
    )


def run_deterministic_extraction(
    units: list[ContextUnit],
    *,
    tender_id: str,
    registry: ParameterRegistry,
) -> DeterministicExtractionOutput:
    """Execute rules-first extraction across structured tables, KV lines, drawings, and text clauses."""
    out = DeterministicExtractionOutput()

    for unit in units:
        unit_pump_hint: str | None = None
        unit_text = "\n".join(f.original_text for f in unit.fragments)
        unit_signals = discover_candidates(unit_text)
        if unit_signals.equipment_tags:
            unit_pump_hint = unit_signals.equipment_tags[0]
        elif unit_signals.pump_phrases:
            unit_pump_hint = unit_signals.pump_phrases[0]

        unit_extracted_count = 0
        unit_mode = "deterministic_rules"
        unexplained_obligation_frags: list[str] = []
        in_driver_subsection = False

        for frag in unit.fragments:
            if frag.disposition_status in {FragmentDisposition.SUPERSEDED, FragmentDisposition.DUPLICATE}:
                continue
            if frag.original_text.startswith("[UNREADABLE_"):
                continue

            frag_before_count = unit_extracted_count
            frag_scope = _resolve_pump_scope(frag.original_text, unit_pump_hint)

            # Reset/track datasheet DRIVER subsection cleanly across rows
            if re.search(r"\b(?:DATA\s*SHEET\s*DS-|DS\s*No\.?:)\b", frag.original_text, re.I):
                in_driver_subsection = False

            # 1. Table rows ("Col: val | Col2: val2")
            if frag.fragment_type == FragmentType.TABLE_ROW:
                mention_cls = classify_equipment_mention(frag)
                if mention_cls.mention_class == EquipmentMentionClass.NON_PUMP_EQUIPMENT:
                    continue
                unit_mode = "deterministic_table"
                pairs = [p.strip() for p in frag.original_text.split("|") if ":" in p]
                col_map: dict[str, str] = {}
                ordered_pairs: list[tuple[str, str]] = []
                for pair in pairs:
                    k, v = pair.split(":", 1)
                    col_map[k.strip().lower().rstrip(".")] = v.strip()
                    ordered_pairs.append((k, v))

                # Skip tabular corrigendum amendment rows here; parse_amendment_instructions handles them surgically
                if (
                    ("original provision" in col_map and "revised provision" in col_map)
                    or ("existing provision" in col_map and "revised provision" in col_map)
                ):
                    continue

                # Detect datasheet-style key/value row ("Parameter: Efficiency | Requirement: >= 94.5%")
                key_col_val = next(
                    (
                        col_map[ck]
                        for ck in ("parameter", "particulars", "property", "attribute", "characteristic")
                        if col_map.get(ck)
                    ),
                    None,
                )
                val_col_val = next(
                    (
                        col_map[vk]
                        for vk in ("requirement", "description", "specified value", "specified", "value", "specification")
                        if col_map.get(vk)
                    ),
                    None,
                )
                if key_col_val and val_col_val is None:
                    # Section divider row like "Sr.: 21 | Parameter: DRIVER" or header-only GTP line without bidder value
                    if key_col_val.strip().lower() in {"driver", "motor", "motor details", "driver details"}:
                        in_driver_subsection = True
                    elif key_col_val.strip().lower() in {"pump", "pump details", "hydraulic", "hydraulics"}:
                        in_driver_subsection = False
                    continue

                schedule_activity = col_map.get("activity") or col_map.get("milestone") or key_col_val
                if schedule_activity and match_schedule_label(schedule_activity):
                    schedule = _extract_commercial_sentence(
                        sentence=frag.original_text, frag=frag, tender_id=tender_id,
                        authority_rank=unit.authority_rank,
                    )
                    if schedule:
                        out.commercial_conditions.append(schedule)
                        unit_extracted_count += 1
                        continue

                if key_col_val and val_col_val:
                    req = _extract_from_key_value_or_table_pair(
                        key_label=key_col_val,
                        raw_val_part=val_col_val,
                        full_sentence=frag.original_text,
                        frag=frag,
                        tender_id=tender_id,
                        authority_rank=unit.authority_rank,
                        pump_scope=frag_scope,
                        registry=registry,
                        method=ExtractionMethod.TABLE_STRUCTURE,
                        support_kind=EvidenceSupportKind.TABLE_HEADER_CONTEXT,
                        in_driver_subsection=in_driver_subsection,
                    )
                    if req:
                        out.technical_requirements.append(req)
                        unit_extracted_count += 1
                    continue

                for k, v in ordered_pairs:
                    if k.strip().lower().rstrip(".") in {
                        "tag",
                        "pump tag",
                        "item",
                        "item no",
                        "item #",
                        "sl no",
                        "sl",
                        "s.no",
                        "sr no",
                        "sr",
                        "row",
                        "line no",
                    } or _is_meta_chrome_key(k):
                        continue
                    req = _extract_from_key_value_or_table_pair(
                        key_label=k,
                        raw_val_part=v,
                        full_sentence=frag.original_text,
                        frag=frag,
                        tender_id=tender_id,
                        authority_rank=unit.authority_rank,
                        pump_scope=frag_scope,
                        registry=registry,
                        method=ExtractionMethod.TABLE_STRUCTURE,
                        support_kind=EvidenceSupportKind.TABLE_HEADER_CONTEXT,
                        in_driver_subsection=in_driver_subsection,
                    )
                    if req:
                        out.technical_requirements.append(req)
                        unit_extracted_count += 1
                continue

            # 2. Drawing callouts / spatial nodes
            if frag.fragment_type in {FragmentType.CALLOUT, FragmentType.TITLE_BLOCK, FragmentType.DIMENSION_LABEL}:
                unit_mode = "deterministic_drawing"
                sigs = discover_candidates(frag.original_text)
                for sc in sigs.scalars:
                    param_key, cat, target_unit, is_custom = _match_technical_param(frag.original_text, registry)
                    norm = normalize_measurement(sc.raw_value, sc.raw_unit, preferred_target_unit=target_unit)
                    out.technical_requirements.append(
                        TechnicalRequirementIR(
                            requirement_id=str(uuid.uuid4()),
                            tender_id=tender_id,
                            associated_pump_id=frag_scope,
                            project_scope="pump" if frag_scope else "project_wide",
                            category=cat,
                            canonical_parameter_name=param_key,
                            is_custom_unseen_parameter=is_custom,
                            original_wording=frag.original_text,
                            original_value=sc.raw_value,
                            original_unit=sc.raw_unit,
                            normalized_value=norm.normalized_decimal,
                            normalized_unit=norm.normalized_unit,
                            value_type=ParameterValueType.SCALAR,
                            comparison_operator=sc.operator,
                            evidence_references=[
                                _make_evidence(
                                    frag,
                                    excerpt=frag.original_text[:240],
                                    method=ExtractionMethod.OCR_CALLOUT,
                                    support_kind=EvidenceSupportKind.DRAWING_CALLOUT,
                                    authority_rank=unit.authority_rank,
                                    pump_tag_hint=frag_scope,
                                )
                            ],
                            resolution_status=ResolutionStatus.STATED,
                            semantic_fingerprint=hashlib.sha256(
                                f"{frag_scope}|{param_key}|{norm.normalized_decimal}".encode()
                            ).hexdigest(),
                        )
                    )
                    unit_extracted_count += 1
                continue

            # 3. Line-by-line key-value pairs and sentence-level rules (preserve PDF soft wraps before OR/AND)
            unwrapped_text = re.sub(r"\n+(?=(?:OR|AND|alternatively|each)\b)", " ", frag.original_text)
            narrative_lines = [
                seg.strip()
                for raw_line in unwrapped_text.splitlines()
                for seg in re.split(r"\s+\|\s+", raw_line)
                if seg.strip()
            ]
            for line in narrative_lines:
                if _SURGICAL_AMENDMENT_TEXT_RE.search(line):
                    continue
                eval_line = _CLAUSE_PREFIX_RE.sub("", line).strip() or line
                kv = _KV_LINE_RE.match(eval_line)
                known_kv_param = False
                if kv is not None:
                    _pk, _cat, _cu, is_cust = _match_technical_param(kv.group(1), registry)
                    known_kv_param = not is_cust
                is_true_kv = (
                    kv is not None
                    and not re.match(r"^\d+(\.\d+)*$", kv.group(1).strip())
                    and (len(kv.group(1).split()) <= 5 or known_kv_param)
                    and len(kv.group(2).split()) <= 10
                    and not re.search(r"\b(shall|must|contractor|vendor|bidder|unless)\b", kv.group(2), re.I)
                )
                if is_true_kv and kv is not None:
                    k_str, v_str = kv.group(1), kv.group(2).rstrip(".")
                    # Check if commercial line first
                    comm = _extract_commercial_sentence(
                        sentence=line,
                        frag=frag,
                        tender_id=tender_id,
                        authority_rank=unit.authority_rank,
                    )
                    if comm:
                        out.commercial_conditions.append(comm)
                        unit_extracted_count += 1
                    else:
                        req = _extract_from_key_value_or_table_pair(
                            key_label=k_str,
                            raw_val_part=v_str,
                            full_sentence=line,
                            frag=frag,
                            tender_id=tender_id,
                            authority_rank=unit.authority_rank,
                            pump_scope=frag_scope,
                            registry=registry,
                            method=ExtractionMethod.RULES_DETERMINISTIC,
                            support_kind=EvidenceSupportKind.EXACT_SOURCE_MATCH,
                        )
                        if req:
                            out.technical_requirements.append(req)
                            unit_extracted_count += 1
                    continue

                for sentence in re.split(r"(?<=[.;])\s+", line):
                    sent = sentence.strip()
                    if len(sent) < 8:
                        continue
                    comm = _extract_commercial_sentence(
                        sentence=sent,
                        frag=frag,
                        tender_id=tender_id,
                        authority_rank=unit.authority_rank,
                    )
                    if comm:
                        out.commercial_conditions.append(comm)
                        unit_extracted_count += 1

                    # Narrative technical keyword + numeric/unit discovery across all clauses in sentence
                    seen_sent_params: set[str] = set()
                    for pat, param_key, cat, target_unit in _TECH_KEYWORD_MAP:
                        if param_key in seen_sent_params:
                            continue
                        kw_match = pat.search(sent)
                        if not kw_match:
                            continue
                        local_window = sent[kw_match.start() : min(len(sent), kw_match.end() + 90)]
                        sigs = discover_candidates(local_window)
                        expected_fam = _target_family_for_unit(target_unit)
                        matched_ranges = [
                            r
                            for r in sigs.ranges
                            if _unit_matches_target_family(r.raw_unit, expected_fam)
                            and _is_unit_compatible(param_key, r.raw_unit)
                        ]
                        matched_scalars = [
                            s
                            for s in sigs.scalars
                            if _unit_matches_target_family(s.raw_unit, expected_fam)
                            and _is_unit_compatible(param_key, s.raw_unit)
                        ]
                        mod_info = detect_modality_and_observation(sent)
                        is_lab_observation = bool(
                            re.search(r"\b(?:date\s+of\s+sampling|sampling\s+point|lab\s+report|month\s*:)\b", sent, re.I)
                        )
                        eff_modality = (
                            RequirementModality.INFORMATIONAL
                            if (mod_info.is_environmental_observation or is_lab_observation)
                            else mod_info.modality
                        )
                        if matched_ranges:
                            rng = matched_ranges[0]
                            lo_n = normalize_measurement(rng.lower_str or "", rng.raw_unit, preferred_target_unit=target_unit)
                            hi_n = normalize_measurement(rng.upper_str or "", rng.raw_unit, preferred_target_unit=target_unit)
                            seen_sent_params.add(param_key)
                            out.technical_requirements.append(
                                TechnicalRequirementIR(
                                    requirement_id=str(uuid.uuid4()),
                                    tender_id=tender_id,
                                    associated_pump_id=frag_scope,
                                    project_scope="pump" if frag_scope else "project_wide",
                                    category=cat,
                                    canonical_parameter_name=param_key,
                                    original_wording=sent,
                                    original_value=rng.raw_value,
                                    original_unit=rng.raw_unit,
                                    normalized_value=f"{lo_n.normalized_decimal} - {hi_n.normalized_decimal}",
                                    normalized_unit=lo_n.normalized_unit,
                                    value_type=ParameterValueType.RANGE,
                                    comparison_operator=ComparisonOperator.BETWEEN,
                                    lower_bound=lo_n.normalized_decimal,
                                    upper_bound=hi_n.normalized_decimal,
                                    modality=eff_modality,
                                    exceptions=mod_info.exceptions,
                                    evidence_references=[
                                        _make_evidence(
                                            frag,
                                            excerpt=sent[:240],
                                            method=ExtractionMethod.RULES_DETERMINISTIC,
                                            support_kind=EvidenceSupportKind.EXACT_SOURCE_MATCH,
                                            authority_rank=unit.authority_rank,
                                            pump_tag_hint=frag_scope,
                                        )
                                    ],
                                    resolution_status=ResolutionStatus.STATED,
                                    semantic_fingerprint=hashlib.sha256(
                                        f"{frag_scope}|{param_key}|{rng.raw_value}".encode()
                                    ).hexdigest(),
                                )
                            )
                            unit_extracted_count += 1
                        elif matched_scalars:
                            sc = matched_scalars[0]
                            norm = normalize_measurement(sc.raw_value, sc.raw_unit, preferred_target_unit=target_unit)
                            seen_sent_params.add(param_key)
                            out.technical_requirements.append(
                                TechnicalRequirementIR(
                                    requirement_id=str(uuid.uuid4()),
                                    tender_id=tender_id,
                                    associated_pump_id=frag_scope,
                                    project_scope="pump" if frag_scope else "project_wide",
                                    category=cat,
                                    canonical_parameter_name=param_key,
                                    original_wording=sent,
                                    original_value=sc.raw_value,
                                    original_unit=sc.raw_unit,
                                    normalized_value=norm.normalized_decimal,
                                    normalized_unit=norm.normalized_unit,
                                    value_type=ParameterValueType.SCALAR,
                                    comparison_operator=sc.operator,
                                    modality=eff_modality,
                                    exceptions=mod_info.exceptions,
                                    evidence_references=[
                                        _make_evidence(
                                            frag,
                                            excerpt=sent[:240],
                                            method=ExtractionMethod.RULES_DETERMINISTIC,
                                            support_kind=EvidenceSupportKind.EXACT_SOURCE_MATCH,
                                            authority_rank=unit.authority_rank,
                                            pump_tag_hint=frag_scope,
                                        )
                                    ],
                                    resolution_status=ResolutionStatus.STATED,
                                    semantic_fingerprint=hashlib.sha256(
                                        f"{frag_scope}|{param_key}|{norm.normalized_decimal}".encode()
                                    ).hexdigest(),
                                )
                            )
                            unit_extracted_count += 1

            if unit_extracted_count == frag_before_count:
                frag_words = len(frag.original_text.split())
                if frag_words >= 12 and re.search(
                    r"\b(shall|must|required|unless|except|provided\s+that|whereas)\b",
                    frag.original_text,
                    re.I,
                ):
                    unexplained_obligation_frags.append(frag.fragment_id)

        # Flag complex / unusual / unextracted narrative obligations for semantic AI escalation
        unit_text_words = len(unit_text.split())
        if unexplained_obligation_frags:
            unit.needs_semantic_escalation = True
            unit.escalation_reasons.append(
                f"{len(unexplained_obligation_frags)} obligation-bearing fragment(s) yielded 0 deterministic extractions."
            )
        elif unit.unit_kind == "amendment_instruction" and unit_extracted_count == 0 and unit_text_words >= 6:
            unit.needs_semantic_escalation = True
            unit.escalation_reasons.append("Amendment instruction requires semantic interpretation.")

        out.task_audits.append(
            ExtractionTaskAudit(
                task_name=f"extract:{unit.unit_kind}:{unit.section_label[:48]}",
                mode=unit_mode,  # type: ignore[arg-type]
                context_unit_id=unit.unit_id,
                source_fragment_ids=[f.fragment_id for f in unit.fragments],
                items_extracted=unit_extracted_count,
                notes="Escalated for semantic AI" if unit.needs_semantic_escalation else "Handled deterministically",
            )
        )

    return out
