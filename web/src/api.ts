export type Source = {
  file: string; page: number | null; cell: string | null; line: number | null;
  bbox: [number, number, number, number] | null; snippet: string; where: string;
};
export type CalcInput = { name: string; value: string; display: string; source: Source | null };
export type Calc = { formula: string; inputs: CalcInput[]; result: string; display: string; steps: string[] };
export type Severity = "error" | "warning" | "info";
export type ReviewStatus = "open" | "confirmed" | "rejected";
export type Finding = {
  id: string; check: string; check_name: string; severity: Severity; title: string; detail: string;
  file: string; location: string; claim: string; evidence: Source[]; confidence: number;
  confidence_label: "High" | "Medium" | "Low"; calc: Calc | null; also: string[];
  review: ReviewStatus; review_note: string;
};
export type Verified = { file: string; location: string; claim: string; how: string; evidence: Source[]; calc: Calc | null };
export type Fact = { metric: string; year: number; label: string; value: string; display: string; source: Source };
export type Audit = {
  id: string; created: string; sample: boolean;
  summary: { errors: number; warnings: number; info: number; verified: number; not_checked: number };
  report: { name: string; pages: number; basis: string; years: number[]; pages_without_text: number[]; facts: Fact[] };
  analyses: { name: string; kind: string }[];
  findings: Finding[]; verified: Verified[];
  not_checked: { file: string; location: string; claim: string; reason: string }[];
  notes: string[];
};
export type AuditRow = {
  id: string; created: string; report: string; analyses: string[]; sample: boolean; reviewed: number;
  summary: Audit["summary"];
};


/** Public demo: each browser has its own id, sent with every request so visitors never see each other's work. */
export function sid(): string {
  const make = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");
  try {
    let v = window.localStorage.getItem("sid");
    if (!v || !/^[a-f0-9]{32}$/.test(v)) { v = make(); window.localStorage.setItem("sid", v); }
    return v;
  } catch {
    const w = window as unknown as { __sid?: string };
    return (w.__sid ??= make());
  }
}
export const withSid = (url: string) => `${url}${url.includes("?") ? "&" : "?"}sid=${sid()}`;

async function call<T>(url: string, init?: RequestInit): Promise<T> {
  const r = await fetch(url, { ...init, headers: { ...(init?.headers ?? {}), "X-Session-Id": sid() } });
  if (!r.ok) {
    let msg = `The server returned ${r.status}.`;
    try { msg = (await r.json()).detail ?? msg; } catch { /* not JSON */ }
    throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return r.json() as Promise<T>;
}

export const api = {
  health: () => call<{ ai: string; version: string; demo: boolean; demo_hours: number; max_mb: number }>("/api/health"),
  list: () => call<AuditRow[]>("/api/audits"),
  get: (id: string) => call<Audit>(`/api/audits/${id}`),
  sample: () => call<Audit>("/api/audits/sample", { method: "POST" }),
  create: (report: File, analyses: File[]) => {
    const fd = new FormData();
    fd.append("report", report);
    analyses.forEach((f) => fd.append("analyses", f));
    return call<Audit>("/api/audits", { method: "POST", body: fd });
  },
  remove: (id: string) => call<{ deleted: string }>(`/api/audits/${id}`, { method: "DELETE" }),
  review: (id: string, fid: string, status: ReviewStatus, note: string) =>
    call<Finding>(`/api/audits/${id}/findings/${fid}/review`, {
      method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ status, note }),
    }),
};
