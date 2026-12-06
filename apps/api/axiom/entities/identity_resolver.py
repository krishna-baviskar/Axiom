"""Deterministic vs uncertain entity identity resolution preventing transitive false merges."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from axiom.entities.candidate_index import (
    CandidateBlockingIndex,
    EquipmentMention,
    normalize_tag,
)
from axiom.entities.equipment_classifier import EquipmentMentionClass
from axiom.entities.models import (
    PumpEntityModel,
    PumpLifecycleClass,
    UnresolvedIdentityCandidate,
)


@dataclass(frozen=True, slots=True)
class IdentityAmbiguityFinding:
    title: str
    description: str
    entity_id: str
    candidate_tag: str
    similarity_score: float


@dataclass(slots=True)
class IdentityResolutionResult:
    pumps: list[PumpEntityModel] = field(default_factory=list)
    mention_to_pump_id: dict[str, str] = field(default_factory=dict)
    ambiguity_findings: list[IdentityAmbiguityFinding] = field(default_factory=list)
    deterministic_merges: int = 0
    uncertain_candidates_preserved: int = 0


def _lifecycle_compatible(a: PumpLifecycleClass, b: PumpLifecycleClass) -> bool:
    if a == PumpLifecycleClass.SUPERSEDED or b == PumpLifecycleClass.SUPERSEDED:
        return a == b
    # Never merge an existing asset mention directly into a new equipment entity unless explicitly tagged identically
    if {a, b} == {PumpLifecycleClass.NEW_EQUIPMENT, PumpLifecycleClass.EXISTING_EQUIPMENT}:
        return False
    if PumpLifecycleClass.DISMANTLE in {a, b} and a != b:
        return False
    return True


def _tag_conflict(tags_a: set[str], tags_b: set[str]) -> bool:
    """Return True if both sides carry explicit non-empty equipment tags with zero overlap."""
    if not tags_a or not tags_b:
        return False
    return len(tags_a & tags_b) == 0


def _duty_conflict(a: EquipmentMention, b: EquipmentMention) -> bool:
    if a.duty_flow_m3h and b.duty_flow_m3h:
        ratio = max(a.duty_flow_m3h, b.duty_flow_m3h) / max(0.01, min(a.duty_flow_m3h, b.duty_flow_m3h))
        if ratio > 1.35:
            return True
    if a.duty_head_m and b.duty_head_m:
        ratio = max(a.duty_head_m, b.duty_head_m) / max(0.01, min(a.duty_head_m, b.duty_head_m))
        if ratio > 1.35:
            return True
    return False


def _score_pair(a: EquipmentMention, b: EquipmentMention) -> tuple[bool, float, list[str], str | None]:
    """Evaluate pairwise match strictly without transitive chaining.

    Returns: (deterministic_merge, similarity_score, matching_signals, conflict_reason)
    """
    tags_a = set(a.normalized_tags)
    tags_b = set(b.normalized_tags)

    if _tag_conflict(tags_a, tags_b):
        return (False, 0.1, [], f"Distinct equipment tags: {a.equipment_tags} vs {b.equipment_tags}")

    if not _lifecycle_compatible(a.lifecycle_class, b.lifecycle_class):
        return (
            False,
            0.2,
            [],
            f"Incompatible lifecycle scopes ({a.lifecycle_class.value} vs {b.lifecycle_class.value})",
        )

    if _duty_conflict(a, b):
        return (
            False,
            0.25,
            [],
            f"Incompatible duty conditions (flow {a.duty_flow_m3h} vs {b.duty_flow_m3h}, head {a.duty_head_m} vs {b.duty_head_m})",
        )

    signals: list[str] = []
    if tags_a and (tags_a & tags_b):
        signals.append(f"exact_tag:{sorted(tags_a & tags_b)[0]}")
        return (True, 1.0, signals, None)

    ds_overlap = set(a.datasheet_refs) & set(b.datasheet_refs)
    if ds_overlap:
        signals.append(f"datasheet:{sorted(ds_overlap)[0]}")
        return (True, 0.96, signals, None)

    boq_overlap = set(a.boq_refs) & set(b.boq_refs)
    if boq_overlap:
        signals.append(f"boq_ref:{sorted(boq_overlap)[0]}")
        return (True, 0.93, signals, None)

    # Exact normalized name + matching location OR matching duty (and neither has conflicting tag)
    names_a = set(a.normalized_names)
    names_b = set(b.normalized_names)
    name_overlap = names_a & names_b
    loc_match = bool(a.location and b.location and a.location.lower() == b.location.lower())
    app_a = set(a.application_tokens)
    app_b = set(b.application_tokens)
    jaccard = len(app_a & app_b) / max(1, len(app_a | app_b))

    if name_overlap and (loc_match or (not tags_a and not tags_b and a.lifecycle_class == b.lifecycle_class)):
        signals.append(f"exact_name:{sorted(name_overlap)[0]}")
        if loc_match:
            signals.append(f"location:{a.location}")
        # If one has a tag and the other doesn't, only deterministic if location or exact service matches
        if bool(tags_a) != bool(tags_b) and not loc_match:
            return (
                False,
                0.74,
                signals,
                "Name matches, but one mention carries a specific tag while the other is untagged.",
            )
        return (True, 0.9, signals, None)

    # Purely semantic/description similarity -> NEVER auto-merge; preserve uncertain candidate!
    if jaccard >= 0.45 or (loc_match and jaccard >= 0.25):
        if loc_match:
            signals.append(f"location:{a.location}")
        if jaccard >= 0.25:
            signals.append(f"app_similarity:{jaccard:.2f}")
        score = round(min(0.82, 0.45 + jaccard * 0.4 + (0.15 if loc_match else 0.0)), 2)
        return (
            False,
            score,
            signals,
            "Similar description/application without shared tag, datasheet, or BOQ identifier.",
        )

    return (False, 0.0, [], None)


def resolve_pump_identities(
    index: CandidateBlockingIndex,
    *,
    tender_id: str,
) -> IdentityResolutionResult:
    """Resolve mentions into deterministic pump entities while isolating ambiguous candidates."""
    mentions = index.all_mentions_deterministic()
    result = IdentityResolutionResult()

    clusters: list[list[EquipmentMention]] = []
    mention_cluster_idx: dict[str, int] = {}

    for m in mentions:
        # Non-pump or obsolete mentions stay isolated in their own cluster (never merged into active pumps)
        if m.mention_class in {EquipmentMentionClass.NON_PUMP_EQUIPMENT} or m.lifecycle_class == PumpLifecycleClass.SUPERSEDED:
            c_idx = len(clusters)
            clusters.append([m])
            mention_cluster_idx[m.mention_id] = c_idx
            continue

        peers = index.candidate_peers(m.mention_id)
        best_cluster_idx: int | None = None
        best_score = 0.0

        candidate_cluster_ids = sorted(
            {mention_cluster_idx[p.mention_id] for p in peers if p.mention_id in mention_cluster_idx}
        )
        for c_idx in candidate_cluster_ids:
            # Anti-transitivity guard: candidate MUST be compatible with EVERY member already in the cluster!
            cluster_members = clusters[c_idx]
            all_compatible = True
            any_det = False
            cluster_max_score = 0.0
            for member in cluster_members:
                is_det, score, _sigs, conflict = _score_pair(m, member)
                if conflict and (
                    "Distinct equipment tags" in conflict
                    or "Incompatible lifecycle" in conflict
                    or "Incompatible duty" in conflict
                ):
                    all_compatible = False
                    break
                if is_det:
                    any_det = True
                cluster_max_score = max(cluster_max_score, score)
            if all_compatible and any_det and cluster_max_score > best_score:
                best_score = cluster_max_score
                best_cluster_idx = c_idx

        if best_cluster_idx is not None:
            clusters[best_cluster_idx].append(m)
            mention_cluster_idx[m.mention_id] = best_cluster_idx
            result.deterministic_merges += 1
        else:
            c_idx = len(clusters)
            clusters.append([m])
            mention_cluster_idx[m.mention_id] = c_idx

    # Materialize deterministic PumpEntityModels
    cluster_models: list[PumpEntityModel] = []
    for members in clusters:
        tags = sorted({t for m in members for t in m.equipment_tags}, key=normalize_tag)
        names = list(dict.fromkeys(n for m in members for n in m.raw_names if n))
        ds_refs = sorted({d for m in members for d in m.datasheet_refs})
        boq_refs = sorted({b for m in members for b in m.boq_refs})
        locs = [m.location for m in members if m.location]

        # Prioritize NEW_EQUIPMENT supply scope over UNRELATED / SERVICES / SPARE_PARTS mentions attached to same cluster
        lifecycle_priority = {
            PumpLifecycleClass.SUPERSEDED: 0,
            PumpLifecycleClass.DISMANTLE: 1,
            PumpLifecycleClass.EXISTING_EQUIPMENT: 2,
            PumpLifecycleClass.NEW_EQUIPMENT: 3,
            PumpLifecycleClass.SPARE_PARTS: 4,
            PumpLifecycleClass.SERVICES: 5,
            PumpLifecycleClass.UNRELATED: 6,
        }
        # Explicit NON_PUMP_EQUIPMENT (valves, HVAC fans, cranes) overrides loose generic narrative matches
        has_explicit_non_pump = any(
            m.classification and m.classification.mention_class.value == "non_pump_equipment"
            for m in members
        )
        has_explicit_pump_phrase = any(bool(m.raw_names) for m in members)
        has_new = any(m.lifecycle_class == PumpLifecycleClass.NEW_EQUIPMENT for m in members)
        if has_explicit_non_pump and not has_explicit_pump_phrase:
            rep = next(
                m for m in members if m.classification and m.classification.mention_class.value == "non_pump_equipment"
            )
        else:
            ordered_members = sorted(
                members,
                key=lambda m: (
                    0
                    if (has_new and m.lifecycle_class == PumpLifecycleClass.NEW_EQUIPMENT)
                    else lifecycle_priority.get(m.lifecycle_class, 9)
                ),
            )
            rep = ordered_members[0]

        stable_seed = "|".join(tags) or "|".join(sorted(m.normalized_names[0] for m in members if m.normalized_names)) or rep.raw_text[:80]
        pump_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"axiom:{tender_id}:{rep.lifecycle_class.value}:{stable_seed}"))

        # Skip pure dangling/unrelated clusters that lack tags and pump names (would collapse to "Unnamed Equipment")
        has_any_spec = any(
            m.quantities or m.duty_flow_m3h is not None or m.duty_head_m is not None or m.boq_refs
            for m in members
        )
        if not tags and not names and (not has_any_spec or rep.lifecycle_class == PumpLifecycleClass.UNRELATED):
            continue

        aliases = [n for n in names[1:]] if len(names) > 1 else []
        ev_refs = [m.evidence for m in members if m.evidence is not None][:10]

        pump = PumpEntityModel(
            pump_id=pump_id,
            tender_id=tender_id,
            original_names=names[:1] if names else (tags[:1] if tags else ["Unnamed Equipment"]),
            aliases=aliases,
            equipment_tags=tags,
            datasheet_refs=ds_refs,
            boq_refs=boq_refs,
            application=names[0] if names else None,
            pump_family=names[0] if names else None,
            lifecycle_classification=rep.lifecycle_class,
            lifecycle_rationale=rep.classification.rationale if rep.classification else None,
            installation_location=locs[0] if locs else None,
            evidence=ev_refs,
        )
        cluster_models.append(pump)
        for m in members:
            result.mention_to_pump_id[m.mention_id] = pump_id

    # Surface uncertain semantic candidates across distinct clusters without merging them!
    pump_by_cluster_idx: dict[int, PumpEntityModel] = {
        mention_cluster_idx[m.mention_id]: p
        for p in cluster_models
        for m in clusters[mention_cluster_idx[next(mid for mid, pid in result.mention_to_pump_id.items() if pid == p.pump_id)]]
    } if False else {}
    # Rebuild cluster index -> PumpEntityModel map safely even when empty clusters were skipped
    cid_to_pump: dict[int, PumpEntityModel] = {}
    for mid, pid in result.mention_to_pump_id.items():
        pass
    p_lookup = {p.pump_id: p for p in cluster_models}
    for c_i, grp in enumerate(clusters):
        if grp and grp[0].mention_id in result.mention_to_pump_id:
            cid_to_pump[c_i] = p_lookup[result.mention_to_pump_id[grp[0].mention_id]]

    seen_pairs: set[tuple[str, str]] = set()
    for c_idx, members in enumerate(clusters):
        pump = cid_to_pump.get(c_idx)
        if pump is None or pump.lifecycle_classification in {PumpLifecycleClass.SUPERSEDED, PumpLifecycleClass.UNRELATED}:
            continue
        for m in members:
            for peer in index.candidate_peers(m.mention_id):
                peer_c_idx = mention_cluster_idx[peer.mention_id]
                if peer_c_idx == c_idx:
                    continue
                peer_pump = cid_to_pump.get(peer_c_idx)
                if peer_pump is None:
                    continue
                pair_key = (min(pump.pump_id, peer_pump.pump_id), max(pump.pump_id, peer_pump.pump_id))
                if pair_key in seen_pairs:
                    continue
                is_det, score, sigs, conflict_reason = _score_pair(m, peer)
                if not is_det and score >= 0.45 and conflict_reason:
                    seen_pairs.add(pair_key)
                    cand_tag = (
                        peer_pump.equipment_tags[0]
                        if peer_pump.equipment_tags
                        else (peer_pump.original_names[0] if peer_pump.original_names else peer_pump.pump_id)
                    )
                    pump.unresolved_identity_candidates.append(
                        UnresolvedIdentityCandidate(
                            candidate_tag=cand_tag,
                            candidate_name=peer_pump.original_names[0] if peer_pump.original_names else None,
                            similarity_score=score,
                            matching_signals=sigs,
                            conflict_reason=conflict_reason,
                            evidence_refs=peer_pump.evidence[:2],
                        )
                    )
                    result.uncertain_candidates_preserved += 1
                    result.ambiguity_findings.append(
                        IdentityAmbiguityFinding(
                            title=f"Uncertain pump identity candidate: {pump.equipment_tags[0] if pump.equipment_tags else pump.original_names[0]} vs {cand_tag}",
                            description=f"Kept separate (similarity={score:.2f}): {conflict_reason}",
                            entity_id=pump.pump_id,
                            candidate_tag=cand_tag,
                            similarity_score=score,
                        )
                    )

    result.pumps = sorted(
        cluster_models,
        key=lambda p: (
            p.lifecycle_classification.value,
            p.equipment_tags[0] if p.equipment_tags else "~",
            p.original_names[0] if p.original_names else "~",
            p.pump_id,
        ),
    )
    return result
