"""Indexed blocking over equipment mentions to avoid O(N^2) pairwise identity comparison."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from axiom.entities.equipment_classifier import EquipmentMentionClass, MentionClassification
from axiom.entities.models import PumpLifecycleClass
from axiom.requirements.evidence import EvidenceRef

if TYPE_CHECKING:
    from axiom.intelligence.candidate_discovery import DiscoveredQuantity

_DS_REF_RE = re.compile(r"\b(?:DS|DATASHEET)[-\s#]*([A-Z0-9\-]+)\b", re.I)
_BOQ_REF_RE = re.compile(r"\b(?:BOQ|ITEM)[-\s#]*(\d+(?:\.\d+)?)\b", re.I)
_LOC_RE = re.compile(r"\b(?:Area|Unit|Station|Plant|Building|Bay|Sump|Skid)\s+([A-Z0-9\-]{1,16})\b", re.I)
_STOPWORDS = {"pump", "pumps", "the", "and", "for", "with", "new", "duty", "standby", "type"}


def normalize_equipment_name(raw_name: str) -> str:
    tokens = re.findall(r"[a-z0-9]+", raw_name.lower())
    return " ".join(tok for tok in tokens if tok not in {"the", "a", "an"})


def normalize_tag(raw_tag: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", raw_tag.upper())


@dataclass(slots=True)
class EquipmentMention:
    mention_id: str
    fragment_id: str
    document_id: str
    document_role: str
    authority_rank: int
    raw_text: str
    equipment_tags: list[str] = field(default_factory=list)
    normalized_tags: list[str] = field(default_factory=list)
    raw_names: list[str] = field(default_factory=list)
    normalized_names: list[str] = field(default_factory=list)
    datasheet_refs: list[str] = field(default_factory=list)
    boq_refs: list[str] = field(default_factory=list)
    application_tokens: list[str] = field(default_factory=list)
    location: str | None = None
    duty_flow_m3h: float | None = None
    duty_head_m: float | None = None
    quantities: list[DiscoveredQuantity] = field(default_factory=list)
    classification: MentionClassification | None = None
    evidence: EvidenceRef | None = None

    @property
    def mention_class(self) -> EquipmentMentionClass:
        return (
            self.classification.mention_class
            if self.classification
            else EquipmentMentionClass.UNRESOLVED
        )

    @property
    def lifecycle_class(self) -> PumpLifecycleClass:
        return (
            self.classification.lifecycle_class
            if self.classification
            else PumpLifecycleClass.NEW_EQUIPMENT
        )


def extract_structural_refs(text: str) -> tuple[list[str], list[str], str | None]:
    ds_refs = [f"DS-{m.group(1).upper()}" for m in _DS_REF_RE.finditer(text)]
    boq_refs = [f"BOQ-{m.group(1)}" for m in _BOQ_REF_RE.finditer(text)]
    loc_match = _LOC_RE.search(text)
    loc = loc_match.group(0).strip() if loc_match else None
    return (list(dict.fromkeys(ds_refs)), list(dict.fromkeys(boq_refs)), loc)


class CandidateBlockingIndex:
    """Inverted blocking index grouping mentions sharing tags, datasheets, BOQ refs, locations, or app tokens."""

    def __init__(self) -> None:
        self._mentions: dict[str, EquipmentMention] = {}
        self._by_tag: dict[str, list[str]] = defaultdict(list)
        self._by_datasheet: dict[str, list[str]] = defaultdict(list)
        self._by_boq: dict[str, list[str]] = defaultdict(list)
        self._by_location: dict[str, list[str]] = defaultdict(list)
        self._by_app_token: dict[str, list[str]] = defaultdict(list)

    def add(self, mention: EquipmentMention) -> None:
        self._mentions[mention.mention_id] = mention
        for nt in mention.normalized_tags:
            self._by_tag[nt].append(mention.mention_id)
        for ds in mention.datasheet_refs:
            self._by_datasheet[ds.upper()].append(mention.mention_id)
        for bq in mention.boq_refs:
            self._by_boq[bq.upper()].append(mention.mention_id)
        if mention.location:
            self._by_location[mention.location.lower()].append(mention.mention_id)
        for tok in mention.application_tokens:
            if tok not in _STOPWORDS and len(tok) >= 3:
                self._by_app_token[tok].append(mention.mention_id)

    def all_mentions_deterministic(self) -> list[EquipmentMention]:
        return sorted(
            self._mentions.values(),
            key=lambda m: (
                m.normalized_tags[0] if m.normalized_tags else "~",
                m.normalized_names[0] if m.normalized_names else "~",
                m.raw_text[:60],
                m.mention_id,
            ),
        )

    def candidate_peers(self, mention_id: str) -> list[EquipmentMention]:
        m = self._mentions[mention_id]
        peer_ids: set[str] = set()
        for nt in m.normalized_tags:
            peer_ids.update(self._by_tag.get(nt, []))
        for ds in m.datasheet_refs:
            peer_ids.update(self._by_datasheet.get(ds.upper(), []))
        for bq in m.boq_refs:
            peer_ids.update(self._by_boq.get(bq.upper(), []))
        if m.location:
            peer_ids.update(self._by_location.get(m.location.lower(), []))
        for tok in m.application_tokens:
            if tok not in _STOPWORDS and len(tok) >= 3:
                peer_ids.update(self._by_app_token.get(tok, []))
        peer_ids.discard(mention_id)
        return sorted(
            (self._mentions[pid] for pid in peer_ids),
            key=lambda x: x.mention_id,
        )
