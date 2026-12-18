"""Pull the financial statement figures out of an annual report, keeping the page of each one."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

from finengine import calc
from finengine.calc import Calc, CalcInput
from finengine.numbers import SCALES, CellNumber, fmt_crore, group_indian, parse_cell, rounding_half_step, scale_name
from finengine.readers.documents import Document, Line, Word
from finengine.source import SourceRef

from .metrics import BY_KEY, metric_for_label

YEAR_WORD = re.compile(r"^(?:FY\s?'?(?P<fy>\d{2}(?:\d{2})?)(?:[-–/](?P<fy2>\d{2,4}))?|(?P<a>(?:19|20)\d{2})[-–/](?P<b>\d{2,4})"
                       r"|(?P<y>(?:19|20)\d{2}))[,)]?$", re.I)
UNIT_LINE = re.compile(rf"(?:₹|`|rs\.?|inr|rupees)\s*(?:in\s+)?(?P<s>{'|'.join(['lakhs? crores?', 'crores?', 'cr', 'lakhs?', 'lacs?', 'millions?', 'mn', 'billions?', 'thousands?'])})\b"
                       r"|\bin\s+(?:₹|rs\.?|inr)?\s*(?P<s2>crores?|lakhs?|millions?|thousands?)\b|amounts?\s+in\s+(?:₹|rs\.?|inr)\s*(?P<s3>crores?|lakhs?|millions?)", re.I)
SHARES_NOTE = re.compile(r"(?P<n>\d{1,3}(?:,\d{2,3})+)\s+(?:fully paid[- ]up\s+)?equity shares of\s+(?:₹|rs\.?|inr)\s?(?P<fv>\d+(?:\.\d+)?)\s*each", re.I)


def year_of(word: str) -> int | None:
    m = YEAR_WORD.match(word.strip())
    if not m:
        return None
    if m["fy"]:
        y = m["fy2"] or m["fy"]
        y = int(y)
        return y + 2000 if y < 100 else y
    if m["a"]:
        b = int(m["b"])
        return int(m["a"][:2] + m["b"][-2:]) if b < 100 else b
    return int(m["y"])


@dataclass
class Fact:
    key: str | None
    label: str
    year: int
    value: Decimal                     # in rupees for amounts; as printed for per-share and counts
    raw: str
    scale: str
    ref: SourceRef
    basis: str = "standalone"
    source_kind: str = "other"        # 'statement' when read from a primary financial statement

    @property
    def display(self) -> str:
        if self.key and BY_KEY[self.key].kind == "per_share":
            return f"₹{group_indian(self.value)}"
        if self.key == "shares":
            return f"{group_indian(self.value / SCALES['crore'])} crore shares"
        return fmt_crore(self.value)


@dataclass
class Row:
    label: str
    line: Line
    cells: dict[int, tuple[CellNumber, Word]]
    page: int
    scale: str

    @property
    def is_total(self) -> bool:
        return self.label.lower().startswith("total")


@dataclass
class Derived:
    key: str
    year: int
    value: Decimal
    calc: Calc


@dataclass
class ReportFacts:
    doc: Document
    basis: str
    facts: dict[tuple[str, int], Fact] = field(default_factory=dict)
    all_facts: list[Fact] = field(default_factory=list)
    rows: list[Row] = field(default_factory=list)
    derived: dict[tuple[str, int], list[Derived]] = field(default_factory=dict)
    years: list[int] = field(default_factory=list)
    conflicts: list[tuple[Fact, Fact]] = field(default_factory=list)

    @property
    def latest(self) -> int | None:
        return max(self.years) if self.years else None

    def get(self, key: str, year: int) -> Fact | None:
        return self.facts.get((key, year))

    def options(self, key: str, year: int) -> list[tuple[Decimal, Calc]]:
        """Every value the report supports for this metric and year, each with its working."""
        out = []
        f = self.facts.get((key, year))
        if f:
            out.append((f.value, Calc(f"{f.label}, as reported", [CalcInput(f.label, f.value, f.display, f.ref)],
                                      f.value, f.display)))
        out += [(d.value, d.calc) for d in self.derived.get((key, year), [])]
        return out

    def ref_inputs(self, *keys_years) -> list[CalcInput]:
        return [CalcInput(self.facts[k].label, self.facts[k].value, self.facts[k].display, self.facts[k].ref)
                for k in keys_years]


def _page_scale(lines: list[Line], default: str) -> dict[int, str]:
    """Scale in force on each line: the nearest unit note above it on the same page."""
    out, cur = {}, default
    for ln in lines:
        m = UNIT_LINE.search(ln.text)
        if m:
            cur = scale_name(m["s"] or m["s2"] or m["s3"]) or cur
        out[ln.number] = cur
    return out


def _header(line: Line) -> tuple[dict[int, float], tuple[float, float] | None] | None:
    """Year columns (year -> x centre) if this line is a table header."""
    if len(line.words) > 18:
        return None
    cols: dict[int, float] = {}
    note = None
    for w in line.words:
        y = year_of(w.text)
        if y and 1990 <= y <= 2100 and y not in cols:
            cols[y] = (w.x0 + w.x1) / 2
        if w.text.lower().strip(".") in ("note", "notes", "note no", "schedule"):
            note = (w.x0 - 6, w.x1 + 6)
    months = re.compile(r"^(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[.,]?$", re.I)
    ws = line.words
    nums = 0
    for i, w in enumerate(ws):
        if not parse_cell(w.text) or year_of(w.text):
            continue
        day = re.fullmatch(r"\d{1,2}(?:st|nd|rd|th)?,?", w.text) and int(re.sub(r"\D", "", w.text)) <= 31
        near_month = any(months.match(ws[j].text) for j in (i - 1, i + 1) if 0 <= j < len(ws))
        before_year = i + 1 < len(ws) and year_of(ws[i + 1].text) is not None
        if not (day and (near_month or before_year)):
            nums += 1
    years_seen = [year_of(w.text) for w in ws if year_of(w.text)]
    if len(years_seen) != len(set(years_seen)):
        return None          # e.g. standalone and consolidated columns side by side: ambiguous, leave to the statements
    if len(cols) >= 2 and nums <= 1:
        return cols, note
    if len(cols) >= 2 and nums <= 1 + len(cols) and all(w.text.rstrip(",") in ("31", "30") or year_of(w.text) or not parse_cell(w.text) for w in ws):
        return cols, note
    return None


STATEMENT_TITLE = re.compile(r"^(?:consolidated|standalone)?(?:balancesheet|statementofprofitandloss|"
                             r"statementofcashflows?|cashflowstatement|statementoffinancialposition)")
USD_PAGE = re.compile(r"(?:US\$|USD)\s*(?:in\s*)?(?:million|thousand|crore|mn)|in\s+(?:US\$|USD)", re.I)


PL_KEYS = {"revenue", "other_income", "total_income", "materials", "employee", "finance_costs", "dep", "other_expenses",
           "total_expenses", "pbt", "tax", "pat", "eps"}
CF_KEYS = {"cfo", "cfi", "cff", "capex", "cash_begin", "cash_end", "cash_change", "fx_effect"}


def _statement_type(lines: list[Line]) -> str | None:
    for ln in lines[:10]:
        h = re.sub(r"[^a-z]", "", ln.text.lower())
        if STATEMENT_TITLE.match(h):
            return "cf" if "cash" in h else "pl" if "profit" in h else "bs"
    return None


def _key_fits(key: str, stype: str | None) -> bool:
    """A line item counts as a statement figure only on its own statement: 'Trade payables' on the cash flow
    statement is a change in the year, not the balance."""
    if stype is None:
        return True
    want = "pl" if key in PL_KEYS else "cf" if key in CF_KEYS else "bs"
    return want == stype


def _page_kind(lines: list[Line]) -> tuple[str, str | None]:
    """('statement' | 'other', 'consolidated' | 'standalone' | None) from the page's heading lines."""
    head = [re.sub(r"[^a-z]", "", ln.text.lower()) for ln in lines[:10]]
    joined = "".join(head)
    basis = "consolidated" if "consolidated" in joined else "standalone" if "standalone" in joined else None
    kind = "statement" if any(STATEMENT_TITLE.match(h) for h in head) else "other"
    return kind, basis


def _basis(lines: list[Line]) -> str:
    return _page_kind(lines)[1] or "standalone"


def extract(doc: Document, default_scale: str = "crore") -> ReportFacts:
    by_page = doc.page_lines()
    # most common unit note in the document is the default for pages without one
    units = Counter(scale_name(m["s"] or m["s2"] or m["s3"]) for ln in doc.lines for m in [UNIT_LINE.search(ln.text)] if m)
    default = units.most_common(1)[0][0] if units else default_scale
    all_facts: list[Fact] = []
    rows: list[Row] = []
    bases: Counter = Counter()
    shares: list[Fact] = []
    kinds: dict[int, tuple[str, str | None]] = {}
    for page, lines in by_page.items():
        pkind, pbasis = _page_kind(lines)
        stype = _statement_type(lines)
        kinds[page] = (pkind, pbasis)
        basis = pbasis or "standalone"
        if USD_PAGE.search(" ".join(ln.text for ln in lines[:15])):
            continue                         # figures in US dollars are not comparable with rupee figures
        scale_at = _page_scale(lines, default)
        cols = None
        note = None
        for ln in lines:
            h = _header(ln)
            if h:
                cols, note = h
                continue
            for m in SHARES_NOTE.finditer(ln.text):
                n = Decimal(m["n"].replace(",", ""))
                if n >= 10**5:
                    yr = max(cols) if cols else 0
                    shares.append(Fact("shares", "Equity shares (from share capital note)", yr, n, m["n"], "unit",
                                       doc.ref(ln, snippet=ln.text), basis))
            if not cols:
                continue
            # numbers at the right of the line, each placed in the nearest year column
            spacing = min((abs(a - b) for a in cols.values() for b in cols.values() if a != b), default=80)
            cells: dict[int, tuple[CellNumber, Word]] = {}
            label_words = []
            for w in ln.words:
                cn = parse_cell(w.text)
                cx = (w.x0 + w.x1) / 2
                if cn is None or cn.is_percent:
                    if not cells:
                        label_words.append(w.text)
                    continue
                if note and note[0] <= cx <= note[1]:
                    continue
                yr, dist = min(((y, abs(x - cx)) for y, x in cols.items()), key=lambda t: t[1])
                if dist <= spacing * 0.55 and yr not in cells:
                    cells[yr] = (cn, w)
                elif not cells:
                    label_words.append(w.text)
            label = " ".join(label_words).strip(" :.-")
            if not cells or not re.search(r"[A-Za-z]{3}", label):
                continue
            scale = scale_at[ln.number]
            row = Row(label, ln, cells, page, scale)
            rows.append(row)
            key = metric_for_label(label)
            if key:
                bases[basis] += 1
            kind = BY_KEY[key].kind if key else "amount"
            if key and kind == "per_share" and any(cn.value >= 100000 for cn, _ in cells.values()):
                key = None                       # a share count under a 'Basic' heading, not earnings per share
            fact_kind = pkind if (key is None or _key_fits(key, stype)) else "other"
            for yr, (cn, w) in cells.items():
                mult = SCALES[scale] if kind == "amount" else Decimal(1)
                all_facts.append(Fact(key, label, yr, cn.value * mult, cn.raw, scale,
                                      doc.ref(ln, bbox=(w.x0, w.y0, w.x1, w.y1),
                                              snippet=f"{label}: {cn.raw} ({yr})"), basis, fact_kind))
    has_cons_statements = any(k == ("statement", "consolidated") for k in kinds.values())
    basis = "consolidated" if has_cons_statements or (bases["consolidated"] and not any(
        k == ("statement", "standalone") for k in kinds.values())) else "standalone"
    rf = ReportFacts(doc, basis, all_facts=all_facts, rows=rows)

    def rank(f: Fact) -> int:
        return (2 if f.source_kind == "statement" else 0) + (1 if f.basis == basis else 0)
    for f in sorted((f for f in all_facts if f.key), key=lambda f: -rank(f)):
        if f.basis != basis:
            continue                          # never mix standalone and consolidated figures
        k = (f.key, f.year)
        if k in rf.facts:
            first = rf.facts[k]
            # two primary statements disagreeing is worth a look; notes and summaries often restate differently
            if f.value != first.value and rank(f) == rank(first) == 3:
                rf.conflicts.append((first, f))
            continue
        rf.facts[k] = f
    rf.years = sorted({y for (_, y) in rf.facts})
    for s in shares:
        if s.year in rf.years or not rf.years:
            rf.facts.setdefault(("shares", s.year or (rf.latest or 0)), s)
        else:
            rf.facts.setdefault(("shares", rf.latest), s)
    _derive(rf)
    return rf


def _add(rf: ReportFacts, key: str, year: int, value: Decimal, c: Calc):
    rf.derived.setdefault((key, year), []).append(Derived(key, year, value, c))


def _derive(rf: ReportFacts) -> None:
    for y in rf.years:
        g = lambda k, y=y: rf.facts.get((k, y))  # noqa: E731
        # borrowings
        if not g("borrowings") and g("nc_borrowings") and g("c_borrowings"):
            a, b = g("nc_borrowings"), g("c_borrowings")
            v = a.value + b.value
            _add(rf, "borrowings", y, v, Calc("Non-current borrowings + current borrowings",
                 rf.ref_inputs(("nc_borrowings", y), ("c_borrowings", y)), v, fmt_crore(v)))
        debt = (g("borrowings").value if g("borrowings") else
                rf.derived[("borrowings", y)][0].value if ("borrowings", y) in rf.derived else None)
        if debt is not None and g("cash"):
            v = debt - g("cash").value
            ins = (rf.ref_inputs(("borrowings", y)) if g("borrowings") else rf.derived[("borrowings", y)][0].calc.inputs)
            _add(rf, "net_debt", y, v, Calc("Total borrowings − cash and cash equivalents",
                 ins + rf.ref_inputs(("cash", y)), v, fmt_crore(v)))
        # EBITDA, two common definitions
        if g("pbt") and g("finance_costs") and g("dep"):
            base = g("pbt").value + g("finance_costs").value + g("dep").value
            ins = rf.ref_inputs(("pbt", y), ("finance_costs", y), ("dep", y))
            _add(rf, "ebitda", y, base, Calc("Profit before tax + finance costs + depreciation", ins, base, fmt_crore(base)))
            if g("other_income"):
                v = base - g("other_income").value
                _add(rf, "ebitda", y, v, Calc("Profit before tax + finance costs + depreciation − other income",
                     ins + rf.ref_inputs(("other_income", y)), v, fmt_crore(v)))
        if g("cfo") and g("capex"):
            v = g("cfo").value - abs(g("capex").value)
            _add(rf, "fcf", y, v, Calc("Net cash from operating activities − capital expenditure",
                 rf.ref_inputs(("cfo", y), ("capex", y)), v, fmt_crore(v)))
        if not g("total_liabilities") and g("total_eq_liab") and g("equity"):
            v = g("total_eq_liab").value - g("equity").value
            _add(rf, "total_liabilities", y, v, Calc("Total equity and liabilities − total equity",
                 rf.ref_inputs(("total_eq_liab", y), ("equity", y)), v, fmt_crore(v)))
        if not g("equity") and g("share_capital") and g("other_equity"):
            v = g("share_capital").value + g("other_equity").value
            _add(rf, "equity", y, v, Calc("Equity share capital + other equity",
                 rf.ref_inputs(("share_capital", y), ("other_equity", y)), v, fmt_crore(v)))
        # shares from EPS when the note is missing: profit / EPS
        if not g("shares") and g("pat") and g("eps") and g("eps").value > 0:
            v = g("pat").value / g("eps").value
            _add(rf, "shares", y, v, Calc("Profit for the year ÷ basic EPS (approximate)",
                 rf.ref_inputs(("pat", y), ("eps", y)), v, f"{group_indian(v / SCALES['crore'])} crore shares"))


def options_with_ratios(rf: ReportFacts, key: str, year: int) -> list[tuple[Decimal, Calc]]:
    """Ratios: every reasonable definition, so a claim is wrong only if it matches none of them."""
    out: list[tuple[Decimal, Calc]] = []

    def amounts(k, y):
        return rf.options(k, y)

    def add(formula, num, den, places="pct"):
        (nv, nc), (dv, dc) = num, den
        if dv == 0:
            return
        r = calc.ratio(nv, dv)
        ins = nc.inputs + dc.inputs
        disp = calc.pct(r) if places == "pct" else f"{calc.rnd(r, 2)}x"
        out.append((r, Calc(formula, ins, r, disp)))

    prev = year - 1
    if key == "ebitda_margin":
        for e in amounts("ebitda", year):
            for r in amounts("revenue", year):
                add(f"EBITDA ({e[1].formula.lower()}) ÷ revenue from operations", e, r)
    elif key == "net_margin":
        for p in amounts("pat", year):
            for d in amounts("revenue", year) + amounts("total_income", year):
                add(f"Profit for the year ÷ {d[1].inputs[0].name.lower()}", p, d)
    elif key == "pbt_margin":
        for p in amounts("pbt", year):
            for d in amounts("revenue", year):
                add("Profit before tax ÷ revenue from operations", p, d)
    elif key == "de_ratio":
        for e in amounts("equity", year):
            for d in amounts("borrowings", year):
                add("Total borrowings ÷ total equity", d, e, "x")
            for d in amounts("net_debt", year):
                add("Net debt ÷ total equity", d, e, "x")
    elif key == "roe":
        for p in amounts("pat", year):
            for e in amounts("equity", year):
                add("Profit for the year ÷ closing equity", p, e)
            for e0 in amounts("equity", prev):
                for e1 in amounts("equity", year):
                    avg = (e0[0] + e1[0]) / 2
                    add("Profit for the year ÷ average of opening and closing equity", p,
                        (avg, Calc("average equity", e0[1].inputs + e1[1].inputs, avg, fmt_crore(avg))))
    elif key == "tax_rate":
        for t in amounts("tax", year):
            for p in amounts("pbt", year):
                add("Tax expense ÷ profit before tax", t, p)
    elif key == "dividend_payout":
        for d in amounts("dps", year):
            for e in amounts("eps", year):
                add("Dividend per share ÷ basic EPS", d, e)
    return out


def _box(w: Word) -> tuple[float, float, float, float]:
    return (w.x0, w.y0, w.x1, w.y1)


def check_arithmetic(rf: ReportFacts) -> list[dict]:
    """Totals in the report that do not add up. Flags a column only when the same rows add up in another column."""
    out = []
    flagged: set[tuple[int, int]] = set()
    by_page: dict[int, list[Row]] = defaultdict(list)
    for r in rf.rows:
        by_page[r.page].append(r)
    unit_pages = {p for p, lines in rf.doc.page_lines().items() if any(UNIT_LINE.search(ln.text) for ln in lines[:15])}
    for page, rows in by_page.items():
        if page not in unit_pages:
            continue                          # only tables of money amounts, not headcounts or complaint tallies
        for i, total in enumerate(rows):
            if not total.is_total or len(total.cells) < 2:
                continue
            candidates = []
            run = []
            for r in reversed(rows[:i]):
                if r.is_total:
                    break
                run.insert(0, r)
                if len(run) >= 2:
                    candidates.append(list(run))
                if len(run) > 15:
                    break
            prior_totals = [r for r in rows[:i] if r.is_total]
            for n in range(2, min(5, len(prior_totals)) + 1):
                candidates.append(prior_totals[-n:])
            best = None
            for cand in candidates:
                ok, bad = [], []
                for yr, (cn, _w) in total.cells.items():
                    if not all(yr in r.cells for r in cand):
                        continue
                    s = sum((r.cells[yr][0].value for r in cand), Decimal(0))
                    tol = rounding_half_step(cn.raw) * len(cand)
                    (ok if abs(s - cn.value) <= tol else bad).append((yr, s))
                if ok and (best is None or len(ok) > len(best[1]) or (len(ok) == len(best[1]) and len(cand) > len(best[0]))):
                    best = (cand, ok, bad)
            if not best or not best[2]:
                continue
            cand, ok, bad = best
            for yr, s in bad:
                cn, w = total.cells[yr]
                mult = SCALES[total.scale]
                ins = [CalcInput(f"{r.label} ({yr})", r.cells[yr][0].value * mult, fmt_crore(r.cells[yr][0].value * mult),
                                 rf.doc.ref(r.line, bbox=_box(r.cells[yr][1]), snippet=f"{r.label}: {r.cells[yr][0].raw}")) for r in cand]
                c = Calc(f"Sum of the {len(cand)} rows above '{total.label}'", ins, s * mult, fmt_crore(s * mult),
                         [f"Printed total: {fmt_crore(cn.value * mult)}",
                          f"Difference: {fmt_crore((cn.value - s) * mult)}",
                          f"The same rows add up correctly for {', '.join(str(y) for y, _ in ok)}"])
                flagged.add((total.line.number, yr))
                out.append({"total": total, "year": yr, "calc": c, "word": w, "page": page,
                            "confidence": 0.95 if len(ok) >= 1 else 0.7})
    return out
