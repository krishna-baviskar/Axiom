"""Tender deadline, validity, delivery, and timeline conflict tracker."""

from __future__ import annotations

import hashlib
import re
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from axiom.compliance.models import CommercialCategory, CommercialConditionModel
from axiom.requirements.models import RequirementCategory, TechnicalRequirementIR
from axiom.requirements.statuses import EffectiveState

_ISO_DATE_RE = re.compile(r"\b(20\d{2})[-/](0?[1-9]|1[0-2])[-/](0?[1-9]|[12]\d|3[01])\b")
_DMY_NUM_RE = re.compile(r"\b(0?[1-9]|[12]\d|3[01])[./-](0?[1-9]|1[0-2])[./-](20\d{2})\b")
_DMY_MON_RE = re.compile(
    r"\b(0?[1-9]|[12]\d|3[01])\s+"
    r"(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
    r"[\s,]+(20\d{2})\b",
    re.IGNORECASE,
)
_DAYS_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*(?:calendar\s+|working\s+)?days?\b", re.IGNORECASE)
_WEEKS_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*weeks?\b", re.IGNORECASE)
_MONTHS_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*months?\b", re.IGNORECASE)
_YEARS_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*years?\b", re.IGNORECASE)

_SCHEDULE_LABELS = (
    (r"\b(?:document|tender)\s+(?:download|availability)", "document_download", "Tender document download"),
    (r"\bpre[- ]?bid\s+meeting", "prebid_meeting", "Pre-bid meeting"),
    (r"\b(?:pre[- ]?bid\s+(?:queries|clarifications?)|clarification\s+deadline)", "prebid_clarification_cutoff", "Pre-bid query cutoff"),
    (r"\b(?:physical|hard[- ]copy)\b.{0,45}\bsubmission\b", "physical_submission", "Physical submission"),
    (r"\b(?:opening\s+of\s+technical\s+bid|technical\s+bid\s+opening)", "technical_bid_opening", "Technical bid opening"),
    (r"\b(?:opening\s+of\s+(?:price|commercial|financial)\s+bid|(?:price|commercial|financial)\s+bid\s+opening)", "price_bid_opening", "Price bid opening"),
    (r"\b(?:last\s+date(?:\s+and\s+time)?\s+(?:for|of)\s+(?:online\s+)?bid\s+submission|bid\s+submission\s+deadline|tender\s+closing)", "bid_submission_closing", "Bid submission deadline"),
)


def match_schedule_label(text: str) -> tuple[str, str] | None:
    for pattern, kind, title in _SCHEDULE_LABELS:
        if re.search(pattern, text, re.I):
            return kind, title
    return None


_MONTH_MAP = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}


class DeadlineItem(BaseModel):
    deadline_id: str
    kind: Literal[
        "bid_submission_closing",
        "document_download",
        "prebid_meeting",
        "physical_submission",
        "technical_bid_opening",
        "price_bid_opening",
        "prebid_clarification_cutoff",
        "bid_validity",
        "emd_validity",
        "pbg_submission_window",
        "delivery_schedule",
        "warranty_period",
        "other_schedule",
    ]
    title: str
    raw_value: str
    parsed_date: str | None = None  # YYYY-MM-DD
    duration_days: int | None = None
    source_condition_id: str | None = None
    source_document_id: str | None = None
    clause_ref: str | None = None
    is_critical: bool = False


class DeadlineConflict(BaseModel):
    conflict_id: str
    severity: Literal["critical", "high", "medium"]
    title: str
    description: str
    involved_deadline_ids: list[str] = Field(default_factory=list)
    involved_document_ids: list[str] = Field(default_factory=list)


class DeadlineTrackerResult(BaseModel):
    items: list[DeadlineItem] = Field(default_factory=list)
    conflicts: list[DeadlineConflict] = Field(default_factory=list)


def parse_schedule_date(text: str) -> date | None:
    m = _ISO_DATE_RE.search(text)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    m = _DMY_NUM_RE.search(text)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            return None
    m = _DMY_MON_RE.search(text)
    if m:
        mon = _MONTH_MAP.get(m.group(2).lower())
        if mon:
            try:
                return date(int(m.group(3)), mon, int(m.group(1)))
            except ValueError:
                return None
    return None


def _extract_duration_days(text: str) -> int | None:
    if (m := _DAYS_RE.search(text)):
        return int(round(float(m.group(1))))
    if (m := _WEEKS_RE.search(text)):
        return int(round(float(m.group(1)) * 7))
    if (m := _MONTHS_RE.search(text)):
        return int(round(float(m.group(1)) * 30))
    if (m := _YEARS_RE.search(text)):
        return int(round(float(m.group(1)) * 365))
    return None


def _classify_deadline_kind(cond: CommercialConditionModel) -> tuple[DeadlineItem.__annotations__["kind"], str, bool]:  # type: ignore[valid-type]
    low = f"{cond.category.value} {cond.original_obligation}".lower()
    if schedule := match_schedule_label(cond.original_obligation):
        return (*schedule, True)
    if "pre-bid" in low or "prebid" in low or "clarification" in low:
        return ("prebid_clarification_cutoff", "Pre-Bid Query Cutoff", True)
    if "closing date" in low or "due date" in low or "submission deadline" in low or "bid submission" in low or "tender closing" in low:
        return ("bid_submission_closing", "Bid Submission Deadline", True)
    if "emd" in low and ("valid" in low or "validity" in low) and "forfeit" not in low:
        return ("emd_validity", "EMD / Bid Security Validity", True)
    if "bid validity" in low or ("valid" in low and "offer" in low) or (
        cond.category == CommercialCategory.VALIDITY_PERIOD and "forfeit" not in low and "within" not in low
    ):
        return ("bid_validity", "Bid Offer Validity", False)
    if cond.category == CommercialCategory.PERFORMANCE_SECURITY or "pbg" in low or "performance bank guarantee" in low:
        return ("pbg_submission_window", "Performance Guarantee Window", False)
    if cond.category == CommercialCategory.DELIVERY_SCHEDULE or any(
        k in low for k in ("delivery", "dispatch", "lead time", "completion period")
    ):
        return ("delivery_schedule", "Delivery / Completion Schedule", False)
    if cond.category == CommercialCategory.WARRANTY_DEFECT_LIABILITY or "warranty" in low or "defect liability" in low:
        return ("warranty_period", "Warranty / Defect Liability Period", False)
    return ("other_schedule", "Commercial Schedule Requirement", False)


def track_tender_deadlines(
    *,
    conditions: list[CommercialConditionModel],
    technical_requirements: list[TechnicalRequirementIR] | None = None,
) -> DeadlineTrackerResult:
    """Extract schedule commitments/deadlines and detect conflicting dates or timelines."""
    items: list[DeadlineItem] = []
    seen_keys: set[tuple[str, str, str | None]] = set()

    for cond in conditions:
        if cond.effective_state != EffectiveState.EFFECTIVE:
            continue
        raw_text = cond.original_obligation
        source_date = parse_schedule_date(raw_text)
        amended_date = parse_schedule_date(cond.deadline or "") if cond.effective_version > 1 else None
        parsed_dt = amended_date or source_date or parse_schedule_date(cond.deadline or "")
        if amended_date and cond.deadline not in raw_text:
            raw_text = f"Original: {raw_text} | Effective: {cond.deadline}"
        duration_days = _extract_duration_days(raw_text)

        is_schedule_cat = cond.category in {
            CommercialCategory.VALIDITY_PERIOD,
            CommercialCategory.DELIVERY_SCHEDULE,
            CommercialCategory.WARRANTY_DEFECT_LIABILITY,
            CommercialCategory.BID_BOND_EMD,
            CommercialCategory.PERFORMANCE_SECURITY,
        }
        if not is_schedule_cat and parsed_dt is None and duration_days is None and not cond.deadline and not match_schedule_label(raw_text):
            continue
        if parsed_dt is None and duration_days is None and not cond.deadline and not match_schedule_label(raw_text):
            continue

        kind, title, is_crit = _classify_deadline_kind(cond)
        doc_id = cond.evidence[0].document_id if cond.evidence else None
        clause_ref = (
            cond.evidence[0].coordinate.clause_ref or cond.evidence[0].coordinate.sheet_name
            if cond.evidence
            else None
        )
        dedup_key = (kind, " ".join(raw_text.split()).casefold(), doc_id)
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)

        digest = hashlib.sha256(f"{cond.condition_id}|{kind}|{dedup_key}".encode()).hexdigest()[:12]
        items.append(
            DeadlineItem(
                deadline_id=f"dl_{digest}",
                kind=kind,  # type: ignore[arg-type]
                title=title,
                raw_value=raw_text,
                parsed_date=parsed_dt.isoformat() if parsed_dt else None,
                duration_days=duration_days,
                source_condition_id=cond.condition_id,
                source_document_id=doc_id,
                clause_ref=clause_ref,
                is_critical=is_crit,
            )
        )

    for req in technical_requirements or []:
        if req.effective_state != EffectiveState.EFFECTIVE:
            continue
        if req.category not in {RequirementCategory.COMMERCIAL, RequirementCategory.SERVICE}:
            continue
        low = f"{req.canonical_parameter_name} {req.original_wording}".lower()
        if not any(tok in low for tok in ("delivery", "deadline", "closing", "validity", "warranty")):
            continue
        parsed_dt = parse_schedule_date(req.original_wording)
        duration_days = _extract_duration_days(req.original_wording)
        if parsed_dt is None and duration_days is None:
            continue
        kind: str = "other_schedule"
        title = "Service / Schedule Commitment"
        if "delivery" in low:
            kind = "delivery_schedule"
            title = "Delivery Schedule"
        elif "warranty" in low:
            kind = "warranty_period"
            title = "Warranty Period"
        elif "closing" in low or "deadline" in low:
            kind = "bid_submission_closing"
            title = "Bid Submission Deadline"
        doc_id = req.evidence_references[0].document_id if req.evidence_references else None
        clause_ref = req.evidence_references[0].coordinate.clause_ref if req.evidence_references else None
        dedup_key = (kind, parsed_dt.isoformat() if parsed_dt else str(duration_days), doc_id)
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)
        digest = hashlib.sha256(f"{req.requirement_id}|{kind}|{dedup_key}".encode()).hexdigest()[:12]
        items.append(
            DeadlineItem(
                deadline_id=f"dl_{digest}",
                kind=kind,  # type: ignore[arg-type]
                title=title,
                raw_value=req.original_value or req.original_wording[:160],
                parsed_date=parsed_dt.isoformat() if parsed_dt else None,
                duration_days=duration_days,
                source_condition_id=req.requirement_id,
                source_document_id=doc_id,
                clause_ref=clause_ref,
                is_critical=(kind == "bid_submission_closing"),
            )
        )

    conflicts: list[DeadlineConflict] = []
    closing_items = [it for it in items if it.kind == "bid_submission_closing" and it.parsed_date]
    distinct_closing = {it.parsed_date for it in closing_items}
    if len(distinct_closing) > 1:
        conflicts.append(
            DeadlineConflict(
                conflict_id="dlc_closing_date_mismatch",
                severity="critical",
                title="Conflicting Bid Submission Closing Dates",
                description=(
                    f"Effective tender documents state multiple closing dates: {', '.join(sorted(d for d in distinct_closing if d))}."
                ),
                involved_deadline_ids=[it.deadline_id for it in closing_items],
                involved_document_ids=list(
                    dict.fromkeys(it.source_document_id for it in closing_items if it.source_document_id)
                ),
            )
        )

    prebid_items = [it for it in items if it.kind == "prebid_clarification_cutoff" and it.parsed_date]
    if prebid_items and closing_items:
        latest_closing = max(datetime.fromisoformat(it.parsed_date).date() for it in closing_items if it.parsed_date)
        for pb in prebid_items:
            if pb.parsed_date and datetime.fromisoformat(pb.parsed_date).date() > latest_closing:
                conflicts.append(
                    DeadlineConflict(
                        conflict_id=f"dlc_prebid_after_closing_{pb.deadline_id}",
                        severity="high",
                        title="Pre-Bid Cutoff After Bid Closing Date",
                        description=(
                            f"Pre-bid query cutoff ({pb.parsed_date}) falls after bid closing date ({latest_closing.isoformat()})."
                        ),
                        involved_deadline_ids=[pb.deadline_id, *(it.deadline_id for it in closing_items)],
                        involved_document_ids=list(
                            dict.fromkeys(
                                d
                                for d in [pb.source_document_id, *(it.source_document_id for it in closing_items)]
                                if d
                            )
                        ),
                    )
                )

    delivery_items = [it for it in items if it.kind == "delivery_schedule" and it.duration_days is not None]
    if len({it.duration_days for it in delivery_items}) > 1:
        vals = sorted({it.duration_days for it in delivery_items if it.duration_days is not None})
        conflicts.append(
            DeadlineConflict(
                conflict_id="dlc_delivery_schedule_mismatch",
                severity="high",
                title="Conflicting Delivery Lead-Time Requirements",
                description=f"Effective clauses state different delivery schedules ({', '.join(f'{v} days' for v in vals)}).",
                involved_deadline_ids=[it.deadline_id for it in delivery_items],
                involved_document_ids=list(
                    dict.fromkeys(it.source_document_id for it in delivery_items if it.source_document_id)
                ),
            )
        )

    bid_val_items = [it for it in items if it.kind == "bid_validity" and it.duration_days is not None]
    emd_val_items = [it for it in items if it.kind == "emd_validity" and it.duration_days is not None]
    if bid_val_items and emd_val_items:
        max_bid_val = max(it.duration_days for it in bid_val_items if it.duration_days is not None)
        min_emd_val = min(it.duration_days for it in emd_val_items if it.duration_days is not None)
        if min_emd_val < max_bid_val:
            conflicts.append(
                DeadlineConflict(
                    conflict_id="dlc_emd_shorter_than_bid_validity",
                    severity="medium",
                    title="EMD Validity Shorter Than Bid Validity",
                    description=(
                        f"Stated EMD validity ({min_emd_val} days) is shorter than required bid validity ({max_bid_val} days)."
                    ),
                    involved_deadline_ids=[*(it.deadline_id for it in emd_val_items), *(it.deadline_id for it in bid_val_items)],
                    involved_document_ids=list(
                        dict.fromkeys(
                            it.source_document_id
                            for it in (*emd_val_items, *bid_val_items)
                            if it.source_document_id
                        )
                    ),
                )
            )

    return DeadlineTrackerResult(items=items, conflicts=conflicts)
