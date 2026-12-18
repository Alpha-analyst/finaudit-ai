"""Check what a written analysis says against the report.

Numbers are recalculated from the report in Decimal. Sentences without a number are matched
to the report's own wording; an optional local AI model can give a second opinion, but only
with a quotation that really appears in the report.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

from finengine import calc
from finengine.calc import Calc, CalcInput
from finengine.llm import Judge
from finengine.numbers import (
    CURRENCY_RE,
    NUM_RE,
    SCALE_RE,
    SCALES,
    fmt_crore,
    rounding_half_step,
    scale_name,
    to_decimal,
    trailing_zero_half_step,
)
from finengine.readers.documents import Document
from finengine.source import SourceRef

from ..findings import Finding, Verified
from ..metrics import BY_KEY, METRICS, RATIOS
from ..report import ReportFacts, options_with_ratios, year_of

AMOUNT = re.compile(rf"(?P<cur>{CURRENCY_RE})\s?(?P<num>{NUM_RE})(?:\s*(?P<scale>{SCALE_RE})\b)?"
                    rf"|(?P<num2>{NUM_RE})\s*(?P<scale2>{SCALE_RE})\b", re.I)
PERCENT = re.compile(rf"(?P<num>[-−]?{NUM_RE})\s?(?:%|per\s?cent\b|pc\b)", re.I)
TIMES = re.compile(rf"(?P<num>{NUM_RE})\s?(?:x\b|times\b)", re.I)
YEAR_TOKEN = re.compile(r"\bFY\s?'?\d{2}(?:\d{2})?(?:[-–]\d{2,4})?\b|\b(?:19|20)\d{2}[-–]\d{2}\b|\b(?:19|20)\d{2}\b", re.I)
GROWTH = re.compile(r"\b(grew|grow[ns]?|growth|rose|rise[ns]?|risen|increas\w*|up|jump\w*|surg\w*|climb\w*|expand\w* by|"
                    r"declin\w*|fell|fall\w*|drop\w*|down|decreas\w*|shr[ae]nk\w*|slipp\w*)\b", re.I)
DOWN = re.compile(r"\b(declin\w*|fell|fall\w*|drop\w*|down|decreas\w*|shr[ae]nk\w*|slipp\w*)\b", re.I)
APPROX = re.compile(r"\b(about|around|nearly|approximately|roughly|close to|over|more than|almost|some)\b|~", re.I)
OPINION = re.compile(r"\b(we (?:expect|believe|estimate|forecast|see|think|project|assume)|target price|recommend|"
                     r"outlook|should|could|might|may|likely|potential(?:ly)?|attractive\w*|we rate|upside)\b", re.I)
CUES = re.compile(r"\b(commission\w*|acquir\w*|acquisition|launch\w*|sign\w*|approv\w*|won|award\w*|open\w*|merg\w*|"
                  r"largest|leading|leader|biggest|first|only|highest|lowest|market share|no\.? ?1|number one|record|"
                  r"capacity|plant|factory|subsidiar\w*|order book|patent\w*|rating|upgrad\w*|downgrad\w*|dividend)\b", re.I)
STOP = set("the a an and or of to in for on at by with from as is was were are be been its it this that these those "
           "has have had during year years company company's which who while into over per than also our their".split())


@dataclass
class Mention:
    kind: str                          # amount | percent | times
    start: int
    end: int
    raw: str
    value: Decimal
    scale: str | None = None


def sentences(doc: Document) -> list[tuple[str, int]]:
    out = []
    for ln in doc.lines:
        t = ln.text.strip()
        if not t or t.startswith(("#", ">", "|", "---")):
            continue
        t = re.sub(r"[*_`]{1,3}", "", t).lstrip("-• ").strip()
        for s in re.split(r"(?<=[.!?])\s+(?=[A-Z₹\"'])", t):
            if len(s) > 12:
                out.append((s, ln.number))
    return out


def mentions(s: str) -> list[Mention]:
    taken: list[tuple[int, int]] = []
    out: list[Mention] = []

    def free(a, b):
        return all(b <= x or a >= y for x, y in taken)

    for y in YEAR_TOKEN.finditer(s):
        taken.append(y.span())
    for m in AMOUNT.finditer(s):
        num = m["num"] or m["num2"]
        if not free(*m.span()) or (m["num2"] and not m["scale2"]):
            continue
        scale = scale_name(m["scale"] or m["scale2"]) if (m["scale"] or m["scale2"]) else None
        out.append(Mention("amount", m.start(), m.end(), m.group(0), to_decimal(num), scale))
        taken.append(m.span())
    for m in PERCENT.finditer(s):
        if free(*m.span()):
            out.append(Mention("percent", m.start(), m.end(), m.group(0), to_decimal(m["num"].replace("−", "-"))))
            taken.append(m.span())
    for m in TIMES.finditer(s):
        if free(*m.span()):
            out.append(Mention("times", m.start(), m.end(), m.group(0), to_decimal(m["num"])))
            taken.append(m.span())
    return sorted(out, key=lambda m: m.start)


_METRIC_RES = [(m.key, re.compile(r"\b(?:" + "|".join(m.mention) + r")\b", re.I)) for m in METRICS if m.mention]
_RATIO_RES = [(k, re.compile(r"\b(?:" + p + r")\b", re.I)) for k, (_, p) in RATIOS.items()]


def _last_match(text: str, pats) -> tuple[str, int] | None:
    best = None
    for key, rx in pats:
        for m in rx.finditer(text):
            if best is None or m.end() > best[1] or (m.end() == best[1] and m.start() < best[2]):
                best = (key, m.end(), m.start())
    return (best[0], best[1]) if best else None


def _year_near(s: str, m: Mention, nxt: int, latest: int) -> int:
    after = s[m.end:nxt]
    y = YEAR_TOKEN.search(after)
    if y and (yr := year_of(y.group(0).replace(" ", ""))):
        return yr
    # "up 6% from ₹X", "compared with ₹X": the earlier year's figure
    if re.search(r"\b(?:from|compared (?:with|to)|against|versus|vs\.?|over)\s*$", s[:m.start], re.I):
        before = [year_of(x.group(0).replace(" ", "")) for x in YEAR_TOKEN.finditer(s[:m.start])]
        before = [b for b in before if b]
        return (before[-1] if before else latest) - 1
    before = [year_of(x.group(0).replace(" ", "")) for x in YEAR_TOKEN.finditer(s[:m.start])]
    before = [b for b in before if b]
    if re.search(r"\b(?:last|previous|prior) year\b", after, re.I):
        return latest - 1
    return before[-1] if before else latest


class ClaimChecker:
    def __init__(self, rf: ReportFacts, judge: Judge | None = None):
        self.rf = rf
        self.judge = judge
        self.latest = rf.latest
        self.passages = self._passages()

    # ---------------------------------------------------------------- prose index
    def _passages(self) -> list[tuple[str, SourceRef]]:
        table_lines = {r.line.number for r in self.rf.rows}
        out = []
        for lines in self.rf.doc.page_lines().values():
            prose = [ln for ln in lines if ln.number not in table_lines]
            text = " ".join(ln.text for ln in prose)
            for s in re.split(r"(?<=[.!?])\s+(?=[A-Z])", text):
                if len(s) < 25:
                    continue
                first = next((ln for ln in prose if s[:30] in ln.text or ln.text[:30] in s), prose[0])
                out.append((s.strip(), self.rf.doc.ref(first, snippet=s)))
        return out

    # ---------------------------------------------------------------- entry
    def check(self, doc: Document) -> tuple[list[Finding], list[Verified], list[dict]]:
        findings, verified, skipped = [], [], []
        for s, line in sentences(doc):
            ref = doc.ref(doc.lines[[ln.number for ln in doc.lines].index(line)], snippet=s)
            loc = f"line {line}" if doc.kind != "pdf" else f"page {ref.page}"
            if OPINION.search(s):
                skipped.append({"file": doc.name, "location": loc, "claim": s,
                                "reason": "Opinion or forecast. The report cannot confirm it."})
                continue
            ms = mentions(s)
            handled = False
            subject = None
            for i, m in enumerate(ms):
                nxt = ms[i + 1].start if i + 1 < len(ms) else len(s)
                prev_end = ms[i - 1].end if i else 0
                left = s[prev_end:m.start]
                res = self._one(doc, s, m, left, nxt, subject, ref, loc)
                if res is None:
                    continue
                subject = res[0] or subject
                kind, item = res[1], res[2]
                if kind == "finding":
                    findings.append(item)
                    handled = True
                elif kind == "verified":
                    verified.append(item)
                    handled = True
            if not handled and (CUES.search(s) or any(m.kind != "amount" or m.scale for m in ms)):
                f, v = self._text_claim(doc, s, ref, loc)
                findings += f
                verified += v
        return findings, verified, skipped

    # ---------------------------------------------------------------- numbers
    def _one(self, doc, s, m: Mention, left: str, nxt: int, subject, ref, loc):
        year = _year_near(s, m, nxt, self.latest)
        if m.kind in ("percent", "times"):
            r = _last_match(left, _RATIO_RES) or (_last_match(s[:m.start], _RATIO_RES) if m.kind == "times" else None)
            if r:
                return self._ratio(doc, s, m, r[0], year, ref, loc)
            if m.kind == "percent" and GROWTH.search(left):
                key = (_last_match(s[:m.start], _METRIC_RES) or (subject, 0))[0]
                if key:
                    return self._growth(doc, s, m, key, year, ref, loc)
            return None
        mk = _last_match(left, _METRIC_RES)
        key = mk[0] if mk else subject
        if not key:
            return None
        return self._amount(doc, s, m, key, year, ref, loc)

    def _evidence(self, ref, c: Calc | None):
        return [ref] + ([i.source for i in c.inputs if i.source] if c else [])

    def _amount(self, doc, s, m: Mention, key: str, year: int, ref, loc):
        rf, metric = self.rf, BY_KEY[key]
        opts = rf.options(key, year)
        if not opts:
            return (key, None, None)
        approx = bool(APPROX.search(s[max(0, m.start - 20):m.start]))
        step = trailing_zero_half_step(m.raw) if approx else rounding_half_step(m.raw)
        if metric.kind == "per_share":
            claimed, mult = m.value, Decimal(1)
        elif metric.kind == "count":
            mult = SCALES[m.scale] if m.scale else Decimal(1)
            claimed = m.value * mult
        else:
            if not m.scale:
                return (key, None, None)          # "₹4,850" without crore/lakh cannot be placed
            mult = SCALES[m.scale]
            claimed = m.value * mult
        tol = step * mult + Decimal("1e-9")
        sign = -1 if key == "capex" else 1
        for v, c in opts:
            if abs(abs(claimed) - abs(v)) <= tol and (key == "capex" or (claimed >= 0) == (v >= 0) or v == 0):
                return (key, "verified", Verified(doc.name, loc, s, f"{m.raw} is {metric.name.lower()} for {year}, as reported", self._evidence(ref, c), c))
        v, c = opts[0]
        shown = c.display
        # same digits, different unit?
        if metric.kind == "amount":
            for name, mul in SCALES.items():
                if name != m.scale and abs(m.value * mul - abs(v)) <= step * mul:
                    return (key, "finding", Finding(
                        "claim_unit", "error", f"{metric.name} is stated in {m.scale}, the report says {name}",
                        f"The analysis says {m.raw}. The report shows {shown} on page {c.inputs[0].source.page}, so the "
                        f"number is right but the unit is off by a factor of {calc.rnd(mul / mult, 0) if mul > mult else calc.rnd(mult / mul, 0)}.",
                        doc.name, loc, s, self._evidence(ref, c), 0.92, c))
        # right number, wrong year?
        for y in rf.years:
            if y == year:
                continue
            for v2, c2 in rf.options(key, y):
                if abs(abs(claimed) - abs(v2)) <= tol:
                    return (key, "finding", Finding(
                        "claim_wrong_year", "warning", f"{metric.name} figure is for {y}, not {year}",
                        f"{m.raw} matches the report's {y} figure. For {year} the report shows {shown}.",
                        doc.name, loc, s, self._evidence(ref, c) + [i.source for i in c2.inputs if i.source], 0.8, c))
        diff = claimed - sign * abs(v) if key == "capex" else claimed - v
        c.steps = c.steps + [f"Analysis says: {m.raw}", f"Difference: {fmt_crore(diff) if metric.kind == 'amount' else calc.rnd(diff)}"]
        conf = 0.95 if len(opts) == 1 and opts[0][1].formula.endswith("as reported") else 0.8
        return (key, "finding", Finding(
            "claim_value", "error", f"{metric.name} for {year} differs from the report",
            f"The analysis says {m.raw}. The report shows {shown}" +
            (f" on page {c.inputs[0].source.page}." if c.inputs and c.inputs[0].source and c.inputs[0].source.page else "."),
            doc.name, loc, s, self._evidence(ref, c), conf, c))

    def _growth(self, doc, s, m: Mention, key: str, year: int, ref, loc):
        rf, metric = self.rf, BY_KEY[key]
        cur, prev = rf.options(key, year), rf.options(key, year - 1)
        if not cur or not prev:
            return (key, None, None)
        claimed = m.value if not DOWN.search(s[:m.start]) else -abs(m.value)
        step = rounding_half_step(m.raw) + Decimal("0.0001")
        results = []
        for v1, c1 in cur:
            for v0, c0 in prev:
                try:
                    g = calc.growth(v1, v0)
                except ValueError:
                    continue
                c = Calc(f"({metric.name} {year} − {metric.name} {year - 1}) ÷ {metric.name} {year - 1}",
                         [CalcInput(f"{metric.name} {year}", v1, c1.display, c1.inputs[0].source if c1.inputs else None),
                          CalcInput(f"{metric.name} {year - 1}", v0, c0.display, c0.inputs[0].source if c0.inputs else None)],
                         g, calc.pct(g))
                results.append((g, c))
                if abs(g * 100 - claimed) <= step:
                    return (key, "verified", Verified(doc.name, loc, s, f"{metric.name} growth recalculated: {calc.pct(g)}",
                                                      self._evidence(ref, c), c))
        g, c = results[0]
        c.steps = [f"Analysis says: {m.raw}", f"Recalculated: {calc.pct(g)}",
                   f"Gap: {calc.rnd(claimed - g * 100, 2)} percentage points"]
        return (key, "finding", Finding(
            "claim_growth", "error", f"{metric.name} growth is {calc.pct(g, 1)}, not {m.raw}",
            f"Using the report's figures, {metric.name.lower()} went from {c.inputs[1].display} to {c.inputs[0].display}, "
            f"which is {calc.pct(g)} growth.", doc.name, loc, s, self._evidence(ref, c), 0.95, c))

    def _ratio(self, doc, s, m: Mention, key: str, year: int, ref, loc):
        name = RATIOS[key][0]
        opts = options_with_ratios(self.rf, key, year)
        if not opts:
            return (None, None, None)
        claimed = m.value / 100 if m.kind == "percent" else m.value
        step = rounding_half_step(m.raw) / (100 if m.kind == "percent" else 1) + Decimal("1e-9")
        for v, c in opts:
            if abs(v - claimed) <= step:
                return (None, "verified", Verified(doc.name, loc, s, f"{name} recalculated: {c.display}", self._evidence(ref, c), c))
        shown = " or ".join(dict.fromkeys(c.display for _, c in opts))
        c = opts[0][1]
        c.steps = [f"Analysis says: {m.raw}"] + [f"{cc.formula}: {cc.display}" for _, cc in opts]
        return (None, "finding", Finding(
            "claim_ratio", "error", f"{name} is {shown}, not {m.raw}",
            f"Recalculated from the report using every common definition, {name.lower()} for {year} is {shown}. "
            f"None of them gives {m.raw}.", doc.name, loc, s,
            self._evidence(ref, c) + [i.source for _, cc in opts[1:] for i in cc.inputs if i.source], 0.9, c))

    # ---------------------------------------------------------------- words
    @staticmethod
    def _tokens(s: str) -> set[str]:
        out = set()
        for w in re.findall(r"[A-Za-z][A-Za-z'-]+|\d[\d,]*(?:\.\d+)?", s.lower()):
            w = w.replace(",", "").removesuffix("'s")
            if w in STOP or (len(w) < 3 and not w[0].isdigit()):
                continue
            out.add(w[:-1] if w.endswith("s") and len(w) > 4 else w)
        return out

    @staticmethod
    def _caps(s: str) -> set[str]:
        words = re.findall(r"(?<![.!?]\s)(?<!^)\b[A-Z][a-z]{2,}\b", s)
        return {w for w in words if w.lower() not in STOP}

    def _text_claim(self, doc, s, ref, loc):
        toks = self._tokens(s)
        if len(toks) < 3:
            return [], []
        nums = {t for t in toks if t[0].isdigit()}
        best, best_score = None, 0.0
        for p, pref in self.passages:
            pt = self._tokens(p)
            score = len(toks & pt) / len(toks)
            if score > best_score:
                best, best_score = (p, pref, pt), score
        company = {w for w in self._caps(self.rf.doc.lines[0].text if self.rf.doc.lines else "")}
        if best:
            p, pref, pt = best
            claim_caps = self._caps(s) - company - {"India", "Indian"}
            pass_caps = self._caps(p)
            missing = {c for c in claim_caps if c.lower() not in pt and c.lower()[:-1] not in pt}
            nums_ok = nums <= pt
            if best_score >= 0.35 and missing and (pass_caps - claim_caps):
                return [Finding("claim_contradicted", "error", "The report says something different",
                                f"The closest passage in the report (page {pref.page}) does not mention "
                                f"{', '.join(sorted(missing))}. It says: \"{p[:240]}\"",
                                doc.name, loc, s, [ref, pref], 0.72)], []
            if best_score >= 0.5 and nums_ok and not missing:
                return [], [Verified(doc.name, loc, s, f"Matches the report's wording on page {pref.page}", [ref, pref])]
        if self.judge:
            ranked = sorted(self.passages, key=lambda pp: -len(toks & self._tokens(pp[0])))[:4]
            v = self.judge.judge(s, [p for p, _ in ranked])
            if v and v.label == "supported":
                return [], [Verified(doc.name, loc, s, f"Local AI ({v.model}) found it on page {ranked[v.passage][1].page}: "
                                     f"\"{v.quote}\"", [ref, ranked[v.passage][1]])]
            if v and v.label == "contradicted":
                return [Finding("claim_contradicted", "error", "The report says something different",
                                f"Local AI ({v.model}) quoted page {ranked[v.passage][1].page}: \"{v.quote}\"",
                                doc.name, loc, s, [ref, ranked[v.passage][1]], 0.65)], []
        if not CUES.search(s) and not nums:
            return [], []
        return [Finding("claim_unsupported", "warning", "Not supported by the report",
                        "FinAudit found nothing in the annual report that backs this statement. It may come from another "
                        "source; if so, the analysis should cite it.", doc.name, loc, s,
                        [ref] + ([best[1]] if best else []), 0.6)], []
