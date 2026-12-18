"""The financial line items FinAudit knows, and the words people use for them.

`statement` names are matched against table row labels in the annual report.
`mention` patterns are matched against prose in an analysis, so they are looser.
"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Metric:
    key: str
    name: str
    statement: tuple[str, ...]          # exact (normalised) row labels
    mention: tuple[str, ...] = ()       # regex fragments for prose
    kind: str = "amount"                # amount | per_share | count


METRICS: list[Metric] = [
    Metric("revenue", "Revenue from operations", ("revenue from operations", "revenue from operations net",
           "net revenue from operations", "income from operations", "net sales", "sales"),
           (r"revenue(?:s)?(?: from operations)?", r"(?:net )?sales", r"top[- ]?line", r"turnover")),
    Metric("other_income", "Other income", ("other income",), (r"other income",)),
    Metric("total_income", "Total income", ("total income", "total revenue"), (r"total income",)),
    Metric("materials", "Cost of materials consumed", ("cost of materials consumed", "cost of raw materials consumed"),
           (r"(?:raw )?material costs?", r"cost of materials")),
    Metric("employee", "Employee benefits expense", ("employee benefits expense", "employee benefit expenses",
           "employee benefits expenses"), (r"employee (?:benefits? )?(?:expenses?|costs?)", r"staff costs?")),
    Metric("finance_costs", "Finance costs", ("finance costs", "finance cost", "interest expense"),
           (r"finance costs?", r"interest (?:expense|cost)s?")),
    Metric("dep", "Depreciation and amortisation", ("depreciation and amortisation expense",
           "depreciation and amortization expense", "depreciation and amortisation", "depreciation and amortization"),
           (r"depreciation(?: and amorti[sz]ation)?", r"d&a")),
    Metric("other_expenses", "Other expenses", ("other expenses",), (r"other expenses",)),
    Metric("total_expenses", "Total expenses", ("total expenses",), (r"total expenses",)),
    Metric("pbt", "Profit before tax", ("profit before tax", "profit before taxes", "profit before tax pbt"),
           (r"profit before tax(?:es)?", r"pbt", r"pre-tax profit")),
    Metric("tax", "Tax expense", ("tax expense", "total tax expense", "income tax expense"),
           (r"tax expense", r"tax (?:outgo|charge)")),
    Metric("pat", "Profit for the year", ("profit for the year", "net profit for the year", "profit after tax",
           "profit for the period", "net profit"),
           (r"net profit", r"profit after tax", r"pat", r"profit for the year", r"net income", r"bottom[- ]?line",
            r"earnings")),
    Metric("eps", "Basic EPS", ("basic", "basic eps", "earnings per share basic", "basic earnings per share",
           "basic and diluted", "eps basic"), (r"eps", r"earnings per share"), kind="per_share"),
    Metric("ppe", "Property, plant and equipment", ("property plant and equipment",), (r"property,? plant and equipment",)),
    Metric("cwip", "Capital work-in-progress", ("capital work in progress", "capital workinprogress"),
           (r"capital work[- ]in[- ]progress", r"cwip")),
    Metric("inventories", "Inventories", ("inventories",), (r"inventor(?:y|ies)",)),
    Metric("receivables", "Trade receivables", ("trade receivables",), (r"(?:trade )?receivables", r"debtors")),
    Metric("cash", "Cash and cash equivalents", ("cash and cash equivalents", "cash and bank balances"),
           (r"cash(?: and cash equivalents| and bank balances| balance)?",)),
    Metric("total_assets", "Total assets", ("total assets",), (r"total assets", r"balance sheet size")),
    Metric("share_capital", "Equity share capital", ("equity share capital", "share capital"), (r"share capital",)),
    Metric("other_equity", "Other equity", ("other equity", "reserves and surplus"), (r"other equity", r"reserves")),
    Metric("equity", "Total equity", ("total equity", "total shareholders funds", "shareholders funds", "net worth"),
           (r"(?:total |shareholders'? )?equity", r"net worth", r"shareholders'? funds")),
    Metric("nc_borrowings", "Non-current borrowings", ("non current borrowings", "borrowings non current",
           "long term borrowings"), (r"long[- ]term (?:borrowings|debt)",)),
    Metric("c_borrowings", "Current borrowings", ("current borrowings", "borrowings current", "short term borrowings"),
           (r"short[- ]term (?:borrowings|debt)",)),
    Metric("payables", "Trade payables", ("trade payables",), (r"(?:trade )?payables", r"creditors")),
    Metric("total_eq_liab", "Total equity and liabilities", ("total equity and liabilities",), ()),
    Metric("total_liabilities", "Total liabilities", ("total liabilities",), (r"total liabilities",)),
    Metric("cash_begin", "Cash at the beginning of the year", (), ()),
    Metric("cash_change", "Net change in cash", (), ()),
    Metric("fx_effect", "Exchange effect on cash", (), ()),
    Metric("cash_end", "Cash at the end of the year", (), ()),
    Metric("cfo", "Net cash from operating activities", ("net cash from operating activities",
           "net cash generated from operating activities", "net cash flow from operating activities",
           "net cash generated from used in operating activities"),
           (r"(?:net )?(?:cash flow|cash) from operations", r"operating cash flows?", r"cash from operating activities",
            r"cfo")),
    Metric("cfi", "Net cash used in investing activities", ("net cash used in investing activities",
           "net cash flow from investing activities", "net cash used in from investing activities"), ()),
    Metric("cff", "Net cash used in financing activities", ("net cash used in financing activities",
           "net cash flow from financing activities", "net cash used in from financing activities"), ()),
    Metric("capex", "Capital expenditure", ("purchase of property plant and equipment", "capital expenditure",
           "payments for property plant and equipment"), (r"capex", r"capital expenditure", r"capital spending")),
    Metric("dps", "Dividend per share", ("dividend per share",), (r"dividend(?: per share)?",), kind="per_share"),
    Metric("shares", "Equity shares outstanding", ("number of equity shares", "equity shares outstanding"),
           (r"shares outstanding", r"share count", r"number of shares"), kind="count"),
    # derived (computed from the ones above, never read directly)
    Metric("borrowings", "Total borrowings", ("total borrowings",), (r"(?:total |gross )?(?:debt|borrowings)",)),
    Metric("net_debt", "Net debt", (), (r"net debt",)),
    Metric("ebitda", "EBITDA", (), (r"ebitda", r"operating profit")),
    Metric("fcf", "Free cash flow", (), (r"free cash flows?", r"fcf")),
]
BY_KEY = {m.key: m for m in METRICS}

# Ratios and margins, computed from facts. value = num / den.
RATIOS = {
    "ebitda_margin": ("EBITDA margin", r"ebitda margins?|operating (?:profit )?margins?"),
    "net_margin": ("Net profit margin", r"(?:net(?: profit)?|pat) margins?|profit margins?"),
    "pbt_margin": ("PBT margin", r"pbt margins?|pre-tax margins?"),
    "de_ratio": ("Debt to equity", r"(?:net )?debt[- ]to[- ]equity|(?:net )?d/e|gearing|leverage"),
    "roe": ("Return on equity", r"return on (?:average )?equity|roe"),
    "tax_rate": ("Effective tax rate", r"effective tax rate|tax rate|etr"),
    "dividend_payout": ("Dividend payout", r"(?:dividend )?payout(?: ratio)?"),
}


def norm_label(text: str) -> str:
    t = text.lower().replace("&", " and ")
    t = re.sub(r"\(.*?\)", " ", t)                # "(₹ in crore)", "(a)"
    t = re.sub(r"^(?:[ivx]+|[a-z]|\d+)[.)]\s+", " ", t)   # list markers "i) ", "a. "
    t = re.sub(r"[^a-z ]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


_STATEMENT = {lbl: m.key for m in METRICS for lbl in m.statement}
_NOSPACE = {lbl.replace(" ", ""): k for lbl, k in _STATEMENT.items()}
_PATTERNS = [
    ("cash_begin", r"cash and cash equivalents (?:at|as at) (?:the )?(?:beginning|start) of (?:the )?(?:year|period)"),
    ("cash_end", r"cash and cash equivalents (?:at|as at) (?:the )?end of (?:the )?(?:year|period)"),
    ("cash_change", r"net (?:increase|decrease|change)(?: in)? cash and cash equivalents(?: during the (?:year|period))?"),
    ("fx_effect", r"(?:effect of )?(?:foreign )?exchange (?:rate )?(?:differences?|changes?|difference on translation)"
                  r"(?: on| of)?(?: translation of)?(?: foreign currency)? cash and cash equivalents"),
]


_CANON = dict(_NOSPACE)
for _k, _examples in {
    "cash_begin": ["cash and cash equivalents at the beginning of the year", "cash and cash equivalents at the beginning of the period"],
    "cash_end": ["cash and cash equivalents at the end of the year", "cash and cash equivalents at the end of the period"],
    "cash_change": ["net change in cash and cash equivalents", "net increase in cash and cash equivalents"],
    "fx_effect": ["exchange difference on translation of foreign currency cash and cash equivalents",
                  "effect of exchange rate changes on cash and cash equivalents"],
}.items():
    for _e in _examples:
        _CANON[_e.replace(" ", "")] = _k


def _is_subsequence(short: str, long: str) -> bool:
    it = iter(long)
    return all(ch in it for ch in short)


def _fuzzy(s: str) -> str | None:
    """Labels from PDFs that drop letters ('net han ge in as h ...'): accept only an unambiguous, close match."""
    if len(s) < 9:
        return None
    scored = sorted(((len(s) / len(c), k, c) for c, k in _CANON.items()
                     if len(c) >= len(s) and _is_subsequence(s, c)), reverse=True)
    if not scored or scored[0][0] < 0.75:
        return None
    best = scored[0]
    rivals = [x for x in scored[1:] if x[1] != best[1] and x[0] >= best[0] - 0.05]
    return None if rivals else best[1]


def metric_for_label(label: str) -> str | None:
    n = norm_label(label)
    if n in _STATEMENT:
        return _STATEMENT[n]
    if n.replace(" ", "") in _NOSPACE:                 # 'To tal eq u ity' in PDFs with odd letter spacing
        return _NOSPACE[n.replace(" ", "")]
    fz = _fuzzy(n.replace(" ", ""))
    if fz:
        return fz
    squeezed = re.sub(r"\s+", " ", n)
    for key, pat in _PATTERNS:
        if re.fullmatch(pat, squeezed) or re.fullmatch(pat.replace(" ", "").replace("(?:", "(?:"), n.replace(" ", "")):
            return key
    # tolerate a trailing "for the year"/"for the period" or a leading "less"
    n2 = re.sub(r"^(?:less|add)\s+", "", n)
    n2 = re.sub(r"\s+(?:for the (?:year|period)|during the year)$", "", n2)
    return _STATEMENT.get(n2)
