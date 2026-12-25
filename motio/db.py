"""SQLite cho MVP (bảng trend, project, watch, clip, channel). Giai đoạn 1 chuyển sang Postgres."""
import json
import sqlite3
import threading
import time

from .config import DATA
from .i18n import tr

_DB = DATA / "motio.sqlite3"
_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS trend (
  id TEXT PRIMARY KEY,            -- "{source}:{ext_id}"
  source TEXT, ext_id TEXT, url TEXT,
  title_zh TEXT, title_fr TEXT, angle TEXT, reason TEXT,
  keywords TEXT,                  -- JSON {"zh": [...], "en": [...], "fr": [...]}
  score INTEGER DEFAULT 0, rank INTEGER,
  first_seen REAL, last_seen REAL, status TEXT DEFAULT 'new'
);
CREATE TABLE IF NOT EXISTS project (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  trend_id TEXT, mode TEXT DEFAULT 'news', title TEXT,
  status TEXT DEFAULT 'queued',   -- queued | running | done | failed
  step TEXT, pct INTEGER DEFAULT 0, log TEXT DEFAULT '',
  meta TEXT DEFAULT '{}', created_at REAL, updated_at REAL
);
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
CREATE TABLE IF NOT EXISTS channel (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  data TEXT DEFAULT '{}',         -- JSON hồ sơ kênh (motio/channels.py); dự án trỏ tới bằng meta.channel
  is_default INTEGER DEFAULT 0,
  created_at REAL, updated_at REAL
);
CREATE TABLE IF NOT EXISTS template (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  data TEXT DEFAULT '{}',         -- JSON mẫu video của người dùng (motio/templates.py); mẫu dựng sẵn nằm trong code
  created_at REAL, updated_at REAL
);
CREATE TABLE IF NOT EXISTS usage (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at REAL, kind TEXT,             -- tts (ElevenLabs), clip (fal), llm (Claude API); motio/usage.py
  chars INTEGER, usd REAL,        -- số ký tự đã gửi, tiền ước lượng lúc gọi
  project_id INTEGER, channel_id INTEGER, ref TEXT,  -- dự án / kênh đang chạy; ref: công cụ lẻ ("tool:<job>")
  model TEXT, voice TEXT
);
CREATE INDEX IF NOT EXISTS usage_at ON usage (at);
CREATE INDEX IF NOT EXISTS usage_project ON usage (project_id);
CREATE TABLE IF NOT EXISTS drive_file (  -- file đã đưa lên Google Drive (motio/drive.py); rel = đường dẫn tính từ DATA
  rel TEXT PRIMARY KEY, file_id TEXT, size INTEGER, mtime_ns INTEGER, md5 TEXT, at REAL
);
CREATE TABLE IF NOT EXISTS drive_folder (  -- thư mục Drive đã tạo / tìm thấy, theo đường dẫn
  path TEXT PRIMARY KEY, file_id TEXT
);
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
               "usage": {"tokens_in": "INTEGER", "tokens_out": "INTEGER"}}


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


def _row(r):
    if r is None:
        return None
    d = dict(r)
    for k in ("keywords", "meta"):
        if k in d and isinstance(d[k], str):
            try:
                d[k] = json.loads(d[k] or "{}")
            except json.JSONDecodeError:
                d[k] = {}
    return d


# ---------- trend ----------
def known_trend_ids() -> set[str]:
    with conn() as c:
        return {r[0] for r in c.execute("SELECT id FROM trend")}


def upsert_trend(t: dict) -> None:
    now = time.time()
    with _lock, conn() as c:
        c.execute(
            """INSERT INTO trend (id, source, ext_id, url, title_zh, title_fr, angle, reason, keywords,
                                  score, rank, first_seen, last_seen)
               VALUES (:id, :source, :ext_id, :url, :title_zh, :title_fr, :angle, :reason, :keywords,
                       :score, :rank, :now, :now)
               ON CONFLICT(id) DO UPDATE SET last_seen=:now, rank=:rank,
                 title_fr=COALESCE(:title_fr, title_fr), angle=COALESCE(:angle, angle),
                 reason=COALESCE(:reason, reason), keywords=COALESCE(:keywords, keywords),
                 score=COALESCE(:score, score)""",
            {**{k: t.get(k) for k in ("id", "source", "ext_id", "url", "title_zh", "title_fr",
                                        "angle", "reason", "score", "rank")},
             "keywords": json.dumps(t["keywords"], ensure_ascii=False) if t.get("keywords") else None,
             "now": now})


def touch_trend(tid: str, rank: int) -> None:
    with _lock, conn() as c:
        c.execute("UPDATE trend SET last_seen=?, rank=? WHERE id=?", (time.time(), rank, tid))


def list_trends(hours: float = 24, limit: int = 60, source: str | None = None) -> list[dict]:
    since = time.time() - hours * 3600
    sql, args = "SELECT * FROM trend WHERE last_seen >= ? AND title_fr IS NOT NULL", [since]
    if source:
        sql += " AND source = ?"
        args.append(source)
    with conn() as c:
        rows = c.execute(sql + " ORDER BY score DESC, last_seen DESC LIMIT ?", (*args, limit)).fetchall()
    return [_row(r) for r in rows]


def get_trend(tid: str) -> dict | None:
    with conn() as c:
        return _row(c.execute("SELECT * FROM trend WHERE id=?", (tid,)).fetchone())


# ---------- project ----------
def create_project(trend_id: str | None, title: str, mode: str = "news") -> int:
    now = time.time()
    with _lock, conn() as c:
        cur = c.execute("INSERT INTO project (trend_id, mode, title, created_at, updated_at) VALUES (?,?,?,?,?)",
                        (trend_id, mode, title, now, now))
        c.execute("UPDATE trend SET status='used' WHERE id=?", (trend_id,))
        return cur.lastrowid


def update_project(pid: int, *, status=None, step=None, pct=None, log=None, meta=None) -> None:
    with _lock, conn() as c:
        p = c.execute("SELECT log, meta FROM project WHERE id=?", (pid,)).fetchone()
        new_log = p["log"] + (time.strftime("%H:%M:%S ") + log + "\n" if log else "")
        m = json.loads(p["meta"] or "{}")
        if meta:
            m.update(meta)
        c.execute(
            "UPDATE project SET status=COALESCE(?, status), step=COALESCE(?, step), pct=COALESCE(?, pct), "
            "log=?, meta=?, updated_at=? WHERE id=?",
            (status, step, pct, new_log, json.dumps(m, ensure_ascii=False), time.time(), pid))


def get_project(pid: int) -> dict | None:
    with conn() as c:
        return _row(c.execute("SELECT * FROM project WHERE id=?", (pid,)).fetchone())


def list_projects(limit: int = 20) -> list[dict]:
    with conn() as c:
        rows = c.execute("SELECT * FROM project ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [_row(r) for r in rows]


def delete_project(pid: int) -> bool:
    """Xoá dự án không còn chạy. Tin hot của nó quay về 'new' khi không còn dự án nào khác dùng; video từ
    "Video mới" cũng quay về 'new' (bỏ luôn nếu nguồn đã bị xoá).
    Trả False nếu không xoá (không có, hoặc đang chờ / đang chạy)."""
    with _lock, conn() as c:
        r = c.execute("SELECT trend_id FROM project WHERE id=?", (pid,)).fetchone()
        gone = c.execute("DELETE FROM project WHERE id=? AND status NOT IN ('queued', 'running')", (pid,)).rowcount
        tid = r["trend_id"] if r else None
        if gone and tid and not c.execute("SELECT 1 FROM project WHERE trend_id=?", (tid,)).fetchone():
            c.execute("UPDATE trend SET status='new' WHERE id=? AND status='used'", (tid,))
        if gone:
            c.execute("DELETE FROM clip WHERE project_id=? AND watch_id NOT IN (SELECT id FROM watch)", (pid,))
            c.execute("UPDATE clip SET status='new', project_id=NULL WHERE project_id=?", (pid,))
        return bool(gone)


def projects_since(ts: float) -> list[dict]:
    """Dự án tạo từ `ts` (trang Stats), không kèm log."""
    with conn() as c:
        rows = c.execute("SELECT id, status, mode, meta, created_at FROM project WHERE created_at >= ?",
                         (ts,)).fetchall()
    return [_row(r) for r in rows]


def add_usage(kind: str, chars: int, usd: float, project_id: int | None, channel_id: int | None, ref: str | None,
              model: str, voice: str, tokens_in: int = 0, tokens_out: int = 0) -> None:
    with _lock, conn() as c:
        c.execute("INSERT INTO usage (at, kind, chars, usd, project_id, channel_id, ref, model, voice, tokens_in, "
                  "tokens_out) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                  (time.time(), kind, chars, usd, project_id, channel_id, ref, model, voice, tokens_in, tokens_out))


def usage_sum(since: float, project_id: int | None = None, kind: str | None = None) -> tuple[int, float]:
    """(ký tự, USD ước lượng) từ `since`, của một dự án nếu có project_id, của một loại (tts, clip) nếu có kind."""
    sql, args = "SELECT COALESCE(SUM(chars), 0), COALESCE(SUM(usd), 0) FROM usage WHERE at >= ?", [since]
    if project_id is not None:
        sql += " AND project_id = ?"
        args.append(project_id)
    if kind is not None:
        sql += " AND kind = ?"
        args.append(kind)
    with conn() as c:
        chars, usd = c.execute(sql, args).fetchone()
    return int(chars), float(usd)


def usage_since(ts: float) -> list[dict]:
    with conn() as c:
        return [dict(r) for r in c.execute("SELECT at, chars, usd, channel_id FROM usage WHERE at >= ?", (ts,))]


def count_auto_since(ts: float, channel: int) -> int:
    """Số dự án tự làm (meta.auto) cho một hồ sơ kênh từ mốc ts."""
    with conn() as c:
        return c.execute("SELECT COUNT(*) FROM project WHERE created_at >= ? AND json_extract(meta, '$.auto') = 1 "
                         "AND json_extract(meta, '$.channel') = ?", (ts, channel)).fetchone()[0]


def projects_with_status(statuses: tuple[str, ...]) -> list[dict]:
    """Dự án có trạng thái nằm trong `statuses`, không kèm log (Google Drive chỉ dọn file của dự án đang rảnh)."""
    marks = ",".join("?" * len(statuses))
    with conn() as c:
        rows = c.execute(f"SELECT id, status, mode, meta FROM project WHERE status IN ({marks})", statuses).fetchall()
    return [_row(r) for r in rows]


# ---------- Google Drive (motio/drive.py) ----------
def drive_get(rel: str) -> dict | None:
    with conn() as c:
        r = c.execute("SELECT * FROM drive_file WHERE rel=?", (rel,)).fetchone()
    return dict(r) if r else None


def drive_put(rel: str, file_id: str, size: int, mtime_ns: int, md5: str) -> None:
    with _lock, conn() as c:
        c.execute("INSERT OR REPLACE INTO drive_file (rel, file_id, size, mtime_ns, md5, at) VALUES (?,?,?,?,?,?)",
                  (rel, file_id, size, mtime_ns, md5, time.time()))


def drive_del(rel: str) -> None:
    with _lock, conn() as c:
        c.execute("DELETE FROM drive_file WHERE rel=?", (rel,))


def drive_list(prefix: str = "") -> list[dict]:
    """File đã lên Drive có đường dẫn bắt đầu bằng `prefix` (rel luôn dùng dấu /)."""
    with conn() as c:
        rows = c.execute("SELECT * FROM drive_file WHERE substr(rel, 1, ?) = ? ORDER BY rel",
                         (len(prefix), prefix)).fetchall()
    return [dict(r) for r in rows]


def drive_totals() -> tuple[int, int]:
    with conn() as c:
        n, size = c.execute("SELECT COUNT(*), COALESCE(SUM(size), 0) FROM drive_file").fetchone()
    return int(n), int(size)


def drive_folder_get(path: str) -> str | None:
    with conn() as c:
        r = c.execute("SELECT file_id FROM drive_folder WHERE path=?", (path,)).fetchone()
    return r[0] if r else None


def drive_folder_put(path: str, file_id: str) -> None:
    with _lock, conn() as c:
        c.execute("INSERT OR REPLACE INTO drive_folder (path, file_id) VALUES (?,?)", (path, file_id))


def drive_folders_clear() -> None:
    with _lock, conn() as c:
        c.execute("DELETE FROM drive_folder")


def fail_stale() -> list[int]:
    """Khi engine khởi động: dự án đang queued/running từ lần chạy trước sẽ không bao giờ xong."""
    with conn() as c:
        ids = [r[0] for r in c.execute("SELECT id FROM project WHERE status IN ('queued', 'running')")]
    for pid in ids:
        update_project(pid, status="failed", log=tr("ERROR: the engine stopped while the project was running. "
                                                    "Click Re-render or create it again."))
    return ids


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


def score_clip(cid: str, title_fr: str | None, score: int | None, reason: str | None) -> None:
    with _lock, conn() as c:
        c.execute("UPDATE clip SET title_fr=?, score=?, reason=? WHERE id=?", (title_fr, score, reason, cid))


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


# ---------- mẫu video (kiểu phụ đề, tiêu đề, nền, chuyển động + vài mặc định) ----------
def _template(r) -> dict | None:
    if r is None:
        return None
    try:
        data = json.loads(r["data"] or "{}")
    except json.JSONDecodeError:
        data = {}
    return {**data, "id": r["id"], "created_at": r["created_at"], "updated_at": r["updated_at"]}


def list_templates() -> list[dict]:
    with conn() as c:
        return [_template(r) for r in c.execute("SELECT * FROM template ORDER BY id")]


def get_template(tid: int) -> dict | None:
    with conn() as c:
        return _template(c.execute("SELECT * FROM template WHERE id=?", (tid,)).fetchone())


def save_template(tid: int | None, data: dict) -> int:
    """Tạo (tid None) hoặc thay một mẫu."""
    now = time.time()
    blob = json.dumps(data, ensure_ascii=False)
    with _lock, conn() as c:
        if tid is None:
            return c.execute("INSERT INTO template (data, created_at, updated_at) VALUES (?,?,?)",
                             (blob, now, now)).lastrowid
        c.execute("UPDATE template SET data=?, updated_at=? WHERE id=?", (blob, now, tid))
        return tid


def delete_template(tid: int) -> None:
    with _lock, conn() as c:
        c.execute("DELETE FROM template WHERE id=?", (tid,))


# ---------- kênh (hồ sơ đăng) ----------
def _channel(r) -> dict | None:
    if r is None:
        return None
    try:
        data = json.loads(r["data"] or "{}")
    except json.JSONDecodeError:
        data = {}
    return {**data, "id": r["id"], "default": bool(r["is_default"]), "created_at": r["created_at"],
            "updated_at": r["updated_at"]}


def list_channels() -> list[dict]:
    with conn() as c:
        return [_channel(r) for r in c.execute("SELECT * FROM channel ORDER BY id")]


def get_channel(cid: int) -> dict | None:
    with conn() as c:
        return _channel(c.execute("SELECT * FROM channel WHERE id=?", (cid,)).fetchone())


def default_channel() -> dict | None:
    with conn() as c:
        return _channel(c.execute("SELECT * FROM channel WHERE is_default=1 ORDER BY id LIMIT 1").fetchone())


def save_channel(cid: int | None, data: dict, is_default: bool) -> int:
    """Tạo (cid None) hoặc thay hồ sơ kênh. Chỉ một kênh là mặc định."""
    now = time.time()
    with _lock, conn() as c:
        if is_default:
            c.execute("UPDATE channel SET is_default=0")
        blob = json.dumps(data, ensure_ascii=False)
        if cid is None:
            return c.execute("INSERT INTO channel (data, is_default, created_at, updated_at) VALUES (?,?,?,?)",
                             (blob, int(is_default), now, now)).lastrowid
        c.execute("UPDATE channel SET data=?, is_default=?, updated_at=? WHERE id=?", (blob, int(is_default), now, cid))
        return cid


def delete_channel(cid: int) -> None:
    with _lock, conn() as c:
        c.execute("DELETE FROM channel WHERE id=?", (cid,))
