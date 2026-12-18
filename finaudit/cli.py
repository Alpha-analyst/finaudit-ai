"""finaudit check REPORT.pdf MODEL.xlsx NOTE.md [--json out.json] [--html out.html]
finaudit serve [--port 8000]"""
from __future__ import annotations

import argparse
import json
import sys

from finengine.llm import Judge
from finengine.readers.documents import ReadError


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="finaudit", description="Check a model or analysis against an annual report.")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("report")
    c.add_argument("analyses", nargs="*")
    c.add_argument("--json")
    c.add_argument("--html")
    s = sub.add_parser("serve")
    s.add_argument("--port", type=int, default=8000)
    s.add_argument("--host", default="127.0.0.1")
    a = p.parse_args(argv)
    if a.cmd == "serve":
        import uvicorn
        uvicorn.run("finaudit.api:app", host=a.host, port=a.port)
        return 0
    from .audit import run_audit
    from .export import to_html
    try:
        res = run_audit(a.report, a.analyses, Judge.from_env())
    except ReadError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    d = res.to_dict()
    s = d["summary"]
    print(f"{s['errors']} errors, {s['warnings']} warnings, {s['verified']} verified, {s['not_checked']} not checked\n")
    for f in d["findings"]:
        pages = sorted({e['page'] for e in f['evidence'] if e.get('page')})
        print(f"[{f['severity'].upper()}] {f['title']}\n    {f['file']}, {f['location']}"
              f"{' | report p.' + ','.join(map(str, pages)) if pages else ''} | confidence {f['confidence_label']}\n"
              f"    {f['detail']}\n")
    for n in d["notes"]:
        print("note:", n)
    if a.json:
        open(a.json, "w").write(json.dumps(d, indent=2))
    if a.html:
        open(a.html, "w").write(to_html(d))
    return 1 if s["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
