"""Run every check and gather the result."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from finengine.llm import Judge
from finengine.readers import read_document, read_workbook
from finengine.readers.documents import ReadError

from .checks import claims, report_checks, workbook
from .findings import Finding, Verified, dedupe
from .report import ReportFacts, extract

SHEET_TYPES = {".xlsx", ".xlsm"}
TEXT_TYPES = {".pdf", ".docx", ".md", ".txt"}


@dataclass
class AuditResult:
    rf: ReportFacts
    analyses: list[dict]
    findings: list[Finding]
    verified: list[Verified]
    skipped: list[dict]
    notes: list[str] = field(default_factory=list)

    @property
    def summary(self) -> dict:
        c = {s: sum(1 for f in self.findings if f.severity == s) for s in ("error", "warning", "info")}
        return {"errors": c["error"], "warnings": c["warning"], "info": c["info"], "verified": len(self.verified),
                "not_checked": len(self.skipped)}

    def to_dict(self) -> dict:
        rf = self.rf
        return {
            "summary": self.summary,
            "report": {"name": rf.doc.name, "pages": rf.doc.page_count, "basis": rf.basis, "years": rf.years,
                       "pages_without_text": rf.doc.pages_without_text,
                       "facts": [{"metric": k, "year": y, "label": f.label, "value": str(f.value), "display": f.display,
                                  "source": f.ref.to_dict()} for (k, y), f in sorted(rf.facts.items(), key=lambda t: (t[0][1], t[0][0]))]},
            "analyses": self.analyses,
            "findings": [f.to_dict() for f in self.findings],
            "verified": [v.to_dict() for v in self.verified],
            "not_checked": self.skipped,
            "notes": self.notes,
        }


def run_audit(report: str | Path, analyses: list[str | Path | tuple[Path, str]], judge: Judge | None = None) -> AuditResult:
    """report: the annual report PDF. analyses: workbooks and written analyses, as paths or (path, display name)."""
    rpath, rname = (report if isinstance(report, tuple) else (Path(report), Path(report).name))
    if Path(rname).suffix.lower() != ".pdf":
        raise ReadError("The annual report must be a PDF.")
    rf = extract(read_document(rpath, rname))
    notes = list(rf.doc.repairs)
    if not rf.facts:
        notes.append("No financial statement tables were found in the report, so numbers could not be checked. "
                     "Check that the PDF has selectable text and year columns such as FY2025 or 2024-25.")
    if rf.doc.pages_without_text:
        notes.append(f"{len(rf.doc.pages_without_text)} page(s) have no selectable text and were skipped: "
                     f"{', '.join(map(str, rf.doc.pages_without_text[:12]))}.")
    findings = report_checks.run(rf)
    verified: list[Verified] = []
    skipped: list[dict] = []
    info = []
    cc = claims.ClaimChecker(rf, judge)
    for a in analyses:
        p, name = a if isinstance(a, tuple) else (Path(a), Path(a).name)
        suffix = Path(name).suffix.lower()
        if suffix in SHEET_TYPES:
            wb = read_workbook(p, name)
            f, nc = workbook.run(wb, rf)
            findings += f
            skipped += [{"file": name, "location": n.split(":")[0], "claim": n, "reason": "Formula not supported"} for n in nc]
            info.append({"name": name, "kind": "workbook", "sheets": wb.sheets,
                         "formulas": sum(1 for c in wb.cells.values() if c.formula)})
        elif suffix in TEXT_TYPES:
            doc = read_document(p, name)
            f, v, s = cc.check(doc)
            findings += f
            verified += v
            skipped += s
            info.append({"name": name, "kind": "text", "lines": len(doc.lines)})
        else:
            raise ReadError(f"{name}: use .xlsx for models, or PDF, DOCX, MD or TXT for written analysis.")
    return AuditResult(rf, info, dedupe(findings), verified, skipped, notes)
