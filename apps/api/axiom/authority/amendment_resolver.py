"""Surgical amendment compiler applying changes only to affected scopes and preserving history."""

from __future__ import annotations

import hashlib
import re
import uuid
from dataclasses import dataclass, field

from axiom.authority.amendment_parser import AmendmentChangeType, AmendmentInstruction
from axiom.compliance.deadline_tracker import match_schedule_label, parse_schedule_date
from axiom.compliance.models import CommercialCategory, CommercialConditionModel
from axiom.documents.coordinates import DocumentCoordinate, TextSpanOffset
from axiom.documents.document_index import DocumentIndex
from axiom.entities.models import PumpEntityModel
from axiom.entities.relationship_graph import GraphEdgeRecord, RelationType
from axiom.requirements.evidence import EvidenceRef, EvidenceSupportKind, ExtractionMethod
from axiom.requirements.models import (
    ComparisonOperator,
    LogicalConditionNode,
    ParameterValueType,
    RequirementCategory,
    RequirementRevisionRecord,
    TechnicalRequirementIR,
)
from axiom.requirements.statuses import EffectiveState, ResolutionStatus
from axiom.requirements.units import normalize_measurement


@dataclass(slots=True)
class AmendmentApplicationResult:
    applied_edges: list[GraphEdgeRecord] = field(default_factory=list)
    unmatched_amendments: list[AmendmentInstruction] = field(default_factory=list)
    mismatch_warnings: list[str] = field(default_factory=list)
    revisions_recorded: int = 0


_LOCAL_CLAUSE_RE = re.compile(r"\b(?:Clause|Section|Article|Item)\s+(\d+(?:\.\d+){0,4})\b", re.I)


def _requirement_matches_instruction(
    req: TechnicalRequirementIR,
    ins: AmendmentInstruction,
    pumps_by_id: dict[str, PumpEntityModel],
    doc_index: DocumentIndex,
) -> bool:
    ds_targets = set(re.findall(r"\bDS[-\s]*(\d+[A-Z]?)\b", ins.original_wording or "", re.I))
    # 1. Equipment scope must match when amendment names specific tags or DS numbers!
    if ins.target_equipment_tags or ds_targets:
        if not req.associated_pump_id or req.associated_pump_id not in pumps_by_id:
            return False
        pump = pumps_by_id[req.associated_pump_id]
        pump_tags = {t.upper() for t in pump.equipment_tags}
        pump_ds = {d.upper().replace("DS-", "") for d in pump.datasheet_refs}
        tag_ok = bool(pump_tags & {t.upper() for t in ins.target_equipment_tags})
        ds_ok = bool(pump_ds & {d.upper() for d in ds_targets})
        if not (tag_ok or ds_ok):
            return False

    # 2. If amendment specifies an explicit parameter hint (e.g. rated_flow vs differential_head), enforce it
    _PARAM_FAMILY_MAP = {
        "rated_total_head": "differential_head",
        "rated_head": "differential_head",
        "total_dynamic_head": "differential_head",
        "rated_capacity": "rated_flow",
    }
    req_param = _PARAM_FAMILY_MAP.get(req.canonical_parameter_name, req.canonical_parameter_name)
    hint_param = _PARAM_FAMILY_MAP.get(ins.target_parameter_hint or "", ins.target_parameter_hint)
    param_match = bool(hint_param and req_param == hint_param)
    if hint_param and not param_match:
        return False

    # 3. Check sentence-level clause first so multi-clause PDF blocks stay surgically isolated
    local_cm = _LOCAL_CLAUSE_RE.search(req.original_wording)
    if local_cm and ins.affected_clause_ref and local_cm.group(1) != ins.affected_clause_ref:
        # Allow DS-scoped / parameter-matched table rows ("Sr.: 8 | Parameter: Rated head...") whose
        # table row serial number differs from the tender's Section/Clause reference.
        if not (param_match and (ins.target_equipment_tags or ds_targets)):
            return False

    clause_match = bool(local_cm and ins.affected_clause_ref and local_cm.group(1) == ins.affected_clause_ref)
    if not clause_match and not local_cm and ins.affected_clause_ref and req.evidence_references:
        for ev in req.evidence_references:
            frag = doc_index.get_fragment(ev.source_fragment_id)
            if ev.coordinate.clause_ref and ins.affected_clause_ref == ev.coordinate.clause_ref:
                clause_match = True
                break
            if frag and frag.clause_ref and ins.affected_clause_ref == frag.clause_ref:
                clause_match = True
                break

    old_val_match = bool(
        ins.old_value_text
        and ins.old_value_text.lower() in f"{req.original_value} {req.original_unit or ''} {req.original_wording}".lower()
    )
    if ins.old_value_text and not old_val_match and not param_match:
        return False
    return param_match or clause_match or old_val_match


def _commercial_matches_instruction(
    cond: CommercialConditionModel,
    ins: AmendmentInstruction,
    doc_index: DocumentIndex,
) -> bool:
    if ins.target_equipment_tags:
        return False
    if ins.target_parameter_hint and cond.category.value != ins.target_parameter_hint:
        # Technical pump parameters (e.g. differential_head, rated_flow) must never overwrite commercial clauses
        if ins.target_parameter_hint in {
            "rated_flow",
            "minimum_flow",
            "maximum_flow",
            "differential_head",
            "npsha",
            "npshr_limit",
            "motor_power",
            "efficiency",
            "fluid_density",
            "pumping_temperature",
            "viscosity",
        }:
            return False
    if ins.change_type == AmendmentChangeType.DEADLINE_EXTENSION:
        old_date = parse_schedule_date(ins.old_value_text or "")
        current_date = parse_schedule_date(cond.deadline or cond.original_obligation)
        if not old_date or old_date != current_date:
            return False
        amendment_label = match_schedule_label(ins.original_wording)
        condition_label = match_schedule_label(cond.original_obligation)
        return bool(amendment_label and condition_label and amendment_label[0] == condition_label[0])
    if ins.target_parameter_hint and cond.category.value == ins.target_parameter_hint:
        return True
    if ins.affected_clause_ref:
        for ev in cond.evidence:
            frag = doc_index.get_fragment(ev.source_fragment_id)
            if (ev.coordinate.clause_ref and ins.affected_clause_ref == ev.coordinate.clause_ref) or (
                frag and frag.clause_ref and ins.affected_clause_ref == frag.clause_ref
            ):
                return True
    if ins.old_value_text and ins.old_value_text.lower() in cond.original_obligation.lower():
        return True
    return False


def _make_amendment_evidence(
    ins: AmendmentInstruction,
    doc_index: DocumentIndex,
) -> EvidenceRef | None:
    frag = doc_index.get_fragment(ins.source_fragment_id)
    doc = doc_index.get_document(ins.source_document_id)
    if frag is None or doc is None:
        return None
    return EvidenceRef(
        evidence_id=str(uuid.uuid4()),
        source_fragment_id=frag.fragment_id,
        document_id=doc.document_id,
        coordinate=DocumentCoordinate(
            document_id=doc.document_id,
            page_number=frag.page_number,
            sheet_name=frag.sheet_name,
            cell_range=frag.cell_range,
            bbox=frag.bbox,
            text_span=TextSpanOffset(char_start=0, char_end=min(len(frag.original_text), 220)),
            clause_ref=ins.affected_clause_ref or frag.clause_ref,
        ),
        text_span=TextSpanOffset(char_start=0, char_end=min(len(frag.original_text), 220)),
        exact_supporting_text=frag.original_text[:220],
        extraction_method=ExtractionMethod.RULES_DETERMINISTIC,
        support_kind=EvidenceSupportKind.CORRIGENDUM_OVERRIDE,
        source_content_hash=frag.content_hash,
        entity_binding_verified=True,
        authority_rank=doc.revision_metadata.authority_rank,
    )


def apply_amendments(
    instructions: list[AmendmentInstruction],
    *,
    technical_requirements: list[TechnicalRequirementIR],
    commercial_conditions: list[CommercialConditionModel],
    pumps: list[PumpEntityModel],
    doc_index: DocumentIndex,
    tender_id: str,
) -> AmendmentApplicationResult:
    """Apply parsed amendment instructions surgically while preserving unaffected clauses and full history."""
    from axiom.intelligence.candidate_discovery import discover_candidates

    res = AmendmentApplicationResult()
    pumps_by_id = {p.pump_id: p for p in pumps}

    # Initialize base revision history (rev 1) cleanly if missing
    for req in technical_requirements:
        if not req.revision_history and req.evidence_references:
            req.revision_history.append(
                RequirementRevisionRecord(
                    revision_num=1,
                    source_document_id=req.evidence_references[0].document_id,
                    source_fragment_id=req.evidence_references[0].source_fragment_id,
                    change_type="created",
                    new_value_summary=f"{req.original_value} {req.original_unit or ''}".strip(),
                    rationale="Base tender specification.",
                )
            )
            req.revision_metadata = req.revision_history[0]

    for cond in commercial_conditions:
        if not cond.revision_history and cond.evidence:
            cond.revision_history.append(
                RequirementRevisionRecord(
                    revision_num=1,
                    source_document_id=cond.evidence[0].document_id,
                    source_fragment_id=cond.evidence[0].source_fragment_id,
                    change_type="created",
                    new_value_summary=str(cond.threshold or cond.required_action[:100]),
                    rationale="Base tender commercial condition.",
                )
            )

    for ins in instructions:
        if ins.source_document_id == "" or ins.source_fragment_id == "":
            continue
        matched_any = False
        amend_ev = _make_amendment_evidence(ins, doc_index)

        for req in technical_requirements:
            # Do not let an amendment rewrite an item extracted from that exact same amendment fragment
            if req.evidence_references and req.evidence_references[0].source_fragment_id == ins.source_fragment_id:
                continue
            if not _requirement_matches_instruction(req, ins, pumps_by_id, doc_index):
                continue

            matched_any = True
            prev_summary = f"{req.original_value} {req.original_unit or ''}".strip()

            if ins.old_value_text and ins.old_value_text.lower() not in f"{prev_summary} {req.original_wording}".lower():
                res.mismatch_warnings.append(
                    f"Amendment {ins.amendment_id} expected old value '{ins.old_value_text}' on {req.canonical_parameter_name}, found '{prev_summary}'."
                )

            if ins.change_type == AmendmentChangeType.DELETION:
                req.effective_state = EffectiveState.WITHDRAWN
                req.current_revision_num += 1
                rev = RequirementRevisionRecord(
                    revision_num=req.current_revision_num,
                    source_document_id=ins.source_document_id,
                    source_fragment_id=ins.source_fragment_id,
                    change_type="superseded",
                    previous_value_summary=prev_summary,
                    new_value_summary="[DELETED BY AMENDMENT]",
                    rationale=ins.original_wording[:240],
                    effective_date_str=ins.effective_date_str,
                )
                req.revision_history.append(rev)
                req.revision_metadata = rev
                res.revisions_recorded += 1

            elif ins.change_type == AmendmentChangeType.CONDITIONAL_MODIFICATION:
                req.exceptions.append(ins.condition_text or ins.original_wording)
                req.logical_expression = LogicalConditionNode(
                    node_type="and",
                    children=[
                        LogicalConditionNode(
                            node_type="predicate",
                            field=req.canonical_parameter_name,
                            operator=req.comparison_operator,
                            value=str(req.normalized_value or req.original_value),
                            unit=req.normalized_unit or req.original_unit,
                            raw_clause=req.original_wording[:160],
                        ),
                        LogicalConditionNode(
                            node_type="predicate",
                            field="amendment_condition",
                            operator=ComparisonOperator.MATCHES,
                            value=ins.condition_text or ins.original_wording[:160],
                            raw_clause=ins.original_wording[:160],
                        ),
                    ],
                )
                req.current_revision_num += 1
                rev = RequirementRevisionRecord(
                    revision_num=req.current_revision_num,
                    source_document_id=ins.source_document_id,
                    source_fragment_id=ins.source_fragment_id,
                    change_type="amended",
                    previous_value_summary=prev_summary,
                    new_value_summary=f"{prev_summary} [Condition: {ins.condition_text or ins.original_wording[:80]}]",
                    rationale=ins.original_wording[:240],
                    effective_date_str=ins.effective_date_str,
                )
                req.revision_history.append(rev)
                req.revision_metadata = rev
                res.revisions_recorded += 1

            elif ins.change_type in {AmendmentChangeType.REPLACEMENT, AmendmentChangeType.QUANTITY_CHANGE} and ins.new_value_text:
                candidate_text = re.sub(
                    r"(?<=\d)\s*([A-Za-z/%0-9\u00b3]+)\s+(to|[-\u2013\u2014])\s*(?=[+-]?\d+(?:[.,]\d+)?\s*\1\b)",
                    r" \2 ",
                    ins.new_value_text,
                    flags=re.I,
                )
                cands = discover_candidates(candidate_text)
                if cands.ranges:
                    rng = cands.ranges[0]
                    lo_norm = normalize_measurement(rng.lower_str or "", rng.raw_unit, preferred_target_unit=req.normalized_unit)
                    hi_norm = normalize_measurement(rng.upper_str or "", rng.raw_unit, preferred_target_unit=req.normalized_unit)
                    req.original_value = rng.raw_value
                    req.original_unit = rng.raw_unit
                    req.normalized_value = f"{lo_norm.normalized_decimal} - {hi_norm.normalized_decimal}"
                    req.normalized_unit = lo_norm.normalized_unit
                    req.lower_bound = lo_norm.normalized_decimal
                    req.upper_bound = hi_norm.normalized_decimal
                    req.value_type = ParameterValueType.RANGE
                    req.comparison_operator = ComparisonOperator.BETWEEN
                elif cands.scalars:
                    sc = cands.scalars[0]
                    norm = normalize_measurement(sc.raw_value, sc.raw_unit, preferred_target_unit=req.normalized_unit)
                    req.original_value = sc.raw_value
                    req.original_unit = sc.raw_unit
                    req.normalized_value = norm.normalized_decimal
                    req.normalized_unit = norm.normalized_unit
                else:
                    req.original_value = ins.new_value_text
                    req.normalized_value = ins.new_value_text
                req.original_wording = ins.new_value_text if ins.original_wording.startswith(("Sr.", "Reference:")) else ins.original_wording
                req.current_revision_num += 1
                new_summary = f"{req.original_value} {req.original_unit or ''}".strip()
                rev = RequirementRevisionRecord(
                    revision_num=req.current_revision_num,
                    source_document_id=ins.source_document_id,
                    source_fragment_id=ins.source_fragment_id,
                    change_type="amended",
                    previous_value_summary=prev_summary,
                    new_value_summary=new_summary,
                    rationale=ins.original_wording[:240],
                    effective_date_str=ins.effective_date_str,
                )
                req.revision_history.append(rev)
                req.revision_metadata = rev
                res.revisions_recorded += 1

            elif ins.change_type == AmendmentChangeType.CLARIFICATION:
                req.current_revision_num += 1
                rev = RequirementRevisionRecord(
                    revision_num=req.current_revision_num,
                    source_document_id=ins.source_document_id,
                    source_fragment_id=ins.source_fragment_id,
                    change_type="clarified",
                    previous_value_summary=prev_summary,
                    new_value_summary=prev_summary,
                    rationale=ins.original_wording[:240],
                    effective_date_str=ins.effective_date_str,
                )
                req.revision_history.append(rev)
                req.revision_metadata = rev
                res.revisions_recorded += 1

            if amend_ev and amend_ev.source_fragment_id not in {e.source_fragment_id for e in req.evidence_references}:
                req.evidence_references.append(amend_ev)

            res.applied_edges.append(
                GraphEdgeRecord(
                    source_type="fragment",
                    source_id=ins.source_fragment_id,
                    target_type="requirement",
                    target_id=req.requirement_id,
                    relation_type=RelationType.AMENDMENT_SUPERSEDES_REQUIREMENT,
                    metadata={"change_type": ins.change_type.value, "sequence": ins.amendment_sequence},
                )
            )

        for cond in commercial_conditions:
            if cond.evidence and cond.evidence[0].source_fragment_id == ins.source_fragment_id:
                continue
            if not _commercial_matches_instruction(cond, ins, doc_index):
                continue
            matched_any = True
            prev_c = str(cond.threshold or cond.deadline or cond.required_action[:80])
            if ins.change_type == AmendmentChangeType.DEADLINE_EXTENSION and ins.new_value_text:
                prev_c = cond.deadline or ins.old_value_text or cond.original_obligation
                cond.deadline = ins.new_value_text
                cond.effective_version += 1
                cond.revision_history.append(
                    RequirementRevisionRecord(
                        revision_num=cond.effective_version,
                        source_document_id=ins.source_document_id,
                        source_fragment_id=ins.source_fragment_id,
                        change_type="amended",
                        previous_value_summary=prev_c,
                        new_value_summary=ins.new_value_text,
                        rationale=ins.original_wording[:240],
                        effective_date_str=ins.effective_date_str,
                    )
                )
                res.revisions_recorded += 1
            elif ins.change_type == AmendmentChangeType.DELETION:
                cond.effective_state = EffectiveState.WITHDRAWN
                cond.effective_version += 1
                cond.revision_history.append(
                    RequirementRevisionRecord(
                        revision_num=cond.effective_version,
                        source_document_id=ins.source_document_id,
                        source_fragment_id=ins.source_fragment_id,
                        change_type="superseded",
                        previous_value_summary=prev_c,
                        new_value_summary="[DELETED BY AMENDMENT]",
                        rationale=ins.original_wording[:240],
                        effective_date_str=ins.effective_date_str,
                    )
                )
                res.revisions_recorded += 1
            elif ins.change_type == AmendmentChangeType.REPLACEMENT and ins.new_value_text:
                cands = discover_candidates(ins.new_value_text)
                if cands.currencies:
                    amt, cur = cands.currencies[0]
                    norm = normalize_measurement(amt, cur)
                    cond.threshold = norm.normalized_decimal or amt
                    cond.measurement_unit = cur
                    cond.normalized_threshold = norm.normalized_decimal
                    cond.normalized_unit = norm.normalized_unit
                elif cands.scalars:
                    sc = cands.scalars[0]
                    norm = normalize_measurement(sc.raw_value, sc.raw_unit)
                    cond.threshold = norm.normalized_decimal or sc.raw_value
                    cond.measurement_unit = sc.raw_unit
                    cond.normalized_threshold = norm.normalized_decimal
                    cond.normalized_unit = norm.normalized_unit
                cond.original_obligation = ins.original_wording
                cond.effective_version += 1
                cond.revision_history.append(
                    RequirementRevisionRecord(
                        revision_num=cond.effective_version,
                        source_document_id=ins.source_document_id,
                        source_fragment_id=ins.source_fragment_id,
                        change_type="amended",
                        previous_value_summary=prev_c,
                        new_value_summary=str(cond.threshold or ins.new_value_text),
                        rationale=ins.original_wording[:240],
                        effective_date_str=ins.effective_date_str,
                    )
                )
                res.revisions_recorded += 1

            if amend_ev and amend_ev.source_fragment_id not in {e.source_fragment_id for e in cond.evidence}:
                cond.evidence.append(amend_ev)

            res.applied_edges.append(
                GraphEdgeRecord(
                    source_type="fragment",
                    source_id=ins.source_fragment_id,
                    target_type="commercial_condition",
                    target_id=cond.condition_id,
                    relation_type=RelationType.AMENDMENT_SUPERSEDES_REQUIREMENT,
                    metadata={"change_type": ins.change_type.value, "sequence": ins.amendment_sequence},
                )
            )

        # Addition creates a brand-new requirement/commercial condition cleanly when no base target matched
        if ins.change_type == AmendmentChangeType.ADDITION and amend_ev:
            matched_any = True
            cands = discover_candidates(ins.original_wording)
            if ins.target_parameter_hint and ins.target_parameter_hint in {"validity_period", "bid_bond_emd"}:
                commercial_conditions.append(
                    CommercialConditionModel(
                        condition_id=str(uuid.uuid4()),
                        tender_id=tender_id,
                        category=CommercialCategory(ins.target_parameter_hint),
                        original_obligation=ins.original_wording,
                        responsible_party="Bidder",
                        required_action=ins.original_wording[:200],
                        criticality_reason="Added by tender amendment",
                        evidence=[amend_ev],
                        revision_history=[
                            RequirementRevisionRecord(
                                revision_num=1,
                                source_document_id=ins.source_document_id,
                                source_fragment_id=ins.source_fragment_id,
                                change_type="created",
                                new_value_summary=ins.original_wording[:120],
                                rationale="Added by tender amendment.",
                                effective_date_str=ins.effective_date_str,
                            )
                        ],
                    )
                )
            else:
                val = cands.scalars[0].raw_value if cands.scalars else ins.original_wording[:120]
                unit = cands.scalars[0].raw_unit if cands.scalars else None
                norm = normalize_measurement(val, unit) if unit else None
                target_pump_id = None
                if ins.target_equipment_tags:
                    for p in pumps:
                        if set(p.equipment_tags) & set(ins.target_equipment_tags):
                            target_pump_id = p.pump_id
                            break
                technical_requirements.append(
                    TechnicalRequirementIR(
                        requirement_id=str(uuid.uuid4()),
                        tender_id=tender_id,
                        associated_pump_id=target_pump_id,
                        project_scope="pump" if target_pump_id else "project_wide",
                        category=RequirementCategory.UNUSUAL_BESPOKE,
                        canonical_parameter_name=ins.target_parameter_hint or "amendment_addition",
                        original_wording=ins.original_wording,
                        original_value=val,
                        original_unit=unit,
                        normalized_value=norm.normalized_decimal if norm else val,
                        normalized_unit=norm.normalized_unit if norm else unit,
                        value_type=ParameterValueType.SCALAR if norm else ParameterValueType.TEXTUAL,
                        evidence_references=[amend_ev],
                        resolution_status=ResolutionStatus.STATED,
                        revision_history=[
                            RequirementRevisionRecord(
                                revision_num=1,
                                source_document_id=ins.source_document_id,
                                source_fragment_id=ins.source_fragment_id,
                                change_type="created",
                                new_value_summary=f"{val} {unit or ''}".strip(),
                                rationale="Added by tender amendment.",
                                effective_date_str=ins.effective_date_str,
                            )
                        ],
                        semantic_fingerprint=hashlib.sha256(ins.original_wording.encode()).hexdigest(),
                    )
                )
            res.revisions_recorded += 1

        if not matched_any:
            res.unmatched_amendments.append(ins)

    return res

