"""The Jobs screen: every piece of work Motio runs, in one list (owner, 2026-12-29, from Poiiky's "Theo dõi tiến
trình"): downloads (one video, or a bulk download), their copy to Google Drive, dubs and the parts cut from them,
optimizer jobs and scans. Nothing is stored here: each kind is read from where it already lives.

Every job: {kind, id, title, status, step, pct, message, error, at, link, batch, retry}. status is one of STATUSES:
waiting, running, done, failed, stopped.
"""
import json
import time

from . import connector, db, scan, scan_history

STATUSES = ("waiting", "running", "done", "failed", "stopped")
KINDS = ("download", "drive", "dub", "parts", "optimize", "scan")
MAX_DOWNLOADS = 300
_MAP = {"queued": "waiting", "draft": "waiting", "review": "done", "running": "running", "done": "done",
        "failed": "failed", "stopped": "stopped"}


def _downloads() -> list[dict]:
    out: list[dict] = []
    running = dict(connector.running())
    root = connector.folder_root()
    files = sorted(root.glob("*/state.json"), key=lambda f: f.stat().st_mtime, reverse=True)[:MAX_DOWNLOADS] \
        if root.is_dir() else []
    seen: set[str] = set()
    for f in files:
        try:
            st = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        cid = st.get("cid")
        if not cid or cid in running:  # an older download without its id is not shown; a running one comes below
            continue
        seen.add(cid)
        ok = st.get("status") == "ready"
        out.append({"kind": "download", "id": cid, "title": st.get("title") or cid, "status": "done" if ok else
                    "failed", "step": None, "pct": 100 if ok else None, "message": None,
                    "error": st.get("error"), "at": st.get("at"), "link": st.get("url"), "batch": st.get("batch"),
                    "size_mb": st.get("size_mb"), "retry": not ok})
        d = st.get("drive")
        if d:
            out.append({"kind": "drive", "id": cid, "title": st.get("title") or cid,
                        "status": "done" if d.get("status") == "copied" else "failed", "step": None, "pct": None,
                        "message": d.get("folder"), "error": d.get("error"), "at": d.get("at") or st.get("at"),
                        "link": d.get("link"), "batch": st.get("batch"), "retry": d.get("status") != "copied"})
    clips = {c: db.get_clip(c) for c in running}
    for cid, at in running.items():
        clip = clips.get(cid) or {}
        out.append({"kind": "download", "id": cid, "title": clip.get("title") or cid, "status": "running",
                    "step": None, "pct": None, "message": None, "error": None, "at": at, "link": clip.get("url"),
                    "batch": connector._batch_of.get(cid), "retry": False})
    return out


def _work(kind: str, rows: list[dict]) -> list[dict]:
    out = []
    for r in rows:
        meta = r.get("meta") or {}
        out.append({"kind": kind, "id": str(r["id"]), "title": r.get("title") or r.get("link") or f"#{r['id']}",
                    "status": _MAP.get(r.get("status") or "", "waiting"), "step": r.get("step"), "pct": r.get("pct"),
                    "message": r.get("message"), "error": r.get("error"), "at": r.get("updated_at") or
                    r.get("created_at"), "link": f"/{'dubs' if kind == 'dub' else kind}/{r['id']}", "batch": None,
                    "retry": False})
        if kind == "dub":
            for p in meta.get("parts") or []:
                if not isinstance(p, dict) or not p.get("status"):
                    continue
                out.append({"kind": "parts", "id": f"{r['id']}:{p.get('id')}",
                            "title": f"{r.get('title') or '#' + str(r['id'])} · {p.get('title') or p.get('id')}",
                            "status": _MAP.get(p["status"], "waiting"), "step": None, "pct": p.get("pct"),
                            "message": None, "error": p.get("error"), "at": r.get("updated_at"),
                            "link": f"/dubs/{r['id']}", "batch": None, "retry": False, "dub": r["id"]})
    return out


def _scans() -> list[dict]:
    out = []
    with scan._lock:
        live = [dict(j) for j in scan._jobs.values() if j["status"] == "running"]
    for j in live:
        out.append({"kind": "scan", "id": j["id"], "title": f"{j['site']} · {', '.join(j['lines'])[:120]}",
                    "status": "running", "step": j["mode"], "pct": None, "message": j.get("message"),
                    "error": None, "at": j["created_at"], "link": None, "batch": None, "retry": False,
                    "count": len(j.get("rows") or [])})
    for r in scan_history.runs(limit=50):
        out.append({"kind": "scan", "id": r["id"], "title": f"{r['site']} · {', '.join(r['lines'])[:120]}",
                    "status": _MAP.get(r["status"], "done"), "step": r["mode"], "pct": None, "message": None,
                    "error": None, "at": r["finished_at"] or r["created_at"], "link": None, "batch": None,
                    "retry": False, "count": r["total"]})
    return out


def collect(kind: str = "", status: str = "") -> dict:
    """{"jobs", "counts": {total, waiting, running, done, failed, stopped}, "kinds": {kind: n}}, newest first."""
    from . import dub, optimize

    jobs = _downloads() + _work("dub", dub.list_all(100)) + _work("optimize", optimize.list_all(100)) + _scans()
    jobs.sort(key=lambda j: (j["status"] != "running", -(j.get("at") or 0)))
    counts = {s: sum(1 for j in jobs if j["status"] == s) for s in STATUSES}
    kinds = {k: sum(1 for j in jobs if j["kind"] == k) for k in KINDS}
    if kind:
        jobs = [j for j in jobs if j["kind"] == kind]
    if status:
        jobs = [j for j in jobs if j["status"] == status]
    return {"jobs": jobs[:500], "counts": {"total": sum(counts.values()), **counts}, "kinds": kinds,
            "at": time.time()}
