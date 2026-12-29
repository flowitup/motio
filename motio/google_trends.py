"""What people search for on Google right now, country by country (owner, 2026-12-29: "Implement cả google trends API
luôn").

Google's official Trends API (https://developers.google.com/search/apis/trends) is still an alpha open to approved
testers only, and gives search interest over time, not "what is rising today". So Motio reads the public "Trending now"
feed every visitor of trends.google.com can read, `https://trends.google.com/trending/rss?geo=FR`: about 10-20
searches that rose in the country over the last day, each with Google's rough traffic ("2000+") and the news stories
behind it. No key, no login. Checked from a cloud machine on 2026-12-29 (FR answered).

Read at most once per `REST` per country; a failed read keeps the last good one and says why.
"""
import re
import threading
import time
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

import httpx

from .i18n import tr

FEED = "https://trends.google.com/trending/rss"
NS = {"ht": "https://trends.google.com/trending/rss"}
COUNTRIES = ("FR", "DE", "VN", "US")  # Google is not used in China: no feed for CN
REST = 3600
TIMEOUT = 20
MAX_BYTES = 2_000_000
_transport: httpx.BaseTransport | None = None  # tests swap in a MockTransport

_lock = threading.Lock()
_cache: dict[str, dict] = {}


class TrendsError(Exception):
    pass


def _traffic(text: str | None) -> int | None:
    """"2000+" or "20K+" → 2000 / 20000 (a floor, as Google gives it)."""
    m = re.match(r"\s*([\d.,]+)\s*([KkMm]?)", text or "")
    if not m:
        return None
    try:
        n = float(m.group(1).replace(",", ""))
    except ValueError:
        return None
    return int(n * {"k": 1_000, "m": 1_000_000}.get(m.group(2).lower(), 1))


def _https(url: str | None) -> str | None:
    return url if isinstance(url, str) and url.startswith("https://") else None


def parse(xml: bytes) -> list[dict]:
    """The feed's searches, as Google orders them: term, traffic (floor), started (Unix time), picture, news."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as e:
        raise TrendsError(tr("Google Trends sent something unreadable: {error}", error=str(e)[:120])) from None
    out = []
    for item in root.iter("item"):
        term = " ".join((item.findtext("title") or "").split())
        if not term:
            continue
        try:
            started = parsedate_to_datetime(item.findtext("pubDate") or "").timestamp()
        except (TypeError, ValueError):
            started = None
        news = []
        for n in item.findall("ht:news_item", NS):
            title = n.findtext("ht:news_item_title", namespaces=NS)
            url = _https(n.findtext("ht:news_item_url", namespaces=NS))
            if title and url:
                news.append({"title": " ".join(title.split())[:200], "url": url,
                             "source": (n.findtext("ht:news_item_source", namespaces=NS) or "")[:80]})
        traffic = item.findtext("ht:approx_traffic", namespaces=NS)
        out.append({"term": term[:120], "traffic": _traffic(traffic), "traffic_text": (traffic or "").strip()[:20],
                    "started": started, "picture": _https(item.findtext("ht:picture", namespaces=NS)),
                    "news": news[:3]})
    return out


def fetch(country: str) -> list[dict]:
    """Read the country's feed now."""
    country = country.upper()
    if country not in COUNTRIES:
        raise TrendsError(tr("Google Trends has no list for {country}", country=country[:8]))
    try:
        with httpx.Client(timeout=TIMEOUT, transport=_transport, follow_redirects=True,
                          headers={"User-Agent": "Mozilla/5.0"}) as c:
            r = c.get(FEED, params={"geo": country})
    except httpx.HTTPError as e:
        raise TrendsError(tr("Could not reach Google Trends: {error}", error=type(e).__name__)) from None
    if r.status_code != 200:
        raise TrendsError(tr("Google Trends answered {status}", status=r.status_code))
    return parse(r.content[:MAX_BYTES])


def searches(country: str, force: bool = False, now: float | None = None) -> dict:
    """{"items", "checked_at", "error"} for the country, read again when older than REST (or with `force`)."""
    now = now or time.time()
    country = country.upper()
    with _lock:
        have = dict(_cache.get(country) or {})
    if not force and have.get("checked_at") and now - have["checked_at"] < REST:
        return have
    try:
        items, error = fetch(country), None
    except TrendsError as e:
        items, error = have.get("items") or [], str(e)
    got = {"items": items, "checked_at": now, "error": error}
    with _lock:
        _cache[country] = got
    return got
