"""Algorithm optimizer: the multi-layer re-encode pipeline of POIIKY's Xuong Video 2.6.8.

The original page (``/api/remix`` in POIIKY) runs one FFmpeg pass that changes the picture, the sound, the container
metadata and the encoder fingerprint, then optionally shuffles the timeline, overlays a logo or text and writes a
new file.  This module ports that pipeline to Motio: one SQLite row per job, one folder per job, a single worker so
an old machine never runs several heavy encoders at once, a 4-second preview with the exact same video graph, and
batch selection through independent jobs.

The port deliberately keeps the guards that POIIKY added after measuring blur on real clips:

* a platform only runs its own geometric warps; cross-platform warps are dropped;
* the noise budget is two filters and the temporal-blend budget is one;
* the default ``max-sharp`` mode does not upscale or pad the picture;
* an encoder is never forced to write odd dimensions or a non-yuv420p frame.

Some POIIKY audio flags were disabled in its source because their old filter chains broke AAC.  This port keeps the
safe versions instead: equalizers, compression and phase all-pass filters, with an automatic no-audio retry if a
specific FFmpeg build still rejects the chain.
"""
import json
import queue
import random
import re
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any, BinaryIO

from . import config, db
from .i18n import tr
from .optimize_presets import PRESETS

STEPS = ("source", "render")
STATUSES = ("draft", "queued", "running", "done", "failed", "stopped")
MAX_LOG = 40
PREVIEW_SECONDS = 4.0
MAX_LOGO_BYTES = 8 * 1024 * 1024
LOGO_EXTS = (".png", ".jpg", ".jpeg", ".webp")

DEFAULTS: dict[str, Any] = {
    "skipInitialSeconds": 0,
    "mirrorFlip": False,
    "randomEraseShuffle": False,
    "blurEdges": False,
    "colorBoost": False,
    "filmNoise": False,
    "randomTilt": False,
    "vignette": False,
    "strobeBar": False,
    "randomCrop": False,
    "halfSplitSpeed": False,
    "rgbShift": False,
    "glitchSlices": False,
    "lumaSharpen": False,
    "lensDistort": False,
    "pixelate": False,
    "scanLines": False,
    "hueShift": False,
    "frameStyle": "none",
    "frameColor": "#0a0f1f",
    "speedFactor": 1.0,
    "audioPitch": "none",
    "splitTone": "none",
    "shakeIntensity": 0.0,
    "audioLowpass": False,
    "audioHighpass": False,
    "audioBassBoost": False,
    "audioReverb": False,
    "muteOriginal": False,
    "audioChorus": False,
    "antiFlagMode": "none",
    "aspectRatio": "keep",
    "outputQuality": "balanced",
    "platform": "",
    "sharpnessMode": "max-sharp",
    "allowUpscale": False,
    "ensureMinDuration": False,
    "stripMetadata": False,
    "randomTrimEdges": False,
    "tweakResolution": False,
    "changeFPS": False,
    "silentPadding": False,
    "reEncodeCodec": False,
    "audioNormalize": False,
    "subtleZoom": False,
    "colorJitter": False,
    "geqPerFrameNoise": False,
    "gopRandomize": False,
    "invisibleBorder": False,
    "spectrogramDistort": False,
    "temporalShift": False,
    "tiktokDCTScramble": False,
    "tiktokPixelShift": False,
    "tiktokFormantShift": False,
    "tiktokStereoDelay": False,
    "tiktokMicroSpeedramp": False,
    "tiktokGrainTexture": False,
    "ytWaveformMorph": False,
    "ytColorChannelSwap": False,
    "ytSceneReAnchor": False,
    "ytSubHarmonicInject": False,
    "ytFrameBlend": False,
    "ytAudioPhaseInvert": False,
    "fbAudibleMagicDesync": False,
    "fbLuminanceGradient": False,
    "fbCrossPlatformSig": False,
    "fbHarmonicDistort": False,
    "fbEdgeReshape": False,
    "fbAudioMicroStutter": False,
    "igCNNEmbedShift": False,
    "igTemporalShuffle": False,
    "igAudioSilkScrub": False,
    "igMotionTexture": False,
    "igOriginalitySpoofing": False,
    "igColorEmbedBreak": False,
    "customName": "",
    "logo": None,
    "text_wm": [],
}

BOOL_KEYS = {
    k for k, v in DEFAULTS.items() if isinstance(v, bool)
}
ENUMS = {
    "frameStyle": ("none", "glow", "solid"),
    "audioPitch": ("none", "up", "down"),
    "splitTone": ("none", "warm", "cold", "neo"),
    "antiFlagMode": ("none", "balanced", "aggressive", "cinematic"),
    "aspectRatio": ("keep", "9x16", "1x1", "4x5"),
    "outputQuality": ("high", "balanced", "small"),
    "sharpnessMode": ("max-sharp", "balanced", "max-evade"),
    "platform": ("", "tiktok", "youtube", "instagram", "facebook", "shorts"),
}

PLATFORM_CARDS = [
    {"id": "tiktok", "platform": "tiktok", "name": "TikTok", "engine": "Audible Magic · ACRCloud · pHash",
     "badge": "70%", "levels": [("medium", "tiktok-medium"), ("hard", "tiktok-hard")],
     "default": "tiktok-medium"},
    {"id": "youtube", "platform": "youtube", "name": "YouTube", "engine": "Content ID · Visual + Audio FP",
     "badge": "Content ID", "levels": [("soft", "yt-soft"), ("medium", "yt-medium"), ("hard", "yt-hard")],
     "default": "yt-medium"},
    {"id": "reels", "platform": "instagram", "name": "Instagram Reels", "engine": "Rights Manager · Visual Match",
     "badge": "First 6-7s", "levels": [("soft", "reels-soft"), ("medium", "reels-medium")],
     "default": "reels-medium"},
    {"id": "facebook", "platform": "facebook", "name": "Facebook", "engine": "Rights Manager · Cross-Account",
     "badge": "Watch + Reels", "levels": [("soft", "fb-soft"), ("medium", "fb-medium"), ("hard", "fb-hard")],
     "default": "fb-medium"},
    {"id": "instagram", "platform": "instagram", "name": "Instagram",
     "engine": "CNN Embedding · Audible Magic · Originality",
     "badge": "4:5 / 1:1", "levels": [("soft", "ig-soft"), ("medium", "ig-medium"), ("hard", "ig-hard")],
     "default": "ig-medium"},
    {"id": "shorts", "platform": "shorts", "name": "YT Shorts", "engine": "Content ID · Duplicate Detection",
     "badge": "9:16 · ≤60s", "levels": [("medium", "shorts-medium"), ("hard", "shorts-hard")],
     "default": "shorts-medium"},
]
QUICK_PRESETS = [("soft", "soft"), ("dynamic", "dynamic"), ("film", "film"), ("viral", "viral"), ("quick", "quick")]

_VISIBLE_EFFECTS = (
    "blurEdges", "vignette", "colorBoost", "mirrorFlip", "randomEraseShuffle", "filmNoise", "randomTilt",
    "halfSplitSpeed", "strobeBar", "randomCrop", "rgbShift", "glitchSlices", "lumaSharpen", "lensDistort", "pixelate",
    "scanLines", "hueShift", "audioLowpass", "audioHighpass", "audioBassBoost", "audioReverb", "muteOriginal",
    "audioChorus", "colorJitter", "igOriginalitySpoofing", "tiktokGrainTexture",
)
_INVISIBLE_CORE = (
    "stripMetadata", "gopRandomize", "reEncodeCodec", "temporalShift", "subtleZoom", "spectrogramDistort",
    "audioNormalize", "randomTrimEdges", "silentPadding",
)


class Stopped(RuntimeError):
    """The owner stopped the job: it can continue later."""


# ---------- table, folder, view ----------
SCHEMA = """
CREATE TABLE IF NOT EXISTS optimize_job (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  link TEXT, clip_id TEXT, title TEXT,
  status TEXT, step TEXT, pct REAL, message TEXT, error TEXT,
  meta TEXT, created_at REAL, updated_at REAL
);
"""
_lock = threading.RLock()
with db.conn() as _c:
    _c.executescript(SCHEMA)


def _row(r) -> dict | None:
    if not r:
        return None
    d = dict(r)
    try:
        d["meta"] = json.loads(d.get("meta") or "{}")
    except json.JSONDecodeError:
        d["meta"] = {}
    return d


def get(jid: int) -> dict | None:
    with db.conn() as c:
        return _row(c.execute("SELECT * FROM optimize_job WHERE id=?", (jid,)).fetchone())


def list_all(limit: int = 200) -> list[dict]:
    with db.conn() as c:
        return [_row(r) for r in c.execute("SELECT * FROM optimize_job ORDER BY id DESC LIMIT ?", (limit,))]


def update(jid: int, *, meta: dict | None = None, log: str | None = None, **fields) -> dict:
    """Changes columns and merges `meta` keys (None deletes a key); `log` adds a line to meta.log."""
    with _lock, db.conn() as c:
        cur = _row(c.execute("SELECT * FROM optimize_job WHERE id=?", (jid,)).fetchone())
        if not cur:
            raise LookupError(tr("Optimizer job not found"))
        m = dict(cur["meta"])
        for k, v in (meta or {}).items():
            if v is None:
                m.pop(k, None)
            else:
                m[k] = v
        if log:
            m["log"] = ([*(m.get("log") or []), {"at": round(time.time(), 1), "text": log[:400]}])[-MAX_LOG:]
        fields = {k: v for k, v in fields.items() if k in ("link", "clip_id", "title", "status", "step", "pct",
                                                           "message", "error")}
        fields.update(meta=json.dumps(m, ensure_ascii=False), updated_at=time.time())
        c.execute(f"UPDATE optimize_job SET {', '.join(f'{k}=?' for k in fields)} WHERE id=?",
                  (*fields.values(), jid))
    return {**cur, **fields, "meta": m}


def folder(jid: int) -> Path:
    return config.OPTIMIZE / str(int(jid))


def logos_dir() -> Path:
    d = config.OPTIMIZE / "logos"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _rel(f: Path) -> str:
    return f.resolve().relative_to(config.DATA.resolve()).as_posix()


def _safe_name(s: str, fallback: str = "video") -> str:
    s = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", str(s or "")).strip(" .")
    return (s[:80] or fallback)


def _download_name(title: str, custom: str, jid: int) -> str:
    base = _safe_name(custom or title, f"optimized-{jid}")
    if base.lower().endswith(".mp4"):
        base = base[:-4]
    return base + ".mp4"


def view(d: dict) -> dict:
    """The job as the API returns it: metadata plus the top-level fields the UI needs."""
    m = d["meta"]
    opts = m.get("options") or {}
    return {
        **{k: d.get(k) for k in ("id", "link", "clip_id", "title", "status", "step", "pct", "message", "error",
                                 "created_at", "updated_at")},
        "source": m.get("source"),
        "output": m.get("output"),
        "preview": m.get("preview"),
        "options": opts,
        "preset": m.get("preset") or "",
        "platform": opts.get("platform") or "",
        "seed": m.get("seed"),
        "filters": m.get("filters") or [],
        "log": m.get("log") or [],
        "download_name": _download_name(d.get("title") or "", opts.get("customName") or "", int(d["id"])),
        "logo_url": None,
        "audio_dropped": bool(m.get("audio_dropped")),
        "warnings": m.get("warnings") or [],
        "url": m.get("url"),
    }


# ---------- options and presets ----------
def _logo_path(logo_id: str) -> Path:
    name = Path(str(logo_id or "")).name
    if not name or name != str(logo_id) or not re.fullmatch(r"[A-Za-z0-9._-]+", name) or \
            Path(name).suffix.lower() not in LOGO_EXTS:
        raise ValueError(tr("Logo not found"))
    p = logos_dir() / name
    if not p.is_file():
        raise ValueError(tr("Logo not found"))
    return p


def save_logo(data: bytes, filename: str = "") -> dict:
    if len(data) > MAX_LOGO_BYTES:
        raise ValueError(tr("The logo is too large (8 MB maximum)"))
    ext = Path(filename or "").suffix.lower()
    if ext not in LOGO_EXTS:
        ext = ".png"
    name = uuid.uuid4().hex + ext
    (logos_dir() / name).write_bytes(data)
    return {"id": name, "name": _safe_name(Path(filename or name).stem, "logo")}


def _hex_color(v: Any, default: str = "#ffffff") -> str:
    s = str(v or "").strip()
    return s.lower() if re.fullmatch(r"#[0-9a-fA-F]{6}", s) else default


def _clean_text_wm(raw: Any) -> list[dict]:
    layers = raw if isinstance(raw, list) else ([raw] if isinstance(raw, dict) else [])
    out: list[dict] = []
    for x in layers[:8]:
        if not isinstance(x, dict):
            continue
        text = str(x.get("text") or "").strip()[:200]
        if not text:
            continue
        def num(k, lo, hi, default, item=x):
            try:
                return max(lo, min(hi, float(item.get(k, default))))
            except (TypeError, ValueError):
                return default
        out.append({
            "text": text,
            "x_frac": num("x_frac", 0, 1, 0.5),
            "y_frac": num("y_frac", 0, 1, 0.9),
            "size": int(num("size", 8, 200, 32)),
            "color": _hex_color(x.get("color"), "#ffffff"),
            "opacity": num("opacity", 0, 1, 1),
            "outline": bool(x.get("outline", True)),
            "outline_color": _hex_color(x.get("outline_color"), "#000000"),
            "shadow": bool(x.get("shadow", False)),
            "bg_color": _hex_color(x.get("bg_color"), "") if x.get("bg_color") else "",
        })
    return out


def _clean_logo(raw: Any) -> dict | None:
    if not isinstance(raw, dict) or not raw.get("logo_id"):
        return None
    from_id = str(raw.get("logo_id"))
    _logo_path(from_id)  # raises if absent or unsafe
    def num(k, lo, hi, default):
        try:
            return max(lo, min(hi, float(raw.get(k, default))))
        except (TypeError, ValueError):
            return default
    return {
        "logo_id": from_id,
        "x_frac": num("x_frac", 0, 1, 0.85),
        "y_frac": num("y_frac", 0, 1, 0.85),
        "w_frac": num("w_frac", 0.02, 0.5, 0.1),
        "opacity": num("opacity", 0.05, 1, 1),
    }


def normalize_options(raw: Any) -> dict:
    raw = dict(raw or {}) if isinstance(raw, dict) else {}
    o = dict(DEFAULTS)
    for k in DEFAULTS:
        if k not in raw:
            continue
        if k in BOOL_KEYS:
            v = raw[k]
            o[k] = v.strip().lower() in ("1", "true", "yes", "on") if isinstance(v, str) else bool(v)
        elif k in ENUMS:
            v = str(raw[k] if raw[k] is not None else "").strip().lower()
            o[k] = v if v in ENUMS[k] else DEFAULTS[k]
        else:
            o[k] = raw[k]
    try:
        o["skipInitialSeconds"] = max(0, min(300, int(o.get("skipInitialSeconds") or 0)))
    except (TypeError, ValueError):
        o["skipInitialSeconds"] = 0
    try:
        o["speedFactor"] = max(0.85, min(1.2, float(o.get("speedFactor") or 1)))
    except (TypeError, ValueError):
        o["speedFactor"] = 1.0
    try:
        o["shakeIntensity"] = max(0.0, min(3.0, float(o.get("shakeIntensity") or 0)))
    except (TypeError, ValueError):
        o["shakeIntensity"] = 0.0
    o["frameColor"] = _hex_color(o.get("frameColor"), "#0a0f1f")
    o["customName"] = _safe_name(str(o.get("customName") or ""), "")[:80]
    o["logo"] = _clean_logo(o.get("logo"))
    o["text_wm"] = _clean_text_wm(o.get("text_wm"))
    return o


def _apply_platform_guards(o: dict) -> None:
    """The quality guards measured in POIIKY's 2026-09 builds (kept as-is)."""
    platform = str(o.get("platform") or "").lower()
    if platform == "tiktok":
        safe_off = (
            "randomCrop", "tweakResolution", "changeFPS", "subtleZoom", "invisibleBorder", "tiktokPixelShift",
            "tiktokGrainTexture", "randomTrimEdges", "igCNNEmbedShift", "igMotionTexture", "ytSceneReAnchor",
            "ytFrameBlend", "fbEdgeReshape",
        )
        for k in safe_off:
            o[k] = False
        o["outputQuality"] = "high"
    elif platform:
        if platform != "instagram":
            o["igCNNEmbedShift"] = o["igMotionTexture"] = False
        if platform not in ("youtube", "shorts"):
            o["ytSceneReAnchor"] = o["ytFrameBlend"] = False
        if platform != "facebook":
            o["fbEdgeReshape"] = False
        o["invisibleBorder"] = False
        o["tweakResolution"] = False
        o["changeFPS"] = False
        if platform == "shorts":
            o["subtleZoom"] = False


def _resolved_platform_options(preset_id: str, platform: str) -> dict:
    """What POIIKY's selectPlatform() actually sends after applying a platform card."""
    o = normalize_options(PRESETS.get(preset_id) or {})
    for k in _VISIBLE_EFFECTS:
        if k in BOOL_KEYS:
            o[k] = False
    o["skipInitialSeconds"] = 0
    o["frameStyle"] = "none"
    o["splitTone"] = "none"
    o["audioPitch"] = "none"
    o["antiFlagMode"] = "none"
    o["speedFactor"] = 1.0
    o["shakeIntensity"] = 0.0
    for k in _INVISIBLE_CORE:
        o[k] = True
    for k in ("tweakResolution", "changeFPS", "invisibleBorder", "geqPerFrameNoise"):
        o[k] = False
    if platform in ("youtube", "shorts"):
        for k in ("ytColorChannelSwap", "ytSceneReAnchor", "ytSubHarmonicInject", "ytFrameBlend"):
            o[k] = True
        if platform == "shorts":
            o["subtleZoom"] = False
    elif platform == "facebook":
        for k in ("fbLuminanceGradient", "fbCrossPlatformSig", "fbHarmonicDistort", "fbEdgeReshape",
                  "fbAudioMicroStutter"):
            o[k] = True
    elif platform == "instagram":
        for k in ("igCNNEmbedShift", "igTemporalShuffle", "igMotionTexture", "igColorEmbedBreak"):
            o[k] = True
    elif platform == "tiktok":
        for k in ("tiktokDCTScramble", "tiktokFormantShift", "tiktokStereoDelay", "tiktokMicroSpeedramp"):
            o[k] = True
        for k in ("randomCrop", "tweakResolution", "changeFPS", "subtleZoom", "invisibleBorder", "tiktokPixelShift",
                  "tiktokGrainTexture", "randomTrimEdges", "igCNNEmbedShift", "igMotionTexture", "ytSceneReAnchor",
                  "ytFrameBlend", "fbEdgeReshape"):
            o[k] = False
    o["outputQuality"] = "high"
    o["platform"] = platform
    return o


def presets_payload() -> dict:
    presets: dict[str, dict] = {}
    for card in PLATFORM_CARDS:
        for _level, pid in card["levels"]:
            presets[pid] = _resolved_platform_options(pid, card["platform"])
    for _qid, pid in QUICK_PRESETS:
        o = normalize_options(PRESETS.get(pid) or {})
        o["platform"] = ""
        presets[pid] = o
    return {
        "platforms": [
            {
                "id": c["id"], "name": c["name"], "engine": c["engine"], "badge": c["badge"],
                "levels": [{"id": level, "preset": pid} for level, pid in c["levels"]],
                "default": c["default"], "platform": c["platform"],
            }
            for c in PLATFORM_CARDS
        ],
        "quick": [{"id": qid, "preset": pid} for qid, pid in QUICK_PRESETS],
        "presets": presets,
        "default_preset": "tiktok-medium",
    }


# ---------- probe and ffmpeg helpers ----------
def probe(f: Path) -> dict:
    """Width, height, fps, duration and audio presence from ffprobe."""
    r = subprocess.run(
        [config.ffprobe(), "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(f)],
        capture_output=True, text=True, timeout=120,
    )
    try:
        data = json.loads(r.stdout or "{}")
    except json.JSONDecodeError:
        data = {}
    streams = data.get("streams") or []
    v = next((s for s in streams if s.get("codec_type") == "video"), {})
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    fmt = data.get("format") or {}
    def num(x, default=0.0):
        try:
            return float(x)
        except (TypeError, ValueError):
            return default
    fps = 0.0
    for key in ("avg_frame_rate", "r_frame_rate"):
        raw = str(v.get(key) or "")
        if "/" in raw:
            n, d = raw.split("/", 1)
            if num(d) > 0:
                fps = num(n) / num(d)
                break
        elif raw:
            fps = num(raw)
            break
    duration = num(v.get("duration")) or num(fmt.get("duration"))
    has_audio = bool(a) and (num(a.get("duration")) > 0.1 or duration > 0.1)
    if a and (num(a.get("channels")) <= 0 or num(a.get("sample_rate")) <= 0):
        has_audio = False
    try:
        size = f.stat().st_size
    except OSError:
        size = 0
    return {"width": int(num(v.get("width"))), "height": int(num(v.get("height"))),
            "fps": round(fps, 3), "duration": round(duration, 3), "has_audio": has_audio,
            "size": size}


def _pick_scale_flags(src_w: int, src_h: int, dst_w: int, dst_h: int) -> str:
    if not src_w or not src_h or not dst_w or not dst_h:
        return "lanczos"
    if dst_w > src_w * 1.001 or dst_h > src_h * 1.001:
        return "lanczos"
    return "lanczos" if min(dst_w / src_w, dst_h / src_h) >= 0.94 else "bilinear"


def _font_file() -> str:
    for p in config.font_candidates():
        if p and Path(p).is_file():
            return p
    raise RuntimeError(tr("No font found for the text overlay"))


def _ff_path(p: Path | str) -> str:
    return str(p).replace("\\", "/").replace(":", "\\:")


def _ff_color(v: Any, default: str = "#ffffff") -> str:
    s = _hex_color(v, default)
    return "0x" + s[1:].upper()


def _drawtext_chain(layers: list[dict], workdir: Path) -> str:
    """Static drawtext layers, one text file per layer so punctuation never breaks the graph."""
    font = _ff_path(_font_file())
    parts: list[str] = []
    for i, layer in enumerate(layers):
        tf = workdir / f"text_{i}.txt"
        tf.write_text(layer["text"], encoding="utf-8")
        size = int(layer.get("size") or 32)
        color = _ff_color(layer.get("color"))
        opacity = max(0.0, min(1.0, float(layer.get("opacity", 1))))
        fcolor = f"{color}@{opacity:.3f}" if opacity < 1 else color
        x = f"(w*{max(0.0, min(1.0, float(layer.get('x_frac', 0.5)))):.4f})-text_w/2"
        y = f"(h*{max(0.0, min(1.0, float(layer.get('y_frac', 0.9)))):.4f})-text_h/2"
        outline = bool(layer.get("outline", True))
        bw = max(3, min(8, int(round(size * 0.12)))) if outline else 2
        oc = _ff_color(layer.get("outline_color"), "#000000")
        bcol = f"{oc}@{0.7 * opacity:.3f}"
        extra = ""
        if layer.get("shadow"):
            extra += ":shadowcolor=black@0.6:shadowx=2:shadowy=2"
        bg = str(layer.get("bg_color") or "")
        if re.fullmatch(r"#[0-9a-fA-F]{6}", bg):
            extra += f":box=1:boxcolor={_ff_color(bg)}@{opacity:.3f}:boxborderw=4"
        parts.append(
            f"drawtext=fontfile='{font}':textfile='{_ff_path(tf)}':x={x}:y={y}:fontsize={size}:"
            f"fontcolor={fcolor}:borderw={bw}:bordercolor={bcol}:expansion=none{extra}"
        )
    return ",".join(parts)


def _rng(seed: int, offset: int = 0) -> random.Random:
    return random.Random((int(seed) + offset) & 0xFFFFFFFF)


def _fmt(x: float, n: int = 4) -> str:
    return f"{x:.{n}f}"


# ---------- filter graph ----------
NOISE_SCALE = {"max-sharp": 0.4, "balanced": 0.55, "max-evade": 1.0}


def _nz(expr: str, factor: float) -> str:
    if factor >= 1:
        return expr
    def sub(m):
        return f"{m.group(1)}={max(1, round(int(m.group(2)) * factor))}"
    return re.sub(r"\b(alls|c0s|c1s|c2s|c3s)=(\d+)", sub, expr)


def _mirror_segments(duration: float, rng: random.Random) -> list[tuple[float, float]]:
    if duration <= 10:
        return []
    if duration < 30:
        count = rng.randint(2, 3)
    elif duration < 60:
        count = rng.randint(3, 5)
    else:
        count = rng.randint(5, 8)
    start0 = 10.0
    avail = duration - start0
    max_seg = min(5.0, avail / count * 0.8)
    if max_seg <= 2:
        return []
    segs: list[tuple[float, float]] = []
    used: list[tuple[float, float]] = []
    for _ in range(count):
        for _attempt in range(50):
            s = start0 + rng.random() * max(0.0, avail - 4.0)
            e = min(s + rng.uniform(2.0, max_seg), duration - 0.5)
            if e - s < 2:
                continue
            if any(not (e <= a or s >= b) for a, b in used):
                continue
            segs.append((s, e))
            used.append((s, e))
            break
    return sorted(segs)


def build_filters(options: dict, duration: float | None = None, dims: dict | None = None,
                  seed: int = 0, workdir: Path | None = None) -> dict:
    """Builds the video/audio chains and encoding plan without touching a file.

    Returns a dictionary consumed by :func:`_ffmpeg_args`: ``video`` / ``audio`` chains, final dimensions, trim and
    shuffle flags, the active filter names and any warnings.  ``dims`` is the probe of the source clip.
    """
    o = normalize_options(options)
    _apply_platform_guards(o)
    dims = dims or {}
    dur = float(duration or dims.get("duration") or 0)
    src_w = int(dims.get("width") or 0)
    src_h = int(dims.get("height") or 0)
    src_fps = float(dims.get("fps") or 0)
    sharp = o["sharpnessMode"]
    noise_factor = NOISE_SCALE.get(sharp, 0.55)
    filters: list[str] = []
    audio: list[str] = []
    used: list[str] = []
    warnings: list[str] = []
    state = {"vignette": False, "rotate": False, "tblend": 0, "noise": 0, "hue": False, "blur_guard": 0}

    def vf(name: str, expr: str) -> None:
        filters.append(expr)
        used.append(name)

    def af(name: str, expr: str) -> None:
        audio.append(expr)
        used.append(name)

    def nz(expr: str) -> str:
        return _nz(expr, noise_factor)

    # Aspect-ratio reframe.  Keep the source resolution when it is smaller than the target, unless allowUpscale.
    output_w = output_h = 0
    did_avoid_upscale = False
    targets = {"9x16": (1080, 1920), "1x1": (1080, 1080), "4x5": (1080, 1350)}
    aspect = o["aspectRatio"]
    if aspect in targets:
        tw, th = targets[aspect]
        if not o["allowUpscale"] and src_w > 0 and src_h > 0:
            cover = max(tw / src_w, th / src_h)
            if cover > 1.001:
                cw = max(2, int(tw / cover // 2) * 2)
                ch = max(2, int(th / cover // 2) * 2)
                if min(cw, ch) >= 480:
                    tw, th = cw, ch
                    did_avoid_upscale = True
                else:
                    warnings.append("source is smaller than the target frame: upscaling is required")
        same = src_w > 0 and src_h > 0 and abs((src_w / src_h) - (tw / th)) < 0.0005
        if not same:
            flags = _pick_scale_flags(src_w, src_h, tw, th)
            filters.append(f"scale={tw}:{th}:force_original_aspect_ratio=increase:flags={flags}")
            filters.append("setsar=1")
            filters.append(f"crop={tw}:{th}")
            used.append("reframe")
        else:
            filters.append("setsar=1")
        output_w, output_h = tw, th

    # Border style is only drawn in max-evade mode (max-sharp/balanced skip the pad; measured as sharper).
    if o["frameStyle"] != "none" and sharp == "max-evade":
        border = 80 if o["frameStyle"] == "glow" else 40
        vf("border", f"pad=iw+{border * 2}:ih+{border * 2}:{border}:{border}:color={o['frameColor']}")
        if o["frameStyle"] == "glow":
            vf("glow", "gblur=sigma=2")
    elif o["frameStyle"] == "glow" and sharp == "balanced":
        vf("glow", "vignette=PI/5")
        state["vignette"] = True

    if o["mirrorFlip"]:
        if dur > 0:
            segs = _mirror_segments(dur, _rng(seed, 2))
            if segs:
                cond = "+".join(f"between(t\\,{a:.2f}\\,{b:.2f})" for a, b in segs)
                vf("mirrorFlip", f"hflip=enable='{cond}'")
            else:
                vf("mirrorFlip", "hflip")
        else:
            vf("mirrorFlip", "hflip")

    if o["randomTilt"]:
        vf("randomTilt", f"rotate=0.017*sin(n/4):ow=iw:oh=ih:fillcolor={o['frameColor']}")
        state["rotate"] = True
    if o["blurEdges"]:
        if sharp == "max-evade":
            vf("blurEdges", "gblur=sigma=1.6")
        elif sharp == "balanced":
            vf("blurEdges", "vignette=PI/4.5")
            state["vignette"] = True
        else:
            vf("blurEdges", "vignette=PI/6")
            state["vignette"] = True
    if o["colorBoost"]:
        vf("colorBoost", "eq=contrast=1.06:saturation=1.18:brightness=0.03")
    if o["filmNoise"]:
        vf("filmNoise", nz("noise=alls=18:allf=t"))
    if o["vignette"] and not state["vignette"]:
        vf("vignette", "vignette=PI/8")
    if o["strobeBar"] and not o["halfSplitSpeed"]:
        vf("strobeBar", "drawbox=y=ih/2-2:x=0:w=iw:h=4:color=white@0.4:t=fill")
        vf("strobeBar", "drawbox=y=ih/2-1:x=0:w=iw:h=2:color=white@0.9:t=fill:enable='lt(mod(t\\,0.15)\\,0.07)'")
    if o["randomCrop"]:
        vf("randomCrop", "crop=iw*0.96:ih*0.96")
    if o["rgbShift"]:
        vf("rgbShift", "lutrgb=r='clip(val+3\\,0\\,255)':g='clip(val-2\\,0\\,255)':b='clip(val+2\\,0\\,255)'")
    if o["glitchSlices"] and state["tblend"] < 1:
        vf("glitchSlices", "tmix=frames=2:weights='1 1'" if sharp == "max-evade"
           else "tblend=all_mode=average:all_opacity=0.06")
        state["tblend"] += 1
    if o["lumaSharpen"]:
        amt = "1.6" if sharp == "max-sharp" else "1.2" if sharp == "max-evade" else "1.35"
        vf("lumaSharpen", f"unsharp=5:5:{amt}:5:5:0.0")
    if o["lensDistort"]:
        vf("lensDistort", "lenscorrection=k1=-0.08:k2=0.02")
    if o["pixelate"]:
        vf("pixelate", "scale=iw/4:ih/4:flags=neighbor,scale=iw*4:ih*4:flags=neighbor")
    if o["scanLines"]:
        vf("scanLines", "drawgrid=width=iw:height=ih/100:thickness=1:color=white@0.05")
    if o["hueShift"]:
        r = _rng(seed, 3)
        vf("hueShift", f"hue=h={r.uniform(-5, 5):.1f}:s={r.uniform(1.01, 1.03):.3f}")
        state["hue"] = True
    if o["splitTone"] == "warm":
        vf("splitTone", "colorchannelmixer=.9:.1:0:0:.05:.9:0:0:.0:.15:1:0")
    elif o["splitTone"] == "cold":
        vf("splitTone", "colorchannelmixer=1:.05:0:0:.05:.8:.1:0:.0:.05:1.2:0")
    elif o["splitTone"] == "neo":
        vf("splitTone", "colorchannelmixer=1.05:0:0:0:0.02:0.94:0.02:0:0.02:0.04:1.03:0")

    if o["shakeIntensity"] > 0 and not state["rotate"]:
        strength = 0.01 * o["shakeIntensity"]
        vf("shake", f"rotate={strength:.3f}*sin(n/6):ow=iw:oh=ih:fillcolor={o['frameColor']}")
        state["rotate"] = True

    speed = o["speedFactor"]
    if abs(speed - 1) > 1e-6:
        vf("speed", f"setpts={1 / speed:.3f}*PTS")
        af("speed", f"atempo={speed:.3f}")
    pitch = {"up": 1.04, "down": 0.97}.get(o["audioPitch"])
    if pitch:
        af("audioPitch", f"asetrate=44100*{pitch:.3f}")
        af("audioPitch", "aresample=44100")
    if o["audioLowpass"]:
        af("audioLowpass", "lowpass=f=3200")
    if o["audioHighpass"]:
        af("audioHighpass", "highpass=f=180")
    if o["audioBassBoost"]:
        af("audioBassBoost", "bass=g=8")
    if o["audioReverb"]:
        af("audioReverb", "aecho=0.8:0.9:1000|1300:0.25|0.2")
    if o["muteOriginal"]:
        af("muteOriginal", "volume=0.35")
    if o["audioChorus"]:
        af("audioChorus", "chorus=0.6:0.9:55:0.4:0.25:2")

    if o["subtleZoom"]:
        vf("subtleZoom",
           "crop=iw*0.985:ih*0.985:iw*0.0075+iw*0.003*sin(t/6):ih*0.0075+ih*0.003*cos(t/8)")
    if o["colorJitter"] and not state["hue"]:
        r = _rng(seed, 4)
        vf("colorJitter",
           f"eq=saturation={r.uniform(1.01, 1.03):.3f}:gamma_r={r.uniform(1.005, 1.02):.3f}:"
           f"gamma_g={r.uniform(0.99, 1.002):.3f}:gamma_b={r.uniform(0.998, 1.012):.3f}")
        state["hue"] = True

    tweak_w = tweak_h = 0
    if o["tweakResolution"]:
        tweak_w = 2 * (1 + _rng(seed, 5).randint(0, 2))
        tweak_h = 2 * (1 + _rng(seed, 6).randint(0, 2))

    fps_target = None
    if o["changeFPS"]:
        pools = [(55, [57, 58, 59, 60]), (45, [47, 48, 49, 50]), (0, [23.976, 24, 25, 29.97, 30])]
        base = next(pool for threshold, pool in pools if src_fps >= threshold)
        near = [f for f in base if abs(f - src_fps) > 0.5]
        fps_target = _rng(seed, 7).choice(near or base)
        vf("changeFPS", f"fps={fps_target}")
    if o["invisibleBorder"] and sharp == "max-evade":
        vf("invisibleBorder", "pad=trunc(iw/2)*2+2:trunc(ih/2)*2+2:1:1:color=#010101")
    if o["temporalShift"]:
        if not state["hue"]:
            r = _rng(seed, 8)
            vf("temporalShift", f"hue=H={r.uniform(0.003, 0.007):.4f}:s=1+{r.uniform(0, 0.005):.4f}")
            state["hue"] = True
        if state["noise"] < 2:
            vf("temporalShift", nz("noise=c0s=2:c0f=a"))
            state["noise"] += 1
    if o["audioNormalize"]:
        af("audioNormalize", "dynaudnorm=f=500:g=31:p=0.95:m=10")
    if o["spectrogramDistort"]:
        af("spectrogramDistort", "equalizer=f=800:t=q:w=1:g=0.8")
        af("spectrogramDistort", "equalizer=f=4000:t=q:w=0.8:g=-0.8")
        af("spectrogramDistort", "equalizer=f=12000:t=q:w=1.2:g=0.6")

    # TikTok-specific layers.
    if o["tiktokDCTScramble"]:
        r = _rng(seed, 10)
        vf("tiktokDCTScramble",
           f"curves=r='0/0 0.25/{r.uniform(0.245, 0.255):.3f} 0.5/{r.uniform(0.495, 0.505):.3f} "
           f"0.75/{r.uniform(0.745, 0.755):.3f} 1/1':"
           f"g='0/0 0.25/{r.uniform(0.248, 0.256):.3f} 0.5/{r.uniform(0.498, 0.504):.3f} "
           f"0.75/{r.uniform(0.748, 0.756):.3f} 1/1':"
           f"b='0/0 0.25/{r.uniform(0.252, 0.258):.3f} 0.5/{r.uniform(0.502, 0.506):.3f} "
           f"0.75/{r.uniform(0.752, 0.758):.3f} 1/1'")
    if o["tiktokPixelShift"]:
        vf("tiktokPixelShift", "crop=iw-4:ih-4:2+1*sin(n*0.31):2+1*cos(n*0.37)")
        vf("tiktokPixelShift", "pad=iw+4:ih+4:2:2:color=#000000")
    if o["tiktokFormantShift"]:
        af("tiktokFormantShift", "equalizer=f=1200:t=q:w=2:g=1.2")
        af("tiktokFormantShift", "equalizer=f=2800:t=q:w=1.5:g=-0.8")
    if o["tiktokStereoDelay"]:
        af("tiktokStereoDelay", "aformat=channel_layouts=stereo")
        af("tiktokStereoDelay", "extrastereo=m=1.15")
    if o["tiktokMicroSpeedramp"] and state["noise"] < 2:
        vf("tiktokMicroSpeedramp", nz("noise=c0s=3:c0f=a:c1s=1:c1f=a"))
        state["noise"] += 1
    if o["tiktokGrainTexture"] and state["noise"] < 2:
        vf("tiktokGrainTexture", nz("noise=c0s=8:c0f=t:c1s=3:c1f=t"))
        state["noise"] += 1

    # YouTube-specific layers.
    if o["ytWaveformMorph"]:
        af("ytWaveformMorph", "acompressor=threshold=0.1:ratio=2:attack=5:release=50:makeup=1")
    if o["ytColorChannelSwap"]:
        r = _rng(seed, 11)
        shifts = [r.randint(-3, 3) for _ in range(3)]
        def chan(s):
            return "val" if s == 0 else f"clip(val{'+' if s > 0 else ''}{s}\\,0\\,255)"
        vf("ytColorChannelSwap", f"lutrgb=r='{chan(shifts[0])}':g='{chan(shifts[1])}':b='{chan(shifts[2])}'")
    if o["ytSceneReAnchor"] and state["tblend"] < 1:
        vf("ytSceneReAnchor", f"tblend=all_mode=average:all_opacity={_rng(seed, 12).uniform(0.03, 0.06):.2f}")
        state["tblend"] += 1
    if o["ytSubHarmonicInject"]:
        r = _rng(seed, 13)
        af("ytSubHarmonicInject", f"equalizer=f=20:t=q:w=0.5:g={r.uniform(3, 7):.1f}")
        af("ytSubHarmonicInject", f"equalizer=f=30:t=q:w=0.8:g={r.uniform(2, 5):.1f}")
    if o["ytFrameBlend"] and state["tblend"] < 1:
        vf("ytFrameBlend", f"tblend=all_mode=average:all_opacity={_rng(seed, 14).uniform(0.05, 0.08):.2f}")
        state["tblend"] += 1
    if o["ytAudioPhaseInvert"]:
        r = _rng(seed, 15)
        af("ytAudioPhaseInvert", f"allpass=f={r.randint(800, 2800)}:w=0.707")
        af("ytAudioPhaseInvert", f"allpass=f={r.randint(3000, 6000)}:w=0.5")

    # Facebook-specific layers.
    if o["fbAudibleMagicDesync"]:
        af("fbAudibleMagicDesync", "equalizer=f=1000:t=q:w=1:g=0.7")
    if o["fbLuminanceGradient"]:
        vf("fbLuminanceGradient", f"lutyuv=y=val+{_rng(seed, 16).randint(1, 5)}*sin(val/64*PI):u=val:v=val")
    if o["fbCrossPlatformSig"]:
        r = _rng(seed, 17)
        vals = [r.uniform(0.995, 1.005)] + [r.uniform(-0.005, 0.005) for _ in range(2)]
        def row(a, b, c):
            return f"{a:.4f}:{b:.4f}:{c:.4f}:0"
        vf("fbCrossPlatformSig", "colorchannelmixer=" + ":".join([
            row(vals[0], r.uniform(-0.005, 0.005), r.uniform(-0.005, 0.005)),
            row(r.uniform(-0.005, 0.005), vals[1], r.uniform(-0.005, 0.005)),
            row(r.uniform(-0.005, 0.005), r.uniform(-0.005, 0.005), vals[2]),
        ]))
    if o["fbHarmonicDistort"]:
        af("fbHarmonicDistort", "acompressor=threshold=0.056:ratio=3:attack=5:release=50:makeup=2")
        af("fbHarmonicDistort", f"equalizer=f=6000:t=h:w=0.8:g={_rng(seed, 18).uniform(1.0, 2.5):.1f}")
    if o["fbEdgeReshape"]:
        if sharp == "max-evade":
            strength = _rng(seed, 19).uniform(0.3, 0.7)
            vf("fbEdgeReshape",
               f"smartblur=lr=0.5:ls={strength:.2f}:lt=-0.5:cr=0.8:cs=0.3:ct=0")
        else:
            amount = _rng(seed, 20).uniform(-0.3, -0.2)
            vf("fbEdgeReshape",
               f"unsharp=luma_msize_x=3:luma_msize_y=3:luma_amount={amount:.2f}")
    if o["fbAudioMicroStutter"]:
        af("fbAudioMicroStutter", "equalizer=f=60:t=q:w=0.7:g=3")
        af("fbAudioMicroStutter", "equalizer=f=40:t=q:w=0.5:g=2")
        af("fbAudioMicroStutter", f"equalizer=f=8000:t=h:w=1:g={_rng(seed, 21).uniform(1.0, 2.5):.1f}")

    # Instagram-specific layers.
    if o["igCNNEmbedShift"]:
        if not o["lensDistort"]:
            r = _rng(seed, 22)
            vf("igCNNEmbedShift", f"lenscorrection=k1={r.uniform(-0.015, -0.005):.4f}:k2={r.uniform(0, 0.005):.4f}")
        if not o["tiktokPixelShift"] and not o["randomCrop"]:
            r = _rng(seed, 23)
            cx, cy = r.randint(1, 2), r.randint(1, 2)
            vf("igCNNEmbedShift", f"crop=iw-{cx * 2}:ih-{cy * 2}:{cx}:{cy}")
            vf("igCNNEmbedShift", f"pad=iw+{cx * 2}:ih+{cy * 2}:{cx}:{cy}:color=#000000")
    if o["igTemporalShuffle"]:
        if state["tblend"] < 1:
            vf("igTemporalShuffle", f"tblend=all_mode=average:all_opacity={_rng(seed, 24).uniform(0.04, 0.08):.2f}")
            state["tblend"] += 1
        if state["noise"] < 2:
            vf("igTemporalShuffle", nz("noise=c0s=4:c0f=a:c1s=2:c1f=a"))
            state["noise"] += 1
    if o["igAudioSilkScrub"]:
        af("igAudioSilkScrub", "equalizer=f=550:t=q:w=1.8:g=1.2")
        af("igAudioSilkScrub", "equalizer=f=3000:t=q:w=1.2:g=-0.8")
        af("igAudioSilkScrub", "equalizer=f=10000:t=q:w=0.8:g=0.6")
    if o["igMotionTexture"] and not state["rotate"]:
        r = _rng(seed, 25)
        vf("igMotionTexture",
           f"rotate={r.uniform(0.002, 0.005):.4f}*sin(n*{r.uniform(0.8, 2.0):.2f}*2*PI/90):ow=iw:oh=ih:fillcolor=black")
        state["rotate"] = True
    if o["igOriginalitySpoofing"] and state["noise"] < 2:
        vf("igOriginalitySpoofing", nz("noise=c0s=6:c0f=t"))
        state["noise"] += 1
    if o["igColorEmbedBreak"]:
        if not state["hue"]:
            r = _rng(seed, 26)
            vf("igColorEmbedBreak",
               f"eq=saturation={r.uniform(1.008, 1.024):.3f}:gamma_r={r.uniform(1.003, 1.013):.3f}:"
               f"gamma_b={r.uniform(0.994, 1.004):.3f}")
            state["hue"] = True
        r = _rng(seed, 27)
        us, vs = r.randint(-1, 1), r.randint(-1, 1)
        vf("igColorEmbedBreak", f"lutyuv=y=val:u={'val' if us == 0 else 'val' + ('+' if us > 0 else '') + str(us)}:"
                                f"v={'val' if vs == 0 else 'val' + ('+' if vs > 0 else '') + str(vs)}")

    if o["geqPerFrameNoise"] and state["noise"] < 2:
        vf("geqPerFrameNoise", nz("noise=alls=6:allf=t"))
        state["noise"] += 1
    if o["silentPadding"] and not o["tiktokStereoDelay"]:
        af("silentPadding", f"adelay=delays={_rng(seed, 28).randint(100, 300)}:all=1")

    if o["antiFlagMode"] == "balanced":
        vf("antiFlagMode", "eq=gamma=0.98:saturation=1.08:contrast=1.03")
        if state["noise"] < 2:
            vf("antiFlagMode", nz("noise=alls=4:allf=t+u"))
            state["noise"] += 1
        af("antiFlagMode", "highpass=f=140")
    elif o["antiFlagMode"] == "aggressive":
        vf("antiFlagMode", "eq=gamma=0.95:saturation=0.92:contrast=1.15")
        if state["tblend"] < 1:
            vf("antiFlagMode", "tblend=all_mode=lighten")
            state["tblend"] += 1
        if state["noise"] < 2:
            vf("antiFlagMode", nz("noise=alls=10:allf=t"))
            state["noise"] += 1
        af("antiFlagMode", "aphaser=in_gain=0.6:out_gain=0.7:delay=3:decay=0.6:speed=2")
    elif o["antiFlagMode"] == "cinematic":
        vf("antiFlagMode", "colorchannelmixer=.92:.03:0:0:.02:.9:0:0:0:.05:1.08:0")
        vf("antiFlagMode", "unsharp=7:7:0.45")
    if audio:
        af("limiter", "alimiter=limit=0.95:attack=5:release=50")

    # Random trim (top/tail) and other source flags.
    trim_start = trim_end = 0.0
    if o["randomTrimEdges"] and dur > 5:
        r = _rng(seed, 29)
        trim_start = r.uniform(0.3, 1.5)
        trim_end = r.uniform(0.2, 1.0)
        if dur - trim_start - trim_end <= 3:
            trim_start = trim_end = 0.0

    plan = {
        "video": ",".join(filters),
        "audio": ",".join(audio),
        "is_complex": bool(o["halfSplitSpeed"]),
        "halfSplitSpeed": bool(o["halfSplitSpeed"]),
        "output_w": output_w,
        "output_h": output_h,
        "tweak_w": tweak_w,
        "tweak_h": tweak_h,
        "fps_target": fps_target,
        "trim_start": trim_start,
        "trim_end": trim_end,
        "strip_metadata": bool(o["stripMetadata"]),
        "re_encode": bool(o["reEncodeCodec"]),
        "gop_randomize": bool(o["gopRandomize"]),
        "random_erase_shuffle": bool(o["randomEraseShuffle"]),
        "ensure_min_duration": bool(o["ensureMinDuration"]),
        "skip_initial_seconds": int(o["skipInitialSeconds"]),
        "logo": o.get("logo"),
        "text_wm": o.get("text_wm") or [],
        "used": used,
        "warnings": warnings,
        "did_avoid_upscale": did_avoid_upscale,
        "sharpness_mode": sharp,
        "blur_guard": state["blur_guard"],
        "logo_path": str(_logo_path(o["logo"]["logo_id"])) if o.get("logo") else "",
    }
    return plan


def _encode_settings(o: dict, dims: dict, plan: dict) -> dict:
    quality = {
        "high": {"crf": 20, "preset": "medium", "audio": "160k"},
        "balanced": {"crf": 23, "preset": "fast", "audio": "128k"},
        "small": {"crf": 28, "preset": "veryfast", "audio": "96k"},
    }.get(o.get("outputQuality"), {"crf": 23, "preset": "fast", "audio": "128k"})
    w = int(dims.get("width") or 1080)
    h = int(dims.get("height") or 1920)
    f = float(dims.get("fps") or 30)
    crf = quality["crf"]
    if min(w, h) < 720:
        crf -= 3
    elif min(w, h) < 1080:
        crf -= 1
    if plan["sharpness_mode"] == "max-sharp":
        crf -= 2
    elif plan["sharpness_mode"] == "max-evade":
        crf += 1
    crf = max(16, min(30, crf))
    bpp = 0.09 if plan["sharpness_mode"] == "max-sharp" else 0.07
    maxrate = max(4, min(16, round(w * h * f * bpp / 1_000_000)))
    if plan["blur_guard"]:
        crf = max(18, crf - 1)
    return {"crf": crf, "preset": quality["preset"], "audio": quality["audio"],
            "maxrate": f"{maxrate}M", "bufsize": f"{maxrate * 2}M"}


def _scale_filter(plan: dict, dims: dict) -> tuple[str, int, int]:
    src_w, src_h = int(dims.get("width") or 0), int(dims.get("height") or 0)
    base_w = plan["output_w"] or src_w
    base_h = plan["output_h"] or src_h
    out_w = max(2, (base_w - plan["tweak_w"]) // 2 * 2)
    out_h = max(2, (base_h - plan["tweak_h"]) // 2 * 2)
    if not out_w or not out_h:
        return "setsar=1", 0, 0
    if out_w != src_w or out_h != src_h:
        flags = _pick_scale_flags(src_w, src_h, out_w, out_h)
        return f"scale={out_w}:{out_h}:force_original_aspect_ratio=disable:flags={flags},setsar=1", out_w, out_h
    return "setsar=1", out_w, out_h


def _video_graph(plan: dict, o: dict, dims: dict, workdir: Path, out_w: int, out_h: int) -> tuple[str | None, str]:
    """Returns (filter_complex without the audio chain, output video label) or (None, '') for -vf."""
    half = plan["halfSplitSpeed"]
    logo = plan.get("logo") if plan.get("logo_path") else None
    texts = plan.get("text_wm") or []
    if not half and not logo and not texts:
        return None, ""
    scale, _, _ = _scale_filter(plan, dims)
    if half:
        prefix = (plan["video"] + ",") if plan["video"] else ""
        graph = (f"[0:v]{prefix}split=2[topHalf][bottomHalf];"
                 f"[topHalf]crop=iw:ih/2:0:0,setpts={1 / 1.005:.3f}*PTS[topFast];"
                 f"[bottomHalf]crop=iw:ih/2:0:ih/2[bottomKeep];"
                 f"[topFast][bottomKeep]vstack,{scale}[base]")
    else:
        prefix = (plan["video"] + ",") if plan["video"] else ""
        graph = f"[0:v]{prefix}{scale}[base]"
    label = "base"
    if logo:
        w_frac = float(logo.get("w_frac", 0.1))
        opacity = float(logo.get("opacity", 1.0))
        max_w = max(1, round((out_w or int(dims.get("width") or 1080)) * w_frac))
        x = int(round((out_w or int(dims.get("width") or 1080)) * float(logo.get("x_frac", 0.85))))
        y = int(round((out_h or int(dims.get("height") or 1920)) * float(logo.get("y_frac", 0.85))))
        fmt = "format=rgba" + (f",colorchannelmixer=aa={opacity:.3f}" if opacity < 1 else "")
        graph += (f";[1:v]scale=w='min({max_w}\\,iw)':h=-1,{fmt}[logo];"
                  f"[base][logo]overlay=x={x}:y={y}:format=auto[vlogo]")
        label = "vlogo"
    if texts:
        dt = _drawtext_chain(texts, workdir)
        graph += f";[{label}]{dt}[vout]"
        label = "vout"
    if label != "vout":
        # A base/vlogo chain needs its output label consumed by -map.
        graph = graph.replace(f"[{label}]", "[vout]", 1) if label == "base" else graph
        if label == "vlogo":
            graph += ";[vlogo]null[vout]"
    return graph, "vout"


def _ffmpeg_args(plan: dict, o: dict, dims: dict, seed: int, out_path: Path, workdir: Path,
                 preview: bool = False, has_audio: bool = True, duration: float | None = None) -> list[str]:
    src_w, src_h = int(dims.get("width") or 0), int(dims.get("height") or 0)
    scale, out_w, out_h = _scale_filter(plan, dims)
    src_duration = float(duration or dims.get("duration") or 0)
    preview_dur = min(PREVIEW_SECONDS, src_duration) if preview else None
    preview_start = max(0.0, src_duration / 2 - preview_dur / 2) if preview and preview_dur else 0.0
    trim_start = 0.0 if preview else float(plan.get("trim_start") or 0)
    trim_end = 0.0 if preview else float(plan.get("trim_end") or 0)
    args = ["-y", "-hide_banner", "-loglevel", "error", "-nostats", "-progress", "pipe:1"]
    if preview and preview_start:
        args += ["-ss", f"{preview_start:.3f}"]
    elif trim_start:
        args += ["-ss", f"{trim_start:.3f}"]
    args += ["-i", str(plan.get("source_path") or dims.get("path") or "")]
    logo_input = bool(plan.get("logo_path"))
    if logo_input:
        args += ["-i", plan["logo_path"]]
    if preview and preview_dur is not None:
        args += ["-t", f"{preview_dur:.3f}"]
    elif trim_start and trim_end:
        new_d = max(0.1, src_duration - trim_start - trim_end)
        args += ["-t", f"{new_d:.3f}"]
    if plan["strip_metadata"] and not preview:
        args += ["-map_metadata", "-1", "-metadata", f"title=VID_{int(time.time() * 1000)}",
                 "-metadata", "comment=", "-metadata", "description=", "-metadata", "encoder=custom"]

    # Keep-first-N-seconds path: first part untouched, the rest passes the filter graph.
    skip = int(plan.get("skipInitialSeconds") or 0)
    use_skip = (not preview) and skip > 0 and src_duration > skip and not logo_input and not plan.get("text_wm")
    if use_skip:
        reframe = out_w and out_h and (out_w != src_w or out_h != src_h)
        part1_vf = "setsar=1"
        if reframe:
            flags = _pick_scale_flags(src_w, src_h, out_w, out_h)
            part1_vf = (f"scale={out_w}:{out_h}:force_original_aspect_ratio=increase:flags={flags},"
                        f"setsar=1,crop={out_w}:{out_h}")
        part2_vf = (plan["video"] + "," if plan["video"] else "") + scale
        graph = (f"[0:v]trim=0:{skip},setpts=PTS-STARTPTS,{part1_vf}[v0];"
                 f"[0:v]trim={skip},setpts=PTS-STARTPTS,{part2_vf}[v1];"
                 f"[v0][v1]concat=n=2:v=1:a=0[vout]")
        a_graph = ""
        if has_audio:
            a_part = (f"[0:a]atrim=0:{skip},asetpts=PTS-STARTPTS[a0];"
                      f"[0:a]atrim={skip},asetpts=PTS-STARTPTS")
            if plan["audio"]:
                a_part += f",{plan['audio']}[a1]"
            else:
                a_part += "[a1]"
            a_graph = f";{a_part};[a0][a1]concat=n=2:v=0:a=1[aout]"
        args += ["-filter_complex", graph + a_graph, "-map", "[vout]"]
        args += ["-map", "[aout]"] if has_audio else ["-map", "0:a?"]
        _encode_args(args, plan, o, dims, seed, preview, has_audio)
        args += ["-movflags", "+faststart", str(out_path)]
        return args

    graph, _label = _video_graph(plan, o, dims, workdir, out_w, out_h)
    if graph is not None:
        if plan["audio"] and has_audio:
            graph += f";[0:a]{plan['audio']}[aout]"
            args += ["-filter_complex", graph, "-map", "[vout]", "-map", "[aout]"]
        else:
            args += ["-filter_complex", graph, "-map", "[vout]"]
            if has_audio:
                args += ["-map", "0:a?"]
        if logo_input:
            pass  # input 1 is already the logo; filter_complex references [1:v].
    else:
        args += ["-vf", (plan["video"] + "," if plan["video"] else "") + scale]
        if plan["audio"] and has_audio:
            args += ["-af", plan["audio"]]
    _encode_args(args, plan, o, dims, seed, preview, has_audio)
    args += ["-movflags", "+faststart", str(out_path)]
    return args


def _encode_args(args: list[str], plan: dict, o: dict, dims: dict, seed: int, preview: bool,
                 has_audio: bool) -> None:
    if preview:
        args += ["-fps_mode", "vfr", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
                 "-threads", "0"]
        if has_audio:
            args += ["-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2"]
        else:
            args += ["-an"]
        return
    settings = _encode_settings(o, dims, plan)
    r = _rng(seed, 30)
    if plan["re_encode"]:
        crf = settings["crf"] + (1 if r.random() > 0.5 else -1)
        args += ["-fps_mode", "vfr", "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf),
                 "-profile:v", "high", "-level", "4.1", "-pix_fmt", "yuv420p",
                 "-maxrate", settings["maxrate"], "-bufsize", settings["bufsize"], "-threads", "0"]
    else:
        args += ["-fps_mode", "vfr", "-c:v", "libx264", "-preset", settings["preset"],
                 "-crf", str(settings["crf"]), "-profile:v", "main", "-level", "4.0", "-pix_fmt", "yuv420p",
                 "-maxrate", settings["maxrate"], "-bufsize", settings["bufsize"], "-threads", "0"]
    if plan["gop_randomize"]:
        args += ["-g", str(36 + r.randint(0, 59)), "-keyint_min", str(12 + r.randint(0, 23)),
                 "-bf", str(2 + r.randint(0, 3)), "-sc_threshold", "0"]
    else:
        args += ["-g", "48", "-keyint_min", "24", "-bf", "2"]
    if plan.get("fps_target") and plan.get("skip_initial_seconds"):
        args += ["-r", str(plan["fps_target"])]
    if has_audio:
        args += ["-c:a", "aac", "-b:a", settings["audio"], "-ar", "44100", "-ac", "2"]
    else:
        args += ["-an"]


def _run_ffmpeg(args: list[str], jid: int | None = None, duration: float = 0.0,
                on_progress=None) -> str:
    """Runs FFmpeg, parses -progress output and lets a stop request terminate the child."""
    args = [config.ffmpeg(), *args]
    proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            encoding="utf-8", errors="replace", bufsize=1)
    err_chunks: list[str] = []

    def read_err() -> None:
        if proc.stderr:
            err_chunks.append(proc.stderr.read())

    t = threading.Thread(target=read_err, daemon=True)
    t.start()
    stopped = False
    try:
        if proc.stdout:
            for line in proc.stdout:
                if jid is not None and jid in _stop:
                    stopped = True
                    try:
                        proc.terminate()
                    except OSError:
                        pass
                    break
                line = line.strip()
                if line.startswith("out_time_ms=") or line.startswith("out_time_us="):
                    try:
                        us = int(line.split("=", 1)[1])
                        if duration > 0 and on_progress:
                            on_progress(max(0.0, min(0.995, us / 1_000_000 / duration)))
                    except ValueError:
                        pass
        code = proc.wait()
        t.join(timeout=2)
        if stopped or (jid is not None and jid in _stop):
            raise Stopped(tr("Stopped"))
        err = "".join(err_chunks)
        if code != 0:
            raise RuntimeError((err or f"FFmpeg exited with code {code}").strip()[-1200:])
        if on_progress:
            on_progress(1.0)
        return err
    finally:
        if proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    proc.kill()
                except OSError:
                    pass


# ---------- jobs and worker ----------
_jobs: "queue.Queue[tuple[int, str]]" = queue.Queue()
_stop: set[int] = set()
_worker: threading.Thread | None = None
_queued: set[int] = set()


def _check(jid: int) -> None:
    if jid in _stop:
        raise Stopped(tr("Stopped"))


def _progress(jid: int, step: str, pct: float, message: str | None = None) -> None:
    _check(jid)
    fields = {"step": step, "pct": round(max(0.0, min(pct, 100.0)), 1)}
    if message:
        fields["message"] = message[:300]
    update(jid, **fields)


def _ensure_worker() -> None:
    global _worker
    with _lock:
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_work, name="optimize", daemon=True)
            _worker.start()


def _work() -> None:
    while True:
        jid, kind = _jobs.get()
        try:
            if kind == "run":
                cur = get(jid)
                if cur and cur["status"] == "queued":
                    _render_job(jid)
        except Exception as e:  # noqa: BLE001 — _render_job saves its own errors; keep the worker alive
            print(f"motio: optimize {jid}: {e}")
        finally:
            with _lock:
                _queued.discard(jid)
            _jobs.task_done()


def _insert(**fields) -> int:
    now = time.time()
    with _lock, db.conn() as c:
        jid = c.execute(
            "INSERT INTO optimize_job (link, clip_id, title, status, step, pct, message, meta, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (fields.get("link") or None, fields.get("clip_id") or None, fields.get("title") or "",
             fields.get("status") or "draft", fields.get("step") or "source", 0,
             fields.get("message") or "", json.dumps(fields.get("meta") or {}, ensure_ascii=False), now, now),
        ).lastrowid
    return int(jid)


def _seed() -> int:
    return random.SystemRandom().randrange(1, 2**31 - 1)


def _base_meta(options: dict, seed: int | None = None, preset: str = "") -> dict:
    o = normalize_options(options)
    return {"options": o, "seed": int(seed if seed is not None else _seed()), "preset": preset}


def _clone_source(old: dict, dest_dir: Path) -> dict:
    src = old["meta"].get("source") or {}
    p = config.DATA / src["path"] if src.get("path") else None
    if not p or not p.is_file():
        raise RuntimeError(tr("The source file is missing: run the job again from Source"))
    dest_dir.mkdir(parents=True, exist_ok=True)
    out = dest_dir / ("source" + (p.suffix or ".mp4"))
    if out.resolve() != p.resolve():
        if out.exists():
            out.unlink()
        try:
            out.hardlink_to(p)
        except OSError:
            shutil.copy2(p, out)
    meta = {k: v for k, v in src.items() if k not in ("path", "size")}
    meta["path"] = _rel(out)
    return meta


def create(link: str = "", clip_id: str = "", source_job_id: int | None = None,
           options: dict | None = None, preset: str = "", title: str = "", run: bool = False) -> int:
    """Creates a job.  ``run=False`` leaves a draft (the UI's source library); ``run=True`` queues it."""
    link = (link or "").strip()
    clip = None
    if clip_id:
        clip = db.get_clip(clip_id)
        if not clip:
            raise LookupError(tr("Source not found"))
        if not link:
            link = clip["url"]
    old = None
    if source_job_id is not None:
        old = get(int(source_job_id))
        if not old:
            raise LookupError(tr("Optimizer job not found"))
    if link and (not link.startswith(("http://", "https://")) or len(link) > 2000 or any(ch.isspace() for ch in link)):
        raise ValueError(tr("Paste one link to the video (https://…)"))
    if not link and not clip and not old:
        raise ValueError(tr("Choose a video or paste a link"))
    o = normalize_options(options)
    meta = _base_meta(o, preset=preset or str(o.get("preset") or ""))
    if clip:
        meta["source"] = {"title": clip.get("title") or "", "uploader": clip.get("uploader") or "",
                          "platform": clip.get("site") or "", "url": clip.get("url") or link}
        title = title or clip.get("title") or ""
    if old:
        title = title or old.get("title") or ""
        # The folder name is known only after the insert, so make the row first and copy into it.
        jid = _insert(link=link, clip_id=clip_id, title=title, status="draft", step="source", meta=meta)
        try:
            new_folder = folder(jid)
            meta["source"] = _clone_source(old, new_folder)
            meta["reuse_of"] = int(old["id"])
            update(jid, meta=meta)
        except Exception:
            delete(jid, force=True)
            raise
    else:
        jid = _insert(link=link, clip_id=clip_id, title=title, status="draft", step="source", meta=meta)
    if run:
        start(jid)
    return jid


ALLOWED_UPLOAD_EXTS = (".mp4", ".mov", ".mkv", ".webm", ".avi", ".flv", ".m4v", ".ts", ".mts", ".3gp")


def create_upload(src: BinaryIO, filename: str, options: dict | None = None, preset: str = "",
                  run: bool = False) -> int:
    name = Path(filename or "video.mp4").name
    ext = Path(name).suffix.lower()
    if ext not in ALLOWED_UPLOAD_EXTS:
        raise ValueError(tr("The uploaded file is not a video"))
    o = normalize_options(options)
    title = Path(name).stem or "video"
    meta = _base_meta(o, preset=preset or str(o.get("preset") or ""))
    jid = _insert(title=title, status="draft", step="source", meta=meta)
    dest = folder(jid) / ("source" + ext)
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("wb") as out:
            shutil.copyfileobj(src, out, length=1024 * 1024)
        p = probe(dest)
        if not p["width"] or not p["height"]:
            raise ValueError(tr("The source video has no picture"))
        meta["source"] = {"path": _rel(dest), "title": title, "uploader": "", "platform": "", "url": "", **p}
        update(jid, title=title, meta=meta)
    except Exception:
        try:
            shutil.rmtree(folder(jid), ignore_errors=True)
        finally:
            with _lock, db.conn() as c:
                c.execute("DELETE FROM optimize_job WHERE id=?", (jid,))
        raise
    if run:
        start(jid)
    return jid


def start(jid: int, options: dict | None = None, preset: str | None = None) -> dict:
    d = get(jid)
    if not d:
        raise LookupError(tr("Optimizer job not found"))
    if options is not None or preset is not None:
        meta = {}
        if options is not None:
            meta["options"] = normalize_options(options)
        if preset is not None:
            meta["preset"] = preset
        d = update(jid, meta=meta)
    with _lock:
        if jid in _queued or d["status"] in ("queued", "running"):
            raise RuntimeError(tr("The video is already being optimized"))
        _queued.add(jid)
        _stop.discard(jid)
    source_ready = bool((d["meta"].get("source") or {}).get("path"))
    step = "render" if source_ready else "source"
    d = update(jid, status="queued", step=step, pct=0, error=None, message=tr("Waiting for its turn"))
    _jobs.put((jid, "run"))
    _ensure_worker()
    return d


def stop(jid: int) -> dict:
    d = get(jid)
    if not d:
        raise LookupError(tr("Optimizer job not found"))
    if d["status"] in ("queued", "running"):
        _stop.add(jid)
        if d["status"] == "queued":
            _queued.discard(jid)
            d = update(jid, status="stopped", message=tr("Stopped"))
    return d


def delete(jid: int, *, force: bool = False) -> None:
    d = get(jid)
    if not d:
        raise LookupError(tr("Optimizer job not found"))
    if not force and d["status"] in ("queued", "running"):
        raise RuntimeError(tr("Stop the job before deleting it"))
    with _lock:
        _queued.discard(jid)
        _stop.discard(jid)
        with db.conn() as c:
            c.execute("DELETE FROM optimize_job WHERE id=?", (jid,))
    shutil.rmtree(folder(jid), ignore_errors=True)


def recover() -> None:
    """At engine start, a job left queued/running by a stopped engine is marked stopped (continue by hand)."""
    with db.conn() as c:
        ids = [r[0] for r in c.execute("SELECT id FROM optimize_job WHERE status IN ('queued', 'running')")]
    for jid in ids:
        update(jid, status="stopped", message=tr("Motio stopped while this job was running: continue it"))


def _prepare_source(jid: int) -> dict:
    d = get(jid)
    if not d:
        raise LookupError(tr("Optimizer job not found"))
    src = d["meta"].get("source") or {}
    p = config.DATA / src["path"] if src.get("path") else None
    if p and p.is_file():
        return src
    _check(jid)
    dest_dir = folder(jid)
    dest_dir.mkdir(parents=True, exist_ok=True)
    info = None
    if d.get("clip_id"):
        try:
            from . import dub
            info = dub._from_connector(d["clip_id"], dest_dir / "source")
        except Exception:
            info = None
        if info and info.get("path"):
            p = Path(info["path"])
    if not p or not p.is_file():
        if not d.get("link"):
            raise RuntimeError(tr("The source file is missing: run the job again from Source"))
        from . import search

        def hook(st: dict) -> None:
            if st.get("status") == "downloading":
                total = st.get("total_bytes") or st.get("total_bytes_estimate") or 0
                if total:
                    _progress(jid, "source", min(10.0, st.get("downloaded_bytes", 0) / total * 10.0))
                else:
                    _check(jid)

        _progress(jid, "source", 0, tr("Downloading the source video"))
        info = search.download(d["link"], dest_dir, cookies=True, hooks=[hook], max_mb=8000)
        p = Path(info["path"])
    _progress(jid, "source", 10, tr("Reading the source video"))
    p = p.resolve()
    info2 = probe(p)
    if not info2["width"] or not info2["height"]:
        raise RuntimeError(tr("The source video has no picture"))
    old = d["meta"].get("source") or {}
    found = info or {}
    source = {
        "path": _rel(p),
        "title": old.get("title") or found.get("title") or d.get("title") or "",
        "uploader": old.get("uploader") or found.get("uploader") or "",
        "platform": old.get("platform") or found.get("platform") or "",
        "url": old.get("url") or found.get("url") or d.get("link") or "",
        **info2,
    }
    title = d.get("title") or source["title"]
    update(jid, title=title, meta={"source": source})
    return source


def _shuffle_after_20s(src: Path, dst: Path, seed: int, info: dict, plan: dict) -> None:
    """POIIKY's randomEraseShuffle: keep the first 20 s, reorder 1.4-4.2 s chunks after it."""
    duration = float(info.get("duration") or 0)
    if duration <= 22:
        shutil.copy2(src, dst)
        return
    rng = _rng(seed, 31)
    head = min(20.0, duration)
    segs: list[tuple[float, float]] = []
    cursor = head
    while cursor + 1.4 < duration - 0.5 and len(segs) < 200:
        length = min(rng.uniform(1.4, 4.2), duration - cursor)
        segs.append((cursor, cursor + length))
        cursor += length
    order = list(range(len(segs)))
    for i in range(len(order) - 1, 0, -1):
        j = rng.randint(0, i)
        order[i], order[j] = order[j], order[i]
    if not segs:
        shutil.copy2(src, dst)
        return
    w = max(2, int(info.get("width") or 0) // 2 * 2)
    h = max(2, int(info.get("height") or 0) // 2 * 2)
    parts = [f"[0:v]trim=0:{head:.3f},setpts=PTS-STARTPTS,scale={w}:{h}:force_original_aspect_ratio=disable[vhead]"]
    a_parts = []
    if info.get("has_audio"):
        a_parts.append(f"[0:a]atrim=0:{head:.3f},asetpts=PTS-STARTPTS[ahead]")
    for idx, (s, e) in enumerate(segs):
        parts.append(f"[0:v]trim={s:.3f}:{e:.3f},setpts=PTS-STARTPTS,scale={w}:{h}:force_original_aspect_ratio=disable[v{idx}]")
        if info.get("has_audio"):
            a_parts.append(f"[0:a]atrim={s:.3f}:{e:.3f},asetpts=PTS-STARTPTS[a{idx}]")
    v_inputs = "[vhead]" + "".join(f"[v{i}]" for i in order)
    graph = ";".join(parts + [f"{v_inputs}concat=n={len(order) + 1}:v=1:a=0[vout]"])
    if info.get("has_audio"):
        a_inputs = "[ahead]" + "".join(f"[a{i}]" for i in order)
        graph += ";" + ";".join(a_parts + [f"{a_inputs}concat=n={len(order) + 1}:v=0:a=1[aout]"])
    args = ["-y", "-hide_banner", "-loglevel", "error", "-i", str(src), "-filter_complex", graph, "-map", "[vout]"]
    args += ["-map", "[aout]"] if info.get("has_audio") else ["-map", "0:a?"]
    args += ["-c:v", "libx264", "-preset", "fast", "-crf", "22", "-pix_fmt", "yuv420p", "-threads", "0"]
    args += ["-c:a", "aac", "-b:a", "160k"] if info.get("has_audio") else ["-an"]
    args += ["-movflags", "+faststart", str(dst)]
    _run_ffmpeg(args, duration=duration)


def _preview(jid: int, options: dict | None = None) -> dict:
    d = get(jid)
    if not d:
        raise LookupError(tr("Optimizer job not found"))
    if d["status"] in ("queued", "running"):
        raise RuntimeError(tr("The video is already being optimized"))
    if options is not None:
        opts = normalize_options(options)
        d = update(jid, meta={"options": opts})
    else:
        opts = normalize_options(d["meta"].get("options") or {})
    src = _prepare_source(jid)
    d = get(jid) or d
    p = config.DATA / src["path"]
    if not p.is_file():
        raise RuntimeError(tr("The source file is missing: run the job again from Source"))
    dims = {**src, "path": str(p)}
    seed = int(d["meta"].get("seed") or 0)
    workdir = folder(jid)
    plan = build_filters(opts, src.get("duration"), dims, seed, workdir)
    plan["source_path"] = str(p)
    out = workdir / "preview.mp4"
    tmp = workdir / f".preview-{uuid.uuid4().hex}.mp4"
    args = _ffmpeg_args(plan, opts, dims, seed, tmp, workdir, preview=True,
                        has_audio=bool(src.get("has_audio")), duration=src.get("duration"))
    _run_ffmpeg(args)
    tmp.replace(out)
    prev = {"path": _rel(out), "at": time.time(), "duration": min(PREVIEW_SECONDS, float(src.get("duration") or 0))}
    update(jid, meta={"preview": prev, "options": opts})
    return prev


def _render_job(jid: int) -> None:
    d = get(jid)
    if not d:
        return
    update(jid, status="running", error=None)
    try:
        _check(jid)
        _progress(jid, "source", 0, tr("Preparing the source video"))
        src = _prepare_source(jid)
        d = get(jid) or d
        p = config.DATA / src["path"]
        if not p.is_file():
            raise RuntimeError(tr("The source file is missing: run the job again from Source"))
        dims = {**src, "path": str(p)}
        opts = normalize_options(d["meta"].get("options") or {})
        seed = int(d["meta"].get("seed") or 0)
        workdir = folder(jid)
        plan = build_filters(opts, src.get("duration"), dims, seed, workdir)
        plan["source_path"] = str(p)
        # randomTrimEdges shortens the clip; progress uses the effective duration.
        eff_duration = max(0.1, float(src.get("duration") or 0) - plan["trim_start"] - plan["trim_end"])
        if plan["skip_initial_seconds"] and float(src.get("duration") or 0) > plan["skip_initial_seconds"]:
            eff_duration = float(src.get("duration") or 0)
        out_path = workdir / "output.mp4"
        tmp = workdir / f".output-{uuid.uuid4().hex}.mp4"
        has_audio = bool(src.get("has_audio"))
        if not has_audio:
            plan["audio"] = ""
        args = _ffmpeg_args(plan, opts, dims, seed, tmp, workdir, preview=False,
                            has_audio=has_audio, duration=src.get("duration"))
        try:
            _run_ffmpeg(args, jid=jid, duration=eff_duration,
                        on_progress=lambda f: _progress(jid, "render", 10 + 90 * f))
        except Stopped:
            raise
        except RuntimeError as e:
            msg = str(e)
            if has_audio and any(x in msg for x in ("Qavg", "queue on closing", "Conversion failed", "4294967274",
                                                    "Error while opening encoder", "Invalid argument")):
                # Some builds reject an aggressive audio chain: retry the picture only.
                update(jid, log=tr("Audio filter failed, retrying without sound"))
                plan_n = dict(plan)
                plan_n["audio"] = ""
                args_n = _ffmpeg_args(plan_n, opts, dims, seed, tmp, workdir, preview=False,
                                      has_audio=False, duration=src.get("duration"))
                _run_ffmpeg(args_n, jid=jid, duration=eff_duration,
                            on_progress=lambda f: _progress(jid, "render", 10 + 90 * f))
                has_audio = False
                update(jid, meta={"audio_dropped": True})
            else:
                raise
        _check(jid)
        if plan["random_erase_shuffle"]:
            _progress(jid, "render", 96, tr("Shuffling the timeline"))
            shuf = workdir / f".shuffle-{uuid.uuid4().hex}.mp4"
            _shuffle_after_20s(tmp, shuf, seed, src, plan)
            shuf.replace(tmp)
        tmp.replace(out_path)
        out_info = probe(out_path)
        warnings = list(plan.get("warnings") or [])
        if opts["ensureMinDuration"] and out_info["duration"] and out_info["duration"] < 60:
            warnings.append("the source is shorter than 60 s")
        output = {
            "path": _rel(out_path), "size": out_info["size"], "width": out_info["width"],
            "height": out_info["height"], "duration": out_info["duration"], "fps": out_info["fps"],
            "has_audio": out_info["has_audio"], "encoder": "cpu",
        }
        update(jid, status="done", step="render", pct=100, message=tr("Done"),
               meta={"output": output, "filters": plan["used"], "warnings": warnings,
                     "audio_dropped": bool(src.get("has_audio")) and not has_audio,
                     "download_name": _download_name(d.get("title") or "", opts["customName"], jid)})
    except Stopped:
        update(jid, status="stopped", message=tr("Stopped"))
    except Exception as e:  # noqa: BLE001 — every failure is shown in the job
        update(jid, status="failed", error=str(e)[:1200], message=tr("Failed"),
               log=tr("Optimization failed: {error}", error=str(e)[:300]))
