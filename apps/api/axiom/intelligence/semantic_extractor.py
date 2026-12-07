"""Semantic AI escalation extractor with strict schema output, budgets, and outage handling."""

from __future__ import annotations

import hashlib
import re
import unicodedata
import threading
import uuid
from dataclasses import dataclass, field

from axiom.compliance.models import CommercialCategory, CommercialConditionModel
from axiom.core.errors import ValidationError
from axiom.documents.coordinates import DocumentCoordinate, TextSpanOffset
from axiom.documents.document_index import DocumentIndex
from axiom.intelligence.chunk_builder import ContextUnit
from axiom.intelligence.context_builder import format_context_unit_for_prompt
from axiom.intelligence.extraction_contracts import (
    ExtractionTaskAudit,
    SemanticCommercialClaim,
    SemanticEscalationReport,
    SemanticExtractionResponse,
    SemanticTechnicalClaim,
    VerifiedClaimIssue,
)
from axiom.intelligence.modality_detector import assess_commercial_criticality
from axiom.intelligence.prompt_registry import get_versioned_prompt
from axiom.providers.base import (
    AIProvider,
    ProviderCancelledError,
    ProviderError,
    ProviderRequest,
    StructuredOutputValidationError,
)
from axiom.providers.budget import TokenBudgetExceededError, TokenBudgetTracker
from axiom.requirements.evidence import EvidenceRef, EvidenceSupportKind, ExtractionMethod
from axiom.requirements.models import (
    ComparisonOperator,
    ParameterRegistry,
    ParameterValueType,
    RequirementCategory,
    RequirementModality,
    TechnicalRequirementIR,
)
from axiom.requirements.statuses import ResolutionStatus
from axiom.requirements.units import normalize_measurement
from axiom.security.prompt_guard import validate_ai_output_claim


@dataclass(slots=True)
class SemanticEscalationResult:
    discovered_pump_names: list[str] = field(default_factory=list)
    technical_requirements: list[TechnicalRequirementIR] = field(default_factory=list)
    commercial_conditions: list[CommercialConditionModel] = field(default_factory=list)
    claim_issues: list[VerifiedClaimIssue] = field(default_factory=list)
    task_audits: list[ExtractionTaskAudit] = field(default_factory=list)
    report: SemanticEscalationReport = field(
        default_factory=lambda: SemanticEscalationReport(status="not_needed", provider_name="rules_only")
    )


def _safe_enum(enum_cls, value: str, fallback):
    try:
        return enum_cls(value)
    except ValueError:
        return fallback


_NUMERIC_LITERAL = re.compile(r"(?<![\d.,])[-+]?\d+(?:[.,]\d+)*(?!\d|[.,]\d)")


def _source_excerpt(source: str, quote: str) -> re.Match[str] | None:
    words = quote.split()
    if not words:
        return None
    pattern = r"\s+".join(re.escape(word) for word in words)
    starts_number = words[0][0].isdigit() or words[0][0] in "+-"
    left = r"(?<![\w.,+\-])" if starts_number else r"(?<!\w)"
    right = r"(?!\w)" if words[-1][-1].isalnum() else ""
    return re.search(left + pattern + right, source, re.IGNORECASE)


def _numeric_literals_grounded(excerpt: str, *fields: str | None) -> bool:
    def normalize(text: str) -> str:
        return unicodedata.normalize("NFKC", text).replace("\u2212", "-")

    source = set(_NUMERIC_LITERAL.findall(normalize(excerpt)))
    return all(
        set(_NUMERIC_LITERAL.findall(normalize(value))) <= source
        for value in fields if value
    )


def _convert_tech_claim(
    claim: SemanticTechnicalClaim,
    *,
    doc_index: DocumentIndex,
    tender_id: str,
    registry: ParameterRegistry,
) -> TechnicalRequirementIR | None:
    frag = doc_index.get_fragment(claim.source_fragment_id)
    if frag is None:
        return None
    doc = doc_index.get_document(frag.document_id)
    auth_rank = doc.revision_metadata.authority_rank if doc else 50

    cat = _safe_enum(RequirementCategory, claim.category, RequirementCategory.UNUSUAL_BESPOKE)
    reg_def = registry.get(claim.canonical_parameter_name)
    is_custom = reg_def is None

    norm = normalize_measurement(
        claim.original_value,
        claim.original_unit,
        preferred_target_unit=reg_def.canonical_unit if reg_def else None,
    )
    mod = (
        RequirementModality.INFORMATIONAL
        if claim.is_environmental_observation
        else _safe_enum(RequirementModality, claim.modality, RequirementModality.MANDATORY)
    )
    op = _safe_enum(ComparisonOperator, claim.comparison_operator, ComparisonOperator.EQ)

    match = _source_excerpt(frag.original_text, claim.quoted_excerpt)
    if match is None:
        return None
    excerpt = match.group()
    ok, _reasons = validate_ai_output_claim(
        fragment_text=frag.original_text,
        quoted_excerpt=excerpt,
        claimed_fields=[
            claim.canonical_parameter_name,
            claim.original_wording,
            claim.original_value,
            claim.pump_tag_or_name or "",
        ],
    )
    if not ok:
        return None
    if not _numeric_literals_grounded(excerpt, claim.original_value, claim.original_wording):
        return None
    if claim.original_unit:
        unit = unicodedata.normalize("NFKC", claim.original_unit).strip()
        normalized_excerpt = unicodedata.normalize("NFKC", excerpt)
        if unit and not re.search(r"(?<![^\W\d_])" + re.escape(unit) + r"(?![\w/])", normalized_excerpt, re.I):
            return None
    if is_custom:
        registry.register_custom_parameter(claim.canonical_parameter_name, category=cat)
    span_idx = match.start()

    return TechnicalRequirementIR(
        requirement_id=str(uuid.uuid4()),
        tender_id=tender_id,
        associated_pump_id=claim.pump_tag_or_name,
        project_scope="pump" if claim.pump_tag_or_name else "project_wide",
        category=cat,
        canonical_parameter_name=claim.canonical_parameter_name,
        is_custom_unseen_parameter=is_custom,
        original_wording=claim.original_wording,
        original_value=claim.original_value,
        original_unit=claim.original_unit,
        normalized_value=norm.normalized_decimal if norm.normalized_decimal is not None else claim.original_value,
        normalized_unit=norm.normalized_unit,
        value_type=ParameterValueType.SCALAR if norm.normalized_decimal is not None else ParameterValueType.TEXTUAL,
        comparison_operator=op,
        modality=mod,
        exceptions=claim.exceptions,
        dependencies=claim.dependencies,
        evidence_references=[
            EvidenceRef(
                evidence_id=str(uuid.uuid4()),
                source_fragment_id=frag.fragment_id,
                document_id=frag.document_id,
                coordinate=DocumentCoordinate(
                    document_id=frag.document_id,
                    page_number=frag.page_number,
                    sheet_name=frag.sheet_name,
                    cell_range=frag.cell_range,
                    bbox=frag.bbox,
                    text_span=TextSpanOffset(char_start=span_idx, char_end=span_idx + len(excerpt)),
                    clause_ref=frag.clause_ref,
                ),
                text_span=TextSpanOffset(char_start=span_idx, char_end=span_idx + len(excerpt)),
                exact_supporting_text=excerpt,
                bbox=frag.bbox,
                extraction_method=ExtractionMethod.AI_STRUCTURED,
                support_kind=EvidenceSupportKind.SEMANTIC_SUPPORT,
                source_content_hash=frag.content_hash,
                entity_binding_verified=False,
                authority_rank=auth_rank,
            )
        ],
        resolution_status=ResolutionStatus.STATED,
        semantic_fingerprint=hashlib.sha256(
            f"{claim.pump_tag_or_name}|{claim.canonical_parameter_name}|{claim.original_value}".encode()
        ).hexdigest(),
    )


def _convert_commercial_claim(
    claim: SemanticCommercialClaim,
    *,
    doc_index: DocumentIndex,
    tender_id: str,
) -> CommercialConditionModel | None:
    frag = doc_index.get_fragment(claim.source_fragment_id)
    if frag is None:
        return None
    doc = doc_index.get_document(frag.document_id)
    auth_rank = doc.revision_metadata.authority_rank if doc else 50
    cat = _safe_enum(CommercialCategory, claim.category, CommercialCategory.ARBITRARY_CUSTOM)
    crit = assess_commercial_criticality(claim.original_obligation, cat.value)
    op = _safe_enum(ComparisonOperator, claim.operator, ComparisonOperator.NONE)
    norm = (
        normalize_measurement(claim.threshold, claim.measurement_unit)
        if claim.threshold
        else None
    )
    match = _source_excerpt(frag.original_text, claim.quoted_excerpt)
    if match is None:
        return None
    excerpt = match.group()
    ok, _reasons = validate_ai_output_claim(
        fragment_text=frag.original_text,
        quoted_excerpt=excerpt,
        claimed_fields=[
            claim.original_obligation,
            claim.required_action,
            claim.custom_category_label or "",
        ],
    )
    if not ok:
        return None
    if not _numeric_literals_grounded(
        excerpt, claim.threshold, claim.deadline, claim.eligibility_period,
        claim.original_obligation, claim.required_action, claim.consequence_of_noncompliance,
        *claim.exceptions,
    ):
        return None
    span_idx = match.start()

    return CommercialConditionModel(
        condition_id=str(uuid.uuid4()),
        tender_id=tender_id,
        category=cat,
        custom_category_label=claim.custom_category_label,
        original_obligation=claim.original_obligation,
        responsible_party=claim.responsible_party,
        required_action=claim.required_action,
        threshold=norm.normalized_decimal if (norm and norm.normalized_decimal is not None) else claim.threshold,
        operator=op,
        measurement_unit=claim.measurement_unit,
        normalized_threshold=norm.normalized_decimal if norm else None,
        normalized_unit=norm.normalized_unit if norm else None,
        deadline=claim.deadline,
        eligibility_period=claim.eligibility_period,
        required_document=claim.required_document,
        exceptions=claim.exceptions,
        consequence_of_noncompliance=claim.consequence_of_noncompliance,
        criticality=crit.criticality,
        criticality_reason=claim.criticality_reason,
        evidence=[
            EvidenceRef(
                evidence_id=str(uuid.uuid4()),
                source_fragment_id=frag.fragment_id,
                document_id=frag.document_id,
                coordinate=DocumentCoordinate(
                    document_id=frag.document_id,
                    page_number=frag.page_number,
                    sheet_name=frag.sheet_name,
                    cell_range=frag.cell_range,
                    bbox=frag.bbox,
                    text_span=TextSpanOffset(char_start=span_idx, char_end=span_idx + len(excerpt)),
                    clause_ref=frag.clause_ref,
                ),
                text_span=TextSpanOffset(char_start=span_idx, char_end=span_idx + len(excerpt)),
                exact_supporting_text=excerpt,
                bbox=frag.bbox,
                extraction_method=ExtractionMethod.AI_STRUCTURED,
                support_kind=EvidenceSupportKind.SEMANTIC_SUPPORT,
                source_content_hash=frag.content_hash,
                authority_rank=auth_rank,
            )
        ],
        resolution_status=ResolutionStatus.STATED,
    )


def _infer_unit_task_type(unit: ContextUnit) -> str:
    kind = (unit.unit_kind or "").lower()
    if "commercial" in kind or "eligibility" in kind or "term" in kind:
        return "commercial_requirement_extraction"
    if "corrigendum" in kind or "addendum" in kind or "amendment" in kind:
        return "corrigendum_resolution"
    if "residual" in kind:
        return "residual_semantic_extraction"
    if "image" in kind or "drawing" in kind:
        return "image_and_drawing_understanding"
    if "table" in kind or "datasheet" in kind or "boq" in kind:
        return "technical_requirement_extraction"
    return "complex_clause_interpretation"


def run_semantic_escalation(
    units: list[ContextUnit],
    *,
    doc_index: DocumentIndex,
    tender_id: str,
    registry: ParameterRegistry,
    provider: AIProvider | None,
    budget_tracker: TokenBudgetTracker,
    external_data_authorized: bool = False,
    timeout_seconds: float = 30.0,
    cancel_event: threading.Event | None = None,
    gateway: object | None = None,
    workspace_id: str | None = None,
    settings: object | None = None,
    max_units: int | None = None,
) -> SemanticEscalationResult:
    """Escalate complex/unusual context units through the unified AIGateway with strict schema & safety."""
    from axiom.core.config import Settings, get_settings
    from axiom.providers.contracts import canonicalize_provider_id
    from axiom.providers.gateway import AIGateway

    escalated_units = [u for u in units if u.needs_semantic_escalation]
    if not escalated_units:
        return SemanticEscalationResult(
            report=SemanticEscalationReport(
                status="not_needed",
                provider_name=provider.provider_name if provider else "rules_only",
                message="All context units resolved by deterministic rules.",
            )
        )

    # Prioritize explicitly flagged sections before enforcing the profile budget.
    escalated_units.sort(key=lambda unit: (
        -len(unit.escalation_reasons), -unit.authority_rank,
        unit.document_role.value, unit.section_label.casefold(),
        unit.fragments[0].content_hash if unit.fragments else "",
    ))
    selected_units = escalated_units if max_units is None else escalated_units[:max_units]
    deferred_count = len(escalated_units) - len(selected_units)

    active_gateway: AIGateway | None = gateway if isinstance(gateway, AIGateway) else None
    if active_gateway is None:
        if provider is None:
            return SemanticEscalationResult(
                report=SemanticEscalationReport(
                    status="skipped_rules_only",
                    provider_name="rules_only",
                    escalated_units_count=len(escalated_units),
                    message=f"{len(escalated_units)} unit(s) flagged for semantic escalation, but AXIOM_AI_PROVIDER=rules_only.",
                )
            )
        # Wrap explicit provider cleanly into AIGateway so all calls pass through one shared gateway
        cfg = settings if isinstance(settings, Settings) else get_settings()
        ws = workspace_id or (
            doc_index.list_documents()[0].workspace_id if doc_index.list_documents() else f"ws_{tender_id}"
        )
        pid = canonicalize_provider_id(provider.provider_name) or "ollama_local"
        base_policy = AIGateway(cfg, workspace_id=ws).policy
        caps = provider.discover_capabilities()
        for assign in base_policy.task_assignments.values():
            assign.primary_provider = pid
            assign.primary_model = caps.model_name
        active_gateway = AIGateway(
            cfg,
            workspace_id=ws,
            policy=base_policy,
            adapter_overrides={pid: provider},
        )

    if provider is not None:
        avail, avail_msg = provider.check_available()
        if not avail:
            return SemanticEscalationResult(
                report=SemanticEscalationReport(
                    status="degraded_provider_unavailable",
                    provider_name=provider.provider_name,
                    escalated_units_count=len(escalated_units),
                    message=f"Semantic AI escalation unavailable: {avail_msg}",
                )
            )

    prompt = get_versioned_prompt("hybrid_escalation")
    result = SemanticEscalationResult()
    accepted = 0
    last_provider_used = provider.provider_name if provider else "gateway"
    failed_units = 0

    for unit in selected_units:
        context_block = format_context_unit_for_prompt(unit)
        est_tokens = max(250, len(context_block) // 3)
        unit_task = _infer_unit_task_type(unit)
        try:
            budget_tracker.ensure_can_spend(est_tokens)
            req = ProviderRequest(
                prompt_id=unit_task,
                prompt_version=prompt.version,
                system_instruction=prompt.system_instruction,
                untrusted_context_block=context_block,
                response_model=SemanticExtractionResponse,
                timeout_seconds=timeout_seconds,
                external_data_authorized=external_data_authorized,
                workspace_id=workspace_id,
                tender_id=tender_id,
            )
            resp = active_gateway.generate_structured(req, cancel_event=cancel_event)
            last_provider_used = resp.provider_name
            budget_tracker.record_usage(resp.usage)
        except StructuredOutputValidationError:
            failed_units += 1
            result.task_audits.append(ExtractionTaskAudit(
                task_name="semantic_ai:invalid_response", mode="semantic_ai",
                context_unit_id=unit.unit_id,
                source_fragment_ids=[frag.fragment_id for frag in unit.fragments],
                items_extracted=0, provider_used=last_provider_used,
                notes="Structured response failed validation.",
            ))
            continue
        except ValidationError as exc:
            result.report = SemanticEscalationReport(
                status="degraded_unauthorized",
                provider_name=last_provider_used,
                escalated_units_count=len(escalated_units),
                accepted_claims_count=accepted,
                tokens_used=budget_tracker.used_tokens,
                message=exc.message,
            )
            return result
        except TokenBudgetExceededError as exc:
            result.report = SemanticEscalationReport(
                status="degraded_budget_exceeded",
                provider_name=last_provider_used,
                escalated_units_count=len(escalated_units),
                accepted_claims_count=accepted,
                tokens_used=budget_tracker.used_tokens,
                message=exc.message,
            )
            return result
        except (ProviderError, ProviderCancelledError) as exc:
            result.report = SemanticEscalationReport(
                status="failed_provider_error",
                provider_name=last_provider_used,
                escalated_units_count=len(escalated_units),
                accepted_claims_count=accepted,
                tokens_used=budget_tracker.used_tokens,
                message=f"Provider outage/validation failure during '{unit.unit_id}': {exc.message}",
            )
            return result

        unit_count = 0
        for p_name in resp.parsed.pump_names_discovered:
            if p_name not in result.discovered_pump_names:
                result.discovered_pump_names.append(p_name)

        source_ids = {frag.fragment_id for frag in unit.fragments}
        for claim_type, claims, convert in (
            ("technical", resp.parsed.technical_claims, lambda claim: _convert_tech_claim(
                claim, doc_index=doc_index, tender_id=tender_id, registry=registry
            )),
            ("commercial", resp.parsed.commercial_claims, lambda claim: _convert_commercial_claim(
                claim, doc_index=doc_index, tender_id=tender_id
            )),
        ):
            for claim in claims:
                allowed = claim.source_fragment_id in source_ids
                converted = convert(claim) if allowed else None
                if isinstance(converted, TechnicalRequirementIR):
                    result.technical_requirements.append(converted)
                elif isinstance(converted, CommercialConditionModel):
                    result.commercial_conditions.append(converted)
                else:
                    result.claim_issues.append(VerifiedClaimIssue(
                        claim_type=claim_type,
                        parameter_or_category=(
                            claim.canonical_parameter_name if claim_type == "technical" else claim.category
                        ),
                        source_fragment_id=claim.source_fragment_id if allowed else "",
                        reason=(
                            "Semantic claim failed source quotation or numeric grounding."
                            if allowed else "Semantic claim cited a fragment outside its context unit."
                        ),
                        quoted_excerpt="",
                    ))
                    continue
                unit_count += 1

        accepted += unit_count
        result.task_audits.append(
            ExtractionTaskAudit(
                task_name=f"semantic_ai:{unit.unit_kind}:{unit.section_label[:48]}",
                mode="semantic_ai",
                context_unit_id=unit.unit_id,
                source_fragment_ids=[f.fragment_id for f in unit.fragments],
                items_extracted=unit_count,
                provider_used=f"{resp.provider_name}:{resp.model_name}",
                notes=f"prompt={prompt.prompt_id}@{prompt.version}",
            )
        )

    result.report = SemanticEscalationReport(
        status="failed_provider_error" if failed_units else "executed",
        provider_name=last_provider_used,
        escalated_units_count=len(escalated_units),
        accepted_claims_count=accepted,
        tokens_used=budget_tracker.used_tokens,
        message=(
            f"Semantic AI completed {len(selected_units) - failed_units} unit(s). "
            f"{failed_units} invalid response(s), {deferred_count} deferred by profile."
        ),
    )
    return result
