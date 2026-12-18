from decimal import Decimal as D

import openpyxl
import pytest
from finengine import calc
from finengine import numbers as n
from finengine.formulas import Evaluator, ExcelError, Unsupported, irr, npv, relative_pattern
from finengine.llm import Judge
from finengine.readers import read_workbook
from finengine.readers.excel import Workbook
from hypothesis import given
from hypothesis import strategies as st


@pytest.mark.parametrize("raw,val", [
    ("1,23,456.78", "123456.78"), ("(1,234)", "-1234"), ("₹ 4,850", "4850"), ("-", "0"),
    ("Rs. 12.5", "12.5"), ("-45", "-45"), ("12.5%", "12.5"), ("(3.2)%", "-3.2"), ("1,234,567", "1234567")])
def test_parse_cell(raw, val):
    assert n.parse_cell(raw).value == D(val)


@pytest.mark.parametrize("raw", ["abc", "12a", "(12", "2024-25", "", "1.2.3"])
def test_parse_cell_rejects(raw):
    assert n.parse_cell(raw) is None


@pytest.mark.parametrize("word,name", [("cr", "crore"), ("lakhs", "lakh"), ("Lakh Crore", "lakh crore"),
                                       ("bn", "billion"), ("mn", "million"), ("zebra", None)])
def test_scale(word, name):
    assert n.scale_name(word) == name


@given(st.integers(-10**14, 10**14))
def test_indian_grouping_round_trip(i):
    assert n.parse_cell(n.group_indian(D(i), 0)).value == i


def test_group_indian():
    assert n.group_indian(D("12345678.5")) == "1,23,45,678.50"


def test_growth_and_errors():
    assert calc.growth(D(110), D(100)) == D("0.1")
    with pytest.raises(ValueError):
        calc.growth(D(5), D(-5))
    with pytest.raises(ValueError):
        calc.ratio(D(1), D(0))
    assert calc.pct(calc.cagr(D(121), D(100), 2)) == "10.00%"


def _eval(formula, cells=None):
    wb = Workbook("t", ["S"])
    wb.dims["S"] = (50, 50)
    from finengine.readers.excel import Cell
    for (r, c), v in (cells or {}).items():
        wb.cells[("S", r, c)] = Cell("S", r, c, v if isinstance(v, str) and v.startswith("=") else None,
                                     None if isinstance(v, str) and v.startswith("=") else v)
    return Evaluator(wb).formula(formula, "S")


@pytest.mark.parametrize("f,v", [
    ("=1+2*3", "7"), ("=-2^2", "4"), ("=2^3^2", "64"), ("=10%", "0.1"), ("=(1+10%)^2", "1.21"),
    ("=ROUND(2.5,0)", "3"), ("=ROUNDDOWN(-2.7,0)", "-2"), ("=SUM(1,2,3)/2", "3"),
    ("=IF(1>2,1/0,5)", "5"), ("=IFERROR(1/0,9)", "9"), ("=MAX(1,7,3)-MIN(2,9)", "5"),
    ("=10-4-3", "3"), ("=POWER(4,0.5)", "2"), ("=SQRT(81)", "9"), ("=0.1+0.2", "0.3")])
def test_formulas(f, v):
    assert _eval(f) == D(v)


def test_formula_refs_errors():
    cells = {(1, 1): D(5), (2, 1): D(7), (3, 1): "=SUM(A1:A2)", (4, 1): "=A4"}
    assert _eval("=A3*2", cells) == 24
    with pytest.raises(Unsupported):
        _eval("=A4", cells)
    with pytest.raises(ExcelError):
        _eval("=1/A9", cells)
    with pytest.raises(Unsupported):
        _eval("=XLOOKUP(1,2,3)")


def test_npv_irr():
    assert calc.rnd(npv(D("0.1"), [D(110), D(121)])) == 200
    assert calc.rnd(irr([D(-100), D(110)]), 6) == D("0.1")


def test_relative_pattern():
    assert relative_pattern("=B2*$A$1", 3, 2) == relative_pattern("=C2*$A$1", 3, 3)
    assert relative_pattern("=B2*A1", 3, 2) != relative_pattern("=C2*A1", 3, 3)


def test_workbook_floats_become_what_was_typed(tmp_path):
    wb = openpyxl.Workbook()
    wb.active["A1"] = 0.1
    wb.save(tmp_path / "a.xlsx")
    assert read_workbook(tmp_path / "a.xlsx").get("Sheet", 1, 1).value == D("0.1")


class FakeJudge(Judge):
    def __init__(self, reply):
        super().__init__("ollama", "fake", "http://x")
        self.reply = reply

    def _ask(self, prompt):
        return self.reply


def test_ai_quote_must_be_real():
    ps = ["The company commissioned a plant in Pune during the year."]
    assert FakeJudge('{"verdict":"supported","quote":"commissioned a plant in Pune"}').judge("x", ps).label == "supported"
    assert FakeJudge('{"verdict":"supported","quote":"commissioned a plant in Delhi"}').judge("x", ps) is None
    assert FakeJudge("not json").judge("x", ps) is None


def test_ai_is_off_by_default(monkeypatch):
    monkeypatch.delenv("FINENGINE_AI", raising=False)
    assert Judge.from_env() is None


def test_complete_returns_text_or_none():
    assert FakeJudge('{"sql": "select 1"}').complete("x") == '{"sql": "select 1"}'

    class Down(FakeJudge):
        def _ask(self, prompt):
            import httpx
            raise httpx.ConnectError("offline")
    assert Down("").complete("x") is None


def test_digit_font_repair_found_and_validated():
    from finengine.readers.documents import digit_repairs
    full = lambda s: "".join(chr(0x3EC + int(c)) if c.isdigit() else c for c in s)  # noqa: E731  every digit broken
    words = [full(w) for w in ["2024", "2025", "1,546", "8,342", "90,127", "36,618", "45,588"] * 6]
    fix = digit_repairs(words)
    assert fix["ϰ"] == "4" and fix["Ϭ"] == "0" and fix["ϵ"] == "9"
    part = lambda s: "".join(chr(0x3EC + int(c)) if c in "45" else c for c in s)  # noqa: E731  only 4 and 5 broken
    assert digit_repairs([part(w) for w in ["2024", "2025", "1,546"] * 10]) == {}   # cannot be sure: leave alone
    assert digit_repairs(["αβγδ", "2024", "λ"] * 40) == {}


def test_number_fragments_are_joined():
    from finengine.readers.documents import Word, _merge_number_fragments
    row = [Word("TOTAL", 0, 0, 30, 9), Word("1,", 400, 0, 405, 9), Word("59,", 407, 0, 414, 9), Word("629", 416, 0, 430, 9),
           Word("1,", 480, 0, 485, 9), Word("46,", 487, 0, 494, 9), Word("449", 496, 0, 510, 9)]
    assert [w.text for w in _merge_number_fragments(row)] == ["TOTAL", "1,59,629", "1,46,449"]
    assert [w.text for w in _merge_number_fragments([Word("12", 0, 0, 9, 9), Word("34", 40, 0, 49, 9)])] == ["12", "34"]
