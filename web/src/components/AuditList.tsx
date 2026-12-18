import { useEffect, useState } from "react";
import { Trash2, Sparkles } from "lucide-react";
import { api, type AuditRow } from "../api";
import { go } from "../App";

export function AuditList() {
  const [rows, setRows] = useState<AuditRow[] | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const load = () => api.list().then(setRows).catch((e) => setErr(e.message));
  useEffect(() => { load(); }, []);

  const sample = async () => {
    setBusy(true);
    try { go(`/audit/${(await api.sample()).id}`); } catch (e) { setErr((e as Error).message); setBusy(false); }
  };
  const del = async (r: AuditRow) => {
    if (!confirm(`Delete the audit of ${r.report}? Its review notes are deleted too.`)) return;
    await api.remove(r.id).catch((e) => setErr(e.message));
    load();
  };

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h1>Audits</h1>
          <p className="lede">Each audit checks a model or written analysis against a company's annual report.</p>
        </div>
        <div className="actions">
          <button className="btn secondary" onClick={sample} disabled={busy}>
            <Sparkles size={16} strokeWidth={1.75} aria-hidden="true" /> {busy ? "Running…" : "Try the sample files"}
          </button>
          <a className="btn primary" href="#/new">New audit</a>
        </div>
      </header>
      {err && <p className="alert" role="alert">{err}</p>}
      {rows && rows.length === 0 && (
        <div className="empty">
          <h2>No audits yet</h2>
          <p>Upload an annual report PDF with a DCF workbook or an AI-written note. Or run the sample files first:
            a fictional company with 15 planted mistakes, so you can see what FinAudit finds.</p>
          <button className="btn primary" onClick={sample} disabled={busy}>Run the sample audit</button>
        </div>
      )}
      {rows && rows.length > 0 && (
        <div className="panel">
          <table className="table">
            <thead><tr><th>Annual report</th><th>Checked</th><th className="n">Errors</th><th className="n">Warnings</th>
              <th className="n">Verified</th><th className="n">Reviewed</th><th>Created</th><th><span className="sr">Delete</span></th></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} className="clickable" onClick={() => go(`/audit/${r.id}`)}>
                  <td><a href={`#/audit/${r.id}`} onClick={(e) => e.stopPropagation()}>{r.report}</a>
                    {r.sample && <span className="chip quiet">sample</span>}</td>
                  <td className="ink2">{r.analyses.join(", ") || "Report only"}</td>
                  <td className="n">{r.summary.errors ? <span className="chip error">{r.summary.errors}</span> : 0}</td>
                  <td className="n">{r.summary.warnings ? <span className="chip warn">{r.summary.warnings}</span> : 0}</td>
                  <td className="n">{r.summary.verified}</td>
                  <td className="n">{r.reviewed} of {r.summary.errors + r.summary.warnings}</td>
                  <td className="ink2">{new Date(r.created).toLocaleString()}</td>
                  <td><button className="icon-btn" aria-label={`Delete audit of ${r.report}`}
                    onClick={(e) => { e.stopPropagation(); del(r); }}><Trash2 size={16} strokeWidth={1.75} /></button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
