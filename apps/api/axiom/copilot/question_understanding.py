"""Phase 19 Question Understanding Engine: typo/slang normalization, entity/parameter binding & coreference."""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from axiom.copilot.conversation_memory import resolve_coreferences
from axiom.copilot.models import (
    ConversationFocusState,
    CopilotScopeMode,
    SemanticContextEnvelope,
    StructuredQuestionIntent,
)
from axiom.persistence.models import Document, PumpEntity

_TYPO_AND_SLANG_MAP: dict[str, str] = {
    "pums": "pumps",
    "pumpss": "pumps",
    "pimp": "pump",
    "pmp": "pump",
    "moter": "motor",
    "motr": "motor",
    "hed": "head",
    "haed": "head",
    "tdh": "head total dynamic head",
    "flw": "flow",
    "npshr": "npsh required",
    "npsha": "npsh available",
    "valeu": "value",
    "vlaue": "value",
    "valv": "valve",
    "documnts": "documents",
    "documet": "document",
    "docs": "documents",
    "papres": "documents",
    "missng": "missing",
    "mising": "missing",
    "leftout": "missing",
    "changd": "changed",
    "modifed": "changed",
    "updatd": "changed",
    "corigendum": "corrigendum",
    "highst": "highest",
    "higest": "highest",
    "max": "highest",
    "maximum": "highest",
    "largest": "highest",
    "biggest": "highest",
    "most": "most",
    "lowst": "lowest",
    "min": "lowest",
    "minimum": "lowest",
    "smallest": "lowest",
    "compair": "compare",
    "cmpr": "compare",
    "vs": "compare",
    "diff": "compare difference",
    "expln": "explain",
    "smpl": "simply",
    "simpler": "simply",
    "reqd": "required",
    "reqs": "requirements",
    "req": "requirement",
    "specs": "specifications",
    "kw": "power kw",
    "bhp": "power bhp",
    "hp": "power hp",
    "gpm": "flow gpm",
    "lps": "flow lps",
    "rpm": "speed rpm",
    "moc": "material",
    "emd": "emd earnest money deposit",
    "ld": "liquidated damages",
    "pbg": "performance bank guarantee",
}

_PARAMETER_SYNONYMS: dict[str, tuple[str, ...]] = {
    "head": ("head", "tdh", "total dynamic head", "discharge head", "delivery head", "mwc", "meters"),
    "power": (
        "power",
        "motor",
        "kw",
        "kilowatt",
        "bhp",
        "shaft power",
        "absorbed power",
        "brake power",
        "horsepower",
        "rating",
        "driver",
    ),
    "flow": ("flow", "capacity", "discharge", "m3/h", "m3/hr", "gpm", "lps", "l/s", "lpm", "volume"),
    "npsh": ("npsh", "npshr", "npsha", "cavitation", "suction head"),
    "speed": ("speed", "rpm", "rotational", "pole"),
    "efficiency": ("efficiency", "eff", "%"),
    "material": ("material", "moc", "casing", "impeller", "shaft", "ss316", "ss304", "cf8m", "duplex", "bronze", "cast iron"),
    "quantity": ("quantity", "qty", "how many", "count", "number of", "units", "nos"),
    "temperature": ("temperature", "temp", "deg c", "celsius", "fahrenheit"),
    "pressure": ("pressure", "bar", "psi", "mpa", "kpa", "suction pressure", "shutoff", "mawp"),
    "voltage": ("voltage", "volt", "hz", "frequency", "phase", "electrical", "ex proof", "atex", "explosion"),
    "deadline": ("deadline", "due date", "submission date", "closing", "validity", "opening date"),
    "commercial": ("emd", "earnest money", "bank guarantee", "pbg", "warranty", "liquidated damages", "payment", "commercial", "penalty"),
    "documents": ("documents", "submittal", "certificate", "forms", "bid document", "needed to submit", "checklist", "enclosures"),
}

_EXTREMUM_HIGH_RE = re.compile(r"\b(?:highest|most|largest|biggest|maximum|max|top|heaviest|greatest|strongest)\b", re.IGNORECASE)
_EXTREMUM_LOW_RE = re.compile(r"\b(?:lowest|least|smallest|minimum|min|lightest|weakest)\b", re.IGNORECASE)
_COMPLETE_LIST_RE = re.compile(r"\b(?:all|every|complete|full\s+list|entire|list\s+all|show\s+all|list\s+every|list\s+of)\b", re.IGNORECASE)
_IMPORTANT_ONLY_RE = re.compile(
    r"\b(?:important|critical|key|major|must[\s-]have|top|high[\s-]risk|essential|priority|reject|rejection|disqualif\w*|dealbreaker\w*)\b",
    re.IGNORECASE,
)
_SIMPLY_RE = re.compile(r"\b(?:simply|simple|plain|layman|beginner|eli5|short\s+summary|briefly|tldr|in\s+simple)\b", re.IGNORECASE)
_COUNTERFACTUAL_RE = re.compile(
    r"\b(?:what\s+if|suppose|assuming|instead\s+of|change\s+(?:the\s+)?(?:head|flow|speed|efficiency|power)\s+to|recalculate)\b",
    re.IGNORECASE,
)
_WHY_CHANGED_RE = re.compile(
    r"\b(?:why\s+was\s+(?:it|this|that)\s+(?:changed|updated|modified|revised)|what\s+changed|corrigend|addend|amendment|diff|supersede|original\s+value|previous\s+value|earlier\s+value|before\s+revision)\b",
    re.IGNORECASE,
)
_WHY_VALUE_RE = re.compile(r"\b(?:why\s+(?:is\s+|are\s+|does\s+|this|that)\b|why\s+needs|reason\s+for|explain\s+why|\bwhy\b)\b", re.IGNORECASE)
_PROVENANCE_RE = re.compile(
    r"\b(?:where\s+(?:is|was)\s+(?:that|this|it)?(?:\s+\w+){0,3}\s*(?:mentioned|stated|from|written)|where\s+did\s+you\s+get(?:\s+(?:this|that|it))?(?:\s+\w+)?|where\s+mentioned|which\s+(?:page|clause|document|sheet|cell)|source|evidence|citation|prove|quote)\b",
    re.IGNORECASE,
)
_MISSING_RE = re.compile(
    r"\b(?:missing|unresolved|not\s+stated|gap|gaps|incomplete|unknown|unrecovered|skipped|left\s+out|residual)\b",
    re.IGNORECASE,
)
_DOCS_NEEDED_RE = re.compile(
    r"\b(?:which\s+documents|what\s+documents|documents\s+(?:are\s+)?needed|required\s+documents|mandatory\s+documents|bid\s+documents|submittal|deliverables|certificates\s+required)\b",
    re.IGNORECASE,
)
_COMPARE_RE = re.compile(
    r"\b(?:compare|comparison|versus|difference\s+between|differ\s+between|side[\s-]by[\s-]side)\b",
    re.IGNORECASE,
)
_HOW_MANY_PUMPS_RE = re.compile(
    r"\b(?:how\s+many\s+pump|total\s+(?:number\s+of\s+)?pump|count\s+(?:of\s+)?pump|number\s+of\s+pump|pump\s+count|pumps\s+(?:needed|requested|required)|kitne\s+pump)\b",
    re.IGNORECASE,
)
_TELL_EVERYTHING_RE = re.compile(
    r"\b(?:tell\s+(?:me\s+)?everything|full\s+(?:details|profile|summary|breakdown)|all\s+details|describe\s+(?:this|it)|everything\s+about)\b",
    re.IGNORECASE,
)
_GENERIC_TAG_RE = re.compile(r"\b[A-Z]{1,5}[-_/]?\d{2,5}[A-Z]?(?:/[A-Z0-9]+)?\b")


def normalize_user_question(question: str) -> str:
    """Normalize informal wording, punctuation, typos, and industrial pump abbreviations cleanly."""
    text = " ".join((question or "").strip().split())
    if not text:
        return ""
    tokens = re.findall(r"[A-Za-z0-9/._-]+|[^\w\s]", text)
    out: list[str] = []
    for tok in tokens:
        low = tok.lower()
        # Preserve pump-tag tokens like P-101 or m3/h untouched unless exact typo key matches
        if re.match(r"^[A-Za-z]{1,4}-\d{2,4}", tok):
            out.append(tok)
            continue
        mapped = _TYPO_AND_SLANG_MAP.get(low)
        if mapped:
            out.append(mapped)
        else:
            out.append(tok)
    normalized = " ".join(out)
    # Restore spacing before punctuation
    normalized = re.sub(r"\s+([?!.,;:])", r"\1", normalized)
    return normalized


def _extract_parameters(raw_q: str, norm_q: str) -> list[str]:
    combined = f"{raw_q.lower()} {norm_q.lower()}"
    found: list[str] = []
    for param, syns in _PARAMETER_SYNONYMS.items():
        if any(re.search(rf"(?<![a-z0-9]){re.escape(s)}(?![a-z0-9])", combined) for s in syns):
            found.append(param)
    return found


def _extract_tender_entities_and_docs(
    db: Session | None,
    *,
    raw_q: str,
    tender_id: str | None,
) -> tuple[list[str], list[str], list[dict[str, str]]]:
    """Dynamically match pump tags and filenames present in DB (zero hardcoding)."""
    matched_tags: list[str] = []
    matched_docs: list[str] = []
    pump_records: list[dict[str, str]] = []
    q_low = raw_q.lower()

    if db is not None and tender_id:
        pumps = list(
            db.scalars(
                select(PumpEntity)
                .where(PumpEntity.tender_pack_id == tender_id)
                .order_by(PumpEntity.primary_tag.asc())
            ).all()
        )
        for p in pumps:
            pump_records.append(
                {
                    "id": p.id,
                    "tag": p.primary_tag,
                    "lifecycle_class": p.lifecycle_class,
                    "service_name": p.service_name or "",
                }
            )
            candidates = [p.primary_tag, *(p.aliases_json or [])]
            if any(c and re.search(rf"(?<![A-Za-z0-9]){re.escape(c.lower())}(?![A-Za-z0-9])", q_low) for c in candidates):
                matched_tags.append(p.primary_tag)
            elif p.service_name and len(p.service_name.strip()) >= 4 and p.service_name.strip().lower() in q_low:
                matched_tags.append(p.primary_tag)

        docs = list(
            db.scalars(
                select(Document).where(Document.tender_pack_id == tender_id)
            ).all()
        )
        for d in docs:
            fname = d.original_filename or ""
            stem = re.sub(r"\.[a-z0-9]{2,5}$", "", fname.lower())
            if fname.lower() in q_low or (len(stem) >= 4 and stem in q_low):
                matched_docs.append(fname)

    # Fallback generic tag pattern (still zero hardcoding: only syntactic identifier shapes)
    for m in _GENERIC_TAG_RE.finditer(raw_q):
        tok = m.group(0)
        if tok.upper() in {"API610", "ASME", "ISO", "ATEX", "IEC", "NPSH", "NFPA", "ASTM"}:
            continue
        if re.match(r"^\d", tok):
            continue
        if tok not in matched_tags:
            matched_tags.append(tok)

    return list(dict.fromkeys(matched_tags)), list(dict.fromkeys(matched_docs)), pump_records


def _extract_counterfactual_overrides(raw_q: str) -> dict[str, Any]:
    """Parse numeric what-if overrides like 'what if head becomes 80 m' cleanly."""
    overrides: dict[str, Any] = {}
    patterns = {
        "flow": r"flow(?:\s+rate)?\s*(?:=|to|becomes|is|at)?\s*(\d+(?:\.\d+)?)\s*(m3/h|m3/hr|gpm|lps|l/s)?",
        "head": r"head\s*(?:=|to|becomes|is|at)?\s*(\d+(?:\.\d+)?)\s*(m|ft|bar)?",
        "efficiency": r"(?:eff|efficiency)\s*(?:=|to|becomes|is|at)?\s*(\d+(?:\.\d+)?)\s*%?",
        "speed": r"(?:speed|rpm)\s*(?:=|to|becomes|is|at)?\s*(\d+(?:\.\d+)?)\s*(?:rpm)?",
        "motor_power": r"(?:motor|power)\s*(?:=|to|becomes|is|at)?\s*(\d+(?:\.\d+)?)\s*(kw|bhp|hp)?",
    }
    low = raw_q.lower()
    for key, pat in patterns.items():
        m = re.search(pat, low)
        if m:
            try:
                overrides[key] = float(m.group(1))
                if m.lastindex and m.lastindex >= 2 and m.group(2):
                    overrides[f"{key}_unit"] = m.group(2)
            except ValueError:
                pass
    return overrides


class SemanticIntentHint(BaseModel):
    """Optional compact AI refinement when deterministic parsing detects compound ambiguity."""

    user_objective: str
    secondary_objectives: list[str] = Field(default_factory=list)
    requested_parameters: list[str] = Field(default_factory=list)
    expected_answer_format: str = "direct"
    needs_clarification: bool = False
    clarification_question: str | None = None


def understand_question(
    question: str,
    *,
    context: SemanticContextEnvelope,
    focus_state: ConversationFocusState,
    scope_mode: CopilotScopeMode | None = None,
    db: Session | None = None,
) -> StructuredQuestionIntent:
    """Understand natural-language, informal, misspelled, multi-part & follow-up tender questions."""
    raw = (question or "").strip()
    norm = normalize_user_question(raw)
    combined = f"{raw} {norm}".lower()

    explicit_tags, matched_docs, _ = _extract_tender_entities_and_docs(
        db,
        raw_q=raw,
        tender_id=context.tender_id,
    )
    requested_params = _extract_parameters(raw, norm)

    coref = (
        resolve_coreferences(
            db,
            question=raw,
            context=context,
            focus_state=focus_state,
            explicit_entities=explicit_tags,
        )
        if db is not None
        else {
            "resolved_references": {},
            "ambiguities": [],
            "target_pump_id": context.page_context.selected_pump_id,
            "target_pump_tag": None,
            "target_requirement_id": context.page_context.selected_requirement_id,
            "target_document_id": context.page_context.selected_document_id,
            "target_finding_id": context.page_context.selected_finding_id,
            "comparison_ids": [],
            "comparison_tags": [],
        }
    )

    referenced_entities = list(explicit_tags)
    if coref.get("target_pump_tag") and coref["target_pump_tag"] not in referenced_entities:
        referenced_entities.append(str(coref["target_pump_tag"]))
    for ctag in coref.get("comparison_tags") or []:
        if ctag not in referenced_entities:
            referenced_entities.append(str(ctag))
    referenced_entities.extend(matched_docs)

    # Revision scope detection
    revision_scope: str = "effective"
    if re.search(r"\b(?:original|base|initial|before\s+amend|before\s+corrigend|superseded)\b", combined):
        revision_scope = "original"
    if _WHY_CHANGED_RE.search(raw) or re.search(r"\b(?:change|corrigend|addend|revision|timeline|amendment)\b", combined):
        if revision_scope == "original" and "vs" in combined:
            revision_scope = "diff"
        elif "diff" in combined or "changed" in combined or "amendment" in combined or "corrigend" in combined:
            revision_scope = "diff"

    # Flags
    is_extremum_high = bool(_EXTREMUM_HIGH_RE.search(combined))
    is_extremum_low = bool(_EXTREMUM_LOW_RE.search(combined))
    is_complete_list = bool(_COMPLETE_LIST_RE.search(combined))
    is_important_only = bool(_IMPORTANT_ONLY_RE.search(combined))
    is_simply = bool(_SIMPLY_RE.search(combined))
    is_counterfactual = bool(_COUNTERFACTUAL_RE.search(raw))
    wants_provenance = bool(_PROVENANCE_RE.search(raw))
    wants_why_value = bool(_WHY_VALUE_RE.search(raw))
    wants_why_changed = bool(_WHY_CHANGED_RE.search(raw))
    wants_missing = bool(_MISSING_RE.search(combined))
    wants_docs = bool(_DOCS_NEEDED_RE.search(combined)) or (
        "documents" in requested_params and any(k in combined for k in ("need", "submit", "requir", "list", "which", "what"))
    )
    wants_compare = bool(_COMPARE_RE.search(combined)) or len(referenced_entities) >= 2 and (
        "compare" in combined or "difference" in combined or "better" in combined or "higher" in combined
    )
    wants_how_many_pumps = bool(_HOW_MANY_PUMPS_RE.search(combined)) or (
        "quantity" in requested_params and any(k in combined for k in ("pump", "pumps", "unit", "tag"))
    )
    wants_tell_everything = bool(_TELL_EVERYTHING_RE.search(combined))

    # Determine primary & secondary objectives cleanly
    secondary_intents: list[str] = []
    required_sources: list[str] = []
    comparison_condition: dict[str, Any] = {}
    filters: dict[str, Any] = {"revision_scope": revision_scope}
    if is_important_only:
        filters["only_important"] = True
    if is_complete_list:
        filters["include_all"] = True

    requires_calc = is_counterfactual or (
        "power" in requested_params
        and any(k in combined for k in ("most power", "needs", "require", "absorbed", "shaft", "hydraulic", "calculate", "why"))
    ) or any(k in combined for k in ("calculate", "recalculate", "npsh margin", "specific speed", "formula", "physics"))

    # Primary intent selection by specificity
    if is_counterfactual:
        primary_intent = "counterfactual"
        user_objective = "counterfactual_what_if"
        comparison_condition["overrides"] = _extract_counterfactual_overrides(raw)
        required_sources.extend(["structured_pumps", "engineering_findings"])
    elif wants_how_many_pumps:
        primary_intent = "pump_quantity"
        user_objective = "pump_quantity"
        required_sources.extend(["structured_pumps", "commercial_requirements", "document_fragments"])
    elif (is_extremum_high or is_extremum_low) and any(
        k in combined for k in ("pump", "which", "has", "have", "needs", "highest", "lowest", "most")
    ) and not wants_compare:
        primary_intent = "extremum_ranking"
        user_objective = "extremum_ranking"
        direction = "lowest" if is_extremum_low else "highest"
        target_param = requested_params[0] if requested_params else "power"
        comparison_condition = {"extremum": direction, "parameter": target_param}
        required_sources.extend(["structured_pumps", "engineering_findings", "document_fragments"])
    elif wants_compare:
        primary_intent = "pump_compare"
        user_objective = "pump_comparison"
        comparison_condition = {"targets": referenced_entities[:8]}
        required_sources.extend(["structured_pumps", "engineering_findings"])
    elif wants_docs:
        primary_intent = "mandatory_documents"
        user_objective = "document_list"
        required_sources.extend(["commercial_requirements", "document_fragments", "structured_pumps"])
    elif wants_missing:
        primary_intent = "zero_loss_gaps"
        user_objective = "missing_gap_audit"
        required_sources.extend(["zero_loss_ledger", "document_fragments", "structured_pumps"])
    elif wants_why_changed or ("amendment" in combined or "corrigend" in combined or "timeline" in combined or "time machine" in combined):
        primary_intent = "revisions_diff"
        user_objective = "change_explanation"
        required_sources.extend(["revision_history", "structured_pumps", "document_fragments"])
    elif wants_provenance and not (explicit_tags or requested_params):
        primary_intent = "provenance_trace"
        user_objective = "provenance_trace"
        required_sources.extend(["document_fragments", "structured_pumps", "commercial_requirements"])
    elif wants_why_value:
        primary_intent = "value_explanation"
        user_objective = "value_explanation"
        required_sources.extend(["revision_history", "structured_pumps", "engineering_findings", "document_fragments"])
    elif is_complete_list and any(k in combined for k in ("pump", "pumps")) and not explicit_tags:
        primary_intent = "pump_compare"
        user_objective = "complete_pump_details"
        comparison_condition = {"targets": [], "include_all": True}
        required_sources.extend(["structured_pumps", "engineering_findings"])
    elif is_important_only and any(k in combined for k in ("condition", "commercial", "term", "requirement", "clause", "rule", "eligibility", "bid", "reject", "disqualif")):
        primary_intent = "important_conditions"
        user_objective = "important_conditions"
        required_sources.extend(["commercial_requirements", "revision_history", "engineering_findings"])
    elif any(k in combined for k in ("npsh", "motor", "physics", "feasibility", "unsat", "engineering", "z3", "validation finding", "warning", "margin")):
        primary_intent = "engineering_check"
        user_objective = "engineering_validation"
        required_sources.extend(["engineering_findings", "structured_pumps", "document_fragments"])
    elif any(k in combined for k in ("kpi", "calculated", "metric", "dashboard", "formula", "hypercore", "speedup", "benchmark", "cache", "ocr")):
        primary_intent = "dashboard_or_performance"
        user_objective = "dashboard_or_performance"
        required_sources.extend(["processing_telemetry", "workspace_overview"])
    elif any(k in combined for k in ("graph", "relationship", "connected", "linked", "depend")):
        primary_intent = "graph_explore"
        user_objective = "graph_explore"
        required_sources.extend(["knowledge_graph", "structured_pumps"])
    elif wants_tell_everything and (coref.get("target_pump_id") or coref.get("target_requirement_id") or explicit_tags):
        primary_intent = "entity_profile"
        user_objective = "tell_everything"
        required_sources.extend(["structured_pumps", "engineering_findings", "revision_history", "document_fragments"])
    elif explicit_tags or coref.get("target_pump_id") or any(p in requested_params for p in ("head", "flow", "power", "npsh", "speed", "material", "efficiency")):
        primary_intent = "pump_query"
        user_objective = "attribute_lookup" if requested_params else "pump_overview"
        required_sources.extend(["structured_pumps", "engineering_findings", "document_fragments"])
    elif any(k in combined for k in ("emd", "commercial", "eligibility", "warranty", "penalty", "liquidated", "payment term", "bid security", "turnover", "experience", "deadline")):
        primary_intent = "commercial_compliance"
        user_objective = "commercial_compliance"
        required_sources.extend(["commercial_requirements", "document_fragments", "revision_history"])
    elif re.fullmatch(
        r"(?:(?:hi+|hello+|hey+|good\s+(?:morning|afternoon|evening))(?:\s+(?:axiom|copilot|there))?|how\s+are\s+you(?:\s+doing)?|thanks?(?:\s+you)?|thank\s+you|ok(?:ay)?|cool|got\s+it|nice|great|help|who\s+are\s+you|what\s+can\s+you\s+do)[!?.,\s]*",
        raw.lower(),
    ):
        primary_intent = "workspace_overview" if not context.tender_id else "tender_overview"
        user_objective = "greeting"
        required_sources.append("workspace_overview" if not context.tender_id else "structured_pumps")
    elif context.scope_mode == "workspace_tenders" or scope_mode == "workspace_tenders" or any(
        k in combined for k in ("workspace", "how many tender", "which tenders", "all tenders", "list tenders")
    ):
        primary_intent = "workspace_overview"
        user_objective = "workspace_overview"
        required_sources.append("workspace_overview")
    elif wants_tell_everything or is_simply:
        # Page-context-aware fallback instead of generic reply
        pt = context.page_context.page_type
        if pt in {"engineering", "pump_detail"} and coref.get("target_pump_id"):
            primary_intent = "entity_profile"
            user_objective = "tell_everything"
            required_sources.extend(["structured_pumps", "engineering_findings", "document_fragments"])
        elif pt == "compliance":
            primary_intent = "commercial_compliance"
            user_objective = "important_conditions" if is_important_only else "commercial_compliance"
            required_sources.extend(["commercial_requirements", "revision_history"])
        elif pt == "zero_loss":
            primary_intent = "zero_loss_gaps"
            user_objective = "missing_gap_audit"
            required_sources.extend(["zero_loss_ledger", "document_fragments"])
        elif pt == "revisions":
            primary_intent = "revisions_diff"
            user_objective = "change_explanation"
            required_sources.append("revision_history")
        else:
            primary_intent = "tender_overview"
            user_objective = "simplification" if is_simply else "overview"
            required_sources.extend(["structured_pumps", "commercial_requirements", "engineering_findings", "zero_loss_ledger"])
    else:
        primary_intent = "general_search"
        user_objective = "general_query"
        required_sources.extend(["document_fragments", "structured_pumps", "commercial_requirements"])

    # Attach secondary intents for compound questions ("which pump needs most power, why, and where mentioned")
    if wants_why_value and primary_intent != "value_explanation":
        secondary_intents.append("why_explanation")
    if wants_why_changed and primary_intent != "revisions_diff":
        secondary_intents.append("revision_history")
        if "revision_history" not in required_sources:
            required_sources.append("revision_history")
    if wants_provenance and primary_intent != "provenance_trace":
        secondary_intents.append("provenance_citations")
        if "document_fragments" not in required_sources:
            required_sources.append("document_fragments")
    if is_simply and "simplification" not in secondary_intents:
        secondary_intents.append("simplification")
    if wants_missing and primary_intent != "zero_loss_gaps":
        secondary_intents.append("missing_gaps")
        if "zero_loss_ledger" not in required_sources:
            required_sources.append("zero_loss_ledger")
    if (
        any(k in combined for k in ("motor", "sufficient", "undersized", "shaft power", "hydraulic power", "npsh"))
        and any(k in combined for k in ("sufficient", "check", "validate", "enough", "adequate", "verify", "calculate"))
        and primary_intent not in {"engineering_check", "counterfactual"}
    ):
        secondary_intents.append("engineering_validation")
        if "engineering_findings" not in required_sources:
            required_sources.append("engineering_findings")

    # Expected output formatting
    expected_format: Any = "direct"
    if is_complete_list or wants_docs or "list" in combined:
        expected_format = "complete_list"
    elif primary_intent == "pump_compare":
        expected_format = "comparison"
    elif any(k in combined for k in ("table", "schedule", "breakdown", "side by side", "matrix")):
        expected_format = "table"
    elif is_simply:
        expected_format = "summary"
    elif secondary_intents or primary_intent in {"extremum_ranking", "value_explanation", "change_explanation", "counterfactual"}:
        expected_format = "explanation"

    # Complexity classification for model routing & sufficiency depth
    complexity: Any = "simple"
    if (
        len(secondary_intents) >= 1
        or primary_intent in {"extremum_ranking", "counterfactual", "pump_compare", "zero_loss_gaps", "revisions_diff"}
        or requires_calc
        or len(referenced_entities) >= 2
    ):
        complexity = "complex"
    elif primary_intent in {"commercial_compliance", "engineering_check", "mandatory_documents", "important_conditions", "entity_profile"}:
        complexity = "moderate"

    ambiguities = list(coref.get("ambiguities") or [])
    needs_clarification = bool(ambiguities)
    clarification_question: str | None = None
    if needs_clarification:
        clarification_question = ambiguities[0]

    context_used = {
        "page_type": context.page_context.page_type,
        "route": context.page_context.route,
        "tender_id": context.tender_id,
        "scope_mode": scope_mode or context.scope_mode,
        "effective_revision": context.current_revision_num,
        "selected_pump_id": coref.get("target_pump_id"),
        "selected_requirement_id": coref.get("target_requirement_id"),
        "selected_document_id": coref.get("target_document_id"),
        "selected_finding_id": coref.get("target_finding_id"),
    }

    return StructuredQuestionIntent(
        raw_question=raw,
        normalized_question=norm,
        primary_intent=primary_intent,
        secondary_intents=secondary_intents,
        user_objective=user_objective,
        referenced_entities=referenced_entities,
        requested_parameters=requested_params,
        expected_answer_format=expected_format,
        required_data_sources=list(dict.fromkeys(required_sources)),
        current_context_used=context_used,
        resolved_references=dict(coref.get("resolved_references") or {}),
        comparison_condition=comparison_condition,
        filters=filters,
        revision_scope=revision_scope,  # type: ignore[arg-type]
        requires_calculation=requires_calc,
        requires_complete_list=is_complete_list or primary_intent in {"pump_quantity", "mandatory_documents"},
        complexity=complexity,
        ambiguities=ambiguities,
        needs_clarification=needs_clarification,
        clarification_question=clarification_question,
    )
