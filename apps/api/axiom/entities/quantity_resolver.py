"""Quantity reconciliation separating supply, duty, standby, installation, existing, spares, and packages."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

from axiom.entities.candidate_index import EquipmentMention
from axiom.entities.equipment_classifier import EquipmentMentionClass
from axiom.entities.models import PumpEntityModel, PumpLifecycleClass, QuantityObservation
from axiom.requirements.evidence import EvidenceRef

QuantityRole = Literal[
    "total_supply_quantity",
    "operating_quantity",
    "standby_quantity",
    "installation_quantity",
    "existing_equipment_quantity",
    "spare_quantity",
    "package_or_set_quantity",
]

_PACKAGE_QTY_RE = re.compile(r"\b(\d+)\s*(?:packages?|skids?|sets?|trains?)\b", re.I)


@dataclass(slots=True)
class ReconciledQuantities:
    pump_id: str
    total_supply_quantity: int | None = None
    operating_quantity: int | None = None
    standby_quantity: int | None = None
    installation_quantity: int | None = None
    existing_equipment_quantity: int | None = None
    spare_quantity: int | None = None
    package_or_set_quantity: int | None = None
    evidence: list[EvidenceRef] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def reconcile_pump_quantities(
    pump: PumpEntityModel,
    mentions: list[EquipmentMention],
) -> ReconciledQuantities:
    """Reconcile quantity observations without double-counting services or obsolete sheets."""
    rec = ReconciledQuantities(pump_id=pump.pump_id)

    supply_vals: list[tuple[int, int, EvidenceRef | None, str]] = []  # (authority_rank, qty, ev, raw)
    duty_vals: list[tuple[int, int, EvidenceRef | None]] = []
    standby_vals: list[tuple[int, int, EvidenceRef | None]] = []
    install_vals: list[int] = []
    existing_vals: list[int] = []
    spare_vals: list[int] = []
    package_vals: list[int] = []

    for m in sorted(mentions, key=lambda x: (x.authority_rank, x.mention_id)):
        # Obsolete / superseded mentions MUST NEVER enter requested quantities
        if m.lifecycle_class == PumpLifecycleClass.SUPERSEDED:
            rec.notes.append(f"Excluded obsolete/superseded quantity from fragment {m.fragment_id}.")
            continue

        pkg_match = _PACKAGE_QTY_RE.search(m.raw_text)
        if pkg_match:
            package_vals.append(int(pkg_match.group(1)))

        for q in m.quantities:
            if m.mention_class in {
                EquipmentMentionClass.INSTALLATION_SERVICE,
                EquipmentMentionClass.COMMISSIONING_SERVICE,
            }:
                if q.total is not None:
                    install_vals.append(q.total)
                continue

            if m.mention_class in {
                EquipmentMentionClass.EXISTING_PUMP,
                EquipmentMentionClass.DISMANTLING_OR_REMOVAL,
            }:
                if q.total is not None:
                    existing_vals.append(q.total)
                continue

            if m.mention_class in {EquipmentMentionClass.SPARE_PART, EquipmentMentionClass.ACCESSORY}:
                if q.total is not None:
                    spare_vals.append(q.total)
                continue

            # New requested or replacement pump
            if q.duty is not None and q.standby is not None:
                duty_vals.append((m.authority_rank, q.duty, m.evidence))
                standby_vals.append((m.authority_rank, q.standby, m.evidence))
                supply_vals.append((m.authority_rank, q.duty + q.standby, m.evidence, q.raw_text))
            elif q.total is not None:
                supply_vals.append((m.authority_rank, q.total, m.evidence, q.raw_text))

            if m.evidence is not None:
                pump.quantity_observations.append(
                    QuantityObservation(
                        quantity_kind="duty"
                        if q.duty is not None
                        else (
                            "common_spare"
                            if m.mention_class == EquipmentMentionClass.SPARE_PART
                            else "total"
                        ),
                        count=q.duty if q.duty is not None else q.total,
                        raw_text=q.raw_text,
                        evidence=m.evidence,
                    )
                )

    if duty_vals:
        duty_vals.sort(key=lambda x: x[0])
        rec.operating_quantity = duty_vals[0][1]
        pump.duty_quantity = rec.operating_quantity
        if duty_vals[0][2]:
            rec.evidence.append(duty_vals[0][2])

    if standby_vals:
        standby_vals.sort(key=lambda x: x[0])
        rec.standby_quantity = standby_vals[0][1]
        pump.standby_quantity = rec.standby_quantity
        if standby_vals[0][2]:
            rec.evidence.append(standby_vals[0][2])

    if supply_vals:
        # Take highest-authority consistent supply quantity instead of summing duplicate mentions across BOQ+Spec+Install
        supply_vals.sort(key=lambda x: x[0])
        rec.total_supply_quantity = supply_vals[0][1]
        if supply_vals[0][2]:
            rec.evidence.append(supply_vals[0][2])
        distinct_supply = {v[1] for v in supply_vals}
        if len(distinct_supply) > 1:
            rec.notes.append(
                f"Multiple supply quantity mentions observed {sorted(distinct_supply)}; selected highest-authority value {rec.total_supply_quantity}."
            )
    elif rec.operating_quantity is not None or rec.standby_quantity is not None:
        rec.total_supply_quantity = (rec.operating_quantity or 0) + (rec.standby_quantity or 0)

    if install_vals:
        rec.installation_quantity = max(install_vals)
        rec.notes.append(
            f"Installation service mentions ({rec.installation_quantity}) tracked separately from supply quantity."
        )
    if existing_vals:
        rec.existing_equipment_quantity = max(existing_vals)
    if spare_vals:
        rec.spare_quantity = sum(dict.fromkeys(spare_vals))
    if package_vals:
        rec.package_or_set_quantity = package_vals[0]

    return rec
