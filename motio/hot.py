"""How hot a video is, 0-100, from its own numbers: no model call (owner, 2026-12-28: Content judges the ideas).

- Speed: views per hour since it was posted, on a log scale, so 10 views/h ≈ 21, 1 000 ≈ 60, 100 000 ≈ 100.
- Reaction: (likes + 2 × comments) / views, when the source gives them, adds up to 20 points (at 10 % and above).
- No view count (Weibo, some lists): from likes and comments alone, as if a like were worth 30 views.
- No upload time: counted as a week old, so an old video seen for the first time today is not taken for a hit.

The weights are a first guess, written down here so the Feed's order can be explained; change them here only.
"""
import math

HOUR = 3600.0
UNKNOWN_AGE = 7 * 24 * HOUR
MIN_AGE = HOUR  # a video posted two minutes ago does not get views × 30 per hour
LIKE_AS_VIEWS = 30


def _num(v) -> float:
    try:
        return max(0.0, float(v or 0))
    except (TypeError, ValueError):
        return 0.0


def score(c: dict, now: float) -> int | None:
    """The video's hotness, or None when it has no numbers at all."""
    views, likes, comments = _num(c.get("views")), _num(c.get("likes")), _num(c.get("comments"))
    if not views and not likes and not comments:
        return None
    pub = c.get("pubdate")
    age = max(MIN_AGE, now - float(pub)) if pub else UNKNOWN_AGE
    reach = views or (likes + 2 * comments) * LIKE_AS_VIEWS
    speed = 20 * math.log10(1 + reach / (age / HOUR))
    reaction = 200 * min((likes + 2 * comments) / views, 0.1) if views else 0.0
    return int(round(min(100.0, speed + reaction)))
