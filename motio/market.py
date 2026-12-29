"""The Feed's "Market": what is trending now in one country, platform by platform (owner, 2026-12-28: "phải chia theo
quốc gia nữa nhá").

A list is a key `<site>:<country>[:<category>]`:
- `youtube:FR:0`: YouTube's most popular videos in France (YouTube Data API, the owner's key: youtube_api.py), for one
  YouTube category ("0" = all);
- `tiktok:FR`: the videos of the hashtags TikTok Creative Center shows as trending in France over 7 days (3 for a
  visitor), read in a headless Chrome (tiktok.py), only those of the last 10 days in French, by views per hour;
- `facebook:reels`: the Reels Facebook's Reels tab suggests to the owner's account (their cookies.txt): Facebook's pick
  for that account, not a country's chart, shown with every country but China;
- `douyin:featured` and `bilibili:popular`: Douyin's 精选 tab ("Topick", owner 2026-12-28: "phần douyin tôi muốn
  fetching phần top pick") and Bilibili's popular list: China's market, shown with every country as ideas to remake.
  Their titles get a Vietnamese line (translate.py, Claude Haiku with the dub's key) when the key is set.

Each read keeps the list (ranked) and the rank every video had at the read before, so the app shows what climbs. A list
is read again when it is older than `REST` and someone looks at it, one background read per list at a time.
"""
import threading
import time

from . import db, douyin_feed, facebook, google_trends, growth, tiktok, topics, translate, trending, youtube_api
from .i18n import tr

COUNTRIES = ("FR", "DE", "VN", "US", "CN")  # owner's plan 2026-12-28; more can be added here
LANGUAGE = {"FR": "fr", "DE": "de", "VN": "vi", "US": "en", "CN": "zh"}  # a scan in that country keeps this language
REST = 3 * 3600
TAKE = 50
MORE_STEP = 50  # the endless scroll reads this many more videos of a list each time
MORE_MAX = 300  # a list never holds more
YOUTUBE_MAX = 200  # YouTube's most popular chart has at most 200 videos
BILIBILI_PAGES = 10  # Bilibili's popular list: 50 a page
FACEBOOK = "facebook:reels"
CHINA = ["douyin:featured", "bilibili:popular"]  # the same lists whatever the country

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
        return tiktok.trending_videos(country, 30, LANGUAGE.get(country))
    if key == FACEBOOK:
        return facebook.reels_videos(20)
    if key == "bilibili:popular":
        return trending.fetch(f"{trending.PREFIX}{trending.POPULAR}", TAKE)
    if key == "douyin:featured":
        return [{**c, "rank": c.get("rank") or i}
                for i, c in enumerate(douyin_feed.fetch(douyin_feed.FEATURED, TAKE), 1)]
    raise ValueError(key)


ERRORS = (youtube_api.ApiError, tiktok.FeedError, facebook.FeedError, trending.TrendingError, douyin_feed.FeedError,
          ValueError)


def refresh(key: str) -> None:
    """Read one list and store it; an error is stored on the list (the last good list stays)."""
    try:
        rows = read(key)
    except ERRORS as e:
        db.market_save(key, None, str(e)[:300])
    except Exception as e:  # a source that changed its page must not kill the background thread
        db.market_save(key, None, f"{type(e).__name__}: {e}"[:300])
    else:
        db.market_save(key, rows, None)
        if key.startswith("youtube:"):
            _channel_medians(rows)
        if key in CHINA:  # their titles in Vietnamese, while the app still sees the list as being read
            _vietnamese([r["id"] for r in rows])
    finally:
        with _lock:
            _reading.discard(key)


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


def view(country: str, category: str = "0", force: bool = False, now: float | None = None) -> dict:
    """The country's lists with their videos. Lists never read, older than REST, or all of them with `force` are read
    again in the background; the app asks again while `reading` is true."""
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
        out.append({"key": k, "site": k.split(":")[0], "checked_at": m.get("checked_at"), "error": m.get("error"),
                    "reading": busy, "videos": growth.annotate(db.market_clips(k, MORE_MAX), now)})
    return {"country": check_country(country), "category": category, "lists": out,
            "reading": any(x["reading"] for x in out)}


def more(key: str) -> dict:
    """The next videos of one list, after those it holds, for the Market's endless scroll (owner, 2026-12-29: "tôi cần
    cứ kéo xuống (scroll down) thì load liên tục như douyin top pick", "cả ở phần thị trường nữa"). YouTube reads
    deeper into its chart (200 at most), Bilibili its next popular page, Douyin's 精选 another round of its feed with
    the owner's douyin.com cookies (a visitor gets the same ~25 picks each time, so it ends at once with a `note`).
    TikTok (3 hashtags for a visitor) and Facebook (one page of Reels) have no more.
    {"added": n, "end": bool[, "note": why it ends]}; the source's own error is raised."""
    site, _, rest = key.partition(":")
    country, _, category = rest.partition(":")
    have = db.market_ids(key)
    if site not in ("youtube", "bilibili", "douyin") or len(have) >= MORE_MAX:
        return {"added": 0, "end": True}
    with _lock:
        if key in _reading:  # a read of the whole list is on: it brings its own videos
            return {"added": 0, "end": False}
        _reading.add(key)
    try:
        end = False
        if site == "youtube":
            take = min(len(have) + MORE_STEP, YOUTUBE_MAX)
            rows = youtube_api.most_popular(check_country(country), category or "0", take)
            end = take >= YOUTUBE_MAX or len(rows) < take
        elif key == "bilibili:popular":
            rows = []
            for page in range(2, BILIBILI_PAGES + 1):  # the first page unread yet (most of a page may be left out)
                rows = trending.fetch(f"{trending.PREFIX}{trending.POPULAR}", TAKE, page)
                if not rows or any(r["id"] not in have for r in rows):
                    break
            end = not rows or page == BILIBILI_PAGES
        elif key == "douyin:featured":
            if not douyin_feed.signed_in():  # a visitor's feed repeats its ~25 picks: say so at once, no 25 s read
                return {"added": 0, "end": True, "note": tr(
                    "Douyin shows a visitor without an account about 25 picks, the same on every read. Set your own "
                    "douyin.com cookies in Settings → Advanced to read more")}
            rows = douyin_feed.fetch(douyin_feed.FEATURED, MORE_STEP)
        else:
            return {"added": 0, "end": True}
        fresh = [r for r in rows if r["id"] not in have][:MORE_MAX - len(have)]
        db.market_append(key, fresh)
        if key in CHINA:
            _vietnamese([r["id"] for r in fresh])
        return {"added": len(fresh), "end": end or not fresh and site != "douyin"}
    finally:
        with _lock:
            _reading.discard(key)


def rising(country: str, category: str = "0", force: bool = False, now: float | None = None) -> dict:
    """The country's rising topics (topics.py, from its Market lists as last read) and what Google searches rise there
    (google_trends.py). Nothing is read from the platforms here: the lists are read by view()."""
    now = now or time.time()
    clips = [c for k in keys(country, category) for c in growth.annotate(db.market_clips(k, MORE_MAX), now)]
    country = check_country(country)
    google = (google_trends.searches(country, force, now) if country in google_trends.COUNTRIES
              else {"items": [], "checked_at": None, "error": None})
    return {"country": country, "topics": topics.rising(clips), "google": google}
