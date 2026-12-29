"""Engine API (JSON) cho app desktop. Chạy: uv run python -m motio engine --port 0 --token <t>

Xác thực: `Authorization: Bearer <token>`. Motio chỉ tìm và theo dõi video; project Claude "Content" lấy video đã chọn
qua connector (motio/connector.py).
"""
import platform
import re
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from . import (
    __version__,
    config,
    connector,
    db,
    douyin_feed,
    drive,
    feeds,
    market,
    notify,
    scan,
    search,
    settings,
    trending,
    watch,
    youtube_api,
)
from .i18n import tr

YOUTUBE_ID = re.compile(r"[A-Za-z0-9_-]{11}")
CORS_ORIGINS = ["tauri://localhost", "http://tauri.localhost", "https://tauri.localhost", "http://localhost:1420"]
SCHED_TICK = 15.0  # giây giữa hai lần bộ hẹn giờ kiểm tra lịch
FIRST_DELAY = 60.0  # lần tự kiểm tra đầu tiên: 1 phút sau khi engine khởi động


class WatchIn(BaseModel):
    target: str  # link kênh / playlist YouTube, không gian Bilibili, hoặc từ khoá tìm
    site: str = "youtube"  # nơi tìm khi `target` là từ khoá: youtube | bilibili | facebook (tiktok: tên @ trần)


class ScanIn(BaseModel):
    site: str  # youtube | bilibili | douyin | tiktok | facebook
    mode: str  # account | keyword | hashtag
    text: str  # one to ten lines: links, ids, hashtags or keywords
    limit: int = scan.DEFAULT_LIMIT
    keyword: str = ""  # optional: keep only the videos whose title holds every word
    lang: str = ""  # optional: keep only titles in this language (vi, fr, de, en, zh)
    days: int = 0  # optional: keep only videos posted in the last 7, 30 or 90 days
    country: str = ""  # optional: FR, DE, VN, US, CN (a YouTube keyword uses it through the YouTube API key)


class WatchPatch(BaseModel):
    name: str | None = None
    enabled: bool | None = None


class PickIn(BaseModel):
    row: dict | None = None  # a Scan row that is not saved yet: stored (status "old") so it can be picked
    note: str | None = None  # the owner's note for Content (what to keep, the angle…)
    lang: str | None = None  # fr | de: the language Content makes the video in (default fr)


class ClipPatch(BaseModel):
    status: str  # new | hidden


def create_app(token: str, headless: bool = False) -> FastAPI:
    if not token:
        raise ValueError("token is required")
    fetch = ThreadPoolExecutor(max_workers=1, thread_name_prefix="fetch")  # tải video được chọn cho connector
    state = {"watching": False, "last_watch": None, "last_watch_result": None}
    watch_lock = threading.Lock()
    started = time.time()
    stop = threading.Event()

    def next_watch() -> float | None:
        """Nguồn theo dõi được kiểm tra mỗi REFRESH_EVERY_MIN phút; 0 = chỉ khi bấm."""
        every = config.refresh_every_min()
        if not every:
            return None
        return state["last_watch"] + every * 60 if state["last_watch"] else started + FIRST_DELAY

    def scheduler() -> None:
        """REFRESH_EVERY_MIN > 0: tự kiểm tra nguồn theo dõi theo lịch. Đổi cài đặt là có hiệu lực ngay."""
        while not stop.wait(SCHED_TICK):
            due = next_watch()
            if due is not None and time.time() >= due and not state["watching"]:
                _check_watches(alert=True)

    @asynccontextmanager
    async def lifespan(_app):
        threading.Thread(target=scheduler, name="watch-scheduler", daemon=True).start()
        async with mcp.running():
            yield
        stop.set()
        fetch.shutdown(wait=False, cancel_futures=True)

    def _start_check() -> bool:
        if state["watching"]:
            return False
        state["watching"] = True
        threading.Thread(target=_check_watches, daemon=True).start()
        return True

    # The connector for Claude (motio/connector.py): its own paths and sign-in, off unless CONNECTOR_ENABLED.
    mcp = connector.Connector(token, check=_start_check, submit=fetch.submit)
    app = FastAPI(title="Motio engine", version=__version__, lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_methods=["*"],
                       allow_headers=["Authorization", "Content-Type"])
    app.add_middleware(connector.Dispatch, connector=mcp)

    def auth(request: Request) -> None:
        h = request.headers.get("authorization", "")
        value = h[7:] if h.lower().startswith("bearer ") else None
        if not value or not secrets.compare_digest(value.encode(), token.encode()):
            raise HTTPException(401, tr("Missing or invalid token"))

    def _check_watches(ids: list[int] | None = None, alert: bool = False) -> None:
        """Kiểm tra nguồn theo dõi (tất cả, hoặc `ids` vừa thêm). Lượt sau chờ lượt trước xong.
        `alert`: lượt theo lịch (từ khoá Facebook nghỉ 3 giờ giữa hai lần đọc) báo Slack các video mới của kênh,
        tài khoản, từ khoá (không tính bảng trending)."""
        with watch_lock:
            state["watching"] = True
            try:
                result = watch.check_all(ids, auto=alert)
                fresh = result.pop("fresh", [])
                state["last_watch_result"] = result
                if alert and fresh:
                    clips = [c for c in map(db.get_clip, fresh) if c and c.get("watch_kind") != "trending"]
                    notify.new_videos(clips)
            except Exception as e:
                state["last_watch_result"] = {"error": str(e)[:300]}
            finally:
                state["watching"] = False
                if ids is None:
                    state["last_watch"] = time.time()

    def _watch(wid: int) -> dict:
        w = db.get_watch(wid)
        if not w:
            raise HTTPException(404, tr("Source not found"))
        return w

    # ---------- YouTube's player, from an http page ----------
    # YouTube's embedded player answers "Error 153" when it gets no Referer. The macOS app's page is tauri://localhost,
    # which sends none, so the app frames this page (http://127.0.0.1:<port>) and it frames the player. No token: it
    # holds nothing but the video id, checked to be one (11 letters, digits, - or _), and lets nothing else load.
    @app.get("/embed/youtube/{vid}", response_class=HTMLResponse)
    def youtube_embed(vid: str, autoplay: int = 0):
        if not YOUTUBE_ID.fullmatch(vid):
            raise HTTPException(404, tr("Video not found"))
        src = f"https://www.youtube-nocookie.com/embed/{vid}?autoplay={1 if autoplay else 0}&rel=0&playsinline=1"
        page = ("<!doctype html><html><head><meta charset=\"utf-8\"><title>YouTube</title>"
                "<style>html,body,iframe{margin:0;width:100%;height:100%;border:0;background:#000;overflow:hidden}</style></head><body>"
                f"<iframe src=\"{src}\" allow=\"autoplay; encrypted-media; fullscreen; picture-in-picture\" "
                "allowfullscreen referrerpolicy=\"strict-origin-when-cross-origin\"></iframe></body></html>")
        return HTMLResponse(page, headers={
            "Content-Security-Policy": "default-src 'none'; frame-src https://www.youtube-nocookie.com; "
                                       "style-src 'unsafe-inline'",
            "Referrer-Policy": "strict-origin-when-cross-origin", "Cache-Control": "no-store"})

    # ---------- hệ thống ----------
    @app.get("/api/health", dependencies=[Depends(auth)])
    def health():
        return {
            "version": __version__,
            "platform": {"system": platform.system(), "machine": platform.machine(),
                         "python": platform.python_version()},
            "headless": headless,
            "ffmpeg": config.find("ffmpeg"),
            "ffprobe": config.find("ffprobe"),
            "js_runtime": next(iter(config.js_runtimes().values()), {}).get("path"),
            "data_dir": str(config.DATA),
            "disk": config.disk(),
        }

    @app.get("/api/state", dependencies=[Depends(auth)])
    def get_state():
        return {**state, "refresh_every_min": config.refresh_every_min(), "next_watch": next_watch()}

    @app.get("/api/categories", dependencies=[Depends(auth)])
    def categories():
        """Chuyên mục video thịnh hành có thể theo dõi (Trending): khoá, target của nguồn, tên tiếng Anh."""
        return [{"key": "bilibili_popular", "target": f"{trending.PREFIX}{trending.POPULAR}",
                 "name": "Bilibili · Popular", "site": "bilibili"},
                {"key": "bilibili_weekly", "target": f"{trending.PREFIX}{trending.WEEKLY}",
                 "name": "Bilibili · Weekly must-watch", "site": "bilibili"},
                {"key": "bilibili_ranking_all", "target": f"{trending.PREFIX}ranking:0",
                 "name": "Bilibili · Ranking, all categories", "site": "bilibili"},
                ] + [{"key": k, "target": f"{trending.PREFIX}category:{k}", "name": c["name"], "site": "bilibili"}
                     for k, c in trending.CATEGORIES.items()
                     ] + [{"key": "douyin_hot", "target": douyin_feed.HOT, "name": douyin_feed.NAMES[douyin_feed.HOT],
                      "site": "douyin"},
                     {"key": "douyin_featured", "target": douyin_feed.FEATURED,
                      "name": douyin_feed.NAMES[douyin_feed.FEATURED], "site": "douyin"},
                     {"key": "douyin_feed", "target": douyin_feed.FEED, "name": douyin_feed.NAMES[douyin_feed.FEED],
                      "site": "douyin"},
                     ] + [{"key": target.replace(":", "_"), "target": target, "name": feeds.name(target),
                           "site": feeds.site(target)} for target in feeds.TARGETS]


    # ---------- nguồn theo dõi ----------
    @app.get("/api/watches", dependencies=[Depends(auth)])
    def watches():
        return db.list_watches()

    @app.post("/api/watches", status_code=201, dependencies=[Depends(auth)])
    def add_watch(body: WatchIn):
        """Thêm nguồn rồi kiểm tra ngay trong nền: lần đầu hiện 10 video mới nhất (danh sách trending Bilibili: 20)."""
        try:
            wid = watch.add(body.target, body.site)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        threading.Thread(target=_check_watches, args=([wid],), daemon=True).start()
        return _watch(wid)

    @app.patch("/api/watches/{wid}", dependencies=[Depends(auth)])
    def patch_watch(wid: int, body: WatchPatch):
        _watch(wid)
        name = " ".join((body.name or "").split())[:200]
        db.update_watch(wid, **{k: v for k, v in (("name", name), ("enabled", body.enabled))
                                if v not in (None, "")})
        return _watch(wid)

    @app.delete("/api/watches/{wid}", dependencies=[Depends(auth)])
    def delete_watch(wid: int):
        _watch(wid)
        db.delete_watch(wid)
        return {"deleted": wid}

    @app.post("/api/watches/check", status_code=202, dependencies=[Depends(auth)])
    def check_watches():
        return {"started": _start_check()}  # "watching" is set at once, so the next call sees it

    @app.get("/api/watches/{wid}/videos", dependencies=[Depends(auth)])
    def watch_videos(wid: int, limit: int = 300):
        """Every video seen from one account, newest upload first: the app groups them by day."""
        _watch(wid)
        return db.list_watch_clips(wid, max(1, min(limit, 500)))

    @app.post("/api/watches/{wid}/check", status_code=202, dependencies=[Depends(auth)])
    def check_one_watch(wid: int):
        _watch(wid)
        started = not state["watching"]
        if started:
            state["watching"] = True
            threading.Thread(target=_check_watches, args=([wid],), daemon=True).start()
        return {"started": started}

    # ---------- scan: read accounts, hashtags, keywords into a table ----------
    @app.get("/api/scan/options", dependencies=[Depends(auth)])
    def scan_options():
        return scan.options()

    @app.post("/api/scan", status_code=202, dependencies=[Depends(auth)])
    def scan_start(body: ScanIn):
        try:
            return scan.start(body.site, body.mode, body.text, body.limit, body.keyword, body.lang, body.days,
                              country=body.country)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.post("/api/scan/{job_id}/more", status_code=202, dependencies=[Depends(auth)])
    def scan_more(job_id: str):
        try:
            return scan.more(job_id)
        except KeyError as e:
            raise HTTPException(404, tr("Scan not found")) from e
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.get("/api/scan/latest", dependencies=[Depends(auth)])
    def scan_latest():
        return scan.latest()

    @app.get("/api/scan/{job_id}", dependencies=[Depends(auth)])
    def scan_get(job_id: str):
        try:
            return scan.view(job_id)
        except KeyError:
            raise HTTPException(404, tr("Scan not found")) from None

    @app.post("/api/scan/{job_id}/stop", dependencies=[Depends(auth)])
    def scan_stop(job_id: str):
        try:
            return scan.stop(job_id)
        except KeyError:
            raise HTTPException(404, tr("Scan not found")) from None

    # ---------- market: what is trending in one country ----------
    @app.get("/api/market/options", dependencies=[Depends(auth)])
    def market_options():
        return {"countries": list(market.COUNTRIES), "languages": market.LANGUAGE,
                "youtube_categories": youtube_api.CATEGORIES, "youtube_key": bool(youtube_api.key()),
                "facebook_cookies": bool(search.site_cookies("facebook.com").get("c_user"))}

    @app.get("/api/market", dependencies=[Depends(auth)])
    def market_view(country: str = "FR", category: str = "0", force: bool = False):
        """The country's trending lists; lists older than 3 h (or all, with force) are read again in the background."""
        try:
            return market.view(country, category, force)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.post("/api/clips/{cid}/seen", dependencies=[Depends(auth)])
    def seen_clip(cid: str):
        _clip(cid)
        db.set_clip_seen(cid)
        return {"ok": True}

    @app.get("/api/clips", dependencies=[Depends(auth)])
    def clips(status: str = "new", watch_id: int | None = None, limit: int = 200, sort: str = "hot"):
        return db.list_clips(status, watch_id, max(1, min(limit, 500)), sort)

    @app.get("/api/picked", dependencies=[Depends(auth)])
    def picked(state: str = ""):
        """Picked for Content: waiting (Content has not read it), taken, done; with the counts for the tabs."""
        if state and state not in db.PICK_STATES:
            raise HTTPException(400, "state: waiting | taken | done")
        return {"videos": [{**c, "download": connector.state_of(c["id"]), "drive": connector.drive_of(c["id"])}
                           for c in db.list_picked_clips(300, state or None)],
                "counts": db.picked_counts()}

    def _clip(cid: str) -> dict:
        c = db.get_clip(cid)
        if not c:
            raise HTTPException(404, tr("Video not found"))
        return c

    @app.get("/api/clips/{cid}", dependencies=[Depends(auth)])
    def get_clip(cid: str):
        return _clip(cid)

    @app.patch("/api/clips/{cid}", dependencies=[Depends(auth)])
    def patch_clip(cid: str, body: ClipPatch):
        c = _clip(cid)
        if body.status not in ("new", "hidden") or c["status"] == "used":
            raise HTTPException(400, tr("Only videos not made yet can be hidden or shown again"))
        db.set_clip_status(cid, body.status)
        return _clip(cid)

    @app.post("/api/clips/{cid}/pick", dependencies=[Depends(auth)])
    def pick_clip(cid: str, body: PickIn | None = None):
        """Picked for Content: the connector's list_picked shows it, Content reads it with get_idea / get_video."""
        lang = (body.lang if body else None) or None
        if lang and lang not in db.LANGS:
            raise HTTPException(400, tr("lang must be fr or de"))
        if not db.get_clip(cid):
            row = (body.row if body else None) or {}
            if row.get("id") != cid or not str(row.get("url") or "").startswith(("https://", "http://")):
                raise HTTPException(404, tr("Video not found"))
            db.insert_clips([{**row, "watch_id": None, "status": "old"}])
        note = ((body.note if body else None) or "").strip()[:500] or None
        db.set_clip_picked(cid, True, note=note, lang=lang)
        if drive.enabled():  # signed in to Google Drive: the pick goes straight into the owner's Drive
            connector.start_download(cid, fetch.submit)
        return _clip(cid)

    @app.post("/api/clips/{cid}/download", dependencies=[Depends(auth)])
    def download_clip(cid: str):
        """Downloads a video and uploads it to the owner's Google Drive (or uploads it again)."""
        _clip(cid)
        if not drive.enabled():
            raise HTTPException(400, tr("Google Drive is not signed in: add the client ID and secret, then sign in in "
                                        "Settings"))
        st = connector.fetch(cid, fetch.submit)
        return {"download": st["status"], "drive": connector.drive_of(cid)}

    def _drive(fn, *args):
        try:
            return fn(*args)
        except drive.DriveError as e:
            raise HTTPException(400, str(e)) from None

    @app.get("/api/drive", dependencies=[Depends(auth)])
    def drive_status():
        return drive.status()

    @app.post("/api/drive/sign-in", dependencies=[Depends(auth)])
    def drive_sign_in():
        """Google's device flow: a code the owner enters at google.com/device with the Drive account."""
        return _drive(drive.sign_in_start)

    @app.post("/api/drive/sign-in/check", dependencies=[Depends(auth)])
    def drive_sign_in_check():
        return {"state": _drive(drive.sign_in_poll)}

    @app.post("/api/drive/sign-out", dependencies=[Depends(auth)])
    def drive_sign_out():
        drive.sign_out()
        return drive.status()

    @app.delete("/api/clips/{cid}/pick", dependencies=[Depends(auth)])
    def unpick_clip(cid: str):
        _clip(cid)
        db.set_clip_picked(cid, False)
        return _clip(cid)

    # ---------- connector for Claude ----------
    @app.get("/api/connector", dependencies=[Depends(auth)])
    def connector_status():
        return connector.status()

    @app.post("/api/connector/revoke", dependencies=[Depends(auth)])
    def connector_revoke():
        """Signs every Claude out of the connector: it has to sign in again with the password."""
        return {"signed_out": db.connector_revoke_all()}


    @app.post("/api/notify/test", dependencies=[Depends(auth)])
    def notify_test():
        """Gửi một tin thử tới webhook Slack đã lưu, để Cài đặt biết link có dùng được không."""
        try:
            notify.send(tr("Motio test message: Slack alerts are working."))
        except notify.NotifyError as e:
            raise HTTPException(400, str(e)) from e
        return {"sent": True}


    @app.get("/api/settings", dependencies=[Depends(auth)])
    def get_settings():
        return settings.public()

    @app.put("/api/settings", dependencies=[Depends(auth)])
    def put_settings(changes: dict):
        try:
            out = settings.update(changes)
            if any(k.startswith("DRIVE_") for k in changes):
                drive.reset()  # another client: the cached access token is not good any more
            return out
        except (KeyError, ValueError) as e:
            raise HTTPException(400, str(e).strip("'")) from e

    return app
