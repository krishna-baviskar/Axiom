"""Targeted, evidence-cited pre-bid clarification generator with persisted resolution support."""

from __future__ import annotations

import hashlib
from typing import Literal

from pydantic import BaseModel, Field

from axiom.authority.conflict_resolver import AuthorityConflictFinding
from axiom.compliance.commercial_conflicts import CommercialConflictItem
from axiom.compliance.deadline_tracker import DeadlineConflict
from axiom.compliance.eligibility import EligibilitySummary
from axiom.compliance.logical_ast import TruthValue
from axiom.documents.fragments import CanonicalFragment
from axiom.documents.models import CanonicalDocument
from axiom.engineering.engineering_models import EngineeringValidationReport, FindingCategory
from axiom.requirements.models import TechnicalRequirementIR
from axiom.requirements.statuses import EffectiveState, ResolutionStatus, VerificationStatus
from axiom.zero_loss.audit_models import ReconciliationIssueKind, ZeroLossAuditResult

ClarificationCategory = Literal[
    "unresolved_authority_conflict",
    "engineering_contradiction",
    "missing_critical_parameter",
    "commercial_conflict",
    "deadline_conflict",
    "ambiguous_eligibility_clause",
    "quantity_discrepancy",
    "unreadable_ocr_region",
    "low_confidence_residual",
]


class PreBidClarification(BaseModel):
    clarification_id: str
    category: ClarificationCategory
    severity: Literal["critical", "high", "medium", "low"]
    title: str
    question_text: str
    rationale: str
    source_document_id: str
    source_document_name: str
    clause_ref: str
    related_pump_id: str | None = None
    related_entity_ids: list[str] = Field(default_factory=list)
    status: Literal["open", "resolved"] = "open"
    resolution_notes: str | None = None
    resolved_by: str | None = None
    resolved_at: str | None = None
    requires_user_action: bool = True


def _doc_label(doc_id: str | None, documents_by_id: dict[str, CanonicalDocument]) -> tuple[str, str]:
    if doc_id and doc_id in documents_by_id:
        doc = documents_by_id[doc_id]
        return doc.document_id, doc.original_filename
    if doc_id:
        return doc_id, f"Document {doc_id}"
    if documents_by_id:
        first = next(iter(documents_by_id.values()))
        return first.document_id, first.original_filename
    return "unattributed", "Tender Pack Document"


def _clause_label_from_req(req: TechnicalRequirementIR) -> str:
    if req.evidence_references:
        ev = req.evidence_references[0]
        return ev.coordinate.clause_ref or ev.coordinate.sheet_name or f"Page {ev.coordinate.page_number or '?'}"
    return "General Clause"


def _apply_resolution(
    item: PreBidClarification,
    existing_resolutions: dict[str, tuple[str, str | None, str | None]],
) -> PreBidClarification:
    if item.clarification_id not in existing_resolutions:
        return item
    notes, actor, ts = existing_resolutions[item.clarification_id]
    return item.model_copy(
        update={
            "status": "resolved",
            "resolution_notes": notes,
            "resolved_by": actor,
            "resolved_at": ts,
            "requires_user_action": False,
        }
    )


def generate_prebid_clarifications(
    *,
    requirements: list[TechnicalRequirementIR],
    documents_by_id: dict[str, CanonicalDocument],
    fragments: list[CanonicalFragment],
    authority_conflicts: list[AuthorityConflictFinding] | None = None,
    commercial_conflicts: list[CommercialConflictItem] | None = None,
    deadline_conflicts: list[DeadlineConflict] | None = None,
    engineering_report: EngineeringValidationReport | None = None,
    eligibility_summary: EligibilitySummary | None = None,
    zero_loss_audit: ZeroLossAuditResult | None = None,
    existing_resolutions: dict[str, tuple[str, str | None, str | None]] | None = None,
) -> list[PreBidClarification]:
    """Generate targeted bidder clarification queries without creating noise on resolved items."""
    resolutions = existing_resolutions or {}
    req_by_id = {r.requirement_id: r for r in requirements}
    results: list[PreBidClarification] = []
    seen_ids: set[str] = set()

    def _add(item: PreBidClarification) -> None:
        if item.clarification_id in seen_ids:
            return
        seen_ids.add(item.clarification_id)
        results.append(_apply_resolution(item, resolutions))

    # 1. Unresolved Authority Conflicts (Phase 5)
    for conf in authority_conflicts or []:
        first_req = next((req_by_id[rid] for rid in conf.involved_requirement_ids if rid in req_by_id), None)
        doc_id, doc_name = _doc_label(
            first_req.evidence_references[0].document_id if first_req and first_req.evidence_references else None,
            documents_by_id,
        )
        clause = _clause_label_from_req(first_req) if first_req else "Multiple Clauses"
        cid = f"clr_auth_{hashlib.sha256(f'{conf.title}|{doc_id}|{clause}'.encode()).hexdigest()[:12]}"
        sev: Literal["critical", "high", "medium", "low"] = (
            "critical" if conf.severity in {"critical", "high"} else "high"
        )
        _add(
            PreBidClarification(
                clarification_id=cid,
                category="unresolved_authority_conflict",
                severity=sev,
                title=f"Clarify Conflicting Provisions: {conf.title}",
                question_text=(
                    f"Regarding {doc_name} ({clause}): {conf.description} "
                    "Please confirm which specification value governs for bidding and contract execution."
                ),
                rationale=conf.description,
                source_document_id=doc_id,
                source_document_name=doc_name,
                clause_ref=clause,
                related_pump_id=conf.entity_id,
                related_entity_ids=list(conf.involved_requirement_ids),
            )
        )

    # 2. Engineering Contradictions & Quantity Discrepancies (Phase 7)
    for finding in engineering_report.findings if engineering_report else []:
        if finding.finding_category not in {
            FindingCategory.DEFINITE_CONTRADICTION,
            FindingCategory.ENGINEERING_CONCERN,
        }:
            continue
        first_req = next((req_by_id[rid] for rid in finding.input_requirement_ids if rid in req_by_id), None)
        doc_id, doc_name = _doc_label(
            first_req.evidence_references[0].document_id if first_req and first_req.evidence_references else None,
            documents_by_id,
        )
        clause = _clause_label_from_req(first_req) if first_req else "Technical Datasheet / Spec"
        is_qty = finding.rule_id.startswith("QNT") or "quantity" in finding.title.lower()
        cat: ClarificationCategory = "quantity_discrepancy" if is_qty else "engineering_contradiction"
        cid = f"clr_eng_{hashlib.sha256(f'{finding.finding_id}|{doc_id}'.encode()).hexdigest()[:12]}"
        _add(
            PreBidClarification(
                clarification_id=cid,
                category=cat,
                severity=finding.severity,
                title=f"Technical Clarification: {finding.title}",
                question_text=finding.suggested_clarification
                or (
                    f"Reference {doc_name} ({clause}): {finding.description} "
                    "Please clarify the governing design parameter or confirmed pump quantity."
                ),
                rationale=finding.description,
                source_document_id=doc_id,
                source_document_name=doc_name,
                clause_ref=clause,
                related_pump_id=finding.pump_id,
                related_entity_ids=list(finding.input_requirement_ids),
            )
        )

    # 3. Commercial Conflicts
    for cc in commercial_conflicts or []:
        doc_id, doc_name = _doc_label(cc.involved_document_ids[0] if cc.involved_document_ids else None, documents_by_id)
        clause = cc.clause_refs[0] if cc.clause_refs else "Commercial Section"
        cid = f"clr_com_{hashlib.sha256(cc.conflict_id.encode()).hexdigest()[:12]}"
        _add(
            PreBidClarification(
                clarification_id=cid,
                category="commercial_conflict",
                severity=cc.severity,
                title=f"Commercial Clarification: {cc.title}",
                question_text=(
                    f"Reference {doc_name} ({clause}): {cc.description} "
                    "Please issue a written clarification confirming the applicable commercial rule."
                ),
                rationale=cc.description,
                source_document_id=doc_id,
                source_document_name=doc_name,
                clause_ref=clause,
                related_entity_ids=list(cc.involved_condition_ids),
            )
        )

    # 4. Deadline Conflicts
    for dc in deadline_conflicts or []:
        doc_id, doc_name = _doc_label(dc.involved_document_ids[0] if dc.involved_document_ids else None, documents_by_id)
        cid = f"clr_dl_{hashlib.sha256(dc.conflict_id.encode()).hexdigest()[:12]}"
        _add(
            PreBidClarification(
                clarification_id=cid,
                category="deadline_conflict",
                severity=dc.severity,
                title=f"Schedule Clarification: {dc.title}",
                question_text=(
                    f"Reference {doc_name}: {dc.description} "
                    "Please confirm the governing submission closing date / validity period."
                ),
                rationale=dc.description,
                source_document_id=doc_id,
                source_document_name=doc_name,
                clause_ref="Schedule / ITB",
                related_entity_ids=list(dc.involved_deadline_ids),
            )
        )

    # 5. Missing Critical Technical Parameters / Unresolved Requirements (strictly skip verified/superseded or covered params!)
    stated_pump_params: set[tuple[str | None, str]] = {
        (r.associated_pump_id, r.canonical_parameter_name)
        for r in requirements
        if r.effective_state == EffectiveState.EFFECTIVE
        and r.resolution_status in {ResolutionStatus.STATED, ResolutionStatus.VERIFIED}
    }
    for req in requirements:
        if req.effective_state != EffectiveState.EFFECTIVE:
            continue
        if req.verification_status in {
            VerificationStatus.EVIDENCE_VERIFIED,
            VerificationStatus.CROSS_CHECKED,
            VerificationStatus.ENGINEERING_FEASIBLE,
        }:
            continue
        if req.resolution_status in {ResolutionStatus.NOT_STATED_AFTER_SEARCH, ResolutionStatus.SEARCH_INCOMPLETE, ResolutionStatus.UNRESOLVED, ResolutionStatus.UNREADABLE}:
            # Skip if a stated requirement already covers this pump + parameter cleanly
            if (req.associated_pump_id, req.canonical_parameter_name) in stated_pump_params:
                continue
            if req.canonical_parameter_name not in {
                "rated_flow", "differential_head", "fluid_type", "fluid_density",
                "npsha", "motor_voltage", "design_standard", "quantity", "wetted_material",
            }:
                continue
            doc_id, doc_name = _doc_label(
                req.evidence_references[0].document_id if req.evidence_references else None,
                documents_by_id,
            )
            clause = _clause_label_from_req(req)
            cid = f"clr_miss_{hashlib.sha256(f'{req.requirement_id}|{doc_id}'.encode()).hexdigest()[:12]}"
            _add(
                PreBidClarification(
                    clarification_id=cid,
                    category="missing_critical_parameter",
                    severity="high",
                    title=f"Missing Critical Parameter: {req.canonical_parameter_name}",
                    question_text=(
                        f"Reference {doc_name} ({clause}): Required parameter '{req.canonical_parameter_name}' "
                        f"is currently {req.resolution_status.value}. Please confirm the design value for quotation accuracy."
                    ),
                    rationale=f"Critical sizing/selection parameter {req.canonical_parameter_name} is {req.resolution_status.value}.",
                    source_document_id=doc_id,
                    source_document_name=doc_name,
                    clause_ref=clause,
                    related_pump_id=req.associated_pump_id,
                    related_entity_ids=[req.requirement_id],
                )
            )

    # 6. Ambiguous or complex unparsed eligibility clauses (only when AST could not cleanly resolve predicate meaning)
    if eligibility_summary:
        for item in eligibility_summary.items:
            if item.evaluation.truth_value != TruthValue.UNKNOWN:
                continue
            raw_lower = item.evaluation.original_obligation.lower()
            is_ambiguous = any(
                marker in raw_lower
                for marker in ("similar", "satisfactory", "as applicable", "sole discretion", "competent authority", "equivalent")
            )
            if not is_ambiguous:
                continue
            doc_id, doc_name = _doc_label(
                item.source_document_ids[0] if item.source_document_ids else None,
                documents_by_id,
            )
            clause = item.clause_refs[0] if item.clause_refs else "Pre-Qualification Clause"
            cid = f"clr_elig_{hashlib.sha256(f'{item.condition_id}|{doc_id}'.encode()).hexdigest()[:12]}"
            _add(
                PreBidClarification(
                    clarification_id=cid,
                    category="ambiguous_eligibility_clause",
                    severity="medium",
                    title="Clarify Subjective / Ambiguous Eligibility Criteria",
                    question_text=(
                        f"Reference {doc_name} ({clause}): Clause '{item.evaluation.original_obligation[:180]}' "
                        "uses qualitative criteria ('similar' / 'equivalent'). Please confirm acceptable documentary proof."
                    ),
                    rationale="Ambiguous qualifying definition may cause subjective pre-qualification evaluation.",
                    source_document_id=doc_id,
                    source_document_name=doc_name,
                    clause_ref=clause,
                    related_entity_ids=[item.condition_id],
                )
            )

    # 7. Unreadable OCR Regions & Low-Confidence Residual Obligations (Phase 3 / Phase 6)
    for frag in fragments:
        if frag.ocr_quality.is_unreadable_suspect:
            doc_id, doc_name = _doc_label(frag.document_id, documents_by_id)
            clause = frag.clause_ref or frag.sheet_name or f"Page {frag.page_number}"
            cid = f"clr_ocr_{hashlib.sha256(f'{frag.fragment_id}|{doc_id}'.encode()).hexdigest()[:12]}"
            _add(
                PreBidClarification(
                    clarification_id=cid,
                    category="unreadable_ocr_region",
                    severity="high",
                    title=f"Unreadable Scanned Region on Page {frag.page_number}",
                    question_text=(
                        f"Reference {doc_name} ({clause}, Page {frag.page_number}): Text or scanned drawing content is low quality / unreadable "
                        f"('{frag.original_text[:100]}'). Please provide a legible high-resolution PDF/CAD copy."
                    ),
                    rationale="OCR engine flagged suspect unreadable region; zero-loss review requires legible source.",
                    source_document_id=doc_id,
                    source_document_name=doc_name,
                    clause_ref=clause,
                    related_entity_ids=[frag.fragment_id],
                )
            )

    if zero_loss_audit:
        for finding in zero_loss_audit.reconciliation_findings:
            if (
                finding.severity in {"critical", "high"}
                and finding.fragment_id
                and finding.issue_kind
                in {
                    ReconciliationIssueKind.INCOMPLETE_SEMANTIC_COVERAGE,
                    ReconciliationIssueKind.SOURCE_SPAN_WITHOUT_REQUIREMENT,
                }
            ):
                frag_match = next((f for f in fragments if f.fragment_id == finding.fragment_id), None)
                doc_id, doc_name = _doc_label(frag_match.document_id if frag_match else None, documents_by_id)
                clause = (
                    frag_match.clause_ref or f"Page {frag_match.page_number}"
                    if frag_match
                    else "Unresolved Fragment"
                )
                cid = f"clr_res_{hashlib.sha256(f'{finding.finding_id}|{doc_id}'.encode()).hexdigest()[:12]}"
                _add(
                    PreBidClarification(
                        clarification_id=cid,
                        category="low_confidence_residual",
                        severity="medium",
                        title=f"Unresolved Source Obligation: {finding.issue_kind.value}",
                        question_text=(
                            f"Reference {doc_name} ({clause}): {finding.description} "
                            "Please confirm scope and applicability of this source clause."
                        ),
                        rationale=finding.description,
                        source_document_id=doc_id,
                        source_document_name=doc_name,
                        clause_ref=clause,
                        related_entity_ids=[finding.fragment_id],
                    )
                )

    severity_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    results.sort(key=lambda c: (0 if c.status == "open" else 1, severity_order.get(c.severity, 9), c.clarification_id))
    return results
