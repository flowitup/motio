"""ffprobe for a downloaded video: length, picture and sound streams. Used where a download must be checked."""
import json
import subprocess
from pathlib import Path

from . import config

TIMEOUT = 300


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=TIMEOUT)


def probe(path: Path) -> dict:
    """ffprobe: {"duration", "video": {...} | None, "audio": {...} | None}. RuntimeError when the file is unreadable."""
    r = _run([config.ffprobe(), "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)])
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "ffprobe failed").strip()[:200])
    try:
        data = json.loads(r.stdout)
    except ValueError as e:
        raise RuntimeError("ffprobe returned nothing readable") from e
    streams = data.get("streams") or []

    def pick(kind: str) -> dict | None:
        return next((s for s in streams if s.get("codec_type") == kind), None)

    try:
        duration = float((data.get("format") or {}).get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0.0
    return {"duration": duration, "video": pick("video"), "audio": pick("audio")}
