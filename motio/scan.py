"""Scan: read the videos of accounts, hashtags or keywords into a table (Scan screen), nothing is saved or made.

One scan = one platform, one mode, one to ten lines of input. Each line is read with what Motio already has for that
site, so the limits are the sites' own:

| platform | account (link or id)                       | hashtag / keyword                         |
| YouTube  | channel, playlist (yt-dlp)                 | ytsearch / hashtag page (yt-dlp)          |
| Bilibili | space (yt-dlp + video pages)               | tag search, most played of 7 days (trending.py, up to 20) |
| Douyin   | accounts.py (f2 signs the request)         | its own search (login), else so.douyin.com in Chrome |

A scan reads one batch of `limit` videos per line. "Scan next" (`more`) starts the next batch of the same lines, from
`offset`, and keeps the rows read so far, so a long list is read 100 at a time (owner, 2026-12-28: "có thể set offset để
quét nhanh hơn, nghĩa là quét 100 video 1 lần"). Facebook gives a visitor about 30 videos and no more.

A scan runs in a background thread and is read by polling (`view`); the rows are `clip`-shaped dicts with views and
likes when the site gives them. "Download selected" and "Follow" are done by the app through the Tools downloads and
`/api/watches`, so a scan itself never downloads anything.
"""
import re
import threading
import time
import uuid
from urllib.parse import quote

from yt_dlp import YoutubeDL

from . import (
    accounts,
    douyin_feed,
    facebook,
    hot,
    language,
    market,
    scan_history,
    tiktok,
    trending,
    watch,
    youtube_api,
    zh,
)
from .i18n import tr

PLATFORMS = ("youtube", "bilibili", "douyin", "tiktok", "facebook")  # Kuaishou, Weibo dropped (owner, 2026-12-28)
MODES = {"youtube": ("account", "keyword", "hashtag"), "bilibili": ("account", "keyword", "hashtag"),
         "douyin": ("account", "keyword", "hashtag"),
         "tiktok": ("account", "hashtag"),  # its tag page in a headless Chrome; its search shows a visitor nothing
         "facebook": ("account", "keyword")}  # a Page needs the owner's own Facebook cookies; its search does not
MAX_LINES = 10
DAYS = (0, 7, 30, 90)  # "posted within" choices of the scan form, 0 = any time
LIMITS = (20, 50, 100, 200, 500, 1000)  # up to 1000 a scan, like Poiiky's Xưởng Video (owner, 2026-12-29)
DEFAULT_LIMIT = 100  # owner, 2026-12-28: "quét 100 video 1 lần"
BATCH = 100  # a scan of more than this reads its lines BATCH at a time, so the table fills as it goes
MAX_OFFSET = 900  # "Scan next" reads a line up to its 1000th video
FILL = 5  # Bilibili keeps only original, free videos of its hits: a scan reads up to FILL × the count asked to fill it
PAGED = ("bilibili",)  # its search and space pages start where asked; the other sites' lists are read from the top
CHINA = ("douyin", "bilibili")  # a keyword is put into Chinese first, unless the owner turns it off
KEEP_JOBS = 8
BILI_DETAILS = 40  # a Bilibili space lists links only: this many video pages are read for title, views, date

_jobs: dict[str, dict] = {}
_stops: dict[str, threading.Event] = {}
_lock = threading.Lock()
# One Bilibili scan reads at a time: three at once got refused for too many requests and each kept far fewer videos
# without a word (QA 2026-12-29, "猫" 197 alone, 51 beside two others). The others wait their turn, in the order
# they were started.


class _Turn:
    """A first-come, first-served turn: `wait()` returns True once it is this caller's turn, False if `stop` is set
    while it waits (its place is given up); `done()` passes the turn on."""

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._queue: list[object] = []

    def busy(self) -> bool:
        with self._cond:
            return bool(self._queue)

    def wait(self, stop: threading.Event) -> bool:
        me = object()
        with self._cond:
            self._queue.append(me)
            while self._queue[0] is not me:
                if stop.is_set():
                    self._queue.remove(me)
                    self._cond.notify_all()
                    return False
                self._cond.wait(timeout=1)
        return True

    def done(self) -> None:
        with self._cond:
            self._queue.pop(0)
            self._cond.notify_all()


_bilibili_turn = _Turn()


def options() -> dict:
    return {"platforms": [{"site": s, "modes": list(MODES[s]), "translate": s in CHINA,
                           "windows": list(trending.WINDOWS) if s == "bilibili" else []} for s in PLATFORMS],
            "limits": list(LIMITS), "default_limit": DEFAULT_LIMIT, "max_lines": MAX_LINES,
            "languages": list(language.LANGUAGES), "days": list(DAYS), "translate_ready": zh.ready()}


def _lines(text: str) -> list[str]:
    seen: list[str] = []
    for raw in (text or "").splitlines():
        line = " ".join(raw.split())
        if line and line not in seen:
            seen.append(line)
    return seen


def check(site: str, mode: str, text: str, limit: int) -> tuple[list[str], int]:
    """The input lines and the limit, or ValueError telling what to change."""
    if site not in PLATFORMS:
        raise ValueError(tr("Unknown platform: {site}", site=str(site)[:40]))
    if mode not in MODES[site]:
        raise ValueError(tr("{site} cannot be scanned by {mode}", site=site, mode=mode))
    lines = _lines(text)
    if not lines:
        raise ValueError(tr("Enter at least one link, id, hashtag or keyword"))
    if len(lines) > MAX_LINES:
        raise ValueError(tr("At most {n} lines per scan", n=MAX_LINES))
    return lines, limit if limit in LIMITS else DEFAULT_LIMIT


# ---------- one line ----------
def _ytdlp(site: str, url: str, limit: int, w: dict, offset: int = 0) -> list[dict]:
    with YoutubeDL(watch._opts(site, offset + limit) | {"playliststart": offset + 1}) as y:
        info = y.extract_info(url, download=False) or {}
    owner = info.get("channel") or info.get("uploader")
    if site == "tiktok" and not owner and info.get("title"):  # a TikTok list's title is the handle
        owner = "@" + str(info["title"]).lstrip("@")
    batch = [c for c in (watch._clip(e, w, owner) for e in watch._entries(info)[:limit]) if c]
    if site == "bilibili" and batch:  # a space lists links only
        from concurrent.futures import ThreadPoolExecutor
        head = batch[:BILI_DETAILS]
        with ThreadPoolExecutor(max_workers=4) as ex:
            done = list(ex.map(watch._details, head))
        batch = [c for c in done if c.get("status") != "old"] + batch[BILI_DETAILS:]
    return batch


def _account(site: str, line: str, limit: int, offset: int = 0) -> list[dict]:
    if site in accounts.SITES:
        _name, rows = accounts.fetch(site, accounts.parse(site, line), offset + limit)
        return rows[offset:offset + limit]
    if site == "facebook":  # a Page link or its bare name, with the owner's own Facebook cookies
        page = line if re.match(r"^https?://", line, re.I) else f"https://www.facebook.com/{line.strip('@/ ')}"
        w = watch.classify(page, site)
        if w["site"] != "facebook" or w["kind"] != "channel":
            raise ValueError(tr("This link is not a {site} channel, playlist or account", site=site))
        return facebook.page_videos(w["target"], limit, offset=offset)
    if site == "tiktok":  # its page in a headless Chrome: watch._urls has no list URL for a TikTok account
        return tiktok.account_videos(tiktok.clean_handle(line), offset + limit)[offset:offset + limit]
    w = watch.classify(line, site)
    if w["site"] != site or w["kind"] not in ("channel", "playlist", "space"):
        raise ValueError(tr("This link is not a {site} channel, playlist or account", site=site))
    rows: list[dict] = []
    for url in watch._urls({**w, "id": None}):
        rows += _ytdlp(site, url, limit, {**w, "id": None}, offset)
    return rows


def _tag(site: str, mode: str, line: str, limit: int, offset: int = 0, window: int = 0) -> list[dict]:
    word = line.lstrip("#＃").strip()
    if not word:
        raise ValueError(tr("Enter a hashtag or keyword"))
    if site == "douyin":  # its own general search, signed by f2; Douyin wants the owner's login for it
        return douyin_feed.search(word, offset + limit)[offset:]
    if site == "facebook":  # its video search page in a headless Chrome, then each video's own page
        return facebook.search_videos(word, limit, offset=offset)
    if site == "tiktok":  # its tag page in a headless Chrome, then each video's own page
        return tiktok.tag_videos(word, limit, offset=offset)
    if site == "bilibili":  # its search, the most played of the last 7 days
        rows = trending.search_tag(word, offset, limit, window or trending.WINDOW_DAYS)
        out = trending.Batch({**c, "watch_id": None} for c in rows)
        out.hits = getattr(rows, "hits", len(rows))
        return out
    w = {"id": None, "site": "youtube", "kind": "search", "target": word}
    url = f"https://www.youtube.com/hashtag/{quote(word)}" if mode == "hashtag" else f"ytsearch{offset + limit}:{word}"
    return _ytdlp("youtube", url, limit, w, offset)


def _youtube_in(country: str, line: str, limit: int, offset: int, days: int) -> list[dict]:
    """A YouTube keyword in one country, through the owner's API key: the most viewed of the search (one page, at
    most 50: the API's search costs 100 units of the day's 10 000, so a scan does not page through it)."""
    if offset:
        return []
    after = time.time() - days * 86400 if days else None
    try:
        return youtube_api.search(line.lstrip("#＃").strip(), country, limit, after=after,
                                  language=market.LANGUAGE.get(country, ""))
    except youtube_api.ApiError as e:
        raise RuntimeError(str(e)) from e


def _read(site: str, mode: str, line: str, limit: int, offset: int = 0, window: int = 0) -> list[dict]:
    try:
        if mode == "account":
            return _account(site, line, limit, offset)
        return _tag(site, mode, line, limit, offset, window)
    except (accounts.AccountError, trending.TrendingError, douyin_feed.FeedError, facebook.FeedError,
            tiktok.FeedError) as e:
        raise RuntimeError(str(e)) from e


def _words(keyword: str) -> list[str]:
    return (keyword or "").lower().split()


def _matches(c: dict, words: list[str], lang: str = "", since: float = 0) -> bool:
    """Every word of the optional keyword is in the title or the account's name, the title is in `lang` (when one is
    chosen) and the video was posted after `since` (a video with no date is kept: some lists do not say)."""
    text = f"{c.get('title') or ''} {c.get('uploader') or ''}".lower()
    return (all(w in text for w in words) and (not lang or language.detect(c.get("title")) == lang)
            and (not since or not c.get("pubdate") or c["pubdate"] >= since))


def _row(c: dict, line: str) -> dict:
    """The columns the table shows."""
    vid = str(c["id"]).partition(":")[2] or str(c["id"])
    return {"id": c["id"], "video_id": vid, "site": c["site"], "url": c["url"], "title": c.get("title") or "",
            "uploader": c.get("uploader") or "", "duration": c.get("duration"), "views": c.get("views"),
            "likes": c.get("likes"),
            "comments": c.get("comments"), "pubdate": c.get("pubdate"), "thumbnail": c.get("thumbnail"), "source": line,
            "language": language.detect(c.get("title")), "hot": hot.score(c, time.time())}


# ---------- the job ----------
def _translate(site: str, mode: str, lines: list[str], on: bool) -> dict[str, str]:
    """line → the words searched on a Chinese platform: the line in Chinese when `on` and it is not already, else
    nothing (the line is searched as typed). An account line is never translated."""
    if not on or site not in CHINA or mode == "account":
        return {}
    todo = [x for x in lines if not zh.is_chinese(x)]
    if not todo:
        return {}
    words = [x.lstrip("#＃").strip() for x in todo]
    got = zh.translate(words, "zh")
    return {line: got.get(w, w) for line, w in zip(todo, words, strict=True) if got.get(w, w) != w}


def _batches(site: str, mode: str, line: str, limit: int, offset: int, by_api: bool, country: str, days: int,
             stop: threading.Event, window: int = 0, pos: dict | None = None):
    """The line's videos, BATCH at a time from `offset`, until `limit` are read or the site has no more. A Bilibili
    batch counts its usable videos, not its hits, so the scan reads on (up to FILL × `limit` hits) until it has `limit`
    (PC test 29/12: 200 asked, 77 kept). `pos["at"]` is where the next batch would start."""
    if by_api:
        yield _youtube_in(country, line, limit, offset, days)
        return
    if site not in PAGED:  # these read a list from its start each time: one read of the whole limit
        yield _read(site, mode, line, limit, offset)
        return
    got, at = 0, offset
    while got < limit and not stop.is_set():
        n = min(BATCH, limit - got)
        batch = _read(site, mode, line, n, at, **({"window": window} if window else {}))
        yield batch
        hits = getattr(batch, "hits", None)  # Bilibili's count is before its filter
        at += n
        got += n if hits is None else len(batch)
        if pos is not None:
            pos["at"] = max(pos.get("at", 0), at)
        # the site gave what it has (some give a few less than asked), or the hits are read as far as a scan goes
        if (len(batch) if hits is None else hits) < n // 2 or at - offset >= FILL * limit or at > MAX_OFFSET:
            return


def _run(job_id: str, site: str, mode: str, lines: list[str], limit: int, keyword: str = "", lang: str = "",
         days: int = 0, offset: int = 0, carry: list[dict] | None = None, carry_read: int = 0,
         country: str = "", translate: bool = False, window: int = 0) -> None:
    stop = _stops[job_id]
    by_api = bool(country) and site == "youtube" and mode == "keyword" and bool(youtube_api.key())
    rows: dict[str, dict] = {r["id"]: r for r in carry or []}
    read: set[str] = set()
    more = {"more": False}
    words = _words(keyword)
    since = time.time() - days * 86400 if days else 0
    errors: list[str] = []
    pos = {"at": offset + limit}  # where "Scan next" goes on from
    try:
        if translate and site in CHINA and mode != "account":
            _set(job_id, message=tr("Translating into Chinese…"))
        translated = _translate(site, mode, lines, translate)
    except zh.TranslateError as e:  # the words are searched as typed, and the table says why
        translated = {}
        errors.append(tr("Not translated: {error}", error=str(e)[:200]))
    _set(job_id, translated=translated, errors=list(errors))
    turn = _bilibili_turn if site == "bilibili" else None
    if turn:
        if turn.busy():
            _set(job_id, message=tr("Waiting for the other Bilibili scan to finish…"))
        if not turn.wait(stop):
            return
    try:
        _lines_of(job_id, site, mode, lines, limit, offset, by_api, country, days, stop, window, pos, translated,
                  rows, read, words, lang, since, errors, carry_read, more)
    finally:
        if turn:
            turn.done()
    if stop.is_set():
        return
    status = "done" if rows or read or not errors else "failed"
    _set(job_id, status=status, message=None, finished_at=time.time(), next=pos["at"],
         more=more["more"] and status == "done" and pos["at"] <= MAX_OFFSET)
    _keep(job_id)


def _lines_of(job_id, site, mode, lines, limit, offset, by_api, country, days, stop, window, pos, translated, rows,
              read, words, lang, since, errors, carry_read, more_box) -> None:
    """Read each line in turn into `rows`; a line that fails adds its error and the others go on."""
    for i, line in enumerate(lines):
        if stop.is_set():
            return
        query = translated.get(line, line)
        _set(job_id, message=tr("Reading {n} of {total}: {line}", n=i + 1, total=len(lines), line=query[:60]))
        blocked = 0
        try:
            for batch in _batches(site, mode, query, limit, offset, by_api, country, days, stop, window, pos):
                more_box["more"] = more_box["more"] or bool(batch)
                blocked += getattr(batch, "blocked", 0)
                for c in batch:
                    read.add(c["id"])
                    if _matches(c, words, lang, since):
                        rows.setdefault(c["id"], _row(c, line))
                _set(job_id, rows=list(rows.values()), read=carry_read + len(read),
                     message=tr("Reading {n} of {total}: {line} ({count} videos)", n=i + 1, total=len(lines),
                                line=query[:60], count=len(rows)))
        except Exception as e:  # one bad line does not stop the others
            errors.append(f"{line[:60]}: {watch._short(e, site)[:240]}")
        if blocked:
            refused = tr("Bilibili refused {n} videos for too many requests: scan again in a few minutes", n=blocked)
            errors.append(f"{line[:60]}: {refused}")
        _set(job_id, rows=list(rows.values()), errors=list(errors), read=carry_read + len(read))


def _keep(job_id: str) -> None:
    """Save the finished scan in the history, and put its comparison with the run before on its rows."""
    try:
        job = view(job_id)
        if job["status"] not in ("done", "failed"):  # a failed scan shows in Jobs and History with its error
            return
        got = scan_history.save(job)
    except Exception:  # the table on screen matters more than its copy
        return
    with _lock:
        if job_id in _jobs:
            _jobs[job_id].update(rows=got["rows"], versus=got["versus"], saved=True)


def _set(job_id: str, **fields) -> None:
    """Write what the scan's thread read, unless the scan was stopped meanwhile."""
    with _lock:
        if job_id in _jobs and _jobs[job_id]["status"] == "running":
            _jobs[job_id].update(fields)


def start(site: str, mode: str, text: str, limit: int = DEFAULT_LIMIT, keyword: str = "", lang: str = "",
          days: int = 0, offset: int = 0, carry: list[dict] | None = None, carry_read: int = 0,
          country: str = "", translate: bool | None = None, run_id: str | None = None, window: int = 0) -> dict:
    """Begin a scan in the background. ValueError when the request is not usable.

    Three optional filters keep a scan from drowning in unrelated videos (owner, 2026-12-28: "vẫn bị quá loãng khó tìm
    video"): `keyword`, every one of its words in the title (or account name); `lang`, the title's language
    (motio/language.py); `days`, posted in the last so many days. `read` says how many videos were read before the
    filters, so an empty table can tell "nothing matched" from "nothing found". `offset` skips the first videos of each
    line (the batches read before); `carry` are their rows, kept in front of the new ones. `country` (market.COUNTRIES)
    makes a YouTube keyword go through the owner's YouTube API key with that country, when a key is set; the other
    platforms have no country setting, so the app keeps the country's language instead. `translate` (Douyin and
    Bilibili, on unless False) searches a keyword in Chinese (zh.py); `translated` says what was searched. `run_id` is
    the history run a "Scan next" batch adds to. `window` (a Bilibili keyword only: 7 or 30) is how far back its
    search looks; a week when 0.
    """
    lines, limit = check(site, mode, text, limit)
    keyword = " ".join((keyword or "").split())[:100]
    if lang and lang not in language.LANGUAGES:
        raise ValueError(tr("Language must be one of {choices}", choices=", ".join(language.LANGUAGES)))
    if days not in DAYS:
        raise ValueError(tr("Posted within must be one of {choices} days", choices=", ".join(map(str, DAYS))))
    if not 0 <= offset <= MAX_OFFSET:
        raise ValueError(tr("A scan reads at most {n} videos per line", n=MAX_OFFSET + limit))
    country = market.check_country(country) if country else ""
    translate = site in CHINA and translate is not False
    if window and window not in trending.WINDOWS:
        choices = ", ".join(map(str, trending.WINDOWS))
        raise ValueError(tr("Search within must be one of {choices} days", choices=choices))
    window = window if site == "bilibili" and mode != "account" and window != trending.WINDOW_DAYS else 0
    job_id = uuid.uuid4().hex[:12]
    with _lock:
        for old in sorted(_jobs.values(), key=lambda j: j["created_at"])[:-(KEEP_JOBS - 1)]:
            if old["status"] != "running":
                _jobs.pop(old["id"], None)
                _stops.pop(old["id"], None)
        _jobs[job_id] = {"id": job_id, "site": site, "mode": mode, "lines": lines, "limit": limit, "keyword": keyword,
                         "lang": lang, "days": days, "offset": offset, "more": False, "country": country,
                         "read": carry_read, "status": "running", "translate": translate, "translated": {},
                         "window": window, "run_id": run_id or job_id, "versus": None, "saved": False,
                         "message": tr("Starting…"), "rows": list(carry or []), "errors": [], "created_at": time.time(),
                         "finished_at": None}
        _stops[job_id] = threading.Event()
    args = (job_id, site, mode, lines, limit, keyword, lang, days, offset, carry, carry_read, country, translate,
            window)
    threading.Thread(target=_run, args=args, daemon=True, name="motio-scan").start()
    return view(job_id)


def more(job_id: str) -> dict:
    """The next batch of a finished scan: the same lines and filters from the next video on, its rows kept.
    KeyError when the scan is gone, ValueError when it is still running or has no more to read."""
    job = view(job_id)
    if job["status"] == "running":
        raise ValueError(tr("Wait for this scan to finish"))
    if not job.get("more"):
        raise ValueError(tr("These lines have no more videos to read"))
    at = job.get("next") or job["offset"] + job["limit"]  # a Bilibili scan may have read past its count
    new = start(job["site"], job["mode"], "\n".join(job["lines"]), job["limit"], job["keyword"], job["lang"],
                job["days"], at, job["rows"], job["read"], job.get("country", ""), job.get("translate"),
                job.get("run_id"), job.get("window") or 0)
    with _lock:  # its rows are in the new one: KEEP_JOBS is for the other platforms' scans, not for old batches
        _jobs.pop(job_id, None)
        _stops.pop(job_id, None)
    return new


def view(job_id: str) -> dict:
    with _lock:
        job = _jobs.get(job_id)
        if not job:
            raise KeyError(job_id)
        return {**job, "rows": list(job["rows"]), "errors": list(job["errors"])}


def stop(job_id: str) -> dict:
    """End a scan now, with the rows it has. A read under way cannot be cut short: what it still brings is dropped."""
    with _lock:
        job = _jobs.get(job_id)
        if job and job["status"] == "running":
            _stops[job_id].set()
            job.update(status="stopped", message=None, finished_at=time.time())
    return view(job_id)


def latest() -> dict | None:
    with _lock:
        newest = max(_jobs.values(), key=lambda j: j["created_at"], default=None)
    return view(newest["id"]) if newest else None
