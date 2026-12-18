"""Build the SYNTHETIC test files and their answer key.

Everything here is invented: "Meghna Polymers Ltd" is a fictional company. Every file says
so on its face. The error versions carry planted mistakes listed in answer_key.json; the clean
versions should produce no errors or warnings at all.

Run: python samples/make_samples.py   (writes into samples/)
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from decimal import Decimal as D
from pathlib import Path

import openpyxl
from openpyxl.styles import Font
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

OUT = Path(__file__).parent
COMPANY = "Meghna Polymers Limited"
BANNER = "SYNTHETIC TEST DOCUMENT: fictional company, invented figures, made to test FinAudit AI. Not real financial data."


def inr(v: D | str) -> str:
    v = D(str(v))
    neg = v < 0
    whole, frac = f"{abs(v):.2f}".split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        parts.insert(0, head) if head else None
        whole = ",".join(parts + [tail])
    s = f"{whole}.{frac}"
    return f"({s})" if neg else s


PL = [  # label, note, FY2025, FY2024, bold
    ("Revenue from operations", "18", "4850.20", "4112.60", False),
    ("Other income", "19", "62.40", "48.10", False),
    ("Total income", "", "4912.60", "4160.70", True),
    ("Expenses", None, None, None, True),
    ("Cost of materials consumed", "20", "2910.10", "2520.30", False),
    ("Employee benefits expense", "21", "388.00", "342.50", False),
    ("Finance costs", "22", "96.30", "88.20", False),
    ("Depreciation and amortisation expense", "3", "182.40", "160.10", False),
    ("Other expenses", "23", "612.90", "540.00", False),
    ("Total expenses", "", "4189.70", "3651.10", True),
    ("Profit before tax", "", "722.90", "509.60", True),
    ("Tax expense", "24", "182.20", "128.40", False),
    ("Profit for the year", "", "540.70", "381.20", True),
]
EPS = ("Basic", "25", "27.04", "19.06")
BS = [
    ("ASSETS", None, None, None, True),
    ("Property, plant and equipment", "3", "2640.00", "2180.00", False),
    ("Capital work-in-progress", "3", "120.50", "310.40", False),
    ("Other non-current assets", "4", "210.30", "190.20", False),
    ("Total non-current assets", "", "2970.80", "2680.60", True),
    ("Inventories", "5", "720.40", "610.80", False),
    ("Trade receivables", "6", "815.60", "690.30", False),
    ("Cash and cash equivalents", "7", "342.80", "215.40", False),
    ("Other current assets", "8", "150.40", "133.70", False),
    ("Total current assets", "", "2029.20", "1650.20", True),
    ("Total assets", "", "5000.00", "4330.80", True),
    ("EQUITY AND LIABILITIES", None, None, None, True),
    ("Equity share capital", "9", "200.00", "200.00", False),
    ("Other equity", "10", "2950.30", "2529.60", False),
    ("Total equity", "", "3150.30", "2729.60", True),
    ("Non-current borrowings", "11", "780.00", "820.00", False),
    ("Other non-current liabilities", "12", "95.20", "88.40", False),
    ("Current borrowings", "11", "210.00", "160.00", False),
    ("Trade payables", "13", "612.30", "405.90", False),
    ("Other current liabilities", "14", "152.20", "126.90", False),
    ("Total equity and liabilities", "", "5000.00", "4330.80", True),
]
CF = [
    ("Net cash from operating activities", "", "742.10", "598.30", True),
    ("Purchase of property, plant and equipment", "", "-618.40", "-540.20", False),
    ("Net cash used in investing activities", "", "-602.70", "-531.80", True),
    ("Net cash used in financing activities", "", "-12.00", "-24.40", True),
    ("Net increase in cash and cash equivalents", "", "127.40", "42.10", True),
    ("Cash and cash equivalents at the beginning of the year", "", "215.40", "173.30", False),
    ("Cash and cash equivalents at the end of the year", "", "342.80", "215.40", False),
]
MDA = [
    "Directors' Report and Management Discussion and Analysis",
    "",
    "Your Directors present the annual report of Meghna Polymers Limited for the financial year ended",
    "31 March 2025 (FY2025).",
    "",
    "Revenue from operations rose to Rs. 4,850.20 crore in FY2025 from Rs. 4,112.60 crore in FY2024,",
    "driven by higher volumes in engineering polymers and better realisations in exports.",
    "Exports accounted for 38% of revenue from operations during the year.",
    "",
    "During the year, the Company commissioned its new manufacturing plant at Dahej, Gujarat, adding",
    "1,20,000 tonnes per annum of capacity. The plant was funded from internal accruals and term loans.",
    "",
    "Profit for the year was Rs. 540.70 crore against Rs. 381.20 crore in the previous year.",
    "The Board has recommended a final dividend of Rs. 6 per equity share of Rs. 10 each.",
    "",
    "The Company holds a 14% share of the domestic engineering polymers market, according to its own estimates.",
    "Raw material prices remained volatile through the year, and the Company hedged part of its",
    "naphtha-linked inputs. Employee strength stood at 2,140 at the end of the year.",
]


def _footer(c: canvas.Canvas, page: int):
    c.setFont("Helvetica-Oblique", 7.5)
    c.setFillGray(0.35)
    c.drawString(40, 28, BANNER)
    c.drawRightString(555, 28, f"Page {page}")
    c.setFillGray(0)


def _table(c, y, title, subtitle, rows, *, wrong=None):
    c.setFont("Helvetica-Bold", 13)
    c.drawString(50, y, title)
    y -= 18
    c.setFont("Helvetica", 9)
    c.drawString(50, y, subtitle)
    c.drawRightString(555, y, "(Rs. in crore)")
    y -= 22
    c.setFont("Helvetica-Bold", 9)
    c.drawString(50, y, "Particulars")
    c.drawString(330, y, "Note")
    c.drawRightString(450, y, "FY2025")
    c.drawRightString(540, y, "FY2024")
    y -= 6
    c.line(50, y, 555, y)
    y -= 16
    for label, note, a, b, bold in rows:
        if wrong and label == wrong[0]:
            a = wrong[1]
        c.setFont("Helvetica-Bold" if bold else "Helvetica", 9)
        c.drawString(50 if bold else 60, y, label)
        if note:
            c.drawString(334, y, note)
        if a is not None:
            c.drawRightString(450, y, inr(a))
            c.drawRightString(540, y, inr(b))
        y -= 17
    return y


def make_report(path: Path, wrong_total_expenses: bool):
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setTitle(f"{COMPANY} Annual Report FY2025 (SYNTHETIC)")
    # 1 cover
    c.setFont("Helvetica-Bold", 26)
    c.drawString(50, 640, COMPANY)
    c.setFont("Helvetica", 15)
    c.drawString(50, 610, "Annual Report 2024-25")
    c.setFont("Helvetica-Bold", 12)
    c.setFillColorRGB(0.75, 0.1, 0.1)
    c.drawString(50, 560, "SYNTHETIC TEST DOCUMENT. This company does not exist.")
    c.setFillGray(0)
    c.setFont("Helvetica", 10)
    for i, t in enumerate(["Every figure in this report was invented to test FinAudit AI.",
                           "Do not use it for any investment or business decision."]):
        c.drawString(50, 540 - 15 * i, t)
    _footer(c, 1)
    c.showPage()
    # 2 MD&A prose
    y = 780
    for i, t in enumerate(MDA):
        c.setFont("Helvetica-Bold" if i == 0 else "Helvetica", 13 if i == 0 else 10)
        c.drawString(50, y, t)
        y -= 16 if i else 22
    _footer(c, 2)
    c.showPage()
    # 3 P&L
    y = _table(c, 790, "Standalone Statement of Profit and Loss", "for the year ended 31 March 2025", PL,
               wrong=("Total expenses", "4198.70") if wrong_total_expenses else None)
    y -= 8
    c.setFont("Helvetica-Bold", 9)
    c.drawString(50, y, "Earnings per equity share of Rs. 10 each (in Rs.)")
    y -= 17
    c.setFont("Helvetica", 9)
    c.drawString(60, y, EPS[0])
    c.drawString(334, y, EPS[1])
    c.drawRightString(450, y, EPS[2])
    c.drawRightString(540, y, EPS[3])
    _footer(c, 3)
    c.showPage()
    # 4 balance sheet
    _table(c, 790, "Standalone Balance Sheet", "as at 31 March 2025", BS)
    _footer(c, 4)
    c.showPage()
    # 5 cash flow + notes
    y = _table(c, 790, "Standalone Statement of Cash Flows (summary)", "for the year ended 31 March 2025", CF)
    y -= 20
    c.setFont("Helvetica-Bold", 10)
    c.drawString(50, y, "Note 9: Equity share capital")
    c.setFont("Helvetica", 9.5)
    for t in ["Issued, subscribed and paid up: 20,00,00,000 equity shares of Rs. 10 each, fully paid up.",
              "There was no change in the number of shares during the year.",
              "Note 11: Borrowings. Total borrowings were Rs. 990.00 crore (FY2024: Rs. 980.00 crore)."]:
        y -= 15
        c.drawString(50, y, t)
    _footer(c, 5)
    c.showPage()
    c.save()


# ---------------------------------------------------------------- DCF workbook
def make_dcf(path: Path, errors: bool):
    wb = openpyxl.Workbook()
    inp = wb.active
    inp.title = "Inputs"
    inp["A1"] = "Meghna Polymers Ltd: DCF valuation. SYNTHETIC TEST FILE (fictional company, invented figures)"
    inp["A1"].font = Font(bold=True)
    inp["A2"] = "All amounts in Rs. crore unless stated"
    rows = [
        ("Base year revenue FY2025 (Rs. crore)", 4580.20 if errors else 4850.20),
        ("EBITDA margin", 0.205), ("D&A as % of revenue", 0.038), ("Capex as % of revenue", 0.085),
        ("Working capital as % of incremental revenue", 0.15), ("Tax rate", 0.2517), ("WACC", 0.115),
        ("Terminal growth rate", 0.05), ("Total borrowings FY2025 (Rs. crore)", 990.00),
        ("Cash and cash equivalents FY2025 (Rs. crore)", 342.80), ("Net debt (Rs. crore)", "=B12-B13"),
        ("Shares outstanding (crore)", 18.00 if errors else 20.00),
    ]
    for i, (lbl, v) in enumerate(rows, start=4):
        inp.cell(i, 1, lbl)
        inp.cell(i, 2, v)
    inp.column_dimensions["A"].width = 46
    d = wb.create_sheet("DCF")
    d["A1"] = "Discounted cash flow, Rs. crore. SYNTHETIC TEST FILE"
    d["A1"].font = Font(bold=True)
    cols = "BCDEFG"
    for c, h in zip(cols, ["FY2025A", "FY2026E", "FY2027E", "FY2028E", "FY2029E", "FY2030E"], strict=True):
        d[f"{c}3"] = h
        d[f"{c}3"].font = Font(bold=True)
    labels = {4: "Revenue growth", 5: "Revenue", 6: "EBITDA", 7: "Depreciation and amortisation", 8: "EBIT",
              9: "Tax", 10: "NOPAT", 11: "Capex", 12: "Change in working capital", 13: "Free cash flow",
              14: "Period", 15: "Discount factor", 16: "PV of free cash flow", 18: "Sum of PV of free cash flow",
              19: "Terminal value", 20: "PV of terminal value", 21: "Enterprise value", 22: "Less: net debt",
              23: "Equity value", 24: "Shares outstanding (crore)", 25: "Value per share (Rs.)"}
    for r, t in labels.items():
        d[f"A{r}"] = t
    d["B5"] = "=Inputs!B4"
    for i, c in enumerate(cols[1:]):
        p = cols[i]
        d[f"{c}4"] = [0.14, 0.13, 0.12, 0.11, 0.10][i]
        d[f"{c}5"] = f"={p}5*(1+{c}4)"
        d[f"{c}6"] = f"={c}5*Inputs!$B$5"
        d[f"{c}7"] = f"={c}5*Inputs!$B$6"
        d[f"{c}8"] = f"={c}6-{c}7"
        d[f"{c}9"] = f"={c}8*Inputs!$B$9"
        d[f"{c}10"] = f"={c}8-{c}9"
        d[f"{c}11"] = f"={c}5*Inputs!$B$7"
        d[f"{c}12"] = f"=({c}5-{p}5)*Inputs!$B$8"
        d[f"{c}13"] = f"={c}10+{c}7-{c}11-{c}12"
        d[f"{c}14"] = i + 1
        d[f"{c}15"] = f"=1/(1+Inputs!$B$10)^{c}14"
        d[f"{c}16"] = f"={c}13*{c}15"
    d["B18"] = "=SUM(C16:G16)"
    d["B19"] = "=G13*(1+Inputs!B11)/(Inputs!B10-Inputs!B11)"
    d["B20"] = "=B19*G15"
    d["B21"] = "=B18+B20"
    d["B22"] = "=Inputs!B14"
    d["B23"] = "=B21-B22"
    d["B24"] = "=Inputs!B15"
    d["B25"] = "=B23/B24"
    if errors:
        d["E13"] = 612.40                                   # typed over a formula
        d["F15"] = "=1/(1+Inputs!$B$10)^E14"               # wrong period
        d["B19"] = "=F13*(1+Inputs!B11)/(Inputs!B10-Inputs!B11)"   # wrong year's cash flow
        d["B23"] = "=B21+B22"                               # net debt added
    d.column_dimensions["A"].width = 32
    tmp = Path(tempfile.mkdtemp())
    raw = tmp / path.name
    wb.save(raw)
    _recalc_with_libreoffice(raw, path)
    shutil.rmtree(tmp, ignore_errors=True)
    if errors:
        _set_saved_value(path, "DCF", "B25", "1150.75")      # saved result left over from an old version


def _recalc_with_libreoffice(src: Path, dst: Path):
    """Let LibreOffice calculate and save the results, as Excel would when the file is saved.

    This also gives the tests an independent check of FinAudit's own formula engine.
    """
    outdir = Path(tempfile.mkdtemp())
    subprocess.run(["soffice", "--headless", "--calc", "--convert-to", "xlsx:Calc MS Excel 2007 XML",
                    "--outdir", str(outdir), str(src)], check=True, capture_output=True, timeout=180)
    shutil.move(outdir / src.name, dst)
    shutil.rmtree(outdir, ignore_errors=True)


def _set_saved_value(path: Path, sheet: str, cell: str, value: str):
    wb = openpyxl.load_workbook(path)
    idx = wb.sheetnames.index(sheet) + 1
    tmp = path.with_suffix(".tmp")
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == f"xl/worksheets/sheet{idx}.xml":
                xml = data.decode()
                xml, n = re.subn(rf'(<c r="{cell}"[^>]*>\s*<f[^>]*>[^<]*</f>\s*<v>)[^<]*(</v>)', rf"\g<1>{value}\g<2>", xml)
                assert n == 1, "saved value not found"
                data = xml.encode()
            zout.writestr(item, data)
    tmp.replace(path)


# ---------------------------------------------------------------- AI write-ups
NOTE_ERR = """# Meghna Polymers Ltd: equity research note (AI-written)

> SYNTHETIC TEST FILE. The company is fictional and this note was written to test FinAudit AI. It contains planted mistakes. Not real data.

Meghna Polymers had a strong FY2025. Revenue from operations grew 21.4% to ₹4,850.20 crore, compared with ₹4,112.60 crore in FY2024.

Net profit rose to ₹564.70 crore, and basic EPS was ₹27.04.

EBITDA margin expanded to 22.6% as raw material costs eased.

Operating cash flow was ₹742.10 crore, which funded capital expenditure of ₹618.40 crore.

Cash and cash equivalents stood at ₹342.80 lakh at the year end.

The balance sheet is conservative, with a debt-to-equity ratio of 0.42x.

During the year the company commissioned its new plant in Pune, adding 1,20,000 tonnes of capacity.

Meghna is India's largest specialty polymer maker by volume.

We expect revenue to compound at 12% a year over FY2025-FY2030 and see the stock as attractively valued.
"""
NOTE_CLEAN = """# Meghna Polymers Ltd: equity research note (AI-written)

> SYNTHETIC TEST FILE. The company is fictional and this note was written to test FinAudit AI. Not real data.

Meghna Polymers had a strong FY2025. Revenue from operations grew 17.9% to ₹4,850.20 crore, compared with ₹4,112.60 crore in FY2024.

Net profit rose to ₹540.70 crore, and basic EPS was ₹27.04.

EBITDA margin was 20.7% for the year.

Operating cash flow was ₹742.10 crore, which funded capital expenditure of ₹618.40 crore.

Cash and cash equivalents stood at ₹342.80 crore at the year end.

The balance sheet is conservative, with a debt-to-equity ratio of 0.31x.

During the year the company commissioned its new plant at Dahej, adding 1,20,000 tonnes of capacity.

Exports accounted for 38% of revenue from operations.

We expect revenue to compound at 12% a year over FY2025-FY2030 and see the stock as attractively valued.
"""

ANSWER_KEY = {
    "note": "Planted mistakes in the SYNTHETIC files. Clean files must produce no errors or warnings.",
    "planted": [
        {"id": "R1", "file": "meghna_annual_report_with_error.pdf", "check": "report_arithmetic",
         "where": {"page": 3, "text": "Total expenses"}, "what": "Total expenses FY2025 printed as 4,198.70; rows add to 4,189.70"},
        {"id": "D1", "file": "meghna_dcf_with_errors.xlsx", "check": "input_vs_report", "where": {"cell": "Inputs!B4"},
         "what": "Base revenue 4,580.20 vs 4,850.20 in the report (digits swapped)"},
        {"id": "D2", "file": "meghna_dcf_with_errors.xlsx", "check": "hardcoded", "where": {"cell": "DCF!E13"},
         "what": "Free cash flow FY2028 typed in instead of calculated"},
        {"id": "D3", "file": "meghna_dcf_with_errors.xlsx", "check": "inconsistent_formula", "where": {"cell": "DCF!F15"},
         "what": "Discount factor FY2029 uses the FY2028 period"},
        {"id": "D4", "file": "meghna_dcf_with_errors.xlsx", "check": "terminal_value", "where": {"cell": "DCF!B19"},
         "what": "Terminal value built on FY2029 cash flow instead of FY2030"},
        {"id": "D5", "file": "meghna_dcf_with_errors.xlsx", "check": "equity_bridge", "where": {"cell": "DCF!B23"},
         "what": "Net debt added to enterprise value instead of subtracted"},
        {"id": "D6", "file": "meghna_dcf_with_errors.xlsx", "check": "input_vs_report", "where": {"cell": "Inputs!B15"},
         "what": "18 crore shares vs 20 crore in the report"},
        {"id": "D7", "file": "meghna_dcf_with_errors.xlsx", "check": "stale_value", "where": {"cell": "DCF!B25"},
         "what": "Saved value per share does not match its formula"},
        {"id": "W1", "file": "meghna_ai_note_with_errors.md", "check": "claim_growth", "where": {"text": "grew 21.4%"},
         "what": "Revenue growth is 17.9%, not 21.4%"},
        {"id": "W2", "file": "meghna_ai_note_with_errors.md", "check": "claim_value", "where": {"text": "564.70"},
         "what": "Net profit is 540.70 crore"},
        {"id": "W3", "file": "meghna_ai_note_with_errors.md", "check": "claim_ratio", "where": {"text": "22.6%"},
         "what": "EBITDA margin is 20.7% (or 19.4% excluding other income)"},
        {"id": "W4", "file": "meghna_ai_note_with_errors.md", "check": "claim_unit", "where": {"text": "342.80 lakh"},
         "what": "Cash is 342.80 crore, not lakh"},
        {"id": "W5", "file": "meghna_ai_note_with_errors.md", "check": "claim_ratio", "where": {"text": "0.42x"},
         "what": "Debt to equity is 0.31x (0.21x on net debt)"},
        {"id": "W6", "file": "meghna_ai_note_with_errors.md", "check": "claim_contradicted", "where": {"text": "Pune"},
         "what": "The report says the plant is at Dahej"},
        {"id": "W7", "file": "meghna_ai_note_with_errors.md", "check": "claim_unsupported", "where": {"text": "largest"},
         "what": "The report makes no such claim"},
    ],
}


def main():
    make_report(OUT / "meghna_annual_report.pdf", False)
    make_report(OUT / "meghna_annual_report_with_error.pdf", True)
    make_dcf(OUT / "meghna_dcf_clean.xlsx", False)
    make_dcf(OUT / "meghna_dcf_with_errors.xlsx", True)
    (OUT / "meghna_ai_note_clean.md").write_text(NOTE_CLEAN, encoding="utf-8")
    (OUT / "meghna_ai_note_with_errors.md").write_text(NOTE_ERR, encoding="utf-8")
    (OUT / "answer_key.json").write_text(json.dumps(ANSWER_KEY, indent=2), encoding="utf-8")
    print("wrote samples to", OUT, file=sys.stderr)


if __name__ == "__main__":
    main()
