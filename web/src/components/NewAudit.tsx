import { useRef, useState, type DragEvent } from "react";
import { FileText, FileSpreadsheet, X } from "lucide-react";
import { api } from "../api";
import { go } from "../App";

function Drop({ label, hint, accept, multiple, files, onFiles }: {
  label: string; hint: string; accept: string; multiple?: boolean; files: File[]; onFiles: (f: File[]) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const take = (list: FileList | null) => {
    if (!list) return;
    const ok = Array.from(list).filter((f) => accept.split(",").some((a) => f.name.toLowerCase().endsWith(a.trim())));
    onFiles(multiple ? [...files, ...ok].slice(0, 10) : ok.slice(0, 1));
  };
  return (
    <div>
      <p className="field-label">{label}</p>
      <div className={over ? "drop over" : "drop"} role="button" tabIndex={0}
        onClick={() => input.current?.click()}
        onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && input.current?.click()}
        onDragOver={(e: DragEvent) => { e.preventDefault(); setOver(true); }}
        onDragLeave={() => setOver(false)}
        onDrop={(e: DragEvent) => { e.preventDefault(); setOver(false); take(e.dataTransfer.files); }}>
        <p><b>Drop {multiple ? "files" : "the file"} here</b> or click to choose</p>
        <p className="muted">{hint}</p>
        <input ref={input} type="file" hidden accept={accept} multiple={multiple} onChange={(e) => take(e.target.files)} />
      </div>
      {files.length > 0 && (
        <ul className="files">
          {files.map((f, i) => (
            <li key={f.name + i}>
              {f.name.endsWith(".xlsx") || f.name.endsWith(".xlsm") ? <FileSpreadsheet size={16} strokeWidth={1.75} /> : <FileText size={16} strokeWidth={1.75} />}
              <span>{f.name}</span><span className="muted">{(f.size / 1024 / 1024).toFixed(1)} MB</span>
              <button className="icon-btn" aria-label={`Remove ${f.name}`} onClick={() => onFiles(files.filter((_, j) => j !== i))}>
                <X size={14} /></button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function NewAudit() {
  const [report, setReport] = useState<File[]>([]);
  const [analyses, setAnalyses] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const run = async () => {
    setBusy(true); setErr("");
    try { go(`/audit/${(await api.create(report[0], analyses)).id}`); }
    catch (e) { setErr((e as Error).message); setBusy(false); }
  };
  return (
    <div className="page narrow">
      <header className="page-head"><div>
        <h1>New audit</h1>
        <p className="lede">FinAudit reads the report's financial statements, then checks every number, calculation and claim
          in your files against them. Files stay on this machine.</p>
      </div></header>
      <div className="form">
        <Drop label="Annual report" hint="PDF with selectable text, up to 60 MB" accept=".pdf" files={report} onFiles={setReport} />
        <Drop label="Files to check" multiple hint="DCF or valuation workbook (.xlsx), or a written analysis (.pdf, .docx, .md, .txt). Up to 10."
          accept=".xlsx,.xlsm,.pdf,.docx,.md,.txt" files={analyses} onFiles={setAnalyses} />
        {err && <p className="alert" role="alert">{err}</p>}
        <div className="actions">
          <button className="btn primary" disabled={!report.length || busy} onClick={run}>
            {busy ? "Checking…" : analyses.length ? "Run audit" : "Check the report only"}
          </button>
          <a className="btn quiet" href="#/">Cancel</a>
        </div>
      </div>
    </div>
  );
}
