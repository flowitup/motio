"""TikTok hashtags: the videos TikTok's tag page shows, as a visitor with no account.

yt-dlp reads a TikTok account's list with no login (watch.py follows those), but its hashtag and search extractors
come back empty without a session. TikTok's own tag page (`tiktok.com/tag/<name>`) opened in a headless Chrome does
carry its first videos as `/@<user>/video/<id>` links in the page (checked 2026-12-28 from a cloud machine with no
account: "#nauan" gave 30). `chrome.py` opens the page, nothing is clicked, no login or captcha is solved; when the
owner set their own cookies (Settings → Advanced) they are set for tiktok.com only.

Each video's numbers (title, author, views, likes, comments, length, date, cover) come from the answers the page's own
`/api/challenge/item_list/` requests get while it loads and scrolls: a small script (`HOOK`) keeps a copy of them in
the page, nothing is asked or signed by Motio. A video the page linked to without those numbers is read by yt-dlp on
its own page. yt-dlp alone is not enough: from the owner's Windows PC (home connection, France, 2026-12-28) TikTok
answered every video page yt-dlp asked for with "Unexpected response", while the tag page in Chrome gave all 30
videos with their numbers in 9 s.
"""
import re
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

from yt_dlp import YoutubeDL

from . import chrome, search
from .i18n import tr

TAG_PAGE = "https://www.tiktok.com/tag/"
USER_PAGE = "https://www.tiktok.com/@"
MAX_IDS = 30  # what the tag page shows before it is scrolled (a followed hashtag reads only these)
MAX_SCROLL_IDS = 1000  # a scan scrolls the page for more, up to this many
_TAG = re.compile(r"^[^\s#/?&]{1,100}$")

# Runs in the page before its own scripts: keeps, per video id, the numbers the page's own item_list answers carry.
HOOK = r"""
(() => {
  const cards = (window.__motioCards = {});
  const keep = (url, text) => {
    if (!/\/api\/(challenge|post)\/item_list\//.test(String(url || ""))) return;
    try {
      for (const it of JSON.parse(text).itemList || []) {
        const st = it.stats || {}, v2 = it.statsV2 || {}, vid = it.video || {}, au = it.author || {};
        const n = (a, b) => (a != null ? a : b != null ? Number(b) : null);
        cards[String(it.id)] = {user: au.uniqueId, name: au.nickname, desc: it.desc, t: it.createTime,
          dur: vid.duration, cover: vid.cover || vid.originCover, plays: n(st.playCount, v2.playCount),
          likes: n(st.diggCount, v2.diggCount), comments: n(st.commentCount, v2.commentCount), lang: it.textLanguage,
          fans: (it.authorStats || {}).followerCount};
      }
    } catch (e) {}
  };
  const f = window.fetch;
  window.fetch = async function (...a) {
    const r = await f.apply(this, a);
    try { const u = (a[0] && a[0].url) || a[0]; r.clone().text().then((t) => keep(u, t), () => {}); } catch (e) {}
    return r;
  };
  const open = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (m, u, ...rest) {
    this.addEventListener("load", () => { try { keep(u, this.responseText); } catch (e) {} });
    return open.call(this, m, u, ...rest);
  };
})();
"""

# Runs in the page: [user, id, card] of each video the tag page links to, in page order, without duplicates (card:
# the numbers HOOK kept, or null). Past the first screen the page is scrolled (as a visitor would) until WANT videos
# show or nothing new comes three times in a row.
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
  await new Promise((r) => setTimeout(r, 1000));  // the last answer's copy
  const cards = window.__motioCards || {};
  return {items: [...seen].map(([id, user]) => [user, id, cards[id] || null]).slice(0, want), title: document.title};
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


def _page_items(url: str, want: int, empty: str) -> list[tuple[str, str, dict | None]]:
    """(user, video id, card) of the videos a TikTok page (a tag or an account) links to, scrolled until `want` show
    (or no more). card: that video's numbers from the page's own answers (HOOK), None when the page gave only the
    link. FeedError with `empty` (already translated) when the page showed none."""
    want = max(1, min(int(want), MAX_SCROLL_IDS))
    script = SCRIPT.replace("WANT", str(want)).replace("SCROLLS", str(want // 8 + 3))
    cookies = search.site_cookies("tiktok.com")
    try:
        answer = chrome.evaluate(url, script, timeout=90 + want // 4,
                                 cookies=cookies or None, cookie_domain="tiktok.com", before=HOOK)
    except chrome.Missing as e:
        raise FeedError(tr("TikTok needs Google Chrome, Chromium or Edge installed")) from e
    except chrome.ChromeError as e:
        raise FeedError(tr("TikTok page failed: {error}", error=str(e)[:200])) from e
    items = [(u, i, c if isinstance(c, dict) else None)
             for u, i, c in ((x[0], x[1], x[2] if len(x) > 2 else None) for x in (answer or {}).get("items") or []
                             if isinstance(x, list) and len(x) >= 2)
             if re.fullmatch(r"[\w.-]{2,30}", str(u)) and re.fullmatch(r"\d{15,25}", str(i))]
    if not items:
        raise FeedError(empty)
    return items


def tag_items(tag: str, want: int = MAX_IDS) -> list[tuple[str, str, dict | None]]:
    """The videos TikTok's tag page shows for `tag` (`_page_items`)."""
    return _page_items(TAG_PAGE + quote(tag, safe=""), want,
                       tr("TikTok showed no video for this hashtag (it may have changed its page)"))


def clean_handle(text: str) -> str:
    """"@khaby.lame", "khaby.lame" or "https://www.tiktok.com/@khaby.lame" → "khaby.lame". ValueError otherwise."""
    m = re.search(r"@?([\w.-]{2,30})/?$", (text or "").strip())
    if not m:
        raise ValueError(tr("Not a TikTok account: {text}", text=str(text)[:80]))
    return m[1]


def account_videos(handle: str, limit: int = 15, watch_id: int | None = None) -> list[dict]:
    """The newest videos of a TikTok account as its page shows them to a visitor, newest first.

    yt-dlp used to read an account's list, but from the owner's Windows PC (home connection, France, 2026-12-29) every
    run of its account extractor (2026.08.19 and 2026.10.26 as a library) ended in "Failed to parse JSON": TikTok
    answered its list request with an empty body. The account page opened in a headless Chrome asks its own
    `/api/post/item_list/` while it loads and scrolls, and HOOK keeps the numbers, as for a tag page. Pinned videos
    come first on the page, so the rows are sorted by date."""
    user = clean_handle(handle)
    items = _page_items(USER_PAGE + user, limit,
                        tr("TikTok showed no video for this account (private, empty, or it changed its page)"))
    rows = [r for r in read(items[:limit], watch_id) if r]
    return sorted(rows, key=lambda r: r.get("pubdate") or 0, reverse=True)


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


def _num(v) -> int | None:
    try:
        n = int(v)
    except (TypeError, ValueError):
        return None
    return n if n >= 0 else None


def card_row(user: str, vid: str, card: dict, watch_id: int | None = None) -> dict | None:
    """One video's row from the numbers the tag page's own answers carried; None without a view count."""
    views = _num(card.get("plays"))
    if views is None:
        return None
    user = str(card.get("user") or user)
    cover = card.get("cover")
    return {"id": f"tiktok:{vid}", "watch_id": watch_id, "site": "tiktok",
            "url": f"https://www.tiktok.com/@{user}/video/{vid}",
            "title": " ".join(str(card.get("desc") or "").split())[:300],
            "uploader": str(card.get("name") or "").strip() or f"@{user}",
            "duration": _num(card.get("dur")) or None, "views": views, "likes": _num(card.get("likes")),
            "comments": _num(card.get("comments")),
            "thumbnail": cover if isinstance(cover, str) and cover.startswith("https://") else None,
            "pubdate": _num(card.get("t")) or None, "channel_id": f"tiktok:{user}", "followers": _num(card.get("fans"))}


def read(items, watch_id: int | None = None) -> list[dict | None]:
    """Each (user, id[, card]) as a row, in order: from its card when the page gave one, else by yt-dlp on the video's
    own page (4 at a time); None for a video that cannot be read."""
    rows: list[dict | None] = []
    todo: list[int] = []
    for n, x in enumerate(items):
        card = x[2] if len(x) > 2 and isinstance(x[2], dict) else None
        row = card_row(x[0], x[1], card, watch_id) if card else None
        rows.append(row)
        if row is None:
            todo.append(n)
    if todo:
        with ThreadPoolExecutor(max_workers=4) as ex:
            for n, row in zip(todo, ex.map(lambda n: video(items[n][0], items[n][1], watch_id), todo), strict=True):
                rows[n] = row
    return rows


def tag_videos(tag: str, limit: int = 15, watch_id: int | None = None, offset: int = 0) -> list[dict]:
    """The videos TikTok shows for a hashtag (`read`). `offset` skips the first ones (a scan's next batch): the page
    is scrolled for them, but only the batch is kept."""
    items = tag_items(clean_tag(tag), offset + limit)[offset:offset + limit]
    return [r for r in read(items, watch_id) if r]


# ---------- trending in one country: TikTok Creative Center's hashtags ----------
# Creative Center (now "TikTok One Creative Suite") no longer shows a visitor the videos trending in a country: its
# video tab falls back to the United States and asks for a login (checked 2026-12-28 from a home connection in France).
# Its hashtag tab still shows a visitor the top 3 hashtags of the country over 7 days, by name in its page data
# (`"hashtagName":"…"`). So the Market reads those hashtags (the page in a headless Chrome, its signed API is not
# called), then the videos TikTok's tag page shows for each (`tag_items`, with their numbers: `read`).
# The tag page itself is not per country; the hashtags are. A visitor gets the same 3 hashtags whatever industry the
# link names (`&industry=`, checked 2026-12-30), so a window of 24 hours often has only a handful of videos: the
# owner's TikTok For Business cookies (up to 100 hashtags) are what fills it.
TRENDING_PAGE = ("https://ads.tiktok.com/creative/creativeCenter/trends/hashtag?countryCode={country}&region={country}"
                 "&period={period}")
TRENDING_PERIODS = (7, 30)  # Creative Center's "last 7 days" and "last 30 days" hashtags: more of them for the windows
TRENDING_SCRIPT = r"""
(async () => {
  const names = () => {
    const out = [];
    for (const m of document.documentElement.outerHTML.matchAll(/"hashtagName"\s*:\s*"([^"\\]{1,100})"/g))
      if (!out.includes(m[1])) out.push(m[1]);
    return out;
  };
  for (let i = 0; i < 20 && !names().length; i++) await new Promise((r) => setTimeout(r, 500));
  const href = location.href, seen = names();
  // signed in, the page lists 20 and a "View more" button adds 20 more, up to 100. A visitor sees 3 and the same
  // button, which sends it to the login page (PC test 2026-12-29), so it is pressed only with a login.
  for (let i = 0; SIGNED && i < 4; i++) {
    const more = [...document.querySelectorAll("button, div[role=button]")]
      .find((b) => /^\s*(view more|xem thêm|voir plus|mehr anzeigen)\s*$/i.test(b.textContent || ""));
    if (!more) break;
    const before = seen.length;
    more.click();
    for (let j = 0; j < 10 && names().length <= before && location.href === href; j++)
      await new Promise((r) => setTimeout(r, 500));
    if (location.href !== href) break;
    for (const n of names()) if (!seen.includes(n)) seen.push(n);
    if (seen.length === before) break;
  }
  return {tags: seen, href};
})()
"""
TRENDING_PER_TAG = 150  # read per hashtag (the page is scrolled): most are dropped by the checks below
# A tag page shows the hashtag's most viewed videos of all time, so a month-old video with millions of views led the
# list over this week's (owner, 2026-12-29: "nó không đúng với các trending hiện nay"). Keep the last 10 days and rank
# by views per hour since posting, so what is rising now comes first.
TRENDING_DAYS = 10
# TikTok's own LIVE promotion: in Vietnam the top hashtags for a visitor were #liveiseasy and #justgolive (2026-12-28),
# whose videos are mostly paid partnership ads of the LIVE programme, from any country
_PROMO = re.compile(r"#(paidpartnership|liveincentiveprogram|justgolive|liveiseasy|golivegrowfast)", re.I)


def _keep(card: dict | None, lang: str | None, since: float) -> bool:
    """A tag page video worth showing as trending in a country: its numbers came with the page, it is recent, it is no
    LIVE ad, and (when `lang` is given) TikTok detected its text as that language. TikTok gives a visitor no country
    for a video (`locationCreated` is empty), so the language stands in for it."""
    if not card or (_num(card.get("t")) or 0) < since or _PROMO.search(str(card.get("desc") or "")):
        return False
    return not lang or str(card.get("lang") or "").lower() == lang


LOGIN_COOKIES = ("sessionid", "sessionid_ss", "sid_tt", "sessionid_ads")


def signed_in(cookies: dict | None) -> bool:
    """Whether the owner's tiktok.com cookies (name → value) hold a login of TikTok or TikTok For Business."""
    return any((cookies or {}).get(k) for k in LOGIN_COOKIES)


def trending_tags(country: str, period: int = 7) -> list[str]:
    """The hashtags Creative Center shows as trending in `country` (ISO code) over `period` days (7 or 30), in its
    order.

    A visitor sees the top 3. With the owner's own TikTok For Business login in their cookies.txt (tiktok.com
    cookies: Creative Center is on ads.tiktok.com) the page lists up to 100, and the script presses its own "View
    more" button. No request of its own, no signature: what the owner's session shows (owner, 2026-12-29: "có thể dùng
    cookie được không")."""
    country = country.upper()
    cookies = search.site_cookies("tiktok.com")
    script = TRENDING_SCRIPT.replace("SIGNED", "true" if signed_in(cookies) else "false")
    try:
        answer = chrome.evaluate(TRENDING_PAGE.format(country=country, period=period), script, timeout=120,
                                 cookies=cookies or None, cookie_domain="tiktok.com")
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


def trending_videos(country: str, take: int = 30, lang: str | None = None, days: int = TRENDING_DAYS) -> list[dict]:
    """The videos of the hashtags trending on TikTok in `country` (Creative Center's 7-day and 30-day lists), most
    viewed first, each with `category` = "#tag" (the Market shows them by window: owner, 2026-12-30, "tôi muốn xem
    những video nhiều lượt xem nhất trong vòng 24h trước, 72 giờ trước, 1 tuần trước, 1 tháng trước").
    Only videos of the last `days` days, no LIVE ads, and with `lang` (ISO 639-1) only those whose text TikTok
    detected as that language: a tag page is the same in every country, so a hashtag like #merrychristmas brings videos
    from everywhere. FeedError when nothing is left, naming the hashtags, rather than filling the list with others."""
    tags: list[str] = []
    error: FeedError | None = None
    for period in TRENDING_PERIODS:
        try:
            tags += [t for t in trending_tags(country, period) if t not in tags]
        except FeedError as e:
            error = error or e
    if not tags:
        raise error or FeedError(tr("TikTok Creative Center showed no hashtag for {country} (it may block this "
                                    "connection or have changed its page)", country=country))
    since = time.time() - days * 86400
    picked: list[tuple] = []
    seen: set[str] = set()
    for tag in tags:
        try:
            items = tag_items(tag, TRENDING_PER_TAG)
        except FeedError:
            continue
        for x in items:
            card = x[2] if len(x) > 2 else None
            if x[1] not in seen and _keep(card, lang, since):
                seen.add(x[1])
                picked.append((x[0], x[1], card, tag))
    rows = [({**r, "category": f"#{tag}"}) for (*_, tag), r in zip(picked, read([x[:3] for x in picked]), strict=True)
            if r]
    rows.sort(key=lambda r: r.get("views") or 0, reverse=True)
    if not rows:
        raise FeedError(tr("TikTok's trending hashtags for {country} ({tags}) had no recent video in its language",
                           country=country, tags=", ".join(f"#{t}" for t in tags)))
    return [{**r, "rank": n} for n, r in enumerate(rows[:take], 1)]
