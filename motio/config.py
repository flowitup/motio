"""Cấu hình chung: đọc .env ở gốc repo, thư mục dữ liệu, tìm binary trên mọi hệ điều hành."""
import os
import platform
import shutil
import sys
from pathlib import Path

from dotenv import load_dotenv

from . import settings
from .i18n import tr

FROZEN = getattr(sys, "frozen", False)  # engine đóng gói bằng PyInstaller
ROOT = Path(sys.executable).parent if FROZEN else Path(__file__).resolve().parent.parent


def _user_data_dir() -> Path:
    """Bản đóng gói không ghi được vào thư mục app: dữ liệu nằm trong thư mục người dùng."""
    home = Path.home()
    if platform.system() == "Darwin":
        return home / "Library/Application Support/Motio"
    if platform.system() == "Windows":
        return Path(os.getenv("APPDATA") or home / "AppData/Roaming") / "Motio"
    return Path(os.getenv("XDG_DATA_HOME") or home / ".local/share") / "motio"


DATA = Path(os.getenv("MOTIO_DATA") or (_user_data_dir() if FROZEN else ROOT / "data"))
load_dotenv(ROOT / ".env")
load_dotenv(DATA / ".env")  # bản đóng gói: .env đặt cạnh dữ liệu (không bắt buộc, nên dùng Cài đặt)
CACHE = DATA / "cache"
DUBS = DATA / "dubs"  # one folder per dubbed film (motio/dub.py)
OPTIMIZE = DATA / "optimize"  # one folder per algorithm-optimizer job (motio/optimize.py)
for _d in (DATA, CACHE, DUBS, OPTIMIZE):
    _d.mkdir(parents=True, exist_ok=True)

IS_MAC = platform.system() == "Darwin"
IS_WIN = platform.system() == "Windows"
IS_APPLE_SILICON = IS_MAC and platform.machine() == "arm64"


def env(key: str, default: str = "") -> str:
    """data/settings.json → biến môi trường / .env → mặc định. Đọc lúc gọi."""
    return (settings.get(key) or default).strip()


def flag(key: str, default: bool = False) -> bool:
    return env(key, "true" if default else "false").lower() in ("1", "true", "yes", "on")


def disk() -> dict | None:
    """Dung lượng ổ chứa thư mục dữ liệu (byte). App nối engine từ xa cần biết máy chủ còn bao nhiêu chỗ."""
    try:
        u = shutil.disk_usage(DATA)
    except OSError:
        return None
    return {"free": u.free, "total": u.total}


# ---------- tìm binary ----------
def _bundled_bin() -> Path:
    """Thư mục bin/ cạnh engine (bản đóng gói) hoặc ở gốc repo (dev)."""
    return ROOT / "bin"


def _search_dirs() -> list[Path]:
    home = Path.home()
    dirs = [_bundled_bin(), home / ".local/bin"]
    if IS_WIN:
        local = Path(os.getenv("LOCALAPPDATA") or home / "AppData/Local")
        appdata = Path(os.getenv("APPDATA") or home / "AppData/Roaming")
        dirs += [local / "Microsoft/WinGet/Links", appdata / "npm",
                 home / "scoop/shims", Path("C:/ProgramData/chocolatey/bin"), Path("C:/ffmpeg/bin")]
    elif IS_MAC:
        dirs += [Path("/opt/homebrew/bin"), Path("/usr/local/bin")]
    else:
        dirs += [Path("/usr/local/bin"), Path("/usr/bin")]
    return dirs


def which(name: str) -> str:
    """MOTIO_<NAME> → bin/ đóng kèm → PATH → các chỗ cài phổ biến. Windows thử .exe/.cmd."""
    override = os.getenv(f"MOTIO_{name.upper()}")
    if override and Path(override).exists():
        return override
    names = [name + ext for ext in (".exe", ".cmd", ".bat", "")] if IS_WIN else [name]
    bundled = _bundled_bin()
    for n in names:
        if (bundled / n).is_file():
            return str(bundled / n)
    for n in names:
        found = shutil.which(n)
        if found:
            return found
    for d in _search_dirs():
        for n in names:
            if (d / n).is_file():
                return str(d / n)
    raise FileNotFoundError(tr("{name} not found", name=name))


def find(name: str) -> str | None:
    try:
        return which(name)
    except FileNotFoundError:
        return None


def ffmpeg() -> str:
    return which("ffmpeg")


JS_RUNTIMES = ("deno", "node", "bun")  # yt-dlp cần một runtime JavaScript (+ gói yt-dlp-ejs) để tải YouTube


def js_runtimes() -> dict:
    """Runtime JavaScript đầu tiên tìm được, theo dạng tham số `js_runtimes` của yt-dlp; {} nếu máy không có."""
    for name in JS_RUNTIMES:
        path = find(name)
        if path:
            return {name: {"path": path}}
    return {}


def ffprobe() -> str:
    return which("ffprobe")


def put_ffmpeg_on_path() -> None:
    """Thư viện gọi `ffmpeg` theo tên (mlx_whisper): thêm thư mục của ffmpeg đã tìm được vào PATH."""
    d = str(Path(ffmpeg()).parent)
    parts = os.environ.get("PATH", "").split(os.pathsep)
    if d not in parts:
        os.environ["PATH"] = os.pathsep.join([d, *parts])


# ---------- font (phụ đề của bản lồng tiếng) ----------
_FONTS = {
    "Darwin": ["/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/Library/Fonts/Arial Bold.ttf"],
    "Windows": ["arialbd.ttf", "segoeuib.ttf"],
    "Linux": ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
              "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"],
}


_CJK_FONTS = {  # for the original line of bilingual captions: Chinese, Japanese, Korean letters
    "Darwin": ["/System/Library/Fonts/PingFang.ttc", "/System/Library/Fonts/STHeiti Medium.ttc",
               "/System/Library/Fonts/Hiragino Sans GB.ttc"],
    "Windows": ["msyhbd.ttc", "msyh.ttc", "simhei.ttf"],
    "Linux": ["/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc",
              "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
              "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"],
}


def _system_fonts(names: list[str]) -> list[str]:
    out = []
    for p in names:
        if platform.system() == "Windows":
            windir = Path(os.getenv("WINDIR") or "C:/Windows")
            out += [str(windir / "Fonts" / p),
                    str(Path(os.getenv("LOCALAPPDATA") or "") / "Microsoft/Windows/Fonts" / p)]
        else:
            out.append(p)
    return out


def cjk_font_candidates() -> list[str]:
    """System fonts with Chinese letters, then the bold Latin ones as a last resort."""
    return _system_fonts(_CJK_FONTS.get(platform.system(), _CJK_FONTS["Linux"])) + font_candidates()


def font_candidates() -> list[str]:
    """Font đậm cho phụ đề, theo thứ tự ưu tiên: FONT_BOLD trong .env, rồi font hệ thống."""
    out = [env("FONT_BOLD")]
    system = platform.system()
    for p in _FONTS.get(system, _FONTS["Linux"]):
        if system == "Windows":
            windir = Path(os.getenv("WINDIR") or "C:/Windows")
            out += [str(windir / "Fonts" / p),
                    str(Path(os.getenv("LOCALAPPDATA") or "") / "Microsoft/Windows/Fonts" / p)]
        else:
            out.append(p)
    return [p for p in out if p]


def _int(key: str) -> int:
    try:
        return max(int(env(key, "0") or 0), 0)
    except ValueError:
        return 0


SOURCE_QUALITIES = (720, 1080, 1440)  # cạnh ngắn (px) của video nguồn khi tải; khung ra 1080×1920 nên 720 bị phóng to
DEFAULT_SOURCE_QUALITY = 1080


def source_short() -> int:
    """Cỡ video nguồn muốn tải theo cạnh ngắn: 1080 = 1920×1080 (ngang) hay 1080×1920 (dọc). Cài đặt SOURCE_QUALITY."""
    try:
        v = int(env("SOURCE_QUALITY", "0") or 0)
    except ValueError:
        v = 0
    return v if v in SOURCE_QUALITIES else DEFAULT_SOURCE_QUALITY


def refresh_every_min() -> int:
    """Tự cập nhật tin mỗi N phút; 0 = tắt (bấm tay)."""
    return _int("REFRESH_EVERY_MIN")
