"""The videos of one Douyin account (a person's or channel's page), as `clip` rows.

Used by the Scan screen and by followed accounts (`watch.py`, kind "account", target `<site>:user:<id>`). A row is the
same shape as every other followed list, with views and likes when the site gives them; "Make video" then downloads the
link like any pasted one.

- Douyin: f2 signs the anonymous `aweme/post` request (see douyin.py: Motio only calls f2). Not tried from the sandbox
  (Douyin's API is out of its reach); a login wall shows as an error.

Kuaishou and Weibo accounts were read here too until the owner dropped both sites (2026-12-28: "Bỏ weibo và kuaishou
đi, tập trung bilibili và douyin").
"""
import re
import time
from urllib.parse import urlparse

import httpx

from . import douyin, douyin_feed
from .i18n import tr

SITES = ("douyin",)
KEY = "user"  # target = "<site>:user:<id>"
TIMEOUT = 30.0
TAKE = 50
MAX_PAGES = 6  # pages of 20 for TAKE rows; a scan's later batch asks for more and reads proportionally more
_PAUSE = 0.6
_transport: httpx.BaseTransport | None = None  # tests swap in an httpx.MockTransport


ONLY_DOUYIN = "Reading an account works on Douyin only (and on YouTube, Bilibili, TikTok, Facebook as followed sources)"


class AccountError(RuntimeError):
    pass


# ---------- which account a link or id means ----------
_ID = {"douyin": re.compile(r"MS4wLjAB[\w-]{20,}")}
_HOSTS = {"douyin": ("douyin.com", "www.douyin.com", "iesdouyin.com", "www.iesdouyin.com", "v.douyin.com")}
_SHORT = ("v.douyin.com",)
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/130.0.0.0 Safari/537.36")


def target(site: str, ident: str) -> str:
    return f"{site}:{KEY}:{ident}"


def split(text: str) -> tuple[str, str] | None:
    """"douyin:user:MS4w…" → ("douyin", "MS4w…"); None for any other text."""
    m = re.fullmatch(rf"({'|'.join(SITES)}):{KEY}:([\w-]+)", text.strip())
    return (m[1], m[2]) if m else None


def _path_id(site: str, path: str) -> str | None:
    pats = {"douyin": r"/(?:share/)?user/(MS4wLjAB[\w-]{20,})/?"}
    m = re.fullmatch(pats[site], path)
    return m[1] if m else None


def _site_of(host: str) -> str | None:
    return next((s for s, hosts in _HOSTS.items() if host in hosts), None)


def _expand(url: str) -> str:
    """A phone share link (v.douyin.com/xxx) → where it leads, followed hop by hop and only inside the site's hosts."""
    with httpx.Client(timeout=15.0, transport=_transport, follow_redirects=False,
                      headers={"User-Agent": UA}) as c:
        for _ in range(5):
            host = (urlparse(url).hostname or "").lower()
            if _site_of(host) != "douyin":
                break
            try:
                r = c.get(url)
            except httpx.HTTPError:
                break
            if not r.is_redirect:
                break
            url = str(httpx.URL(url).join(r.headers.get("location", "")))
    return url


def identify(text: str, expand: bool = True) -> tuple[str, str] | None:
    """A link to an account page (or a `<site>:user:<id>` target) → (site, id); None for anything else."""
    text = (text or "").strip()
    if got := split(text):
        return got
    if not re.match(r"^https?://", text, re.I):
        return None
    host = (urlparse(text).hostname or "").lower()
    if host in _SHORT and expand:
        text = _expand(text)
        host = (urlparse(text).hostname or "").lower()
    site = _site_of(host)
    ident = _path_id(site, urlparse(text).path) if site else None
    return (site, ident) if site and ident else None


def parse(site: str, text: str) -> str:
    """An account link or a bare id of `site` → its id. ValueError when it is neither."""
    if site not in SITES:
        raise ValueError(tr(ONLY_DOUYIN))
    text = " ".join((text or "").split())
    got = identify(text)
    if got:
        if got[0] != site:
            raise ValueError(tr("This link is not a {site} account", site=site))
        return got[1]
    if _ID[site].fullmatch(text):
        return text
    raise ValueError(tr("Not a {site} account link or id: {text}", site=site, text=text[:80]))


# ---------- Douyin ----------
async def _douyin_page(sec: str, cursor: int) -> dict:
    crawler_cls, _, conf, tokens = douyin._f2()
    from f2.apps.douyin.model import UserPost  # f2 is loaded by now (douyin._f2 above)

    try:
        ms_token = tokens.gen_real_msToken()
    except Exception:
        ms_token = tokens.gen_false_msToken()
    kwargs = {"headers": conf.headers(), "proxies": conf.proxies(), "cookie": f"ttwid={tokens.gen_ttwid()}",
              "timeout": 10, "max_retries": 2}
    async with crawler_cls(kwargs) as crawler:
        raw = await crawler.fetch_user_post(UserPost(max_cursor=cursor, count=20, sec_user_id=sec, msToken=ms_token))
    return raw if isinstance(raw, dict) else {}


def _douyin(ident: str, take: int) -> tuple[str, list[dict]]:
    rows: dict[str, dict] = {}
    name, cursor, errors, answered = "", 0, [], False
    for i in range(max(MAX_PAGES, take // 20 + 2)):
        if i:
            time.sleep(_PAUSE)
        try:
            raw = douyin._run(_douyin_page(ident, cursor))
        except Exception as e:  # f2 not loaded / offline / signature out of date
            errors.append(e)
            break
        answered = True
        for post in raw.get("aweme_list") or []:
            if not isinstance(post, dict):
                continue
            name = name or (post.get("author") or {}).get("nickname") or ""
            row = douyin_feed._clip(post, 0, min_seconds=0)
            if row and row["id"] not in rows:
                rows[row["id"]] = row
        nxt = raw.get("max_cursor")
        if len(rows) >= take or not raw.get("has_more") or not nxt or nxt == cursor:
            break
        cursor = nxt
    if not rows:
        if errors:
            e = errors[0]
            if douyin._is_network_error(e):
                raise AccountError(tr("Could not connect to Douyin. Check your internet connection (or VPN, proxy, "
                                      "DNS filter), then try again")) from e
            raise AccountError(tr("Douyin returned an error: {error}", error=str(e)[:200])) from e
        raise AccountError(tr("Douyin gave no videos for this account (private, empty, or it wants a login)")
                           if answered else tr("Douyin gave no videos"))
    return name, list(rows.values())[:take]


READERS = {"douyin": _douyin}


def fetch(site: str, ident: str, take: int = TAKE) -> tuple[str, list[dict]]:
    """(account name, its videos newest first as `clip` rows). AccountError when the site says no."""
    if site not in READERS:
        raise AccountError(tr(ONLY_DOUYIN))
    name, rows = READERS[site](ident, take)
    rows = sorted(rows, key=lambda r: r.get("pubdate") or 0, reverse=True)
    return name, [{**r, "rank": i + 1, "uploader": r.get("uploader") or name} for i, r in enumerate(rows)]
