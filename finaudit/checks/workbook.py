"""Check a valuation workbook: its own arithmetic, its structure, and its inputs against the report."""
from __future__ import annotations

import re
from collections import Counter
from decimal import Decimal

from finengine import calc
from finengine.calc import Calc, CalcInput
from finengine.formulas import Evaluator, ExcelError, Unsupported, parse_ref, relative_pattern
from finengine.numbers import SCALES, fmt_crore, group_indian, scale_name
from finengine.readers.excel import Cell, Workbook
from finengine.source import SourceRef

from ..findings import Finding
from ..report import ReportFacts, year_of

ROLES = {
    "wacc": r"\bwacc\b|discount rate|cost of capital",
    "tg": r"terminal growth|perpetu(?:al|ity) growth|long[- ]term growth",
    "net_debt": r"net debt",
    "shares": r"shares outstanding|number of shares|share count|diluted shares",
    "ev": r"^enterprise value|^\s*ev\b",
    "equity": r"^equity value",
    "per_share": r"(?:value|price) per share|per share value|intrinsic value",
    "tv": r"^terminal value",
    "fcf": r"free cash flow|^fcff?\b|unlevered",
    "df": r"discount factor",
    "period": r"^period|discount period|^year number|^t$",
    "revenue": r"revenue|net sales|^sales",
    "borrowings": r"(?:total )?borrowings|(?:total |gross )?debt\b",
    "cash": r"^cash",
}
REPORT_KEY = {"revenue": "revenue", "shares": "shares", "net_debt": "net_debt", "borrowings": "borrowings", "cash": "cash"}


class ModelChecker:
    def __init__(self, wb: Workbook, rf: ReportFacts | None):
        self.wb, self.rf = wb, rf
        self.ev = Evaluator(wb)
        self.scale = self._scale()
        self.findings: list[Finding] = []
        self.not_checked: list[str] = []

    # ---------------------------------------------------------------- helpers
    def _scale(self) -> str:
        words = Counter()
        for c in self.wb.cells.values():
            if isinstance(c.value, str):
                m = re.search(r"(?:₹|rs\.?|inr)\s*(?:in\s+)?(crores?|lakhs?|millions?|mn|cr)\b|in\s+(crores?|lakhs?|millions?)\b",
                              c.value, re.I)
                if m:
                    words[scale_name(m[1] or m[2])] += 1
        return words.most_common(1)[0][0] if words else "crore"

    def val(self, c: Cell):
        try:
            return self.ev.cell(c.sheet, c.row, c.col)
        except (ExcelError, Unsupported):
            return None

    def ref(self, c: Cell) -> SourceRef:
        return self.wb.ref(c)

    def source_cell(self, c: Cell) -> Cell:
        """Follow '=Inputs!B4' style links to the cell where the number is typed."""
        seen = 0
        while c.formula and seen < 10:
            m = re.fullmatch(r"=\s*((?:'[^']+'|[A-Za-z0-9_ ]+)!)?\$?[A-Z]{1,3}\$?\d+", c.formula)
            if not m:
                break
            s, r1, c1, _, _ = parse_ref(c.formula[1:], c.sheet)
            nxt = self.wb.get(s, r1, c1)
            if not nxt:
                break
            c, seen = nxt, seen + 1
        return c

    def roles(self) -> dict[str, list[tuple[str, int, str]]]:
        out: dict[str, list] = {}
        for sheet in self.wb.sheets:
            for r in range(1, self.wb.dims[sheet][0] + 1):
                lbl = self.wb.label(sheet, r)
                if not lbl:
                    continue
                low = lbl.lower().replace("less:", "").replace("add:", "").strip()
                for role, pat in ROLES.items():
                    if re.search(pat, low):
                        out.setdefault(role, []).append((sheet, r, lbl))
        return out

    def single(self, role: str) -> Cell | None:
        """The value cell of a one-number row such as 'WACC  11.5%'."""
        for sheet, r, _ in self.roles.get(role, []):
            nums = [c for c in self.wb.row_cells(sheet, r) if c.formula or isinstance(c.value, Decimal)]
            if len(nums) == 1:
                return nums[0]
        return None

    def series(self, role: str) -> list[Cell]:
        for sheet, r, _ in self.roles.get(role, []):
            nums = [c for c in self.wb.row_cells(sheet, r) if c.formula or isinstance(c.value, Decimal)]
            if len(nums) >= 3:
                return nums
        return []

    def year_columns(self, sheet: str) -> dict[int, int]:
        """column -> fiscal year, from a header row like FY2025A | FY2026E."""
        for r in range(1, min(self.wb.dims[sheet][0], 12) + 1):
            cols = {}
            for c in self.wb.row_cells(sheet, r):
                if isinstance(c.value, str):
                    y = year_of(re.sub(r"[AEFPaefp]$", "", c.value.strip()))
                    if y:
                        cols[c.col] = y
                elif isinstance(c.value, Decimal) and 1990 <= c.value <= 2100 and c.value == int(c.value):
                    cols[c.col] = int(c.value)
            if len(cols) >= 3:
                return cols
        return {}

    def add(self, check, severity, title, detail, c: Cell, conf, calc_=None, extra=None):
        shown = c.formula or (group_indian(c.value) if isinstance(c.value, Decimal) else str(c.value))
        lbl = self.wb.label(c.sheet, c.row, c.col)
        self.findings.append(Finding(check, severity, title, detail, self.wb.name, c.addr,
                                     f"{lbl}: {shown}" if lbl else shown, [self.ref(c)] + (extra or []), conf, calc_))

    # ---------------------------------------------------------------- checks
    def run(self) -> list[Finding]:
        self.roles = self.roles()
        self.check_structure()
        self.check_saved_values()
        self.check_inputs()
        self.check_valuation()
        return self.findings

    def check_structure(self):
        for sheet in self.wb.sheets:
            rows, cols = self.wb.dims[sheet]
            for r in range(1, rows + 1):
                cells = [c for c in self.wb.row_cells(sheet, r) if c.formula or isinstance(c.value, Decimal)]
                fcells = [c for c in cells if c.formula]
                if len(fcells) < 3:
                    continue
                pats = {c.col: relative_pattern(c.formula, c.row, c.col) for c in fcells}
                common, n = Counter(pats.values()).most_common(1)[0]
                if n < 3 or n < 0.6 * len(fcells):
                    continue
                cols_common = sorted(k for k, p in pats.items() if p == common)
                lo, hi = cols_common[0], cols_common[-1]
                label = self.wb.label(sheet, r) or f"row {r}"
                for c in fcells:
                    if pats[c.col] != common and c.col > lo - 1 and c.col != min(pats):
                        exp_cell = self.wb.get(sheet, r, cols_common[0])
                        self.add("inconsistent_formula", "warning", f"{c.addr} is calculated differently from the rest of '{label}'",
                                 f"{c.addr} has {c.formula} while {n} other cells in the row follow the pattern of "
                                 f"{exp_cell.addr} ({exp_cell.formula}). A copied formula probably points at the wrong cell.",
                                 c, 0.85)
                for c in cells:
                    if not c.formula and lo < c.col <= hi + 1 and (c.col < hi or n >= 4):
                        left = self.wb.get(sheet, r, c.col - 1)
                        right = self.wb.get(sheet, r, c.col + 1)
                        if left and left.formula and (c.col > hi or (right and right.formula)):
                            self.add("hardcoded", "warning", f"{c.addr} is a typed number in a calculated row",
                                     f"Every other cell in '{label}' is a formula, but {c.addr} holds the typed value "
                                     f"{group_indian(c.value)}. It will not update when the inputs change.", c, 0.88)

    def check_saved_values(self):
        for c in list(self.wb.cells.values()):
            if not c.formula:
                continue
            if isinstance(c.value, str) and c.value.startswith("#"):
                self.add("excel_error", "error", f"{c.addr} shows {c.value}", f"The formula {c.formula} returns {c.value}.", c, 0.97)
                continue
            try:
                v = self.ev.cell(c.sheet, c.row, c.col)
            except ExcelError as e:
                self.add("excel_error", "error", f"{c.addr} evaluates to {e}", f"The formula {c.formula} returns {e}.", c, 0.9)
                continue
            except Unsupported as e:
                self.not_checked.append(f"{c.addr}: {e}")
                continue
            if isinstance(c.value, Decimal) and isinstance(v, Decimal):
                if abs(v - c.value) > max(abs(v), Decimal(1)) * Decimal("1e-7"):
                    cc = Calc(f"Recalculated {c.formula}", [], v, group_indian(v),
                              [f"Value saved in the file: {group_indian(c.value)}", f"Recalculated: {group_indian(v)}"])
                    self.add("stale_value", "error", f"{c.addr} shows {group_indian(c.value)} but its formula gives {group_indian(v)}",
                             "The saved result does not match the formula. The file was probably edited without "
                             "recalculating, or the value was pasted over. Anyone reading the saved file sees a wrong number.",
                             c, 0.9, cc)

    def check_inputs(self):
        rf = self.rf
        if not rf or not rf.latest:
            return
        y = rf.latest
        mult = SCALES[self.scale]
        targets: list[tuple[str, Cell]] = []
        for role in ("revenue", "shares", "net_debt", "borrowings", "cash"):
            cell = self.single(role)
            if role == "revenue" and not cell:
                ser = self.series("revenue")
                years = self.year_columns(ser[0].sheet) if ser else {}
                cell = next((c for c in ser if years.get(c.col) == y), None)
            if cell:
                targets.append((role, cell))
        done = set()
        for role, cell in targets:
            src = self.source_cell(cell)
            if src.addr in done:
                continue
            done.add(src.addr)
            v = self.val(cell)
            if not isinstance(v, Decimal):
                continue
            opts = rf.options(REPORT_KEY[role], y)
            if not opts:
                continue
            lbl = self.wb.label(cell.sheet, cell.row)
            lscale = re.search(r"\b(crores?|lakhs?|millions?|mn|cr)\b", lbl, re.I)
            m = SCALES[scale_name(lscale[1])] if lscale else (mult if role != "shares" else None)
            candidates = [m] if m else [SCALES["crore"], SCALES["lakh"], SCALES["million"], Decimal(1)]
            ok = False
            for mm in candidates:
                for rv, _c in opts:
                    if abs(v * mm - rv) <= max(abs(rv) * Decimal("0.0005"), Decimal("0.005") * mm):
                        ok = True
            if ok:
                continue
            rv, c = opts[0]
            mm = candidates[0]
            shown = c.display
            note = ""
            a, b = re.sub(r"\D", "", f"{v:.2f}"), re.sub(r"\D", "", f"{rv / mm:.2f}")
            if sorted(a) == sorted(b) and a != b:
                note = " The digits are the same but in a different order, which suggests a typing slip."
            cc = Calc(f"Compare {src.addr} with the report", [CalcInput(lbl, v * mm, fmt_crore(v * mm) if role != "shares" else f"{group_indian(v)} crore", self.ref(src))] + c.inputs,
                      v * mm - rv, fmt_crore(v * mm - rv) if role != "shares" else f"{group_indian((v * mm - rv) / SCALES['crore'])} crore shares",
                      [f"Model: {group_indian(v)}", f"Report: {shown}"])
            short = re.sub(r"\s*\(.*?\)", "", lbl).strip()
            self.add("input_vs_report", "error", f"{short} in the model differs from the report",
                     f"{src.addr} uses {group_indian(v)}, but the report shows {shown} for {y}.{note} Every value that "
                     "depends on this cell is affected.", src, 0.93, cc, [i.source for i in c.inputs if i.source])

    def check_valuation(self):
        wacc_c, tg_c = self.single("wacc"), self.single("tg")
        wacc = self.val(wacc_c) if wacc_c else None
        tg = self.val(tg_c) if tg_c else None
        if isinstance(wacc, Decimal) and isinstance(tg, Decimal):
            if tg >= wacc:
                self.add("growth_assumption", "error", "Terminal growth is not below the discount rate",
                         f"Terminal growth {calc.pct(tg)} must be lower than WACC {calc.pct(wacc)}, or the terminal value "
                         "formula gives a meaningless or negative number.", tg_c, 0.97)
            elif tg > Decimal("0.08"):
                self.add("growth_assumption", "warning", f"Terminal growth of {calc.pct(tg)} is high",
                         "A growth rate above about 8% forever assumes the company outgrows the Indian economy indefinitely. "
                         "Most analysts use 4% to 6%.", tg_c, 0.6)
        fcf = self.series("fcf")
        dfs = self.series("df")
        period = self.series("period")
        # discount factors
        if isinstance(wacc, Decimal) and dfs:
            pmap = {c.col: self.val(c) for c in period}
            for i, c in enumerate(dfs):
                v = self.val(c)
                t = pmap.get(c.col, Decimal(i + 1))
                if not isinstance(v, Decimal) or not isinstance(t, Decimal):
                    continue
                exp = [1 / (1 + wacc) ** t, 1 / (1 + wacc) ** (t - Decimal("0.5"))]
                if all(abs(v - e) > Decimal("1e-6") for e in exp):
                    cc = Calc("1 ÷ (1 + WACC) ^ period", [CalcInput("WACC", wacc, calc.pct(wacc), self.ref(wacc_c)),
                              CalcInput("period", t, str(t))], exp[0], str(calc.rnd(exp[0], 4)),
                              [f"Model has {calc.rnd(v, 4)}"])
                    self.add("discount_factor", "error", f"Discount factor in {c.addr} is wrong for period {t}",
                             f"With WACC {calc.pct(wacc)}, period {t} should be discounted by {calc.rnd(exp[0], 4)} "
                             f"(or {calc.rnd(exp[1], 4)} mid-year). The model uses {calc.rnd(v, 4)}.", c, 0.85, cc)
        # terminal value
        tv_c = self.single("tv")
        if tv_c and fcf and isinstance(wacc, Decimal) and isinstance(tg, Decimal) and wacc > tg:
            tv = self.val(tv_c)
            fl = [(c, self.val(c)) for c in fcf]
            last_c, last = fl[-1]
            if isinstance(tv, Decimal) and isinstance(last, Decimal):
                exp = last * (1 + tg) / (wacc - tg)
                if abs(tv - exp) > abs(exp) * Decimal("1e-6"):
                    used = next((c for c, v in fl if isinstance(v, Decimal) and abs(v * (1 + tg) / (wacc - tg) - tv) <= abs(tv) * Decimal("1e-6")), None)
                    yrs = self.year_columns(last_c.sheet)
                    why = (f"It is built on {used.addr}" + (f" ({yrs[used.col]})" if used.col in yrs else "") +
                           f" instead of the final year's cash flow in {last_c.addr}" + (f" ({yrs[last_c.col]})" if last_c.col in yrs else "") + "."
                           if used else "It does not match the standard Gordon growth formula.")
                    cc = Calc("Final-year free cash flow × (1 + g) ÷ (WACC − g)",
                              [CalcInput(f"Free cash flow {last_c.addr}", last, group_indian(last), self.ref(last_c)),
                               CalcInput("Terminal growth g", tg, calc.pct(tg), self.ref(tg_c)),
                               CalcInput("WACC", wacc, calc.pct(wacc), self.ref(wacc_c))], exp, group_indian(exp),
                              [f"Model has {group_indian(tv)}", f"Difference: {group_indian(tv - exp)}"])
                    self.add("terminal_value", "error", "Terminal value uses the wrong cash flow" if used else "Terminal value is miscalculated",
                             why, tv_c, 0.9 if used else 0.75, cc, [self.ref(last_c)])
        # EV to equity to per share
        ev_c, nd_c, eq_c, sh_c, ps_c = (self.single(r) for r in ("ev", "net_debt", "equity", "shares", "per_share"))
        if ev_c and nd_c and eq_c:
            ev, nd, eq = self.val(ev_c), self.val(nd_c), self.val(eq_c)
            if all(isinstance(x, Decimal) for x in (ev, nd, eq)):
                exp = ev - nd
                if abs(eq - exp) > max(abs(exp), Decimal(1)) * Decimal("1e-6"):
                    added = abs(eq - (ev + nd)) <= max(abs(eq), Decimal(1)) * Decimal("1e-6")
                    cc = Calc("Enterprise value − net debt", [CalcInput("Enterprise value", ev, group_indian(ev), self.ref(ev_c)),
                              CalcInput("Net debt", nd, group_indian(nd), self.ref(nd_c))], exp, group_indian(exp),
                              [f"Model has {group_indian(eq)}", f"Overstated by {group_indian(eq - exp)}"])
                    self.add("equity_bridge", "error",
                             "Net debt is added to enterprise value instead of subtracted" if added else "Equity value does not follow from enterprise value",
                             f"Equity value should be enterprise value minus net debt: {group_indian(ev)} − {group_indian(nd)} = "
                             f"{group_indian(exp)}. The model shows {group_indian(eq)}.", eq_c, 0.93 if added else 0.75, cc)
        if eq_c and sh_c and ps_c:
            eq, sh, ps = self.val(eq_c), self.val(sh_c), self.val(ps_c)
            if all(isinstance(x, Decimal) for x in (eq, sh, ps)) and sh:
                exp = eq / sh
                if abs(ps - exp) > max(abs(exp), Decimal(1)) * Decimal("1e-6"):
                    cc = Calc("Equity value ÷ shares outstanding", [CalcInput("Equity value", eq, group_indian(eq), self.ref(eq_c)),
                              CalcInput("Shares", sh, group_indian(sh), self.ref(sh_c))], exp, group_indian(exp))
                    self.add("per_share", "error", "Value per share does not equal equity value ÷ shares",
                             f"{group_indian(eq)} ÷ {group_indian(sh)} = {group_indian(exp)}; the model shows {group_indian(ps)}.",
                             ps_c, 0.85, cc)


def run(wb: Workbook, rf: ReportFacts | None) -> tuple[list[Finding], list[str]]:
    mc = ModelChecker(wb, rf)
    return mc.run(), mc.not_checked
