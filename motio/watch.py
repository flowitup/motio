"""Nguồn theo dõi: kênh / playlist YouTube, không gian Bilibili, tài khoản và hashtag TikTok, Page Facebook, tìm kiếm
đã lưu (YouTube, Bilibili, Facebook), xếp hạng → trang "Video mới".

yt-dlp liệt kê kênh và tìm kiếm trên YouTube, Bilibili; tài khoản TikTok (`tiktok.com/@tên`, không cần đăng nhập),
từ khoá và Page Facebook, hashtag TikTok đọc trong Chrome không giao diện (facebook.py, tiktok.py; Page Facebook cần
cookie của chính anh). Danh sách phẳng (extract_flat) của YouTube chỉ có ngày đăng gần đúng ("3 ngày trước", tuỳ chọn
`approximate_date` của yt-dlp); "mới" = chưa thấy bao giờ.
Bảng xếp hạng / thịnh hành / "mỗi tuần một xem" của Bilibili (kind "trending") đọc qua API công khai, xem trending.py.
"""
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from urllib.parse import parse_qs, quote_plus, unquote, urlparse

import httpx
from yt_dlp import YoutubeDL

from . import accounts, db, douyin_feed, facebook, feeds, search, tiktok, trending
from .i18n import tr

KINDS = ("channel", "playlist", "space", "search", "trending", "account")
SITES = ("youtube", "bilibili", "tiktok", "facebook")
SEARCH_SITES = ("youtube", "bilibili", "facebook")  # a keyword can be followed there
# the other trending lists; Bilibili's is trending.py
FEEDS = {"douyin": douyin_feed, "acfun": feeds, "pearvideo": feeds}
DROPPED = db.DROPPED_SITES  # no longer read (owner, 2026-12-28); db deletes such sources at start
FIRST_TAKE = 10  # nguồn mới thêm: hiện 10 video mới nhất mỗi danh sách, phần còn lại coi như đã thấy
TRENDING_TAKE = 20  # bảng xếp hạng mới thêm: hiện 20 video đầu bảng
PER_LIST = 15  # mỗi lần kiểm tra đọc tối đa 15 mục đầu của mỗi danh sách
MAX_DETAILS = 20  # số trang video tối đa đọc thêm mỗi lượt (Bilibili chỉ trả link, không có tiêu đề)
MAX_WATCHES = 50
MORE_STEP = 20  # Following's endless scroll: read this many older videos of an account each time
MORE_MAX = 300  # nor deeper than this
YT_TABS = ("videos", "shorts")  # kênh YouTube: theo dõi cả video thường và Shorts
# Tìm kiếm YouTube đã bỏ sắp xếp theo ngày: lọc "tải lên tháng này" + chỉ video (tuần này hay trả về rỗng)
YT_THIS_MONTH = "EgQIBBAB"
VIDEO_IE = {"youtube": "Youtube", "bilibili": "BiliBili", "tiktok": "TikTok"}
# A flat YouTube list has no upload time, but the channel's / playlist's RSS feed has it for its latest 15 videos
YT_FEED = "https://www.youtube.com/feeds/videos.xml"
_FEED_ENTRY = re.compile(r"<yt:videoId>([\w-]+)</yt:videoId>.*?<published>([^<]+)</published>", re.S)

_YT_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com"}
_YT_CHANNEL = re.compile(r"^/(@[^/]+|channel/UC[\w-]+|c/[^/]+|user/[^/]+)")
_TT_HOSTS = {"tiktok.com", "www.tiktok.com", "m.tiktok.com"}
_TT_USER = re.compile(r"^/@([\w.-]{2,30})/?(?:video/(\d+))?")
_TT_TAG = re.compile(r"^/tag/([^/?#]{1,100})")
_FB_HOSTS = {"facebook.com", "www.facebook.com", "m.facebook.com", "web.facebook.com"}
# the first part of a Facebook path that is not a Page or a person
_FB_NOT_PAGE = {"watch", "reel", "reels", "search", "groups", "events", "login", "share", "story.php", "photo",
                "photo.php", "video.php", "permalink.php", "hashtag", "marketplace", "gaming", "help", "pages", "l.php"}
# sources read in a headless Chrome: the scheduled round reads each at most every 3 hours
BROWSER_SOURCES = {("facebook", "search"), ("facebook", "channel"), ("tiktok", "search")}
NOT_A_LIST = "This is a link to a single video: paste a channel or playlist link"
UNSUPPORTED = ("Only YouTube channels and playlists, Bilibili spaces, Facebook Pages, TikTok / Douyin accounts, "
               "TikTok hashtags or search keywords can be followed")
DROPPED_SITE = "Motio no longer reads {site}: remove this source"
BILI_BLOCKED = ("Bilibili blocks requests without a login: pick a browser or set a cookie file in "
                "Settings → Browser cookies")
_BLOCK = re.compile(r"\b(412|352|401)\b")

# Bilibili: số av → mã BV (thuật toán công khai của Bilibili), để cùng một video từ tìm kiếm (av) và không gian (BV)
# không bị đếm hai lần
_BV_XOR, _BV_MAX, _BV_BASE = 23442827791579, 1 << 51, 58
_BV_ALPHABET = "FcwAPNKTMug3GV5Lj7EJnHpWsx4tb8haYeviqBz6rkCy12mUSDQX9RdoZf"
_BV_ORDER = (8, 7, 0, 5, 1, 3, 2, 4, 6)


def classify(text: str, site: str = "youtube") -> dict:
    """Link kênh / playlist / không gian, hoặc từ khoá tìm → {kind, site, target, name}. ValueError nếu không được."""
    text = " ".join((text or "").split())
    if not text:
        raise ValueError(tr("Paste a channel / playlist link or enter search keywords"))
    if got := accounts.identify(text):  # a Douyin account page
        return {"kind": "account", "site": got[0], "target": accounts.target(*got), "name": None}
    if text.startswith(trending.PREFIX):  # "bilibili:ranking:181", "bilibili:popular", "bilibili:weekly"
        return {"kind": "trending", "site": "bilibili", "target": text, "name": trending.name(text)}
    if text.startswith(douyin_feed.PREFIX):  # "douyin:feed"
        return {"kind": "trending", "site": "douyin", "target": text, "name": douyin_feed.name(text)}
    if feeds.is_target(text):  # "acfun:rank", "acfun:channel:63", "pearvideo:home"
        return {"kind": "trending", "site": feeds.site(text), "target": text, "name": feeds.name(text)}
    if site == "tiktok" and text.startswith(("#", "＃")):  # a TikTok hashtag
        tag = tiktok.clean_tag(text)
        return {"kind": "search", "site": "tiktok", "target": tag, "name": f"#{tag}"}
    if site == "tiktok" and (m := re.fullmatch(r"@?([\w.-]{2,30})", text)):  # a bare TikTok handle
        return {"kind": "channel", "site": "tiktok", "target": f"https://www.tiktok.com/@{m[1]}", "name": f"@{m[1]}"}
    if not re.match(r"^https?://", text, re.I):
        if site not in SEARCH_SITES:
            raise ValueError(tr("Search works only on YouTube, Bilibili or Facebook, not {site}", site=site))
        return {"kind": "search", "site": site, "target": text[:200], "name": text[:200]}
    u = urlparse(text)
    host = (u.hostname or "").lower()
    q = parse_qs(u.query)
    if host in _YT_HOSTS:
        if u.path == "/playlist" and q.get("list"):
            return {"kind": "playlist", "site": "youtube", "name": None,
                    "target": f"https://www.youtube.com/playlist?list={q['list'][0]}"}
        if u.path == "/results" and q.get("search_query"):
            query = " ".join(q["search_query"][0].split())[:200]
            return {"kind": "search", "site": "youtube", "target": query, "name": query}
        if m := _YT_CHANNEL.match(u.path):
            return {"kind": "channel", "site": "youtube", "target": f"https://www.youtube.com/{m[1]}", "name": None}
        if u.path == "/watch" or u.path.startswith(("/shorts/", "/live/")):
            raise ValueError(tr(NOT_A_LIST))
    elif host == "youtu.be" or (host.endswith("bilibili.com") and u.path.startswith("/video/")):
        raise ValueError(tr(NOT_A_LIST))
    elif host == "space.bilibili.com" and (m := re.match(r"^/(\d+)", u.path)):
        if u.path[m.end():].strip("/") in ("", "video", "upload/video"):
            return {"kind": "space", "site": "bilibili", "target": f"https://space.bilibili.com/{m[1]}/video",
                    "name": None}
        return {"kind": "playlist", "site": "bilibili", "target": text, "name": None}  # series, favourites…
    elif host == "search.bilibili.com" and q.get("keyword"):
        query = " ".join(q["keyword"][0].split())[:200]
        return {"kind": "search", "site": "bilibili", "target": query, "name": query}
    elif host in _TT_HOSTS and (m := _TT_TAG.match(u.path)):
        tag = tiktok.clean_tag(unquote(m[1]))
        return {"kind": "search", "site": "tiktok", "target": tag, "name": f"#{tag}"}
    elif host in _TT_HOSTS and (m := _TT_USER.match(u.path)):
        if m[2]:
            raise ValueError(tr(NOT_A_LIST))
        return {"kind": "channel", "site": "tiktok", "target": f"https://www.tiktok.com/@{m[1]}", "name": f"@{m[1]}"}
    elif host in _FB_HOSTS:
        if "/search" in u.path and q.get("q"):
            query = " ".join(q["q"][0].split())[:200]
            return {"kind": "search", "site": "facebook", "target": query, "name": query}
        first = u.path.strip("/").split("/")[0]
        if "/reel/" in u.path or "/videos/" in u.path or first in ("watch", "reel", "video.php"):
            raise ValueError(tr(NOT_A_LIST))
        if first == "profile.php" and re.fullmatch(r"\d{5,20}", (q.get("id") or [""])[0]):
            return {"kind": "channel", "site": "facebook", "name": None,
                    "target": f"https://www.facebook.com/profile.php?id={q['id'][0]}"}
        if re.fullmatch(r"[\w.-]{2,80}", first) and first.lower() not in _FB_NOT_PAGE:
            return {"kind": "channel", "site": "facebook", "target": f"https://www.facebook.com/{first}", "name": None}
    raise ValueError(tr(UNSUPPORTED))


def add(text: str, site: str = "youtube") -> int:
    """Thêm nguồn (chưa kiểm tra). ValueError nếu sai / trùng / quá nhiều."""
    w = classify(text, site)
    if db.find_watch(w["site"], w["target"]):
        raise ValueError(tr("This source is already in the list"))
    if len(db.list_watches()) >= MAX_WATCHES:
        raise ValueError(tr("At most {n} sources", n=MAX_WATCHES))
    return db.add_watch(w["kind"], w["site"], w["target"], w["name"])


# ---------- đọc danh sách ----------
class _Silent:
    """yt-dlp vẫn in ERROR ra stderr dù quiet; lỗi đã được bắt và lưu vào nguồn."""
    def debug(self, msg: str) -> None: ...
    def info(self, msg: str) -> None: ...
    def warning(self, msg: str) -> None: ...
    def error(self, msg: str) -> None: ...


def _opts(site: str, n: int | None = None) -> dict:
    opts = {**search._base(), "skip_download": True, "logger": _Silent()}
    if n:
        opts |= {"extract_flat": "in_playlist", "playlistend": n}
    if site == "youtube":
        # A flat channel list has no upload date, so a followed channel's videos showed "1 minute ago" (the time Motio
        # first saw them) and were scored as a week old. yt-dlp can read the list's "3 days ago" into a timestamp.
        opts["extractor_args"] = {"youtubetab": {"approximate_date": [""]}}
    if site == "bilibili":
        opts |= search._cookie_opts()  # không gian Bilibili hay chặn (412 / -352) khi chưa đăng nhập
    return opts


def _urls(w: dict) -> list[str]:
    if w["kind"] in ("trending", "account") or (w["site"], w["kind"]) in BROWSER_SOURCES:  # không qua yt-dlp
        return []
    if w["site"] == "tiktok" and w["kind"] == "channel":  # read in Chrome (tiktok.account_videos)
        return []
    if w["kind"] == "channel" and w["site"] == "youtube":
        return [f"{w['target']}/{tab}" for tab in YT_TABS]
    if w["kind"] == "search":
        if w["site"] == "youtube":
            return [f"https://www.youtube.com/results?search_query={quote_plus(w['target'])}&sp={YT_THIS_MONTH}"]
        return [f"bilisearch{PER_LIST}:{w['target']}"]
    return [w["target"]]


def _entries(info: dict) -> list[dict]:
    """Mục của danh sách, kể cả danh sách lồng nhau."""
    out = []
    for e in info.get("entries") or []:
        if isinstance(e, dict):
            out += _entries(e) if e.get("entries") is not None else [e]
    return out


def _https(url: str | None) -> str | None:
    return "https:" + url[5:] if url and url.startswith("http:") else url


def _thumb(e: dict) -> str | None:
    thumbs = [t for t in e.get("thumbnails") or [] if isinstance(t, dict) and t.get("url")]
    cover = next((t["url"] for t in thumbs if t.get("id") == "cover"), None)  # TikTok: the still cover, not the GIF
    return _https(e.get("thumbnail") or cover or (thumbs[-1]["url"] if thumbs else None))


def av_to_bv(aid: int) -> str:
    tmp, out = (_BV_MAX | aid) ^ _BV_XOR, [""] * 9
    for pos in _BV_ORDER:
        out[pos] = _BV_ALPHABET[tmp % _BV_BASE]
        tmp //= _BV_BASE
    return "BV1" + "".join(out)


def _clip(e: dict, w: dict, owner: str | None) -> dict | None:
    vid = e.get("id")
    if not vid or e.get("ie_key") not in (None, VIDEO_IE[w["site"]]):
        return None  # kênh, playlist con, bộ sưu tập…
    if e.get("live_status") in ("is_live", "is_upcoming"):
        return None
    url = e.get("url") or e.get("webpage_url") or ""
    thumb = _thumb(e)
    if w["site"] == "youtube":
        if not url.startswith("http"):
            url = f"https://www.youtube.com/watch?v={vid}"
        thumb = f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
    elif w["site"] == "tiktok":
        if not re.fullmatch(r"\d{6,25}", str(vid)):
            return None
        if "/video/" not in url:
            url = f"{w['target']}/video/{vid}"
    else:
        m = re.search(r"bilibili\.com/video/(BV\w+|av(\d+))", url)
        if not m:
            return None  # khoá học trả phí (/cheese/), phim bộ… không phải video thường
        vid = m[1] if m[1].startswith("BV") else av_to_bv(int(m[2]))
        url = f"https://www.bilibili.com/video/{vid}"
    return {"id": f"{w['site']}:{vid}", "watch_id": w["id"], "site": w["site"], "url": _https(url),
            "title": (e.get("title") or "").strip(), "uploader": e.get("channel") or e.get("uploader") or owner,
            "duration": e.get("duration") or None, "views": e.get("view_count"), "thumbnail": thumb,
            "likes": e.get("like_count"), "comments": e.get("comment_count"), "pubdate": _stamp(e)}


def _stamp(e: dict) -> float | None:
    """The upload time of a yt-dlp entry (Unix seconds), when it has one."""
    ts = e.get("timestamp") or e.get("release_timestamp")
    if ts:
        return float(ts)
    try:
        return datetime.strptime(str(e.get("upload_date")), "%Y%m%d").timestamp()
    except ValueError:
        return None


def _feed_dates(w: dict, info: dict) -> dict[str, float]:
    """`youtube:<id>` → upload time of the latest videos of a YouTube channel or playlist ({} when unreadable)."""
    if w["site"] != "youtube" or w["kind"] not in ("channel", "playlist"):
        return {}
    ident = info.get("channel_id") if w["kind"] == "channel" else info.get("id")
    if not ident or not re.fullmatch(r"[\w-]+", str(ident)):
        return {}
    key = "channel_id" if w["kind"] == "channel" else "playlist_id"
    try:
        r = httpx.get(YT_FEED, params={key: ident}, timeout=10, follow_redirects=True)
        r.raise_for_status()
        return {f"youtube:{vid}": datetime.fromisoformat(at).timestamp() for vid, at in _FEED_ENTRY.findall(r.text)}
    except (httpx.HTTPError, ValueError):
        return {}


def _details(c: dict) -> dict:
    """Danh sách Bilibili chỉ có link: đọc trang video để lấy tiêu đề, kênh, độ dài, lượt xem, ảnh.

    Không đọc được: bị chặn (412…) thì bỏ qua để lượt sau thử lại; video đã xoá / giới hạn vùng thì coi như đã thấy.
    """
    try:
        with YoutubeDL(_opts(c["site"])) as y:
            info = y.extract_info(c["url"], download=False, process=False) or {}
    except Exception as e:
        return {**c, "status": "retry" if _BLOCK.search(str(e)) else "old"}
    return {**c, "title": (info.get("title") or "").strip(), "uploader": info.get("uploader") or c["uploader"],
            "duration": info.get("duration") or c["duration"], "views": info.get("view_count") or c["views"],
            "thumbnail": _thumb(info) or c["thumbnail"], "pubdate": c.get("pubdate") or _stamp(info),
            "likes": info.get("like_count") or c.get("likes"),
            "comments": info.get("comment_count") or c.get("comments")}


def _short(e: Exception, site: str) -> str:
    msg = re.sub(r"\x1b\[[0-9;]*m", "", str(e)).removeprefix("ERROR: ").strip()
    if site == "bilibili" and _BLOCK.search(msg):
        msg = f"{tr(BILI_BLOCKED)} ({msg[:120]})"
    return msg[:300]


def check(w: dict, depth: int | None = None) -> dict:
    """Đọc lại một nguồn, lưu video chưa thấy. Lần đầu: 10 video mới nhất mỗi danh sách, phần còn lại = đã thấy.
    `depth`: read the `depth` newest of each list instead (see `more`), and every unseen one is new."""
    if w["site"] in DROPPED:  # one added while the engine runs (db deletes them at start): say so
        error = tr(DROPPED_SITE, site=w["site"].capitalize())
        db.update_watch(w["id"], last_error=error)
        return {"new": [], "error": error}
    first = not w["last_checked"] and not depth
    n = depth or PER_LIST
    found: dict[str, dict] = {}
    owner, errors, ok = None, [], False
    dates: dict[str, float] = {}
    if w["kind"] == "trending" and not depth:
        try:
            batch = FEEDS.get(w["site"], trending).fetch(w["target"])
        except (trending.TrendingError, douyin_feed.FeedError, ValueError) as e:
            errors.append(str(e)[:300])
        else:
            ok = True
            for i, c in enumerate(batch):
                found[c["id"]] = {**c, "watch_id": w["id"], "status": "old" if first and i >= TRENDING_TAKE else "new"}
    if w["kind"] == "account":
        try:
            owner, batch = accounts.fetch(w["site"], accounts.split(w["target"])[1], depth or PER_LIST * 2)
        except (accounts.AccountError, TypeError, ValueError) as e:
            errors.append(str(e)[:300])
        else:
            ok = True
            for i, c in enumerate(batch):
                found[c["id"]] = {**c, "watch_id": w["id"], "status": "old" if first and i >= FIRST_TAKE else "new"}
    if w["site"] == "tiktok" and w["kind"] == "channel":  # the account page in Chrome, scrolled `n` deep
        try:
            batch = tiktok.account_videos(w["target"], n, w["id"])
        except (tiktok.FeedError, ValueError) as e:
            errors.append(str(e)[:300])
        else:
            ok = True
            owner = f"@{tiktok.clean_handle(w['target'])}"
            for i, c in enumerate(batch):
                found[c["id"]] = {**c, "status": "old" if first and i >= FIRST_TAKE else "new"}
    if (w["site"], w["kind"]) in BROWSER_SOURCES and not depth:  # a page read in Chrome only shows its top
        read = {("facebook", "search"): facebook.search_videos, ("facebook", "channel"): facebook.page_videos,
                ("tiktok", "search"): tiktok.tag_videos}[(w["site"], w["kind"])]
        try:
            batch = read(w["target"], PER_LIST, w["id"])
        except (facebook.FeedError, tiktok.FeedError, ValueError) as e:
            errors.append(str(e)[:300])
        else:
            ok = True
            for i, c in enumerate(batch):
                found[c["id"]] = {**c, "status": "old" if first and i >= FIRST_TAKE else "new"}
    for url in _urls(w):
        try:
            with YoutubeDL(_opts(w["site"], n)) as y:
                info = y.extract_info(url, download=False) or {}
        except Exception as e:
            errors.append(_short(e, w["site"]))
            continue
        ok = True
        if not dates:
            dates = _feed_dates(w, info)
        if w["kind"] != "search":
            owner = owner or info.get("channel") or info.get("uploader") or info.get("title")
            if w["site"] == "tiktok" and owner and not owner.startswith("@"):
                owner = f"@{owner}"  # a TikTok list has no uploader: its title is the handle
        batch = [c for c in (_clip(e, w, owner) for e in _entries(info)[:n]) if c]
        for i, c in enumerate(batch):
            c["status"] = "old" if first and i >= FIRST_TAKE else "new"
            if c["id"] not in found or c["status"] == "new":
                found[c["id"]] = c
    for cid, ts in dates.items():
        if cid in found and not found[cid].get("pubdate"):
            found[cid]["pubdate"] = ts
    # videos stored before their date was known (the feed, or a flat list read before approximate_date)
    db.fill_pubdates({**{cid: c["pubdate"] for cid, c in found.items() if c.get("pubdate")}, **dates})
    known = db.known_clip_ids(list(found))
    fresh = [c for c in found.values() if c["id"] not in known]
    missing = [c for c in fresh if not c["title"] or (w["site"] == "bilibili" and not c.get("pubdate"))]
    need = sorted(missing, key=lambda c: c["status"] != "new")[:MAX_DETAILS]  # the new ones first
    if need:
        with ThreadPoolExecutor(max_workers=4) as ex:
            done = {c["id"]: c for c in ex.map(_details, need)}
        fresh = [done.get(c["id"], c) for c in fresh]
    fresh = [c for c in fresh if c["status"] != "retry"]
    db.insert_clips(fresh)
    if w["kind"] == "space" or w["site"] == "facebook":  # không trả tên kênh / Page: lấy từ trang video
        owner = owner or next((c["uploader"] for c in fresh if c["uploader"]), None)
    fields = {"last_error": " · ".join(errors) or None}
    if ok:
        fields["last_checked"] = time.time()
    if owner and not w["name"]:
        fields["name"] = owner
    db.update_watch(w["id"], **fields)
    return {"new": [c["id"] for c in fresh if c["status"] == "new"], "error": fields["last_error"]}


def more(ids: list[int] | None = None, step: int = MORE_STEP) -> dict:
    """Older videos of followed accounts, for the Following page's endless scroll (owner, 2026-12-29: "tôi cần cứ kéo
    xuống (scroll down) thì load liên tục như douyin top pick"). Each account (`ids`, else every enabled account) is
    read `step` videos deeper than what is stored from it; unseen ones are stored as new, and videos stored as "old"
    when it was added are shown again first. {"added": n, "errors": {id: text}}."""
    watches = [w for w in db.list_watches() if w["kind"] in ACCOUNT_KINDS
               and (w["id"] in ids if ids is not None else w["enabled"])]
    added, errors = db.reopen_old_clips([w["id"] for w in watches], step), {}

    def one(w: dict) -> list[str]:
        if (w["site"], w["kind"]) in BROWSER_SOURCES:  # a Facebook Page shows its top only
            return []
        r = check(w, depth=min(db.count_watch_clips(w["id"]) + step, MORE_MAX))
        if r["error"]:
            errors[w["id"]] = r["error"]
        return r["new"]

    if not added:
        with ThreadPoolExecutor(max_workers=4) as ex:
            added = sum(len(x) for x in ex.map(one, watches))
    return {"added": added, "errors": errors}


def _resting(w: dict, now: float) -> bool:
    """A Facebook keyword or Page, a TikTok hashtag open a whole browser page: the scheduled round reads each at most
    every 3 hours."""
    return ((w["site"], w["kind"]) in BROWSER_SOURCES and bool(w["last_checked"])
            and now - w["last_checked"] < facebook.SEARCH_REST)


ACCOUNT_KINDS = ("account", "channel", "space", "playlist")  # what Following follows; "search" and "trending" are not


def check_all(ids: list[int] | None = None, auto: bool = False) -> dict:
    """Kiểm tra mọi nguồn đang bật (hoặc các nguồn `ids`). Trả số liệu; "fresh" = id các video mới.
    `auto`: lượt theo lịch, bỏ qua nguồn đang nghỉ (nguồn đọc bằng Chrome: tối đa 3 giờ một lần).
    Without `ids` only followed accounts are checked (`ACCOUNT_KINDS`): Following is accounts only (owner, 2026-12-29:
    "phần đang theo dõi bây giờ tập trung là theo dõi account trên các nền tảng, vì nó duplicate với douyin và bilibili
    ở phần thị trường", then "Chỉ còn tài khoản" on the card about saved keywords and hashtags). A saved list or search
    stays in the database and is still read when asked for by id."""
    now = time.time()
    watches = [w for w in db.list_watches()
               if (w["id"] in ids if ids is not None else w["enabled"] and w["kind"] in ACCOUNT_KINDS)]
    if auto:
        watches = [w for w in watches if not _resting(w, now)]
    new, errors = [], {}
    for w in watches:
        r = check(w)
        new += r["new"]
        if r["error"]:
            errors[str(w["id"])] = r["error"]
    return {"checked": len(watches), "new": len(new), "errors": errors, "fresh": new}
