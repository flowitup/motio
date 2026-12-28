"""Downloaded videos go into the owner's Google Drive (owner, 2026-12-28: "thêm chức năng tải video về là vào google
drive mà tôi setup").

Motio does not talk to Google: `DRIVE_FOLDER` is a folder on the engine's computer that Google Drive for Desktop (or an
rclone mount on a server) keeps in sync, for example `G:\\My Drive\\Motio` on Windows or
`~/Library/CloudStorage/GoogleDrive-<account>/My Drive/Motio` on a Mac. Each downloaded video gets its own folder there
with the video, the source's subtitles and an `info.json`; the Drive client uploads it. `detect()` finds the Drive
folders of this computer so Settings can offer them.

- The download itself still happens in `<data>/connector/` (yt-dlp's `.part` files and FFmpeg do not belong on a synced
  drive), then the finished files are copied: a `.part` name first, renamed once complete, so the Drive client never
  uploads half a file.
- Folder and file names come from other people's titles: they are cut down to letters, digits and a few signs, and the
  result must stay inside `DRIVE_FOLDER`.
"""
import json
import os
import platform
import re
import shutil
import string
import time
from pathlib import Path

from . import config
from .i18n import tr

SUBFOLDER = "Motio"
# "My Drive" as Google Drive for Desktop names it in the owner's languages (it follows the system language)
MY_DRIVE = ("My Drive", "Mon Drive", "Meine Ablage", "Drive của tôi", "Mi unidad", "Il mio Drive")
_UNSAFE = re.compile(r"[^\w\s\-.,()\[\]!&+#]", re.UNICODE)


def folder() -> Path | None:
    """The Drive folder downloads are copied to, or None when Settings has none."""
    v = (config.env("DRIVE_FOLDER") or "").strip()
    return Path(v).expanduser() if v else None


def check_folder(value: str) -> Path:
    """For Settings: a full path on the engine's computer that exists (its last part is made) and takes files."""
    p = Path(value.strip()).expanduser()
    if not p.is_absolute():
        raise ValueError(tr("The Google Drive folder must be a full path, like G:\\My Drive\\Motio"))
    if not p.is_dir():
        if not p.parent.is_dir():
            raise ValueError(tr("This folder does not exist on the engine's computer: {path}", path=str(p)))
        try:
            p.mkdir()
        except OSError as e:
            raise ValueError(tr("Motio cannot create this folder: {error}", error=str(e))) from None
    probe = p / ".motio-write-test"
    try:
        probe.write_bytes(b"ok")
        probe.unlink()
    except OSError as e:
        raise ValueError(tr("Motio cannot write in this folder: {error}", error=str(e))) from None
    return p


def _volume_label(root: str) -> str:
    import ctypes

    buf = ctypes.create_unicode_buffer(261)
    ok = ctypes.windll.kernel32.GetVolumeInformationW(root, buf, len(buf), None, None, None, None, 0)
    return buf.value if ok else ""


def _my_drive(root: Path) -> Path | None:
    for name in MY_DRIVE:
        if (root / name).is_dir():
            return root / name
    return None


def _roots() -> list[Path]:
    """Where Google Drive for Desktop shows the Drive on this computer (streamed drive letter, CloudStorage, mirror)."""
    out: list[Path] = []
    system = platform.system()
    if system == "Windows":
        import ctypes

        mask = ctypes.windll.kernel32.GetLogicalDrives()
        for i, letter in enumerate(string.ascii_uppercase):
            if letter in "AB" or not mask >> i & 1:
                continue
            root = f"{letter}:\\"
            try:
                if _volume_label(root) == "Google Drive":
                    out.append(Path(root))
            except OSError:
                continue
    elif system == "Darwin":
        cloud = Path.home() / "Library" / "CloudStorage"
        try:
            out += sorted(p for p in cloud.iterdir() if p.name.startswith("GoogleDrive-") and p.is_dir())
        except OSError:
            pass
    out.append(Path.home())  # "mirror files" mode keeps "My Drive" in the user's folder
    return out


def detect() -> list[str]:
    """The `Motio` folder inside each "My Drive" found on this computer (it may not exist yet). Never fails."""
    found: list[str] = []
    for root in _roots():
        try:
            my = _my_drive(root)
        except OSError:
            continue
        if my:
            p = str(my / SUBFOLDER)
            if p not in found:
                found.append(p)
    return found


def status() -> dict:
    """For Settings: the folder in use, whether Motio can write there, and the Drive folders found here."""
    f = folder()
    out: dict = {"folder": str(f) if f else "", "detected": detect(), "ok": False}
    if f:
        try:
            check_folder(str(f))
            out["ok"] = True
        except ValueError as e:
            out["error"] = str(e)
    return out


def safe_name(text: str, limit: int = 60) -> str:
    """A title as a folder name every system and Drive accept: no path signs, no control characters, short."""
    name = " ".join(_UNSAFE.sub(" ", text or "").split())
    name = name[:limit].strip(" .")
    return name or "video"


def video_folder_name(clip: dict, key: str, when: float | None = None) -> str:
    day = time.strftime("%Y-%m-%d", time.localtime(when or time.time()))
    site = safe_name(clip.get("site") or "", 20)
    return f"{day} {site} {safe_name(clip.get('title') or '')} - {key}"


def in_drive(name: str) -> str:
    """Where a video's folder is, as the owner sees it in Google Drive: "Motio/<name>" under My Drive when the path
    shows it, else the Drive folder's own name and the video's."""
    root = folder()
    parts = (root / name).parts if root else (name,)
    for i, part in enumerate(parts):
        if part in MY_DRIVE:
            return "/".join(parts[i + 1:])
    return "/".join(parts[-2:])


def _copy(src: Path, dest: Path) -> None:
    part = dest.with_name(dest.name + ".part")
    shutil.copyfile(src, part)
    os.replace(part, dest)


def copy_in(clip: dict, key: str, src_dir: Path, st: dict) -> dict:
    """Copies one downloaded video (with its subtitles and an info.json) into the Drive folder.
    `key` names the video uniquely (the connector folder's hash); `st` is the download's state. Returns
    {"status": "copied", "folder": <name in the Drive folder>} or raises."""
    root = folder()
    if not root:
        raise RuntimeError(tr("No Google Drive folder is set in Settings"))
    root = check_folder(str(root)).resolve()
    existing = st.get("drive") or {}
    name = existing.get("folder") if existing.get("status") == "copied" else None
    dest = (root / (name or video_folder_name(clip, key))).resolve()
    if not dest.is_relative_to(root) or dest == root:
        raise RuntimeError("unsafe folder name")
    dest.mkdir(parents=True, exist_ok=True)
    files = [st["video"], *(st.get("subtitles") or [])]
    for rel in files:
        src = src_dir / rel
        _copy(src, dest / src.name)
    info = {"id": clip.get("id"), "url": clip.get("url"), "platform": clip.get("site"), "title": clip.get("title"),
            "channel": clip.get("uploader"), "duration_s": st.get("duration") or clip.get("duration"),
            "views": clip.get("views"), "likes": clip.get("likes"), "comments": clip.get("comments"),
            "hot": clip.get("hot"), "note": clip.get("pick_note"), "lang": clip.get("target_lang"),
            "video": Path(st["video"]).name, "subtitles": [Path(s).name for s in st.get("subtitles") or []],
            "downloaded": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(st.get("at") or time.time()))}
    tmp = dest / "info.json.part"
    tmp.write_text(json.dumps({k: v for k, v in info.items() if v not in (None, "", [])}, ensure_ascii=False,
                              indent=1), encoding="utf-8")
    os.replace(tmp, dest / "info.json")
    return {"status": "copied", "folder": dest.name, "at": time.time()}
