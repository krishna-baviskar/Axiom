"""Quantity checks across supply, duty/standby, BOQ alignment, and lifecycle separation."""

from __future__ import annotations

import uuid

from axiom.engineering.engineering_models import FindingCategory, ProofFinding
from axiom.engineering.proof_registry import get_rule_metadata
from axiom.entities.models import PumpEntityModel, PumpLifecycleClass
from axiom.entities.quantity_resolver import ReconciledQuantities


def validate_pump_quantities(
    *,
    pumps: list[PumpEntityModel],
    quantities_by_pump: dict[str, ReconciledQuantities],
) -> list[ProofFinding]:
    """Validate supply = duty + standby consistency, BOQ mismatches, and existing/proposed separation."""
    findings: list[ProofFinding] = []
    rule = get_rule_metadata("ENG-QTY-001")

    for pump in pumps:
        pump_tag = pump.equipment_tags[0] if pump.equipment_tags else (pump.original_names[0] if pump.original_names else pump.pump_id)
        rec = quantities_by_pump.get(pump.pump_id)
        if rec is None:
            continue

        if pump.lifecycle_classification in {PumpLifecycleClass.EXISTING_EQUIPMENT, PumpLifecycleClass.DISMANTLE}:
            if rec.total_supply_quantity and rec.total_supply_quantity > 0:
                findings.append(
                    ProofFinding(
                        finding_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"qty:mix:{pump.pump_id}")),
                        rule_id=rule.rule_id,
                        rule_version=rule.rule_version,
                        pump_id=pump.pump_id,
                        pump_tag=pump_tag,
                        finding_category=FindingCategory.DEFINITE_CONTRADICTION,
                        severity="high",
                        title=f"Existing/dismantle asset {pump_tag} carries non-zero supply quantity ({rec.total_supply_quantity})",
                        description=f"Asset classified '{pump.lifecycle_classification.value}' must not be counted in new supply scope.",
                        equation="Q_supply == 0 for existing/dismantle assets",
                        normalized_inputs={"lifecycle_class": pump.lifecycle_classification.value, "total_supply": rec.total_supply_quantity},
                        result="CONTRADICTION: existing vs proposed scope mixed",
                        suggested_clarification="Confirm whether pump is existing/retained or new replacement supply.",
                    )
                )
            continue

        if pump.lifecycle_classification != PumpLifecycleClass.NEW_EQUIPMENT:
            continue

        # Duty + Standby vs Total Supply check
        if rec.operating_quantity is not None and rec.standby_quantity is not None and rec.total_supply_quantity is not None:
            expected = rec.operating_quantity + rec.standby_quantity
            if rec.total_supply_quantity != expected:
                findings.append(
                    ProofFinding(
                        finding_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"qty:sum:{pump.pump_id}")),
                        rule_id=rule.rule_id,
                        rule_version=rule.rule_version,
                        pump_id=pump.pump_id,
                        pump_tag=pump_tag,
                        finding_category=FindingCategory.DEFINITE_CONTRADICTION,
                        severity="critical",
                        title=f"Supply quantity ({rec.total_supply_quantity}) != Duty ({rec.operating_quantity}) + Standby ({rec.standby_quantity}) for {pump_tag}",
                        description=f"Stated {rec.operating_quantity}W + {rec.standby_quantity}S = {expected} units conflicts with stated total supply {rec.total_supply_quantity}.",
                        equation=rule.equation,
                        normalized_inputs={
                            "duty": rec.operating_quantity,
                            "standby": rec.standby_quantity,
                            "total_supply": rec.total_supply_quantity,
                        },
                        result=f"CONTRADICTION: {rec.total_supply_quantity} != {expected}",
                        suggested_clarification="Raise BOQ vs specification quantity clarification before pricing.",
                    )
                )

        # Distinct conflicting total supply quantities reported across BOQ vs datasheet/spec
        supply_vals = sorted(
            {
                obs.count
                for obs in pump.quantity_observations
                if obs.quantity_kind == "total" and obs.count is not None
            }
        )
        if len(supply_vals) > 1:
            findings.append(
                ProofFinding(
                    finding_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"qty:boq:{pump.pump_id}")),
                    rule_id=rule.rule_id,
                    rule_version=rule.rule_version,
                    pump_id=pump.pump_id,
                    pump_tag=pump_tag,
                    finding_category=FindingCategory.DEFINITE_CONTRADICTION,
                    severity="high",
                    title=f"BOQ vs specification supply quantity conflict on {pump_tag}: {supply_vals}",
                    description=f"Cross-document quantities for {pump_tag} disagree across active documents: {supply_vals}.",
                    equation="Consistent single supply quantity per requested pump",
                    normalized_inputs={"distinct_supply_quantities": supply_vals},
                    result=f"CONTRADICTION: {supply_vals}",
                    suggested_clarification="Confirm governing BOQ line quantity vs pump schedule.",
                )
            )

    return findings
