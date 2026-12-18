"""Saved audits and review decisions, in one DuckDB file."""
from __future__ import annotations

import json
import threading
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import duckdb


class Store:
    def __init__(self, path: str | Path):
        self.path = str(path)
        self.lock = threading.Lock()
        self.db = duckdb.connect(self.path)
        self.db.execute("""
            create table if not exists audits (
                id varchar primary key, created timestamp, report_name varchar,
                analyses json, summary json, result json, is_sample boolean default false);
            create table if not exists reviews (
                audit_id varchar, finding_id varchar, status varchar, note varchar, updated timestamp,
                primary key (audit_id, finding_id));
        """)
        cols = [r[0] for r in self.db.execute("describe audits").fetchall()]
        if "owner" not in cols:
            self.db.execute("alter table audits add column owner varchar")

    def add(self, result: dict, is_sample: bool = False, owner: str | None = None) -> str:
        aid = uuid.uuid4().hex[:12]
        with self.lock:
            self.db.execute("insert into audits (id, created, report_name, analyses, summary, result, is_sample, owner) "
                            "values (?, ?, ?, ?, ?, ?, ?, ?)", [
                aid, datetime.now(UTC).replace(tzinfo=None), result["report"]["name"],
                json.dumps([a["name"] for a in result["analyses"]]), json.dumps(result["summary"]),
                json.dumps(result), is_sample, owner])
        return aid

    def owner_of(self, aid: str) -> str | None:
        with self.lock:
            r = self.db.execute("select coalesce(owner, '') from audits where id = ?", [aid]).fetchone()
        return None if r is None else r[0]

    def purge(self, hours: float) -> list[str]:
        """Delete audits older than `hours`. Returns their ids so their files can go too."""
        with self.lock:
            old = [r[0] for r in self.db.execute(
                "select id from audits where created < ?", [datetime.now(UTC).replace(tzinfo=None) - timedelta(hours=hours)]).fetchall()]
            for aid in old:
                self.db.execute("delete from reviews where audit_id = ?", [aid])
                self.db.execute("delete from audits where id = ?", [aid])
        return old

    def list(self, owner: str | None = None) -> list[dict]:
        with self.lock:
            rows = self.db.execute("select id, created, report_name, analyses, summary, is_sample from audits "
                                   + ("where owner = ? " if owner is not None else "") + "order by created desc",
                                   [owner] if owner is not None else []).fetchall()
            counts = dict(self.db.execute("select audit_id, count(*) from reviews where status != 'open' "
                                          "group by audit_id").fetchall())
        return [{"id": r[0], "created": r[1].isoformat() + "Z", "report": r[2], "analyses": json.loads(r[3]),
                 "summary": json.loads(r[4]), "sample": r[5], "reviewed": counts.get(r[0], 0)} for r in rows]

    def get(self, aid: str) -> dict | None:
        with self.lock:
            row = self.db.execute("select result, created, is_sample from audits where id = ?", [aid]).fetchone()
            if not row:
                return None
            reviews = {r[0]: (r[1], r[2], r[3]) for r in self.db.execute(
                "select finding_id, status, note, updated from reviews where audit_id = ?", [aid]).fetchall()}
        res = json.loads(row[0])
        for f in res["findings"]:
            if f["id"] in reviews:
                st, note, upd = reviews[f["id"]]
                f.update(review=st, review_note=note or "", reviewed_at=upd.isoformat() + "Z")
        res.update(id=aid, created=row[1].isoformat() + "Z", sample=row[2])
        return res

    def review(self, aid: str, fid: str, status: str, note: str) -> None:
        with self.lock:
            self.db.execute("insert or replace into reviews values (?, ?, ?, ?, ?)",
                            [aid, fid, status, note, datetime.now(UTC).replace(tzinfo=None)])

    def delete(self, aid: str) -> bool:
        with self.lock:
            n = self.db.execute("select count(*) from audits where id = ?", [aid]).fetchone()[0]
            self.db.execute("delete from reviews where audit_id = ?", [aid])
            self.db.execute("delete from audits where id = ?", [aid])
        return bool(n)
