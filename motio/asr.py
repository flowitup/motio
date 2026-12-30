"""Bóc lời: mlx-whisper trên Mac Apple Silicon, faster-whisper ở nơi khác. Có cache JSON cạnh file."""
import json
import subprocess
import threading
from pathlib import Path

from . import config
from .i18n import tr

MLX_DEFAULT = "mlx-community/whisper-large-v3-turbo"
FASTER_DEFAULT = "large-v3-turbo"
# Whisper chạy trong tiến trình của engine và không có giới hạn thời gian riêng: nếu nó treo, hàng đợi một-việc-mỗi-lúc
# đứng mãi. Giới hạn rộng (lần đầu còn tải model vài GB, CPU int8 chậm hơn thời gian thực): chỉ để không chờ vô hạn.
TIMEOUT_BASE = 60 * 60
TIMEOUT_PER_SECOND = 10


class Stuck(RuntimeError):
    """Whisper không trả kết quả trong giới hạn: bước bóc lời lỗi, hàng đợi chạy tiếp."""


def engine_name() -> str:
    return "mlx-whisper" if config.IS_APPLE_SILICON else "faster-whisper"


def runs_on() -> str:
    """The engine and where it runs, for the dub's progress line: "faster-whisper, CPU" or "faster-whisper, GPU"."""
    if config.IS_APPLE_SILICON:
        return engine_name()
    return f"{engine_name()}, {'GPU' if faster_device()[0] == 'cuda' else 'CPU'}"


def model_name() -> str:
    """WHISPER_MODEL; tên repo mlx-community/* chỉ dùng được với mlx, nơi khác quay về mặc định faster-whisper."""
    name = config.env("WHISPER_MODEL") or config.env("FASTER_WHISPER_MODEL")
    if config.IS_APPLE_SILICON:
        return name or MLX_DEFAULT
    if not name or name.startswith("mlx-community/"):
        return FASTER_DEFAULT
    return name


CPU = ("cpu", "int8")
# CTranslate2 types worth using on an NVIDIA card, best first. A GTX 10xx (compute 6.x) has no efficient float16, so
# picking float16 whenever a GPU shows up failed every dub on the owner's PC (QA 2026-12-29).
CUDA_TYPES = ("float16", "int8_float16", "int8_float32", "int8")
# The CUDA 12 libraries CTranslate2 4.5+ loads when it first runs a model on the GPU, not when it counts the cards
CUDA_LIBS = {"Windows": ("cublas64_12.dll", "cudnn64_9.dll"), "Linux": ("libcublas.so.12", "libcudnn_ops.so.9")}

# Why the GPU failed in this engine since it started: Whisper then stays on the CPU until a restart
_cuda_failed: dict = {"error": None}


def _cuda_type() -> str | None:
    """The best CTranslate2 type this NVIDIA card runs, None without a card or a usable type."""
    try:
        import ctranslate2
        if ctranslate2.get_cuda_device_count() <= 0:
            return None
        have = ctranslate2.get_supported_compute_types("cuda")
    except Exception:
        return None
    return next((t for t in CUDA_TYPES if t in have), None)


def _has_gpu() -> bool:
    try:
        import ctranslate2
        return ctranslate2.get_cuda_device_count() > 0
    except Exception:
        return False


def _missing_libs() -> list[str]:
    """CUDA libraries the GPU path needs that this machine cannot load (only checked on Windows and Linux)."""
    import ctypes
    import platform
    names = CUDA_LIBS.get(platform.system(), ())
    missing = []
    for name in names:
        try:
            try:  # CTranslate2's own folder first (a wheel may carry them), then the system search path
                import ctranslate2
                own = Path(ctranslate2.__file__).parent / name
                ctypes.CDLL(str(own) if own.exists() else name)
            except ImportError:
                ctypes.CDLL(name)
        except OSError:
            missing.append(name)
    return missing


def cuda_problem() -> str | None:
    """Why Whisper will not use this machine's NVIDIA card, None when it will (or there is no card)."""
    if not _has_gpu():
        return None
    if _cuda_failed["error"]:
        return _cuda_failed["error"]
    if not _cuda_type():
        return "this card has no compute type Whisper can use"
    missing = _missing_libs()
    if missing:
        return "CUDA 12 libraries not found: " + ", ".join(missing)
    return None


def faster_device() -> tuple[str, str]:
    """(device, compute_type) for faster-whisper: the NVIDIA card when it can run Whisper, otherwise the CPU (int8)."""
    kind = _cuda_type()
    if kind and not cuda_problem():
        return "cuda", kind
    return CPU


def device_state() -> dict:
    """What Whisper runs on here, for Settings → Tools: {device, compute_type, gpu, problem}."""
    if config.IS_APPLE_SILICON:
        return {"device": "metal", "compute_type": None, "gpu": True, "problem": None}
    device, kind = faster_device()
    return {"device": device, "compute_type": kind, "gpu": _has_gpu(), "problem": cuda_problem()}


def _wav(src: Path) -> Path:
    out = src.with_suffix(".16k.wav")
    if not out.exists():
        subprocess.run([config.ffmpeg(), "-y", "-v", "error", "-i", str(src), "-vn", "-ac", "1", "-ar", "16000",
                        str(out)], check=True, timeout=20 * 60)
    return out


def samples(wav: Path):
    """The 16 kHz mono 16-bit wav as float32 numbers in [-1, 1], what faster-whisper takes in place of a path."""
    import wave

    import numpy as np

    with wave.open(str(wav), "rb") as w:
        if w.getsampwidth() != 2 or w.getnchannels() != 1:
            raise RuntimeError(f"unexpected wav format: {w.getnchannels()} channels, {w.getsampwidth() * 8} bit")
        raw = w.readframes(w.getnframes())
    return np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0


def has_audio(src: Path) -> bool:
    r = subprocess.run([config.ffprobe(), "-v", "error", "-select_streams", "a", "-show_entries",
                        "stream=index", "-of", "csv=p=0", str(src)], capture_output=True, text=True,
                       timeout=120)
    return bool(r.stdout.strip())


def time_limit(wav: Path) -> float:
    """Giới hạn cho một lần bóc lời, theo độ dài file wav 16 kHz mono 16 bit (32 000 byte mỗi giây)."""
    try:
        seconds = wav.stat().st_size / 32000
    except OSError:
        seconds = 0
    return TIMEOUT_BASE + TIMEOUT_PER_SECOND * seconds


def bounded(fn, limit: float):
    """Chạy fn() trong một luồng phụ và chờ tối đa `limit` giây. Quá giờ: Stuck (luồng phụ là daemon, bị bỏ lại; một
    luồng Python không dừng từ ngoài được, nên lời khuyên là khởi động lại engine)."""
    box: dict = {}

    def work():
        try:
            box["value"] = fn()
        except BaseException as e:  # lỗi của Whisper phải nổi lên ở luồng gọi, không chết lặng trong luồng phụ
            box["error"] = e

    t = threading.Thread(target=work, name="whisper", daemon=True)
    t.start()
    t.join(limit)
    if t.is_alive():
        raise Stuck(tr("Transcription did not finish after {minutes} min: restart Motio, then continue the dub",
                       minutes=round(limit / 60)))
    if "error" in box:
        raise box["error"]
    return box["value"]


_faster: dict = {}
_faster_lock = threading.Lock()


def _load(name: str, device: str, compute_type: str):
    from faster_whisper import WhisperModel
    model = WhisperModel(name, device=device, compute_type=compute_type)
    if device == "cuda":
        # CTranslate2 loads cuBLAS / cuDNN only when the model first runs: run one second of silence now, so a card
        # that cannot run Whisper fails here and the CPU takes over, not halfway through a film
        import numpy as np
        segments, _ = model.transcribe(np.zeros(16000, dtype=np.float32), language="en", vad_filter=False)
        list(segments)
    return model


def _gpu_failed(e: BaseException) -> None:
    _cuda_failed["error"] = (str(e).strip().splitlines() or [type(e).__name__])[0][:200]
    print(f"[motio] Whisper cannot run on the GPU ({_cuda_failed['error']}): using the CPU", flush=True)


def faster_model():
    """Model faster-whisper, nạp một lần cho mỗi (tên, thiết bị): trước đây mỗi nguồn nạp lại từ đĩa. GPU hỏng thì nạp
    lại trên CPU (int8) và nhớ lý do đến khi engine khởi động lại."""
    device, compute_type = faster_device()
    key = (model_name(), device, compute_type)
    with _faster_lock:
        if key not in _faster:
            _faster.clear()  # đổi model trong Cài đặt: bỏ model cũ khỏi bộ nhớ
            try:
                _faster[key] = _load(*key)
            except Exception as e:
                if device != "cuda":
                    raise
                _gpu_failed(e)
                key = (key[0], *CPU)
                _faster[key] = _load(*key)
        return _faster[key]


def _whisper(wav: Path) -> tuple[list[dict], str | None]:
    if config.IS_APPLE_SILICON:
        import mlx_whisper
        config.put_ffmpeg_on_path()
        r = mlx_whisper.transcribe(str(wav), path_or_hf_repo=model_name(),
                                   condition_on_previous_text=False)
        return ([{"start": round(s["start"], 2), "end": round(s["end"], 2), "text": s["text"].strip()}
                 for s in r.get("segments", [])], r.get("language"))
    # faster-whisper opens a path with PyAV's open(metadata_errors=), which PyAV 15+ no longer takes: hand it the
    # 16 kHz samples instead (the wav _wav wrote: mono, 16 bit)
    audio = samples(wav)

    def run():
        it, info = faster_model().transcribe(audio, vad_filter=True)
        return ([{"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip()} for s in it],
                info.language)

    try:
        return run()
    except Exception as e:
        # the card passed the one-second test but failed on the film (out of memory on a small card): again on the CPU
        if _cuda_failed["error"] or faster_device()[0] != "cuda":
            raise
        _gpu_failed(e)
        with _faster_lock:
            _faster.clear()
        return run()


def transcribe(src: Path) -> dict:
    src = Path(src)
    cache = src.with_suffix(".transcript.json")
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    if not has_audio(src):
        result = {"language": None, "segments": []}
    else:
        wav = _wav(src)
        segs, lang = bounded(lambda: _whisper(wav), time_limit(wav))
        result = {"language": lang, "segments": [s for s in segs if s["text"]]}
    cache.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return result
