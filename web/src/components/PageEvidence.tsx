import { useEffect, useState } from "react";
import { sid, type Source } from "../api";

type Loaded = { url: string; w: number; h: number };
const cache = new Map<string, Promise<Loaded>>();

function loadPage(src: string): Promise<Loaded> {
  if (!cache.has(src)) {
    cache.set(src, fetch(src, { headers: { "X-Session-Id": sid() } }).then(async (r) => {
      if (!r.ok) throw new Error("Page could not be shown.");
      const w = Number(r.headers.get("x-page-width")), h = Number(r.headers.get("x-page-height"));
      return { url: URL.createObjectURL(await r.blob()), w, h };
    }));
  }
  return cache.get(src)!;
}

/** The real report page, with a highlighter mark over each cited figure. */
export function PageEvidence({ auditId, refs }: { auditId: string; refs: Source[] }) {
  const pages = [...new Set(refs.filter((r) => r.page).map((r) => r.page!))];
  const [page, setPage] = useState(pages[0]);
  const [img, setImg] = useState<Loaded | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { setPage(pages[0]); }, [pages.join(",")]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!page) return;
    setImg(null); setErr("");
    loadPage(`/api/audits/${auditId}/pages/${page}.png`).then(setImg).catch((e) => setErr(e.message));
  }, [auditId, page]);
  if (!pages.length) return null;
  const marks = refs.filter((r) => r.page === page && r.bbox);
  const focus = marks[0]?.bbox;
  return (
    <figure className="evidence">
      <figcaption>
        <span>Annual report, page {page}</span>
        {pages.length > 1 && (
          <span className="seg" role="group" aria-label="Report pages cited">
            {pages.map((p) => (
              <button key={p} aria-pressed={p === page} onClick={() => setPage(p)}>p. {p}</button>
            ))}
          </span>
        )}
      </figcaption>
      <div className="page-frame">
        {err && <p className="muted pad">{err}</p>}
        {img && (
          <div className="page-img" style={{ aspectRatio: `${img.w} / ${img.h}`,
            // scroll the cited line into the visible band
            transform: focus ? `translateY(${Math.max(0, Math.min(55, (focus[1] / img.h) * 100 - 20)) * -1}%)` : undefined }}>
            <img src={img.url} alt={`Page ${page} of the annual report`} />
            {marks.map((m, i) => {
              const [x0, y0, x1, y1] = m.bbox!;
              return <span key={i} className="mark" title={m.snippet} style={{
                left: `${(x0 / img.w) * 100 - 0.6}%`, top: `${(y0 / img.h) * 100 - 0.25}%`,
                width: `${((x1 - x0) / img.w) * 100 + 1.2}%`, height: `${((y1 - y0) / img.h) * 100 + 0.5}%` }} />;
            })}
          </div>
        )}
      </div>
    </figure>
  );
}
