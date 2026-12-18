"""Checks on the annual report itself, before anything is compared against it."""
from __future__ import annotations

from decimal import Decimal

from finengine.calc import Calc, CalcInput
from finengine.numbers import SCALES, fmt_crore, rounding_half_step

from ..findings import Finding
from ..report import ReportFacts, check_arithmetic

IDENTITIES = [
    ("pbt", ["total_income"], ["total_expenses"], "Total income − total expenses", ("exceptional", "share of profit")),
    ("pat", ["pbt"], ["tax"], "Profit before tax − tax expense", ("discontinued",)),
    ("total_eq_liab", ["total_assets"], [], "Total assets", ()),
]


def run(rf: ReportFacts) -> list[Finding]:
    out: list[Finding] = []
    name = rf.doc.name
    flagged_pages_years = set()
    for a in check_arithmetic(rf):
        t, yr, c, w = a["total"], a["year"], a["calc"], a["word"]
        ref = rf.doc.ref(t.line, bbox=(w.x0, w.y0, w.x1, w.y1), snippet=f"{t.label}: {t.cells[yr][0].raw} ({yr})")
        flagged_pages_years.add((t.label.lower(), yr))
        out.append(Finding(
            "report_arithmetic", "error", f"{t.label} for {yr} does not equal the sum of its lines",
            f"The report prints {t.label} as {t.cells[yr][0].raw} but the lines above it add up to "
            f"{c.display.replace('₹', '').replace(' crore', '')}. The same lines add up correctly for the other year, "
            "so this is likely a typo in the report.",
            name, f"page {a['page']}", f"{t.label}: {t.cells[yr][0].raw}",
            [ref] + [i.source for i in c.inputs if i.source], a["confidence"], c))
    page_text = {p: " ".join(ln.text.lower() for ln in lines) for p, lines in rf.doc.page_lines().items()}
    for target, plus, minus, formula, skip_words in IDENTITIES:
        for y in rf.years:
            t = rf.get(target, y)
            parts = [rf.get(k, y) for k in plus + minus]
            if not t or not all(parts) or any(w in page_text.get(t.ref.page, "") for w in skip_words):
                continue
            # a broken printed total already explains a failed identity; do not report it twice
            if any((p.label.lower(), y) in flagged_pages_years for p in parts):
                continue
            v = sum((rf.get(k, y).value for k in plus), Decimal(0)) - sum((rf.get(k, y).value for k in minus), Decimal(0))
            tol = Decimal("0.01") * 10**7 * len(parts)
            if abs(v - t.value) <= tol:
                continue
            ins = [CalcInput(p.label, p.value, p.display, p.ref) for p in parts]
            c = Calc(formula, ins, v, fmt_crore(v), [f"Printed {t.label}: {t.display}",
                                                    f"Difference: {fmt_crore(t.value - v)}"])
            out.append(Finding("report_identity", "warning", f"{t.label} for {y} does not tie to the lines that make it up",
                               f"{formula} gives {fmt_crore(v)}, but the report prints {t.display}. There may be a line "
                               "this check does not know about, so look at the page before relying on it.",
                               name, f"page {t.ref.page}", f"{t.label}: {t.raw}", [t.ref] + [p.ref for p in parts], 0.7, c))
    # cash roll-forward: opening cash + net change + exchange effect = closing cash
    for y in rf.years:
        b, ch, e = rf.get("cash_begin", y), rf.get("cash_change", y), rf.get("cash_end", y)
        fx = rf.get("fx_effect", y)
        if not (b and ch and e):
            continue
        parts = [b, ch] + ([fx] if fx else [])
        v = sum((x.value for x in parts), Decimal(0))
        tol = sum((rounding_half_step(x.raw) * SCALES[x.scale] for x in parts + [e]), Decimal(0))
        if abs(v - e.value) <= tol:
            continue
        ins = [CalcInput(x.label, x.value, x.display, x.ref) for x in parts]
        c = Calc("Opening cash + net change in cash" + (" + exchange effect" if fx else ""), ins, v, fmt_crore(v),
                 [f"Printed closing cash: {e.display}", f"Difference: {fmt_crore(e.value - v)}"])
        out.append(Finding("cash_roll", "error", f"Cash for {y} does not roll forward",
                           f"Opening cash plus the year's net change{' and exchange effect' if fx else ''} gives {fmt_crore(v)}, "
                           f"but the report prints closing cash of {e.display}.", name, f"page {e.ref.page}",
                           f"{e.label}: {e.raw}", [e.ref] + [x.ref for x in parts], 0.9, c))
    for a, b in rf.conflicts:
        out.append(Finding("report_conflict", "warning", f"{a.label} for {a.year} appears with two different values",
                           f"Page {a.ref.page} shows {a.display} and page {b.ref.page} shows {b.display}. "
                           f"FinAudit uses the page {a.ref.page} figure.", name, f"page {b.ref.page}",
                           f"{b.label}: {b.raw}", [a.ref, b.ref], 0.75))
    return out
