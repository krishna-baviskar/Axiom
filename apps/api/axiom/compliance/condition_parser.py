"""Parser translating commercial and eligibility clauses into compound executable logical ASTs."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

from axiom.compliance.logical_ast import (
    ExecutableConditionNode,
    ExecutableNodeKind,
    PredicateKind,
)
from axiom.compliance.models import CommercialCategory, CommercialConditionModel

_WORD_NUMS: dict[str, int] = {
    "one": 1,
    "single": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
}

_CURRENCY = r"(?P<currency>USD|US\$|EUR|INR|Rs\.?|\u20b9)"
_AMOUNT = r"\s*(?P<amt>\d+(?:,\d{2,3})*(?:\.\d+)?)\s*(?P<scale>million|mn|m\b|crore|lakh)?"
_PROJECT_TIER_RE = re.compile(
    r"\b(?P<count>one|single|two|three|four|five|\d+)\s+(?:similar\s+)?(?:projects?|contracts?|orders?|works?|installations?)\b"
    r"[^.;\n]{0,80}?" + _CURRENCY + _AMOUNT,
    re.I,
)
_TURNOVER_RE = re.compile(
    r"\b(average\s+annual\s+turnover|annual\s+turnover|net\s+worth|solvency)\b[^.;\n]{0,120}?"
    r"(?P<op>>=|<=|>|<|at\s+least|minimum|not\s+less\s+than|no\s+more\s+than|maximum)?\s*"
    + _CURRENCY + _AMOUNT,
    re.I,
)
_CERT_RE = re.compile(r"\b(ISO\s*\d{4,5}(?::\d{4})?|ATEX|IECEx|CE\s*marking|ASME|API\s*Q1|API\s*610)\b", re.I)
_DOC_RE = re.compile(
    r"\b(Integrity\s+Pact|Manufacturer(?:'s)?\s+Authorization(?:\s+Form)?|MAF|Bid\s+Security|EMD|"
    r"Performance\s+Bank\s+Guarantee|PBG|Audited\s+(?:Financial\s+)?Statements?|Solvency\s+Certificate)\b",
    re.I,
)
_TIME_WINDOW_RE = re.compile(
    r"\b(?:within|no\s+later\s+than|valid\s+for)\s+(?P<days>\d+)\s+(?P<unit>calendar\s+days|working\s+days|days|weeks|months|years)\b",
    re.I,
)
_EXEMPTION_CLAUSE_RE = re.compile(
    r"(?P<base>.+?)\s*(?:,\s*)?\b(except\s+(?:for|when)|unless|exempt(?:ed)?\s+from[^.;]*|exempt\s+(?:if|where))\s+(?P<exempt>.+)",
    re.I,
)
_EXPLICIT_EXEMPT_IF_RE = re.compile(
    r"\b(?P<subject>MSME|MSE|NSIC|Startup)\w*\s+are\s+exempt(?:ed)?\s+from\s+(?P<target>[^.;]+?)(?:\s*,?\s*unless\s+(?P<carveout>[^.;]+))?$",
    re.I,
)
_CONDITIONAL_IF_RE = re.compile(
    r"^\s*(?:if|where|provided\s+that|in\s+case\s+(?:of|that))\s+(?P<cond>[^,;:.]{4,100})[,:]\s*(?P<then>.+)$",
    re.I,
)


def _scale_amount(raw_amt: str, scale: str | None) -> Decimal:
    clean = raw_amt.replace(",", "").strip()
    try:
        base = Decimal(clean)
    except InvalidOperation:
        return Decimal("0")
    if scale:
        sl = scale.lower().strip()
        if sl in {"million", "mn", "m"}:
            return base * Decimal("1000000")
        if sl == "crore":
            return base * Decimal("10000000")
        if sl == "lakh":
            return base * Decimal("100000")
    return base


def _currency_code(raw: str) -> str:
    code = raw.upper().rstrip(".")
    if code in {"RS", "\u20b9"}:
        return "INR"
    return "USD" if code == "US$" else code


def _parse_atomic_text(clause: str, cond: CommercialConditionModel | None = None) -> ExecutableConditionNode:
    text = clause.strip()
    low = text.lower()

    # Check Project Experience Tiers (e.g. "three projects each of USD 2 million")
    pm = _PROJECT_TIER_RE.search(text)
    if pm:
        cnt_raw = pm.group("count").lower()
        cnt = _WORD_NUMS.get(cnt_raw) or int(cnt_raw)
        amt = _scale_amount(pm.group("amt"), pm.group("scale"))
        win_m = re.search(r"\blast\s+(\d+)\s+years?\b", text, re.I)
        return ExecutableConditionNode(
            node_kind=ExecutableNodeKind.PREDICATE,
            predicate_kind=PredicateKind.EXPERIENCE_COUNT,
            field_name="completed_projects",
            operator="gte",
            threshold_value=amt,
            min_count=cnt,
            window_years=int(win_m.group(1)) if win_m else None,
            unit=_currency_code(pm.group("currency")),
            raw_clause=text,
        )

    # Check Financial Turnover / Net Worth
    tm = _TURNOVER_RE.search(text)
    if tm:
        amt = _scale_amount(tm.group("amt"), tm.group("scale"))
        raw_op = " ".join((tm.group("op") or "").casefold().split())
        op = {
            "<=": "lte", "no more than": "lte", "maximum": "lte",
            "<": "lt", ">": "gt",
        }.get(raw_op, "gte")
        field_k = "net_worth_usd" if "net worth" in tm.group(1).lower() else "average_annual_turnover_usd"
        return ExecutableConditionNode(
            node_kind=ExecutableNodeKind.PREDICATE,
            predicate_kind=PredicateKind.COMPARISON,
            field_name=field_k,
            operator=op,
            threshold_value=amt,
            unit=_currency_code(tm.group("currency")),
            raw_clause=text,
        )

    # Check Certifications
    cm = _CERT_RE.search(text)
    if cm:
        return ExecutableConditionNode(
            node_kind=ExecutableNodeKind.PREDICATE,
            predicate_kind=PredicateKind.CERTIFICATION_REQUIRED,
            field_name="certifications",
            operator="contains",
            required_item=cm.group(1).strip(),
            raw_clause=text,
        )

    # Check Joint Venture applicability / Approved Manufacturer status
    if re.search(r"\b(joint\s+venture|consortium)\b", low):
        neg = bool(re.search(r"\b(not\s+permitted|prohibited|no\s+joint\s+venture)\b", low))
        node = ExecutableConditionNode(
            node_kind=ExecutableNodeKind.PREDICATE,
            predicate_kind=PredicateKind.APPLICABILITY,
            field_name="is_joint_venture",
            operator="eq",
            threshold_value=True,
            raw_clause=text,
        )
        return (
            ExecutableConditionNode(
                node_kind=ExecutableNodeKind.NOT,
                raw_clause=text,
                children=[node],
            )
            if neg
            else node
        )

    if re.search(r"\bapproved\s+(?:vendor|manufacturer)\b", low):
        return ExecutableConditionNode(
            node_kind=ExecutableNodeKind.PREDICATE,
            predicate_kind=PredicateKind.STATUS_CHECK,
            field_name="approved_manufacturer_status",
            operator="eq",
            threshold_value=True,
            raw_clause=text,
        )

    if re.search(r"\b(msme|mse|nsic)\b", low):
        return ExecutableConditionNode(
            node_kind=ExecutableNodeKind.PREDICATE,
            predicate_kind=PredicateKind.STATUS_CHECK,
            field_name="msme_or_exempt_status",
            operator="eq",
            threshold_value=True,
            raw_clause=text,
        )

    # Check Bid Security / EMD status
    if (cond and cond.category == CommercialCategory.BID_BOND_EMD) or re.search(r"\b(earnest\s+money|emd|bid\s+(?:bond|security))\b", low):
        return ExecutableConditionNode(
            node_kind=ExecutableNodeKind.PREDICATE,
            predicate_kind=PredicateKind.STATUS_CHECK,
            field_name="bid_security_ready",
            operator="eq",
            threshold_value=True,
            raw_clause=text,
        )

    # Check Required Document submission
    dm = _DOC_RE.search(text)
    if dm or (cond and cond.required_document):
        doc_name = dm.group(1).strip() if dm else str(cond.required_document)
        return ExecutableConditionNode(
            node_kind=ExecutableNodeKind.PREDICATE,
            predicate_kind=PredicateKind.DOCUMENT_REQUIRED,
            field_name="available_documents",
            operator="contains",
            required_item=doc_name,
            raw_clause=text,
        )

    # Check Time Window / Delivery Days
    twm = _TIME_WINDOW_RE.search(text)
    if twm:
        days = int(twm.group("days"))
        u_str = twm.group("unit").lower()
        if "week" in u_str:
            days *= 7
        elif "month" in u_str:
            days *= 30
        return ExecutableConditionNode(
            node_kind=ExecutableNodeKind.PREDICATE,
            predicate_kind=PredicateKind.TIME_WINDOW,
            field_name="max_delivery_lead_time_days",
            operator="lte",
            threshold_value=Decimal(days),
            unit="days",
            raw_clause=text,
        )

    # Fallback generic predicate on structured threshold/category if present
    return ExecutableConditionNode(
        node_kind=ExecutableNodeKind.PREDICATE,
        predicate_kind=PredicateKind.COMPARISON,
        field_name=f"qualification:{cond.category.value if cond else 'custom'}",
        operator="eq",
        threshold_value=True,
        raw_clause=text,
    )


def _split_top_level_or(text: str) -> list[str]:
    parts = re.split(r"(?:[;,]\s*)?\b(?:OR|alternatively)\b\s+", text, flags=re.I)
    return [p.strip(" ;,.") for p in parts if p and p.strip(" ;,.")]


def _split_top_level_and(text: str) -> list[str]:
    parts = re.split(r"(?:;\s*|\s+\b(?:AND|as\s+well\s+as|together\s+with)\b\s+)", text, flags=re.I)
    return [p.strip(" ;,.") for p in parts if p and p.strip(" ;,.")]


def parse_condition_ast(
    text: str,
    *,
    condition: CommercialConditionModel | None = None,
) -> ExecutableConditionNode:
    """Compile arbitrary commercial/eligibility prose into nested executable AST without flattening OR."""
    clean = " ".join(text.split()).strip()
    if not clean:
        return ExecutableConditionNode(
            node_kind=ExecutableNodeKind.PREDICATE,
            predicate_kind=PredicateKind.COMPARISON,
            field_name="unspecified",
            raw_clause="",
        )

    # 1. Dedicated MSME exemption pattern ("MSMEs are exempt from EMD unless JV")
    ex_m = _EXPLICIT_EXEMPT_IF_RE.search(clean)
    if ex_m:
        target_node = _parse_atomic_text(ex_m.group("target"), condition)
        exempt_pred = ExecutableConditionNode(
            node_kind=ExecutableNodeKind.PREDICATE,
            predicate_kind=PredicateKind.STATUS_CHECK,
            field_name="msme_or_exempt_status",
            operator="eq",
            threshold_value=True,
            raw_clause=ex_m.group("subject"),
        )
        if ex_m.group("carveout"):
            carve = ExecutableConditionNode(
                node_kind=ExecutableNodeKind.NOT,
                raw_clause=f"unless {ex_m.group('carveout')}",
                children=[_parse_atomic_text(ex_m.group("carveout"), condition)],
            )
            exempt_node = ExecutableConditionNode(
                node_kind=ExecutableNodeKind.AND,
                raw_clause=clean,
                children=[exempt_pred, carve],
            )
        else:
            exempt_node = exempt_pred
        return ExecutableConditionNode(
            node_kind=ExecutableNodeKind.EXEMPTION,
            raw_clause=clean,
            children=[target_node, exempt_node],
        )

    # 2. General exemption clause ("A unless/except B")
    if condition and condition.exceptions and not any(k in clean.lower() for k in ("except", "unless")):
        base_node = parse_condition_ast(clean, condition=None)
        ex_nodes = [_parse_atomic_text(e, condition) for e in condition.exceptions]
        exempt_branch = (
            ex_nodes[0]
            if len(ex_nodes) == 1
            else ExecutableConditionNode(node_kind=ExecutableNodeKind.OR, raw_clause="; ".join(condition.exceptions), children=ex_nodes)
        )
        return ExecutableConditionNode(
            node_kind=ExecutableNodeKind.EXEMPTION,
            raw_clause=clean,
            children=[base_node, exempt_branch],
        )

    g_ex = _EXEMPTION_CLAUSE_RE.match(clean)
    if g_ex:
        base_n = parse_condition_ast(g_ex.group("base"), condition=condition)
        ex_n = parse_condition_ast(g_ex.group("exempt"), condition=None)
        return ExecutableConditionNode(
            node_kind=ExecutableNodeKind.EXEMPTION,
            raw_clause=clean,
            children=[base_n, ex_n],
        )

    # 3. Conditional obligation ("If X, then Y")
    cond_m = _CONDITIONAL_IF_RE.match(clean)
    if cond_m:
        antecedent = parse_condition_ast(cond_m.group("cond"), condition=None)
        consequent = parse_condition_ast(cond_m.group("then"), condition=condition)
        return ExecutableConditionNode(
            node_kind=ExecutableNodeKind.CONDITIONAL,
            raw_clause=clean,
            children=[antecedent, consequent],
        )

    # 4. Compound AND / OR preserving precedence (AND splits outer clauses or OR splits alternatives cleanly!)
    or_branches = _split_top_level_or(clean)
    if len(or_branches) >= 2:
        children: list[ExecutableConditionNode] = []
        for br in or_branches:
            and_parts = _split_top_level_and(br)
            if len(and_parts) >= 2:
                children.append(
                    ExecutableConditionNode(
                        node_kind=ExecutableNodeKind.AND,
                        raw_clause=br,
                        children=[_parse_atomic_text(ap, condition) for ap in and_parts],
                    )
                )
            else:
                children.append(_parse_atomic_text(br, condition))
        return ExecutableConditionNode(
            node_kind=ExecutableNodeKind.OR,
            raw_clause=clean,
            children=children,
        )

    and_parts = _split_top_level_and(clean)
    if len(and_parts) >= 2:
        return ExecutableConditionNode(
            node_kind=ExecutableNodeKind.AND,
            raw_clause=clean,
            children=[_parse_atomic_text(ap, condition) for ap in and_parts],
        )

    return _parse_atomic_text(clean, condition)
