"""Engine API (JSON) cho app desktop. Chạy: uv run python -m motio engine --port 0 --token <t>

Xác thực: `Authorization: Bearer <token>`; /media nhận địa chỉ ký HMAC theo từng tệp (thẻ <video> không gửi header,
và token không bao giờ nằm trong địa chỉ). Motio tìm và
theo dõi video, project Claude "Content" lấy video đã chọn qua connector (motio/connector.py); Motio còn lồng tiếng Pháp
cả một bộ phim rồi cắt nó thành các đoạn (motio/dub.py).
"""
import hashlib
import hmac
import json
import platform
import re
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from urllib.parse import quote

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

from . import (
    __version__,
    batch,
    config,
    connector,
    db,
    douyin_feed,
    drive,
    dub,
    feeds,
    jobs,
    llm,
    market,
    optimize,
    scan,
    scan_history,
    search,
    settings,
    tiktok,
    tools,
    trending,
    trends,
    watch,
    youtube_api,
    zh,
)
from .i18n import tr

YOUTUBE_ID = re.compile(r"[A-Za-z0-9_-]{11}")
CORS_ORIGINS = ["tauri://localhost", "http://tauri.localhost", "https://tauri.localhost", "http://localhost:1420"]
SCHED_TICK = 15.0  # giây giữa hai lần bộ hẹn giờ kiểm tra lịch
FIRST_DELAY = 60.0  # lần tự kiểm tra đầu tiên: 1 phút sau khi engine khởi động


class MarketMoreIn(BaseModel):
    key: str  # a Market list, e.g. youtube:FR:0, bilibili:popular, douyin:featured


class MoreIn(BaseModel):
    watch_id: int | None = None  # one account; none = every enabled account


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
    translate: bool = True  # Douyin, Bilibili: search a keyword in Chinese (Claude Haiku), unless False
    window: int = 0  # Bilibili keyword: search the last 7 (default) or 30 days


class BatchIn(BaseModel):
    links: str = ""  # video links, one per line (or separated by spaces)
    rows: list[dict] = []  # Scan rows to download
    name: str = ""  # the batch's name: the Drive folder Motio/<name>/


class SaveIn(BaseModel):
    row: dict | None = None  # a Scan or Market row that is not stored yet


class WatchPatch(BaseModel):
    name: str | None = None
    enabled: bool | None = None


class PickIn(BaseModel):
    row: dict | None = None  # a Scan row that is not saved yet: stored (status "old") so it can be picked
    note: str | None = None  # the owner's note for Content (what to keep, the angle…); "" takes it away
    lang: str | None = None  # fr | de: the language Content makes the video in (default fr)


class ClipPatch(BaseModel):
    status: str  # new | hidden


class FindIn(BaseModel):
    what: str = "subtitles"  # or "logos"


class DubIn(BaseModel):
    link: str = ""  # a link to the film
    clip_id: str = ""  # or a video Motio found (Market, Following, Scan, Picked)
    review: bool = True  # stop after the translation, before ElevenLabs reads anything
    style: list[str] = []  # tones for the translation (dub.STYLES)


class DubRun(BaseModel):
    step: str | None = None  # from this step (dub.STEPS); default where it stopped


class PartsIn(BaseModel):
    parts: list[dict]


class SplitIn(BaseModel):
    every: float = 75  # s
    format: str = "tall"


class SuggestIn(BaseModel):
    n: int = 6
    lo: int = 62
    hi: int = 90
    format: str = "tall"


class RenderPartsIn(BaseModel):
    ids: list[str] | None = None


class OptimizeIn(BaseModel):
    link: str = ""
    links: list[str] = Field(default_factory=list)
    clip_id: str = ""
    clip_ids: list[str] = Field(default_factory=list)
    source_job_id: int | None = None
    source_job_ids: list[int] = Field(default_factory=list)
    options: dict = Field(default_factory=dict)
    preset: str = ""
    run: bool = False


class OptimizeRun(BaseModel):
    options: dict | None = None
    preset: str | None = None


class OptimizePatch(BaseModel):
    options: dict | None = None
    customName: str | None = None


class OptimizePreview(BaseModel):
    options: dict | None = None


class OptimizeBulk(BaseModel):
    job_ids: list[int]
    options: dict | None = None
    run: bool = True


MEDIA_HOURS = 6 * 3600
MEDIA_DIRS = ("dubs", "optimize")  # signed links only for dub and optimizer files


def create_app(token: str, headless: bool = False) -> FastAPI:
    if not token:
        raise ValueError("token is required")
    fetch = ThreadPoolExecutor(max_workers=1, thread_name_prefix="fetch")  # tải video được chọn cho connector
    state = {"watching": False, "last_watch": None, "last_watch_result": None, "last_trends": 0.0}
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
        """REFRESH_EVERY_MIN > 0: tự kiểm tra nguồn theo dõi theo lịch. Đổi cài đặt là có hiệu lực ngay.
        Các bảng từ khoá Trung Quốc được đọc mỗi 30 phút dù không ai xem, để có 24h … 30 ngày (trends.keep_reading)."""
        while not stop.wait(SCHED_TICK):
            now = time.time()
            if now - started >= FIRST_DELAY and now - state["last_trends"] >= trends.REST:
                state["last_trends"] = now
                threading.Thread(target=trends.keep_reading, name="trends-history", daemon=True).start()
            due = next_watch()
            if due is not None and time.time() >= due and not state["watching"]:
                _check_watches(auto=True)

    @asynccontextmanager
    async def lifespan(_app):
        dub.recover()
        optimize.recover()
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

    media_key = hashlib.sha256(b"motio-media\n" + token.encode()).digest()

    def media_sig(rel: str, exp: int) -> str:
        return hmac.new(media_key, f"{rel}\n{exp}".encode(), hashlib.sha256).hexdigest()[:40]

    def media_url(rel: str | None) -> str | None:
        """A link to one file under data/dubs for the app's <video>, which cannot send a header. It holds no token
        and lasts 6 to 12 hours; it stays the same for 6 hours, so a page that reloads its data does not restart
        the video."""
        if not rel:
            return None
        exp = (int(time.time()) // MEDIA_HOURS + 2) * MEDIA_HOURS
        return f"/media/{quote(rel)}?exp={exp}&sig={media_sig(rel, exp)}"

    def _check_watches(ids: list[int] | None = None, auto: bool = False) -> None:
        """Kiểm tra nguồn theo dõi (tất cả, hoặc `ids` vừa thêm). Lượt sau chờ lượt trước xong.
        `auto`: lượt theo lịch (nguồn đọc bằng Chrome nghỉ 3 giờ giữa hai lần đọc)."""
        with watch_lock:
            state["watching"] = True
            try:
                result = watch.check_all(ids, auto=auto)
                result.pop("fresh", None)  # danh sách id chỉ dùng trong engine, không đưa ra /api/state
                state["last_watch_result"] = result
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
            "dub": {"anthropic": bool(config.env("ANTHROPIC_API_KEY")),
                    "elevenlabs": bool(config.env("ELEVENLABS_API_KEY")), "whisper": _whisper_name(),
                    "listening": _listening()},
        }

    def _whisper_name() -> str:
        """Whisper's model as Whisper would run here (the placeholder of Settings → Dub → Whisper model)."""
        from . import asr
        return f"{asr.whisper_engine()} · {asr.model_name()}"

    def _listening() -> str:
        from . import asr
        return asr.describe()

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
            if watch.classify(body.target, body.site)["kind"] not in watch.ACCOUNT_KINDS:  # owner, 2026-12-29
                raise ValueError(tr("Following is for accounts: paste an account, channel or playlist link. "
                                    "Search keywords in Scan."))
            wid = watch.add(body.target, body.site)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        threading.Thread(target=_check_watches, args=([wid],), daemon=True).start()
        return _watch(wid)

    @app.post("/api/watches/more", dependencies=[Depends(auth)])
    def more_videos(body: MoreIn):
        """Following's endless scroll: older videos of one account (`watch_id`) or of every enabled one."""
        if body.watch_id is not None:
            _watch(body.watch_id)
        with watch_lock:  # not beside a check round: both store the same videos
            return watch.more([body.watch_id] if body.watch_id is not None else None)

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
                              country=body.country, translate=body.translate, window=body.window)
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

    @app.get("/api/scan/history", dependencies=[Depends(auth)])
    def scan_runs(site: str = ""):
        """The scans kept (newest first, without their rows), with how many each platform has."""
        return {"runs": scan_history.runs(site or None), "counts": scan_history.counts()}

    @app.get("/api/scan/history/{run_id}", dependencies=[Depends(auth)])
    def scan_run(run_id: str):
        try:
            return scan_history.get(run_id)
        except KeyError:
            raise HTTPException(404, tr("Scan not found")) from None

    @app.post("/api/scan/history/{run_id}/again", status_code=202, dependencies=[Depends(auth)])
    def scan_again(run_id: str):
        """The same scan once more: its rows then say how many views each video gained since."""
        try:
            r = scan_history.get(run_id)
        except KeyError:
            raise HTTPException(404, tr("Scan not found")) from None
        try:
            return scan.start(r["site"], r["mode"], "\n".join(r["lines"]), r.get("limit") or scan.DEFAULT_LIMIT,
                              r.get("keyword") or "", r.get("lang") or "", r.get("days") or 0,
                              country=r.get("country") or "", translate=r.get("translate"),
                              window=r.get("window") or 0)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.post("/api/translate/zh", dependencies=[Depends(auth)])
    def translate_zh(body: dict):
        """A keyword in Chinese, before a scan: shown under the search box."""
        words = [str(w) for w in (body or {}).get("words") or []][:20]
        try:
            return {"words": zh.translate(words, "zh")}
        except zh.TranslateError as e:
            raise HTTPException(400, str(e)) from e

    # ---------- trending keywords (motio/trends.py) ----------
    @app.get("/api/keywords", dependencies=[Depends(auth)])
    def trends_view(board: str = "douyin", country: str = "FR", force: bool = False, window: str = "now"):
        try:
            return trends.view(board, country, force, window=window)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.post("/api/keywords/translate", dependencies=[Depends(auth)])
    def trends_translate(board: str = "douyin", country: str = "FR", window: str = "now"):
        try:
            return trends.translate(board, country, window)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        except zh.TranslateError as e:
            raise HTTPException(400, str(e)) from e

    # ---------- bulk download, jobs, tools ----------
    downloads = ThreadPoolExecutor(max_workers=3, thread_name_prefix="batch")  # a bulk download: 3 videos at once

    @app.post("/api/batch", status_code=202, dependencies=[Depends(auth)])
    def batch_start(body: BatchIn):
        try:
            return batch.start(body.links, body.rows, body.name,
                               lambda cid, name: connector.start_download(cid, downloads.submit, name))
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.get("/api/jobs", dependencies=[Depends(auth)])
    def jobs_list(kind: str = "", status: str = ""):
        return jobs.collect(kind, status)

    @app.post("/api/jobs/download/{cid}/retry", dependencies=[Depends(auth)])
    def jobs_retry(cid: str):
        """A failed download (or Drive upload) once more."""
        _clip(cid)
        st = connector.fetch(cid, downloads.submit)
        return {"download": st["status"]}

    @app.get("/api/tools", dependencies=[Depends(auth)])
    def tools_check():
        return tools.check()

    @app.post("/api/tools/models", status_code=202, dependencies=[Depends(auth)])
    def tools_models():
        return tools.download_models()

    @app.get("/api/scan/latest", dependencies=[Depends(auth)])
    def scan_latest():
        return scan.latest()

    @app.get("/api/scan/{job_id}", dependencies=[Depends(auth)])
    def scan_get(job_id: str):
        try:
            return scan.view(job_id)
        except KeyError:
            pass
        try:  # the engine restarted since: the scan as the history kept it
            return scan_history.get(job_id)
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
                "facebook_cookies": bool(search.site_cookies("facebook.com").get("c_user")),
                "tiktok_login": tiktok.signed_in(search.site_cookies("tiktok.com"))}

    @app.get("/api/market", dependencies=[Depends(auth)])
    def market_view(country: str = "FR", category: str = "0", force: bool = False, window: str = "24h"):
        """The country's trending lists; lists older than 3 h (or all, with force) are read again in the background.
        Bilibili and TikTok show the videos of `window` (24h, 72h, 7d, 30d)."""
        try:
            return market.view(country, category, force, window=window)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.get("/api/market/rising", dependencies=[Depends(auth)])
    def market_rising(country: str = "FR", category: str = "0", force: bool = False):
        """The country's rising topics (from its lists as last read) and its rising Google searches (read once an
        hour, or now with force)."""
        try:
            return market.rising(country, category, force)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.post("/api/market/more", dependencies=[Depends(auth)])
    def market_more(body: MarketMoreIn):
        """The Market's endless scroll: the next videos of one list."""
        try:
            return market.more(body.key)
        except market.ERRORS as e:
            raise HTTPException(502, str(e)[:300]) from e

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
        note = body.note.strip()[:500] if body and body.note is not None else None  # "" takes the note away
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

    @app.get("/api/saved", dependencies=[Depends(auth)])
    def saved():
        """Saved for later: kept here, not handed to Content."""
        return db.list_saved_clips()

    @app.post("/api/clips/{cid}/save", dependencies=[Depends(auth)])
    def save_clip(cid: str, body: SaveIn | None = None):
        if not db.get_clip(cid):
            row = (body.row if body else None) or {}
            if row.get("id") != cid or not str(row.get("url") or "").startswith(("https://", "http://")):
                raise HTTPException(404, tr("Video not found"))
            db.insert_clips([{**row, "watch_id": None, "status": "old"}])
        db.set_clip_saved(cid, True)
        return _clip(cid)

    @app.delete("/api/clips/{cid}/save", dependencies=[Depends(auth)])
    def unsave_clip(cid: str):
        _clip(cid)
        db.set_clip_saved(cid, False)
        return _clip(cid)

    @app.delete("/api/clips/{cid}/pick", dependencies=[Depends(auth)])
    def unpick_clip(cid: str):
        _clip(cid)
        db.set_clip_picked(cid, False)
        return _clip(cid)

    # ---------- dubbing a film (motio/dub.py) ----------
    def _dub(did: int) -> dict:
        d = dub.get(did)
        if not d:
            raise HTTPException(404, tr("Dub not found"))
        return d

    def _call(fn, *args, **kw):
        try:
            return fn(*args, **kw)
        except LookupError as e:
            raise HTTPException(404, str(e).strip("'")) from e
        except RuntimeError as e:
            raise HTTPException(409, str(e)) from e
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    def dv(d: dict, lines: bool = False) -> dict:
        """dub.view with a signed link for each file."""
        v = dub.view(d, lines)
        v["urls"] = {k: media_url(v.get(k)) for k in ("film", "srt", "source_file", "cover")}
        v["urls"]["logo"] = _logo_url()
        v["parts"] = [{**p, "url": media_url(p.get("file")), "srt_url": media_url(p.get("srt"))} for p in v["parts"]]
        return v

    @app.get("/api/dubs", dependencies=[Depends(auth)])
    def dubs():
        return [dv(d) for d in dub.list_all()]

    @app.post("/api/dubs", status_code=201, dependencies=[Depends(auth)])
    def create_dub(body: DubIn):
        did = _call(dub.create, body.link, body.clip_id, body.review, body.style)
        return dv(_call(dub.start, did))

    def _logo_url() -> str | None:
        f = dub.logo_file()
        return media_url(f"dubs/{f.name}") + f"&v={int(f.stat().st_mtime)}" if f.is_file() else None

    # the owner's logo, one picture for every dubbed film (before /api/dubs/{did}: "logo" is not an id)
    @app.post("/api/dubs/logo", dependencies=[Depends(auth)])
    async def upload_dub_logo(logo: UploadFile = File(...)):  # noqa: B008
        data = await logo.read(dub.LOGO_UPLOAD_MAX + 1)
        _call(dub.save_logo, data)
        return {"url": _logo_url()}

    @app.delete("/api/dubs/logo", dependencies=[Depends(auth)])
    def delete_dub_logo():
        dub.delete_logo()
        return {"url": None}

    @app.get("/api/dubs/{did}", dependencies=[Depends(auth)])
    def get_dub(did: int):
        return dv(_dub(did), lines=True)

    @app.patch("/api/dubs/{did}", dependencies=[Depends(auth)])
    def edit_dub(did: int, changes: dict):
        _dub(did)
        return dv(_call(dub.edit, did, changes), lines=True)

    @app.post("/api/dubs/{did}/run", status_code=202, dependencies=[Depends(auth)])
    def run_dub(did: int, body: DubRun | None = None):
        _dub(did)
        return dv(_call(dub.start, did, (body.step if body else None) or None))

    @app.post("/api/dubs/{did}/stop", dependencies=[Depends(auth)])
    def stop_dub(did: int):
        _dub(did)
        return dv(_call(dub.stop, did))

    @app.delete("/api/dubs/{did}", dependencies=[Depends(auth)])
    def delete_dub(did: int):
        _dub(did)
        _call(dub.delete, did)
        return {"deleted": did}

    @app.put("/api/dubs/{did}/parts", dependencies=[Depends(auth)])
    def save_parts(did: int, body: PartsIn):
        _dub(did)
        return dv(_call(dub.set_parts, did, body.parts), lines=True)

    @app.post("/api/dubs/{did}/parts/split", dependencies=[Depends(auth)])
    def split_parts(did: int, body: SplitIn):
        """Parts of about `every` s, cut where a French line ends (not saved: the app shows them first)."""
        d = _dub(did)
        if not 10 <= body.every <= dub.PART_MAX:
            raise HTTPException(400, tr("Each part lasts 10 s to {n} min", n=int(dub.PART_MAX // 60)))
        spans = _call(dub.line_ends, did)
        length = float(d["meta"].get("length") or 0)
        return {"parts": [{**p, "format": body.format, "title": ""}
                          for p in dub.split_every(spans, length, body.every)][:dub.MAX_PARTS]}

    @app.post("/api/dubs/{did}/parts/suggest", dependencies=[Depends(auth)])
    def suggest_parts(did: int, body: SuggestIn):
        """Claude's picks of the best moments (not saved: the app shows them first)."""
        _dub(did)
        n = max(1, min(body.n, 20))
        lo, hi = max(10, body.lo), min(max(body.hi, body.lo + 5), int(dub.PART_MAX))
        try:
            parts = _call(dub.suggest_parts, did, n, lo, hi)
        except llm.LLMError as e:
            raise HTTPException(502, str(e)) from e
        return {"parts": [{**p, "format": body.format} for p in parts]}

    @app.post("/api/dubs/{did}/find", dependencies=[Depends(auth)])
    def find_on_dub(did: int, body: FindIn):
        """Boxes proposed over the film's old subtitles or its logo (not saved: the app shows them first)."""
        _dub(did)
        return _call(dub.suggest, did, body.what)

    @app.post("/api/dubs/{did}/parts/render", status_code=202, dependencies=[Depends(auth)])
    def render_parts(did: int, body: RenderPartsIn | None = None):
        _dub(did)
        return dv(_call(dub.queue_parts, did, body.ids if body else None), lines=True)

    @app.get("/api/voices", dependencies=[Depends(auth)])
    def voices():
        """The ElevenLabs account's voices, for the voice of each speaker."""
        from . import tts
        try:
            vs = tts.list_voices()
        except tts.TTSUnavailable as e:
            raise HTTPException(400, str(e)) from e
        except Exception as e:  # noqa: BLE001 — network, ElevenLabs down
            raise HTTPException(502, tr("Could not reach ElevenLabs: {error}", error=str(e)[:200])) from e
        return [{"voice_id": v.get("voice_id"), "name": v.get("name"), "labels": v.get("labels") or {},
                 "preview_url": v.get("preview_url")} for v in vs if v.get("voice_id")]

    # ---------- algorithm optimizer (motio/optimize.py) ----------
    def _opt(jid: int) -> dict:
        d = optimize.get(jid)
        if not d:
            raise HTTPException(404, tr("Optimizer job not found"))
        return d

    def ov(d: dict) -> dict:
        v = optimize.view(d)
        src = v.get("source") or {}
        out = v.get("output") or {}
        prev = v.get("preview") or {}
        logo = (v.get("options") or {}).get("logo") or {}
        v["urls"] = {"source": media_url(src.get("path")), "output": media_url(out.get("path")),
                     "preview": media_url(prev.get("path"))}
        v["logo_url"] = media_url(f"optimize/logos/{logo['logo_id']}") if logo.get("logo_id") else None
        return v

    @app.get("/api/optimize", dependencies=[Depends(auth)])
    def optimize_jobs():
        return [ov(d) for d in optimize.list_all()]

    @app.get("/api/optimize/presets", dependencies=[Depends(auth)])
    def optimize_presets():
        return optimize.presets_payload()

    @app.post("/api/optimize", status_code=201, dependencies=[Depends(auth)])
    def create_optimize(body: OptimizeIn):
        links = [x for x in ([body.link, *body.links]) if x and x.strip()]
        clips = [x for x in ([body.clip_id, *body.clip_ids]) if x]
        jobs = [x for x in ([body.source_job_id] if body.source_job_id is not None else []) + body.source_job_ids]
        if not links and not clips and not jobs:
            raise HTTPException(400, tr("Choose a video or paste a link"))
        ids: list[int] = []
        try:
            for x in links:
                ids.append(_call(optimize.create, link=x, options=body.options, preset=body.preset, run=body.run))
            for x in clips:
                ids.append(_call(optimize.create, clip_id=x, options=body.options, preset=body.preset, run=body.run))
            for x in jobs:
                ids.append(_call(optimize.create, source_job_id=x, options=body.options, preset=body.preset,
                                 run=body.run))
        except HTTPException:
            raise
        return {"jobs": [ov(_opt(jid)) for jid in ids]}

    @app.post("/api/optimize/upload", status_code=201, dependencies=[Depends(auth)])
    async def upload_optimize(files: list[UploadFile] = File(...), options: str = Form("{}"),  # noqa: B008
                              preset: str = Form(""), run: bool = Form(False)):  # noqa: B008
        try:
            opts = json.loads(options or "{}")
        except json.JSONDecodeError as e:
            raise HTTPException(400, str(e)) from e
        if not isinstance(opts, dict):
            raise HTTPException(400, "options must be an object")
        if not files:
            raise HTTPException(400, tr("Choose a video or paste a link"))
        ids: list[int] = []
        try:
            for f in files:
                ids.append(optimize.create_upload(f.file, f.filename or "video.mp4", opts, preset, run))
                await f.close()
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        except Exception as e:
            raise HTTPException(500, str(e)) from e
        return {"jobs": [ov(_opt(jid)) for jid in ids]}

    @app.post("/api/optimize/logo", dependencies=[Depends(auth)])
    async def upload_optimize_logo(logo: UploadFile = File(...)):  # noqa: B008
        data = await logo.read()
        try:
            item = optimize.save_logo(data, logo.filename or "")
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return {**item, "url": media_url(f"optimize/logos/{item['id']}")}

    @app.get("/api/optimize/{jid}", dependencies=[Depends(auth)])
    def get_optimize(jid: int):
        return ov(_opt(jid))

    @app.patch("/api/optimize/{jid}", dependencies=[Depends(auth)])
    def patch_optimize(jid: int, body: OptimizePatch):
        d = _opt(jid)
        if d["status"] in ("queued", "running"):
            raise HTTPException(409, tr("The video is already being optimized"))
        merged = dict(d["meta"].get("options") or {})
        if body.options:
            merged.update(body.options)
        if body.customName is not None:
            merged["customName"] = body.customName
        try:
            d = optimize.update(jid, meta={"options": optimize.normalize_options(merged)})
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return ov(d)

    @app.post("/api/optimize/{jid}/preview", dependencies=[Depends(auth)])
    def preview_optimize(jid: int, body: OptimizePreview | None = None):
        _opt(jid)
        try:
            p = _call(optimize._preview, jid, body.options if body else None)
        except LookupError as e:
            raise HTTPException(404, str(e)) from e
        except (RuntimeError, ValueError) as e:
            raise HTTPException(409 if isinstance(e, RuntimeError) else 400, str(e)) from e
        return {"preview": {**p, "url": media_url(p["path"])}}

    @app.post("/api/optimize/{jid}/run", status_code=202, dependencies=[Depends(auth)])
    def run_optimize(jid: int, body: OptimizeRun | None = None):
        _opt(jid)
        d = _call(optimize.start, jid, body.options if body else None, body.preset if body else None)
        return ov(d)

    @app.post("/api/optimize/{jid}/stop", dependencies=[Depends(auth)])
    def stop_optimize(jid: int):
        _opt(jid)
        return ov(_call(optimize.stop, jid))

    @app.delete("/api/optimize/{jid}", dependencies=[Depends(auth)])
    def delete_optimize(jid: int):
        _opt(jid)
        _call(optimize.delete, jid)
        return {"deleted": jid}

    @app.post("/api/optimize/bulk", status_code=202, dependencies=[Depends(auth)])
    def bulk_optimize(body: OptimizeBulk):
        if not body.job_ids:
            raise HTTPException(400, tr("Choose a video or paste a link"))
        ids: list[int] = []
        for jid in body.job_ids:
            _opt(jid)
            _call(optimize.start, jid, body.options, None)
            ids.append(jid)
        return {"jobs": [ov(_opt(jid)) for jid in ids]}

    @app.get("/media/{path:path}")
    def media(path: str, exp: int = 0, sig: str = ""):
        if not sig or exp < time.time() or not hmac.compare_digest(sig, media_sig(path, exp)):
            raise HTTPException(404, tr("File not found"))
        root = config.DATA.resolve()
        f = (root / path).resolve()
        if not f.is_relative_to(root) or f == root or f.relative_to(root).parts[0] not in MEDIA_DIRS \
                or f.suffix.lower() not in (".mp4", ".srt", ".png", ".jpg", ".jpeg", ".webp", ".m4a", ".wav", ".webm",
                                             ".mkv", ".mov", ".m4v", ".ts", ".avi", ".flv", ".3gp") \
                or not f.is_file():
            raise HTTPException(404, tr("File not found"))
        return FileResponse(f, headers={"Cache-Control": "private, no-store"})


    # ---------- connector for Claude ----------
    @app.get("/api/connector", dependencies=[Depends(auth)])
    def connector_status():
        return connector.status()

    @app.post("/api/connector/revoke", dependencies=[Depends(auth)])
    def connector_revoke():
        """Signs every Claude out of the connector: it has to sign in again with the password."""
        return {"signed_out": db.connector_revoke_all()}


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
