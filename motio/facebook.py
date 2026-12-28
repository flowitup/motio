"""Facebook: keyword search for videos and Reels, as a visitor with no account.

Facebook's video search page (`facebook.com/watch/search/?q=`) shows a login wall to a signed-out visitor, but the page
it sends already carries the first results in its own data: the ids of the videos and Reels it found (checked
2026-12-28 from a cloud machine with no account: "nấu ăn" gave about ten ids). `chrome.py` opens that page in a headless
Chrome with the installed Chrome's own user agent, and the page's own HTML is read for `"video_id":"<digits>"`: nothing
is clicked, no login, no captcha solved. Each video is then read by yt-dlp on its public `watch/?v=` page (title,
author, views, reactions, length, date), which needs no account either. A Reel's `/reel/<id>` page and a Page's videos
ask for a login, so a Page is followed with the owner's own Facebook cookies (owner, 2026-12-28: "làm cho tôi đi"),
from the cookies.txt or browser set in Settings → Browser cookies: they are set for facebook.com only, in the
throwaway Chrome profile, and the Page's `/videos` (then `/reels`) page is read the same way.

Facebook changes its pages often; when the search gives no id at all the check reports it as an error, so the owner
sees it on the source.
"""
import re
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

from yt_dlp import YoutubeDL

from . import chrome, search
from .i18n import tr

SEARCH_PAGE = "https://www.facebook.com/watch/search/?q="
WATCH = "https://www.facebook.com/watch/?v="
MAX_IDS = 30
SEARCH_REST = 3 * 3600  # owner 2026-12-28: a Facebook keyword is read at most every 3 h by the scheduled round
_ID = re.compile(r"^\d{6,20}$")
# yt-dlp's title of a watch page: "2.8M views · 31K reactions | <text> | <author>", or "17K reactions · 1.1K shares | …"
_HEAD = re.compile(r"^\s*(?:[\d.,]+\s*[KMB]?\s+[^\W\d_]+\s*·?\s*)+\|\s*", re.I)
_REACTIONS = re.compile(r"([\d.,]+\s*[KMB]?)\s+reactions?\b", re.I)

# Runs in the page: the ids of the videos the page itself carries, in page order, without duplicates.
SCRIPT = r"""
(() => {
  const html = document.documentElement.outerHTML;
  const ids = [];
  for (const m of html.matchAll(/"video_id":"(\d{6,20})"/g)) if (!ids.includes(m[1])) ids.push(m[1]);
  return {ids: ids.slice(0, MAX_IDS), title: document.title};
})()
""".replace("MAX_IDS", str(MAX_IDS))


NEEDS_COOKIES = ("A Facebook Page needs your own Facebook login: set a cookies.txt (or a browser) in Settings → "
                 "Browser cookies")


class FeedError(RuntimeError):
    pass


def _count(text: str | None) -> int | None:
    """"31K" → 31000, "2.8M" → 2800000."""
    m = re.fullmatch(r"([\d.,]+)\s*([KMB]?)", (text or "").strip(), re.I)
    if not m:
        return None
    try:
        n = float(m[1].replace(",", ""))
    except ValueError:
        return None
    return int(n * {"": 1, "K": 1e3, "M": 1e6, "B": 1e9}[m[2].upper()])


def clean_title(title: str, author: str | None) -> tuple[str, int | None]:
    """Facebook's page title without its "views · reactions |" head and "| author" tail; the reactions as a number."""
    title = (title or "").strip()
    likes = None
    if m := _HEAD.match(title):
        if r := _REACTIONS.search(m[0]):
            likes = _count(r[1])
        title = title[m.end():]
    if author and title.endswith(f"| {author}"):
        title = title[: -len(author) - 2].rstrip(" |")
    return " ".join(title.split())[:300], likes


def video_ids(word: str) -> list[str]:
    """The ids of the videos Facebook's search page shows a visitor for `word`."""
    ids = _ids(SEARCH_PAGE + quote(word, safe=""))
    if not ids:
        raise FeedError(tr("Facebook showed no video for this search (it may have changed its page)"))
    return ids


def _ids(url: str, cookies: dict[str, str] | None = None) -> list[str]:
    try:
        answer = chrome.evaluate(url, SCRIPT, timeout=90, cookies=cookies, cookie_domain="facebook.com")
    except chrome.Missing as e:
        raise FeedError(tr("Facebook search needs Google Chrome, Chromium or Edge installed")) from e
    except chrome.ChromeError as e:
        raise FeedError(tr("Facebook search failed: {error}", error=str(e)[:200])) from e
    return [i for i in (answer or {}).get("ids") or [] if isinstance(i, str) and _ID.match(i)]


def page_ids(page: str) -> list[str]:
    """The ids of the latest videos of a Facebook Page (`https://www.facebook.com/<name>`), with the owner's cookies."""
    cookies = search.site_cookies("facebook.com")
    if not cookies.get("c_user"):  # c_user is set only for a signed-in session
        raise FeedError(tr(NEEDS_COOKIES))
    for tab in ("videos", "reels"):
        if ids := _ids(f"{page.rstrip('/')}/{tab}", cookies):
            return ids
    raise FeedError(tr("Facebook showed no video on this Page (your cookies may have expired)"))


def page_videos(page: str, limit: int = 12, watch_id: int | None = None, offset: int = 0) -> list[dict]:
    """The latest videos of a Facebook Page, each read from its own public page (4 at a time). `offset` skips the
    first ones (a scan's next batch); the page gives at most MAX_IDS."""
    if offset >= MAX_IDS:
        return []
    ids = page_ids(page)[offset:offset + limit]
    with ThreadPoolExecutor(max_workers=4) as ex:
        rows = list(ex.map(lambda v: video(v, watch_id), ids))
    return [r for r in rows if r]


def video(vid: str, watch_id: int | None = None) -> dict | None:
    """One Facebook video read from its public watch page; None when it cannot be read (removed, private…)."""
    url = WATCH + vid
    try:
        with YoutubeDL({**search._base(), "skip_download": True, "quiet": True, "no_warnings": True}) as y:
            info = y.extract_info(url, download=False, process=False) or {}
    except Exception:
        return None
    author = info.get("uploader") or info.get("channel")
    title, likes = clean_title(info.get("title") or "", author)
    if not title and not info.get("view_count"):
        return None
    return {"id": f"facebook:{vid}", "watch_id": watch_id, "site": "facebook", "url": url, "title": title,
            "uploader": author, "duration": info.get("duration") or None, "views": info.get("view_count"),
            "likes": info.get("like_count") or likes, "comments": info.get("comment_count"),
            "thumbnail": info.get("thumbnail"), "pubdate": info.get("timestamp")}


def search_videos(word: str, limit: int = 12, watch_id: int | None = None, offset: int = 0) -> list[dict]:
    """The videos Facebook's search shows for `word`, each read from its own page (4 at a time). `offset` skips the
    first ones (a scan's next batch); the search gives a visitor at most MAX_IDS."""
    if offset >= MAX_IDS:
        return []
    ids = video_ids(word)[offset:offset + limit]
    with ThreadPoolExecutor(max_workers=4) as ex:
        rows = list(ex.map(lambda v: video(v, watch_id), ids))
    return [r for r in rows if r]


REELS_PAGE = "https://www.facebook.com/reel/"


def reels_videos(limit: int = 20) -> list[dict]:
    """The Reels Facebook's Reels tab suggests to the owner's own account (its cookies.txt, ideally a second account):
    Facebook's choice for that account, not a country's chart. Ranked in the tab's order."""
    cookies = search.site_cookies("facebook.com")
    if not cookies.get("c_user"):
        raise FeedError(tr(NEEDS_REELS_COOKIES))
    ids = _ids(REELS_PAGE, cookies)[:limit]
    if not ids:
        raise FeedError(tr("Facebook showed no Reel (your cookies may have expired)"))
    with ThreadPoolExecutor(max_workers=4) as ex:
        rows = list(ex.map(video, ids))
    return [{**r, "rank": rank} for rank, r in enumerate(rows, 1) if r]


NEEDS_REELS_COOKIES = ("Facebook Reels need a Facebook login: set a cookies.txt (a second account is safer) in "
                       "Settings → Browser cookies")
