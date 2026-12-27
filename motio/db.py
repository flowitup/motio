"""SQLite: nguồn theo dõi (watch), video đã thấy (clip), đăng nhập của connector.

Cơ sở dữ liệu cũ còn các bảng của thời Motio làm video (project, trend, channel, template, usage, drive_*): giữ nguyên,
không đọc, không xoá."""
import json
import sqlite3
import threading
import time

from .config import DATA

_DB = DATA / "motio.sqlite3"
_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS watch (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT, site TEXT,           -- channel | playlist | space | search · youtube | bilibili
  target TEXT,                    -- URL (kênh, playlist, không gian) hoặc từ khoá tìm
  name TEXT, rights TEXT DEFAULT 'unknown', enabled INTEGER DEFAULT 1,  -- rights: cột cũ, không dùng từ 2026-10-18
  created_at REAL, last_checked REAL, last_error TEXT,
  UNIQUE (site, target)
);
CREATE TABLE IF NOT EXISTS clip (
  id TEXT PRIMARY KEY,            -- "{site}:{video id}"
  watch_id INTEGER, site TEXT, url TEXT, title TEXT, title_fr TEXT, reason TEXT,
  uploader TEXT, duration REAL, views INTEGER, thumbnail TEXT, score INTEGER,
  first_seen REAL, status TEXT DEFAULT 'new',  -- new | old (có sẵn lúc thêm nguồn) | hidden | used
  project_id INTEGER
);
CREATE INDEX IF NOT EXISTS clip_feed ON clip (status, first_seen);
CREATE TABLE IF NOT EXISTS connector_client (  -- OAuth client của connector MCP (motio/connector_auth.py)
  client_id TEXT PRIMARY KEY, data TEXT, created_at REAL
);
CREATE TABLE IF NOT EXISTS connector_token (  -- chỉ lưu sha256 của token; kind: code | access | refresh
  hash TEXT PRIMARY KEY, kind TEXT, client_id TEXT, data TEXT, expires_at REAL, created_at REAL
);
"""


def conn() -> sqlite3.Connection:
    c = sqlite3.connect(_DB, check_same_thread=False, timeout=30)
    c.row_factory = sqlite3.Row
    return c


# Columns added after a table first shipped: installed databases get them with ALTER TABLE.
NEW_COLUMNS = {"clip": {"likes": "INTEGER", "pubdate": "REAL", "category": "TEXT", "rank": "INTEGER",
                        "picked_at": "REAL"},  # picked_at: chosen for Claude (connector), the video stays in the feed
               }


def _migrate(c: sqlite3.Connection) -> None:
    for table, cols in NEW_COLUMNS.items():
        have = {r[1] for r in c.execute(f"PRAGMA table_info({table})")}
        if not have:  # table not created yet (an old database in a test, for example)
            continue
        for name, decl in cols.items():
            if name not in have:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")


with conn() as _c:
    _c.executescript(SCHEMA)
    _migrate(_c)


# ---------- nguồn theo dõi (watch) và video mới (clip) ----------
WATCH_FIELDS = ("name", "enabled", "last_checked", "last_error")


def add_watch(kind: str, site: str, target: str, name: str) -> int:
    with _lock, conn() as c:
        return c.execute("INSERT INTO watch (kind, site, target, name, created_at) VALUES (?,?,?,?,?)",
                         (kind, site, target, name, time.time())).lastrowid


def find_watch(site: str, target: str) -> dict | None:
    with conn() as c:
        return _watch(c.execute("SELECT * FROM watch WHERE site=? AND target=?", (site, target)).fetchone())


def _watch(r) -> dict | None:
    if not r:
        return None
    w = dict(r)
    w.pop("rights", None)  # DB cũ còn cột rights: không trả ra (hết khai báo quyền nguồn, 2026-10-18)
    return {**w, "enabled": bool(r["enabled"])}


def get_watch(wid: int) -> dict | None:
    with conn() as c:
        return _watch(c.execute("SELECT * FROM watch WHERE id=?", (wid,)).fetchone())


def list_watches() -> list[dict]:
    """Mọi nguồn, kèm số video mới (chưa làm, chưa ẩn)."""
    with conn() as c:
        rows = c.execute("SELECT w.*, (SELECT COUNT(*) FROM clip WHERE watch_id=w.id AND status='new') AS new_count "
                         "FROM watch w ORDER BY w.id").fetchall()
    return [_watch(r) for r in rows]


def update_watch(wid: int, **fields) -> None:
    cols = [k for k in fields if k in WATCH_FIELDS]
    if not cols:
        return
    with _lock, conn() as c:
        c.execute(f"UPDATE watch SET {', '.join(f'{k}=?' for k in cols)} WHERE id=?",
                  (*(fields[k] for k in cols), wid))


def delete_watch(wid: int) -> None:
    """Xoá nguồn và các video của nó chưa dùng làm dự án."""
    with _lock, conn() as c:
        c.execute("DELETE FROM clip WHERE watch_id=? AND status != 'used'", (wid,))
        c.execute("DELETE FROM watch WHERE id=?", (wid,))


def known_clip_ids(ids: list[str]) -> set[str]:
    if not ids:
        return set()
    with conn() as c:
        return {r[0] for r in c.execute(f"SELECT id FROM clip WHERE id IN ({','.join('?' * len(ids))})", ids)}


def insert_clips(clips: list[dict]) -> None:
    now = time.time()
    keys = ("id", "watch_id", "site", "url", "title", "uploader", "duration", "views", "thumbnail", "status",
            "likes", "pubdate", "category", "rank")
    with _lock, conn() as c:
        c.executemany(f"INSERT OR IGNORE INTO clip ({', '.join(keys)}, first_seen) "
                      f"VALUES ({', '.join(':' + k for k in keys)}, :now)",
                      [{**{k: cl.get(k) for k in keys}, "now": now} for cl in clips])


def list_clips(status: str = "new", watch_id: int | None = None, limit: int = 200) -> list[dict]:
    sql = ("SELECT clip.*, watch.name AS watch_name, watch.kind AS watch_kind, watch.target AS watch_target "
           "FROM clip LEFT JOIN watch ON watch.id = clip.watch_id WHERE clip.status = ?")
    args: list = [status]
    if watch_id:
        sql += " AND clip.watch_id = ?"
        args.append(watch_id)
    sql += " ORDER BY clip.score IS NULL, clip.score DESC, clip.first_seen DESC LIMIT ?"
    with conn() as c:
        return [dict(r) for r in c.execute(sql, (*args, limit)).fetchall()]


def list_watch_clips(wid: int, limit: int = 300) -> list[dict]:
    """Every video seen from one source, whatever its status, newest upload first (no upload time: last)."""
    sql = ("SELECT clip.*, watch.name AS watch_name, watch.kind AS watch_kind, watch.target AS watch_target "
           "FROM clip LEFT JOIN watch ON watch.id = clip.watch_id WHERE clip.watch_id = ? "
           "ORDER BY clip.pubdate IS NULL, clip.pubdate DESC, clip.first_seen DESC LIMIT ?")
    with conn() as c:
        return [dict(r) for r in c.execute(sql, (wid, limit)).fetchall()]


def fill_pubdates(dates: dict[str, float]) -> None:
    """Upload times for videos stored without one."""
    if dates:
        with _lock, conn() as c:
            c.executemany("UPDATE clip SET pubdate=? WHERE id=? AND pubdate IS NULL",
                          [(ts, cid) for cid, ts in dates.items()])


def get_clip(cid: str) -> dict | None:
    with conn() as c:
        r = c.execute("SELECT clip.*, watch.name AS watch_name, watch.kind AS watch_kind, watch.target AS watch_target "
                      "FROM clip LEFT JOIN watch ON watch.id = clip.watch_id WHERE clip.id=?", (cid,)).fetchone()
    return dict(r) if r else None


def set_clip_status(cid: str, status: str, project_id: int | None = None) -> None:
    with _lock, conn() as c:
        c.execute("UPDATE clip SET status=?, project_id=COALESCE(?, project_id) WHERE id=?", (status, project_id, cid))


def set_clip_picked(cid: str, picked: bool) -> None:
    """Chosen for Claude (the connector's list_picked), or not any more."""
    with _lock, conn() as c:
        c.execute("UPDATE clip SET picked_at=? WHERE id=?", (time.time() if picked else None, cid))


def list_picked_clips(limit: int = 100) -> list[dict]:
    sql = ("SELECT clip.*, watch.name AS watch_name, watch.kind AS watch_kind, watch.target AS watch_target "
           "FROM clip LEFT JOIN watch ON watch.id = clip.watch_id WHERE clip.picked_at IS NOT NULL "
           "AND clip.status != 'used' ORDER BY clip.picked_at DESC LIMIT ?")
    with conn() as c:
        return [dict(r) for r in c.execute(sql, (limit,)).fetchall()]


def list_recent_clips(since: float, watch_id: int | None = None, limit: int = 50) -> list[dict]:
    """New videos first seen after `since` (the connector's list_new_videos), best score first."""
    sql = ("SELECT clip.*, watch.name AS watch_name, watch.kind AS watch_kind, watch.target AS watch_target "
           "FROM clip LEFT JOIN watch ON watch.id = clip.watch_id WHERE clip.status = 'new' AND clip.first_seen >= ?")
    args: list = [since]
    if watch_id:
        sql += " AND clip.watch_id = ?"
        args.append(watch_id)
    sql += " ORDER BY clip.score IS NULL, clip.score DESC, clip.first_seen DESC LIMIT ?"
    with conn() as c:
        return [dict(r) for r in c.execute(sql, (*args, limit)).fetchall()]


# ---------- connector OAuth (motio/connector_auth.py) ----------
def connector_client_get(client_id: str) -> dict | None:
    with conn() as c:
        r = c.execute("SELECT data FROM connector_client WHERE client_id=?", (client_id,)).fetchone()
    return json.loads(r[0]) if r else None


def connector_client_put(client_id: str, data: dict) -> None:
    with _lock, conn() as c:
        c.execute("INSERT OR REPLACE INTO connector_client (client_id, data, created_at) VALUES (?, ?, ?)",
                  (client_id, json.dumps(data), time.time()))


def connector_token_put(h: str, kind: str, client_id: str, data: dict, expires_at: float | None) -> None:
    with _lock, conn() as c:
        c.execute("INSERT OR REPLACE INTO connector_token (hash, kind, client_id, data, expires_at, created_at) "
                  "VALUES (?, ?, ?, ?, ?, ?)", (h, kind, client_id, json.dumps(data), expires_at, time.time()))


def connector_token_get(h: str, kind: str) -> dict | None:
    """A token that has not expired (an expired one is deleted when it is asked for)."""
    with _lock, conn() as c:
        r = c.execute("SELECT data, expires_at FROM connector_token WHERE hash=? AND kind=?", (h, kind)).fetchone()
        if r and r[1] is not None and r[1] < time.time():
            c.execute("DELETE FROM connector_token WHERE hash=?", (h,))
            return None
    return json.loads(r[0]) if r else None


def connector_token_del(h: str) -> bool:
    with _lock, conn() as c:
        return c.execute("DELETE FROM connector_token WHERE hash=?", (h,)).rowcount > 0


def connector_tokens_del_grant(grant: str) -> None:
    """Every token of one sign-in (the access and refresh tokens a code or a refresh gave)."""
    with _lock, conn() as c:
        c.execute("DELETE FROM connector_token WHERE json_extract(data, '$.grant') = ?", (grant,))


def connector_revoke_all() -> int:
    """Signs every client out: tokens and registered clients go."""
    with _lock, conn() as c:
        n = c.execute("DELETE FROM connector_token WHERE kind != 'code' AND (expires_at IS NULL OR expires_at >= ?)",
                      (time.time(),)).rowcount
        c.execute("DELETE FROM connector_token")
        c.execute("DELETE FROM connector_client")
    return n


def connector_counts() -> dict:
    with conn() as c:
        now = time.time()
        clients = c.execute("SELECT COUNT(*) FROM connector_client").fetchone()[0]
        grants = c.execute("SELECT COUNT(DISTINCT json_extract(data, '$.grant')) FROM connector_token "
                           "WHERE kind='refresh' AND (expires_at IS NULL OR expires_at >= ?)", (now,)).fetchone()[0]
    return {"clients": clients, "sessions": grants}
