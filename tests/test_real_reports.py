"""Figures read from the real Infosys and TCS FY2024-25 annual reports must match a hand-checked list."""
import csv
from decimal import Decimal as D
from pathlib import Path

import pytest

from finaudit.audit import run_audit

HERE = Path(__file__).parent / "real"
FILES = {"Infosys Limited": HERE / "infosys_fy2025.pdf", "Tata Consultancy Services Limited": HERE / "tcs_fy2025.pdf"}
ROWS = list(csv.DictReader(open(HERE / "nse_checks.csv", encoding="utf-8-sig")))
FIELDS = {"assets": "total_assets", "liabilities": "total_liabilities", "equity": "equity", "revenue": "revenue",
          "opening_cash": "cash_begin", "net_cash_flow": "cash_change", "fx": "fx_effect", "closing_cash": "cash_end"}
CRORE = D(10) ** 7
_cache = {}


def audit(company):
    p = FILES[company]
    if not p.exists():
        pytest.skip(f"{p.name} not downloaded (see tests/real/README.md)")
    if company not in _cache:
        _cache[company] = run_audit(p, [])
    return _cache[company]


@pytest.mark.parametrize("row", ROWS, ids=lambda r: r["id"])
@pytest.mark.parametrize("field", list(FIELDS))
def test_figure_matches(row, field):
    a = audit(row["company"])
    year = int(row["date"][:4])
    opts = a.rf.options(FIELDS[field], year)
    assert opts, f"{FIELDS[field]} {year} not found"
    assert opts[0][0] == D(row[field]) * CRORE, f"got {opts[0][1].display} from {opts[0][1].inputs[0].source.where if opts[0][1].inputs else '?'}"


@pytest.mark.parametrize("company", list(FILES))
def test_consolidated_statements_are_used(company):
    a = audit(company)
    assert a.rf.basis == "consolidated"
    rev = a.rf.get("revenue", 2025)
    assert rev.basis == "consolidated" and "statement" in rev.source_kind


@pytest.mark.parametrize("company", list(FILES))
def test_real_report_has_no_false_alarms(company):
    a = audit(company)
    alarms = [f for f in a.findings if f.severity in ("error", "warning")]
    assert not alarms, "\n".join(f"{f.check} {f.location}: {f.title} | {f.detail[:160]}" for f in alarms)


def _note(company, note):
    p = FILES[company]
    if not p.exists():
        pytest.skip("report not downloaded")
    return run_audit(p, [HERE / note])


def test_claims_against_infosys():
    a = _note("Infosys Limited", "test_note_infosys_tcs.md")
    bad = {f.check: f for f in a.findings if f.severity == "error"}
    assert set(bad) == {"claim_value"} and "28,713" in bad["claim_value"].claim       # profit is ₹26,713 crore (owners)
    ok = " ".join(v.claim for v in a.verified)
    assert "6.1%" in ok and "96,203" in ok and "24,455" in ok


def test_claims_against_tcs():
    a = _note("Tata Consultancy Services Limited", "test_note_tcs.md")
    checks = sorted(f.check for f in a.findings if f.severity == "error")
    assert checks == ["claim_growth", "claim_unit"]
    assert any("1,59,629" in v.claim for v in a.verified) and any("6.0%" in v.claim for v in a.verified)
    assert any("font" in n for n in a.notes)
