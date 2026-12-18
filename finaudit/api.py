"""HTTP API and the web interface."""
from __future__ import annotations

import os
import re
import shutil
import tempfile
import threading
import time
from collections import defaultdict, deque
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from finengine.llm import Judge
from finengine.readers.documents import ReadError, render_page
from pydantic import BaseModel

from . import __version__
from .audit import SHEET_TYPES, TEXT_TYPES, run_audit
from .export import to_csv, to_html
from .store import Store

DATA = Path(os.getenv("FINAUDIT_DATA", Path.home() / ".finaudit"))
SAMPLES = Path(os.getenv("FINAUDIT_SAMPLES", Path(__file__).resolve().parent.parent / "samples"))
WEB = Path(os.getenv("FINAUDIT_WEB", Path(__file__).resolve().parent.parent / "web" / "dist"))


SID = re.compile(r"^[a-f0-9]{32}$")


class Limiter:
    """At most `n` actions an hour per visitor, and three times that per network address."""

    def __init__(self, n: int):
        self.n, self.hits, self.lock = n, defaultdict(deque), threading.Lock()

    def check(self, *keys_and_caps: tuple[str, int]) -> None:
        now = time.time()
        with self.lock:
            for key, cap in keys_and_caps:
                q = self.hits[key]
                while q and q[0] < now - 3600:
                    q.popleft()
                if len(q) >= cap:
                    raise HTTPException(429, f"The public demo allows {self.n} audits an hour. Try again later, or run "
                                             "FinAudit on your own computer for unlimited use.")
            for key, _ in keys_and_caps:
                self.hits[key].append(now)


class Review(BaseModel):
    status: str
    note: str = ""


def create_app(data_dir: Path = DATA) -> FastAPI:
    data_dir.mkdir(parents=True, exist_ok=True)
    store = Store(data_dir / "finaudit.duckdb")
    files_dir = data_dir / "files"
    demo = os.getenv("FINAUDIT_DEMO") == "1"
    demo_hours = float(os.getenv("FINAUDIT_DEMO_HOURS", "24"))
    limiter = Limiter(int(os.getenv("FINAUDIT_DEMO_AUDITS_PER_HOUR", "10")))
    max_bytes = int(os.getenv("FINAUDIT_MAX_MB", "40" if demo else "60")) * 1024 * 1024
    app = FastAPI(title="FinAudit AI", version=__version__)
    app.state.store = store

    def visitor(request: Request) -> str | None:
        """In the public demo every browser has its own id; outside the demo there is one user."""
        if not demo:
            return None
        sid = request.headers.get("x-session-id") or request.query_params.get("sid") or ""
        if not SID.match(sid):
            raise HTTPException(400, "Your browser session is missing. Reload the page.")
        for aid in store.purge(demo_hours):
            shutil.rmtree(files_dir / aid, ignore_errors=True)
        return sid

    def mine(aid: str, who: str | None) -> None:
        owner = store.owner_of(aid)
        if owner is None or (who is not None and owner != who):
            raise HTTPException(404, "No audit with this id.")

    def limit(request: Request, who: str | None) -> None:
        if who:
            ip = (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "")).split(",")[0]
            limiter.check((who, limiter.n), ("ip:" + ip, limiter.n * 3))

    @app.middleware("http")
    async def headers(request: Request, call_next):
        resp = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "same-origin"
        return resp
    try:
        judge = Judge.from_env()
    except RuntimeError:
        judge = None

    @app.exception_handler(ReadError)
    async def read_error(_, exc: ReadError):
        return JSONResponse({"detail": str(exc)}, status_code=422)

    @app.get("/api/health")
    def health():
        return {"ok": True, "version": __version__, "ai": f"{judge.provider}: {judge.model}" if judge else "off",
                "demo": demo, "demo_hours": int(demo_hours), "max_mb": max_bytes >> 20}

    async def _save(up: UploadFile, folder: Path, allowed: set[str]) -> tuple[Path, str]:
        name = Path(up.filename or "file").name
        if Path(name).suffix.lower() not in allowed:
            raise HTTPException(422, f"{name}: this file type is not supported. Use {', '.join(sorted(allowed))}.")
        dest = folder / name
        size = 0
        with dest.open("wb") as fh:
            while chunk := await up.read(1 << 20):
                size += len(chunk)
                if size > max_bytes:
                    raise HTTPException(413, f"{name} is larger than {max_bytes // (1 << 20)} MB.")
                fh.write(chunk)
        if size == 0:
            raise HTTPException(422, f"{name} is empty.")
        return dest, name

    def _finish(report: tuple[Path, str], analyses: list[tuple[Path, str]], sample=False, who=None):
        res = run_audit(report, analyses, judge).to_dict()
        aid = store.add(res, is_sample=sample, owner=who)
        keep = files_dir / aid
        keep.mkdir(parents=True, exist_ok=True)
        shutil.copy(report[0], keep / "report.pdf")
        return store.get(aid)

    @app.post("/api/audits")
    async def create(request: Request, report: UploadFile = File(...), analyses: list[UploadFile] = File(default=[]),
                     who: str | None = Depends(visitor)):
        limit(request, who)
        if len(analyses) > 10:
            raise HTTPException(422, "Upload at most 10 files to check at a time.")
        tmp = Path(tempfile.mkdtemp())
        try:
            r = await _save(report, tmp, {".pdf"})
            a = []
            for i, up in enumerate(analyses):
                sub = tmp / str(i)
                sub.mkdir()
                a.append(await _save(up, sub, SHEET_TYPES | TEXT_TYPES))
            return _finish(r, a, who=who)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    @app.post("/api/audits/sample")
    def sample(request: Request, who: str | None = Depends(visitor)):
        limit(request, who)
        need = ["meghna_annual_report_with_error.pdf", "meghna_dcf_with_errors.xlsx", "meghna_ai_note_with_errors.md"]
        if not all((SAMPLES / n).exists() for n in need):
            raise HTTPException(404, "The sample files are not installed.")
        return _finish((SAMPLES / need[0], need[0]), [(SAMPLES / n, n) for n in need[1:]], sample=True, who=who)

    @app.get("/api/audits")
    def list_audits(who: str | None = Depends(visitor)):
        return store.list(who)

    @app.get("/api/audits/{aid}")
    def get(aid: str, who: str | None = Depends(visitor)):
        mine(aid, who)
        res = store.get(aid)
        if not res:
            raise HTTPException(404, "No audit with this id.")
        return res

    @app.delete("/api/audits/{aid}")
    def delete(aid: str, who: str | None = Depends(visitor)):
        mine(aid, who)
        if not store.delete(aid):
            raise HTTPException(404, "No audit with this id.")
        shutil.rmtree(files_dir / aid, ignore_errors=True)
        return {"deleted": aid}

    @app.put("/api/audits/{aid}/findings/{fid}/review")
    def review(aid: str, fid: str, body: Review, who: str | None = Depends(visitor)):
        mine(aid, who)
        if body.status not in ("open", "confirmed", "rejected"):
            raise HTTPException(422, "Status must be open, confirmed or rejected.")
        res = store.get(aid)
        if not res or not any(f["id"] == fid for f in res["findings"]):
            raise HTTPException(404, "No such finding.")
        store.review(aid, fid, body.status, body.note[:2000])
        return next(f for f in store.get(aid)["findings"] if f["id"] == fid)

    @app.get("/api/audits/{aid}/pages/{page}.png")
    def page(aid: str, page: int, who: str | None = Depends(visitor)):
        mine(aid, who)
        pdf = files_dir / aid / "report.pdf"
        if not pdf.exists():
            raise HTTPException(404, "Report file not found.")
        png, w, h = render_page(pdf, page, 2.0)
        return Response(png, media_type="image/png", headers={"X-Page-Width": str(w), "X-Page-Height": str(h),
                                                              "Cache-Control": "max-age=86400"})

    @app.get("/api/audits/{aid}/export.csv")
    def csv_(aid: str, who: str | None = Depends(visitor)):
        res = get(aid, who)
        return PlainTextResponse(to_csv(res), media_type="text/csv", headers={
            "Content-Disposition": f'attachment; filename="finaudit-{aid}.csv"'})

    @app.get("/api/audits/{aid}/export.json")
    def json_(aid: str, who: str | None = Depends(visitor)):
        return JSONResponse(get(aid, who), headers={"Content-Disposition": f'attachment; filename="finaudit-{aid}.json"'})

    @app.get("/api/audits/{aid}/report.html", response_class=HTMLResponse)
    def html_(aid: str, who: str | None = Depends(visitor)):
        return to_html(get(aid, who))

    if WEB.exists():
        app.mount("/assets", StaticFiles(directory=WEB / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            if path.startswith("api/"):
                raise HTTPException(404)
            return FileResponse(WEB / "index.html")

    return app


app = create_app() if os.getenv("FINAUDIT_NO_APP") is None else None
