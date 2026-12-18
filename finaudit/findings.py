from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from finengine.calc import Calc
from finengine.source import SourceRef

SEVERITY_ORDER = {"error": 0, "warning": 1, "info": 2}

CHECK_NAMES = {
    "report_arithmetic": "Total in the report does not add up",
    "report_identity": "Statement lines do not tie",
    "report_conflict": "Report gives two different figures",
    "cash_roll": "Cash does not roll forward",
    "input_vs_report": "Model input differs from the report",
    "hardcoded": "Typed number in a calculated row",
    "inconsistent_formula": "Formula breaks the row's pattern",
    "stale_value": "Saved value is out of date",
    "excel_error": "Formula returns an error",
    "terminal_value": "Terminal value calculation",
    "discount_factor": "Discount factor calculation",
    "equity_bridge": "Enterprise value to equity value",
    "per_share": "Value per share calculation",
    "growth_assumption": "Terminal growth assumption",
    "claim_value": "Figure differs from the report",
    "claim_wrong_year": "Figure belongs to a different year",
    "claim_unit": "Unit is wrong",
    "claim_growth": "Growth rate is wrong",
    "claim_ratio": "Ratio or margin is wrong",
    "claim_contradicted": "Report says something different",
    "claim_unsupported": "Not supported by the report",
    "not_checked": "Could not be checked",
}


def confidence_label(c: float) -> str:
    return "High" if c >= 0.85 else "Medium" if c >= 0.6 else "Low"


@dataclass
class Finding:
    check: str
    severity: str                      # error | warning | info
    title: str
    detail: str
    file: str                          # the file the mistake is in
    location: str                      # cell, "page 3" or "line 7"
    claim: str                         # the text or formula being judged
    evidence: list[SourceRef]
    confidence: float
    calc: Calc | None = None
    also: list[str] = field(default_factory=list)
    review: str = "open"               # open | confirmed | rejected (set by a person)
    review_note: str = ""

    @property
    def confidence_label(self) -> str:
        return confidence_label(self.confidence)

    @property
    def id(self) -> str:
        return hashlib.sha1(f"{self.check}|{self.file}|{self.location}|{self.claim}".encode()).hexdigest()[:12]

    def to_dict(self) -> dict:
        return {"id": self.id, "check": self.check, "check_name": CHECK_NAMES.get(self.check, self.check),
                "severity": self.severity, "title": self.title, "detail": self.detail, "file": self.file,
                "location": self.location, "claim": self.claim,
                "evidence": [e.to_dict() for e in self.evidence], "confidence": round(self.confidence, 2),
                "confidence_label": self.confidence_label, "calc": self.calc.to_dict() if self.calc else None,
                "also": self.also, "review": self.review, "review_note": self.review_note}


@dataclass
class Verified:
    file: str
    location: str
    claim: str
    how: str
    evidence: list[SourceRef]
    calc: Calc | None = None

    def to_dict(self) -> dict:
        return {"file": self.file, "location": self.location, "claim": self.claim, "how": self.how,
                "evidence": [e.to_dict() for e in self.evidence], "calc": self.calc.to_dict() if self.calc else None}


def dedupe(findings: list[Finding]) -> list[Finding]:
    """One finding per place. Later findings about the same cell become supporting notes."""
    out: list[Finding] = []
    seen: dict[tuple[str, str], Finding] = {}
    for f in findings:
        key = (f.file, f.location) if "!" in f.location else (f.file, f.location + "|" + f.claim)
        if key in seen:
            seen[key].also.append(f"{CHECK_NAMES.get(f.check, f.check)}: {f.detail}")
            continue
        seen[key] = f
        out.append(f)
    return sorted(out, key=lambda f: (SEVERITY_ORDER[f.severity], -f.confidence))
