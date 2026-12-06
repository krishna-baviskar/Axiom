"""Disappearing-tender residual extractor inspecting uncovered spans for missed high-risk obligations."""

from __future__ import annotations

import hashlib
import re
import uuid

from axiom.compliance.models import (
    CommercialCategory,
    CommercialConditionModel,
    CommercialCriticality,
)
from axiom.documents.coordinates import DocumentCoordinate, TextSpanOffset
from axiom.documents.document_index import DocumentIndex
from axiom.documents.fragments import CanonicalFragment
from axiom.entities.models import PumpEntityModel
from axiom.requirements.evidence import EvidenceRef, EvidenceSupportKind, ExtractionMethod, RelevantContextRef
from axiom.requirements.models import (
    ComparisonOperator,
    LogicalConditionNode,
    ParameterRegistry,
    ParameterValueType,
    RequirementCategory,
    RequirementModality,
    TechnicalRequirementIR,
)
from axiom.requirements.statuses import EffectiveState, ResolutionStatus
from axiom.requirements.units import normalize_measurement
from axiom.zero_loss.audit_models import AtomicObligation, FragmentAccountingRecord

_RESIDUAL_COMMERCIAL_PATTERNS: list[tuple[re.Pattern[str], CommercialCategory, str, CommercialCriticality]] = [
    (
        re.compile(r"\b(summarily\s+rejected|shall\s+be\s+rejected|liable\s+for\s+rejection|disqualified|non[-\s]?responsive)\b", re.I),
        CommercialCategory.ARBITRARY_CUSTOM,
        "Bid rejection / disqualification trigger",
        CommercialCriticality.DEALBREAKER,
    ),
    (
        re.compile(r"\b(testing\s+charges?|cost\s+of\s+testing|witness(?:ed)?\s+test\w*|third[-\s]?party\s+inspection|tpi\s+charges|factory\s+acceptance\s+test)\b", re.I),
        CommercialCategory.EVALUATION_CRITERIA,
        "Testing & third-party inspection cost obligation",
        CommercialCriticality.HIGH,
    ),
    (
        re.compile(r"\b(average\s+annual\s+turnover|minimum\s+annual\s+turnover|net\s+worth|financial\s+eligibility|solvency)\b", re.I),
        CommercialCategory.FINANCIAL_ELIGIBILITY,
        "Minimum financial eligibility threshold",
        CommercialCriticality.DEALBREAKER,
    ),
    (
        re.compile(r"\b(warranty|defect\s+liability)\b", re.I),
        CommercialCategory.WARRANTY_DEFECT_LIABILITY,
        "Warranty & exception scope",
        CommercialCriticality.HIGH,
    ),
    (
        re.compile(r"\b(within\s+\d+\s+(?:days?|weeks?|months?)|no\s+later\s+than|prior\s+to\s+bid|valid\s+for\s+\d+\s+days)\b", re.I),
        CommercialCategory.VALIDITY_PERIOD,
        "Deadline / schedule / validity qualifier",
        CommercialCriticality.HIGH,
    ),
]

_EXCEPTION_SPAN_RE = re.compile(
    r"\b(except(?:\s+for)?|unless|excluding|other\s+than|save\s+for|provided\s+that|subject\s+to)\s+([^.;\n]{4,140})",
    re.I,
)
_DEADLINE_EXTRACT_RE = re.compile(
    r"\b(within\s+\d+\s+(?:calendar\s+|working\s+)?(?:days?|weeks?|months?)|no\s+later\s+than\s+[^.;,]{3,45}|prior\s+to\s+[^.;,]{3,45}|valid\s+for\s+\d+\s+\w+)\b",
    re.I,
)
_OR_BRANCH_SPLIT_RE = re.compile(r"(?:[;,]\s*)?\b(?:OR|alternatively)\b\s+|\s+\bor\s+equivalent\b", re.I)
_INLINE_PARAM_VAL_RE = re.compile(
    r"\b(rated\s+flow|flow\s+rate|total\s+dynamic\s+head|differential\s+head|npsha|design\s+pressure|"
    r"pumping\s+temperature|motor\s+power|efficiency)\s*[:=\-]?\s*(?:minimum|min|>=|at\s+least)?\s*"
    r"(\d+(?:\.\d+)?)\s*(m3/h|m³/h|gpm|usgpm|l/s|barg|bar|m|ft|kw|%|degc|°c)",
    re.I,
)


def _build_evidence(
    frag: CanonicalFragment,
    *,
    st: int,
    en: int,
    doc_index: DocumentIndex,
    pump_tag: str | None = None,
) -> EvidenceRef:
    doc = doc_index.get_document(frag.document_id)
    auth_rank = doc.revision_metadata.authority_rank if doc else 50
    excerpt = frag.original_text[st:en].strip() or frag.original_text[:200]
    ctx_refs: list[RelevantContextRef] = []
    if frag.heading_hierarchy:
        ctx_refs.append(
            RelevantContextRef(
                context_kind="section_heading",
                fragment_id=frag.fragment_id,
                document_id=frag.document_id,
                summary_text=" > ".join(frag.heading_hierarchy),
            )
        )
    if frag.associated_table_headers:
        ctx_refs.append(
            RelevantContextRef(
                context_kind="table_header",
                fragment_id=frag.fragment_id,
                document_id=frag.document_id,
                summary_text="; ".join(frag.associated_table_headers),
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
            text_span=TextSpanOffset(char_start=st, char_end=en),
            clause_ref=frag.clause_ref,
        ),
        text_span=TextSpanOffset(char_start=st, char_end=en),
        exact_supporting_text=excerpt[:240],
        extraction_method=ExtractionMethod.RULES_DETERMINISTIC,
        support_kind=EvidenceSupportKind.EXACT_SOURCE_MATCH,
        source_content_hash=frag.content_hash,
        relevant_context_refs=ctx_refs,
        entity_binding_verified=bool(pump_tag),
        authority_rank=auth_rank,
        weight=1.0,
    )


def recover_from_residuals(
    *,
    doc_index: DocumentIndex,
    fragment_records: list[FragmentAccountingRecord],
    atomic_obligations: list[AtomicObligation],
    technical_requirements: list[TechnicalRequirementIR],
    commercial_conditions: list[CommercialConditionModel],
    pumps: list[PumpEntityModel],
    tender_id: str,
    registry: ParameterRegistry,
) -> tuple[list[TechnicalRequirementIR], list[CommercialConditionModel], int]:
    """Analyze uncovered residual spans and protected qualifiers to recover missed obligations.

    Returns: (newly_recovered_technical, newly_recovered_commercial, qualifier_enrichments_count)
    """
    from axiom.intelligence.candidate_discovery import discover_candidates
    from axiom.intelligence.modality_detector import assess_commercial_criticality, detect_modality_and_observation

    new_tech: list[TechnicalRequirementIR] = []
    new_comm: list[CommercialConditionModel] = []
    enrichment_count = 0

    existing_tech_sigs = {
        (
            r.evidence_references[0].source_fragment_id if r.evidence_references else "",
            r.canonical_parameter_name,
            str(r.original_value).lower(),
        )
        for r in technical_requirements
    }
    existing_comm_sigs = {
        (
            c.evidence[0].source_fragment_id if c.evidence else "",
            c.category.value,
            c.original_obligation[:64].lower(),
        )
        for c in commercial_conditions
    }

    pumps_by_tag: dict[str, PumpEntityModel] = {}
    for p in pumps:
        for t in p.equipment_tags:
            pumps_by_tag[t.upper()] = p

    tech_by_frag: dict[str, list[TechnicalRequirementIR]] = {}
    for r in technical_requirements:
        for ev in r.evidence_references:
            tech_by_frag.setdefault(ev.source_fragment_id, []).append(r)

    comm_by_frag: dict[str, list[CommercialConditionModel]] = {}
    for c in commercial_conditions:
        for ev in c.evidence:
            comm_by_frag.setdefault(ev.source_fragment_id, []).append(c)

    for frec in fragment_records:
        if not frec.uncovered_spans:
            continue
        frag = doc_index.get_fragment(frec.fragment_id)
        if frag is None or frag.ocr_quality.is_unreadable_suspect:
            continue

        for iv in frec.uncovered_spans:
            residual_text = frag.original_text[iv.start : iv.end].strip()
            if len(residual_text) < 8:
                continue

            # 1. Recover missed exceptions onto existing fragment claims (never drop warranty/scope exceptions!)
            exc_matches = list(_EXCEPTION_SPAN_RE.finditer(residual_text))
            if exc_matches:
                for cond in comm_by_frag.get(frag.fragment_id, []):
                    for em in exc_matches:
                        exc_txt = em.group(0).strip()
                        if exc_txt not in cond.exceptions:
                            cond.exceptions.append(exc_txt)
                            enrichment_count += 1
                for req in tech_by_frag.get(frag.fragment_id, []):
                    for em in exc_matches:
                        exc_txt = em.group(0).strip()
                        if exc_txt not in req.exceptions:
                            req.exceptions.append(exc_txt)
                            enrichment_count += 1

            # 2. Recover missed deadline qualifiers onto existing fragment commercial claims
            dl_m = _DEADLINE_EXTRACT_RE.search(residual_text)
            if dl_m:
                dl_txt = dl_m.group(0).strip()
                for cond in comm_by_frag.get(frag.fragment_id, []):
                    if not cond.deadline:
                        cond.deadline = dl_txt
                        enrichment_count += 1

            # 3. Recover missed OR alternatives (preserving AND/OR logic instead of dropping second branch)
            if _OR_BRANCH_SPLIT_RE.search(residual_text):
                branches = [
                    b.strip(" ;,")
                    for b in _OR_BRANCH_SPLIT_RE.split(frag.original_text)
                    if b and len(b.strip(" ;,")) >= 3
                ]
                if len(branches) < 2:
                    branches = [b.strip(" ;,") for b in _OR_BRANCH_SPLIT_RE.split(residual_text) if b and len(b.strip(" ;,")) >= 3]
                if len(branches) >= 2:
                    for req in tech_by_frag.get(frag.fragment_id, []):
                        if req.logical_expression is None or req.logical_expression.node_type != "or":
                            req.logical_expression = LogicalConditionNode(
                                node_type="or",
                                children=[
                                    LogicalConditionNode(
                                        node_type="predicate",
                                        field=req.canonical_parameter_name,
                                        operator=req.comparison_operator,
                                        value=br,
                                        raw_clause=br[:180],
                                    )
                                    for br in branches[:4]
                                ],
                            )
                            enrichment_count += 1

            # 4. Recover missed rejection triggers / testing cost / financial thresholds / deadlines as CommercialConditionModel
            for pat, cat, label, default_crit in _RESIDUAL_COMMERCIAL_PATTERNS:
                if not pat.search(residual_text):
                    continue
                sig = (frag.fragment_id, cat.value, residual_text[:64].lower())
                if sig in existing_comm_sigs:
                    continue
                # Also avoid duplicating if identical condition already covers this exact span in comm_by_frag
                already_covered = any(
                    c.category == cat
                    and (
                        (cat == CommercialCategory.EVALUATION_CRITERIA and "test" in residual_text.lower() and "test" in c.original_obligation.lower())
                        or (cat == CommercialCategory.ARBITRARY_CUSTOM and "reject" in residual_text.lower() and c.consequence_of_noncompliance)
                    )
                    for c in comm_by_frag.get(frag.fragment_id, [])
                )
                if already_covered:
                    continue

                cands = discover_candidates(residual_text)
                mod = detect_modality_and_observation(residual_text)
                crit = assess_commercial_criticality(residual_text, cat.value)

                thresh = None
                unit_str = None
                norm_dec = None
                norm_unit = None
                op = ComparisonOperator.NONE
                if cands.currencies:
                    amt, cur = cands.currencies[0]
                    thresh = amt
                    unit_str = cur
                    op = ComparisonOperator.GTE if re.search(r"\b(min|at\s+least|>=)\b", residual_text, re.I) else ComparisonOperator.EQ
                    nrm = normalize_measurement(amt, cur)
                    norm_dec = nrm.normalized_decimal
                    norm_unit = nrm.normalized_unit
                elif cands.scalars:
                    sc = cands.scalars[0]
                    thresh = sc.raw_value
                    unit_str = sc.raw_unit
                    op = sc.operator
                    nrm = normalize_measurement(sc.raw_value, sc.raw_unit)
                    norm_dec = nrm.normalized_decimal
                    norm_unit = nrm.normalized_unit

                cons_m = re.search(
                    r"\b(summarily\s+rejected|shall\s+be\s+rejected|liable\s+for\s+rejection|disqualif\w*|forfeit\w*)\b",
                    residual_text,
                    re.I,
                )
                branches = [b.strip() for b in _OR_BRANCH_SPLIT_RE.split(residual_text) if b and len(b.strip()) >= 4]
                logic_tree = (
                    LogicalConditionNode(
                        node_type="or",
                        children=[
                            LogicalConditionNode(
                                node_type="predicate",
                                field=cat.value,
                                operator=op,
                                value=br[:120],
                                raw_clause=br[:180],
                            )
                            for br in branches
                        ],
                    )
                    if len(branches) >= 2
                    else None
                )
                recovered_cond = CommercialConditionModel(
                    condition_id=str(
                        uuid.uuid5(
                            uuid.NAMESPACE_URL,
                            f"res_comm:{frag.fragment_id}:{cat.value}:{iv.start}:{iv.end}",
                        )
                    ),
                    tender_id=tender_id,
                    category=cat,
                    custom_category_label=label if cat == CommercialCategory.ARBITRARY_CUSTOM else None,
                    original_obligation=residual_text,
                    responsible_party="Purchaser / Owner"
                    if re.search(r"\b(purchaser|owner|client)\s+shall\b", residual_text, re.I)
                    else "Bidder / Vendor",
                    required_action=residual_text[:220],
                    threshold=norm_dec if norm_dec is not None else thresh,
                    operator=op,
                    measurement_unit=unit_str,
                    normalized_threshold=norm_dec,
                    normalized_unit=norm_unit,
                    deadline=dl_m.group(0).strip() if dl_m else (cands.dates[0] if cands.dates else None),
                    exceptions=[em.group(0).strip() for em in exc_matches],
                    consequence_of_noncompliance=cons_m.group(0).strip() if cons_m else None,
                    criticality=default_crit if crit.criticality == CommercialCriticality.MEDIUM else crit.criticality,
                    criticality_reason=f"[Residual recovery] {label}: {crit.reason}",
                    logical_condition_tree=logic_tree,
                    evidence=[_build_evidence(frag, st=iv.start, en=iv.end, doc_index=doc_index)],
                    resolution_status=ResolutionStatus.STATED,
                )
                new_comm.append(recovered_cond)
                existing_comm_sigs.add(sig)
                comm_by_frag.setdefault(frag.fragment_id, []).append(recovered_cond)
                break

            # 5. Recover missed inline technical requirements inside uncovered residual sub-clauses
            frag_cands = discover_candidates(frag.original_text)
            pump_id: str | None = None
            pump_tag: str | None = None
            for t in frag_cands.equipment_tags:
                if t.upper() in pumps_by_tag:
                    pump_id = pumps_by_tag[t.upper()].pump_id
                    pump_tag = t
                    break

            for pm in _INLINE_PARAM_VAL_RE.finditer(residual_text):
                raw_key = pm.group(1).strip().lower()
                raw_val = pm.group(2).strip()
                raw_unit = pm.group(3).strip()
                if "flow" in raw_key:
                    param_key, cat, target_unit = "rated_flow", RequirementCategory.HYDRAULIC, "m^3/h"
                elif "head" in raw_key:
                    param_key, cat, target_unit = "differential_head", RequirementCategory.HYDRAULIC, "m"
                elif "npsh" in raw_key:
                    param_key, cat, target_unit = "npsha", RequirementCategory.HYDRAULIC, "m"
                elif "pressure" in raw_key:
                    param_key, cat, target_unit = "design_pressure", RequirementCategory.HYDRAULIC, "barg"
                elif "temp" in raw_key:
                    param_key, cat, target_unit = "pumping_temperature", RequirementCategory.FLUID_PROPERTIES, "degC"
                elif "power" in raw_key:
                    param_key, cat, target_unit = "motor_power", RequirementCategory.DRIVER_ELECTRICAL, "kW"
                else:
                    param_key, cat, target_unit = "efficiency", RequirementCategory.HYDRAULIC, "%"

                tsig = (frag.fragment_id, param_key, raw_val.lower())
                if tsig in existing_tech_sigs:
                    continue
                nrm = normalize_measurement(raw_val, raw_unit, preferred_target_unit=target_unit)
                mod = detect_modality_and_observation(residual_text)
                op = ComparisonOperator.GTE if re.search(r"\b(minimum|min|>=|at\s+least)\b", pm.group(0), re.I) else ComparisonOperator.EQ
                rec_tech = TechnicalRequirementIR(
                    requirement_id=str(
                        uuid.uuid5(uuid.NAMESPACE_URL, f"res_tech:{frag.fragment_id}:{param_key}:{iv.start}:{pm.start()}")
                    ),
                    tender_id=tender_id,
                    associated_pump_id=pump_id,
                    project_scope="pump" if pump_id else "project_wide",
                    category=cat,
                    canonical_parameter_name=param_key,
                    original_wording=residual_text,
                    original_value=raw_val,
                    original_unit=raw_unit,
                    normalized_value=nrm.normalized_decimal,
                    normalized_unit=nrm.normalized_unit,
                    value_type=ParameterValueType.SCALAR,
                    comparison_operator=op,
                    modality=RequirementModality.INFORMATIONAL if mod.is_environmental_observation else mod.modality,
                    exceptions=[em.group(0).strip() for em in exc_matches],
                    evidence_references=[
                        _build_evidence(frag, st=iv.start, en=iv.end, doc_index=doc_index, pump_tag=pump_tag)
                    ],
                    effective_state=EffectiveState.EFFECTIVE,
                    resolution_status=ResolutionStatus.STATED,
                    semantic_fingerprint=hashlib.sha256(f"{pump_id}|{param_key}|{raw_val}".encode()).hexdigest(),
                )
                new_tech.append(rec_tech)
                existing_tech_sigs.add(tsig)

    return (new_tech, new_comm, enrichment_count)
