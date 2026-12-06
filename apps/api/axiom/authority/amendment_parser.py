"""Surgical amendment parser extracting clause targets, change types, old/new values, and scope."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from enum import StrEnum

from axiom.compliance.deadline_tracker import match_schedule_label
from axiom.documents.document_index import DocumentIndex
from axiom.documents.fragments import FragmentDisposition
from axiom.documents.models import DocumentRole


class AmendmentChangeType(StrEnum):
    ADDITION = "addition"
    REPLACEMENT = "replacement"
    DELETION = "deletion"
    CLARIFICATION = "clarification"
    CONDITIONAL_MODIFICATION = "conditional_modification"
    DEADLINE_EXTENSION = "deadline_extension"
    QUANTITY_CHANGE = "quantity_change"


@dataclass(slots=True)
class AmendmentInstruction:
    amendment_id: str
    source_document_id: str
    source_fragment_id: str
    amendment_sequence: int
    effective_date_str: str | None
    change_type: AmendmentChangeType
    affected_clause_ref: str | None
    target_equipment_tags: list[str] = field(default_factory=list)
    target_parameter_hint: str | None = None
    old_value_text: str | None = None
    new_value_text: str | None = None
    condition_text: str | None = None
    original_wording: str = ""
    is_global_scope: bool = False


_CLAUSE_REF_RE = re.compile(r"\b(?:Clause|Section|Article|Item)\s+(\d+(?:\.\d+){0,4})\b", re.I)
_SEQ_RE = re.compile(r"\b(?:corrigendum|amendment|addendum)\s*(?:no\.?|#)?\s*(\d+)\b", re.I)
_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2}|\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4})\b")
_REPLACE_READ_AS_RE = re.compile(
    r"(?:for|instead\s+of|existing)\s+['\"]?(?P<old>[^'\"\n.;]{2,80}?)['\"]?\s*,?\s*(?:please\s+)?read\s+(?:as\s+)?['\"]?(?P<new>[^'\"\n.;]{2,100})['\"]?",
    re.I,
)
_FROM_TO_RE = re.compile(
    r"\b(?:revised|amended|changed|extended|increased|reduced)\s+from\s+['\"]?(?P<old>[^'\"\n.;]{2,60}?)['\"]?\s+to\s+['\"]?(?P<new>[^'\"\n.;]{2,80})['\"]?",
    re.I,
)
_DELETE_RE = re.compile(r"\b(deleted|stand(?:s)?\s+deleted|omitted|cancelled|withdrawn|removed)\b", re.I)
_ADD_RE = re.compile(r"\b(newly\s+added|following\s+(?:clause|requirement)\s+is\s+added|shall\s+also\s+include)\b", re.I)
_CLARIFY_RE = re.compile(r"\b(clarif(?:ied|ication)|it\s+is\s+confirmed\s+that|query\s*:|reply\s*:)\b", re.I)
_CONDITIONAL_RE = re.compile(r"\b(applicable\s+only\s+if|only\s+where|subject\s+to\s+the\s+condition|provided\s+that)\s+([^.;\n]{5,120})", re.I)
def _dated_value(text: str, dates: list[str]) -> str:
    if not dates:
        return text
    date = dates[0]
    match = re.search(
        re.escape(date) + r"(?:[,\s]+(?:at\s+)?\d{1,2}:\d{2}(?:\s*(?:hrs?|[ap]m))?)?",
        text,
        re.I,
    )
    return match.group() if match else date


_DEADLINE_RE = re.compile(r"\b(bid\s+submission\s+deadline|closing\s+date|due\s+date|last\s+date)\b", re.I)
_QTY_WORD_RE = re.compile(r"\b(quantity|qty|nos\.?|duty|standby)\b", re.I)

_PARAM_HINTS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(rated\s+flow|flow\s+rate|capacity|volumetric\s+capacity)\b", re.I), "rated_flow"),
    (re.compile(r"\b(total\s+dynamic\s+head|tdh|total\s+differential\s+lift|differential\s+lift|differential\s+head|head)\b", re.I), "differential_head"),
    (re.compile(r"\b(npsha|npsh\s+available)\b", re.I), "npsha"),
    (re.compile(r"\b(casing\s+material|moc)\b", re.I), "casing_material"),
    (re.compile(r"\b(motor\s+(?:power|output|rating)|driver\s+(?:shaft\s+)?(?:rating|power))\b", re.I), "motor_power"),
    (re.compile(r"\b(bid\s+submission|closing\s+date|due\s+date|deadline)\b", re.I), "validity_period"),
    (re.compile(r"\b(emd|bid\s+security|earnest\s+money)\b", re.I), "bid_bond_emd"),
]


def _guess_param_hint(text: str) -> str | None:
    for pat, key in _PARAM_HINTS:
        if pat.search(text):
            return key
    return None


def parse_amendment_instructions(doc_index: DocumentIndex) -> list[AmendmentInstruction]:
    """Parse surgical amendment instructions from corrigenda, addenda, and clarification responses."""
    from axiom.intelligence.candidate_discovery import discover_candidates

    instructions: list[AmendmentInstruction] = []

    for doc in doc_index.list_documents():
        is_amend_doc = doc.document_role in {
            DocumentRole.CORRIGENDUM,
            DocumentRole.ADDENDUM,
            DocumentRole.CLARIFICATION_RESPONSE,
        }
        frags = doc_index.fragments_for_document(doc.document_id)
        doc_header_text = " ".join(f.original_text for f in frags[:2])
        seq_m = _SEQ_RE.search(f"{doc.original_filename} {doc_header_text}")
        seq = int(seq_m.group(1)) if seq_m else (1 if is_amend_doc else 0)
        date_m = _DATE_RE.search(doc_header_text)
        doc_date = date_m.group(1) if date_m else doc.revision_metadata.issue_date_str

        for frag in frags:
            if frag.disposition_status in {FragmentDisposition.DUPLICATE, FragmentDisposition.SUPERSEDED}:
                continue
            txt = re.sub(r"\s+", " ", frag.original_text).strip()
            if not txt:
                continue

                # Expand a compact equipment tag range referenced by an amendment.
            def _expand_tags(source_txt: str) -> list[str]:
                found = list(discover_candidates(source_txt).equipment_tags)
                for rm in re.finditer(r"\b([A-Z]{1,4}-)(\d{2,4})\s*(?:to|thru|-|–)\s*(?:[A-Z]{1,4}-)?(\d{2,4})\b", source_txt):
                    prefix, lo_s, hi_s = rm.group(1), rm.group(2), rm.group(3)
                    lo_i, hi_i = int(lo_s), int(hi_s)
                    if lo_i <= hi_i <= lo_i + 15:
                        for num in range(lo_i, hi_i + 1):
                            t = f"{prefix}{num:0{len(lo_s)}d}" if len(lo_s) == len(hi_s) else f"{prefix}{num}"
                            if t not in found:
                                found.append(t)
                return found

            # Handle structured tabular corrigendum rows: "Reference: ... | Original provision: ... | Revised provision: ... | Remarks: ..."
            if "|" in frag.original_text:
                row_cols: dict[str, str] = {}
                for part in frag.original_text.split("|"):
                    if ":" not in part:
                        continue
                    ck, cv = part.split(":", 1)
                    row_cols[ck.strip().lower().rstrip(".")] = cv.strip()
                orig_col = next(
                    (
                        row_cols[k]
                        for k in ("original provision", "original", "existing provision", "as per tender", "for")
                        if k in row_cols
                    ),
                    None,
                )
                rev_col = next(
                    (
                        row_cols[k]
                        for k in ("revised provision", "revised", "amended provision", "to be read as", "read as")
                        if k in row_cols
                    ),
                    None,
                )
                if orig_col is not None and rev_col is not None:
                    ref_col = row_cols.get("reference") or row_cols.get("clause") or row_cols.get("item") or ""
                    remarks_col = row_cols.get("remarks") or ""
                    ref_c = _CLAUSE_REF_RE.search(f"{ref_col} {txt}")
                    affected_c = ref_c.group(1) if ref_c else None
                    row_tags = _expand_tags(f"{ref_col} {orig_col} {rev_col}")

                    if orig_col.strip() in {"-", "—", "–", ""} and rev_col.strip() not in {"-", "—", "–", ""}:
                        instructions.append(
                            AmendmentInstruction(
                                amendment_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"amend:{frag.fragment_id}:clar")),
                                source_document_id=doc.document_id,
                                source_fragment_id=frag.fragment_id,
                                amendment_sequence=seq,
                                effective_date_str=doc_date,
                                change_type=AmendmentChangeType.CLARIFICATION,
                                affected_clause_ref=affected_c,
                                target_equipment_tags=row_tags,
                                target_parameter_hint=_guess_param_hint(f"{ref_col} {rev_col}"),
                                old_value_text=None,
                                new_value_text=rev_col.strip(),
                                condition_text=None,
                                original_wording=txt,
                                is_global_scope=(len(row_tags) == 0),
                            )
                        )
                    else:
                        orig_subs = [s.strip() for s in re.split(r"\s*;\s*", orig_col) if s.strip()]
                        rev_subs = [s.strip() for s in re.split(r"\s*;\s*", rev_col) if s.strip()]
                        if len(orig_subs) != len(rev_subs):
                            orig_subs = [orig_col.strip()]
                            rev_subs = [rev_col.strip()]
                        for sub_i, (o_sub, r_sub) in enumerate(zip(orig_subs, rev_subs)):
                            sub_ctx = f"{ref_col} {o_sub} {r_sub}"
                            sub_cands = discover_candidates(sub_ctx)
                            is_dl = bool(match_schedule_label(sub_ctx) or _DEADLINE_RE.search(sub_ctx) or (len(sub_cands.dates) >= 2 and "critical dates" in ref_col.lower()))
                            if re.search(r"\b(?:operating\s+)?head\s+range\b", sub_ctx, re.I):
                                sub_hint = "operating_head_range"
                            else:
                                sub_hint = _guess_param_hint(sub_ctx)
                            c_type = (
                                AmendmentChangeType.DEADLINE_EXTENSION
                                if is_dl
                                else (AmendmentChangeType.QUANTITY_CHANGE if _QTY_WORD_RE.search(sub_ctx) else AmendmentChangeType.REPLACEMENT)
                            )
                            new_val_clean = (
                                _dated_value(r_sub, discover_candidates(r_sub).dates)
                                if is_dl
                                else (r_sub.split(":", 1)[1].strip() if ":" in r_sub else r_sub)
                            )
                            old_val_clean = (
                                _dated_value(o_sub, discover_candidates(o_sub).dates)
                                if is_dl
                                else (o_sub.split(":", 1)[1].strip() if ":" in o_sub else o_sub)
                            )
                            instructions.append(
                                AmendmentInstruction(
                                    amendment_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"amend:{frag.fragment_id}:{sub_i}")),
                                    source_document_id=doc.document_id,
                                    source_fragment_id=frag.fragment_id,
                                    amendment_sequence=seq,
                                    effective_date_str=doc_date,
                                    change_type=c_type,
                                    affected_clause_ref=affected_c,
                                    target_equipment_tags=row_tags,
                                    target_parameter_hint=sub_hint,
                                    old_value_text=old_val_clean,
                                    new_value_text=new_val_clean,
                                    condition_text=None,
                                    original_wording=f"{ref_col}: {o_sub} -> {r_sub}",
                                    is_global_scope=(len(row_tags) == 0),
                                )
                            )
                    # Also capture explicit prose amendments embedded inside the Remarks column (e.g. "FSL revised from ... to ...")
                    if remarks_col and (_FROM_TO_RE.search(remarks_col) or _REPLACE_READ_AS_RE.search(remarks_col)):
                        r_ft = _FROM_TO_RE.search(remarks_col) or _REPLACE_READ_AS_RE.search(remarks_col)
                        if r_ft:
                            instructions.append(
                                AmendmentInstruction(
                                    amendment_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"amend:{frag.fragment_id}:rem")),
                                    source_document_id=doc.document_id,
                                    source_fragment_id=frag.fragment_id,
                                    amendment_sequence=seq,
                                    effective_date_str=doc_date,
                                    change_type=AmendmentChangeType.REPLACEMENT,
                                    affected_clause_ref=affected_c,
                                    target_equipment_tags=row_tags,
                                    target_parameter_hint=_guess_param_hint(remarks_col),
                                    old_value_text=r_ft.group("old").strip(),
                                    new_value_text=r_ft.group("new").strip(),
                                    condition_text=None,
                                    original_wording=remarks_col,
                                    is_global_scope=(len(row_tags) == 0),
                                )
                            )
                    continue

            has_explicit_amend_verb = bool(
                _REPLACE_READ_AS_RE.search(txt)
                or _FROM_TO_RE.search(txt)
                or _DELETE_RE.search(txt)
                or _ADD_RE.search(txt)
                or _CONDITIONAL_RE.search(txt)
                or (is_amend_doc and (_DEADLINE_RE.search(txt) or _CLARIFY_RE.search(txt) or _CLAUSE_REF_RE.search(txt)))
            )
            if not has_explicit_amend_verb:
                continue

            clause_m = _CLAUSE_REF_RE.search(txt)
            affected_clause = clause_m.group(1) if clause_m else None
            cands = discover_candidates(txt)
            tags = list(cands.equipment_tags)
            param_hint = _guess_param_hint(txt)
            cond_m = _CONDITIONAL_RE.search(txt)
            cond_text = cond_m.group(0).strip() if cond_m else None

            old_val: str | None = None
            new_val: str | None = None
            change_type = AmendmentChangeType.CLARIFICATION

            rep_m = _REPLACE_READ_AS_RE.search(txt)
            ft_m = _FROM_TO_RE.search(txt)

            if _DELETE_RE.search(txt):
                change_type = AmendmentChangeType.DELETION
            elif rep_m:
                old_val = rep_m.group("old").strip()
                new_val = rep_m.group("new").strip()
                change_type = (
                    AmendmentChangeType.DEADLINE_EXTENSION
                    if _DEADLINE_RE.search(txt)
                    else (AmendmentChangeType.QUANTITY_CHANGE if _QTY_WORD_RE.search(txt) else AmendmentChangeType.REPLACEMENT)
                )
            elif ft_m:
                old_val = ft_m.group("old").strip()
                new_val = ft_m.group("new").strip()
                change_type = (
                    AmendmentChangeType.DEADLINE_EXTENSION
                    if _DEADLINE_RE.search(txt)
                    else (AmendmentChangeType.QUANTITY_CHANGE if _QTY_WORD_RE.search(txt) else AmendmentChangeType.REPLACEMENT)
                )
            elif cond_m:
                change_type = AmendmentChangeType.CONDITIONAL_MODIFICATION
                new_val = txt
            elif _ADD_RE.search(txt):
                change_type = AmendmentChangeType.ADDITION
                new_val = txt
            elif _DEADLINE_RE.search(txt) and cands.dates:
                change_type = AmendmentChangeType.DEADLINE_EXTENSION
                new_val = cands.dates[-1]
            elif _CLARIFY_RE.search(txt):
                change_type = AmendmentChangeType.CLARIFICATION
                new_val = txt

            # Skip pure header banner lines like "CORRIGENDUM NO. 1 - 2026-10-01" without substance
            if change_type == AmendmentChangeType.CLARIFICATION and len(txt.split()) < 6 and not affected_clause:
                continue

            instructions.append(
                AmendmentInstruction(
                    amendment_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"amend:{frag.fragment_id}")),
                    source_document_id=doc.document_id,
                    source_fragment_id=frag.fragment_id,
                    amendment_sequence=seq,
                    effective_date_str=doc_date,
                    change_type=change_type,
                    affected_clause_ref=affected_clause,
                    target_equipment_tags=tags,
                    target_parameter_hint=param_hint,
                    old_value_text=old_val,
                    new_value_text=new_val,
                    condition_text=cond_text,
                    original_wording=txt,
                    is_global_scope=(len(tags) == 0),
                )
            )

    return sorted(
        instructions,
        key=lambda ins: (
            ins.amendment_sequence,
            ins.effective_date_str or "",
            ins.source_document_id,
            ins.amendment_id,
        ),
    )

