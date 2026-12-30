"""Bóc lời của phim lồng tiếng: tinyasr (mặc định, mọi máy, CPU) hoặc Whisper (mlx-whisper trên Mac Apple Silicon,
faster-whisper ở nơi khác) khi ASR_ENGINE=whisper. Có cache JSON cạnh file.

tinyasr (owner 2026-12-30: "Thay thế tinyasr cho whisper ... dùng cái này cho motio thay vì whisper"): the program
in asr/ (`motio-asr`, tools/build_asr.py, bundled in bin/ like FFmpeg), run as its own process; its model files
(~35 MB a language, int4) download once into data/models/tinyasr/, checked by SHA-256. tinylid picks the spoken
language unless ASR_LANGUAGE names it.
"""
import gzip
import hashlib
import json
import os
import subprocess
import threading
from pathlib import Path

from . import config
from .i18n import tr

# tinyasr (github.com/dkaraush/tinyasr, Apache-2.0): the library the program in asr/ is built from, and the model files
# it reads, at one commit (a model file is read only by the library version it was made for)
TINYASR_REPO = "https://github.com/dkaraush/tinyasr"
TINYASR_REV = "c2e03f26442ab2e4b9e14c3919a85eede2f86d84"
TINYASR_URL = "https://raw.githubusercontent.com/dkaraush/tinyasr/{rev}/models/{name}.gz"
# SHA-256 and size of each .gz at TINYASR_REV. A recognizer (.tzf) names its languages in its file name.
TINYASR_FILES = {
    "silero_vad.onnx": ("4f4fd094f7d05a852d037c5c190c91fd2c0b87047f4f788da63ad7322e7fbc13", 1936861),
    "tinylid.bin": ("3c5a84e8ef21c8245f07a9fe1f3ea2c0bf1366b2a2db7ecc26668d491ecf8e79", 3878012),
    "zh.tzf": ("5c381dab6ed388ac485c957835e3fe0d67edaebf00c98163b0666dabab478eea", 37248441),
    "yue.tzf": ("8e7cce5aed5c546930259bb7f0eb5073b72194c2a403775b5b30e00c32fec29e", 39728127),
    "en-ru-uk.tzf": ("5215d4e6c90b9c119f1267862d83833ba5b6ea9c28c5df4ebefe4265e26f2f53", 33400935),
    "en-es-it-pt.tzf": ("7f2dcfcf16abd076769291aff538afa48ae08697c1ec69b90c7b9896f28b2e20", 32201841),
    "fr-de.tzf": ("bad824503ae2250abab9004e36e863746e540209e01200a2294314e185a6b226", 32274593),
    "ja.tzf": ("a45ae9ceefd835f445129186d305162ee40a2c7603b2c8bd762e4a51cbb303d7", 38764152),
    "ko.tzf": ("90628502ceb88b0d06f7d47a0d01f2a2c5be7ff5df940050c8a58837396a24f0", 37771646),
    "vi.tzf": ("3181dd5e2382c447fb09e204b90dd43f5cf93d44dab32ee20bb2b162cee139bb", 36794081),
    "th-lo.tzf": ("eb8454822468b5d6b84846cd51ad92b1714278d435cefb818f8b43de68916e5c", 36804890),
    "id-ms.tzf": ("6182c427226c7ac59e92690fb86cde8414eba8ecb41af1d048bfb19d0e552756", 31307751),
    "hi-mr-ur.tzf": ("5f537351717b1770462a9d5b5c073e02a8f861b7610afcf517f7b7127cff3840", 31845599),
    "ar.tzf": ("5fe1ead077de58c3ad899b9ca8f25bf64797872ca8f8a380d41a8ed927e8cbb4", 31288207),
    "tr-az.tzf": ("84120b4649fa4d0d44888ef149d03cac9e4cdfd895d3dd17739f07cc63c85f67", 31313514),
    "pl-cs-sk.tzf": ("571550b959e5214de3d8426db75cf108eda63bb532795200c32f0838fbb91849", 31813790),
    "nl-sv-no-da-is-af.tzf": ("f3953e13b986071c11fc333ae6d9ca973fc0a67e9364fb5203e4ac7082e8d234", 38278216),
    "en-km.tzf": ("3c967ecf85208ef859f8610084df306b844f01a82f072aeda1413f960774d590", 30127841),
    "en-fa.tzf": ("026ec5da9f9eede7619f2c18e1fe2766a389dd6368f998572d2edc7cb9e36411", 30111631),
    "fa.tzf": ("aaec798b1752cac92070a21f76ade1eb5773d118990345006f92891978a81514", 35815700),
    "he.tzf": ("dcda824d137c690816796803af6dfccaab82beb3a1d9387e446803b12aa2d365", 37799563),
    "el.tzf": ("d3f8672c1908d2bcc34c92ee33b32ea89deea0c0e94559b923d5b4a7f3cc2361", 35845004),
    "hu-fi-et.tzf": ("1a9748a89206e1dd0d34111d36e9c26e6ce81118da9258287601adcaaebca353", 37774766),
    "ro-sq.tzf": ("3ded1e7a2330cf38ebabbf1521d90f91ab6f3c32fbf01be009910fc190546d91", 36809390),
    "bg-sr-hr-bs-sl-mk.tzf": ("633afa5ce0d5f8395bf340c40d74135e8c688e9039d7a29b2f3793ceb1fe55a9", 36792926),
    "be.tzf": ("550c75a2e67f7d9a8f9a294a30d174ea3d4e6823035ce7905581f034c406f744", 36771925),
    "lt-lv.tzf": ("908d833e27a77289c20ff114b9567e45836d33eb7b79af037df649906b7d6991", 36807639),
    "ka-hy.tzf": ("28977ea8f4dae34968e1bc8f717dc8c34773fdbad97e5991c4fa369e22e5d73b", 36813389),
    "kk-ky.tzf": ("8cebf29c2f128fbbeed46a93681f47303dc80d0418a723671ba56fe2c2da1f06", 37766871),
    "uz.tzf": ("525696fb30a35ca5adb5615faec55553f451b9c2aa5401b33fa15bec2ae833b6", 34192850),
    "tg.tzf": ("33eaf337b15c98673606e8865be06aa5847c329aed16fd623ac80cdf46592785", 36742404),
    "tk.tzf": ("17c8a03f92f6a80f3d20536fea81b685b8fe801f7b2226c767cf0f27fb27c967", 36778359),
    "tt-ba.tzf": ("ef115fb5378a2dfed47504c39383fb64a57561fdc417044e1732a2959b7feb7c", 37754690),
    "mn.tzf": ("4ad0c074a4996f2e7de27a96504b5967fb53dc218b1c701c7c7b34d87f50f295", 36715471),
    "ku.tzf": ("9036cad19914bbdef6e57e75632c397bfea8a38fa2c247ac07098deb73e4b04a", 36787172),
    "am.tzf": ("51a75b6df8bdc1b1d220015c5a9849499dfe63b8e1c59b7e9d4fa5777f6bb827", 36730123),
    "my.tzf": ("d0deec7b8c745e5f66424c3b98e745d300b0c5f881372a040216dfcbdffda7ce", 35838550),
    "bn.tzf": ("acf676cdf33b97072f83224a5af7af105f1a4d86d7e448b6a4afc5d387cba791", 35834382),
    "gu-bn-pa-si-or-as.tzf": ("5199fb8981ed019731d7baa1b078043607814b9c10ee76f0ef741a4583d9c83d", 38290793),
    "ta-te-kn-ml.tzf": ("650a602c38c3472f0edc7aed79419fa059dc1b8887dc2e49e2333503add04853", 38749394),
}
# A language in several recognizers: the one to use (English: en-ru-uk, the one the benchmark measures for it)
TINYASR_PREFER = {"en": "en-ru-uk.tzf", "fa": "fa.tzf", "bn": "bn.tzf"}
DEFAULT_LANGUAGE = "zh"  # what Motio dubs most: Douyin and Bilibili films
MLX_DEFAULT = "mlx-community/whisper-large-v3-turbo"
FASTER_DEFAULT = "large-v3-turbo"
# Bóc lời không có giới hạn thời gian riêng: nếu nó treo, hàng đợi một-việc-mỗi-lúc đứng mãi. Giới hạn rộng (lần đầu
# còn tải model, CPU chậm): chỉ để không chờ vô hạn.
TIMEOUT_BASE = 60 * 60
TIMEOUT_PER_SECOND = 10


class Stuck(RuntimeError):
    """Bóc lời không trả kết quả trong giới hạn: bước bóc lời lỗi, hàng đợi chạy tiếp."""


def engine() -> str:
    """"tinyasr" (default) or "whisper" (ASR_ENGINE)."""
    return "whisper" if (config.env("ASR_ENGINE") or "").strip().lower() == "whisper" else "tinyasr"


def whisper_engine() -> str:
    return "mlx-whisper" if config.IS_APPLE_SILICON else "faster-whisper"


def engine_name() -> str:
    return "tinyasr" if engine() == "tinyasr" else whisper_engine()


def describe() -> str:
    """The listening engine and model, for Settings: "tinyasr · int4" or "faster-whisper · large-v3-turbo"."""
    return f"{engine_name()} · {'int4' if engine() == 'tinyasr' else model_name()}"


def runs_on() -> str:
    """The engine and where it runs, for the dub's progress line: "tinyasr, CPU" or "faster-whisper, GPU"."""
    if engine() == "tinyasr":
        return "tinyasr, CPU"
    if config.IS_APPLE_SILICON:
        return whisper_engine()
    return f"{whisper_engine()}, {'GPU' if faster_device()[0] == 'cuda' else 'CPU'}"


def model_name() -> str:
    """Whisper's model (WHISPER_MODEL); tên repo mlx-community/* chỉ dùng được với mlx, nơi khác quay về mặc định."""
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
    """What listening runs on here, for Settings → Tools: {device, compute_type, gpu, problem}. tinyasr runs on the
    CPU (int4) and needs no GPU: gpu False."""
    if engine() == "tinyasr":
        return {"device": "cpu", "compute_type": "int4", "gpu": False, "problem": None}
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


# ---- tinyasr ---------------------------------------------------------------------------------------------------------

_files_lock = threading.Lock()


def tinyasr_dir() -> Path:
    """Where tinyasr's model files live, one folder per pinned commit."""
    return config.DATA / "models" / "tinyasr" / TINYASR_REV[:12]


def tinyasr_bin() -> str | None:
    """Motio's tinyasr program (asr/): the bundled bin/, PATH, then asr/bin/ of a source checkout. Named motio-asr, not
    tinyasr, which is another project's command with other arguments."""
    found = config.find("motio-asr")
    if found:
        return found
    own = config.ROOT / "asr" / "bin" / ("motio-asr.exe" if config.IS_WIN else "motio-asr")
    return str(own) if own.is_file() else None


def languages() -> list[str]:
    """The languages tinyasr has a recognizer for (the codes in the .tzf file names), for tinylid to choose among."""
    out: list[str] = []
    for name in TINYASR_FILES:
        if name.endswith(".tzf"):
            out += [c for c in name[:-4].split("-") if c not in out]
    return out


def model_for(lang: str) -> str | None:
    """The recognizer file for a language code ("zh", "uz-Cyrl": its first part), None when tinyasr has none."""
    base = (lang or "").strip().replace("_", "-").split("-")[0].lower()
    if not base:
        return None
    if base in TINYASR_PREFER:
        return TINYASR_PREFER[base]
    if f"{base}.tzf" in TINYASR_FILES:
        return f"{base}.tzf"
    return next((n for n in TINYASR_FILES if n.endswith(".tzf") and base in n[:-4].split("-")), None)


def tinyasr_has(name: str) -> bool:
    return (tinyasr_dir() / name).is_file()


def tinyasr_file(name: str) -> Path:
    """A model file on disk, downloaded and unpacked the first time (the .gz checked against its SHA-256)."""
    out = tinyasr_dir() / name
    if out.is_file():
        return out
    if name not in TINYASR_FILES:
        raise RuntimeError(f"unknown tinyasr file {name}")
    import httpx

    want, size = TINYASR_FILES[name]
    with _files_lock:
        if out.is_file():
            return out
        out.parent.mkdir(parents=True, exist_ok=True)
        part = out.with_name(out.name + f".{os.getpid()}.gz.part")
        try:
            h = hashlib.sha256()
            with httpx.stream("GET", TINYASR_URL.format(rev=TINYASR_REV, name=name), follow_redirects=True,
                              timeout=httpx.Timeout(60, read=120)) as r:
                r.raise_for_status()
                with open(part, "wb") as f:
                    for chunk in r.iter_bytes(1 << 20):
                        h.update(chunk)
                        f.write(chunk)
            if h.hexdigest() != want:
                raise RuntimeError(tr("The listening model {name} did not download correctly (checksum): try again",
                                      name=name))
            unpacked = out.with_name(out.name + f".{os.getpid()}.part")
            with gzip.open(part, "rb") as src, open(unpacked, "wb") as dst:
                while chunk := src.read(1 << 20):
                    dst.write(chunk)
            os.replace(unpacked, out)
        except httpx.HTTPError as e:
            raise RuntimeError(tr("Could not download the listening model {name}: {error}", name=name,
                                  error=str(e)[:200])) from e
        finally:
            for p in out.parent.glob(out.name + f".{os.getpid()}.*part"):
                p.unlink(missing_ok=True)
    return out


def tinyasr_ready() -> bool:
    """The program and the files a first dub needs (VAD, language ID, the Chinese recognizer, or ASR_LANGUAGE's)."""
    return bool(tinyasr_bin()) and all(tinyasr_has(n) for n in tinyasr_basics())


def tinyasr_basics() -> list[str]:
    lang = (config.env("ASR_LANGUAGE") or "").strip()
    names = ["silero_vad.onnx", "tinylid.bin", model_for(lang) or model_for(DEFAULT_LANGUAGE)]
    return [n for n in names if n]


def download_tinyasr() -> None:
    for name in tinyasr_basics():
        tinyasr_file(name)


def _run(args: list[str], limit: float) -> str:
    exe = tinyasr_bin()
    if not exe:
        raise RuntimeError(tr("The listening program tinyasr is missing from this engine: update Motio, or build it "
                              "with tools/build_asr.py"))
    try:
        r = subprocess.run([exe, *args], capture_output=True, text=True, encoding="utf-8", timeout=limit,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired as e:
        raise Stuck(tr("Transcription did not finish after {minutes} min: restart Motio, then continue the dub",
                       minutes=round(limit / 60))) from e
    if r.returncode != 0:
        why = (r.stderr or "").strip().splitlines()
        raise RuntimeError(tr("tinyasr failed: {error}", error=(why[-1] if why else f"exit {r.returncode}")[:300]))
    return r.stdout


def detect_language(wav: Path) -> str | None:
    """The spoken language (tinylid, over the speech of the first minutes), among those tinyasr can recognize."""
    out = _run(["detect", "--lid", str(tinyasr_file("tinylid.bin")), "--vad", str(tinyasr_file("silero_vad.onnx")),
                "--candidates", ",".join(languages()), str(wav)], 30 * 60)
    try:
        return json.loads(out.strip().splitlines()[-1]).get("language")
    except (ValueError, IndexError):
        return None


SENTENCE_END = tuple("。！？!?…")
SOFT_END = tuple("，,、；;：:")
GAP = 0.8  # a pause this long (s) starts a new line
SOFT_AT = 4.0  # a line this long (s) ends at the next comma
LONGEST = 10.0  # and at any word once this long


def lines(pieces: list[list], gap: float = GAP) -> list[dict]:
    """tinyasr's pieces (lists of [text, start, end, join] words) as lines like Whisper's segments: one per sentence,
    cut at a pause, and long sentences at a comma."""
    out: list[dict] = []
    cur: list = []

    def close():
        if cur:
            text = ""
            for w in cur:
                text += w[0] if (w[3] or not text) else " " + w[0]
            out.append({"start": round(float(cur[0][1]), 2), "end": round(float(cur[-1][2]), 2),
                        "text": text.strip()})
            cur.clear()

    for piece in pieces:
        for w in piece:
            text = str(w[0]).strip()
            if not text:
                continue
            w = [text, float(w[1]), float(w[2]), bool(w[3])]
            if cur and w[1] - cur[-1][2] >= gap:
                close()
            cur.append(w)
            took = w[2] - cur[0][1]
            if (text.endswith(SENTENCE_END) or (text.endswith(".") and not w[3])) and took >= 1.0:
                close()
            elif (text.endswith(SOFT_END) and took >= SOFT_AT) or took >= LONGEST:
                close()
        close()  # a piece ends at a pause
    return out


def _tinyasr(wav: Path) -> tuple[list[dict], str | None]:
    limit = time_limit(wav)
    lang = (config.env("ASR_LANGUAGE") or "").strip() or detect_language(wav)
    if not lang:
        return [], None
    model = model_for(lang)
    if not model:
        raise RuntimeError(tr("tinyasr cannot listen to {lang} yet: set the dub's listening engine to Whisper",
                              lang=lang))
    out = _run(["transcribe", "--model", str(tinyasr_file(model)), "--vad", str(tinyasr_file("silero_vad.onnx")),
                "--lang", lang, str(wav)], limit)
    pieces = []
    for row in out.splitlines():
        try:
            pieces.append(json.loads(row)["words"])
        except (ValueError, KeyError, TypeError):
            continue
    return lines(pieces), lang.split("-")[0].lower()


def transcribe(src: Path) -> dict:
    src = Path(src)
    cache = src.with_suffix(".transcript.json")
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    if not has_audio(src):
        result = {"language": None, "segments": []}
    else:
        wav = _wav(src)
        if engine() == "tinyasr":
            segs, lang = _tinyasr(wav)
        else:
            segs, lang = bounded(lambda: _whisper(wav), time_limit(wav))
        result = {"language": lang, "engine": engine_name(), "segments": [s for s in segs if s["text"]]}
    cache.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return result
