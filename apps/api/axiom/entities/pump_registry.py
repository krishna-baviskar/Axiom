"""Graph-backed pump entity registry coordinating classification, blocking, identity, and quantities."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field

from axiom.documents.coordinates import DocumentCoordinate, TextSpanOffset
from axiom.documents.document_index import DocumentIndex
from axiom.documents.fragments import FragmentDisposition, FragmentType

_APPROVED_MAKES_RE = re.compile(
    r"\b(?:approved\s+makes?|vendor\s+list|manufacturer(?:s)?\s+list|recommended\s+makes?|make\s*/\s*brand)\b",
    re.I,
)
from axiom.entities.candidate_index import (
    CandidateBlockingIndex,
    EquipmentMention,
    extract_structural_refs,
    normalize_equipment_name,
    normalize_tag,
)
from axiom.entities.equipment_classifier import EquipmentMentionClass, classify_equipment_mention
from axiom.entities.identity_resolver import (
    IdentityAmbiguityFinding,
    resolve_pump_identities,
)
from axiom.entities.models import PumpEntityModel, PumpLifecycleClass
from axiom.entities.quantity_resolver import ReconciledQuantities, reconcile_pump_quantities
from axiom.requirements.evidence import EvidenceRef, EvidenceSupportKind, ExtractionMethod


@dataclass(slots=True)
class PumpRegistryResult:
    pumps: list[PumpEntityModel] = field(default_factory=list)
    quantities_by_pump: dict[str, ReconciledQuantities] = field(default_factory=dict)
    fragment_to_pump_ids: dict[str, list[str]] = field(default_factory=dict)
    boq_fragment_to_pump_ids: dict[str, list[str]] = field(default_factory=dict)
    ambiguity_findings: list[IdentityAmbiguityFinding] = field(default_factory=list)
    lookup_by_alias: dict[str, PumpEntityModel] = field(default_factory=dict)


def build_pump_registry(
    doc_index: DocumentIndex,
    *,
    tender_id: str,
) -> PumpRegistryResult:
    """Discover, classify, resolve, and quantity-reconcile all pump mentions deterministically."""
    from axiom.intelligence.candidate_discovery import discover_candidates

    blocking_idx = CandidateBlockingIndex()
    mentions_by_id: dict[str, EquipmentMention] = {}

    for doc in doc_index.list_documents():
        active_ds_refs: list[str] = []
        active_tags: list[str] = []
        active_names: list[str] = []
        last_page_key: tuple[int | None, str | None] | None = None

        for frag in doc_index.fragments_for_document(doc.document_id):
            if frag.fragment_type in {FragmentType.HEADER, FragmentType.FOOTER}:
                continue
            if frag.disposition_status == FragmentDisposition.DUPLICATE:
                continue
            if frag.original_text.startswith("[UNREADABLE_"):
                continue

            page_key = (frag.page_number, frag.sheet_name)
            if page_key != last_page_key:
                # Reset datasheet context at page/sheet boundaries unless immediately re-established
                if frag.page_number != (last_page_key[0] if last_page_key else None) or frag.sheet_name != (
                    last_page_key[1] if last_page_key else None
                ):
                    active_ds_refs = []
                    active_tags = []
                    active_names = []
                last_page_key = page_key

            # Skip vendor / manufacturer lists ("Approved Makes: Brand A / Brand B Pumps")
            hdr_ctx = " ".join(frag.heading_hierarchy)
            if _APPROVED_MAKES_RE.search(frag.original_text) or _APPROVED_MAKES_RE.search(hdr_ctx):
                continue

            sigs = discover_candidates(frag.original_text)
            ds_refs, boq_refs, loc = extract_structural_refs(frag.original_text)

            # Reset datasheet context when a new datasheet starts, or on explicit Item/BOQ line boundaries
            is_boq_line = bool(re.search(r"\b(?:Item\s*No\.?|BOQ\s*Item)\s*:", frag.original_text, re.I))
            if is_boq_line:
                active_ds_refs = []
                active_tags = []
                active_names = []

            # Update active datasheet table context ONLY from explicit Datasheet header/tag rows (not BOQ rows)
            if not is_boq_line and (sigs.equipment_tags or ds_refs) and (
                frag.fragment_type in {FragmentType.TABLE_ROW, FragmentType.HEADING, FragmentType.PARAGRAPH}
                and (
                    re.search(r"\b(?:DS\s*No|DATA\s*SHEET|Tag\s*Nos?\.?|Tag\s*numbers?)\b", frag.original_text, re.I)
                    or (len(sigs.equipment_tags) >= 1 and bool(ds_refs))
                )
            ):
                if ds_refs and len(ds_refs) <= 2:
                    active_ds_refs = list(ds_refs)
                if sigs.equipment_tags and len(sigs.equipment_tags) <= 6:
                    active_tags = list(sigs.equipment_tags)
                if sigs.pump_phrases:
                    active_names = list(sigs.pump_phrases)

            inherited_ds_for_qty = False
            if (
                not is_boq_line
                and not sigs.equipment_tags
                and not ds_refs
                and sigs.quantities
                and active_ds_refs
                and frag.fragment_type == FragmentType.TABLE_ROW
                and re.search(r"\b(?:Parameter|Particulars)\s*:\s*(?:Quantity|Qty)\b", frag.original_text, re.I)
            ):
                ds_refs = list(active_ds_refs)
                sigs.equipment_tags = list(active_tags)
                inherited_ds_for_qty = True

            if not sigs.equipment_tags and not sigs.pump_phrases and not ds_refs:
                # Capture lowercase BOQ table dismantle rows (e.g. "A.7 | Description: Dismantling of existing pump sets")
                if (
                    frag.fragment_type == FragmentType.TABLE_ROW
                    and doc.document_role.value == "boq_schedule"
                    and re.search(r"\bpump(?:s|\s+set(?:s)?)?\b", frag.original_text, re.I)
                    and re.search(r"\b(?:dismantl\w*|decommission\w*)\b", frag.original_text, re.I)
                ):
                    desc_part = next(
                        (
                            p.split(":", 1)[1].strip()
                            for p in frag.original_text.split("|")
                            if p.lower().strip().startswith(("description", "item", "particulars", "equipment")) and ":" in p
                        ),
                        frag.original_text[:80],
                    )
                    sigs.pump_phrases.append(desc_part[:80])
                else:
                    continue

            # Bare drawing labels may identify a tag or datum, but carry no supply obligation.
            # Their source fragments remain available for evidence and reference resolution.
            if doc.document_role.value == "drawing" and not (
                sigs.pump_phrases or sigs.quantities
            ):
                continue

            # Ignore multi-datasheet overview notes/references without concrete specs ("Refer DS-01..DS-08")
            if len(ds_refs) >= 2 and not sigs.equipment_tags and not sigs.quantities:
                continue

            classification = classify_equipment_mention(
                frag,
                document_role=doc.document_role.value,
            )
            if classification.mention_class in {
                EquipmentMentionClass.NON_PUMP_EQUIPMENT,
                EquipmentMentionClass.ACCESSORY,
            } and not sigs.equipment_tags:
                continue
            duty_flow = None
            duty_head = None
            for sc in sigs.scalars:
                u = sc.raw_unit.lower()
                if u in {"m3/h", "m³/h", "m3/hr", "gpm", "usgpm", "l/s", "l/h", "l/hr", "lph", "l/min", "lpm"} and duty_flow is None:
                    try:
                        val = float(sc.raw_value.replace(",", ""))
                        if u in {"gpm", "usgpm"}:
                            val *= 0.227125
                        elif u == "l/s":
                            val *= 3.6
                        elif u in {"l/min", "lpm"}:
                            val *= 0.06
                        elif u in {"l/h", "l/hr", "lph"}:
                            val /= 1000.0
                        duty_flow = val
                    except ValueError:
                        pass
                elif u in {"m", "ft"} and "head" in frag.original_text.lower() and duty_head is None:
                    try:
                        val = float(sc.raw_value.replace(",", ""))
                        if u == "ft":
                            val *= 0.3048
                        duty_head = val
                    except ValueError:
                        pass

            raw_names = list(sigs.pump_phrases)
            if not raw_names and inherited_ds_for_qty and active_names:
                raw_names = list(active_names)
            if not raw_names and frag.associated_table_headers:
                raw_names = [
                    p.split(":", 1)[1].strip()
                    for p in frag.original_text.split("|")
                    if p.lower().strip().startswith(("service:", "description:", "application:", "pump name:", "equipment:"))
                ]

            # Filter untagged generic plural family headings/vendor lists lacking any identity/duty/qty anchor
            if (
                not sigs.equipment_tags
                and not ds_refs
                and not boq_refs
                and not sigs.quantities
                and duty_flow is None
                and duty_head is None
                and classification.lifecycle_class == PumpLifecycleClass.NEW_EQUIPMENT
                and (
                    not raw_names
                    or all(nm.strip().lower().endswith("pumps") for nm in raw_names)
                )
            ):
                continue

            norm_tags = [normalize_tag(t) for t in sigs.equipment_tags]
            norm_names = [normalize_equipment_name(n) for n in raw_names if n]
            app_tokens = [
                tok
                for nm in norm_names
                for tok in nm.split()
            ]
            ev = EvidenceRef(
                evidence_id=str(uuid.uuid4()),
                source_fragment_id=frag.fragment_id,
                document_id=frag.document_id,
                coordinate=DocumentCoordinate(
                    document_id=frag.document_id,
                    page_number=frag.page_number,
                    sheet_name=frag.sheet_name,
                    cell_range=frag.cell_range,
                    bbox=frag.bbox,
                    text_span=TextSpanOffset(char_start=0, char_end=min(len(frag.original_text), 200)),
                ),
                text_span=TextSpanOffset(char_start=0, char_end=min(len(frag.original_text), 200)),
                exact_supporting_text=frag.original_text[:200],
                extraction_method=ExtractionMethod.RULES_DETERMINISTIC,
                support_kind=EvidenceSupportKind.EXACT_SOURCE_MATCH,
                source_content_hash=frag.content_hash,
                entity_binding_verified=bool(norm_tags or ds_refs or boq_refs),
                authority_rank=doc.revision_metadata.authority_rank,
            )

            mention = EquipmentMention(
                mention_id=f"m-{frag.fragment_id}",
                fragment_id=frag.fragment_id,
                document_id=frag.document_id,
                document_role=doc.document_role.value,
                authority_rank=doc.revision_metadata.authority_rank,
                raw_text=frag.original_text,
                equipment_tags=sigs.equipment_tags,
                normalized_tags=norm_tags,
                raw_names=raw_names,
                normalized_names=norm_names,
                datasheet_refs=ds_refs,
                boq_refs=boq_refs,
                application_tokens=app_tokens,
                location=loc,
                duty_flow_m3h=duty_flow,
                duty_head_m=duty_head,
                quantities=sigs.quantities,
                classification=classification,
                evidence=ev,
            )
            blocking_idx.add(mention)
            mentions_by_id[mention.mention_id] = mention

    id_res = resolve_pump_identities(blocking_idx, tender_id=tender_id)
    mentions_by_pump: dict[str, list[EquipmentMention]] = {}
    frag_to_pumps: dict[str, list[str]] = {}
    boq_frag_to_pumps: dict[str, list[str]] = {}

    for m_id, p_id in id_res.mention_to_pump_id.items():
        m = mentions_by_id[m_id]
        mentions_by_pump.setdefault(p_id, []).append(m)
        frag_to_pumps.setdefault(m.fragment_id, [])
        if p_id not in frag_to_pumps[m.fragment_id]:
            frag_to_pumps[m.fragment_id].append(p_id)
        if m.document_role == "boq_schedule" or m.boq_refs:
            boq_frag_to_pumps.setdefault(m.fragment_id, [])
            if p_id not in boq_frag_to_pumps[m.fragment_id]:
                boq_frag_to_pumps[m.fragment_id].append(p_id)

    quantities_by_pump: dict[str, ReconciledQuantities] = {}
    lookup_by_alias: dict[str, PumpEntityModel] = {}

    for pump in id_res.pumps:
        rec = reconcile_pump_quantities(pump, mentions_by_pump.get(pump.pump_id, []))
        quantities_by_pump[pump.pump_id] = rec
        for tag in pump.equipment_tags:
            lookup_by_alias[tag] = pump
            lookup_by_alias[normalize_tag(tag)] = pump
        for nm in [*pump.original_names, *pump.aliases]:
            lookup_by_alias[nm] = pump
            lookup_by_alias[normalize_equipment_name(nm)] = pump

    return PumpRegistryResult(
        pumps=id_res.pumps,
        quantities_by_pump=quantities_by_pump,
        fragment_to_pump_ids=frag_to_pumps,
        boq_fragment_to_pump_ids=boq_frag_to_pumps,
        ambiguity_findings=id_res.ambiguity_findings,
        lookup_by_alias=lookup_by_alias,
    )
