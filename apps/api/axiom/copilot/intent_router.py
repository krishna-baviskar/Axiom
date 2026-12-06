"""Deterministic & compound-aware intent classification for AXIOM Copilot."""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass(slots=True)
class IntentClassification:
    primary_intent: str
    secondary_intents: list[str] = field(default_factory=list)
    is_compound: bool = False
    is_ambiguous_reference: bool = False
    operation_summary: str = "Analyzing active workspace context"


_INTENT_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    ("exact_factual", re.compile(r"(?i)\b(how\s+many|total\s+(?:pumps?|quantity|units?)|pump\s+count|list\s+(?:all\s+)?pumps?|number\s+of\s+pumps?)\b"), "Checking resolved pump quantities and lifecycle classes"),
    ("amendment_investigation", re.compile(r"(?i)\b(amendment|corrigendum|revised?|revision|previous\s+value|why\s+did\s+.{0,30}\s+change|what\s+changed|superseded|time\s*machine)\b"), "Comparing original versus effective tender revisions"),
    ("engineering_calculation", re.compile(r"(?i)\b(hydraulic\s+power|shaft\s+power|motor\b.{0,24}\b(?:power|sufficien\w*|adequate\w*|undersized|size\w*|rating)|npsh|feasib|z3|conflict\s*core|counterfactual|what\s+if|contradiction|why\s+is\s+this\s+value\s+wrong)\b"), "Running deterministic engineering calculations and checking proofs"),
    ("technical_comparison", re.compile(r"(?i)\b(compare|versus|vs\.?|difference\s+between|higher\s+(?:flow|head|power)|which\s+pump\s+requires\s+more)\b"), "Comparing pump specifications and operating duties"),
    ("eligibility_evaluation", re.compile(r"(?i)\b(eligib|disqualif|turnover|experience|manufacturer\s+profile|bid\s+bond|emd|kleene)\b"), "Evaluating bidder eligibility rules and commercial gates"),
    ("commercial_condition", re.compile(r"(?i)\b(mandatory|commercial|bidding\s+condition|deadline|submission|checklist|required\s+document|warranty|penalty|liquidated\s+damages)\b"), "Checking commercial conditions, deadlines, and exceptions"),
    ("missing_information_investigation", re.compile(r"(?i)\b(zero[-\s]?loss|miss(?:ed|ing)|unresolved|residual|disappear|reconstruct|incomplete|unaccounted|unsupported|excluded\s+fragment|orphan|investigat)\b"), "Investigating Zero-Loss ledger and residual obligations"),
    ("source_evidence_request", re.compile(r"(?i)\b(where\s+did|source\s+evidence|citation|which\s+(?:page|document|sheet|cell)|show\s+(?:me\s+)?(?:the\s+)?evidence|came\s+from|clause)\b"), "Retrieving verified source evidence and coordinates"),
    ("performance_analysis", re.compile(r"(?i)\b(hypercore|slowest|stage|latency|bottleneck|cache\s+hit|reused\s+from\s+cache|ai\s+requests?|token|fallback|provider\s+usage|benchmark)\b"), "Inspecting HyperCore runtime, cache, and gateway telemetry"),
    ("dashboard_explanation", re.compile(r"(?i)\b(dashboard|metric|kpi|how\s+was\s+.{0,25}\s+calculated|explain\s+(?:this|the)\s+(?:chart|table|metric)|coverage\s*%)\b"), "Inspecting semantic dashboard metrics and calculation formulas"),
    ("export_request", re.compile(r"(?i)\b(export|download\s+(?:report|json|excel|xlsx|pdf|clarification)|comparison\s+report)\b"), "Preparing structured tender export summary"),
    ("navigation_request", re.compile(r"(?i)\b(open\s+(?:pump|evidence|compliance|engineering|revision|graph)|go\s+to|navigate\s+to|apply\s+filter)\b"), "Resolving safe workspace navigation action"),
]


def classify_question_intent(question: str, *, page_type: str = "dashboard") -> IntentClassification:
    """Classify single or compound queries deterministically before optional semantic planning."""
    q = (question or "").strip()
    matched: list[tuple[str, str]] = []
    for intent_name, pat, summary in _INTENT_PATTERNS:
        if pat.search(q):
            matched.append((intent_name, summary))

    if not matched:
        if page_type == "engineering":
            matched.append(("engineering_calculation", "Inspecting engineering findings for the current view"))
        elif page_type == "compliance":
            matched.append(("commercial_condition", "Inspecting compliance conditions for the current view"))
        elif page_type == "zero_loss":
            matched.append(("missing_information_investigation", "Inspecting Zero-Loss residuals and coverage"))
        elif page_type == "revisions":
            matched.append(("amendment_investigation", "Inspecting revision history and deltas"))
        elif page_type == "performance":
            matched.append(("performance_analysis", "Inspecting HyperCore execution metrics"))
        elif page_type == "benchmarks":
            matched.append(("performance_analysis", "Inspecting synthetic benchmark runs"))
        elif page_type in {"dashboard", "tender_overview"}:
            matched.append(("dashboard_explanation", "Inspecting live workspace overview metrics"))
        else:
            matched.append(("document_question", "Searching tender data and indexed clauses"))

    primary, summary = matched[0]
    secondary = [name for name, _ in matched[1:]]
    ambig = bool(re.search(r"(?i)\b(this\s+value|it\s+wrong|that\s+wrong|this\s+number)\b", q))
    return IntentClassification(
        primary_intent=primary,
        secondary_intents=secondary,
        is_compound=len(matched) > 1,
        is_ambiguous_reference=ambig,
        operation_summary=summary,
    )
