"""Settings → App & engine → Tools: what the dub and the downloads need on this machine, checked in one place (owner,
2026-12-29, from Poiiky's "Quản lý Model AI"): FFmpeg and FFprobe (path and version), the JavaScript runtime yt-dlp
needs for YouTube, Google Chrome (TikTok, Facebook, Douyin pages), the listening program and model (tinyasr, or
Whisper), the MDX-Net model that separates the voice from the music, and the GPU (Whisper only). "Download models now"
fetches the models before the first dub instead of during it. Nothing is installed outside Motio's own data and cache
folders.
"""
import subprocess
import threading
import time

from . import asr, config, separate

_lock = threading.Lock()
_fetch: dict = {"status": "idle", "message": None, "error": None, "at": None}


def _version(path: str | None, flag: str = "-version") -> str | None:
    if not path:
        return None
    try:
        out = subprocess.run([path, flag], capture_output=True, text=True, timeout=15,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return None
    line = (out.stdout or out.stderr or "").strip().splitlines()
    return line[0][:120] if line else None


def _whisper_repo() -> tuple[str, str]:
    """(engine, model) the dub listens with: ("tinyasr", the files of its first dub) or (Whisper's engine, Hugging
    Face repo or faster-whisper name)."""
    if asr.engine() == "tinyasr":
        return "tinyasr", " + ".join(n.split(".")[0] for n in asr.tinyasr_basics())
    return asr.whisper_engine(), asr.model_name()


def whisper_ready() -> bool:
    """The listening program and model are on this machine (named for Whisper, the engine it was first)."""
    engine, name = _whisper_repo()
    if engine == "tinyasr":
        return asr.tinyasr_ready()
    try:
        if engine == "mlx-whisper":
            from huggingface_hub import snapshot_download
            snapshot_download(name, local_files_only=True)
        else:
            from faster_whisper.utils import download_model
            download_model(name, local_files_only=True)
        return True
    except Exception:
        return False


def gpu() -> dict:
    """{"kind": "cuda" | "metal" | None, "name", "usable", "problem"}: the GPU, and whether Whisper really runs on
    it (a card that cannot, like a GTX 1050 without float16 or the CUDA 12 libraries, leaves Whisper on the CPU)."""
    if asr.engine() == "tinyasr":  # tinyasr runs on the CPU: no GPU to use
        return {"kind": None, "name": None, "usable": False, "problem": None}
    if config.IS_APPLE_SILICON:
        return {"kind": "metal", "name": "Apple Silicon", "usable": True, "problem": None}
    state = asr.device_state()
    if state["gpu"]:
        return {"kind": "cuda", "name": "NVIDIA CUDA", "usable": state["device"] == "cuda", "problem": state["problem"]}
    return {"kind": None, "name": None, "usable": False, "problem": None}


def _runs_on() -> dict:
    """{"device", "compute_type"}: where the dub's Whisper runs (cpu, cuda or metal) and in which precision."""
    state = asr.device_state()
    return {"device": state["device"], "compute_type": state["compute_type"]}


def check() -> dict:
    """Every tool's state now. Each: {ok, path, version, note}."""
    ffmpeg = config.find("ffmpeg")
    ffprobe = config.find("ffprobe")
    js = next(iter(config.js_runtimes().items()), (None, {}))
    try:
        from . import chrome
        browser = chrome.find()
    except Exception:
        browser = None
    engine, name = _whisper_repo()
    g = gpu()
    with _lock:
        fetch = dict(_fetch)
    return {
        "ffmpeg": {"ok": bool(ffmpeg), "path": ffmpeg, "version": _version(ffmpeg)},
        "ffprobe": {"ok": bool(ffprobe), "path": ffprobe, "version": _version(ffprobe)},
        "js_runtime": {"ok": bool(js[0]), "path": js[1].get("path"), "version": _version(js[1].get("path"),
                                                                                         "--version"),
                       "name": js[0]},
        "chrome": {"ok": bool(browser), "path": str(browser) if browser else None},
        "whisper": {"ok": whisper_ready(), "engine": engine, "model": name, **_runs_on()},
        "separation": {"ok": separate.model_ready(), "model": separate.MODEL_FILE,
                       "size_mb": round(separate.MODEL_BYTES / 1e6)},
        "gpu": {"ok": bool(g["kind"]) and g["usable"], **g},
        "download": fetch,
        "checked_at": time.time(),
    }


def _set(**kw) -> None:
    with _lock:
        _fetch.update(kw, at=time.time())


def _download() -> None:
    try:
        _set(status="running", message="separation", error=None)
        separate.ensure_model()
        engine, name = _whisper_repo()
        _set(message="whisper")
        if engine == "tinyasr":
            asr.download_tinyasr()
        elif engine == "mlx-whisper":
            from huggingface_hub import snapshot_download
            snapshot_download(name)
        else:
            from faster_whisper.utils import download_model
            download_model(name)
        _set(status="done", message=None)
    except Exception as e:
        _set(status="failed", message=None, error=str(e)[:300])


def download_models() -> dict:
    """Fetch the Whisper and separation models in the background (once at a time)."""
    with _lock:
        if _fetch["status"] == "running":
            return dict(_fetch)
        _fetch.update(status="running", message=None, error=None, at=time.time())
    threading.Thread(target=_download, daemon=True, name="motio-models").start()
    with _lock:
        return dict(_fetch)
