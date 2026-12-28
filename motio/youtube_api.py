"""YouTube Data API v3: what is trending in one country, and a keyword search limited to a country.

YouTube removed its Trending page on 2025-07-21 (yt-dlp's `feed/trending` now lands on the home page), so the
country's most popular videos come from the official API: `videos.list?chart=mostPopular&regionCode=FR`, optionally
for one video category. It needs the owner's own free API key (Settings → `YOUTUBE_API_KEY`, a secret). Quota: a
videos.list call costs 1 unit and a search.list call 100, out of 10 000 a day for a new Google Cloud project.

The key goes in the query string to googleapis.com only and is never logged: an error message carries Google's own
reason, never the URL.
"""
import re
from datetime import UTC, datetime

import httpx

from . import settings
from .i18n import tr

API = "https://www.googleapis.com/youtube/v3"
TIMEOUT = 20.0
PAGE = 50  # the API's largest page
# The categories mostPopular can be asked for (YouTube's own ids). The app shows its own translated names.
CATEGORIES = {"0": "All", "1": "Film & animation", "2": "Cars", "10": "Music", "15": "Pets & animals", "17": "Sports",
              "20": "Gaming", "22": "People & blogs", "23": "Comedy", "24": "Entertainment", "25": "News",
              "26": "Howto & style", "27": "Education", "28": "Science & tech"}
NO_KEY = "YouTube trending needs a YouTube API key: add one in Settings → YouTube API key"
_DURATION = re.compile(r"^P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$")
_transport: httpx.BaseTransport | None = None  # tests swap in an httpx.MockTransport


class ApiError(RuntimeError):
    pass


def key() -> str:
    return (settings.get("YOUTUBE_API_KEY") or "").strip()


def seconds(iso: str | None) -> float | None:
    """"PT1H2M3S" → 3723.0; None when it is not an ISO 8601 duration."""
    m = _DURATION.match(iso or "")
    if not m or not any(m.groups()):
        return None
    d, h, mi, s = (int(x or 0) for x in m.groups())
    return float(((d * 24 + h) * 60 + mi) * 60 + s)


def _timestamp(text: str | None) -> float | None:
    try:
        return datetime.fromisoformat((text or "").replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _int(v) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def clip(item: dict, rank: int | None = None) -> dict | None:
    """A videos.list item → a Motio clip row."""
    vid = item.get("id")
    if not isinstance(vid, str) or not vid:
        return None
    sn, st, cd = item.get("snippet") or {}, item.get("statistics") or {}, item.get("contentDetails") or {}
    thumbs = sn.get("thumbnails") or {}
    thumb = next((thumbs[k]["url"] for k in ("maxres", "standard", "high", "medium", "default")
                  if isinstance(thumbs.get(k), dict) and thumbs[k].get("url")), None)
    return {"id": f"youtube:{vid}", "site": "youtube", "url": f"https://www.youtube.com/watch?v={vid}",
            "title": " ".join((sn.get("title") or "").split())[:300], "uploader": sn.get("channelTitle"),
            "duration": seconds(cd.get("duration")), "views": _int(st.get("viewCount")),
            "likes": _int(st.get("likeCount")), "comments": _int(st.get("commentCount")), "thumbnail": thumb,
            "pubdate": _timestamp(sn.get("publishedAt")), "category": CATEGORIES.get(str(sn.get("categoryId"))),
            "rank": rank}


def _get(path: str, params: dict) -> dict:
    k = key()
    if not k:
        raise ApiError(tr(NO_KEY))
    try:
        with httpx.Client(timeout=TIMEOUT, transport=_transport) as c:
            r = c.get(f"{API}/{path}", params={**params, "key": k})
    except httpx.HTTPError as e:
        raise ApiError(tr("Could not reach the YouTube API: {error}", error=type(e).__name__)) from None
    try:
        body = r.json()
    except ValueError:
        body = {}
    if r.status_code != 200:
        err = (body.get("error") or {}) if isinstance(body, dict) else {}
        reason = next((e.get("reason") for e in err.get("errors") or [] if isinstance(e, dict)), None)
        said = str(reason or err.get("message") or r.status_code)[:200]
        raise ApiError(tr("The YouTube API said: {reason}", reason=said))
    return body if isinstance(body, dict) else {}


def most_popular(country: str, category: str = "0", take: int = 100) -> list[dict]:
    """The country's most popular videos now, in YouTube's order (rank 1 first), up to `take` (at most 200)."""
    params = {"part": "snippet,statistics,contentDetails", "chart": "mostPopular", "regionCode": country.upper(),
              "maxResults": PAGE}
    if category and category != "0":
        params["videoCategoryId"] = category
    rows: list[dict] = []
    token = None
    while len(rows) < min(take, 200):
        body = _get("videos", {**params, **({"pageToken": token} if token else {})})
        for item in body.get("items") or []:
            if (c := clip(item, len(rows) + 1)) is not None:
                rows.append(c)
        token = body.get("nextPageToken")
        if not token:
            break
    return rows[:take]


def search(word: str, country: str, take: int = 50, *, after: float | None = None, language: str = "") -> list[dict]:
    """The most viewed videos for `word` in `country` (posted after `after` when given). One search call (100 units)
    then one videos.list call (1 unit) for their numbers."""
    params = {"part": "snippet", "q": word, "type": "video", "order": "viewCount", "regionCode": country.upper(),
              "maxResults": max(1, min(take, PAGE))}
    if after:
        params["publishedAfter"] = datetime.fromtimestamp(after, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    if language:
        params["relevanceLanguage"] = language
    ids = [i["id"]["videoId"] for i in _get("search", params).get("items") or []
           if isinstance(i.get("id"), dict) and i["id"].get("videoId")]
    if not ids:
        return []
    body = _get("videos", {"part": "snippet,statistics,contentDetails", "id": ",".join(ids)})
    by_id = {c["id"]: c for c in (clip(item) for item in body.get("items") or []) if c}
    return [by_id[f"youtube:{i}"] for i in ids if f"youtube:{i}" in by_id]
