"""The Trending tab: what people search for right now, one platform at a time (owner, 2026-12-29: "thêm 1 tab trending
để hiện cách từ khoá đang trending trên các nền tảng được không ?"). A keyword opens a scan of it on its platform.

| board      | source                                                           | login            |
| douyin     | Douyin's hot board (douyin_feed, f2 signs it)                    | none             |
| bilibili   | the hot words of Bilibili's search box (s.search.bilibili.com)   | none             |
| baidu      | Baidu's realtime board (top.baidu.com)                           | none             |
| toutiao    | Toutiao's hot board (toutiao.com)                                | none             |
| google     | Google Trends "Trending now", per country (google_trends.py)     | none             |
| tiktok     | Creative Center hashtags, per country (tiktok.trending_tags)     | see below        |

TikTok shows a visitor its top 3 hashtags; with the owner's TikTok For Business cookies, up to 100.

YouTube has no list of trending searches any more (its Trending page closed on 2025-07-21): the YouTube tab shows
Google Trends. A board is read at most once per REST; a failed read keeps the last good one and says why.
"""
import threading
import time

import httpx

from . import google_trends, zh
from .i18n import tr

BOARDS = ("douyin", "bilibili", "baidu", "toutiao", "google", "tiktok")
COUNTRY_BOARDS = ("google", "tiktok")  # the others are China's, whatever the country
SCAN_SITE = {"douyin": "douyin", "bilibili": "bilibili", "baidu": "douyin", "toutiao": "douyin", "google": "youtube",
             "tiktok": "tiktok"}  # the platform a keyword is scanned on; Baidu and Toutiao words suit Douyin
SCAN_MODE = {"tiktok": "hashtag"}
REST = 30 * 60
TAKE = 50
TIMEOUT = 20
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
BILIBILI = "https://s.search.bilibili.com/main/hotword"
BAIDU = "https://top.baidu.com/api/board"
TOUTIAO = "https://www.toutiao.com/hot-event/hot-board/"
_transport: httpx.BaseTransport | None = None  # tests swap in a MockTransport

_lock = threading.Lock()
_cache: dict[str, dict] = {}


class TrendsError(Exception):
    pass


def _num(v) -> int | None:
    try:
        n = int(float(v))
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


def _word(text) -> str:
    return " ".join(str(text or "").split())[:120]


def _json(url: str, params: dict | None = None, name: str = "") -> dict:
    try:
        with httpx.Client(timeout=TIMEOUT, transport=_transport, follow_redirects=True,
                          headers={"User-Agent": UA}) as c:
            r = c.get(url, params=params)
    except httpx.HTTPError as e:
        raise TrendsError(tr("Could not reach {name}: {error}", name=name, error=type(e).__name__)) from None
    if r.status_code != 200:
        raise TrendsError(tr("{name} answered {status}", name=name, status=r.status_code))
    try:
        data = r.json()
    except ValueError:
        raise TrendsError(tr("{name} sent something unreadable", name=name)) from None
    return data if isinstance(data, dict) else {}


def _bilibili() -> list[dict]:
    data = _json(BILIBILI, {"limit": TAKE}, "Bilibili")
    return [{"word": _word(x.get("keyword") or x.get("show_name")), "heat": _num(x.get("heat_score"))}
            for x in data.get("list") or [] if isinstance(x, dict)]


def _baidu() -> list[dict]:
    data = _json(BAIDU, {"platform": "pc", "tab": "realtime"}, "Baidu")
    cards = (data.get("data") or {}).get("cards") or []
    items = (cards[0] or {}).get("content") or [] if cards else []
    return [{"word": _word(x.get("query") or x.get("word")), "heat": _num(x.get("hotScore")),
             "note": _word(x.get("desc"))[:200] or None}
            for x in items if isinstance(x, dict) and not x.get("isTop")]


def _toutiao() -> list[dict]:
    data = _json(TOUTIAO, {"origin": "toutiao_pc"}, "Toutiao")
    return [{"word": _word(x.get("QueryWord") or x.get("Title")), "heat": _num(x.get("HotValue"))}
            for x in data.get("data") or [] if isinstance(x, dict)]


def _douyin() -> list[dict]:
    from . import douyin, douyin_feed
    try:
        raw = douyin._run(douyin_feed._board())
    except Exception as e:  # f2 not loaded / offline / signature out of date
        raise TrendsError(tr("Douyin returned an error: {error}", error=str(e)[:200])) from e
    return [{"word": t["word"], "heat": _num(t.get("hot"))} for t in douyin_feed._topics(raw, TAKE)]


def _google(country: str) -> list[dict]:
    got = google_trends.searches(country)
    if got.get("error") and not got.get("items"):
        raise TrendsError(got["error"])
    return [{"word": i["term"], "heat": i.get("traffic"), "note": (i.get("news") or [{}])[0].get("title")}
            for i in got.get("items") or []]


def _tiktok(country: str) -> list[dict]:
    from . import tiktok
    try:
        return [{"word": "#" + t, "heat": None} for t in tiktok.trending_tags(country)]
    except tiktok.FeedError as e:
        raise TrendsError(str(e)) from e


def _read(board: str, country: str) -> list[dict]:
    """The board's keywords now, hottest first. Tests fake the sites."""
    if board == "google":
        rows = _google(country)
    elif board == "tiktok":
        rows = _tiktok(country)
    else:
        rows = {"douyin": _douyin, "bilibili": _bilibili, "baidu": _baidu, "toutiao": _toutiao}[board]()
    out: list[dict] = []
    for r in rows:
        if r["word"] and all(o["word"] != r["word"] for o in out):
            out.append({**r, "rank": len(out) + 1})
    if not out:
        raise TrendsError(tr("{board} showed no keyword", board=board))
    return out[:TAKE * 2]


def check_board(board: str) -> str:
    if board not in BOARDS:
        raise ValueError(tr("Unknown list: {name}", name=str(board)[:40]))
    return board


def view(board: str, country: str = "FR", force: bool = False, now: float | None = None) -> dict:
    """{board, country, items, checked_at, error, scan_site, scan_mode, note} — read again when older than REST.

    Each item: word, heat (the board's own number, None when it gives none), rank, note (a news title or a line of
    context), vi (its Vietnamese, from the words already translated: `translate` fills them), prev_rank (its rank at
    the read before, None when it is new)."""
    board = check_board(board)
    country = (country or "FR").upper() if board in COUNTRY_BOARDS else "CN"
    if board == "google" and country not in google_trends.COUNTRIES:
        raise ValueError(tr("Google Trends has no list for {country}", country=country[:8]))
    key = f"{board}:{country}"
    now = now or time.time()
    with _lock:
        have = dict(_cache.get(key) or {})
    if force or not have.get("checked_at") or now - have["checked_at"] >= REST:
        try:
            items, error = _read(board, country), None
            before = {i["word"]: i["rank"] for i in have.get("items") or []}
            items = [{**i, "prev_rank": before.get(i["word"])} if before else i for i in items]
        except TrendsError as e:
            items, error = have.get("items") or [], str(e)
        have = {"items": items, "checked_at": now, "error": error}
        with _lock:
            _cache[key] = have
    words = [i["word"] for i in have.get("items") or []]
    vi = zh.cached(words, "vi") if board not in ("google",) else {}
    return {"board": board, "country": country, "checked_at": have.get("checked_at"), "error": have.get("error"),
            "items": [{**i, "vi": vi.get(i["word"])} for i in have.get("items") or []],
            "scan_site": SCAN_SITE[board], "scan_mode": SCAN_MODE.get(board, "keyword"),
            "logged_in": _tiktok_login() if board == "tiktok" else None}


def _tiktok_login() -> bool:
    from . import search
    jar = search.site_cookies("tiktok.com")
    return any(jar.get(k) for k in ("sessionid", "sessionid_ss", "sid_tt", "sessionid_ads"))


def translate(board: str, country: str = "FR") -> dict:
    """The board's keywords in Vietnamese (one Claude Haiku call for the ones not translated yet), then the board."""
    got = view(board, country)
    zh.translate([i["word"] for i in got["items"]], "vi")
    return view(board, country)
