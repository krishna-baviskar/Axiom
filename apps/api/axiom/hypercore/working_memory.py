"""Dual-tier semantic working memory separating compact computation views from full evidence prose."""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, Field

from axiom.compliance.models import CommercialConditionModel
from axiom.documents.fragments import CanonicalFragment
from axiom.requirements.evidence import EvidenceRef
from axiom.requirements.models import TechnicalRequirementIR

_EXCEPTION_OR_NEGATION_RE = re.compile(
    r"\b(except|unless|provided\s+that|notwithstanding|subject\s+to|"
    r"shall\s+not|must\s+not|prohibited|excluded|exempt|waived|neither|nor|sole\s+discretion)\b",
    re.IGNORECASE,
)


class CompactWorkingRecord(BaseModel):
    """Lightweight structured record for fast numeric comparisons, deduplication, and graph traversal."""

    record_id: str
    record_kind: str = "technical"  # "technical" | "commercial"
    entity_id: str | None = None
    parameter_key: str
    normalized_value: str | None = None
    normalized_unit: str | None = None
    unit_dimension: str | None = None
    comparison_operator: str = "eq"
    operating_case: str | None = None
    modality: str = "mandatory"
    scope_kind: str = "pump"
    semantic_fingerprint: str = ""
    has_exceptions: bool = False
    has_negation: bool = False
    has_legal_markers: bool = False
    uncertain_applicability: bool = False
    requires_full_context: bool = False
    evidence_ids: list[str] = Field(default_factory=list)


class HydratedObligationContext(BaseModel):
    """Full immutable source evidence and original wording restored when exceptions/negation/verification apply."""

    record_id: str
    compact: CompactWorkingRecord
    original_wording: str
    exceptions: list[str] = Field(default_factory=list)
    evidence_references: list[EvidenceRef] = Field(default_factory=list)
    supporting_fragments: list[CanonicalFragment] = Field(default_factory=list)
    hydration_reasons: list[str] = Field(default_factory=list)


class SemanticWorkingMemory:
    """Separates compact structured summaries from immutable full evidence (never accepts lossy-only evidence)."""

    def __init__(self) -> None:
        self._tech: dict[str, TechnicalRequirementIR] = {}
        self._comm: dict[str, CommercialConditionModel] = {}
        self._fragments: dict[str, CanonicalFragment] = {}
        self._evidence: dict[str, EvidenceRef] = {}
        self._compact: dict[str, CompactWorkingRecord] = {}

    def ingest_fragments(self, fragments: list[CanonicalFragment]) -> None:
        for frag in fragments:
            self._fragments[frag.fragment_id] = frag

    def ingest_requirements(
        self,
        technical: list[TechnicalRequirementIR],
        commercial: list[CommercialConditionModel] | None = None,
    ) -> list[CompactWorkingRecord]:
        created: list[CompactWorkingRecord] = []
        for req in technical:
            self._tech[req.requirement_id] = req
            for ev in req.evidence_references:
                self._evidence[ev.evidence_id] = ev
            has_exc = bool(req.exceptions)
            has_neg = bool(_EXCEPTION_OR_NEGATION_RE.search(req.original_wording))
            uncertain_app = bool(req.applicability.condition_note)
            req_full = has_exc or has_neg or uncertain_app
            norm_str = (
                str(req.normalized_value)
                if req.normalized_value is not None
                else req.original_value
            )
            rec = CompactWorkingRecord(
                record_id=req.requirement_id,
                record_kind="technical",
                entity_id=req.associated_pump_id,
                parameter_key=req.canonical_parameter_name,
                normalized_value=norm_str,
                normalized_unit=req.normalized_unit or req.original_unit,
                unit_dimension=req.normalized_unit or "dimensionless",
                comparison_operator=req.comparison_operator.value,
                operating_case=req.operating_condition.case_name if req.operating_condition else None,
                modality=req.modality.value,
                scope_kind=req.applicability.scope_kind,
                semantic_fingerprint=req.semantic_fingerprint,
                has_exceptions=has_exc,
                has_negation=has_neg,
                uncertain_applicability=uncertain_app,
                requires_full_context=req_full,
                evidence_ids=[ev.evidence_id for ev in req.evidence_references],
            )
            self._compact[rec.record_id] = rec
            created.append(rec)

        for cond in commercial or []:
            self._comm[cond.condition_id] = cond
            for ev in cond.evidence:
                self._evidence[ev.evidence_id] = ev
            has_exc = bool(cond.exceptions)
            has_legal = bool(_EXCEPTION_OR_NEGATION_RE.search(cond.original_obligation))
            rec = CompactWorkingRecord(
                record_id=cond.condition_id,
                record_kind="commercial",
                entity_id=None,
                parameter_key=cond.category.value,
                normalized_value=(
                    str(cond.normalized_threshold)
                    if cond.normalized_threshold is not None
                    else (str(cond.threshold) if cond.threshold is not None else None)
                ),
                normalized_unit=cond.normalized_unit or cond.measurement_unit,
                unit_dimension=cond.normalized_unit or "commercial",
                comparison_operator=cond.operator.value,
                modality="mandatory" if cond.criticality.value in {"dealbreaker", "high"} else "conditional",
                scope_kind="project_wide",
                semantic_fingerprint=str(cond.extra_attributes.get("semantic_fingerprint") or ""),
                has_exceptions=has_exc,
                has_negation=has_legal,
                has_legal_markers=has_legal,
                requires_full_context=True,  # Commercial legal wording ALWAYS requires full context on verification
                evidence_ids=[ev.evidence_id for ev in cond.evidence],
            )
            self._compact[rec.record_id] = rec
            created.append(rec)
        return created

    def compact_records(self) -> list[CompactWorkingRecord]:
        return list(self._compact.values())

    def get_compact(self, record_id: str) -> CompactWorkingRecord | None:
        return self._compact.get(record_id)

    def hydrate_full_context(
        self,
        record_id: str,
        *,
        for_complex_verification: bool = False,
    ) -> HydratedObligationContext:
        """Restore complete original clause wording, exceptions, and supporting EvidenceRef + fragments."""
        compact = self._compact.get(record_id)
        if compact is None:
            raise KeyError(f"Unknown working memory record_id '{record_id}'.")

        reasons: list[str] = []
        if compact.has_exceptions:
            reasons.append("exceptions_present")
        if compact.has_negation:
            reasons.append("negation_or_carveout_present")
        if compact.has_legal_markers:
            reasons.append("legal_commercial_wording")
        if compact.uncertain_applicability:
            reasons.append("uncertain_applicability")
        if for_complex_verification:
            reasons.append("complex_semantic_verification")

        if compact.record_kind == "technical":
            req = self._tech[record_id]
            evs = list(req.evidence_references)
            wording = req.original_wording
            excs = list(req.exceptions)
        else:
            cond = self._comm[record_id]
            evs = list(cond.evidence)
            wording = cond.original_obligation
            excs = list(cond.exceptions)

        frags = [
            self._fragments[ev.source_fragment_id]
            for ev in evs
            if ev.source_fragment_id in self._fragments
        ]
        return HydratedObligationContext(
            record_id=record_id,
            compact=compact,
            original_wording=wording,
            exceptions=excs,
            evidence_references=evs,
            supporting_fragments=frags,
            hydration_reasons=reasons or ["standard_verification"],
        )

    def assert_accept_has_full_evidence(self, record_id: str) -> None:
        """Guarantee no accepted obligation relies solely on lossy compact summary without real EvidenceRef."""
        compact = self._compact.get(record_id)
        if compact is None:
            raise ValueError(f"Cannot accept unknown obligation '{record_id}'.")
        if not compact.evidence_ids:
            raise ValueError(
                f"Zero-Loss WorkingMemory violation: record '{record_id}' has no supporting EvidenceRef."
            )
        hydrated = self.hydrate_full_context(record_id, for_complex_verification=True)
        if not hydrated.evidence_references or not hydrated.original_wording.strip():
            raise ValueError(
                f"Zero-Loss WorkingMemory violation: record '{record_id}' lacks restored full evidence."
            )

    def memory_summary(self) -> dict[str, Any]:
        return {
            "compact_records": len(self._compact),
            "full_context_required_count": sum(1 for r in self._compact.values() if r.requires_full_context),
            "evidence_refs_indexed": len(self._evidence),
            "fragments_indexed": len(self._fragments),
        }
