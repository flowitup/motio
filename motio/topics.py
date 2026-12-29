"""The Market's "Rising topics": the subjects whose videos grow fastest right now in one country, and which of them are
still a niche (owner, 2026-12-29: "tìm được niche giữa các trends đang hot dần dần"). No model call: a topic is a tag
the platforms themselves give (a #hashtag in the title or caption, YouTube's tags, the TikTok hashtag a list came from,
Douyin's hot topic, Bilibili's category).

For each tag, over the videos of the country's Market lists (growth.annotate first):
- `videos`, `channels`: how many there are (few = little competition so far);
- `vph_now`: views per hour gained now, all its videos together (their lifetime rate when there is no "now" yet);
- `speedup`: that total against the same videos' lifetime rate (above 1: the topic as a whole is picking up);
- `beats`: its videos that beat their channel by growth.OUTLIER_SHOWN or more, or their followers by growth.REACH_SHOWN;
- `niche`: at most NICHE_MAX videos, picking up or with a video that beats its channel.
Ranked by vph_now × speedup (a topic speeding up outranks a bigger one slowing down); niches are flagged, not reordered.
"""
import json
import re

from . import growth

HASHTAG = re.compile(r"#([^\s#.,!?;:()\[\]{}\"'<>]{2,40})")
NICHE_MAX = 5
MIN_VIDEOS = 2  # one video is not a topic
TAKE = 30
STOP = {"fyp", "foryou", "foryoupage", "pourtoi", "viral", "trending", "tiktok", "shorts", "short", "reels", "xyzbca",
        "fy", "fypシ", "parati", "capcut", "douyin", "抖音", "bilibili", "youtube", "video", "videos", "funny"}


def tags_of(clip: dict) -> list[str]:
    """A video's topics, lower case, without duplicates."""
    out: list[str] = []
    found = [m.group(1) for m in HASHTAG.finditer(clip.get("title") or "")]
    raw = clip.get("tags")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = None
    found += [str(t) for t in raw or [] if isinstance(t, str)]
    cat = clip.get("category")
    if isinstance(cat, str) and cat:
        found.append(cat.lstrip("#"))
    for t in found:
        t = " ".join(t.split()).lstrip("#").lower()[:40]
        if t and t not in STOP and t not in out and not t.isdigit():
            out.append(t)
    return out


def _beats(c: dict) -> bool:
    return (c.get("outlier") or 0) >= growth.OUTLIER_SHOWN or (c.get("reach") or 0) >= growth.REACH_SHOWN


def rising(clips: list[dict], take: int = TAKE) -> list[dict]:
    """Topics of these (annotated) videos, fastest-growing first."""
    groups: dict[str, list[dict]] = {}
    for c in {c["id"]: c for c in clips}.values():
        for t in tags_of(c):
            groups.setdefault(t, []).append(c)
    out = []
    for tag, cs in groups.items():
        if len(cs) < MIN_VIDEOS:
            continue
        life = sum(c.get("vph") or 0 for c in cs)
        now = sum(c["vph_now"] if c.get("vph_now") is not None else (c.get("vph") or 0) for c in cs)
        measured = [c for c in cs if c.get("speedup") is not None]
        speedup = (round(sum(c["vph_now"] for c in measured) / sum(c["vph"] for c in measured), 2)
                   if measured and sum(c["vph"] for c in measured) else None)
        beats = sum(1 for c in cs if _beats(c))
        sites = sorted({c["site"] for c in cs})
        top = sorted(cs, key=lambda c: -(c.get("vph_now") or c.get("vph") or 0))[:4]
        channels = len({c.get("channel_id") or c.get("uploader") for c in cs})
        out.append({"tag": tag, "videos": len(cs), "channels": channels,
                    "vph_now": round(now), "vph": round(life), "speedup": speedup, "beats": beats, "sites": sites,
                    "niche": len(cs) <= NICHE_MAX and ((speedup or 0) >= growth.SPEEDUP_SHOWN or beats > 0),
                    "ids": [c["id"] for c in top], "clip_ids": [c["id"] for c in cs],
                    "thumbnails": [c.get("thumbnail") for c in top if c.get("thumbnail")][:3]})
    out.sort(key=lambda t: -(t["vph_now"] * (t["speedup"] or 1)))
    return out[:take]
