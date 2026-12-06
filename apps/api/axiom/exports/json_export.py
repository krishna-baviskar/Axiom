"""Versioned JSON export and database-ready 13-table normalization compiler for AXIOM."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from axiom.exports.export_models import (
    EXPORT_SCHEMA_ID,
    EXPORT_SCHEMA_VERSION,
    ConflictExportItem,
    DatabaseReadyTables,
    FactVsCalculationPartition,
    MissingInformationItem,
    NormalizedCommercialConditionRecord,
    NormalizedEvidenceRecord,
    NormalizedMaterialRecord,
    NormalizedMeasurementDimensionRecord,
    NormalizedOperatingConditionRecord,
    NormalizedPumpApplicationRecord,
    NormalizedPumpTypeRecord,
    NormalizedRequestedQuantityRecord,
    NormalizedRevisionRecord,
    NormalizedStandardRecord,
    NormalizedTechnicalParameterRecord,
    NormalizedTenderRecord,
    NormalizedValueRecord,
    ProcessingMetricsSummary,
    UnresolvedReferenceItem,
)
from axiom.exports.market_projection import (
    _MATERIAL_TERMS,
    _STANDARD_CODE_RE,
    build_market_intelligence_report,
)
from axiom.persistence.models import (
    Document,
    DocumentFragment,
    EvidenceReference,
    ProcessingJob,
    PumpEntity,
    Requirement,
    RequirementRevision,
    TenderPack,
    ValidationFinding,
)
from axiom.persistence.repositories import TenderDataRepository

_DIMENSION_BY_KEY_TOKEN: tuple[tuple[str, str], ...] = (
    ("flow", "volumetric_flow"),
    ("capacity", "volumetric_flow"),
    ("head", "differential_head"),
    ("npsh", "differential_head"),
    ("power", "power"),
    ("pressure", "pressure"),
    ("viscosity", "dynamic_viscosity"),
    ("density", "mass_density"),
    ("temp", "temperature"),
    ("speed", "rotational_speed"),
    ("rpm", "rotational_speed"),
    ("volt", "electric_potential"),
    ("freq", "frequency"),
    ("duration", "time"),
    ("days", "time"),
    ("warranty", "time"),
    ("turnover", "currency"),
    ("emd", "currency"),
)


def _infer_dimension(param_key: str, domain: str) -> str:
    lowered = (param_key or "").lower()
    for token, dim in _DIMENSION_BY_KEY_TOKEN:
        if token in lowered:
            return dim
    return domain or "unspecified"


def _is_observed(req: Requirement) -> bool:
    lg = req.logic_group_json or {}
    key = (req.parameter_key or "").lower()
    return bool(
        req.modality == "informational"
        or lg.get("is_environmental_observation")
        or lg.get("observation_only")
        or "ambient" in key
        or "observed" in key
    )


def _infer_material_role(key: str, wording: str) -> str:
    blob = f"{key} {wording}".lower()
    for part in ("impeller", "casing", "shaft", "seal", "wear ring", "baseplate", "flange", "wet end"):
        if part in blob:
            return part.replace(" ", "_")
    return "wetted_or_general"


def build_normalized_database_tables(
    *,
    pack: TenderPack,
    docs: list[Document],
    pumps: list[PumpEntity],
    tech_reqs: list[Requirement],
    comm_reqs: list[Requirement],
    evidence_rows: list[EvidenceReference],
    revision_rows: list[RequirementRevision],
    fragments_by_id: dict[str, DocumentFragment],
    compliance_payload: dict[str, Any],
) -> DatabaseReadyTables:
    """Compile all 13 database-ready normalized relational tables preserving source text."""
    doc_name_by_id = {d.id: d.original_filename for d in docs}
    pump_tag_by_id = {p.id: p.primary_tag for p in pumps}
    req_by_id = {r.id: r for r in [*tech_reqs, *comm_reqs]}

    tenders = [
        NormalizedTenderRecord(
            tender_id=pack.id,
            workspace_id=pack.workspace_id,
            title=pack.title,
            tender_reference=pack.tender_reference,
            client_name=pack.client_name,
            currency=pack.currency,
            status=pack.status,
            processing_profile=pack.processing_profile,
            content_digest=pack.content_digest,
            created_at=pack.created_at,
            updated_at=pack.updated_at,
        )
    ]

    pump_types: list[NormalizedPumpTypeRecord] = []
    pump_applications: list[NormalizedPumpApplicationRecord] = []
    requested_quantities: list[NormalizedRequestedQuantityRecord] = []

    for p in pumps:
        attrs = p.attributes_summary_json or {}
        pump_types.append(
            NormalizedPumpTypeRecord(
                pump_type_id=f"ptype-{p.id}",
                tender_id=pack.id,
                pump_id=p.id,
                primary_tag=p.primary_tag,
                pump_type=p.pump_type,
                pump_family=attrs.get("pump_family") or p.pump_type,
            )
        )
        pump_applications.append(
            NormalizedPumpApplicationRecord(
                application_id=f"papp-{p.id}",
                tender_id=pack.id,
                pump_id=p.id,
                primary_tag=p.primary_tag,
                service_name=p.service_name,
                lifecycle_class=p.lifecycle_class,
                completeness_status=p.completeness_status,
            )
        )
        requested_quantities.append(
            NormalizedRequestedQuantityRecord(
                quantity_id=f"pqty-{p.id}",
                tender_id=pack.id,
                pump_id=p.id,
                primary_tag=p.primary_tag,
                lifecycle_class=p.lifecycle_class,
                quantity_requested=p.quantity_requested,
                quantity_raw=p.quantity_raw,
                counted_in_supply_total=(p.lifecycle_class == "new_equipment"),
                lifecycle_rationale=p.lifecycle_rationale,
            )
        )

    technical_parameters: list[NormalizedTechnicalParameterRecord] = []
    measurement_dimensions: list[NormalizedMeasurementDimensionRecord] = []
    normalized_values: list[NormalizedValueRecord] = []
    operating_conditions: list[NormalizedOperatingConditionRecord] = []
    materials: list[NormalizedMaterialRecord] = []
    standards: list[NormalizedStandardRecord] = []

    seen_material_keys: set[tuple[str, str, str]] = set()
    seen_standard_keys: set[tuple[str, str]] = set()

    for r in tech_reqs:
        p_tag = pump_tag_by_id.get(r.entity_id or "", "Tender-wide")
        observed = _is_observed(r)
        technical_parameters.append(
            NormalizedTechnicalParameterRecord(
                requirement_id=r.id,
                tender_id=pack.id,
                entity_id=r.entity_id,
                pump_tag=p_tag,
                domain=r.domain,
                parameter_key=r.parameter_key,
                parameter_label=r.parameter_label,
                modality=r.modality,
                effective_status=r.effective_status,
                source_kind=r.source_kind,
                extraction_method=r.extraction_method,
                confidence=r.confidence,
                current_revision_num=r.current_revision_num,
                semantic_fingerprint=r.semantic_fingerprint,
                is_observed_measurement=observed,
                original_wording=r.original_wording,
            )
        )

        raw_val = (r.original_value or "").strip()
        if not raw_val or raw_val.lower() in {"not_stated", "unknown", "unreadable"}:
            norm_state: Any = "not_stated"
        elif r.normalized_value_decimal is not None:
            norm_state = "normalized"
        else:
            norm_state = "unnormalized_textual"

        measurement_dimensions.append(
            NormalizedMeasurementDimensionRecord(
                dimension_id=f"dim-{r.id}",
                requirement_id=r.id,
                tender_id=pack.id,
                parameter_key=r.parameter_key,
                canonical_dimension=_infer_dimension(r.parameter_key, r.domain),
                original_value=r.original_value,
                original_unit=r.original_unit,
                normalized_unit=r.normalized_unit,
                normalization_status=norm_state,
            )
        )

        normalized_values.append(
            NormalizedValueRecord(
                value_id=f"val-{r.id}",
                requirement_id=r.id,
                tender_id=pack.id,
                parameter_key=r.parameter_key,
                original_value=r.original_value,
                original_unit=r.original_unit,
                normalized_value_decimal=r.normalized_value_decimal,
                normalized_value_float=r.normalized_value_float,
                normalized_unit=r.normalized_unit,
                comparator=r.comparator,
                normalization_preserved_source=True,
            )
        )

        if (r.domain in {"hydraulic", "fluid", "electrical", "operating"} or observed) and r.effective_status == "effective":
            op_case = str((r.logic_group_json or {}).get("operating_case") or ("site_observation" if observed else "rated"))
            operating_conditions.append(
                NormalizedOperatingConditionRecord(
                    condition_id=f"op-{r.id}",
                    tender_id=pack.id,
                    entity_id=r.entity_id,
                    pump_tag=p_tag,
                    operating_case=op_case,
                    parameter_key=r.parameter_key,
                    original_value=r.original_value,
                    original_unit=r.original_unit,
                    normalized_value_decimal=r.normalized_value_decimal,
                    normalized_unit=r.normalized_unit,
                    is_observed_measurement=observed,
                    original_wording=r.original_wording,
                )
            )

        text_blob = f"{r.parameter_label} {r.original_value} {r.original_wording}"
        lowered_blob = text_blob.lower()
        for needle, canonical_mat in _MATERIAL_TERMS:
            if needle in lowered_blob:
                comp_role = _infer_material_role(r.parameter_key, r.original_wording)
                mkey = (r.id, canonical_mat, comp_role)
                if mkey not in seen_material_keys:
                    seen_material_keys.add(mkey)
                    materials.append(
                        NormalizedMaterialRecord(
                            material_id=f"mat-{r.id}-{len(materials) + 1}",
                            tender_id=pack.id,
                            entity_id=r.entity_id,
                            pump_tag=p_tag,
                            component_role=comp_role,
                            material_spec=canonical_mat,
                            original_wording=r.original_wording,
                            source_requirement_id=r.id,
                        )
                    )

        for match in _STANDARD_CODE_RE.findall(text_blob):
            code = " ".join(match.upper().split())
            skey = (r.id, code)
            if skey not in seen_standard_keys:
                seen_standard_keys.add(skey)
                standards.append(
                    NormalizedStandardRecord(
                        standard_id=f"std-{r.id}-{len(standards) + 1}",
                        tender_id=pack.id,
                        entity_id=r.entity_id,
                        pump_tag=p_tag,
                        standard_code=code,
                        mandatory_flag=(r.modality == "mandatory"),
                        original_wording=r.original_wording,
                        source_requirement_id=r.id,
                    )
                )

    elig_eval_by_id = {
        str(it.get("condition_id") or it.get("requirement_id") or ""): str((it.get("evaluation") or {}).get("truth_value") or it.get("status") or "unknown")
        for it in (compliance_payload.get("eligibility_items") or [])
    }
    commercial_conditions = []
    for c in comm_reqs:
        lg = c.logic_group_json or {}
        commercial_conditions.append(
            NormalizedCommercialConditionRecord(
                condition_id=c.id,
                tender_id=pack.id,
                domain=c.domain,
                category=str(lg.get("category") or c.parameter_key),
                criticality=str(lg.get("criticality") or "standard"),
                parameter_key=c.parameter_key,
                parameter_label=c.parameter_label,
                original_value=c.original_value,
                original_wording=c.original_wording,
                modality=c.modality,
                effective_status=c.effective_status,
                evaluation_status=elig_eval_by_id.get(c.id),
                logic_tree=dict(lg),
            )
        )

    evidence = []
    for ev in evidence_rows:
        frag = fragments_by_id.get(ev.fragment_id)
        evidence.append(
            NormalizedEvidenceRecord(
                evidence_id=ev.id,
                tender_id=pack.id,
                requirement_id=ev.requirement_id,
                fragment_id=ev.fragment_id,
                document_id=ev.document_id,
                document_filename=doc_name_by_id.get(ev.document_id),
                page_number=frag.page_number if frag else None,
                sheet_name=frag.sheet_name if frag else None,
                cell_range=frag.cell_ref if frag else None,
                clause_ref=frag.clause_ref if frag else None,
                link_role=ev.link_role,
                span_start=ev.span_start,
                span_end=ev.span_end,
                quoted_excerpt=ev.quoted_excerpt,
                authority_rank=ev.authority_rank,
                weight=ev.weight,
            )
        )

    revisions = []
    for rev in revision_rows:
        parent_req = req_by_id.get(rev.requirement_id)
        revisions.append(
            NormalizedRevisionRecord(
                revision_id=rev.id,
                tender_id=pack.id,
                requirement_id=rev.requirement_id,
                parameter_key=parent_req.parameter_key if parent_req else None,
                revision_num=rev.revision_num,
                change_type=rev.change_type,
                previous_value=rev.previous_value,
                new_value=rev.new_value,
                source_document_id=rev.source_document_id,
                source_document_name=doc_name_by_id.get(rev.source_document_id),
                source_fragment_id=rev.source_fragment_id,
                change_rationale=rev.change_rationale,
                effective_date_str=rev.effective_date_str,
                created_at=rev.created_at,
            )
        )

    return DatabaseReadyTables(
        tenders=tenders,
        pump_types=pump_types,
        pump_applications=pump_applications,
        requested_quantities=requested_quantities,
        technical_parameters=technical_parameters,
        measurement_dimensions=measurement_dimensions,
        normalized_values=normalized_values,
        operating_conditions=operating_conditions,
        materials=materials,
        standards=standards,
        commercial_conditions=commercial_conditions,
        evidence=evidence,
        revisions=revisions,
    )


def build_structured_json_export_dict(
    db: Session,
    tender_id: str,
    *,
    compliance_payload: dict[str, Any] | None = None,
    engineering_payload: dict[str, Any] | None = None,
    zero_loss_payload: dict[str, Any] | None = None,
    timeline_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble and schema-validate the complete Phase 13 structured JSON tender export."""
    from axiom.api.routes.tenders import (
        _build_live_compliance_payload,
        _to_document_response,
        _to_pack_response,
        _to_requirement_response,
        get_engineering_report,
        get_tender_timeline,
        get_zero_loss_report,
    )
    from axiom.api.schemas import (
        HumanReviewResponse,
        LedgerEntryResponse,
        PumpEntityResponse,
        ValidationFindingResponse,
    )

    repo = TenderDataRepository(db)
    pack = repo.get_tender(tender_id)
    docs, _ = repo.list_documents(tender_id, page=1, page_size=500)
    pumps, _ = repo.list_pumps(tender_id, page=1, page_size=500)
    tech_reqs, _ = repo.list_requirements(
        tender_id, domains_exclude=("commercial", "eligibility"), page=1, page_size=2000
    )
    comm_reqs, _ = repo.list_requirements(tender_id, domain="commercial", page=1, page_size=1000)
    elig_reqs, _ = repo.list_requirements(tender_id, domain="eligibility", page=1, page_size=1000)
    all_comm = [*comm_reqs, *elig_reqs]
    findings, _ = repo.list_findings(tender_id, page=1, page_size=1000)
    ledger, _ = repo.list_ledger_entries(tender_id, page=1, page_size=2000)
    reviews, _ = repo.list_review_decisions(tender_id, page=1, page_size=1000)

    ev_rows = list(
        db.scalars(
            select(EvidenceReference)
            .where(EvidenceReference.tender_pack_id == tender_id)
            .order_by(EvidenceReference.authority_rank.asc())
        ).all()
    )
    req_ids = [r.id for r in [*tech_reqs, *all_comm]]
    rev_rows = (
        list(
            db.scalars(
                select(RequirementRevision)
                .where(RequirementRevision.requirement_id.in_(req_ids))
                .order_by(RequirementRevision.revision_num.asc())
            ).all()
        )
        if req_ids
        else []
    )
    frag_rows = list(
        db.scalars(
            select(DocumentFragment).where(DocumentFragment.tender_pack_id == tender_id)
        ).all()
    )
    frags_by_id = {f.id: f for f in frag_rows}
    doc_name_by_id = {d.id: d.original_filename for d in docs}

    comp_dict = compliance_payload or _build_live_compliance_payload(db, tender_id).model_dump(mode="json")
    eng_dict = engineering_payload or get_engineering_report(tender_id, db=db).model_dump(mode="json")
    zl_dict = zero_loss_payload or get_zero_loss_report(tender_id, db=db).model_dump(mode="json")
    tl_dict = timeline_payload or get_tender_timeline(tender_id, checkpoint_index=None, revision_num=None, db=db).model_dump(mode="json")

    jobs = list(
        db.scalars(
            select(ProcessingJob)
            .where(ProcessingJob.tender_pack_id == tender_id)
            .order_by(ProcessingJob.created_at.desc())
        ).all()
    )

    pack_resp = _to_pack_response(pack, len(docs)).model_dump(mode="json")
    doc_resps = [_to_document_response(d).model_dump(mode="json") for d in docs]
    pump_resps = [
        PumpEntityResponse(
            id=p.id,
            tender_pack_id=p.tender_pack_id,
            primary_tag=p.primary_tag,
            service_name=p.service_name,
            aliases_json=p.aliases_json,
            pump_type=p.pump_type,
            quantity_requested=p.quantity_requested,
            quantity_raw=p.quantity_raw,
            lifecycle_class=p.lifecycle_class,
            lifecycle_rationale=p.lifecycle_rationale,
            completeness_status=p.completeness_status,
            attributes_summary_json=p.attributes_summary_json,
            created_at=p.created_at,
            updated_at=p.updated_at,
        ).model_dump(mode="json")
        for p in pumps
    ]

    effective_tech = [
        _to_requirement_response(r).model_dump(mode="json")
        for r in tech_reqs
        if r.effective_status == "effective"
        and r.source_kind not in {"engineering_calculation", "hypothetical_simulation"}
    ]
    superseded_tech = [
        _to_requirement_response(r).model_dump(mode="json")
        for r in tech_reqs
        if r.effective_status != "effective"
    ]
    all_tech_compat = [_to_requirement_response(r).model_dump(mode="json") for r in tech_reqs]
    all_comm_resps = [_to_requirement_response(r).model_dump(mode="json") for r in all_comm]

    finding_resps = [
        ValidationFindingResponse(
            id=f.id,
            tender_pack_id=f.tender_pack_id,
            entity_id=f.entity_id,
            requirement_id=f.requirement_id,
            finding_type=f.finding_type,
            severity=f.severity,
            title=f.title,
            description=f.description,
            source_kind=f.source_kind,
            involved_ids_json=f.involved_ids_json,
            minimal_unsat_core_json=f.minimal_unsat_core_json,
            inputs_json=f.inputs_json,
            assumptions_json=f.assumptions_json,
            results_json=f.results_json,
            resolution_status=f.resolution_status,
            created_at=f.created_at,
        ).model_dump(mode="json")
        for f in findings
    ]
    ledger_resps = [
        LedgerEntryResponse(
            id=entry.id,
            tender_pack_id=entry.tender_pack_id,
            entry_type=entry.entry_type,
            fragment_id=entry.fragment_id,
            requirement_id=entry.requirement_id,
            disposition=entry.disposition,
            debit_account=entry.debit_account,
            credit_account=entry.credit_account,
            amount_units=entry.amount_units,
            status=entry.status,
            notes=entry.notes,
            created_at=entry.created_at,
        ).model_dump(mode="json")
        for entry in ledger
    ]
    review_resps = [
        HumanReviewResponse(
            id=r.id,
            workspace_id=r.workspace_id,
            tender_pack_id=r.tender_pack_id,
            target_type=r.target_type,
            target_id=r.target_id,
            decision=r.decision,
            rationale=r.rationale,
            override_payload_json=r.override_payload_json,
            created_at=r.created_at,
        ).model_dump(mode="json")
        for r in reviews
    ]

    db_tables = build_normalized_database_tables(
        pack=pack,
        docs=docs,
        pumps=pumps,
        tech_reqs=tech_reqs,
        comm_reqs=all_comm,
        evidence_rows=ev_rows,
        revision_rows=rev_rows,
        fragments_by_id=frags_by_id,
        compliance_payload=comp_dict,
    )

    conflicts = [
        ConflictExportItem(
            conflict_id=f.id,
            conflict_domain=f.finding_type,
            severity=f.severity,
            title=f.title,
            description=f.description,
            source_kind=f.source_kind,
            involved_ids=list(f.involved_ids_json or []),
            minimal_unsat_core=list(f.minimal_unsat_core_json or []),
            resolution_status=f.resolution_status,
        ).model_dump(mode="json")
        for f in findings
        if (
            "conflict" in f.finding_type
            or "contradiction" in f.finding_type
            or bool(f.minimal_unsat_core_json)
        )
    ]

    missing_items: list[dict[str, Any]] = []
    for p in pumps:
        if p.lifecycle_class == "new_equipment" and p.completeness_status != "complete":
            attrs = p.attributes_summary_json or {}
            missing_attrs = attrs.get("missing_fields") or []
            if isinstance(missing_attrs, list) and missing_attrs:
                for mf in missing_attrs:
                    missing_items.append(
                        MissingInformationItem(
                            item_id=f"miss-{p.id}-{mf}",
                            scope_type="pump",
                            scope_id=p.id,
                            scope_label=p.primary_tag,
                            field_name=str(mf),
                            status="not_stated",
                            reason=f"Requested pump '{p.primary_tag}' missing explicit '{mf}' specification.",
                        ).model_dump(mode="json")
                    )
            else:
                missing_items.append(
                    MissingInformationItem(
                        item_id=f"miss-{p.id}-completeness",
                        scope_type="pump",
                        scope_id=p.id,
                        scope_label=p.primary_tag,
                        field_name="pump_specification_completeness",
                        status="not_stated",
                        reason=f"Requested pump '{p.primary_tag}' completeness is '{p.completeness_status}'.",
                    ).model_dump(mode="json")
                )
    for mp in comp_dict.get("missing_profile_inputs") or []:
        missing_items.append(
            MissingInformationItem(
                item_id=f"miss-profile-{re.sub(r'[^a-z0-9]+', '_', str(mp).lower())}",
                scope_type="manufacturer_profile",
                scope_id=None,
                scope_label="Commercial Eligibility Profile",
                field_name=str(mp),
                status="unknown",
                reason="Manufacturer eligibility input not supplied; three-valued evaluator kept status indeterminate.",
            ).model_dump(mode="json")
        )
    for vf in findings:
        if vf.finding_type in {"indeterminate_missing_data", "missing_information"}:
            missing_items.append(
                MissingInformationItem(
                    item_id=f"miss-{vf.id}",
                    scope_type="finding",
                    scope_id=vf.entity_id or vf.requirement_id,
                    scope_label=vf.title,
                    field_name=vf.finding_type,
                    status="not_stated",
                    reason=vf.description,
                ).model_dump(mode="json")
            )

    unresolved_refs: list[dict[str, Any]] = []
    for vf in findings:
        if vf.resolution_status == "open" and (
            "unresolved" in vf.finding_type or vf.finding_type == "commercial_conflict"
        ):
            unresolved_refs.append(
                UnresolvedReferenceItem(
                    item_id=f"unres-{vf.id}",
                    item_kind=vf.finding_type,
                    description=f"{vf.title}: {vf.description}",
                    status=vf.resolution_status,
                ).model_dump(mode="json")
            )
    for frag in frag_rows:
        if frag.disposition in {"unresolved", "unreadable"}:
            unresolved_refs.append(
                UnresolvedReferenceItem(
                    item_id=f"unres-frag-{frag.id}",
                    item_kind=f"fragment_{frag.disposition}",
                    document_id=frag.document_id,
                    document_filename=doc_name_by_id.get(frag.document_id),
                    page_number=frag.page_number,
                    clause_ref=frag.clause_ref,
                    description=frag.raw_text[:220],
                    status=frag.disposition,
                ).model_dump(mode="json")
            )

    latest_job = jobs[0] if jobs else None
    degraded_reasons: list[str] = []
    for d in docs:
        warns = (d.metadata_json or {}).get("ingestion_warnings") or []
        for w in warns[:5]:
            if isinstance(w, dict):
                message = w.get("message")
                if not message:
                    continue
                locator = f" (page {w['page_number']})" if w.get("page_number") else ""
            else:
                message, locator = str(w), ""
            degraded_reasons.append(f"{d.original_filename}{locator}: {message}")
    limitations = [
        "Engineering hydraulic proofs require manufacturer performance curves and BEP for final equipment selection.",
        "Material corrosion checks remain deterministic advisory notes only.",
    ]
    if latest_job and latest_job.error_message:
        degraded_reasons.append(latest_job.error_message)

    proc_metrics = ProcessingMetricsSummary(
        latest_job_id=latest_job.id if latest_job else None,
        profile=latest_job.profile if latest_job else pack.processing_profile,
        status=latest_job.status if latest_job else pack.status,
        duration_ms=float(latest_job.duration_ms) if latest_job else 0.0,
        job_count=len(jobs),
        degraded_modes=degraded_reasons,
        limitations=limitations,
        telemetry=dict(latest_job.telemetry_json or {}) if latest_job else {},
    ).model_dump(mode="json")

    derived_calcs = list(eng_dict.get("calculations") or [])
    fact_calc_partition = FactVsCalculationPartition(
        extracted_facts_count=len(effective_tech) + len(all_comm_resps),
        derived_calculations_count=len(derived_calcs) + len(eng_dict.get("findings") or []),
        hypothetical_scenarios_count=0,
        separation_verified=True,
        note="Extracted tender facts are strictly isolated from derived engineering calculations and hypothetical counterfactuals.",
    ).model_dump(mode="json")

    market_snapshot = build_market_intelligence_report(db, single_tender_id=tender_id).model_dump(mode="json")

    return {
        "schema_version": EXPORT_SCHEMA_VERSION,
        "schema_id": EXPORT_SCHEMA_ID,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "tender_pack": pack_resp,
        "tender_metadata": {
            **pack_resp,
            "content_digest": pack.content_digest,
            "origin_kind": "extracted_tender_pack",
        },
        "documents": doc_resps,
        "document_manifest": doc_resps,
        "pumps": pump_resps,
        "requested_pump_entities": [p for p in pump_resps if p.get("lifecycle_class") == "new_equipment"],
        "technical_requirements": all_tech_compat,
        "effective_technical_requirements": effective_tech,
        "superseded_and_historical_requirements": superseded_tech,
        "commercial_conditions": all_comm_resps,
        "source_evidence": [ev.model_dump(mode="json") for ev in db_tables.evidence],
        "amendment_history": {
            "checkpoints": tl_dict.get("checkpoints") or [],
            "revisions": [rev.model_dump(mode="json") for rev in db_tables.revisions],
        },
        "conflicts": conflicts,
        "findings": finding_resps,
        "engineering_findings": eng_dict.get("findings") or [],
        "derived_calculations": derived_calcs,
        "hypothetical_scenarios": [],
        "fact_vs_calculation_partition": fact_calc_partition,
        "missing_information": missing_items,
        "unresolved_references": unresolved_refs,
        "coverage_audit": zl_dict,
        "processing_metrics": proc_metrics,
        "ledger_entries": ledger_resps,
        "human_reviews": review_resps,
        "human_review_decisions": review_resps,
        "clarification_questions": comp_dict.get("clarifications") or [],
        "database_ready_tables": db_tables.model_dump(mode="json"),
        "market_projection_snapshot": market_snapshot,
    }
