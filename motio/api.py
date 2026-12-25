"""Engine API (JSON) cho app desktop. Chạy: uv run python -m motio engine --port 0 --token <t>

Xác thực: `Authorization: Bearer <token>`; `?token=` chỉ nhận cho /media và luồng SSE (EventSource,
<video> không gửi được header).
"""
import asyncio
import json
import mimetypes
import platform
import re
import secrets
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager

import httpx
from fastapi import Depends, FastAPI, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from . import (
    __version__,
    aiclips,
    asr,
    automake,
    channels,
    clipper,
    config,
    creator,
    db,
    delogo,
    douyin_feed,
    drive,
    dub,
    edit,
    effects,
    feeds,
    frames,
    images,
    kuaishou_feed,
    listing,
    llm,
    localfile,
    logos,
    masks,
    newsnow,
    notify,
    pipeline,
    postiz,
    scan,
    search,
    settings,
    shots,
    skill_sets,
    skills,
    studio,
    toolbox,
    topic,
    trending,
    tts,
    usage,
    video_templates,
    watch,
    weibo_feed,
)
from .i18n import tr

CORS_ORIGINS = ["tauri://localhost", "http://tauri.localhost", "https://tauri.localhost", "http://localhost:1420"]
FINAL = ("done", "failed", "review")  # SSE dừng: xong, lỗi, hoặc chờ duyệt
SCHED_TICK = 15.0  # giây giữa hai lần bộ hẹn giờ kiểm tra lịch cập nhật tin
FIRST_DELAY = 60.0  # lần tự cập nhật đầu tiên: 1 phút sau khi engine khởi động
PROJECT_FIELDS = ("id", "trend_id", "mode", "title", "status", "step", "pct", "meta", "created_at", "updated_at")


class ProduceIn(BaseModel):
    links: list[str] = []  # link video dán tay (Douyin, X, …), luôn được dùng
    links_only: bool = False  # chỉ dùng các link này, không tự tìm
    channel: int | None = None  # hồ sơ kênh: None = kênh mặc định (nếu có), 0 = không dùng kênh
    template: str | None = None  # mẫu video (video_templates.py): None = mẫu mặc định của kênh, "none" = không dùng mẫu


class TopicIn(BaseModel):
    topic: str = ""  # chủ đề tự do, mọi ngôn ngữ; bỏ trống = chỉ dùng link
    links: list[str] = []
    links_only: bool = False
    duration: int = 80  # 70 | 80 | 90 giây
    channel: int | None = None  # như ProduceIn
    template: str | None = None  # mẫu video (video_templates.py): None = mẫu mặc định của kênh, "none" = không dùng mẫu


class AiIn(BaseModel):
    topic: str  # chủ đề của video AI (mọi ngôn ngữ)
    duration: int = 80  # 70 | 80 | 90 giây
    channel: int | None = None  # như ProduceIn
    clips: int | None = None  # số cảnh thành clip AI cho video này (0–6); None = theo hồ sơ kênh
    review_shots: bool = False  # dừng sau khi làm ảnh để duyệt / làm lại từng ảnh trước khi đọc giọng và dựng
    cast: str = ""  # nhân vật riêng của video này, mỗi dòng "Tên: ngoại hình" (tiếng Anh, hư cấu), thêm vào cast kênh
    same_face: bool = True  # làm ảnh cảnh từ ảnh chân dung tham chiếu của từng nhân vật (cùng mặt)
    template: str | None = None  # mẫu video (video_templates.py): None = mẫu mặc định của kênh, "none" = không dùng mẫu


class StudioIn(BaseModel):
    topic: str  # chủ đề của video Studio (mọi ngôn ngữ)
    duration: int = 80  # 70 | 80 | 90 giây
    style: str = ""  # id kiểu (studio.catalog); trống = Claude chọn
    channel: int | None = None  # như ProduceIn
    template: str | None = None  # như AiIn


class DubIn(BaseModel):
    link: str  # video cần lồng tiếng (Douyin, Bilibili, YouTube…)
    start: float | None = None  # đoạn lồng tiếng (giây); bỏ trống = tự chọn (cả video nếu ≤ 88 s)
    end: float | None = None
    whole: bool = False  # lồng cả video: bỏ qua start / end, không giới hạn 62–90 s
    channel: int | None = None  # như ProduceIn
    template: str | None = None  # mẫu video (video_templates.py): None = mẫu mặc định của kênh, "none" = không dùng mẫu


class ClipAnalyzeIn(BaseModel):
    link: str  # video dài cần cắt highlight
    count: int = clipper.DEFAULT_CLIPS  # số khoảnh khắc Claude đề xuất
    auto: bool = False  # Claude tự chọn: tạo luôn dự án cho mọi khoảnh khắc đề xuất
    channel: int | None = None  # như ProduceIn (chỉ khi auto)
    template: str | None = None  # mẫu video (video_templates.py): None = mẫu mặc định của kênh, "none" = không dùng mẫu


class ClipExportIn(BaseModel):
    link: str
    clips: list  # [{start, end, hook, crop: {fit, x: [[giây, tâm 0..1]]}, captions}], xem clipper.clean_clip
    duration: float | None = None  # độ dài nguồn (để kiểm tra mốc cuối)
    channel: int | None = None
    template: str | None = None  # mẫu video (video_templates.py): None = mẫu mặc định của kênh, "none" = không dùng mẫu


class ClipTrackIn(BaseModel):
    start: float | None = None
    end: float | None = None


class ClipEditIn(BaseModel):
    start: float | None = None
    end: float | None = None
    hook: str | None = None  # "" = không chữ hook
    crop: dict | None = None
    captions: str | None = None  # off | fr | source


class SourceVolumeIn(BaseModel):
    volume: float  # 0 (silent) .. 1 (as recorded): the source video's own sound under the French voice


class MasksIn(BaseModel):
    # one entry per source, in meta.sources order: {boxes: [{box: [x, y, w, h], logo: id | null}], keep: [x, y, w, h] |
    # null}, fractions of the source frame (see masks.clean)
    sources: list


class EffectsIn(BaseModel):
    # one entry per source, in meta.sources order (one for an AI video): {mirror, color: name | null}
    sources: list


class ClipDubIn(BaseModel):
    channel: int | None = None
    whole: bool = False  # lồng cả video (xem DubIn)
    start: float | None = None  # đoạn lồng tiếng (xem DubIn)
    end: float | None = None
    template: str | None = None  # mẫu video (video_templates.py): None = mẫu mặc định của kênh, "none" = không dùng mẫu


class DubPatch(BaseModel):
    """Chỉ các trường gửi lên mới đổi. blur: [x, y, w, h] theo tỉ lệ khung, null = tắt làm mờ. voices: {nhãn người
    nói: id giọng ElevenLabs}, id rỗng = để Motio tự chọn."""
    start: float | None = None
    end: float | None = None
    whole: bool | None = None  # đổi giữa lồng cả video và lồng một đoạn
    blur: list[float] | None = None
    voices: dict[str, str] | None = None


class TrendPatch(BaseModel):
    hidden: bool  # ẩn khỏi Trending (chỉ tin chưa làm); False = hiện lại


class WatchIn(BaseModel):
    target: str  # link kênh / playlist YouTube, không gian Bilibili, hoặc từ khoá tìm
    site: str = "youtube"  # nơi tìm khi `target` là từ khoá: youtube | bilibili


class ScanIn(BaseModel):
    site: str  # youtube | bilibili | douyin | kuaishou | weibo
    mode: str  # account | keyword | hashtag
    text: str  # one to ten lines: links, ids, hashtags or keywords
    limit: int = scan.DEFAULT_LIMIT
    keyword: str = ""  # optional: keep only the videos whose title holds every word


class WatchPatch(BaseModel):
    name: str | None = None
    enabled: bool | None = None


class ClipPatch(BaseModel):
    status: str  # new | hidden


class ClipProduceIn(BaseModel):
    duration: int = 80
    links_only: bool | None = None  # None = tìm thêm video ngoài video này (mặc định)
    channel: int | None = None  # như ProduceIn
    mute_voice: bool = True  # tắt hẳn tiếng gốc của nguồn (giọng tiếng Trung) dưới giọng đọc Pháp
    topic: str | None = None  # chủ đề chủ đã sửa; None = tiêu đề của video, "" = chỉ dùng link
    template: str | None = None  # mẫu video (video_templates.py): None = mẫu mặc định của kênh, "none" = không dùng mẫu


class ScriptIn(BaseModel):
    title_fr: str
    lines: list[dict]  # [{text, clips: [{src, start, end}]}]; clips giữ nguyên từ GET, dòng mới không cần
    description: str = ""
    hashtags: list[str] = []
    style: str = ""  # video AI: phong cách ảnh chung; dòng của video AI có thêm image, motion, seed


class LinksIn(BaseModel):
    links: list[str]


class RetryIn(BaseModel):
    start: str | None = None  # search | download | transcribe | script | voice | render; None = từ bước lỗi


class DelogoFrameIn(BaseModel):
    at: float | None = None  # giây; bỏ trống = 10 % độ dài video


class DelogoRunIn(BaseModel):
    boxes: list[dict]  # [{x, y, w, h}] theo pixel của khung hình
    rights: str | None = None  # optional existing-client declaration: owned | licensed
    scope: str | None = None  # nguồn dự án: used (mặc định); file tải lên: all (mặc định) | range (start–end, giây)
    start: float | None = None
    end: float | None = None


class TemplateIn(BaseModel):
    name: str
    note: str = ""
    look: dict = {}  # see motio/looks.py; missing or wrong values fall back to the classic look
    voice_id: str = ""  # empty = the channel's / Settings' voice
    duration: int | None = None  # 70 | 80 | 90, None = leave the length to the form
    src_volume: float | None = None  # level of the source's own sound, None = leave it


class LookPreviewIn(BaseModel):
    look: dict = {}


class TemplateImportIn(BaseModel):
    json_text: str


class TemplateSaveIn(BaseModel):
    name: str


class ProjectTemplateIn(BaseModel):
    key: str | None = None  # None = back to the classic look


class ChannelIn(BaseModel):
    name: str
    template: str = ""  # mẫu video mặc định của kênh (key, xem video_templates.py); rỗng = kiểu cổ điển
    badge: str = ""  # nhãn đỏ trên tiêu đề video, rỗng = không nhãn
    style: str = ""  # ghi chú giọng văn thêm vào prompt kịch bản
    glossary: str = ""  # bảng thuật ngữ (tên riêng, từ chuyên môn) cho kịch bản và bản dịch lồng tiếng
    voice_id: str = ""  # giọng ElevenLabs, rỗng = theo Cài đặt
    dub_voices: list[str] = []  # giọng thêm cho các người nói khác trong bản lồng tiếng (tối đa 3)
    duration: int = 80  # độ dài mặc định cho video tin nóng
    hashtags: list[str] = []
    gate_script: bool = True  # dừng chờ duyệt kịch bản
    gate_video: bool = True  # dừng chờ duyệt video cuối
    postiz: list[str] = []  # id kênh Postiz để gửi khi video được duyệt
    send_mode: str = "draft"  # draft | schedule | now
    send_times: list[str] = []  # giờ đăng "HH:MM" (giờ máy chạy engine) khi send_mode = schedule
    wide_postiz: list[str] = []  # trong `postiz`: kênh nhận bản 16:9 (có thì dựng thêm bản 16:9)
    auto_score: int = 0  # tự làm video khi tin hot đạt điểm này sau lượt tự cập nhật; 0 = tắt
    auto_daily: int = 2  # tối đa số video tự làm mỗi ngày cho kênh này
    ai_clips: int = 0  # video AI: số cảnh thành clip AI (fal H3 Max) mỗi video; 0 = chỉ ảnh chuyển động
    series: str = ""  # video AI: tiền đề + luật của loạt phim; mỗi tập mới viết tiếp các tập trước của kênh
    cast: str = ""  # video AI: nhân vật cố định, mỗi dòng "Tên: ngoại hình" (tiếng Anh, nhân vật hư cấu)
    ai_note: bool = True  # bài đăng có dòng "Voix off générée par IA." (cờ AI của nền tảng luôn bật)
    default: bool = False


class ApproveIn(BaseModel):
    send: bool = True  # duyệt video: gửi sang Postiz theo kênh; False = chỉ duyệt


class ShotApproveIn(BaseModel):
    approved: bool = True  # False = bỏ duyệt


class ShotRedoIn(BaseModel):
    prompt: str | None = None  # prompt ảnh mới; bỏ trống = giữ prompt, đổi hạt giống


class FaceRedoIn(BaseModel):
    look: str | None = None  # ngoại hình mới của nhân vật; bỏ trống = giữ, đổi hạt giống


class SkillSwitchIn(BaseModel):
    id: str  # one skill, or a whole group
    on: bool


class SkillAddIn(BaseModel):
    source: str = ""  # owner/name, a GitHub link, or a folder on the engine's machine
    all: bool = False  # every reference set whose licence allows paid videos


class SkillUpdateIn(BaseModel):
    slug: str | None = None  # None: every installed set


class PublishIn(BaseModel):
    channels: list[str]
    mode: str = "draft"  # draft | schedule | now
    date: str | None = None  # ISO 8601 có múi giờ, bắt buộc khi mode=schedule
    version: str = "vertical"  # vertical (9:16) | wide (bản 16:9 nếu kênh đã dựng)


def _log_tail(log: str, n: int = 30) -> list[str]:
    return (log or "").rstrip("\n").split("\n")[-n:] if log else []


_ERROR_LINE = re.compile(r"^\d\d:\d\d:\d\d (?:ERROR|LỖI): (.*)$")


def _last_error(log: str | None) -> str | None:
    """The message of the last ERROR line of a project's log (the app shows it on a failed project's card)."""
    for ln in reversed((log or "").splitlines()):
        m = _ERROR_LINE.match(ln)
        if m:
            return m.group(1)[:200]
    return None


def _project_out(p: dict, full: bool = False) -> dict:
    out = {k: p.get(k) for k in PROJECT_FIELDS}
    if p.get("status") == "failed":
        out["error"] = _last_error(p.get("log"))
    if full:
        out["log"] = p.get("log") or ""
        out["folder"] = str(config.PROJECTS / str(p["id"]))
        out["trend"] = db.get_trend(p["trend_id"]) if p.get("trend_id") else None
        out["retry"] = {"auto": pipeline.resume_point(p["id"]), "steps": pipeline.available_steps(p["id"])}
        out["has_script"] = (config.PROJECTS / str(p["id"]) / "script.json").exists()
        out["dub"] = dub.view(p)
        out["clip"] = clipper.view(p)
        out["ai"] = creator.view(p)
        out["studio"] = studio.view(p)
        out["source_sound"] = pipeline.source_sound(p)
        out["masks"] = masks.view(p)
        out["effects"] = effects.view(p)
        out["template"] = video_templates.view(p)
        out["usage"] = usage.for_project(p["id"])
    return out


# The app only streams what the engine made or the owner added: projects, tool jobs, cached sources and logos. Never the
# database, `.env`, models or whatever else sits in the data folder.
MEDIA_DIRS = ("projects", "tools", "cache", "logos")


def voice_ready() -> bool:
    return tts.provider() is not None


def create_app(token: str, headless: bool = False) -> FastAPI:
    if not token:
        raise ValueError("token is required")
    jobs = ThreadPoolExecutor(max_workers=1, thread_name_prefix="produce")  # một video mỗi lúc
    tools = ThreadPoolExecutor(max_workers=1, thread_name_prefix="delogo")  # xoá logo (lâu) không chặn việc làm video
    fetch = ThreadPoolExecutor(max_workers=1, thread_name_prefix="fetch")  # tải video lẻ: không chờ việc nặng
    state = {"refreshing": False, "last_refresh": None, "last_result": None,
             "watching": False, "last_watch": None, "last_watch_result": None, "last_auto": None}
    refresh_lock = threading.Lock()
    watch_lock = threading.Lock()
    started = time.time()
    stop = threading.Event()

    def next_refresh() -> float | None:
        every = config.refresh_every_min()
        if not every:
            return None
        return state["last_refresh"] + every * 60 if state["last_refresh"] else started + FIRST_DELAY

    def next_watch() -> float | None:
        """Nguồn theo dõi được kiểm tra cùng nhịp REFRESH_EVERY_MIN với tin hot."""
        every = config.refresh_every_min()
        if not every:
            return None
        return state["last_watch"] + every * 60 if state["last_watch"] else started + FIRST_DELAY

    def scheduler() -> None:
        """REFRESH_EVERY_MIN > 0: tự cập nhật tin và nguồn theo dõi theo lịch. Đổi cài đặt là có hiệu lực ngay."""
        while not stop.wait(SCHED_TICK):
            due = next_refresh()
            if due is not None and time.time() >= due and not state["refreshing"]:
                _refresh(auto=True)
            due = next_watch()
            if due is not None and time.time() >= due and not state["watching"]:
                _check_watches()
                _automake()  # video mới vừa được chấm điểm: kênh bật tự làm từ video mới làm luôn

    @asynccontextmanager
    async def lifespan(_app):
        stale = db.fail_stale()
        if stale:
            print(f"motio: marked unfinished projects as failed {stale}", file=sys.stderr)
        toolbox.recover()
        threading.Thread(target=scheduler, name="refresh-scheduler", daemon=True).start()
        yield
        stop.set()
        jobs.shutdown(wait=False, cancel_futures=True)
        delogo.stop_all()  # FFmpeg + mô hình dừng ở khung hình kế tiếp, engine thoát được ngay
        tools.shutdown(wait=False, cancel_futures=True)
        fetch.shutdown(wait=False, cancel_futures=True)

    app = FastAPI(title="Motio engine", version=__version__, lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_methods=["*"],
                       allow_headers=["Authorization", "Content-Type"])

    def _check(value: str | None) -> None:
        if not value or not secrets.compare_digest(value.encode(), token.encode()):
            raise HTTPException(401, tr("Missing or invalid token"))

    def auth(request: Request) -> None:
        h = request.headers.get("authorization", "")
        _check(h[7:] if h.lower().startswith("bearer ") else None)

    def auth_or_query(request: Request, token_q: str | None = Query(None, alias="token")) -> None:
        h = request.headers.get("authorization", "")
        _check(h[7:] if h.lower().startswith("bearer ") else token_q)

    def _run_job(fn, pid: int) -> None:
        try:
            fn(pid)
        except Exception as e:  # pipeline đã ghi lỗi vào dự án; chỉ log ra stderr
            print(f"motio: project #{pid} failed: {e}", file=sys.stderr)

    def _refresh(auto: bool = False) -> None:
        """Cập nhật tin. auto (lượt theo lịch): xong thì tự làm các tin đạt điểm của hồ sơ kênh."""
        if not refresh_lock.acquire(blocking=False):
            return
        state["refreshing"] = True
        try:
            state["last_result"] = newsnow.refresh() if config.news_topics() else None  # news off: nothing to fetch
        except Exception as e:
            state["last_result"] = {"error": str(e)[:300]}
        finally:
            state["refreshing"] = False
            state["last_refresh"] = time.time()
            refresh_lock.release()
        if auto:
            _automake()

    def _automake() -> None:
        try:
            made = []
            for pid, _kind, _item, _ch in automake.make():
                jobs.submit(_run_job, pipeline.produce, pid)
                made.append(pid)
            if made:
                state["last_auto"] = {"at": time.time(), "projects": made}
        except Exception as e:  # không để lỗi tự làm dừng bộ hẹn giờ
            print(f"motio: auto-make failed: {e}", file=sys.stderr)

    def _check_watches(ids: list[int] | None = None) -> None:
        """Kiểm tra nguồn theo dõi (tất cả, hoặc `ids` vừa thêm). Lượt sau chờ lượt trước xong."""
        with watch_lock:
            state["watching"] = True
            try:
                state["last_watch_result"] = watch.check_all(ids)
            except Exception as e:
                state["last_watch_result"] = {"error": str(e)[:300]}
            finally:
                state["watching"] = False
                if ids is None:
                    state["last_watch"] = time.time()

    # ---------- hệ thống ----------
    @app.get("/api/health", dependencies=[Depends(auth)])
    def health():
        return {
            "version": __version__,
            "platform": {"system": platform.system(), "machine": platform.machine(),
                         "python": platform.python_version()},
            "headless": headless,
            "providers": {
                "llm": {"provider": "anthropic", "model": llm.model_for(), "fast_model": llm.model_for(light=True),
                        "key": bool((config.env("ANTHROPIC_API_KEY") or "").strip())},
                "tts": tts.provider(),
                "asr": {"engine": asr.engine_name(), "model": asr.model_name()},
            },
            "ffmpeg": config.find("ffmpeg"),
            "ffprobe": config.find("ffprobe"),
            "js_runtime": next(iter(config.js_runtimes().values()), {}).get("path"),
            "postiz": postiz.configured(),
            "data_dir": str(config.DATA),
            "disk": config.disk(),
        }

    @app.get("/api/stats", dependencies=[Depends(auth)])
    def stats():
        """Trang Stats: chi phí ElevenLabs ước lượng (tháng này, 30 ngày, theo kênh), số video, ngân sách."""
        return usage.summary()

    @app.get("/api/state", dependencies=[Depends(auth)])
    def get_state():
        return {**state, "busy": any(p["status"] in ("queued", "running") for p in db.list_projects(20)),
                "refresh_every_min": config.refresh_every_min(), "next_refresh": next_refresh(),
                "next_watch": next_watch(), "news_topics": config.news_topics()}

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
                     ] + [{"key": "kuaishou_featured", "target": kuaishou_feed.FEATURED, "name": kuaishou_feed.NAMES[
                    kuaishou_feed.FEATURED], "site": "kuaishou"},
                     {"key": "douyin_hot", "target": douyin_feed.HOT, "name": douyin_feed.NAMES[douyin_feed.HOT],
                      "site": "douyin"},
                     {"key": "douyin_featured", "target": douyin_feed.FEATURED,
                      "name": douyin_feed.NAMES[douyin_feed.FEATURED], "site": "douyin"},
                     {"key": "douyin_feed", "target": douyin_feed.FEED, "name": douyin_feed.NAMES[douyin_feed.FEED],
                      "site": "douyin"},
                     {"key": "weibo_hot", "target": weibo_feed.HOT, "name": weibo_feed.NAMES[weibo_feed.HOT],
                      "site": "weibo"}
                     ] + [{"key": target.replace(":", "_"), "target": target, "name": feeds.name(target),
                           "site": feeds.site(target)} for target in feeds.TARGETS]

    # ---------- tin hot ----------
    @app.get("/api/trends", dependencies=[Depends(auth)])
    def trends(hours: float = 24, source: str | None = None, limit: int = 100):
        """Tin hot (không gồm tin đã ẩn); tin đã làm kèm `project_id` của dự án mới nhất."""
        rows = [t for t in db.list_trends(hours=hours, limit=limit + 200, source=source or None)
                if t.get("status") != listing.HIDDEN][:limit]
        made = listing.trend_projects([t["id"] for t in rows if t.get("status") == "used"])
        return [{**t, "source_name": newsnow.SOURCE_NAMES.get(t["source"], t["source"]),
                 "project_id": made.get(t["id"])} for t in rows]

    @app.patch("/api/trends/{tid}", dependencies=[Depends(auth)])
    def patch_trend(tid: str, body: TrendPatch):
        if not listing.set_trend_hidden(tid, body.hidden):
            raise HTTPException(404, tr("Trend not found"))
        return {"id": tid, "hidden": body.hidden}

    @app.post("/api/trends/refresh", status_code=202, dependencies=[Depends(auth)])
    def refresh():
        started = not state["refreshing"]
        if started:
            threading.Thread(target=_refresh, daemon=True).start()
        return {"started": started}

    def _links(raw: list[str]) -> list[str]:
        try:
            return search.clean_links(raw)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    def _channel_for(channel: int | None) -> dict | None:
        try:
            return channels.pick(channel)
        except LookupError as e:
            raise HTTPException(400, str(e)) from e

    def _preflight() -> None:
        """Stop before a project exists when a key every video needs is missing: without this the job downloads and
        transcribes for minutes and only then fails at the script or the voice."""
        if not (config.env("ANTHROPIC_API_KEY") or "").strip():
            raise HTTPException(409, tr("No Anthropic API key: add ANTHROPIC_API_KEY in Settings"))
        if not voice_ready():
            raise HTTPException(409, tr("No voice: add ELEVENLABS_API_KEY or GEMINI_API_KEY in Settings"))

    @app.post("/api/trends/{tid}/produce", status_code=202, dependencies=[Depends(auth)])
    def produce(tid: str, body: ProduceIn | None = None):
        t = db.get_trend(tid)
        if not t:
            raise HTTPException(404, tr("Trend not found"))
        links = _links(body.links) if body else []
        if body and body.links_only and not links:
            raise HTTPException(400, tr("“Use only these links” needs at least one link"))
        ch = _channel_for(body.channel if body else None)
        _preflight()
        pid = db.create_project(tid, t["title_fr"] or t["title_zh"])
        channels.attach(pid, ch, news=True, template=body.template if body else None)
        if links:
            db.update_project(pid, log=tr("Pasted source links: {n}", n=len(links)),
                              meta={"links": links, "links_only": bool(body.links_only)})
        jobs.submit(_run_job, pipeline.produce, pid)
        return {"project_id": pid}

    # ---------- nguồn theo dõi, video mới ----------
    def _watch(wid: int) -> dict:
        w = db.get_watch(wid)
        if not w:
            raise HTTPException(404, tr("Source not found"))
        return w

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
        started = not state["watching"]
        if started:
            state["watching"] = True  # để lần gọi kế tiếp thấy ngay, trước khi luồng chạy
            threading.Thread(target=_check_watches, daemon=True).start()
        return {"started": started}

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
            return scan.start(body.site, body.mode, body.text, body.limit, body.keyword)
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

    @app.get("/api/clips", dependencies=[Depends(auth)])
    def clips(status: str = "new", watch_id: int | None = None, limit: int = 200):
        return db.list_clips(status, watch_id, limit)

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

    @app.post("/api/clips/{cid}/produce", status_code=202, dependencies=[Depends(auth)])
    def produce_clip(cid: str, body: ClipProduceIn | None = None):
        """Video giải thích từ một video mới (dự án chủ đề: link của video + tiêu đề làm chủ đề)."""
        _clip(cid)
        body = body or ClipProduceIn()
        ch = _channel_for(body.channel)
        _preflight()
        try:
            pid = watch.produce(cid, body.duration, body.links_only, body.mute_voice, body.topic)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        channels.attach(pid, ch, template=body.template)
        jobs.submit(_run_job, pipeline.produce, pid)
        return {"project_id": pid}

    @app.post("/api/clips/{cid}/dub", status_code=202, dependencies=[Depends(auth)])
    def dub_clip(cid: str, body: ClipDubIn | None = None):
        """Bản lồng tiếng Pháp của một video mới."""
        _clip(cid)
        ch = _channel_for(body.channel if body else None)
        _preflight()
        try:
            pid = dub.from_clip(cid, whole=bool(body and body.whole), start=body and body.start, end=body and body.end)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        channels.attach(pid, ch, template=body.template if body else None)
        jobs.submit(_run_job, pipeline.produce, pid)
        return {"project_id": pid}

    # ---------- dự án ----------
    @app.get("/api/projects", dependencies=[Depends(auth)])
    def projects(limit: int = 50, before: int | None = None, channel: int | None = None, mode: str | None = None,
                 status: str | None = None, q: str | None = None):
        """Dự án mới nhất trước. `before` = id của dự án cuối trang trước (tải thêm); `channel` 0 = không kênh;
        `q` tìm theo tiêu đề hoặc #id."""
        return [_project_out(p) for p in listing.projects(limit, before, channel, mode, status, q)]

    @app.get("/api/projects/counts", dependencies=[Depends(auth)])
    def project_counts():
        """Số dự án theo trạng thái (huy hiệu "cần bạn" trên thanh bên); `failed` = lỗi trong 7 ngày qua."""
        return listing.counts()

    def _get(pid: int) -> dict:
        p = db.get_project(pid)
        if not p:
            raise HTTPException(404, tr("Project not found"))
        return p

    @app.get("/api/projects/{pid}", dependencies=[Depends(auth)])
    def project(pid: int):
        return _project_out(_get(pid), full=True)

    @app.post("/api/projects", status_code=202, dependencies=[Depends(auth)])
    def create_topic(body: TopicIn):
        """Video giải thích từ một chủ đề tự do và / hoặc link video (Douyin, Bilibili, Facebook, YouTube…)."""
        ch = _channel_for(body.channel)
        _preflight()
        try:
            pid = topic.create(body.topic, body.links, body.links_only, body.duration)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        channels.attach(pid, ch, template=body.template)
        jobs.submit(_run_job, pipeline.produce, pid)
        return {"project_id": pid}

    @app.post("/api/ai", status_code=202, dependencies=[Depends(auth)])
    def create_ai(body: AiIn):
        """Video làm hoàn toàn bằng ảnh AI từ một chủ đề: Claude viết lời và prompt từng cảnh, nhà cung cấp ảnh
        (Cài đặt) làm ảnh, rồi đọc và dựng với chuyển động chậm."""
        ch = _channel_for(body.channel)
        _preflight()
        try:
            if body.clips is None and aiclips.limit({"meta": {}}, ch):
                aiclips.check_ready()  # the channel's clips need the key too: say so before the project exists
            pid = creator.create(body.topic, body.duration, body.clips, body.review_shots, body.cast, body.same_face)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        channels.attach(pid, ch, template=body.template)
        jobs.submit(_run_job, pipeline.produce, pid)
        return {"project_id": pid}

    @app.get("/api/studio/styles", dependencies=[Depends(auth)])
    def studio_styles():
        """The 132 Studio styles (id, collection, palette, best for, preview) and whether Node + a browser are ready."""
        ready, why = studio.ready()
        styles = [{**x, "preview": studio.preview(x["id"]) is not None} for x in studio.catalog()]
        return {"collections": studio.collections(), "styles": styles, "ready": ready, "why": why}

    @app.get("/api/studio/styles/{style_id}/preview", dependencies=[Depends(auth_or_query)])
    def studio_preview(style_id: str):
        f = studio.preview(style_id)
        if not f:
            raise HTTPException(404, tr("File not found"))
        return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})

    @app.post("/api/studio", status_code=202, dependencies=[Depends(auth)])
    def create_studio(body: StudioIn):
        """Video drawn in code (Canvas / WebGL page in one of the Studio styles): Claude writes the narration, the
        voice times it, Claude adapts the style's page to it, headless Chrome plays it frame by frame."""
        ch = _channel_for(body.channel)
        _preflight()
        ready, why = studio.ready()
        if not ready:
            raise HTTPException(409, why)
        try:
            pid = studio.create(body.topic, body.duration, body.style)
        except (ValueError, KeyError) as e:
            raise HTTPException(400, str(e)) from e
        channels.attach(pid, ch, template=body.template)
        jobs.submit(_run_job, pipeline.produce, pid)
        return {"project_id": pid}

    @app.post("/api/dubs", status_code=202, dependencies=[Depends(auth)])
    def create_dub(body: DubIn):
        """Lồng tiếng Pháp cho một video: dịch từng câu, giữ nhạc nền gốc, làm mờ phụ đề cũ."""
        ch = _channel_for(body.channel)
        _preflight()
        try:
            pid = dub.create(body.link, body.start, body.end, whole=body.whole)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        channels.attach(pid, ch, template=body.template)
        jobs.submit(_run_job, pipeline.produce, pid)
        return {"project_id": pid}

    @app.put("/api/projects/{pid}/dub", dependencies=[Depends(auth)])
    def put_dub(pid: int, body: DubPatch):
        """Đổi đoạn lồng tiếng / giọng từng người nói / khung làm mờ. Trả rerun: bước nên chạy lại (script, voice,
        render) hoặc null, app gọi /retry với bước đó."""
        p = _get(pid)
        if p["status"] in ("queued", "running"):
            raise HTTPException(409, tr("Project is running"))
        try:
            rerun = dub.update(pid, body.model_dump(exclude_unset=True))
        except LookupError as e:
            raise HTTPException(404, str(e)) from e
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        if rerun and rerun not in pipeline.available_steps(pid):
            rerun = pipeline.resume_point(pid)
        return {"project": _project_out(_get(pid), full=True), "rerun": rerun}

    def _need_claude() -> None:
        if not (config.env("ANTHROPIC_API_KEY") or "").strip():
            raise HTTPException(409, tr("No Anthropic API key: add ANTHROPIC_API_KEY in Settings"))

    def _export_clips(link: str, clips: list[dict], ch: dict | None, duration: float | None = None,
                      template: str | None = None):
        """Một dự án cho mỗi clip, xếp hàng làm lần lượt (mỗi lúc một video)."""
        ids = clipper.export(link, clips, duration)
        for pid in ids:
            channels.attach(pid, ch, template=template)
            jobs.submit(_run_job, pipeline.produce, pid)
        return ids

    @app.post("/api/clipper/analyze", status_code=202, dependencies=[Depends(auth)])
    def clipper_analyze(body: ClipAnalyzeIn):
        """Phân tích một video dài (tải, bóc lời, Claude đề xuất khoảnh khắc). auto: tạo luôn dự án cho từng cái;
        không thì app đọc kết quả (GET /api/clipper/{id}) để người dùng tự chọn trong Clip Studio."""
        ch = _channel_for(body.channel)
        _need_claude()
        then = (lambda link, found: _export_clips(link, found, ch, template=body.template)) if body.auto else None
        try:
            return clipper.start(body.link, body.count, then)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.get("/api/clipper/{job_id}", dependencies=[Depends(auth)])
    def clipper_get(job_id: str):
        try:
            return clipper.job_view(job_id)
        except KeyError:
            raise HTTPException(404, tr("Clip analysis not found")) from None

    @app.post("/api/clipper/{job_id}/track", dependencies=[Depends(auth)])
    def clipper_track(job_id: str, body: ClipTrackIn):
        """Khung crop bám mặt cho một đoạn của video đã phân tích: {crop, found}. Không lưu gì."""
        try:
            return clipper.track_job(job_id, body.start, body.end)
        except KeyError:
            raise HTTPException(404, tr("Clip analysis not found")) from None
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.post("/api/clipper/export", status_code=202, dependencies=[Depends(auth)])
    def clipper_export(body: ClipExportIn):
        """Các clip người dùng đã chọn thành dự án (mỗi clip 15–90 s)."""
        ch = _channel_for(body.channel)
        _need_claude()
        try:
            return {"project_ids": _export_clips(body.link, body.clips, ch, body.duration, body.template)}
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.post("/api/projects/{pid}/clip/track", dependencies=[Depends(auth)])
    def track_clip(pid: int, body: ClipTrackIn | None = None):
        """Khung crop bám mặt cho đoạn của dự án clip (đoạn đã lưu, hoặc start / end chưa lưu): {crop, found}."""
        body = body or ClipTrackIn()
        try:
            return clipper.track_project(pid, body.start, body.end)
        except LookupError as e:
            raise HTTPException(404, str(e)) from e
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.put("/api/projects/{pid}/clip", dependencies=[Depends(auth)])
    def put_clip(pid: int, body: ClipEditIn):
        """Đổi đoạn / hook / khung crop / phụ đề của dự án clip. rerun: bước nên chạy lại (script / voice = dựng)."""
        p = _get(pid)
        if p["status"] in ("queued", "running"):
            raise HTTPException(409, tr("Project is running"))
        try:
            rerun = clipper.update(pid, body.model_dump(exclude_unset=True))
        except LookupError as e:
            raise HTTPException(404, str(e)) from e
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        if rerun and rerun not in pipeline.available_steps(pid):
            rerun = pipeline.resume_point(pid)
        return {"project": _project_out(_get(pid), full=True), "rerun": rerun}

    @app.put("/api/projects/{pid}/source-volume", dependencies=[Depends(auth)])
    def put_source_volume(pid: int, body: SourceVolumeIn):
        """Set how loud the source video's own sound is under the French voice. When the voice is already made, the
        video is rendered again with it (no new voice); `queued` says whether that was started."""
        p = _get(pid)
        if p["status"] in ("queued", "running"):
            raise HTTPException(409, tr("Project is running"))
        if pipeline.source_sound(p) is None:
            raise HTTPException(400, tr("This video has no source sound to turn up or down"))
        pipeline.set_source_volume(pid, body.volume)
        return {"project": _project_out(_get(pid), full=True), "queued": _rerender_kept_voice(pid)}

    @app.put("/api/projects/{pid}/masks", dependencies=[Depends(auth)])
    def put_masks(pid: int, body: MasksIn):
        """Set the blur boxes the user drew on each source (burned-in text, a fixed watermark). When the voice is
        already made and a box changed, the video is rendered again with it (no new voice); `queued` says so."""
        p = _get(pid)
        if p["status"] in ("queued", "running"):
            raise HTTPException(409, tr("Project is running"))
        try:
            changed = masks.update(pid, body.sources)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        queued = changed and _rerender_kept_voice(pid)
        return {"project": _project_out(_get(pid), full=True), "queued": queued}

    @app.put("/api/projects/{pid}/effects", dependencies=[Depends(auth)])
    def put_effects(pid: int, body: EffectsIn):
        """Set the mirror / colour filter of each source. When the voice is already made and an effect changed,
        the video is rendered again with it (no new voice)."""
        p = _get(pid)
        if p["status"] in ("queued", "running"):
            raise HTTPException(409, tr("Project is running"))
        try:
            changed = effects.update(pid, body.sources)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        queued = changed and _rerender_kept_voice(pid)
        return {"project": _project_out(_get(pid), full=True), "queued": queued}

    def _rerender_kept_voice(pid: int) -> bool:
        """Queue the render step again with the saved voice, when there is one."""
        if "render" not in pipeline.available_steps(pid):
            return False
        db.update_project(pid, status="queued", step=tr("Queued to rerun: {step}", step=tr("Render")),
                          pct=0, log=tr("Queued to rerun from step {step}", step=tr("Render")))
        jobs.submit(_run_job, lambda i: pipeline.resume(i, "render"), pid)
        return True

    @app.delete("/api/projects/{pid}", dependencies=[Depends(auth)])
    def delete_project(pid: int):
        """Xoá dự án và thư mục của nó (video, giọng, phụ đề, bài đăng). Bài đã gửi Postiz vẫn ở Postiz."""
        _get(pid)
        try:
            edit.delete(pid)
        except (edit.Busy, OSError) as e:
            raise HTTPException(409, str(e)) from e
        return {"deleted": pid}

    @app.get("/api/projects/{pid}/script", dependencies=[Depends(auth)])
    def get_script(pid: int):
        _get(pid)
        try:
            return edit.script_view(pid)
        except FileNotFoundError as e:
            raise HTTPException(404, str(e)) from e
        except ValueError as e:
            raise HTTPException(409, str(e)) from e

    @app.put("/api/projects/{pid}/script", dependencies=[Depends(auth)])
    def put_script(pid: int, body: ScriptIn):
        """Lưu kịch bản đã sửa; dựng lại bằng POST /retry {"start": "voice"}."""
        _get(pid)
        try:
            return edit.save_script(pid, body.model_dump())
        except edit.Busy as e:
            raise HTTPException(409, str(e)) from e
        except FileNotFoundError as e:
            raise HTTPException(404, str(e)) from e
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.post("/api/projects/{pid}/scenes/{index}/redo", dependencies=[Depends(auth)])
    def redo_scene(pid: int, index: int):
        """Video AI: xin ảnh mới cho một cảnh; dựng lại bằng POST /retry {"start": "render"} để làm ảnh đó."""
        _get(pid)
        try:
            return edit.reroll_picture(pid, index)
        except edit.Busy as e:
            raise HTTPException(409, str(e)) from e
        except FileNotFoundError as e:
            raise HTTPException(404, str(e)) from e
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    def _shots(call):
        """Run a picture-review action, turning its errors into HTTP errors."""
        try:
            return call()
        except shots.NotWaiting as e:
            raise HTTPException(409, str(e)) from e
        except LookupError as e:
            raise HTTPException(404, str(e)) from e
        except FileNotFoundError as e:
            raise HTTPException(404, str(e)) from e
        except (ValueError, images.ImageError) as e:
            raise HTTPException(400, str(e)) from e

    def _continue_shots(pid: int) -> None:
        _shots(lambda: shots.check_continue(pid))
        db.update_project(pid, status="queued", step=tr("Queued for voice and render"), pct=0,
                          log=tr("Pictures approved"), meta={"review": None})
        jobs.submit(_run_job, lambda i: pipeline.produce(i, start="voice"), pid)

    @app.get("/api/projects/{pid}/shots", dependencies=[Depends(auth)])
    def shots_view(pid: int):
        """Video AI: mỗi cảnh một ảnh (prompt, hạt giống, ảnh, trạng thái duyệt) cho màn duyệt ảnh."""
        _get(pid)
        return _shots(lambda: shots.view(pid))

    @app.post("/api/projects/{pid}/shots/{index}/redo", dependencies=[Depends(auth)])
    def shots_redo(pid: int, index: int, body: ShotRedoIn | None = None):
        """Làm lại đúng ảnh này ngay (hạt giống mới, hoặc prompt mới) và trả lại màn duyệt ảnh."""
        _get(pid)
        return _shots(lambda: shots.redo(pid, index, body.prompt if body else None))

    @app.post("/api/projects/{pid}/shots/faces/{index}/redo", dependencies=[Depends(auth)])
    def shots_redo_face(pid: int, index: int, body: FaceRedoIn | None = None):
        """Làm lại ảnh chân dung tham chiếu của một nhân vật ngay (hạt giống mới, hoặc ngoại hình mới); các cảnh có
        nhân vật đó cần ảnh mới (nút "Làm lại ảnh lỗi")."""
        return _shots(lambda: shots.redo_face(pid, index, body.look if body else None))

    @app.post("/api/projects/{pid}/shots/{index}/approve", dependencies=[Depends(auth)])
    def shots_approve(pid: int, index: int, body: ShotApproveIn | None = None):
        _get(pid)
        return _shots(lambda: shots.approve(pid, index, body.approved if body else True))

    @app.post("/api/projects/{pid}/shots/approve-all", dependencies=[Depends(auth)])
    def shots_approve_all(pid: int, body: ShotApproveIn | None = None):
        _get(pid)
        return _shots(lambda: shots.approve_all(pid, body.approved if body else True))

    @app.post("/api/projects/{pid}/shots/redo-failed", status_code=202, dependencies=[Depends(auth)])
    def shots_redo_failed(pid: int):
        """Làm lại các ảnh bị lỗi hoặc còn thiếu (ảnh đã làm được giữ nguyên), rồi dừng chờ duyệt lại."""
        _get(pid)
        _shots(lambda: shots.check_remake(pid))
        db.update_project(pid, status="queued", step=tr("Queued to make the pictures"), pct=0,
                          log=tr("Making the failed and missing pictures again"), meta={"review": None})
        jobs.submit(_run_job, lambda i: pipeline.produce(i, start="voice"), pid)
        return {"project_id": pid}

    @app.post("/api/projects/{pid}/shots/continue", status_code=202, dependencies=[Depends(auth)])
    def shots_continue(pid: int):
        """Mọi ảnh đã duyệt: đọc giọng và dựng."""
        _get(pid)
        _continue_shots(pid)
        return {"project_id": pid}

    @app.post("/api/projects/{pid}/rerender", status_code=202, dependencies=[Depends(auth)])
    def rerender(pid: int):
        p = _get(pid)
        if p["status"] in ("queued", "running"):
            raise HTTPException(409, tr("Project is running"))
        if not (config.PROJECTS / str(pid) / "script.json").exists():
            raise HTTPException(409, tr("Project has no script (script.json) to re-render"))
        db.update_project(pid, status="queued", step=tr("Queued for re-render"), pct=0, log=tr("Queued for re-render"))
        jobs.submit(_run_job, pipeline.rerender, pid)
        return {"project_id": pid}

    @app.post("/api/projects/{pid}/retry", status_code=202, dependencies=[Depends(auth)])
    def retry(pid: int, body: RetryIn | None = None):
        p = _get(pid)
        if p["status"] in ("queued", "running"):
            raise HTTPException(409, tr("Project is running"))
        _preflight()
        asked = body.start if body else None  # None = chạy tiếp từ bước bị lỗi, giữ kết quả đã có
        start = asked or pipeline.resume_point(pid)
        if start not in pipeline.STEPS:
            raise HTTPException(400, tr("Invalid step: {step}", step=start))
        label = tr(pipeline.STEP_LABELS[start])
        if start not in pipeline.available_steps(pid):
            raise HTTPException(409, tr("Not enough data to rerun from step {step}", step=label))
        db.update_project(pid, status="queued", step=tr("Queued to rerun: {step}", step=label), pct=0,
                          log=tr("Queued to rerun from step {step}", step=label))
        jobs.submit(_run_job, lambda i: pipeline.resume(i, asked), pid)
        return {"project_id": pid, "start": start}

    @app.post("/api/uploads", status_code=201, dependencies=[Depends(auth)])
    def upload_video(file: UploadFile):
        """A video file the user already has, kept as a source: answers the `file:` link to paste where links go."""
        try:
            return localfile.save(file.filename or "", file.file)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        except (RuntimeError, OSError) as e:
            raise HTTPException(500, str(e)[:500]) from e

    @app.post("/api/projects/{pid}/links", status_code=202, dependencies=[Depends(auth)])
    def add_links(pid: int, body: LinksIn):
        """Thêm link nguồn rồi chạy lại từ bước tải video (hoặc tìm nguồn nếu dự án chưa tới đó)."""
        p = _get(pid)
        if p["status"] in ("queued", "running"):
            raise HTTPException(409, tr("Project is running"))
        links = _links(body.links)
        if not links:
            raise HTTPException(400, tr("No links given"))
        start = pipeline.add_links(pid, links)
        label = tr(pipeline.STEP_LABELS[start])
        db.update_project(pid, status="queued", step=tr("Queued to rerun: {step}", step=label), pct=0,
                          log=tr("Queued to rerun from step {step}", step=label))
        jobs.submit(_run_job, lambda i: pipeline.resume(i, start), pid)
        return {"project_id": pid, "start": start}

    @app.post("/api/projects/{pid}/approve", status_code=202, dependencies=[Depends(auth)])
    def approve(pid: int, body: ApproveIn | None = None):
        """Duyệt dự án đang chờ: kịch bản → đọc giọng và dựng; video → gửi Postiz theo kênh (send=False: không gửi)."""
        p = _get(pid)
        review = p["meta"].get("review")
        if p["status"] != "review" or review not in pipeline.REVIEW_STEPS:
            raise HTTPException(409, tr("Project is not awaiting approval"))
        if review == "script":
            db.update_project(pid, status="queued", step=tr("Queued for voice and render"), pct=0,
                              log=tr("Script approved"),
                              meta={"review": None})
            jobs.submit(_run_job, lambda i: pipeline.produce(i, start="voice"), pid)
        elif review == shots.REVIEW:  # duyệt chung = duyệt mọi ảnh đã làm rồi tiếp tục (app dùng /shots/continue)
            _shots(lambda: shots.approve_all(pid))
            _continue_shots(pid)
        else:
            send = body.send if body else True
            db.update_project(pid, status="running", step=tr("Send to Postiz") if send else tr("Done"), pct=100)
            threading.Thread(target=_run_job, args=(lambda i: pipeline.approve_video(i, send), pid),
                             daemon=True).start()  # tải video lên Postiz không chờ hàng đợi làm video
        return {"project_id": pid, "review": review}

    @app.get("/api/projects/{pid}/events", dependencies=[Depends(auth_or_query)])
    async def events(pid: int, request: Request):
        _get(pid)

        async def stream():
            last = None
            while True:
                if await request.is_disconnected():
                    return
                p = db.get_project(pid)
                if not p:  # dự án vừa bị xoá
                    return
                snap = {"status": p["status"], "step": p["step"], "pct": p["pct"],
                        "log_tail": _log_tail(p["log"]), "updated_at": p["updated_at"]}
                if snap != last:
                    last = snap
                    yield f"data: {json.dumps(snap, ensure_ascii=False)}\n\n"
                    if p["status"] in FINAL:
                        yield "event: end\ndata: {}\n\n"
                        return
                else:
                    yield ": ping\n\n"
                await asyncio.sleep(1)

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    # ---------- kênh (hồ sơ đăng) ----------
    def _channel_data(body: ChannelIn) -> dict:
        return body.model_dump(exclude={"default"})

    @app.get("/api/channels", dependencies=[Depends(auth)])
    def list_channels():
        return channels.listing()

    @app.post("/api/channels", status_code=201, dependencies=[Depends(auth)])
    def create_channel(body: ChannelIn):
        try:
            return channels.create(_channel_data(body), body.default)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.put("/api/channels/{cid}", dependencies=[Depends(auth)])
    def update_channel(cid: int, body: ChannelIn):
        try:
            return channels.update(cid, _channel_data(body), body.default)
        except LookupError as e:
            raise HTTPException(404, str(e)) from e
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.delete("/api/channels/{cid}", dependencies=[Depends(auth)])
    def delete_channel(cid: int):
        """Xoá hồ sơ; dự án đã gắn với nó chạy tiếp như không có kênh."""
        if not db.get_channel(cid):
            raise HTTPException(404, tr("Channel not found"))
        db.delete_channel(cid)
        return {"deleted": cid}

    # ---------- mẫu video ----------
    def _tpl(call, *args):
        try:
            return call(*args)
        except LookupError as e:
            raise HTTPException(404, str(e)) from e
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.get("/api/templates", dependencies=[Depends(auth)])
    def list_templates():
        """Built-in and the owner's templates, each with its look and the /media path of its preview picture."""
        return video_templates.listing()

    @app.post("/api/templates", status_code=201, dependencies=[Depends(auth)])
    def create_template(body: TemplateIn):
        return _tpl(video_templates.create, body.model_dump())

    @app.post("/api/templates/import", status_code=201, dependencies=[Depends(auth)])
    def import_template(body: TemplateImportIn):
        return _tpl(video_templates.import_json, body.json_text)

    @app.post("/api/templates/preview", dependencies=[Depends(auth)])
    def preview_look(body: LookPreviewIn):
        """A look drawn on the sample frame (the editor's live preview); nothing is saved."""
        return {"preview": video_templates.preview(body.look)}

    @app.put("/api/templates/{key}", dependencies=[Depends(auth)])
    def update_template(key: str, body: TemplateIn):
        return _tpl(video_templates.update, key, body.model_dump())

    @app.delete("/api/templates/{key}", dependencies=[Depends(auth)])
    def delete_template(key: str):
        _tpl(video_templates.delete, key)
        return {"deleted": key}

    @app.get("/api/templates/{key}/export", dependencies=[Depends(auth)])
    def export_template(key: str):
        return _tpl(video_templates.export, key)

    @app.put("/api/projects/{pid}/template", dependencies=[Depends(auth)])
    def put_project_template(pid: int, body: ProjectTemplateIn):
        """Put a template (or, with `key` null, the classic look) on a project. When the voice is already made, the
        video is rendered again with it (no new voice); `queued` says whether that was started."""
        p = _get(pid)
        if p["status"] in ("queued", "running"):
            raise HTTPException(409, tr("Project is running"))
        if body.key:
            _tpl(video_templates.apply, pid, body.key)
        else:
            video_templates.clear(pid)
        return {"project": _project_out(_get(pid), full=True), "queued": _rerender_kept_voice(pid)}

    @app.post("/api/projects/{pid}/template/save", status_code=201, dependencies=[Depends(auth)])
    def save_project_template(pid: int, body: TemplateSaveIn):
        """Keep the way this project looks (look, voice, source sound) as a template of the owner's."""
        _get(pid)
        return _tpl(video_templates.from_project, pid, body.name)

    # ---------- đăng bài qua Postiz ----------
    def _need_postiz() -> None:
        if not postiz.configured():
            raise HTTPException(409, tr("Postiz is not configured (POSTIZ_URL, POSTIZ_API_KEY)"))

    @app.get("/api/postiz/channels", dependencies=[Depends(auth)])
    def postiz_channels():
        _need_postiz()
        try:
            return postiz.channels()
        except (postiz.PostizError, httpx.HTTPError) as e:
            raise HTTPException(502, tr("Postiz error: {error}", error=str(e)[:300])) from e

    @app.post("/api/projects/{pid}/publish", dependencies=[Depends(auth)])
    def publish(pid: int, body: PublishIn):
        p = _get(pid)
        if body.version not in postiz.VERSIONS:
            raise HTTPException(400, tr("version must be one of {choices}", choices=", ".join(postiz.VERSIONS)))
        if p["status"] != "done" or not postiz.project_video(p["meta"], body.version):
            raise HTTPException(409, tr("Project has no 16:9 copy yet") if body.version == "wide"
                                else tr("Project has no finished video yet"))
        _need_postiz()
        try:
            return postiz.publish_project(pid, body.channels, body.mode, body.date, version=body.version)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        except (postiz.PostizError, httpx.HTTPError) as e:
            raise HTTPException(502, tr("Postiz error: {error}", error=str(e)[:300])) from e

    @app.post("/api/projects/{pid}/resend", dependencies=[Depends(auth)])
    def resend(pid: int):
        """Gửi lại video đã xong sang Postiz đúng như kênh của dự án cài đặt (chế độ, giờ đăng, bản 16:9)."""
        p = _get(pid)
        ch = channels.for_project(p)
        if p["status"] != "done" or not p["meta"].get("video"):
            raise HTTPException(409, tr("Project has no finished video yet"))
        if not ch or not ch["postiz"]:
            raise HTTPException(409, tr("This project's channel has no Postiz channel to send to"))
        _need_postiz()
        try:
            ok = pipeline.send_to_postiz(pid, ch)
        finally:
            db.update_project(pid, status="done", step=tr("Done"), pct=100)
        return {"sent": ok, "error": None if ok else db.get_project(pid)["meta"].get("send_error")}

    # ---------- thông báo Slack ----------
    @app.post("/api/notify/test", dependencies=[Depends(auth)])
    def notify_test():
        """Gửi một tin thử tới webhook Slack đã lưu, để Cài đặt biết link có dùng được không."""
        try:
            notify.send(tr("Motio test message: Slack alerts are working."))
        except notify.NotifyError as e:
            raise HTTPException(400, str(e)) from e
        return {"sent": True}

    # ---------- Google Drive (kho chính) ----------
    def _drive(fn, *args):
        try:
            return fn(*args)
        except drive.DriveError as e:
            raise HTTPException(400, str(e)) from e

    @app.get("/api/drive", dependencies=[Depends(auth)])
    def drive_status():
        return drive.status()

    @app.post("/api/drive/sign-in", dependencies=[Depends(auth)])
    def drive_sign_in():
        """Bước 1: Google trả mã; người dùng nhập mã ở google.com/device bằng tài khoản Drive của mình."""
        return _drive(drive.sign_in_start)

    @app.post("/api/drive/sign-in/check", dependencies=[Depends(auth)])
    def drive_sign_in_check():
        """Bước 2 (app hỏi mỗi vài giây): pending | ok | denied | expired."""
        return {"state": _drive(drive.sign_in_poll)}

    @app.post("/api/drive/sign-out", dependencies=[Depends(auth)])
    def drive_sign_out():
        drive.sign_out()
        return drive.status()

    @app.post("/api/drive/sync", dependencies=[Depends(auth)], status_code=202)
    def drive_sync():
        """Đưa ngay mọi thứ có thể đưa lên Drive (dự án xong, video nguồn không ai dùng) rồi dọn bản trên máy."""
        if not drive.enabled():
            raise HTTPException(400, tr("Google Drive is switched off or not signed in"))
        return {"started": drive.start_sync()}

    # ---------- xoá logo (video người dùng chọn) ----------
    def _dl(fn, *args):
        try:
            return fn(*args)
        except delogo.NotFound as e:
            raise HTTPException(404, str(e)) from e
        except delogo.Busy as e:
            raise HTTPException(409, str(e)) from e
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        except (RuntimeError, OSError) as e:
            raise HTTPException(500, str(e)[:500]) from e

    def _bg(fn) -> None:
        try:
            fn()
        except Exception as e:  # lỗi đã ghi vào trạng thái job
            print(f"motio: logo removal failed: {e}", file=sys.stderr)

    @app.get("/api/delogo/uploads", dependencies=[Depends(auth)])
    def delogo_uploads():
        return delogo.list_uploads()

    @app.post("/api/delogo/uploads", status_code=201, dependencies=[Depends(auth)])
    def delogo_upload(file: UploadFile):
        key = _dl(delogo.save_upload, file.filename or "", file.file)
        return _dl(delogo.frame, key)

    @app.get("/api/delogo/targets/{key}", dependencies=[Depends(auth)])
    def delogo_view(key: str):
        return _dl(delogo.view, key)

    @app.post("/api/delogo/targets/{key}/frame", dependencies=[Depends(auth)])
    def delogo_frame(key: str, body: DelogoFrameIn | None = None):
        return _dl(delogo.frame, key, body.at if body else None)

    @app.post("/api/delogo/targets/{key}/detect", dependencies=[Depends(auth)])
    def delogo_detect(key: str):
        return _dl(delogo.detect, key)

    @app.post("/api/delogo/targets/{key}/run", status_code=202, dependencies=[Depends(auth)])
    def delogo_run(key: str, body: DelogoRunIn):
        span = (body.start or 0.0, body.end or 0.0) if body.scope == "range" else None
        return _dl(delogo.start, key, body.boxes, body.rights, lambda fn: tools.submit(_bg, fn), body.scope, span)

    @app.post("/api/delogo/targets/{key}/cancel", dependencies=[Depends(auth)])
    def delogo_cancel(key: str):
        return _dl(delogo.cancel, key)

    @app.delete("/api/delogo/targets/{key}/result", dependencies=[Depends(auth)])
    def delogo_restore(key: str):
        return _dl(delogo.restore, key)

    @app.delete("/api/delogo/targets/{key}", dependencies=[Depends(auth)])
    def delogo_delete(key: str):
        _dl(delogo.delete_upload, key)
        return {"deleted": key}

    # ---------- công cụ lẻ: tải, bóc lời, dịch phụ đề, đọc, ghi phụ đề ----------
    def _tb(fn, *args):
        try:
            return fn(*args)
        except toolbox.NotFound as e:
            raise HTTPException(404, str(e)) from e
        except (toolbox.Busy, tts.TTSUnavailable) as e:
            raise HTTPException(409, str(e)) from e
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        except (RuntimeError, OSError) as e:
            raise HTTPException(500, str(e)[:500]) from e

    def _tool_bg(fn) -> None:
        try:
            fn()
        except Exception as e:  # lỗi đã ghi vào job
            print(f"motio: tool job failed: {e}", file=sys.stderr)

    @app.get("/api/tools/jobs", dependencies=[Depends(auth)])
    def tool_jobs():
        return toolbox.list_jobs()

    @app.get("/api/tools/jobs/{job_id}", dependencies=[Depends(auth)])
    def tool_job(job_id: str):
        return _tb(toolbox.get, job_id)

    @app.post("/api/tools/jobs/{job_id}/cancel", dependencies=[Depends(auth)])
    def tool_cancel(job_id: str):
        return _tb(toolbox.cancel, job_id)

    @app.delete("/api/tools/jobs/{job_id}", dependencies=[Depends(auth)])
    def tool_delete(job_id: str):
        _tb(toolbox.delete, job_id)
        return {"deleted": job_id}

    @app.post("/api/tools/{kind}", status_code=202, dependencies=[Depends(auth)])
    def tool_start(kind: str, url: str = Form(""), text: str = Form(""), voice: str = Form(""),
                   language: str = Form(""), height: int = Form(0), size: str = Form(""),
                   channel: int | None = Form(None), file_job: str = Form(""), subs_job: str = Form(""),
                   file: UploadFile | None = None, subs: UploadFile | None = None):
        """Multipart: các ô chữ tuỳ công cụ, file tải lên (`file`: video / âm thanh, `subs`: .srt / .vtt) hoặc
        `file_job` / `subs_job` = kết quả của một job đã xong."""
        pool = fetch if kind == "download" else tools
        params = {"url": url, "text": text, "voice": voice, "language": language, "height": height,
                  "size": size, "channel": channel, "file_job": file_job, "subs_job": subs_job}
        files = {k: (f.filename or "", f.file) for k, f in (("file", file), ("subs", subs)) if f and f.filename}
        return _tb(toolbox.start, kind, params, files, lambda fn: pool.submit(_tool_bg, fn))

    # ---------- giọng, cài đặt ----------
    @app.get("/api/voices", dependencies=[Depends(auth)])
    def voices(provider: str = ""):
        """Voices of the provider in use, or of `provider` (Settings shows both before anything is saved). Gemini's
        30 voices are a fixed list and need no key; ElevenLabs asks its account."""
        who = provider if provider in tts.PROVIDERS else tts.provider()
        if who not in tts.PROVIDERS:
            raise HTTPException(409, tr("ELEVENLABS_API_KEY is not set") if config.env("TTS_PROVIDER") != "gemini"
                                else tr("GEMINI_API_KEY is not set"))
        if who == "elevenlabs" and not config.env("ELEVENLABS_API_KEY"):
            raise HTTPException(409, tr("ELEVENLABS_API_KEY is not set"))
        try:
            vs = tts.voices_of(who)
        except Exception as e:
            raise HTTPException(502, tr("ElevenLabs error: {error}", error=str(e)[:200])) from e
        return [{"id": v["voice_id"], "name": v.get("name", v["voice_id"]), "labels": v.get("labels") or {},
                 "preview_url": v.get("preview_url")} for v in vs]

    @app.get("/api/logos", dependencies=[Depends(auth)])
    def get_logos():
        return logos.list_all()

    @app.post("/api/logos", status_code=201, dependencies=[Depends(auth)])
    def add_logo(file: UploadFile):
        """One of the owner's logos, to cover a box drawn on a source (Settings → Logos)."""
        try:
            return logos.add(file.filename or "", file.file)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.delete("/api/logos/{lid}", dependencies=[Depends(auth)])
    def delete_logo(lid: str):
        """Boxes that used this logo are only blurred from the next render on."""
        try:
            logos.remove(lid)
        except LookupError as e:
            raise HTTPException(404, str(e)) from e
        return {"deleted": lid}

    @app.get("/api/skills", dependencies=[Depends(auth)])
    def get_skills():
        """The skills on the engine's machine, the reference sets it can install, and the downloads under way."""
        return {**skills.overview(), **skill_sets.overview()}

    @app.get("/api/skills/read", dependencies=[Depends(auth)])
    def read_skill(id: str):
        try:
            return skills.show(id)
        except LookupError as e:
            raise HTTPException(404, str(e)) from e

    @app.put("/api/skills", dependencies=[Depends(auth)])
    def switch_skill(b: SkillSwitchIn):
        """Turn a skill or a group on or off for Motio; Claude Code's own settings stay as they are."""
        try:
            skills.switch(b.id, b.on)
        except LookupError as e:
            raise HTTPException(404, str(e)) from e
        return get_skills()

    @app.post("/api/skills", status_code=202, dependencies=[Depends(auth)])
    def add_skills(b: SkillAddIn):
        """Install from GitHub in the background (`jobs` in GET /api/skills), or use a folder where it is."""
        try:
            if b.all:
                skill_sets.start_all()
            elif skills.is_folder(b.source):
                skills.add_folder(b.source)
            else:
                skill_sets.start(b.source)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return get_skills()

    @app.post("/api/skills/update", status_code=202, dependencies=[Depends(auth)])
    def update_skills(b: SkillUpdateIn):
        try:
            if b.slug is None:
                skill_sets.update_all()
            else:
                skill_sets.update(b.slug)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        except LookupError as e:
            raise HTTPException(404, str(e)) from e
        return get_skills()

    @app.post("/api/skills/upload", status_code=201, dependencies=[Depends(auth)])
    def upload_skills(file: UploadFile):
        """A .zip or .skill archive, or one SKILL.md."""
        try:
            skill_sets.add_file(file.filename or "", file.file)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return get_skills()

    @app.delete("/api/skills/{gid}", dependencies=[Depends(auth)])
    def delete_skills(gid: str):
        """Delete an installed set, or stop using an added folder (its files stay). What Claude Code installed is only
        read here, so it can be switched off but not deleted."""
        kind, _, slug = gid.partition(":")
        try:
            if kind == "set":
                skill_sets.remove(slug)
            elif kind == "folder":
                skills.forget(gid)
            else:
                raise HTTPException(400, tr(
                    "Claude Code installed these skills: turn them off here, or remove them there"))
        except LookupError as e:
            raise HTTPException(404, str(e)) from e
        return get_skills()

    @app.get("/api/settings", dependencies=[Depends(auth)])
    def get_settings():
        return settings.public()

    @app.put("/api/settings", dependencies=[Depends(auth)])
    def put_settings(changes: dict):
        try:
            return settings.update(changes)
        except (KeyError, ValueError) as e:
            raise HTTPException(400, str(e).strip("'")) from e

    # ---------- file ----------
    @app.get("/api/projects/{pid}/frame", dependencies=[Depends(auth_or_query)])
    def project_frame(pid: int, t: float = 0.0, w: int = 160):
        """A still of the finished video at `t` seconds (the timeline's pictures); an <img> asks for it, so the token
        may come in the query like /media."""
        if not db.get_project(pid):
            raise HTTPException(404, tr("Project not found"))
        try:
            f = frames.frame(pid, t, w)
        except FileNotFoundError:
            raise HTTPException(404, tr("File not found")) from None
        except (ValueError, subprocess.TimeoutExpired) as e:
            raise HTTPException(422, str(e)) from None
        return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})

    @app.get("/media/{path:path}", dependencies=[Depends(auth_or_query)])
    def media(path: str, request: Request):
        root = config.DATA.resolve()
        f = (root / path).resolve()
        cookies = search.cookie_file()  # cookie đăng nhập: không phục vụ dù đặt trong thư mục dữ liệu
        if (not f.is_relative_to(root) or f.name == settings.path().name
                or f.relative_to(root).parts[0] not in MEDIA_DIRS or f.name.startswith(".env")
                or (cookies and f == cookies.resolve())):
            raise HTTPException(404, tr("File not found"))
        if not f.is_file():  # moved to Google Drive: play it from there
            stream = drive.open_stream(f.relative_to(root).as_posix(), request.headers.get("range"))
            if not stream:
                raise HTTPException(404, tr("File not found"))
            code, headers, body = stream
            kind = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
            return StreamingResponse(body, status_code=code, headers=headers, media_type=kind)
        return FileResponse(f)

    return app
