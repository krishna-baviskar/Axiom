"""Required bid-submission document checklist derived strictly from tender clauses and profile."""

from __future__ import annotations

import hashlib
import re
from typing import Literal

from pydantic import BaseModel, Field

from axiom.compliance.condition_evaluator import evaluate_condition_ast
from axiom.compliance.condition_parser import parse_condition_ast
from axiom.compliance.criticality import classify_compliance_criticality
from axiom.compliance.logical_ast import ExecutableConditionNode, ExecutableNodeKind, PredicateKind, TruthValue
from axiom.compliance.manufacturer_profile import ManufacturerProfile
from axiom.compliance.models import (
    CommercialCategory,
    CommercialConditionModel,
    CommercialCriticality,
)
from axiom.requirements.statuses import EffectiveState

_DOC_KEYWORDS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bintegrity\s+pact\b", re.IGNORECASE), "Signed Integrity Pact"),
    (re.compile(r"\b(?:emd|earnest\s+money|bid\s+security)\b", re.IGNORECASE), "EMD / Bid Security Instrument"),
    (re.compile(r"\b(?:maf|manufacturer(?:'s|s)?\s+authori[sz]ation(?:\s+form)?)\b", re.IGNORECASE), "Manufacturer Authorization Form (MAF)"),
    (re.compile(r"\b(?:pbg|performance\s+bank\s+guarantee|performance\s+security)\b", re.IGNORECASE), "Performance Bank Guarantee (Post-Award)"),
    (re.compile(r"\b(?:audited\s+(?:financial\s+)?statements|balance\s+sheet|ca\s+certificate)\b", re.IGNORECASE), "Audited Financial Statements / CA Turnover Certificate"),
    (re.compile(r"\biso\s*9001\b", re.IGNORECASE), "ISO 9001 Quality Management Certificate"),
    (re.compile(r"\b(?:atex|iecex)\b", re.IGNORECASE), "ATEX / IECEx Hazardous-Area Certificate"),
    (re.compile(r"\b(?:api\s*610|iso\s*5199)\s+certific", re.IGNORECASE), "Design Standard Compliance Certificate"),
    (re.compile(r"\b(?:completion\s+certificate|work\s+order|purchase\s+order|performance\s+certificate)\b", re.IGNORECASE), "Past Experience Work Orders & Completion Certificates"),
    (re.compile(r"\bdeviation\s+schedule\b", re.IGNORECASE), "Technical & Commercial Deviation Schedule"),
    (re.compile(r"\b(?:msme|udyam|nsic)\s+certific", re.IGNORECASE), "MSME / Udyam / Exemption Certificate"),
]


class DocumentChecklistItem(BaseModel):
    checklist_item_id: str
    document_name: str
    status: Literal["satisfied", "missing", "unknown", "exempt"]
    criticality: CommercialCriticality
    required_by_condition_id: str
    source_document_id: str | None = None
    clause_ref: str | None = None
    due_stage: Literal["bid_submission", "pre_qualification", "post_award"] = "bid_submission"
    notes: str = ""


class DocumentChecklistResult(BaseModel):
    items: list[DocumentChecklistItem] = Field(default_factory=list)
    total_required: int = 0
    satisfied_count: int = 0
    missing_count: int = 0
    unknown_count: int = 0


def _collect_ast_required_docs(node: ExecutableConditionNode) -> list[str]:
    found: list[str] = []
    if node.node_kind == ExecutableNodeKind.PREDICATE and node.predicate_kind in {
        PredicateKind.DOCUMENT_REQUIRED,
        PredicateKind.CERTIFICATION_REQUIRED,
    }:
        if node.required_item:
            found.append(node.required_item)
    for child in node.children:
        found.extend(_collect_ast_required_docs(child))
    return found


def _evaluate_doc_status(
    doc_name: str,
    cond: CommercialConditionModel,
    ast: ExecutableConditionNode,
    profile: ManufacturerProfile | None,
) -> tuple[Literal["satisfied", "missing", "unknown", "exempt"], str]:
    eval_res = evaluate_condition_ast(
        condition_id=cond.condition_id,
        category=cond.category.value,
        original_obligation=cond.original_obligation,
        ast=ast,
        profile=profile,
    )
    if eval_res.exemption_applied and eval_res.truth_value == TruthValue.SATISFIED:
        return ("exempt", eval_res.explanation)

    if profile is None:
        return ("unknown", "Manufacturer profile not provided; document availability cannot be verified.")

    low_name = doc_name.lower()
    avail_low = [d.lower() for d in profile.available_documents]
    certs_low = [c.lower() for c in profile.certifications]

    if "emd" in low_name or "bid security" in low_name:
        if profile.bid_security_ready is True:
            return ("satisfied", "Company profile confirms bid security / EMD instrument readiness.")
        if any("emd" in d or "bid security" in d or "bank guarantee" in d for d in avail_low):
            return ("satisfied", "Company profile lists EMD / bid security documentation.")
        if profile.bid_security_ready is False:
            return ("missing", "Company profile indicates EMD / bid security instrument is not ready.")
        return ("unknown", "EMD / bid security readiness not recorded in company profile.")

    if "iso 9001" in low_name:
        if any("iso" in c and "9001" in c for c in [*certs_low, *avail_low]):
            return ("satisfied", "ISO 9001 certification listed on manufacturer profile.")
        return ("missing" if profile.certifications else "unknown", "ISO 9001 certificate not found in profile.")

    if "atex" in low_name or "iecex" in low_name:
        if any("atex" in c or "iecex" in c for c in [*certs_low, *avail_low]):
            return ("satisfied", "Hazardous-area certification listed on manufacturer profile.")
        return ("missing" if profile.certifications else "unknown", "ATEX/IECEx certification not found in profile.")

    # Substring match against available_documents
    tokens = [tok for tok in re.findall(r"[a-z0-9]{3,}", low_name) if tok not in {"form", "certificate", "signed", "instrument"}]
    if any(all(tok in avail for tok in tokens[:2]) for avail in avail_low if tokens):
        return ("satisfied", f"Matching document found in manufacturer profile available_documents.")

    if profile.available_documents:
        return ("missing", f"'{doc_name}' is not listed in manufacturer profile available_documents.")
    return ("unknown", f"No submitted document inventory recorded yet to verify '{doc_name}'.")


def build_submission_checklist(
    *,
    conditions: list[CommercialConditionModel],
    profile: ManufacturerProfile | None,
) -> DocumentChecklistResult:
    """Build deterministic submission checklist from effective tender clauses and ManufacturerProfile."""
    items: list[DocumentChecklistItem] = []
    seen_names: set[str] = set()

    for cond in conditions:
        if cond.effective_state != EffectiveState.EFFECTIVE:
            continue
        crit = classify_compliance_criticality(cond)
        ast = parse_condition_ast(cond.original_obligation, condition=cond)

        candidate_docs: list[str] = []
        if cond.required_document:
            candidate_docs.append(cond.required_document.strip())
        candidate_docs.extend(_collect_ast_required_docs(ast))
        for pattern, canonical_label in _DOC_KEYWORDS:
            if pattern.search(cond.original_obligation):
                candidate_docs.append(canonical_label)

        for doc_name in candidate_docs:
            norm_key = doc_name.strip().lower()
            if not norm_key or norm_key in seen_names:
                continue
            seen_names.add(norm_key)

            status, note = _evaluate_doc_status(doc_name, cond, ast, profile)
            low_doc = doc_name.lower()
            due_stage: Literal["bid_submission", "pre_qualification", "post_award"] = "bid_submission"
            if "performance bank guarantee" in low_doc or "pbg" in low_doc:
                due_stage = "post_award"
            elif cond.category in {
                CommercialCategory.FINANCIAL_ELIGIBILITY,
                CommercialCategory.TECHNICAL_EXPERIENCE,
            }:
                due_stage = "pre_qualification"

            doc_id = cond.evidence[0].document_id if cond.evidence else None
            clause_ref = (
                cond.evidence[0].coordinate.clause_ref or cond.evidence[0].coordinate.sheet_name
                if cond.evidence
                else None
            )
            item_id = f"chk_{hashlib.sha256(f'{cond.condition_id}|{norm_key}'.encode()).hexdigest()[:12]}"
            items.append(
                DocumentChecklistItem(
                    checklist_item_id=item_id,
                    document_name=doc_name.strip(),
                    status=status,
                    criticality=crit.criticality,
                    required_by_condition_id=cond.condition_id,
                    source_document_id=doc_id,
                    clause_ref=clause_ref,
                    due_stage=due_stage,
                    notes=note,
                )
            )

    return DocumentChecklistResult(
        items=items,
        total_required=len(items),
        satisfied_count=sum(1 for i in items if i.status in {"satisfied", "exempt"}),
        missing_count=sum(1 for i in items if i.status == "missing"),
        unknown_count=sum(1 for i in items if i.status == "unknown"),
    )
