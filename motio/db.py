"""SQLite: nguồn theo dõi (watch), video đã thấy (clip), đăng nhập của connector.

Cơ sở dữ liệu cũ còn các bảng của thời Motio làm video (project, trend, channel, template, usage, drive_*): giữ nguyên,
không đọc, không xoá."""
import json
import sqlite3
import threading
import time

from . import hot, language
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
CREATE TABLE IF NOT EXISTS market (  -- a country's trending list (motio/market.py): when it was last read
  key TEXT PRIMARY KEY, checked_at REAL, error TEXT
);
CREATE TABLE IF NOT EXISTS market_rank (  -- the list's videos at its last read, with their rank at the read before
  key TEXT, clip_id TEXT, rank INTEGER, prev_rank INTEGER, PRIMARY KEY (key, clip_id)
);
CREATE TABLE IF NOT EXISTS clip_views (  -- a video's view count at each read (motio/growth.py: how fast it grows now)
  clip_id TEXT, at REAL, views INTEGER, PRIMARY KEY (clip_id, at)
);
CREATE TABLE IF NOT EXISTS channel_base (  -- a channel's typical views: median of its recent videos (motio/growth.py)
  channel TEXT PRIMARY KEY, median REAL, n INTEGER, checked_at REAL
);
CREATE TABLE IF NOT EXISTS scan_run (  -- a finished scan of the Scan screen (motio/scan_history.py), its rows as JSON
  id TEXT PRIMARY KEY, site TEXT, mode TEXT, lines TEXT, query TEXT, status TEXT, total INTEGER, read INTEGER,
  rows TEXT, errors TEXT, params TEXT, created_at REAL, finished_at REAL
);
CREATE INDEX IF NOT EXISTS scan_run_query ON scan_run (site, mode, query, created_at);
CREATE TABLE IF NOT EXISTS trend_word (  -- each keyword a Trending board showed (motio/trends.py): its 24 h / 72 h /
  board TEXT, country TEXT, word TEXT,  -- 7 d / 30 d lists come from these, as no board gives a visitor its history
  first_at REAL, last_at REAL, best_rank INTEGER, best_heat INTEGER, reads INTEGER, note TEXT,
  PRIMARY KEY (board, country, word)
);
CREATE INDEX IF NOT EXISTS trend_word_seen ON trend_word (board, country, last_at);
CREATE TABLE IF NOT EXISTS word_tr (  -- a keyword translated by Claude Haiku (motio/zh.py): asked once, kept
  src TEXT, lang TEXT, out TEXT, at REAL, PRIMARY KEY (src, lang)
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
# Picked for Content: picked_at (chosen in the app or by the connector), pick_note and target_lang from the owner,
# taken_at (Content read the idea card with get_idea), done_at / done_url (Content says it made the video).
NEW_COLUMNS = {"clip": {"likes": "INTEGER", "pubdate": "REAL", "category": "TEXT", "rank": "INTEGER",
                        "picked_at": "REAL", "comments": "INTEGER", "pick_note": "TEXT", "target_lang": "TEXT",
                        "taken_at": "REAL", "done_at": "REAL", "done_url": "TEXT", "seen_at": "REAL",
                        # growth (motio/growth.py): "<site>:<channel id>", its followers, the source's own tags (JSON)
                        "channel_id": "TEXT", "followers": "INTEGER", "tags": "TEXT",
                        "saved_at": "REAL",  # "Save for later": kept in the Saved tab, not handed to Content
                        # a Douyin / Bilibili title in Vietnamese (motio/translate.py), under the title in the app
                        "title_vi": "TEXT"},
               }
LANGS = ("fr", "de")  # languages Content makes videos in: French first (owner, 2026-12-28)
PICK_STATES = ("waiting", "taken", "done")
# Sites Motio no longer reads (owner, 2026-12-28: "Bỏ weibo và kuaishou đi"). Their followed sources were first only
# marked; the owner then asked to remove them from Following ("xoá Kuaishou ở phần following", 2026-12-28), so they
# are deleted at start with their unpicked videos. A video picked for Content stays.
DROPPED_SITES = ("kuaishou", "weibo")


def _migrate(c: sqlite3.Connection) -> None:
    for table, cols in NEW_COLUMNS.items():
        have = {r[1] for r in c.execute(f"PRAGMA table_info({table})")}
        if not have:  # table not created yet (an old database in a test, for example)
            continue
        for name, decl in cols.items():
            if name not in have:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")


def _drop_sites(c: sqlite3.Connection) -> None:
    marks = ",".join("?" * len(DROPPED_SITES))
    ids = [r[0] for r in c.execute(f"SELECT id FROM watch WHERE site IN ({marks})", DROPPED_SITES)]
    for wid in ids:
        c.execute("DELETE FROM clip WHERE watch_id=? AND IFNULL(status, '') != 'used' AND picked_at IS NULL", (wid,))
        c.execute("DELETE FROM watch WHERE id=?", (wid,))


with conn() as _c:
    _c.executescript(SCHEMA)
    _migrate(_c)
    _drop_sites(_c)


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
    keys = (*_MARKET_KEYS, "status")
    with _lock, conn() as c:
        c.executemany(f"INSERT OR IGNORE INTO clip ({', '.join(keys)}, first_seen) "
                      f"VALUES ({', '.join(':' + k for k in keys)}, :now)",
                      [{**_market_row(cl), "status": cl.get("status"), "now": now} for cl in clips])


_SELECT = ("SELECT clip.*, watch.name AS watch_name, watch.kind AS watch_kind, watch.target AS watch_target "
           "FROM clip LEFT JOIN watch ON watch.id = clip.watch_id")


def _rows(c: sqlite3.Connection, sql: str, args) -> list[dict]:
    """Rows with their `hot` (0-100, from the video's own numbers: motio/hot.py), title language and pick state."""
    now = time.time()
    out = []
    for r in c.execute(sql, args).fetchall():
        d = dict(r)
        d["hot"] = hot.score(d, now)
        d["language"] = language.detect(d.get("title"))
        d["pick_state"] = pick_state(d)
        out.append(d)
    return out


def pick_state(c: dict) -> str | None:
    """waiting (picked, Content has not read it), taken (Content read its idea card), done (Content made it)."""
    if not c.get("picked_at"):
        return None
    return "done" if c.get("done_at") else "taken" if c.get("taken_at") else "waiting"


def _by_hot(rows: list[dict]) -> list[dict]:
    return sorted(rows, key=lambda d: (d["hot"] is None, -(d["hot"] or 0), -(d.get("first_seen") or 0)))


def list_clips(status: str = "new", watch_id: int | None = None, limit: int = 200, sort: str = "hot") -> list[dict]:
    """The Feed: the `limit` newest videos of a status, hottest first (sort "hot") or newest first ("new")."""
    sql = f"{_SELECT} WHERE clip.status = ?"
    args: list = [status]
    if watch_id:
        sql += " AND clip.watch_id = ?"
        args.append(watch_id)
    sql += " ORDER BY clip.first_seen DESC LIMIT ?"
    with conn() as c:
        rows = _rows(c, sql, (*args, limit))
    return _by_hot(rows) if sort == "hot" else rows


def count_watch_clips(wid: int) -> int:
    with conn() as c:
        return c.execute("SELECT COUNT(*) FROM clip WHERE watch_id = ?", (wid,)).fetchone()[0]


def reopen_old_clips(watch_ids: list[int], limit: int) -> int:
    """Show again, as new, the newest `limit` videos of each source that were stored as "old" when it was added."""
    n = 0
    with _lock, conn() as c:
        for wid in watch_ids:
            n += c.execute("UPDATE clip SET status='new' WHERE id IN (SELECT id FROM clip WHERE watch_id=? AND "
                           "status='old' ORDER BY pubdate IS NULL, pubdate DESC, first_seen DESC LIMIT ?)",
                           (wid, limit)).rowcount
    return n


def list_watch_clips(wid: int, limit: int = 300) -> list[dict]:
    """Every video seen from one source, whatever its status, newest upload first (no upload time: last)."""
    sql = (f"{_SELECT} WHERE clip.watch_id = ? "
           "ORDER BY clip.pubdate IS NULL, clip.pubdate DESC, clip.first_seen DESC LIMIT ?")
    with conn() as c:
        return _rows(c, sql, (wid, limit))


def fill_pubdates(dates: dict[str, float]) -> None:
    """Upload times for videos stored without one."""
    if dates:
        with _lock, conn() as c:
            c.executemany("UPDATE clip SET pubdate=? WHERE id=? AND pubdate IS NULL",
                          [(ts, cid) for cid, ts in dates.items()])


def get_clip(cid: str) -> dict | None:
    with conn() as c:
        rows = _rows(c, f"{_SELECT} WHERE clip.id=?", (cid,))
    return rows[0] if rows else None


def set_clip_status(cid: str, status: str, project_id: int | None = None) -> None:
    with _lock, conn() as c:
        c.execute("UPDATE clip SET status=?, project_id=COALESCE(?, project_id) WHERE id=?", (status, project_id, cid))


def set_clip_picked(cid: str, picked: bool, note: str | None = None, lang: str | None = None) -> None:
    """Chosen for Content (the connector's list_picked), or not any more. Picking again keeps the first pick time
    and replaces the note / language when they are given (an empty note takes the note away); unpicking forgets the
    whole pick."""
    with _lock, conn() as c:
        if picked:
            c.execute("UPDATE clip SET picked_at=COALESCE(picked_at, ?), "
                      "pick_note=CASE WHEN ? IS NULL THEN pick_note ELSE NULLIF(?, '') END, "
                      "target_lang=COALESCE(?, target_lang, ?) WHERE id=?",
                      (time.time(), note, note, lang, LANGS[0], cid))
        else:
            c.execute("UPDATE clip SET picked_at=NULL, pick_note=NULL, target_lang=NULL, taken_at=NULL, done_at=NULL, "
                      "done_url=NULL WHERE id=?", (cid,))


def fill_clip(cid: str, title: str | None, uploader: str | None, duration: float | None) -> None:
    """A video known only by its link (a bulk download) takes the title, account and length its download gave."""
    with _lock, conn() as c:
        c.execute("UPDATE clip SET title=?, uploader=COALESCE(NULLIF(uploader, ''), ?), "
                  "duration=COALESCE(duration, ?) WHERE id=? AND (title IS NULL OR title='' OR title=url)",
                  (title, uploader, duration, cid))


def set_clip_saved(cid: str, saved: bool) -> None:
    """Saved for later (the Saved tab), or not any more: nothing is handed to Content."""
    with _lock, conn() as c:
        c.execute("UPDATE clip SET saved_at=? WHERE id=?", (time.time() if saved else None, cid))


def list_saved_clips(limit: int = 300) -> list[dict]:
    """Videos saved for later, last saved first."""
    with conn() as c:
        return _rows(c, f"{_SELECT} WHERE clip.saved_at IS NOT NULL ORDER BY clip.saved_at DESC LIMIT ?", (limit,))


def set_clip_taken(cid: str) -> None:
    """Content read the idea card of a picked video (get_idea): first time only."""
    with _lock, conn() as c:
        c.execute("UPDATE clip SET taken_at=COALESCE(taken_at, ?) WHERE id=? AND picked_at IS NOT NULL",
                  (time.time(), cid))


def set_clip_done(cid: str, url: str | None) -> None:
    """Content made its video from this idea (mark_done); `url` is where that video is, when it says."""
    now = time.time()
    with _lock, conn() as c:
        c.execute("UPDATE clip SET done_at=?, done_url=?, taken_at=COALESCE(taken_at, ?) WHERE id=? "
                  "AND picked_at IS NOT NULL", (now, url, now, cid))


def list_picked_clips(limit: int = 100, state: str | None = None) -> list[dict]:
    """Picked videos, last picked first; `state` keeps waiting, taken or done ones only."""
    where = {"waiting": " AND clip.taken_at IS NULL AND clip.done_at IS NULL",
             "taken": " AND clip.taken_at IS NOT NULL AND clip.done_at IS NULL",
             "done": " AND clip.done_at IS NOT NULL"}.get(state or "", "")
    sql = f"{_SELECT} WHERE clip.picked_at IS NOT NULL{where} ORDER BY clip.picked_at DESC LIMIT ?"
    with conn() as c:
        return _rows(c, sql, (limit,))


def picked_counts() -> dict:
    with conn() as c:
        r = c.execute("SELECT SUM(taken_at IS NULL AND done_at IS NULL), "
                      "SUM(taken_at IS NOT NULL AND done_at IS NULL), SUM(done_at IS NOT NULL) "
                      "FROM clip WHERE picked_at IS NOT NULL").fetchone()
    return {k: int(v or 0) for k, v in zip(PICK_STATES, r, strict=True)}


def list_recent_clips(since: float, watch_id: int | None = None, limit: int = 50, *, site: str | None = None,
                      kind: str | None = None, min_hot: int = 0, lang: str | None = None) -> list[dict]:
    """Videos first seen after `since`, hottest first (the connector's list_new_videos and list_trending).

    Followed sources: only "new" ones. Trending lists (`kind="trending"`): every video still on the list but hidden
    ones, since a list's lower half is stored as "old" the first time it is read."""
    sql = f"{_SELECT} WHERE clip.first_seen >= ?"
    sql += " AND clip.status != 'hidden' AND watch.kind = 'trending'" if kind == "trending" else \
        " AND clip.status = 'new'"
    args: list = [since]
    if watch_id:
        sql += " AND clip.watch_id = ?"
        args.append(watch_id)
    if site:
        sql += " AND clip.site = ?"
        args.append(site)
    sql += " ORDER BY clip.first_seen DESC LIMIT 2000"
    with conn() as c:
        rows = [d for d in _rows(c, sql, args) if (d["hot"] or 0) >= min_hot and (not lang or d["language"] == lang)]
    return _by_hot(rows)[:limit]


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


# ---------- trending by country (market.py) ----------
_MARKET_KEYS = ("id", "watch_id", "site", "url", "title", "uploader", "duration", "views", "thumbnail", "likes",
                "comments", "pubdate", "category", "rank", "channel_id", "followers", "tags")
VIEWS_KEPT = 12  # view counts kept per video: enough for "now" against a few reads back
VIEWS_GAP = 15 * 60  # a count read sooner than this after the last one replaces it (Refresh, the endless scroll)


def _market_row(r: dict) -> dict:
    d = {k: r.get(k) for k in _MARKET_KEYS}
    tags = r.get("tags")
    d["tags"] = json.dumps([str(t)[:60] for t in tags][:20], ensure_ascii=False) if tags else None
    return d


def _record_views(c: sqlite3.Connection, rows: list[dict], now: float) -> None:
    """Keep each video's view count at this read, so growth.py can tell how fast it grows now."""
    for r in rows:
        views = r.get("views")
        if not isinstance(views, int) or views < 0:
            continue
        last = c.execute("SELECT at, views FROM clip_views WHERE clip_id=? ORDER BY at DESC LIMIT 1",
                         (r["id"],)).fetchone()
        if last and now - last["at"] < VIEWS_GAP:  # the newer count, at its own time, replaces the last one
            c.execute("UPDATE clip_views SET at=?, views=? WHERE clip_id=? AND at=?", (now, views, r["id"], last["at"]))
            continue
        c.execute("INSERT OR REPLACE INTO clip_views (clip_id, at, views) VALUES (?, ?, ?)", (r["id"], now, views))
        c.execute("DELETE FROM clip_views WHERE clip_id=? AND at NOT IN "
                  "(SELECT at FROM clip_views WHERE clip_id=? ORDER BY at DESC LIMIT ?)",
                  (r["id"], r["id"], VIEWS_KEPT))


def views_history(ids: list[str]) -> dict[str, list[tuple[float, int]]]:
    """Each video's kept view counts, oldest first."""
    out: dict[str, list[tuple[float, int]]] = {}
    if not ids:
        return out
    with conn() as c:
        for i in range(0, len(ids), 500):
            part = ids[i:i + 500]
            marks = ",".join("?" * len(part))
            sql = f"SELECT clip_id, at, views FROM clip_views WHERE clip_id IN ({marks}) ORDER BY at"
            for r in c.execute(sql, part):
                out.setdefault(r["clip_id"], []).append((r["at"], r["views"]))
    return out


def channel_bases(channels: list[str]) -> dict[str, dict]:
    """The stored typical views of these channels ({median, n, checked_at})."""
    channels = [ch for ch in set(channels) if ch]
    if not channels:
        return {}
    with conn() as c:
        rows = c.execute(f"SELECT * FROM channel_base WHERE channel IN ({','.join('?' * len(channels))})",
                         channels).fetchall()
    return {r["channel"]: dict(r) for r in rows}


TRANSLATED_SITES = ("douyin", "bilibili")


def titles_to_translate(ids: list[str]) -> list[tuple[str, str]]:
    """(id, title) of the Douyin and Bilibili videos among `ids` that have a title and no Vietnamese one yet."""
    if not ids:
        return []
    with conn() as c:
        rows = c.execute(f"SELECT id, title FROM clip WHERE id IN ({','.join('?' * len(ids))}) AND site IN "
                         f"({','.join('?' * len(TRANSLATED_SITES))}) AND COALESCE(title, '') != '' "
                         "AND title_vi IS NULL", [*ids, *TRANSLATED_SITES]).fetchall()
    order = {cid: n for n, cid in enumerate(ids)}
    return sorted(((r["id"], r["title"]) for r in rows), key=lambda x: order.get(x[0], 0))


def set_titles_vi(titles: dict[str, str]) -> None:
    with _lock, conn() as c:
        c.executemany("UPDATE clip SET title_vi=? WHERE id=?", [(v, k) for k, v in titles.items()])


def set_channel_bases(bases: dict[str, tuple[float, int]]) -> None:
    now = time.time()
    with _lock, conn() as c:
        c.executemany("INSERT OR REPLACE INTO channel_base (channel, median, n, checked_at) VALUES (?, ?, ?, ?)",
                      [(ch, med, n, now) for ch, (med, n) in bases.items()])


def channel_views_seen(channels: list[str]) -> dict[str, list[int]]:
    """The view counts of every video Motio has seen from these channels (following, scans, lists)."""
    channels = [ch for ch in set(channels) if ch]
    out: dict[str, list[int]] = {}
    if not channels:
        return out
    with conn() as c:
        for r in c.execute(f"SELECT channel_id, views FROM clip WHERE views IS NOT NULL AND channel_id IN "
                           f"({','.join('?' * len(channels))})", channels):
            out.setdefault(r["channel_id"], []).append(r["views"])
    return out


# ---------- trending keywords seen over time (trends.py) ----------
TREND_KEEP_DAYS = 45  # a word not seen for this long is forgotten (the longest window is 30 days)


def trend_seen(board: str, country: str, items: list[dict], now: float | None = None) -> None:
    """One read of a board: each word's first and last time seen, its best rank and heat, how many reads showed it."""
    now = now or time.time()
    with _lock, conn() as c:
        c.executemany(
            "INSERT INTO trend_word (board, country, word, first_at, last_at, best_rank, best_heat, reads, note) "
            "VALUES (:board, :country, :word, :now, :now, :rank, :heat, 1, :note) ON CONFLICT(board, country, word) "
            "DO UPDATE SET last_at=excluded.last_at, best_rank=MIN(best_rank, excluded.best_rank), "
            "best_heat=MAX(COALESCE(best_heat, 0), COALESCE(excluded.best_heat, 0)), reads=reads + 1, "
            "note=COALESCE(excluded.note, note)",
            [{"board": board, "country": country, "word": i["word"], "now": now, "rank": i.get("rank"),
              "heat": i.get("heat"), "note": i.get("note")} for i in items if i.get("word")])
        c.execute("DELETE FROM trend_word WHERE board=? AND country=? AND last_at < ?",
                  (board, country, now - TREND_KEEP_DAYS * 86400))


def trend_words(board: str, country: str, since: float) -> list[dict]:
    """The words a board showed at or after `since`, hottest first (best heat, then best rank)."""
    with conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT word, first_at, last_at, best_rank, best_heat, reads, note FROM trend_word "
            "WHERE board=? AND country=? AND last_at >= ? ORDER BY COALESCE(best_heat, 0) DESC, best_rank, reads DESC",
            (board, country, since))]


def trend_since(board: str, country: str) -> float | None:
    """When the board's oldest remembered word was first seen: how far back its history goes."""
    with conn() as c:
        row = c.execute("SELECT MIN(first_at) FROM trend_word WHERE board=? AND country=?", (board, country)).fetchone()
    return row[0] if row else None


def market_save(key: str, rows: list[dict] | None, error: str | None, kept: list[dict] | None = None) -> None:
    """One read of a country's list. `rows` (ranked clips) replace the list, each keeping the rank it had at the read
    before (None: new on the list; at the first read, its own rank); new videos are stored with status "market" (not in
    the Feed's "new"), known ones get today's numbers. `kept`: videos of the list's last read this read did not see
    again (a pool of the last 30 days, market.py): they stay on the list after `rows`, with the numbers they had.
    A failed read (rows None) keeps the last list and records the error."""
    now = time.time()
    with _lock, conn() as c:
        c.execute("INSERT INTO market (key, checked_at, error) VALUES (?, ?, ?) ON CONFLICT(key) DO UPDATE SET "
                  "checked_at=excluded.checked_at, error=excluded.error", (key, now, error))
        if rows is None:
            return
        before = dict(c.execute("SELECT clip_id, rank FROM market_rank WHERE key=?", (key,)).fetchall())
        c.executemany(f"INSERT OR IGNORE INTO clip ({', '.join(_MARKET_KEYS)}, status, first_seen) "
                      f"VALUES ({', '.join(':' + k for k in _MARKET_KEYS)}, 'market', :now)",
                      [{**_market_row(r), "now": now} for r in rows])
        c.executemany("UPDATE clip SET views=COALESCE(:views, views), likes=COALESCE(:likes, likes), "
                      "comments=COALESCE(:comments, comments), thumbnail=COALESCE(thumbnail, :thumbnail), "
                      "channel_id=COALESCE(:channel_id, channel_id), followers=COALESCE(:followers, followers), "
                      "tags=COALESCE(:tags, tags) WHERE id=:id", [_market_row(r) for r in rows])
        _record_views(c, rows, now)
        c.execute("DELETE FROM market_rank WHERE key=?", (key,))
        # the first read has nothing to compare with: no video counts as new or moved
        c.executemany("INSERT OR IGNORE INTO market_rank (key, clip_id, rank, prev_rank) VALUES (?, ?, ?, ?)",
                      [(key, r["id"], r.get("rank") or i, before.get(r["id"]) if before else (r.get("rank") or i))
                       for i, r in enumerate(rows, 1)])
        c.executemany("INSERT OR IGNORE INTO market_rank (key, clip_id, rank, prev_rank) VALUES (?, ?, ?, ?)",
                      [(key, r["id"], len(rows) + i, before.get(r["id"])) for i, r in enumerate(kept or [], 1)])


def market_append(key: str, rows: list[dict]) -> None:
    """More videos at the end of a list (the Market's endless scroll): ranks go on after the last; none counts as new
    on the list or moved."""
    if not rows:
        return
    now = time.time()
    with _lock, conn() as c:
        last = c.execute("SELECT COALESCE(MAX(rank), 0) FROM market_rank WHERE key=?", (key,)).fetchone()[0]
        c.executemany(f"INSERT OR IGNORE INTO clip ({', '.join(_MARKET_KEYS)}, status, first_seen) "
                      f"VALUES ({', '.join(':' + k for k in _MARKET_KEYS)}, 'market', :now)",
                      [{**_market_row(r), "now": now} for r in rows])
        _record_views(c, rows, now)
        c.executemany("INSERT OR IGNORE INTO market_rank (key, clip_id, rank, prev_rank) VALUES (?, ?, ?, ?)",
                      [(key, r["id"], last + i, last + i) for i, r in enumerate(rows, 1)])


def market_ids(key: str) -> set[str]:
    with conn() as c:
        return {r[0] for r in c.execute("SELECT clip_id FROM market_rank WHERE key=?", (key,))}


def market_meta(keys: list[str]) -> dict[str, dict]:
    if not keys:
        return {}
    with conn() as c:
        rows = c.execute(f"SELECT key, checked_at, error FROM market WHERE key IN ({','.join('?' * len(keys))})",
                         keys).fetchall()
    return {r["key"]: dict(r) for r in rows}


def market_clips(key: str, limit: int = 100) -> list[dict]:
    """A list's videos at its last read, by rank, with `prev_rank` (None: new on the list). Hidden ones left out."""
    sql = ("SELECT clip.*, watch.name AS watch_name, watch.kind AS watch_kind, watch.target AS watch_target, "
           "market_rank.rank AS list_rank, market_rank.prev_rank AS prev_rank FROM market_rank "
           "JOIN clip ON clip.id = market_rank.clip_id LEFT JOIN watch ON watch.id = clip.watch_id "
           "WHERE market_rank.key = ? AND clip.status != 'hidden' ORDER BY market_rank.rank LIMIT ?")
    with conn() as c:
        rows = _rows(c, sql, (key, limit))
    for r in rows:
        r["rank"] = r.pop("list_rank")
    return rows


def set_clip_seen(cid: str) -> None:
    """The owner opened the video's preview: first time only."""
    with _lock, conn() as c:
        c.execute("UPDATE clip SET seen_at=COALESCE(seen_at, ?) WHERE id=?", (time.time(), cid))
