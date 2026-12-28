"""TikTok hashtags: the videos TikTok's tag page shows, as a visitor with no account.

yt-dlp reads a TikTok account's list with no login (watch.py follows those), but its hashtag and search extractors
come back empty without a session. TikTok's own tag page (`tiktok.com/tag/<name>`) opened in a headless Chrome does
carry its first videos as `/@<user>/video/<id>` links in the page (checked 2026-12-28 from a cloud machine with no
account: "#nauan" gave 30). `chrome.py` opens the page, nothing is clicked, no login or captcha is solved; when the
owner set their own cookies (Settings → Browser cookies) they are set for tiktok.com only. Each video is then read
by yt-dlp on its own page (title, author, views, likes, comments, length, date), which needs no account either.
"""
import re
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

from yt_dlp import YoutubeDL

from . import chrome, search
from .i18n import tr

TAG_PAGE = "https://www.tiktok.com/tag/"
MAX_IDS = 30  # what the tag page shows before it is scrolled (a followed hashtag reads only these)
MAX_SCROLL_IDS = 1000  # a scan scrolls the page for more, up to this many
_TAG = re.compile(r"^[^\s#/?&]{1,100}$")

# Runs in the page: [user, id] of each video the tag page links to, in page order, without duplicates. Past the first
# screen the page is scrolled (as a visitor would) until WANT videos show or nothing new comes three times in a row.
SCRIPT = r"""
(async () => {
  const want = WANT;
  const seen = new Map();
  const grab = () => {
    for (const m of document.documentElement.outerHTML.matchAll(/\/@([\w.-]{2,30})\/video\/(\d{15,25})/g))
      if (!seen.has(m[2])) seen.set(m[2], m[1]);
  };
  grab();
  for (let i = 0, still = 0; i < SCROLLS && seen.size < want && still < 3; i++) {
    const before = seen.size;
    window.scrollTo(0, document.body.scrollHeight);
    await new Promise((r) => setTimeout(r, 1500));
    grab();
    still = seen.size === before ? still + 1 : 0;
  }
  return {items: [...seen].map(([id, user]) => [user, id]).slice(0, want), title: document.title};
})()
"""


class FeedError(RuntimeError):
    pass


def clean_tag(text: str) -> str:
    """"#nauan" → "nauan". ValueError when it is not one word (a tag has no spaces)."""
    tag = (text or "").strip().lstrip("#＃").strip()
    if not _TAG.match(tag):
        raise ValueError(tr("A TikTok hashtag is one word, like #nauan"))
    return tag


def tag_items(tag: str, want: int = MAX_IDS) -> list[tuple[str, str]]:
    """(user, video id) of the videos TikTok's tag page shows for `tag`, scrolled until `want` show (or no more)."""
    want = max(1, min(int(want), MAX_SCROLL_IDS))
    script = SCRIPT.replace("WANT", str(want)).replace("SCROLLS", str(want // 8 + 3))
    cookies = search.site_cookies("tiktok.com")
    try:
        answer = chrome.evaluate(TAG_PAGE + quote(tag, safe=""), script, timeout=90 + want // 4,
                                 cookies=cookies or None, cookie_domain="tiktok.com")
    except chrome.Missing as e:
        raise FeedError(tr("TikTok hashtags need Google Chrome, Chromium or Edge installed")) from e
    except chrome.ChromeError as e:
        raise FeedError(tr("TikTok hashtag failed: {error}", error=str(e)[:200])) from e
    items = [(u, i) for u, i in ((x[0], x[1]) for x in (answer or {}).get("items") or []
                                 if isinstance(x, list) and len(x) == 2)
             if re.fullmatch(r"[\w.-]{2,30}", str(u)) and re.fullmatch(r"\d{15,25}", str(i))]
    if not items:
        raise FeedError(tr("TikTok showed no video for this hashtag (it may have changed its page)"))
    return items


def video(user: str, vid: str, watch_id: int | None = None) -> dict | None:
    """One TikTok video read from its own page; None when it cannot be read (removed, private…)."""
    url = f"https://www.tiktok.com/@{user}/video/{vid}"
    try:
        with YoutubeDL({**search._base(), "skip_download": True, "quiet": True, "no_warnings": True}) as y:
            info = y.extract_info(url, download=False, process=False) or {}
    except Exception:
        return None
    thumbs = [t for t in info.get("thumbnails") or [] if isinstance(t, dict) and t.get("url")]
    cover = next((t["url"] for t in thumbs if t.get("id") in ("cover", "originCover")), None)
    return {"id": f"tiktok:{vid}", "watch_id": watch_id, "site": "tiktok", "url": url,
            "title": " ".join((info.get("title") or info.get("description") or "").split())[:300],
            "uploader": info.get("channel") or info.get("uploader") or (f"@{user}" if user else None),
            "duration": info.get("duration") or None, "views": info.get("view_count"), "likes": info.get("like_count"),
            "comments": info.get("comment_count"), "thumbnail": info.get("thumbnail") or cover,
            "pubdate": info.get("timestamp")}


def tag_videos(tag: str, limit: int = 15, watch_id: int | None = None, offset: int = 0) -> list[dict]:
    """The videos TikTok shows for a hashtag, each read from its own page (4 at a time). `offset` skips the first
    ones (a scan's next batch): the page is scrolled for them, but only the batch is read."""
    items = tag_items(clean_tag(tag), offset + limit)[offset:offset + limit]
    if not items:
        return []
    with ThreadPoolExecutor(max_workers=4) as ex:
        rows = list(ex.map(lambda x: video(x[0], x[1], watch_id), items))
    return [r for r in rows if r]


# ---------- trending in one country: TikTok Creative Center ----------
# Creative Center's "Trending videos" page shows a visitor with no account the videos trending in a country over the
# last 7 days. Its data API wants request signatures, so Motio does not call it: the page is opened in a headless
# Chrome (chrome.py) like the tag page, and the TikTok video ids it shows (its links, embeds and its own page data) are
# read in page order. Each video is then read by yt-dlp on its own page. From a cloud machine the page answers 403
# (2026-12-28); from a home connection it is the page a visitor sees.
TRENDING_PAGE = "https://ads.tiktok.com/business/creativecenter/inspiration/popular/pc/en?countryCode={country}&period=7"
TRENDING_SCRIPT = r"""
(async () => {
  const seen = [];
  const grab = () => {
    const html = document.documentElement.outerHTML;
    for (const re of [/tiktok\.com\/@[\w.-]*\/video\/(\d{15,25})/g, /embed\/v2\/(\d{15,25})/g,
                      /"(?:item_id|itemId|video_id|vid)"\s*:\s*"?(\d{15,25})/g])
      for (const m of html.matchAll(re)) if (!seen.includes(m[1])) seen.push(m[1]);
  };
  grab();
  for (let i = 0; i < 4 && seen.length < WANT; i++) {
    window.scrollTo(0, document.body.scrollHeight);
    await new Promise((r) => setTimeout(r, 1500));
    grab();
  }
  return {ids: seen.slice(0, WANT), title: document.title, status: document.body ? document.body.innerText.length : 0};
})()
"""
TRENDING_MAX = 50


def trending_ids(country: str, want: int = TRENDING_MAX) -> list[str]:
    """The ids of the videos Creative Center shows as trending in `country` (ISO code), in its order."""
    script = TRENDING_SCRIPT.replace("WANT", str(max(1, min(want, TRENDING_MAX))))
    try:
        answer = chrome.evaluate(TRENDING_PAGE.format(country=country.upper()), script, timeout=90)
    except chrome.Missing as e:
        raise FeedError(tr("TikTok trending needs Google Chrome, Chromium or Edge installed")) from e
    except chrome.ChromeError as e:
        raise FeedError(tr("TikTok Creative Center failed: {error}", error=str(e)[:200])) from e
    ids = [i for i in (answer or {}).get("ids") or [] if isinstance(i, str) and i.isdigit()]
    if not ids:
        raise FeedError(tr("TikTok Creative Center showed no video for {country} (it may block this connection or "
                           "have changed its page)", country=country.upper()))
    return ids


def trending_videos(country: str, take: int = 30) -> list[dict]:
    """The videos trending on TikTok in `country`, ranked, each read from its own page (4 at a time)."""
    ids = trending_ids(country, take)[:take]
    with ThreadPoolExecutor(max_workers=4) as ex:
        rows = list(ex.map(lambda v: video("", v), ids))
    out = []
    for rank, r in enumerate(rows, 1):
        if r:
            out.append({**r, "rank": rank})
    return out
