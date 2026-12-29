"""Scan history: every finished scan is kept in the database, by platform, and can be opened again (owner, 2026-12-29,
from Poiiky's "Lịch sử quét"). Scanning the same lines again compares with the last run and says which videos gained
the most views since: `gain` (views since then) and `gain_h` (views per hour since then), so a niche that is heating
up shows before it tops the views (owner, 2026-12-29: "tìm được niche giữa các trends đang hot dần dần").

A run is the scan of one platform, one mode and its lines; "Scan next" adds its batch to the same run. The newest KEEP
runs are kept.
"""
import json
import time

from . import db

KEEP = 200
LIST_MAX = 200


def query_of(lines: list[str]) -> str:
    """The lines a run is compared by: same words, same order, case ignored."""
    return "\n".join(" ".join(x.split()).lower() for x in lines)


def _previous(site: str, mode: str, query: str, run_id: str) -> dict | None:
    with db.conn() as c:
        r = c.execute("SELECT id, rows, finished_at, created_at FROM scan_run WHERE site=? AND mode=? AND query=? "
                      "AND id != ? AND status='done' ORDER BY created_at DESC LIMIT 1",
                      (site, mode, query, run_id)).fetchone()
    return dict(r) if r else None


def compare(rows: list[dict], before: dict | None, now: float) -> tuple[list[dict], dict | None]:
    """The rows with `gain`, `gain_h` and `fresh` (not in the run before) against the run `before`."""
    if not before:
        return rows, None
    try:
        old = {r["id"]: r for r in json.loads(before["rows"] or "[]")}
    except (ValueError, TypeError, KeyError):
        return rows, None
    at = before.get("finished_at") or before.get("created_at") or now
    hours = max((now - at) / 3600, 1 / 60)
    out = []
    for r in rows:
        prev = old.get(r["id"])
        if prev is None:
            out.append({**r, "gain": None, "gain_h": None, "fresh": True})
            continue
        if isinstance(r.get("views"), int) and isinstance(prev.get("views"), int):
            gain = max(r["views"] - prev["views"], 0)
            out.append({**r, "gain": gain, "gain_h": round(gain / hours, 1), "fresh": False})
        else:
            out.append({**r, "gain": None, "gain_h": None, "fresh": False})
    return out, {"run_id": before["id"], "at": at}


def save(job: dict) -> dict:
    """Keep a finished scan (`job` as scan.view gives it) and return its rows compared with the run before."""
    run_id = job.get("run_id") or job["id"]
    query = query_of(job["lines"])
    now = job.get("finished_at") or time.time()
    rows, versus = compare(job["rows"], _previous(job["site"], job["mode"], query, run_id), now)
    keys = ("limit", "keyword", "lang", "days", "country", "translate", "translated", "offset", "more", "window")
    params = {k: job.get(k) for k in keys}
    params["versus"] = versus
    with db._lock, db.conn() as c:
        created = c.execute("SELECT created_at FROM scan_run WHERE id=?", (run_id,)).fetchone()
        c.execute("INSERT OR REPLACE INTO scan_run (id, site, mode, lines, query, status, total, read, rows, errors, "
                  "params, created_at, finished_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                  (run_id, job["site"], job["mode"], json.dumps(job["lines"], ensure_ascii=False), query,
                   job["status"], len(rows), job.get("read") or 0, json.dumps(rows, ensure_ascii=False),
                   json.dumps(job.get("errors") or [], ensure_ascii=False), json.dumps(params, ensure_ascii=False),
                   created[0] if created else job.get("created_at") or now, now))
        c.execute("DELETE FROM scan_run WHERE id NOT IN (SELECT id FROM scan_run ORDER BY created_at DESC LIMIT ?)",
                  (KEEP,))
    return {"rows": rows, "versus": versus}


def runs(site: str | None = None, limit: int = LIST_MAX) -> list[dict]:
    """The runs, newest first, without their rows: id, site, mode, lines, status, total, read, created_at,
    finished_at, translated."""
    sql = "SELECT id, site, mode, lines, status, total, read, params, created_at, finished_at FROM scan_run"
    args: list = []
    if site:
        sql += " WHERE site=?"
        args.append(site)
    sql += " ORDER BY created_at DESC LIMIT ?"
    with db.conn() as c:
        rows = [dict(r) for r in c.execute(sql, (*args, limit)).fetchall()]
    out = []
    for r in rows:
        params = json.loads(r.pop("params") or "{}")
        out.append({**r, "lines": json.loads(r["lines"] or "[]"), "translated": params.get("translated") or {},
                    "keyword": params.get("keyword") or ""})
    return out


def counts() -> dict[str, int]:
    with db.conn() as c:
        return {r[0]: r[1] for r in c.execute("SELECT site, COUNT(*) FROM scan_run GROUP BY site")}


def get(run_id: str) -> dict:
    """One run with its rows, shaped like a finished scan (scan.view). KeyError when it is gone."""
    with db.conn() as c:
        r = c.execute("SELECT * FROM scan_run WHERE id=?", (run_id,)).fetchone()
    if not r:
        raise KeyError(run_id)
    d = dict(r)
    params = json.loads(d.pop("params") or "{}")
    return {"id": d["id"], "run_id": d["id"], "site": d["site"], "mode": d["mode"],
            "lines": json.loads(d["lines"] or "[]"), "status": d["status"], "rows": json.loads(d["rows"] or "[]"),
            "errors": json.loads(d["errors"] or "[]"), "read": d["read"], "created_at": d["created_at"],
            "finished_at": d["finished_at"], "message": None, "saved": True,
            **{k: params.get(k) for k in ("limit", "keyword", "lang", "days", "country", "offset", "versus",
                                          "translate", "window")},
            "translated": params.get("translated") or {}, "more": False}

