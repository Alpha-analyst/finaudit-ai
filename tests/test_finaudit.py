"""Acceptance tests: every planted mistake is found, and clean files raise no alarms."""
import json
from decimal import Decimal as D

import pytest
from finengine.formulas import Evaluator
from finengine.readers import read_document, read_workbook

from finaudit.audit import run_audit
from finaudit.report import extract

CRORE = D(10) ** 7


@pytest.fixture(scope="module")
def flawed(samples):
    return run_audit(samples / "meghna_annual_report_with_error.pdf",
                     [samples / "meghna_dcf_with_errors.xlsx", samples / "meghna_ai_note_with_errors.md"])


@pytest.fixture(scope="module")
def clean(samples):
    return run_audit(samples / "meghna_annual_report.pdf",
                     [samples / "meghna_dcf_clean.xlsx", samples / "meghna_ai_note_clean.md"])


def test_report_figures_are_read_with_their_page(samples):
    rf = extract(read_document(samples / "meghna_annual_report.pdf"))
    rev = rf.get("revenue", 2025)
    assert rev.value == D("4850.20") * CRORE and rev.ref.page == 3
    assert rf.get("revenue", 2024).value == D("4112.60") * CRORE
    assert rf.get("cash", 2025).value == D("342.80") * CRORE and rf.get("cash", 2025).ref.page == 4
    assert rf.get("cfi", 2025).value == D("-602.70") * CRORE
    assert rf.get("eps", 2025).value == D("27.04")
    assert rf.get("shares", 2025).value == D(200000000)
    assert rf.years == [2024, 2025]
    assert rf.get("revenue", 2025).ref.bbox is not None


def _matches(f, key):
    w = key["where"]
    if f.file != key["file"] or f.check != key["check"]:
        return False
    if "cell" in w:
        return f.location == w["cell"]
    if "page" in w:
        return any(e.page == w["page"] for e in f.evidence) and w["text"] in f.title + f.detail
    return w["text"] in f.claim


@pytest.mark.parametrize("key", json.load(open("samples/answer_key.json"))["planted"], ids=lambda k: k["id"])
def test_planted_mistake_is_found(flawed, key):
    hits = [f for f in flawed.findings if _matches(f, key)]
    assert hits, f"{key['id']} not found: {key['what']}\nGot: " + "\n".join(
        f"{f.check} {f.file} {f.location} {f.claim[:60]}" for f in flawed.findings)
    assert hits[0].severity in ("error", "warning")


def test_no_unplanted_alarms_in_flawed_files(flawed):
    keys = json.load(open("samples/answer_key.json"))["planted"]
    extra = [f for f in flawed.findings if f.severity in ("error", "warning") and not any(_matches(f, k) for k in keys)]
    assert not extra, "\n".join(f"{f.check} {f.location} {f.title}" for f in extra)


def test_clean_files_raise_no_alarms(clean):
    alarms = [f for f in clean.findings if f.severity in ("error", "warning")]
    assert not alarms, "\n".join(f"{f.check} {f.location}: {f.title}" for f in alarms)


def test_clean_note_claims_are_verified(clean):
    verified = [v for v in clean.verified if v.file == "meghna_ai_note_clean.md"]
    texts = " ".join(v.claim for v in verified)
    for bit in ("17.9%", "540.70", "20.7%", "742.10", "618.40", "342.80", "0.31x", "Dahej", "38%"):
        assert bit in texts, bit


def test_every_finding_shows_source_working_and_confidence(flawed):
    for f in flawed.findings:
        assert f.evidence, f.title
        assert 0 < f.confidence <= 1 and f.confidence_label in ("High", "Medium", "Low")
        if f.check.startswith(("claim_value", "claim_growth", "claim_ratio", "claim_unit", "input_vs_report",
                               "report_arithmetic", "equity_bridge", "terminal_value", "stale_value")):
            assert f.calc is not None, f.title


def test_report_page_is_cited_for_report_numbers(flawed):
    w2 = next(f for f in flawed.findings if "564.70" in f.claim)
    assert any(e.page == 3 for e in w2.evidence)


def test_formula_engine_agrees_with_libreoffice(samples):
    wb = read_workbook(samples / "meghna_dcf_clean.xlsx")
    ev = Evaluator(wb)
    n = 0
    for (s, r, c), cell in wb.cells.items():
        if cell.formula:
            n += 1
            mine = ev.cell(s, r, c)
            assert abs(mine - cell.value) <= abs(cell.value) * D("1e-9") + D("1e-9"), cell.addr
    assert n > 60


def test_result_serialises(flawed):
    d = flawed.to_dict()
    json.dumps(d)
    assert d["summary"]["errors"] >= 1 and d["report"]["pages"] == 5


def test_cash_roll_forward_is_checked(tmp_path):
    from reportlab.pdfgen import canvas

    from finaudit.audit import run_audit as ra
    p = tmp_path / "cf.pdf"
    c = canvas.Canvas(str(p))
    c.drawString(50, 800, "Consolidated Statement of Cash Flows")
    c.drawRightString(555, 780, "(Rs. in crore)")
    c.drawString(50, 760, "Particulars")
    c.drawRightString(450, 760, "FY2025")
    c.drawRightString(540, 760, "FY2024")
    rows = [("Net increase in cash and cash equivalents", "9,587", "2,697"),
            ("Cash and cash equivalents at the beginning of the year", "14,786", "12,173"),
            ("Effect of exchange rate changes on cash and cash equivalents", "82", "(84)"),
            ("Cash and cash equivalents at the end of the year", "24,555", "14,786")]      # 2025 end is wrong by 100
    for i, (lbl, a, b) in enumerate(rows):
        c.drawString(50, 740 - 18 * i, lbl)
        c.drawRightString(450, 740 - 18 * i, a)
        c.drawRightString(540, 740 - 18 * i, b)
    c.save()
    f = [x for x in ra(p, []).findings if x.check == "cash_roll"]
    assert len(f) == 1 and "2025" in f[0].title and f[0].calc and f[0].evidence[0].page == 1
