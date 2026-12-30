"""The Feed's "Market": what is trending now in one country, platform by platform (owner, 2026-12-28: "phải chia theo
quốc gia nữa nhá").

A list is a key `<site>:<country>[:<category>]`:
- `youtube:FR:0`: YouTube's most popular videos in France (YouTube Data API, the owner's key: youtube_api.py), for one
  YouTube category ("0" = all);
- `tiktok:FR`: the videos of the hashtags TikTok Creative Center shows as trending in France over 7 days (3 for a
  visitor), read in a headless Chrome (tiktok.py), only those of the last 10 days in French, by views per hour;
- `facebook:reels`: the Reels Facebook's Reels tab suggests to the owner's account (their cookies.txt): Facebook's pick
  for that account, not a country's chart, shown with every country but China;
- `bilibili:popular`: Bilibili's popular list: China's market, shown with every country as ideas to remake. Its titles
  get a Vietnamese line (translate.py, Claude Haiku with the dub's key) when the key is set.

Douyin left the Market on 2026-12-30 (owner: "phần thị trường không cần phải có douyin, vì tôi có nick douyin và app
douyin hàng ngày tôi có thể xem"): its hot keywords are on the Trending screen (trends.py) and its accounts in
Following.

Each read keeps the list (ranked) and the rank every video had at the read before, so the app shows what climbs. A list
is read again when it is older than `REST` and someone looks at it, one background read per list at a time.

Windows (owner, 2026-12-30: "tôi muốn xem những video nhiều lượt xem nhất trong vòng 24h trước, 72 giờ trước, 1
tuần trước, 1 tháng trước"): the Bilibili and TikTok lists are a pool of the videos of the last 30 days. Each read
adds what it found to what the last reads found (`db.market_save(kept=…)`), and the app picks a window: the videos
posted in it, most viewed first. A video read again gets its new numbers; one not seen again keeps its last ones.
"""
import threading
import time

from . import db, facebook, google_trends, growth, tiktok, topics, translate, trending, youtube_api
from .i18n import tr

COUNTRIES = ("FR", "DE", "VN", "US", "CN")  # owner's plan 2026-12-28; more can be added here
LANGUAGE = {"FR": "fr", "DE": "de", "VN": "vi", "US": "en", "CN": "zh"}  # a scan in that country keeps this language
REST = 3 * 3600
TAKE = 50
MORE_STEP = 50  # the endless scroll reads this many more videos of a list each time
MORE_MAX = 300  # a list never holds more
YOUTUBE_MAX = 200  # YouTube's most popular chart has at most 200 videos
FACEBOOK = "facebook:reels"
CHINA = ["bilibili:popular"]  # the same list whatever the country
WINDOWS = {"24h": 86400, "72h": 3 * 86400, "7d": 7 * 86400, "30d": 30 * 86400}
WINDOWED = ("bilibili", "tiktok")  # sites whose list is a pool of the last POOL_DAYS days, shown by window
POOL_DAYS = 30
POOL_PER_WINDOW = 200  # each window keeps at least its most viewed this many in the pool
POOL_MAX = 900

_lock = threading.Lock()
_reading: set[str] = set()


def check_country(country: str) -> str:
    country = (country or "").upper()
    if country not in COUNTRIES:
        raise ValueError(tr("Unknown country: {country}", country=country[:8]))
    return country


def keys(country: str, category: str = "0") -> list[str]:
    """The lists shown for a country, in the order the app shows them."""
    country = check_country(country)
    if country == "CN":
        return list(CHINA)
    if category not in youtube_api.CATEGORIES:
        raise ValueError(tr("Unknown YouTube category: {category}", category=str(category)[:8]))
    return [f"youtube:{country}:{category}", f"tiktok:{country}", FACEBOOK, *CHINA]


def read(key: str) -> list[dict]:
    """Read one list now: ranked clip rows. Raises the source's own error."""
    site, _, rest = key.partition(":")
    country, _, category = rest.partition(":")
    if site == "youtube":
        return youtube_api.most_popular(country, category or "0", TAKE)
    if site == "tiktok":
        return tiktok.trending_videos(country, POOL_MAX, LANGUAGE.get(country), days=POOL_DAYS)
    if key == FACEBOOK:
        return facebook.reels_videos(20)
    if key == "bilibili:popular":
        return trending.market_pool()
    raise ValueError(key)


ERRORS = (youtube_api.ApiError, tiktok.FeedError, facebook.FeedError, trending.TrendingError, ValueError)


def refresh(key: str) -> None:
    """Read one list and store it; an error is stored on the list (the last good list stays)."""
    try:
        rows = read(key)
    except ERRORS as e:
        db.market_save(key, None, str(e)[:300])
    except Exception as e:  # a source that changed its page must not kill the background thread
        db.market_save(key, None, f"{type(e).__name__}: {e}"[:300])
    else:
        kept = None
        if key.split(":")[0] in WINDOWED:
            rows, kept = _pool(rows, db.market_clips(key, POOL_MAX))
        db.market_save(key, rows, None, kept)
        if key.startswith("youtube:"):
            _channel_medians(rows)
        if key in CHINA:  # their titles in Vietnamese, while the app still sees the list as being read
            _vietnamese([r["id"] for r in rows])
    finally:
        with _lock:
            _reading.discard(key)


def _views(r: dict) -> int:
    return r.get("views") or 0


def _pool(rows: list[dict], before: list[dict], now: float | None = None) -> tuple[list[dict], list[dict]]:
    """A read of a windowed list joined to the pool its last reads left: (this read's videos, the earlier ones it did
    not see again), each of the last POOL_DAYS days, most viewed first. A window's top POOL_PER_WINDOW always stay; the
    rest fill up to POOL_MAX."""
    now = now or time.time()
    oldest = now - POOL_DAYS * 86400
    seen = {r["id"] for r in rows}
    fresh = [r for r in rows if (r.get("pubdate") or now) >= oldest]
    old = [r for r in before if r["id"] not in seen and (r.get("pubdate") or 0) >= oldest]
    both = sorted([(r, True) for r in fresh] + [(r, False) for r in old], key=lambda x: _views(x[0]), reverse=True)
    keep: set[str] = set()
    for span in WINDOWS.values():
        inside = [r for r, _ in both if (r.get("pubdate") or now) >= now - span]
        keep.update(r["id"] for r in inside[:POOL_PER_WINDOW])
    for r, _ in both:
        if len(keep) >= POOL_MAX:
            break
        keep.add(r["id"])
    picked = [(r, new) for r, new in both if r["id"] in keep]
    return ([{**r, "rank": n} for n, (r, new) in enumerate(picked, 1) if new],
            [r for r, new in picked if not new])


def windowed(videos: list[dict], window: str, now: float | None = None) -> list[dict]:
    """The videos of a pool posted in `window`, most viewed first, ranked again from 1 (no move shown)."""
    now = now or time.time()
    since = now - WINDOWS[window]
    inside = sorted((v for v in videos if (v.get("pubdate") or 0) >= since), key=_views, reverse=True)
    return [{**v, "rank": n, "prev_rank": n} for n, v in enumerate(inside[:MORE_MAX], 1)]


def check_window(window: str) -> str:
    if window not in WINDOWS:
        raise ValueError(tr("Unknown time window: {window}", window=str(window)[:8]))
    return window


def _vietnamese(ids: list[str]) -> None:
    """Vietnamese titles for a Chinese list (translate.py); a failure only leaves the line out."""
    try:
        translate.vietnamese(ids)
    except Exception as e:  # noqa: BLE001 - the list is saved already, a translation must not break the read
        translate.log.warning("Vietnamese titles failed: %s", e)


CHANNELS_PER_READ = 60  # YouTube channels whose median a list read may fetch (about 2 API units each)


def _channel_medians(rows: list[dict]) -> None:
    """The typical views of the list's YouTube channels, for "beats its channel" (growth.py); once a day per channel.
    A failure only leaves the badge out."""
    stale = growth.stale_channels(rows, "youtube")[:CHANNELS_PER_READ]
    if not stale:
        return
    try:
        db.set_channel_bases(youtube_api.channel_medians(stale))
    except youtube_api.ApiError:
        pass


def start(key: str, unless_read_after: float | None = None) -> bool:
    """Read `key` in the background unless it is being read already, or (with `unless_read_after`) was read after that
    time: checked again under the lock, since a read that ended after the caller looked has saved its list first and
    only then left `_reading`. True when a read started."""
    with _lock:
        if key in _reading:
            return False
        if unless_read_after is not None:
            done = (db.market_meta([key]).get(key) or {}).get("checked_at")
            if done and done > unless_read_after:
                return False
        _reading.add(key)
    threading.Thread(target=refresh, args=(key,), daemon=True, name=f"motio-market-{key}").start()
    return True


def view(country: str, category: str = "0", force: bool = False, now: float | None = None,
         window: str = "24h") -> dict:
    """The country's lists with their videos. Lists never read, older than REST, or all of them with `force` are read
    again in the background; the app asks again while `reading` is true. Bilibili and TikTok show `window`."""
    window = check_window(window)
    now = now or time.time()
    ks = keys(country, category)
    meta = db.market_meta(ks)
    out = []
    for k in ks:
        m = meta.get(k) or {}
        if force:
            start(k)
        elif not m.get("checked_at") or now - m["checked_at"] > REST:
            start(k, unless_read_after=now - REST)
        with _lock:
            busy = k in _reading
        site = k.split(":")[0]
        videos = (windowed(db.market_clips(k, POOL_MAX), window, now) if site in WINDOWED
                  else db.market_clips(k, MORE_MAX))
        out.append({"key": k, "site": site, "checked_at": m.get("checked_at"), "error": m.get("error"),
                    "reading": busy, "windowed": site in WINDOWED, "videos": growth.annotate(videos, now)})
    return {"country": check_country(country), "category": category, "window": window, "lists": out,
            "reading": any(x["reading"] for x in out)}


def more(key: str) -> dict:
    """The next videos of one list, after those it holds, for the Market's endless scroll (owner, 2026-12-29: "tôi cần
    cứ kéo xuống (scroll down) thì load liên tục như douyin top pick", "cả ở phần thị trường nữa"). YouTube reads
    deeper into its chart (200 at most). Bilibili and TikTok show their whole pool for a window at once, Facebook one
    page of Reels: they have no more.
    {"added": n, "end": bool}; the source's own error is raised."""
    site, _, rest = key.partition(":")
    country, _, category = rest.partition(":")
    have = db.market_ids(key)
    if site != "youtube" or len(have) >= MORE_MAX:
        return {"added": 0, "end": True}
    with _lock:
        if key in _reading:  # a read of the whole list is on: it brings its own videos
            return {"added": 0, "end": False}
        _reading.add(key)
    try:
        take = min(len(have) + MORE_STEP, YOUTUBE_MAX)
        rows = youtube_api.most_popular(check_country(country), category or "0", take)
        end = take >= YOUTUBE_MAX or len(rows) < take
        fresh = [r for r in rows if r["id"] not in have][:MORE_MAX - len(have)]
        db.market_append(key, fresh)
        return {"added": len(fresh), "end": end or not fresh}
    finally:
        with _lock:
            _reading.discard(key)


def rising(country: str, category: str = "0", force: bool = False, now: float | None = None) -> dict:
    """The country's rising topics (topics.py, from its Market lists as last read) and what Google searches rise there
    (google_trends.py). Nothing is read from the platforms here: the lists are read by view()."""
    now = now or time.time()
    clips = [c for k in keys(country, category) for c in growth.annotate(db.market_clips(k, MORE_MAX), now)
             if k.split(":")[0] not in WINDOWED or (c.get("pubdate") or 0) >= now - WINDOWS["7d"]]
    country = check_country(country)
    google = (google_trends.searches(country, force, now) if country in google_trends.COUNTRIES
              else {"items": [], "checked_at": None, "error": None})
    return {"country": country, "topics": topics.rising(clips), "google": google}
