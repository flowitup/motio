"""Bulk download (owner, 2026-12-29, from Poiiky's "Tải video"): many links, or the rows picked on the Scan screen,
downloaded under one batch name. Each video goes through the connector's own download (motio/connector.py: yt-dlp,
the platform's subtitles, an info.json) and, when Google Drive is signed in, up to Motio/<batch>/ in My Drive.
Without Drive the videos stay in the data folder and the Jobs screen says where.

A link that is not a known video yet is stored as a `clip` row (status "old", so the Feed does not show it) with what
the link tells: its platform and video id; the download fills the title.
"""
import hashlib
import re
import time
from urllib.parse import urlparse

from . import db, drive
from .i18n import tr

MAX_LINKS = 200
MAX_BATCH = 80
HOSTS = {"youtube.com": "youtube", "youtu.be": "youtube", "bilibili.com": "bilibili", "b23.tv": "bilibili",
         "douyin.com": "douyin", "iesdouyin.com": "douyin", "tiktok.com": "tiktok", "facebook.com": "facebook",
         "fb.watch": "facebook", "instagram.com": "instagram", "x.com": "x", "twitter.com": "x"}
IDS = [(re.compile(r"(?:v=|youtu\.be/|shorts/|embed/)([\w-]{11})"), "youtube"),
       (re.compile(r"(BV[0-9A-Za-z]{10})"), "bilibili"),
       (re.compile(r"/video/(\d{15,25})"), None),  # Douyin and TikTok
       (re.compile(r"modal_id=(\d{15,25})"), "douyin")]


def site_of(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    return next((s for h, s in HOSTS.items() if host == h or host.endswith("." + h)), "web")


def clip_of(url: str) -> dict:
    """The `clip` row of one link: {"id": "<site>:<video id>", "site", "url"}; ValueError when it is no link."""
    url = url.strip()
    if not re.match(r"^https?://[^\s/]+\.[^\s]+$", url, re.I):
        raise ValueError(tr("Not a link: {text}", text=url[:80]))
    site = site_of(url)
    vid = None
    for rx, only in IDS:
        m = rx.search(url)
        if m and (only is None or only == site):
            vid = m[1]
            break
    vid = vid or "u" + hashlib.sha1(url.encode()).hexdigest()[:15]
    return {"id": f"{site}:{vid}", "site": site, "url": url, "title": url, "watch_id": None, "status": "old"}


def links(text: str) -> list[str]:
    out: list[str] = []
    for part in re.split(r"[\s,;]+", text or ""):
        part = part.strip().strip("'\"<>()")
        if part.lower().startswith(("http://", "https://")) and part not in out:
            out.append(part)
    return out


def default_name(now: float | None = None) -> str:
    return time.strftime("Batch %Y-%m-%d %H%M", time.localtime(now or time.time()))


def clean_name(name: str) -> str:
    name = " ".join((name or "").split())
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "-", name)[:MAX_BATCH].strip(" .-")
    return name or default_name()


def start(text: str = "", rows: list[dict] | None = None, name: str = "", start_download=None) -> dict:
    """Begin the downloads. `rows` are Scan rows (already `clip`-shaped); `text` holds links. ValueError when there
    is nothing to download. `start_download(cid, batch)` queues one video (connector.start_download in the API)."""
    batch = clean_name(name)
    wanted: list[dict] = []
    bad: list[str] = []
    for r in rows or []:
        if isinstance(r, dict) and r.get("id") and str(r.get("url") or "").startswith(("https://", "http://")):
            wanted.append({**r, "watch_id": None, "status": "old"})
    for link in links(text):
        try:
            wanted.append(clip_of(link))
        except ValueError:
            bad.append(link[:80])
    seen: set[str] = set()
    wanted = [w for w in wanted if not (w["id"] in seen or seen.add(w["id"]))]
    if not wanted:
        raise ValueError(tr("Paste at least one video link"))
    if len(wanted) > MAX_LINKS:
        raise ValueError(tr("At most {n} videos per batch", n=MAX_LINKS))
    known = db.known_clip_ids([w["id"] for w in wanted])
    db.insert_clips([w for w in wanted if w["id"] not in known])
    states = {w["id"]: start_download(w["id"], batch)["status"] for w in wanted}
    return {"batch": batch, "count": len(wanted), "states": states, "bad": bad, "drive": drive.enabled()}
