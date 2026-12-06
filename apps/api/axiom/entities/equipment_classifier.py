"""Fine-grained equipment mention classification distinguishing supply, services, spares, and obsolete scope."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum

from axiom.documents.fragments import CanonicalFragment, FragmentDisposition
from axiom.entities.models import PumpLifecycleClass


class EquipmentMentionClass(StrEnum):
    NEW_REQUESTED_PUMP = "new_requested_pump"
    EXISTING_PUMP = "existing_pump"
    REPLACEMENT_EQUIPMENT = "replacement_equipment"
    DISMANTLING_OR_REMOVAL = "dismantling_or_removal"
    INSTALLATION_SERVICE = "installation_service"
    COMMISSIONING_SERVICE = "commissioning_service"
    SPARE_PART = "spare_part"
    ACCESSORY = "accessory"
    NON_PUMP_EQUIPMENT = "non_pump_equipment"
    UNRESOLVED = "unresolved"


@dataclass(frozen=True, slots=True)
class MentionClassification:
    mention_class: EquipmentMentionClass
    lifecycle_class: PumpLifecycleClass
    rationale: str
    is_obsolete: bool = False


_OBSOLETE_RE = re.compile(r"\b(superseded|obsolete|do\s+not\s+use|cancelled|deleted\s+item|void)\b", re.I)
_DISMANTLE_RE = re.compile(r"\b(dismantl\w*|remov(?:e|al)|demolish|scrap(?:ping)?|decommission\w*)\b", re.I)
_COMMISSION_RE = re.compile(r"\b(commission(?:ing)?|start[-\s]?up\s+service|site\s+acceptance\s+test|sat)\b", re.I)
_INSTALL_RE = re.compile(
    r"\b(erection|installation\s+(?:only|work|service|charges|of\s+pumps?)|rigging|grouting|alignment\s+service)\b",
    re.I,
)
_SPARE_RE = re.compile(
    r"\b(spare\s+parts?|mandatory\s+spares?|2[\s-]year\s+spares?|commissioning\s+spares?|"
    r"wear\s+ring\s+kit|mechanical\s+seal\s+kit|impeller\s+spare|gasket\s+set)\b",
    re.I,
)
_ACCESSORY_RE = re.compile(
    r"\b(baseplate|base\s+frame|coupling\s+guard|anchor\s+bolts|pressure\s+gauge\s+kit|companion\s+flange)\b",
    re.I,
)
_NON_PUMP_RE = re.compile(
    r"\b((?:overhead|eot|hot)\s+crane|hvac\s+(?:chiller|fan|exhaust|ventilation)|(?:exhaust|ventilation)\s+fans?|"
    r"air\s+blowers?|agitators?|power\s+transformers?|transformer|switchgear\s+panel|vcb\s+switchboard|mcc\s*/\s*pcc|"
    r"xlpe\s+cable|sump\s+level\s+switch|civil\s+foundation|piping\s+spool|"
    r"(?:butterfly|check|gate|control)\s+valves?|dual\s+plate\s+check|nrvs?)\b",
    re.I,
)
_PUMP_SUBJECT_RE = re.compile(r"(?<!non[-\s])\bpump(?:s|\s+set(?:s)?)?\b(?!\s+(?:house|room|station|pit|sump)\b)", re.I)
_EXPLICIT_NON_PUMP_HEADER_RE = re.compile(r"\bnon[-\s]?pump(?:\s+equipment|\s+items?|\s+auxiliary)?\b", re.I)
_REPLACEMENT_RE = re.compile(r"\b(replacement\s+(?:of|for|pump)|replace\s+existing|in[-\s]?kind\s+replacement)\b", re.I)
_EXISTING_RE = re.compile(
    r"\b(existing\s+(?:[a-z0-9\-]+\s+){0,3}(?:pump|unit|system|station|asset)s?|retain(?:ed)?(?:\s+in\s+place|\s+as\s+is|\s+existing)?|currently\s+installed)\b",
    re.I,
)
_SUPPLY_RE = re.compile(
    r"\b(supply|procurement|furnish|manufacture|new\s+pump|requested\s+pump|scope\s+of\s+supply|boq\s+item|datasheet)\b",
    re.I,
)


def classify_equipment_mention(
    frag: CanonicalFragment,
    *,
    document_role: str = "unknown",
) -> MentionClassification:
    """Classify an equipment mention using explicit fragment + section scope."""
    section_ctx = " ".join(frag.heading_hierarchy).lower()
    combined = f"{section_ctx} {frag.original_text}".strip()

    if frag.disposition_status == FragmentDisposition.SUPERSEDED or _OBSOLETE_RE.search(combined):
        return MentionClassification(
            mention_class=EquipmentMentionClass.UNRESOLVED,
            lifecycle_class=PumpLifecycleClass.SUPERSEDED,
            rationale="Fragment or worksheet carries explicit superseded/obsolete marker.",
            is_obsolete=True,
        )

    if _DISMANTLE_RE.search(combined):
        return MentionClassification(
            mention_class=EquipmentMentionClass.DISMANTLING_OR_REMOVAL,
            lifecycle_class=PumpLifecycleClass.DISMANTLE,
            rationale="Scope specifies dismantling, removal, or decommissioning.",
        )

    if _SPARE_RE.search(combined) and not _SUPPLY_RE.search(frag.original_text):
        return MentionClassification(
            mention_class=EquipmentMentionClass.SPARE_PART,
            lifecycle_class=PumpLifecycleClass.SPARE_PARTS,
            rationale="Context specifies spare parts or maintenance kits rather than complete pump supply.",
        )

    # Installation / commissioning services MUST NOT inflate supplied pump count
    has_install = bool(_INSTALL_RE.search(combined))
    has_comm = bool(_COMMISSION_RE.search(combined))
    has_explicit_supply = bool(re.search(r"\b(supply\s+(?:and|&)\s+installation|supply\s+of\s+pump)\b", combined, re.I))

    if has_comm and not has_explicit_supply and not _SUPPLY_RE.search(frag.original_text):
        return MentionClassification(
            mention_class=EquipmentMentionClass.COMMISSIONING_SERVICE,
            lifecycle_class=PumpLifecycleClass.SERVICES,
            rationale="Context describes commissioning/start-up service scope.",
        )

    if has_install and not has_explicit_supply:
        return MentionClassification(
            mention_class=EquipmentMentionClass.INSTALLATION_SERVICE,
            lifecycle_class=PumpLifecycleClass.SERVICES,
            rationale="Context describes installation/erection work, not additional pump supply.",
        )

    if _REPLACEMENT_RE.search(combined):
        return MentionClassification(
            mention_class=EquipmentMentionClass.REPLACEMENT_EQUIPMENT,
            lifecycle_class=PumpLifecycleClass.NEW_EQUIPMENT,
            rationale="New replacement pump requested to replace an existing asset.",
        )

    if _EXISTING_RE.search(combined):
        return MentionClassification(
            mention_class=EquipmentMentionClass.EXISTING_PUMP,
            lifecycle_class=PumpLifecycleClass.EXISTING_EQUIPMENT,
            rationale="Reference to existing plant asset (not requested supply).",
        )

    if _ACCESSORY_RE.search(combined) and "pump" not in frag.original_text.lower():
        return MentionClassification(
            mention_class=EquipmentMentionClass.ACCESSORY,
            lifecycle_class=PumpLifecycleClass.SPARE_PARTS,
            rationale="Auxiliary pump accessory item.",
        )

    if (_EXPLICIT_NON_PUMP_HEADER_RE.search(combined) or _NON_PUMP_RE.search(combined)) and not _PUMP_SUBJECT_RE.search(
        frag.original_text
    ):
        return MentionClassification(
            mention_class=EquipmentMentionClass.NON_PUMP_EQUIPMENT,
            lifecycle_class=PumpLifecycleClass.UNRELATED,
            rationale="Non-pump auxiliary/electrical/civil equipment.",
        )

    if (
        _SUPPLY_RE.search(combined)
        or document_role in {"datasheet", "boq_schedule", "technical_spec", "drawing", "corrigendum", "addendum"}
        or "pump" in combined
    ):
        return MentionClassification(
            mention_class=EquipmentMentionClass.NEW_REQUESTED_PUMP,
            lifecycle_class=PumpLifecycleClass.NEW_EQUIPMENT,
            rationale=f"Active pump supply/specification scope ({document_role}).",
        )

    return MentionClassification(
        mention_class=EquipmentMentionClass.UNRESOLVED,
        lifecycle_class=PumpLifecycleClass.UNRELATED,
        rationale="Insufficient context to confirm pump supply scope.",
    )
