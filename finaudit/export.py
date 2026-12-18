"""Exports: CSV for spreadsheets, and a printable HTML audit report."""
from __future__ import annotations

import csv
import html
import io


def to_csv(res: dict) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Severity", "Check", "File", "Location", "Claim", "Finding", "Detail", "Report pages",
                "Calculation", "Result", "Confidence", "Review", "Review note"])
    for f in res["findings"]:
        pages = sorted({e["page"] for e in f["evidence"] if e.get("page")})
        c = f.get("calc") or {}
        w.writerow([f["severity"], f["check_name"], f["file"], f["location"], f["claim"], f["title"], f["detail"],
                    ", ".join(map(str, pages)), c.get("formula", ""), c.get("display", ""),
                    f"{f['confidence_label']} ({f['confidence']})", f.get("review", "open"), f.get("review_note", "")])
    return buf.getvalue()


def to_html(res: dict) -> str:
    e = html.escape
    s = res["summary"]
    rows = []
    for f in res["findings"]:
        c = f.get("calc")
        working = ""
        if c:
            ins = "".join(f"<tr><td>{e(i['name'])}</td><td class=n>{e(i['display'])}</td><td>{e(i['source']['where'] if i.get('source') else '')}</td></tr>"
                          for i in c["inputs"])
            steps = "".join(f"<li>{e(x)}</li>" for x in c["steps"])
            working = (f"<div class=calc><b>{e(c['formula'])}</b> = {e(c['display'])}"
                       f"{'<table>' + ins + '</table>' if ins else ''}{'<ul>' + steps + '</ul>' if steps else ''}</div>")
        pages = sorted({x["page"] for x in f["evidence"] if x.get("page")})
        rows.append(f"""<section class="f {e(f['severity'])}">
<h3>{e(f['title'])}</h3>
<p class=meta>{e(f['severity'].title())} · {e(f['check_name'])} · {e(f['file'])}, {e(f['location'])} ·
confidence {e(f['confidence_label'])}{' · report page ' + ', '.join(map(str, pages)) if pages else ''}
{' · reviewed: ' + e(f['review']) if f.get('review', 'open') != 'open' else ''}</p>
<blockquote>{e(f['claim'])}</blockquote><p>{e(f['detail'])}</p>{working}</section>""")
    ver = "".join(f"<li><b>{e(v['file'])}, {e(v['location'])}</b>: {e(v['claim'])} <i>({e(v['how'])})</i></li>"
                  for v in res["verified"])
    return f"""<!doctype html><html lang=en><meta charset=utf-8><title>FinAudit report: {e(res['report']['name'])}</title>
<style>body{{font:14px/1.5 system-ui,sans-serif;max-width:860px;margin:40px auto;padding:0 20px;color:#14171c}}
h1{{font-size:24px;margin:0}}.sum{{display:flex;gap:24px;margin:16px 0 28px}}.sum b{{font-size:22px;display:block}}
.f{{border-top:1px solid #e4e7ec;padding:14px 0}}.f h3{{margin:0 0 4px;font-size:16px}}.meta{{color:#667085;margin:0 0 8px;font-size:12.5px}}
.error h3{{color:#b42318}}.warning h3{{color:#b54708}}blockquote{{margin:0 0 8px;padding-left:12px;border-left:3px solid #e4e7ec;color:#475467}}
.calc{{background:#f6f7f9;padding:10px 12px;border-radius:6px;font-size:13px}}.calc table{{margin-top:6px;border-collapse:collapse}}
.calc td{{padding:2px 12px 2px 0}}.n{{text-align:right;font-variant-numeric:tabular-nums}}.note{{color:#667085;font-size:12.5px}}</style>
<h1>FinAudit report</h1><p class=note>Annual report: {e(res['report']['name'])} ({res['report']['pages']} pages, {e(res['report']['basis'])} figures).
Checked: {e(', '.join(a['name'] for a in res['analyses']))}. Created {e(res.get('created', ''))}.</p>
<div class=sum><div><b>{s['errors']}</b>errors</div><div><b>{s['warnings']}</b>warnings</div><div><b>{s['verified']}</b>verified</div><div><b>{s['not_checked']}</b>not checked</div></div>
{''.join(rows) or '<p>No problems found.</p>'}
<h2>Verified claims</h2><ul>{ver or '<li>None</li>'}</ul>
<p class=note>Calculations are exact decimal arithmetic on figures read from the report. FinAudit can miss problems and can be wrong; a finding is a prompt to look, not a conclusion.</p></html>"""
