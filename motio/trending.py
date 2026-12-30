"""Bilibili's public trending lists (ranking per category, popular, weekly must-watch) as rows for "New videos", plus
trending videos by category or by tag (a keyword).

Plain JSON, no login and no signature (checked on the owner's Mac on 2026-10-02):
- `x/web-interface/ranking/v2?rid=<category>&type=all` (rid 0 = every category), `x/web-interface/popular`;
- the weekly list is `popular/series/list` (numbers) then `popular/series/one?number=<latest>`, which also wants an
  anonymous buvid3 / buvid4 cookie from `x/frontend/finger/spi`.
Bilibili answers code -352 to a short User-Agent ("Mozilla/5.0"), so every call sends a full browser one.

A category (`bilibili:category:<key>`, `CATEGORIES`) is a ranking and / or a few Chinese tags; a tag
(`bilibili:tag:<word>`) is one keyword. Tags go through Bilibili's search (`x/web-interface/wbi/search/type`, most
played in the last `WINDOW_DAYS`), which wants the public "wbi" signature (a md5 of the sorted query plus a key made
from two file names that `x/web-interface/nav` hands out) and the anonymous buvid cookies. A search hit has no
copyright or paid flags, so each hit is read once more (`x/web-interface/wbi/view`) and kept or dropped by the
same rules as a ranking item.

What is kept: no repost (`copyright` 2, somebody else's video), nothing paid, and nothing under 15 s. `copyright` 3
means the uploader left the field empty ("未填写"): on 2026-12-30 it was on 26 of the 50 videos of the popular list,
official game trailers and creators' own work among them, and leaving those out is why the Market showed so few new
Bilibili videos (owner, 2026-12-30: "thị trường tôi thấy rất ít video mới toàn video nhiều ngày trước"). A
creator's "no reprint" tick is Bilibili's default (about 99 % of a ranking) and says nothing, so it is ignored (owner,
2026-10-16).

The Market's windows (24 h, 72 h, 7 days, 30 days: owner, 2026-12-30) come from `market_pool`: the popular list (10
pages), the all-category ranking and, per sub-category (`ZONES`), the most played videos posted in a date range
(`x/web-interface/newlist_rank`, what a category page's "most played" tab asks; no login, no signature). Checked from
a cloud machine on 2026-12-30: 121 sub-categories in 9 s with 4 at a time, none refused; its index is about a day
behind (on 2026-12-31 03:00 Beijing time it held videos up to 2026-12-29 01:00), so the last day comes from the
popular list (136 of its 500 videos were under 24 h old).
"""
import calendar
import hashlib
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode

import httpx

from .i18n import tr

API = "https://api.bilibili.com"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/130.0.0.0 Safari/537.36")
PREFIX = "bilibili:"
# rid → English name of the ranking category (the app shows its own translated names, keyed by the target)
RANKINGS = {0: "All categories", 181: "Film & TV", 5: "Entertainment", 36: "Knowledge", 188: "Tech", 160: "Life",
            211: "Food", 4: "Games", 1: "Animation", 3: "Music", 129: "Dance", 217: "Animals", 223: "Cars",
            234: "Sports", 155: "Fashion", 119: "Memes", 168: "Chinese animation"}
# Bilibili redrew its categories in 2025. The old rids above still answer, but with a list frozen at that time (checked
# 2026-11-13: every video about 590 days old), so the request uses today's id. The targets keep the old rid: saved
# sources and the app's names stay as they are. Life (160) and Chinese animation (168) have no ranking that is still
# updated; `STALE_DAYS` reports them instead of showing two-year-old videos as new.
CURRENT_RID = {181: 1001, 5: 1002, 36: 1010, 188: 1012, 211: 1020, 4: 1008, 1: 1005, 3: 1003, 129: 1004, 217: 1024,
               223: 1013, 234: 1018, 155: 1014, 119: 1007}
STALE_DAYS = 90  # a ranking whose newest video is older than this is one Bilibili stopped updating
POPULAR, WEEKLY = "popular", "weekly"
# Categories the owner picks from (Trending screen): English name (the app translates it from the target), the ranking
# rids it reads and the Chinese tags it searches. Adding one here is all it takes; the app lists `CATEGORIES`.
CATEGORIES = {
    "tech": {"name": "Tech", "rankings": (188,), "tags": ()},
    "ai": {"name": "AI & tools", "rankings": (), "tags": ("人工智能", "AI工具", "大模型", "AIGC")},
    "ai_film": {"name": "AI films & series", "rankings": (), "tags": ("AI短片", "AI电影", "AI短剧", "AI漫剧")},
    "film_tv": {"name": "Series & films", "rankings": (181,), "tags": ()},
    "knowledge": {"name": "Knowledge & science", "rankings": (36,), "tags": ()},
    "lifestyle": {"name": "Lifestyle & savoir-vivre", "rankings": (), "tags": ("礼仪", "生活技巧", "情商", "收纳整理")},
    "food": {"name": "Food", "rankings": (211,), "tags": ()},
    "travel": {"name": "Travel", "rankings": (), "tags": ("旅行", "旅游攻略", "citywalk")},
}
# Sub-categories (tid: name, Bilibili's own) read for the Market's windows; films, series, documentaries and
# finished / running anime are Bilibili's own catalogue (paid or licensed), so they are left out.
ZONES = {24: "MAD·AMV", 25: "MMD·3D", 257: "配音", 210: "手办·模玩", 86: "特摄", 253: "动漫杂谈", 27: "综合",
         51: "资讯", 152: "官方延伸", 168: "国产原创相关", 169: "布袋戏", 170: "资讯", 195: "动态漫·广播剧",
         28: "原创音乐", 29: "音乐现场", 31: "翻唱", 59: "演奏", 243: "乐评盘点", 30: "VOCALOID·UTAU", 193: "MV",
         266: "音乐粉丝饭拍", 265: "AI音乐", 267: "电台", 244: "音乐教学", 130: "音乐综合", 20: "宅舞",
         198: "街舞", 199: "明星舞蹈", 200: "国风舞蹈", 154: "舞蹈综合", 156: "舞蹈教程", 17: "单机游戏",
         171: "电子竞技", 172: "手机游戏", 65: "网络游戏", 173: "桌游棋牌", 121: "GMV", 136: "音游", 19: "Mugen",
         201: "科学科普", 228: "人文历史", 207: "财经商业", 208: "校园学习", 209: "职业职场", 229: "设计·创意",
         122: "野生技术协会", 230: "软件应用", 231: "计算机技术", 233: "极客DIY", 235: "篮球", 249: "足球",
         164: "健身", 236: "竞技体育", 237: "运动文化", 238: "运动综合", 258: "汽车知识科普", 227: "购车攻略",
         247: "新能源车", 245: "赛车", 246: "改装玩车", 240: "摩托车", 248: "房车", 176: "汽车生活", 138: "搞笑",
         254: "亲子", 250: "出行", 251: "三农", 239: "家居房产", 161: "手工", 162: "绘画", 21: "日常",
         212: "美食侦探", 213: "美食测评", 214: "田园美食", 215: "美食记录", 218: "喵星人", 219: "汪星人",
         222: "小宠异宠", 221: "野生动物", 220: "动物二创", 75: "动物综合", 22: "鬼畜调教", 26: "音MAD",
         126: "人力VOCALOID", 216: "鬼畜剧场", 127: "教程演示", 157: "美妆护肤", 252: "仿妆cos", 158: "穿搭",
         159: "时尚潮流", 203: "热点", 204: "环球", 205: "社会", 206: "综合", 241: "娱乐杂谈", 262: "CP安利",
         263: "颜值安利", 264: "娱乐资讯", 137: "明星综合", 71: "综艺", 182: "影视杂谈", 183: "影视剪辑",
         260: "影视整活", 259: "AI影像", 184: "预告·资讯", 85: "小剧场", 256: "短片", 261: "影视综合"}
POOL_RANGES = ((3, 20), (7, 20), (30, 20))  # (days back, videos per sub-category) read for the Market's pool
POOL_PAGES = 10  # pages of the popular list read for it (50 a page)
WINDOW_DAYS = 7  # a tag looks at what was posted in the last week
WINDOWS = (7, 30)  # a Bilibili keyword on the Scan screen: the last week, or the last month (owner, 2026-12-29)
RANKING_MAX_AGE_DAYS = 30  # a category's ranking part skips older videos (a ranking also lists year-old ones)
TAG_TAKE = 20  # usable videos kept per tag
TAG_POOL = 30  # search hits read (paid / film flags checked) per tag at most
RETRY_WAITS = (3.0, 8.0)  # seconds before reading again the videos Bilibili refused for too many requests
SCAN_PAGE = 50  # search hits per page for the Scan screen (Bilibili's largest page)
TAG_MAX = 40  # longest tag, in characters
MIN_SECONDS = 15
TAKE = 100  # rows read from a list (a ranking has up to 100)
TIMEOUT = 30.0
_transport: httpx.BaseTransport | None = None  # tests swap in an httpx.MockTransport


class TrendingError(RuntimeError):
    pass


class Blocked(TrendingError):
    """Bilibili refused the request for now (412, 429, -352, -412, -799): too many requests, not a missing video."""


def tag_ok(word: str) -> bool:
    """A tag is a few words with no control characters (it goes into a search query and a target string)."""
    return bool(word) and len(word) <= TAG_MAX and word == " ".join(word.split()) and word.isprintable()


def parse(target: str) -> tuple[str, int | str | None]:
    """"bilibili:ranking:181" → ("ranking", 181); "bilibili:popular" → ("popular", None);
    "bilibili:category:ai" → ("category", "ai"); "bilibili:tag:AI短片" → ("tag", "AI短片"). ValueError otherwise."""
    kind, _, rest = target.removeprefix(PREFIX).partition(":")
    if target.startswith(PREFIX):
        if kind == "ranking" and rest.isdigit() and int(rest) in RANKINGS:
            return "ranking", int(rest)
        if not rest and kind in (POPULAR, WEEKLY):
            return kind, None
        if kind == "category" and rest in CATEGORIES:
            return "category", rest
        if kind == "tag" and tag_ok(rest):
            return "tag", rest
    raise ValueError(tr("Unknown Bilibili trending list: {target}", target=target[:80]))


def name(target: str) -> str:
    """English name saved on the source (the app translates it from the target)."""
    kind, arg = parse(target)
    if kind == "ranking":
        return f"Bilibili ranking · {RANKINGS[arg]}"
    if kind == "category":
        return f"Bilibili · {CATEGORIES[arg]['name']}"
    if kind == "tag":
        return f"Bilibili tag · {arg}"
    return "Bilibili popular" if kind == POPULAR else "Bilibili weekly must-watch"


def _get(client: httpx.Client, path: str, params: dict | None = None, **headers) -> dict:
    try:
        r = client.get(f"{API}{path}", params=params, headers=headers)
    except httpx.HTTPError as e:
        raise TrendingError(tr("Could not reach Bilibili: {error}", error=str(e)[:200])) from e
    try:
        body = r.json()
    except ValueError:
        body = {}
    body = body if isinstance(body, dict) else {}
    code = body.get("code")
    if r.status_code in (412, 429) or code in (-352, -412, -799):
        raise Blocked(tr("Bilibili blocked the request ({code}): try again later", code=code or r.status_code))
    if r.status_code != 200 or code != 0 or not isinstance(body.get("data"), dict):
        raise TrendingError(tr("Bilibili returned an error: {error}", error=f"{r.status_code} {body.get('message')}"))
    return body["data"]


def _anonymous_cookies(client: httpx.Client) -> None:
    """buvid3 / buvid4 without logging in: the weekly list is refused without them."""
    data = _get(client, "/x/frontend/finger/spi")
    for key, cookie in (("b_3", "buvid3"), ("b_4", "buvid4")):
        if data.get(key):
            client.cookies.set(cookie, data[key], domain=".bilibili.com")


def _https(url: str | None) -> str | None:
    return "https:" + url[5:] if url and url.startswith("http:") else url


def usable(v: dict) -> bool:
    """A video the owner could reasonably dub or comment on: not a repost (copyright 2; 1 is the uploader's own, 3 is
    the field left empty, see the module's note) and not paid."""
    rights = v.get("rights") or {}
    if not v.get("bvid") or v.get("copyright") == 2 or v.get("is_ogv") or rights.get("movie"):
        return False
    if rights.get("pay") or rights.get("arc_pay") or rights.get("ugc_pay"):
        return False
    return (v.get("duration") or 0) >= MIN_SECONDS


def clip(v: dict, rank: int) -> dict:
    """One list item → a `clip` row (see db.insert_clips)."""
    stat = v.get("stat") or {}
    return {"id": f"bilibili:{v['bvid']}", "site": "bilibili", "url": f"https://www.bilibili.com/video/{v['bvid']}",
            "title": (v.get("title") or "").strip(), "uploader": (v.get("owner") or {}).get("name") or "",
            "duration": v.get("duration") or None, "views": stat.get("view"), "likes": stat.get("like"),
            "comments": stat.get("reply"),
            "pubdate": v.get("pubdate") or None, "category": v.get("tname") or None,
            "thumbnail": _https(v.get("pic")), "rank": rank,
            "channel_id": f"bilibili:{mid}" if (mid := (v.get("owner") or {}).get("mid")) else None}


# ---------- search by tag ("wbi" signature) ----------
_WBI_ORDER = (46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35, 27, 43, 5, 49, 33, 9, 42, 19, 29, 28, 14, 39,
              12, 38, 41, 13, 37, 48, 7, 16, 24, 55, 40, 61, 26, 17, 0, 1, 60, 51, 30, 4, 22, 25, 54, 21, 56, 59, 6, 63,
              57, 62, 11, 36, 20, 34, 44, 52)
_WBI_TTL = 3600
_wbi_cache: dict = {"key": None, "at": 0.0}
_wbi_lock = threading.Lock()


def _wbi_key(client: httpx.Client) -> str:
    """The signing key: the file names of the two pictures in `nav`, shuffled by Bilibili's fixed table (an hour)."""
    with _wbi_lock:
        if _wbi_cache["key"] and time.time() - _wbi_cache["at"] < _WBI_TTL:
            return _wbi_cache["key"]
        # nav answers code -101 ("not logged in") together with the pictures, so it is read by hand, not through _get
        try:
            body = client.get(f"{API}/x/web-interface/nav").json()
            img = body["data"]["wbi_img"]
            raw = "".join(u.rsplit("/", 1)[1].split(".")[0] for u in (img["img_url"], img["sub_url"]))
            key = "".join(raw[i] for i in _WBI_ORDER)[:32]
        except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError) as e:
            raise TrendingError(tr("Could not reach Bilibili: {error}", error=str(e)[:200])) from e
        _wbi_cache.update(key=key, at=time.time())
        return key


def _signed(client: httpx.Client, params: dict) -> dict:
    """`params` plus `wts` and `w_rid` (md5 of the sorted, cleaned query and the key)."""
    params = {**params, "wts": int(time.time())}
    query = urlencode({k: re.sub(r"[!'()*]", "", str(params[k])) for k in sorted(params)})
    return {**params, "w_rid": hashlib.md5((query + _wbi_key(client)).encode()).hexdigest()}


def _search(client: httpx.Client, word: str, page: int = 1, size: int = TAG_POOL,
            days: int = WINDOW_DAYS) -> list[dict]:
    """The most played videos of the last `days` (a week by default) for one keyword, as Bilibili search hits."""
    now = int(time.time())
    data = _get(client, "/x/web-interface/wbi/search/type", _signed(client, {
        "search_type": "video", "keyword": word, "order": "click", "page": page, "page_size": size,
        "pubtime_begin_s": now - days * 86400, "pubtime_end_s": now}))
    return [h for h in data.get("result") or [] if isinstance(h, dict) and h.get("bvid")]


def _detail(client: httpx.Client, hit: dict, blocked: list | None = None) -> dict | None:
    """A search hit read again for its copyright / paid flags (a hit carries none). None when Bilibili does not
    answer for this one; a refusal for too many requests also puts the hit in `blocked`, to try again slower."""
    try:
        v = _get(client, "/x/web-interface/wbi/view", _signed(client, {"bvid": hit["bvid"]}))
    except Blocked:
        if blocked is not None:
            blocked.append(hit)
        return None
    except TrendingError:
        return None
    if v.get("bvid") != hit["bvid"]:
        return None
    return {**v, "tname": re.sub(r"\s+", "", hit.get("typename") or "") or v.get("tname")}  # view leaves tname empty


def _tag(client: httpx.Client, word: str, take: int) -> list[dict]:
    hits = _search(client, word)
    found: list[dict] = []
    with ThreadPoolExecutor(max_workers=4) as ex:
        for i in range(0, len(hits), 8):  # a few at a time: stop reading once there are enough, and go easy on Bilibili
            found += [v for v in ex.map(lambda h: _detail(client, h), hits[i:i + 8]) if v and usable(v)]
            if len(found) >= take:
                break
    return found[:take]


class Batch(list):
    """A batch of rows that also says how many hits the site gave before `usable` dropped some (`hits`), and how many
    of them Bilibili refused to describe for too many requests (`blocked`)."""
    hits = 0
    blocked = 0


def search_tag(word: str, offset: int = 0, take: int = 50, days: int = WINDOW_DAYS) -> list[dict]:
    """One batch of a keyword search for the Scan screen: hits `offset` to `offset + take` of the most played of the
    last week (pages of SCAN_PAGE), the usable ones as `clip` rows. TrendingError if Bilibili says no."""
    with _new_client() as client:
        _anonymous_cookies(client)
        first = offset // SCAN_PAGE + 1
        skip = offset - (first - 1) * SCAN_PAGE
        hits: list[dict] = []
        for page in range(first, first + take // SCAN_PAGE + 2):
            batch = _search(client, word, page, SCAN_PAGE, days)
            hits += batch
            if len(batch) < SCAN_PAGE or len(hits) >= skip + take:
                break
        hits = hits[skip:skip + take]
        blocked: list[dict] = []
        with ThreadPoolExecutor(max_workers=4) as ex:
            got = dict(zip([h["bvid"] for h in hits], ex.map(lambda h: _detail(client, h, blocked), hits),
                           strict=True))
        for wait in RETRY_WAITS:  # refused for too many requests: once more each, one at a time, after a pause
            if not blocked:
                break
            time.sleep(wait)
            again, blocked = blocked, []
            for h in again:
                got[h["bvid"]] = _detail(client, h, blocked)
        found = [v for h in hits if (v := got.get(h["bvid"])) and usable(v)]  # in the search's order
    out = Batch(clip(v, offset + i + 1) for i, v in enumerate(found))
    out.hits = len(hits)  # Scan pages on while Bilibili gives hits, even when most were reposts or paid (PC test 29/12)
    out.blocked = len(blocked)  # still refused: the scan says the table may miss these (QA 29/12: 51 of 197, no word)
    return out


def _new_client() -> httpx.Client:
    return httpx.Client(timeout=TIMEOUT, transport=_transport, follow_redirects=True,
                        headers={"User-Agent": UA, "Referer": "https://www.bilibili.com"})


def _ranking_rows(client: httpx.Client, rid: int) -> list[dict]:
    """Every row of a ranking, best first. TrendingError when Bilibili no longer updates it (see `CURRENT_RID`)."""
    data = _get(client, "/x/web-interface/ranking/v2", {"rid": CURRENT_RID.get(rid, rid), "type": "all"})
    rows = [v for v in data.get("list") or [] if isinstance(v, dict)]
    dates = [v["pubdate"] for v in rows if isinstance(v.get("pubdate"), (int, float))]
    if dates and max(dates) < time.time() - STALE_DAYS * 86400:
        raise TrendingError(tr("Bilibili no longer updates this ranking: follow a tag or the popular list instead"))
    return rows


def _ranking(client: httpx.Client, rid: int) -> list[dict]:
    return [v for v in _ranking_rows(client, rid) if usable(v)]


def _category(client: httpx.Client, key: str, take: int) -> list[dict]:
    """A category: its rankings first (each best first), then the most played of each tag, interleaved by rank."""
    cat = CATEGORIES[key]
    lists, errors = [], []
    _anonymous_cookies(client)
    oldest = time.time() - RANKING_MAX_AGE_DAYS * 86400
    for rid in cat["rankings"]:
        try:
            lists.append([v for v in _ranking(client, rid) if (v.get("pubdate") or 0) >= oldest])
        except TrendingError as e:
            errors.append(e)
    per_tag = max(5, -(-take // max(len(cat["tags"]), 1)))  # a share each: they are interleaved below
    for word in cat["tags"]:
        try:
            lists.append(_tag(client, word, per_tag))
        except TrendingError as e:
            errors.append(e)
    if errors and not any(lists):
        raise errors[0]  # every part failed: say why, instead of an empty list that looks like "nothing trending"
    merged, seen = [], set()
    for rank in range(max(map(len, lists), default=0)):  # first of each list, then second of each…
        for items in lists:
            if rank < len(items) and items[rank]["bvid"] not in seen:
                seen.add(items[rank]["bvid"])
                merged.append(items[rank])
    return merged[:take]


def fetch(target: str, take: int = TAKE, page: int = 1) -> list[dict]:
    """The videos of a trending list, category or tag, best first, as `clip` rows. TrendingError if Bilibili says no.
    `page`: the popular list's page (50 a page; the Market's endless scroll reads the next ones)."""
    kind, arg = parse(target)
    with _new_client() as client:
        if kind == "tag":
            _anonymous_cookies(client)
            items = _tag(client, arg, min(take, TAG_TAKE))
            return [clip(v, i + 1) for i, v in enumerate(items)]
        if kind == "category":
            items = _category(client, arg, min(take, TAG_TAKE))
            return [clip(v, i + 1) for i, v in enumerate(items)]
        if kind == "ranking":
            data = {"list": _ranking_rows(client, arg)}
        elif kind == POPULAR:
            data = _get(client, "/x/web-interface/popular", {"ps": 50, "pn": page})
        else:
            _anonymous_cookies(client)
            numbers = [s.get("number") or 0 for s in _get(client, "/x/web-interface/popular/series/list").get("list")
                       or []]
            if not numbers:
                raise TrendingError(tr("Bilibili returned an error: {error}", error="no weekly list"))
            n = max(numbers)
            data = _get(client, "/x/web-interface/popular/series/one", {"number": n},
                        Referer=f"https://www.bilibili.com/v/popular/weekly?num={n}", Origin="https://www.bilibili.com")
    items = [v for v in data.get("list") or [] if isinstance(v, dict)][:take]
    return [clip(v, i + 1) for i, v in enumerate(items) if usable(v)]


# ---------- the Market's pool: what was most played lately (market.py) ----------
_BEIJING = 8 * 3600


def _seconds(text) -> int | None:
    """"303", 303 or "5:03" → seconds."""
    if isinstance(text, (int, float)):
        return int(text)
    parts = str(text or "").split(":")
    try:
        n = 0
        for p in parts:
            n = n * 60 + int(p)
        return n
    except ValueError:
        return None


def _posted(text) -> float | None:
    """"2026-12-29 00:05:00" (Beijing time) → a Unix time."""
    try:
        t = time.strptime(str(text), "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
    return calendar.timegm(t) - _BEIJING


def _newlist_clip(v: dict, zone: str) -> dict | None:
    """One `newlist_rank` item → a `clip` row; None for a paid or too short one."""
    if not v.get("bvid") or v.get("is_pay") or v.get("badgepay"):
        return None
    seconds = _seconds(v.get("duration"))
    if seconds is not None and seconds < MIN_SECONDS:
        return None
    mid = v.get("mid")
    return {"id": f"bilibili:{v['bvid']}", "site": "bilibili", "url": f"https://www.bilibili.com/video/{v['bvid']}",
            "title": re.sub(r"<[^>]+>", "", v.get("title") or "").strip(), "uploader": v.get("author") or "",
            "duration": seconds or None, "views": _int(v.get("play")), "likes": None, "comments": _int(v.get("review")),
            "pubdate": _posted(v.get("pubdate")), "category": zone, "thumbnail": _https(
                "https:" + v["pic"] if str(v.get("pic") or "").startswith("//") else v.get("pic")),
            "rank": None, "channel_id": f"bilibili:{mid}" if mid else None}


def _int(v) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _newlist(client: httpx.Client, tid: int, days: int, size: int, now: float) -> list[dict]:
    """The most played videos of one sub-category posted in the last `days` days (Beijing dates)."""
    day = time.strftime("%Y%m%d", time.gmtime(now + _BEIJING))
    first = time.strftime("%Y%m%d", time.gmtime(now + _BEIJING - days * 86400))
    data = _get(client, "/x/web-interface/newlist_rank", {
        "main_ver": "v3", "search_type": "video", "view_type": "hot_rank", "copy_right": -1, "new_web_tag": 1,
        "order": "click", "cate_id": tid, "page": 1, "pagesize": size, "time_from": first, "time_to": day})
    return [c for v in data.get("result") or [] if isinstance(v, dict) and (c := _newlist_clip(v, ZONES[tid]))]


def market_pool(now: float | None = None) -> list[dict]:
    """The Market's Bilibili pool: what was most played among the videos of the last 30 days, as `clip` rows without
    a rank (market.py ranks them per window). TrendingError when every part failed."""
    now = now or time.time()
    rows: dict[str, dict] = {}
    errors: list[TrendingError] = []

    def keep(row: dict) -> None:
        have = rows.get(row["id"])
        if not have or (row.get("views") or 0) >= (have.get("views") or 0):
            rows[row["id"]] = {**(have or {}), **{k: v for k, v in row.items() if v is not None}}

    with _new_client() as client:
        for page in range(1, POOL_PAGES + 1):
            try:
                data = _get(client, "/x/web-interface/popular", {"ps": 50, "pn": page})
            except TrendingError as e:
                errors.append(e)
                break
            for v in data.get("list") or []:
                if isinstance(v, dict) and usable(v):
                    keep({**clip(v, 0), "rank": None})
            if data.get("no_more"):
                break
        try:
            for v in _ranking_rows(client, 0):
                if usable(v):
                    keep({**clip(v, 0), "rank": None})
        except TrendingError as e:
            errors.append(e)
        jobs = [(tid, days, size) for days, size in POOL_RANGES for tid in ZONES]

        def one(job):
            try:
                return _newlist(client, *job, now)
            except TrendingError as e:
                errors.append(e)
                return []

        with ThreadPoolExecutor(max_workers=4) as ex:
            for part in ex.map(one, jobs):
                for row in part:
                    keep(row)
    oldest = now - 31 * 86400
    out = [r for r in rows.values() if (r.get("pubdate") or now) >= oldest]
    if not out and errors:
        raise errors[0]
    return out
