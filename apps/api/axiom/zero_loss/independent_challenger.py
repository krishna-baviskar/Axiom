"""Independent high-risk claim challenger searching cross-document evidence for conflicts and gaps."""

from __future__ import annotations

import re
import uuid

from axiom.compliance.models import CommercialConditionModel, CommercialCriticality
from axiom.documents.document_index import DocumentIndex
from axiom.documents.fragments import FragmentDisposition
from axiom.entities.identity_resolver import IdentityAmbiguityFinding
from axiom.entities.models import PumpEntityModel, PumpLifecycleClass
from axiom.requirements.models import RequirementModality, TechnicalRequirementIR
from axiom.requirements.statuses import EffectiveState
from axiom.zero_loss.audit_models import ChallengeCategory, ChallengeFinding

_EXCEPTION_WORD_RE = re.compile(r"\b(except(?:\s+for)?|unless|excluding|other\s+than|exempt|waived)\b", re.I)
_SCOPE_RESTRICTION_RE = re.compile(r"\b(applicable\s+only\s+to|restricted\s+to|excluded\s+for|not\s+applicable)\b", re.I)


def run_independent_challenger(
    *,
    doc_index: DocumentIndex,
    technical_requirements: list[TechnicalRequirementIR],
    commercial_conditions: list[CommercialConditionModel],
    pumps: list[PumpEntityModel],
    identity_findings: list[IdentityAmbiguityFinding],
) -> list[ChallengeFinding]:
    """Actively challenge high-risk accepted claims across indexed fragments for missed threats."""
    findings: list[ChallengeFinding] = []
    pump_by_id = {p.pump_id: p for p in pumps}
    ambig_pump_ids = {f.entity_id for f in identity_findings}

    all_frags = [
        frag
        for doc in doc_index.list_documents()
        for frag in doc_index.fragments_for_document(doc.document_id)
        if frag.disposition_status != FragmentDisposition.SUPERSEDED
    ]

    # 1. Challenge high-risk technical requirements
    for req in technical_requirements:
        if req.effective_state != EffectiveState.EFFECTIVE:
            continue
        is_high_risk = req.modality == RequirementModality.MANDATORY or req.canonical_parameter_name in {
            "rated_flow",
            "differential_head",
            "npsha",
            "design_pressure",
            "casing_material",
            "motor_power",
        }
        if not is_high_risk:
            continue

        # Check ambiguous or mismatched-lifecycle pump binding
        bound_pump = pump_by_id.get(req.associated_pump_id) if req.associated_pump_id else None
        if req.associated_pump_id and req.associated_pump_id in ambig_pump_ids:
            findings.append(
                ChallengeFinding(
                    challenge_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"ch:ambig:{req.requirement_id}")),
                    requirement_id=req.requirement_id,
                    category=ChallengeCategory.ENTITY_IDENTITY_AMBIGUITY,
                    severity="high",
                    summary=f"Claim '{req.canonical_parameter_name}' binds to pump entity with unresolved identity ambiguity.",
                )
            )
        elif (
            bound_pump is not None
            and bound_pump.lifecycle_classification
            in {
                PumpLifecycleClass.EXISTING_EQUIPMENT,
                PumpLifecycleClass.DISMANTLE,
                PumpLifecycleClass.UNRELATED,
            }
            and any(
                ev_frag is not None
                and any(
                    np_tag.lower() in ev_frag.original_text.lower()
                    for np in pumps
                    if np.lifecycle_classification == PumpLifecycleClass.NEW_EQUIPMENT
                    for np_tag in np.equipment_tags
                )
                for ev in req.evidence_references
                for ev_frag in [next((f for f in all_frags if f.fragment_id == ev.source_fragment_id), None)]
            )
        ):
            findings.append(
                ChallengeFinding(
                    challenge_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"ch:wrongpump:{req.requirement_id}")),
                    requirement_id=req.requirement_id,
                    category=ChallengeCategory.ENTITY_IDENTITY_AMBIGUITY,
                    severity="high",
                    summary=(
                        f"Claim '{req.canonical_parameter_name}' binds to non-supply entity '{bound_pump.pump_id}' "
                        f"({bound_pump.lifecycle_classification.value}) despite evidence fragment naming new equipment."
                    ),
                )
            )

        # Check unit inconsistency between original and normalized values
        if req.original_unit and req.normalized_unit and req.normalized_value is None:
            findings.append(
                ChallengeFinding(
                    challenge_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"ch:unit:{req.requirement_id}")),
                    requirement_id=req.requirement_id,
                    category=ChallengeCategory.UNIT_INCONSISTENCY,
                    severity="high",
                    summary=f"Parameter '{req.canonical_parameter_name}' could not cleanly normalize '{req.original_value} {req.original_unit}'.",
                )
            )

        # Search other fragments referencing the same parameter or pump tag for unattached exceptions/scope restrictions
        cited_frag_ids = {ev.source_fragment_id for ev in req.evidence_references}
        param_phrase = req.canonical_parameter_name.replace("_", " ")
        pump = pump_by_id.get(req.associated_pump_id) if req.associated_pump_id else None
        pump_tags = {t.lower() for t in pump.equipment_tags} if pump else set()

        for frag in all_frags:
            if frag.fragment_id in cited_frag_ids:
                continue
            txt_l = frag.original_text.lower()
            if param_phrase not in txt_l:
                continue
            if pump_tags and not any(t in txt_l for t in pump_tags):
                continue

            if _EXCEPTION_WORD_RE.search(frag.original_text) and not req.exceptions:
                findings.append(
                    ChallengeFinding(
                        challenge_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"ch:exc:{req.requirement_id}:{frag.fragment_id}")),
                        requirement_id=req.requirement_id,
                        category=ChallengeCategory.MISSED_EXCEPTION,
                        severity="high",
                        summary=f"Cross-document search found exception clause mentioning '{param_phrase}' not captured in claim.",
                        counter_fragment_id=frag.fragment_id,
                        counter_excerpt=frag.original_text[:200],
                    )
                )
                break
            if _SCOPE_RESTRICTION_RE.search(frag.original_text):
                findings.append(
                    ChallengeFinding(
                        challenge_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"ch:scope:{req.requirement_id}:{frag.fragment_id}")),
                        requirement_id=req.requirement_id,
                        category=ChallengeCategory.SCOPE_RESTRICTION,
                        severity="medium",
                        summary=f"Separate clause places scope restriction on '{param_phrase}'.",
                        counter_fragment_id=frag.fragment_id,
                        counter_excerpt=frag.original_text[:200],
                    )
                )
                break

    # 2. Challenge dealbreaker / high commercial claims for missed exemptions (e.g. EMD exemption / warranty exception)
    for cond in commercial_conditions:
        if cond.effective_state != EffectiveState.EFFECTIVE:
            continue
        if cond.criticality not in {CommercialCriticality.DEALBREAKER, CommercialCriticality.HIGH}:
            continue
        cited_ids = {ev.source_fragment_id for ev in cond.evidence}
        cat_kw = "emd" if "emd" in cond.category.value else ("warranty" if "warranty" in cond.category.value else cond.category.value.replace("_", " "))
        for frag in all_frags:
            if frag.fragment_id in cited_ids:
                continue
            txt_l = frag.original_text.lower()
            if cat_kw in txt_l and _EXCEPTION_WORD_RE.search(frag.original_text) and not cond.exceptions:
                findings.append(
                    ChallengeFinding(
                        challenge_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"ch:cexc:{cond.condition_id}:{frag.fragment_id}")),
                        requirement_id=cond.condition_id,
                        category=ChallengeCategory.MISSED_EXCEPTION,
                        severity="high",
                        summary=f"Cross-document search found exemption/exception clause for '{cond.category.value}'.",
                        counter_fragment_id=frag.fragment_id,
                        counter_excerpt=frag.original_text[:200],
                    )
                )
                break

    return findings


def challenge_with_independent_gateway(
    findings: list[ChallengeFinding],
    *,
    technical_requirements: list[TechnicalRequirementIR],
    doc_index: DocumentIndex,
    gateway: object | None = None,
    primary_provider: str | None = None,
    primary_model: str | None = None,
    external_data_authorized: bool = False,
) -> list[ChallengeFinding]:
    """Escalate ONLY unresolved high-risk contradictions to an independent challenger model when authorized."""
    if gateway is None:
        return findings
    from pydantic import BaseModel
    from axiom.providers.contracts import GenerationMessage, GenerationRequest
    from axiom.providers.gateway import AIGateway

    if not isinstance(gateway, AIGateway):
        return findings

    high_risk_Reqs = [
        r
        for r in technical_requirements
        if r.effective_state == EffectiveState.EFFECTIVE
        and r.modality == RequirementModality.MANDATORY
        and any(f.requirement_id == r.requirement_id for f in findings)
    ][:3]

    if not high_risk_Reqs:
        return findings

    class _ChallengeAssessment(BaseModel):
        confirmed_conflict: bool
        explanation: str

    out = list(findings)
    for req in high_risk_Reqs:
        ev_text = " ".join(ev.exact_supporting_text for ev in req.evidence_references[:2])
        rel_findings = [f for f in findings if f.requirement_id == req.requirement_id]
        counter_txt = rel_findings[0].counter_excerpt or rel_findings[0].summary if rel_findings else ""
        # Pick distinct challenger provider/model from primary if available
        cands = gateway._build_candidates_for_request(
            GenerationRequest(
                task_type="competing_evidence_verification",
                system_prompt="Audit competing evidence snippets without fabricating thresholds.",
                messages=[GenerationMessage(role="user", content=ev_text)],
            )
        )
        alt_provider = None
        alt_model = None
        for c in cands:
            if c.provider_id != primary_provider or c.model_id != primary_model:
                alt_provider = c.provider_id
                alt_model = c.model_id
                break
        if alt_provider is None:
            continue
        res = gateway.execute(
            GenerationRequest(
                task_type="competing_evidence_verification",
                system_prompt="Compare requirement excerpt against counter-evidence; report genuine conflicts strictly.",
                messages=[
                    GenerationMessage(
                        role="user",
                        content=f"CLAIM ({req.canonical_parameter_name}): {req.original_wording}\nEVIDENCE: {ev_text}\nCHALLENGE: {counter_txt}",
                    )
                ],
                response_schema=_ChallengeAssessment.model_json_schema(),
                response_model_name="_ChallengeAssessment",
                preferred_provider=alt_provider,
                preferred_model=alt_model,
                external_data_authorized=external_data_authorized,
                privacy_mode="authorized_escalation" if external_data_authorized else "local_strict",
                tender_id=req.tender_id,
            )
        )
        if res.structured_data and res.structured_data.get("confirmed_conflict"):
            out.append(
                ChallengeFinding(
                    challenge_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"ch:gw:{req.requirement_id}:{alt_provider}")),
                    requirement_id=req.requirement_id,
                    category=ChallengeCategory.SCOPE_RESTRICTION,
                    severity="high",
                    summary=f"Independent challenger ({alt_provider}:{alt_model}): {str(res.structured_data.get('explanation', ''))[:220]}",
                )
            )
    return out
