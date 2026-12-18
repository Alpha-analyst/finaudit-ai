import { useCallback, useEffect, useMemo, useState } from "react";
import { Check, X, RotateCcw, Download, Printer, FileJson } from "lucide-react";
import { api, withSid, type Audit, type Finding, type ReviewStatus } from "../api";
import { PageEvidence } from "./PageEvidence";
import { Working } from "./Working";

type View = "error" | "warning" | "verified" | "not_checked" | "facts";

const sevLabel = { error: "Error", warning: "Warning", info: "Note" } as const;

export function AuditView({ id }: { id: string }) {
  const [a, setA] = useState<Audit | null>(null);
  const [err, setErr] = useState("");
  const [view, setView] = useState<View>("error");
  const [sel, setSel] = useState(0);
  const [note, setNote] = useState("");

  useEffect(() => {
    api.get(id).then((x) => { setA(x); setView(x.summary.errors ? "error" : x.summary.warnings ? "warning" : "verified"); })
      .catch((e) => setErr(e.message));
  }, [id]);

  const list: Finding[] = useMemo(() => (a ? a.findings.filter((f) => f.severity === view) : []), [a, view]);
  const cur = list[sel];
  useEffect(() => { setNote(cur?.review_note ?? ""); }, [cur?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const review = useCallback(async (status: ReviewStatus) => {
    if (!a || !cur) return;
    try {
      const f = await api.review(a.id, cur.id, status, note);
      setA({ ...a, findings: a.findings.map((x) => (x.id === f.id ? f : x)) });
      if (status !== "open" && sel < list.length - 1) setSel(sel + 1);
    } catch (e) { setErr((e as Error).message); }
  }, [a, cur, note, sel, list.length]);

  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (e.metaKey || e.ctrlKey || e.altKey || t.closest("input, textarea, select")) return;
      const views: View[] = ["error", "warning", "verified", "not_checked", "facts"];
      if (/^[1-5]$/.test(e.key)) { setView(views[+e.key - 1]); setSel(0); }
      if (e.key === "j" || e.key === "ArrowDown") { e.preventDefault(); setSel((s) => Math.min(s + 1, Math.max(list.length - 1, 0))); }
      if (e.key === "k" || e.key === "ArrowUp") { e.preventDefault(); setSel((s) => Math.max(s - 1, 0)); }
      if (e.key === "c") review("confirmed");
      if (e.key === "x") review("rejected");
      if (e.key === "u") review("open");
    };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  }, [list.length, review]);

  if (err && !a) return <div className="page"><p className="alert" role="alert">{err}</p></div>;
  if (!a) return <div className="page"><p className="muted">Loading audit…</p></div>;

  const s = a.summary;
  const reviewed = a.findings.filter((f) => f.review !== "open").length;
  const cells: { v: View; label: string; n: number; tone: string; sub?: string }[] = [
    { v: "error", label: "Errors", n: s.errors, tone: "error" },
    { v: "warning", label: "Warnings", n: s.warnings, tone: "warn" },
    { v: "verified", label: "Verified", n: s.verified, tone: "ok" },
    { v: "not_checked", label: "Not checked", n: s.not_checked, tone: "quiet" },
    { v: "facts", label: "Figures read", n: a.report.facts.length, tone: "quiet", sub: `${a.report.pages} pages` },
  ];

  return (
    <div className="page wide">
      <header className="page-head">
        <div>
          <h1>{a.report.name}{a.sample && <span className="chip quiet big">sample, fictional</span>}</h1>
          <p className="lede">Checked {a.analyses.map((x) => x.name).join(" and ") || "the report on its own"} against the {a.report.basis} figures
            for {a.report.years.join(" and ")}. Reviewed {reviewed} of {s.errors + s.warnings}.</p>
        </div>
        <div className="actions">
          <a className="btn secondary" href={withSid(`/api/audits/${a.id}/report.html`)} target="_blank" rel="noreferrer"><Printer size={16} strokeWidth={1.75} />Report</a>
          <a className="btn secondary" href={withSid(`/api/audits/${a.id}/export.csv`)}><Download size={16} strokeWidth={1.75} />CSV</a>
          <a className="btn secondary" href={withSid(`/api/audits/${a.id}/export.json`)}><FileJson size={16} strokeWidth={1.75} />JSON</a>
        </div>
      </header>
      {err && <p className="alert" role="alert">{err}</p>}
      {a.notes.map((n) => <p key={n} className="alert soft">{n}</p>)}

      <div className="kpis" role="tablist" aria-label="Show">
        {cells.map((c, i) => (
          <button key={c.v} role="tab" aria-selected={view === c.v} className={view === c.v ? "kpi on" : "kpi"}
            onClick={() => { setView(c.v); setSel(0); }}>
            <span className="kpi-label"><span className={`dot ${c.tone}`} />{c.label}<kbd>{i + 1}</kbd></span>
            <span className="kpi-n">{c.n}</span>
            {c.sub && <span className="kpi-sub">{c.sub}</span>}
          </button>
        ))}
      </div>

      {(view === "error" || view === "warning") && (
        list.length === 0 ? <div className="panel empty-panel"><p>No {view === "error" ? "errors" : "warnings"} found.</p></div> :
        <div className="split">
          <ol className="flist panel" aria-label="Findings">
            {list.map((f, i) => (
              <li key={f.id}>
                <button className={i === sel ? "frow on" : "frow"} onClick={() => setSel(i)} aria-current={i === sel}>
                  <span className="frow-title">{f.title}</span>
                  <span className="frow-meta">
                    <span>{f.file}, {f.location}</span>
                    <span className={`conf ${f.confidence_label.toLowerCase()}`}>{f.confidence_label}</span>
                    {f.review === "confirmed" && <span className="rv ok"><Check size={13} /> Confirmed</span>}
                    {f.review === "rejected" && <span className="rv no"><X size={13} /> Rejected</span>}
                  </span>
                </button>
              </li>
            ))}
          </ol>
          {cur && (
            <article className="detail panel" aria-label="Selected finding">
              <div className="detail-head">
                <span className={`chip ${cur.severity === "error" ? "error" : "warn"}`}>{sevLabel[cur.severity]}</span>
                <span className="chip quiet">{cur.check_name}</span>
                <span className="chip quiet">Confidence: {cur.confidence_label}</span>
              </div>
              <h2>{cur.title}</h2>
              <blockquote>
                <p>{cur.claim}</p>
                <cite>{cur.file}, {cur.location}</cite>
              </blockquote>
              <p className="detail-text">{cur.detail}</p>
              {cur.calc && <Working calc={cur.calc} />}
              {cur.also.length > 0 && <ul className="also">{cur.also.map((x) => <li key={x}>{x}</li>)}</ul>}
              <PageEvidence auditId={a.id} refs={cur.evidence} />
              <section className="review" aria-label="Your review">
                <label htmlFor="note" className="field-label">Your review</label>
                <textarea id="note" rows={2} value={note} placeholder="Optional note, e.g. what you checked"
                  onChange={(e) => setNote(e.target.value)} />
                <div className="actions">
                  <button className={cur.review === "confirmed" ? "btn ok on" : "btn secondary"} onClick={() => review("confirmed")}>
                    <Check size={16} /> Confirm<kbd>C</kbd></button>
                  <button className={cur.review === "rejected" ? "btn no on" : "btn secondary"} onClick={() => review("rejected")}>
                    <X size={16} /> Not a problem<kbd>X</kbd></button>
                  {cur.review !== "open" && <button className="btn quiet" onClick={() => review("open")}><RotateCcw size={14} /> Undo<kbd>U</kbd></button>}
                  <span className="muted keys">Next and previous: <kbd>J</kbd> <kbd>K</kbd></span>
                </div>
              </section>
            </article>
          )}
        </div>
      )}

      {view === "verified" && (
        <div className="panel">
          {a.verified.length === 0 ? <p className="pad muted">Nothing could be confirmed against the report.</p> :
          <table className="table">
            <thead><tr><th>Statement</th><th>How it was confirmed</th><th>Where</th></tr></thead>
            <tbody>{a.verified.map((v, i) => (
              <tr key={i}><td>{v.claim}</td><td className="ink2">{v.how}</td>
                <td className="ink2 nowrap">{v.file}, {v.location}{v.evidence.find((e) => e.page) && <><br />Report page {v.evidence.find((e) => e.page)!.page}</>}</td></tr>))}
            </tbody>
          </table>}
        </div>
      )}

      {view === "not_checked" && (
        <div className="panel">
          {a.not_checked.length === 0 ? <p className="pad muted">Everything was checked.</p> :
          <table className="table">
            <thead><tr><th>Statement</th><th>Why it was not checked</th><th>Where</th></tr></thead>
            <tbody>{a.not_checked.map((v, i) => (
              <tr key={i}><td>{v.claim}</td><td className="ink2">{v.reason}</td><td className="ink2 nowrap">{v.file}, {v.location}</td></tr>))}
            </tbody>
          </table>}
        </div>
      )}

      {view === "facts" && (
        <div className="panel">
          <p className="pad muted">These are the figures FinAudit read from the report. Every check uses them, so if one is wrong here, tell us by
            rejecting the findings that rely on it.</p>
          <table className="table">
            <thead><tr><th>Line item</th><th className="n">Year</th><th className="n">Value</th><th>Report page</th></tr></thead>
            <tbody>{a.report.facts.map((f, i) => (
              <tr key={i}><td>{f.label}</td><td className="n">{f.year}</td><td className="n">{f.display}</td><td className="ink2">p. {f.source.page}</td></tr>))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
