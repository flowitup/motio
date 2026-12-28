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
from itertools import zip_longest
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


# ---------- trending in one country: TikTok Creative Center's hashtags ----------
# Creative Center (now "TikTok One Creative Suite") no longer shows a visitor the videos trending in a country: its
# video tab falls back to the United States and asks for a login (checked 2026-12-28 from a home connection in France).
# Its hashtag tab still shows a visitor the top 3 hashtags of the country over 7 days, by name in its page data
# (`"hashtagName":"…"`). So the Market reads those hashtags (the page in a headless Chrome, its signed API is not
# called), then the videos TikTok's tag page shows for each (`tag_items`), each read by yt-dlp on its own page.
# The tag page itself is not per country; the hashtags are. From a cloud machine Creative Center answers 403.
TRENDING_PAGE = "https://ads.tiktok.com/creative/creativeCenter/trends/hashtag?countryCode={country}&region={country}&period=7"
TRENDING_SCRIPT = r"""
(async () => {
  const names = () => {
    const out = [];
    for (const m of document.documentElement.outerHTML.matchAll(/"hashtagName"\s*:\s*"([^"\\]{1,100})"/g))
      if (!out.includes(m[1])) out.push(m[1]);
    return out;
  };
  for (let i = 0; i < 20 && !names().length; i++) await new Promise((r) => setTimeout(r, 500));
  return {tags: names(), href: location.href};
})()
"""
TRENDING_PER_TAG = 10


def trending_tags(country: str) -> list[str]:
    """The hashtags Creative Center shows a visitor as trending in `country` (ISO code) over 7 days, in its order."""
    country = country.upper()
    try:
        answer = chrome.evaluate(TRENDING_PAGE.format(country=country), TRENDING_SCRIPT, timeout=90)
    except chrome.Missing as e:
        raise FeedError(tr("TikTok trending needs Google Chrome, Chromium or Edge installed")) from e
    except chrome.ChromeError as e:
        raise FeedError(tr("TikTok Creative Center failed: {error}", error=str(e)[:200])) from e
    answer = answer if isinstance(answer, dict) else {}
    if f"region={country}" not in str(answer.get("href") or ""):  # it fell back to another country's list
        raise FeedError(tr("TikTok Creative Center showed no hashtag for {country} (it may block this connection or "
                           "have changed its page)", country=country))
    tags = []
    for name in answer.get("tags") or []:
        try:
            tag = clean_tag(str(name))
        except ValueError:
            continue
        if tag not in tags:
            tags.append(tag)
    if not tags:
        raise FeedError(tr("TikTok Creative Center showed no hashtag for {country} (it may block this connection or "
                           "have changed its page)", country=country))
    return tags


def trending_videos(country: str, take: int = 30) -> list[dict]:
    """The videos of the hashtags trending on TikTok in `country`, the hashtags taking turns (each in its tag page's
    order), each with `category` = "#tag". A hashtag whose page shows nothing is skipped."""
    tags = trending_tags(country)
    per = max(TRENDING_PER_TAG, -(-take // len(tags)))
    lists: list[list[tuple[str, str, str]]] = []
    for tag in tags:
        try:
            lists.append([(u, i, tag) for u, i in tag_items(tag, per)])
        except FeedError:
            continue
    # one of each hashtag in turn, so the first rows show every hashtag; a video under two hashtags shows once
    picked: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    for row in (x for group in zip_longest(*lists) for x in group if x):
        if row[1] not in seen:
            seen.add(row[1])
            picked.append(row)
    picked = picked[:take]
    if not picked:
        raise FeedError(tr("TikTok showed no video for this hashtag (it may have changed its page)"))
    with ThreadPoolExecutor(max_workers=4) as ex:
        rows = list(ex.map(lambda x: video(x[0], x[1]), picked))
    out = []
    for (_, _, tag), r in zip(picked, rows, strict=True):
        if r:
            out.append({**r, "category": f"#{tag}", "rank": len(out) + 1})
    return out
