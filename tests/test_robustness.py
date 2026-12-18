"""Inputs the checker was not tuned on: random statements, other layouts, broken files."""
import random
from decimal import Decimal as D
from pathlib import Path

import openpyxl
import pymupdf
import pytest
from finengine.readers import read_document
from finengine.readers.documents import ReadError
from reportlab.pdfgen import canvas

from finaudit.audit import run_audit
from finaudit.checks.claims import ClaimChecker
from finaudit.report import extract

HEADERS = {"fy": ("FY2025", "FY2024"), "dash": ("2024-25", "2023-24"), "march": ("31 March 2025", "31 March 2024"),
           "us": ("March 31, 2025", "March 31, 2024")}
UNITS = {"crore": "(Rs. in crore)", "lakh": "(Rs. in lakhs)", "million": "(INR million)"}


def fmt(v: D, comma_style: str) -> str:
    s = f"{abs(v):,.2f}"
    if comma_style == "indian":
        w, f = f"{abs(v):.2f}".split(".")
        if len(w) > 3:
            h, t = w[:-3], w[-3:]
            parts = []
            while len(h) > 2:
                parts.insert(0, h[-2:])
                h = h[:-2]
            parts = ([h] if h else []) + parts
            w = ",".join(parts + [t])
        s = f"{w}.{f}"
    return f"({s})" if v < 0 else s


def build(path: Path, rng: random.Random, plant: bool):
    header = rng.choice(list(HEADERS))
    unit = rng.choice(list(UNITS))
    style = rng.choice(["indian", "western"])
    note_col = rng.random() < 0.5
    names = ["Cost of materials consumed", "Employee benefits expense", "Finance costs",
             "Depreciation and amortisation expense", "Other expenses"][: rng.randint(3, 5)]
    cur = {n: D(rng.randint(1000, 900000)) / 100 for n in names}
    prv = {n: D(rng.randint(1000, 900000)) / 100 for n in names}
    rev = (D(rng.randint(100000, 9000000)) / 100, D(rng.randint(100000, 9000000)) / 100)
    tot = (sum(cur.values()), sum(prv.values()))
    col = rng.randint(0, 1)
    printed = list(tot)
    if plant:
        printed[col] += D(rng.choice([9, 90, 100, -10, -900])) / (100 if rng.random() < 0.5 else 1)
    c = canvas.Canvas(str(path))
    y = 780
    c.setFont("Helvetica-Bold", 12)
    c.drawString(50, y, "Statement of Profit and Loss (SYNTHETIC)")
    y -= 20
    c.setFont("Helvetica", 9)
    c.drawRightString(555, y, UNITS[unit])
    y -= 20
    c.drawString(50, y, "Particulars")
    if note_col:
        c.drawString(320, y, "Note")
    c.drawRightString(450, y, HEADERS[header][0])
    c.drawRightString(540, y, HEADERS[header][1])
    y -= 20
    rows = [("Revenue from operations", rev[0], rev[1])] + [(n, cur[n], prv[n]) for n in names] + \
           [("Total expenses", printed[0], printed[1])]
    for i, (lbl, a, b) in enumerate(rows):
        c.drawString(50, y, lbl)
        if note_col:
            c.drawString(324, y, str(i + 10))
        c.drawRightString(450, y, fmt(a, style))
        c.drawRightString(540, y, fmt(b, style))
        y -= 16
    c.save()
    return {"unit": unit, "rev": rev, "col_year": 2025 - col}


# Differences within rounding (e.g. 0.01 across three rows) are deliberately not reported.
@pytest.mark.parametrize("seed", range(80))
def test_random_statements(tmp_path, seed):
    rng = random.Random(seed)
    plant = seed % 2 == 0
    p = tmp_path / "r.pdf"
    meta = build(p, rng, plant)
    r = run_audit(p, [])
    rf = r.rf
    from finengine.numbers import SCALES
    assert rf.get("revenue", 2025).value == meta["rev"][0] * SCALES[meta["unit"]]
    assert rf.get("revenue", 2024).value == meta["rev"][1] * SCALES[meta["unit"]]
    flagged = [f for f in r.findings if f.check == "report_arithmetic"]
    if plant:
        assert len(flagged) == 1 and str(meta["col_year"]) in flagged[0].title
    else:
        assert not flagged


def test_scanned_pdf_is_refused_with_a_reason(tmp_path):
    p = tmp_path / "scan.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.draw_rect(pymupdf.Rect(50, 50, 300, 300), fill=(0.8, 0.8, 0.8))
    doc.save(p)
    with pytest.raises(ReadError, match="scanned"):
        read_document(p)


def test_password_pdf_is_refused(tmp_path):
    p = tmp_path / "locked.pdf"
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "secret")
    doc.save(p, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="x", owner_pw="y")
    with pytest.raises(ReadError, match="password"):
        read_document(p)


def test_report_must_be_pdf(tmp_path, samples):
    with pytest.raises(ReadError):
        run_audit(samples / "meghna_ai_note_clean.md", [])


@pytest.fixture(scope="module")
def checker(samples):
    return ClaimChecker(extract(read_document(samples / "meghna_annual_report.pdf")))


def _check(checker, tmp_path, text):
    p = tmp_path / "n.md"
    p.write_text(text, encoding="utf-8")
    f, v, s = checker.check(read_document(p))
    return f, v, s


@pytest.mark.parametrize("text,ok", [
    ("Revenue from operations was about ₹4,850 crore in FY2025.", True),
    ("Revenue was Rs 4,850.2 crore.", True),
    ("Revenue was ₹48,502 million.", True),
    ("Net profit was ₹381.20 crore in FY2024.", True),
    ("Net profit was ₹381.20 crore in FY2025.", False),
    ("Profit after tax increased 41.8% to ₹540.70 crore.", True),
    ("Total assets were ₹5,000.00 crore.", True),
    ("Cash fell to ₹215.40 crore.", False),
    ("Effective tax rate was 25.2%.", True),
    ("Net profit margin stood at 11.1%.", True),
    ("Return on equity was 18.4%.", True),
])
def test_claim_variants(checker, tmp_path, text, ok):
    f, v, s = _check(checker, tmp_path, text)
    assert (not f) == ok, [x.title for x in f]
    if ok:
        assert v


def test_wrong_year_is_named(checker, tmp_path):
    f, v, s = _check(checker, tmp_path, "Net profit was ₹381.20 crore in FY2025.")
    assert f[0].check == "claim_wrong_year" and "2024" in f[0].title


def test_decline_is_checked_with_its_sign(checker, tmp_path):
    f, v, s = _check(checker, tmp_path, "Capital work-in-progress declined 61.2% during the year.")
    assert v and not f
    f, v, s = _check(checker, tmp_path, "Capital work-in-progress rose 61.2% during the year.")
    assert f and f[0].check == "claim_growth"


def test_workbook_problems(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Val"
    rows = [("WACC", 0.10), ("Terminal growth rate", 0.12), ("Margin", "=1/0")]
    for i, (a, b) in enumerate(rows, 1):
        ws.cell(i, 1, a)
        ws.cell(i, 2, b)
    wb.save(tmp_path / "m.xlsx")
    from finengine.readers import read_workbook

    from finaudit.checks.workbook import run
    f, _ = run(read_workbook(tmp_path / "m.xlsx"), None)
    checks = {x.check for x in f}
    assert {"growth_assumption", "excel_error"} <= checks
