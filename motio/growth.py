"""How a video grows, from its own numbers: no model call (owner, 2026-12-29: "cái quan trọng nhiều khi không phải lấy
video nhiều view nhất, mà tìm được niche giữa các trends đang hot dần dần").

- `vph`: views per hour since it was posted (its whole life).
- `vph_now`: views per hour between the last two reads at least `MIN_GAP` apart (db.clip_views keeps the counts each
  read of a Market list saw). Lists are read every 3 h, so "now" means the last few hours.
- `speedup`: vph_now / vph. Above 1 the video grows faster now than on average since it was posted: it is picking up.
  A video posted a few hours ago has a high vph anyway, so speedup needs it to be at least `MIN_AGE` old.
- `outlier`: views / the channel's typical views (median of its recent videos), as vidIQ's "outlier score". A small
  channel at ×5 means the subject has viewers waiting. The median comes from the channel's own recent uploads (YouTube,
  through the owner's API key: youtube_api.channel_medians, once a day per channel) or from the videos Motio has seen
  of that channel (Following, Scan, lists) when there are at least `MIN_SEEN`.
- `reach`: views / followers, for TikTok and Douyin, where the page gives the followers but not the channel's other
  videos: the same idea, rougher.

The thresholds are a first guess, written here so the Market's badges can be explained; change them here only.
"""
import statistics
import time

from . import db

HOUR = 3600.0
MIN_GAP = 30 * 60  # two counts closer than this say little
MIN_AGE = 6 * HOUR  # younger videos all look fast
MIN_SEEN = 5  # videos of a channel Motio must have seen to trust their median
BASE_TTL = 24 * HOUR  # a channel's median is read again after this
SPEEDUP_SHOWN = 1.5  # the Market shows "picking up" from here
OUTLIER_SHOWN = 3.0  # and "beats its channel" from here
REACH_SHOWN = 10.0  # views ÷ followers: on TikTok most trending videos pass 3×, so the bar is higher


def _rate(snaps: list[tuple[float, int]]) -> float | None:
    """Views per hour between the newest count and the newest one at least MIN_GAP older."""
    if len(snaps) < 2:
        return None
    at, views = snaps[-1]
    for t0, v0 in reversed(snaps[:-1]):
        if at - t0 >= MIN_GAP:
            return max(0.0, (views - v0) / ((at - t0) / HOUR))
    return None


def median_of(views: list[int]) -> float | None:
    vs = [v for v in views if isinstance(v, int) and v >= 0]
    return float(statistics.median(vs)) if vs else None


def annotate(rows: list[dict], now: float | None = None) -> list[dict]:
    """Adds vph, vph_now, speedup, outlier (with outlier_n, the videos its median came from) and reach to each row."""
    now = now or time.time()
    history = db.views_history([r["id"] for r in rows])
    channels = [r.get("channel_id") for r in rows if r.get("channel_id")]
    bases = db.channel_bases(channels)
    seen = db.channel_views_seen([ch for ch in channels if ch not in bases])
    for r in rows:
        views, pub = r.get("views"), r.get("pubdate")
        age = now - float(pub) if pub else None
        r["vph"] = round(views / (age / HOUR), 1) if views and age and age > 0 else None
        snaps = history.get(r["id"]) or []
        rate = _rate(snaps)
        r["vph_now"] = round(rate, 1) if rate is not None else None
        r["speedup"] = (round(rate / r["vph"], 2) if rate is not None and r["vph"] and age and age >= MIN_AGE
                        else None)
        ch = r.get("channel_id")
        base, n = None, 0
        if ch in bases:
            base, n = bases[ch]["median"], bases[ch]["n"]
        elif ch and len(seen.get(ch) or []) >= MIN_SEEN:
            base, n = median_of(seen[ch]), len(seen[ch])
        r["outlier"] = round(views / base, 1) if views and base else None
        r["outlier_n"] = n if r["outlier"] is not None else None
        fans = r.get("followers")
        r["reach"] = round(views / fans, 1) if views and fans else None
    return rows


def stale_channels(rows: list[dict], site: str, now: float | None = None) -> list[str]:
    """The channels of `site` in these rows whose median is missing or older than BASE_TTL."""
    now = now or time.time()
    chs = {r["channel_id"] for r in rows if (r.get("channel_id") or "").startswith(f"{site}:")}
    bases = db.channel_bases(list(chs))
    return sorted(ch for ch in chs if ch not in bases or now - (bases[ch]["checked_at"] or 0) > BASE_TTL)
