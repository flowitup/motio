"""French voices for a dubbed film (motio/dub.py): ElevenLabs, one request per line.

One line per request so that an edited line is read again alone, and so that each read line is kept on disk
(`cache_name` gives its file name from the voice, the model and the text): reading the film again after a few edits
costs only the lines that changed. The owner picked ElevenLabs (2026-12-25: "ElevenLabs đi").
"""
import hashlib
import subprocess
import time
from pathlib import Path

import httpx

from . import config
from .i18n import tr

EL = "https://api.elevenlabs.io/v1"
DEFAULT_MODEL = "eleven_multilingual_v2"
RETRY_PAUSES = (2.0, 6.0, 15.0)  # s before the next try of a voice request
HALF_PRICE = ("flash", "turbo")  # ElevenLabs bills these models half a credit per character


class TTSUnavailable(RuntimeError):
    """No ElevenLabs key: the app shows this message."""


def key() -> str:
    return config.env("ELEVENLABS_API_KEY")


def model() -> str:
    return config.env("ELEVENLABS_MODEL", DEFAULT_MODEL) or DEFAULT_MODEL


def credits(chars: int, model_id: str | None = None) -> int:
    """ElevenLabs credits a text of `chars` characters costs (one per character, half on flash / turbo)."""
    m = model_id or model()
    return round(chars / 2) if any(k in m for k in HALF_PRICE) else chars


def _headers() -> dict:
    k = key()
    if not k:
        raise TTSUnavailable(tr("No ElevenLabs API key: add one in Settings → Dubbing"))
    return {"xi-api-key": k}


def probe_duration(path: Path) -> float:
    r = subprocess.run([config.ffprobe(), "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                        str(path)], capture_output=True, text=True, check=True)
    return float(r.stdout.strip() or 0)


def list_voices() -> list[dict]:
    """The account's voices as ElevenLabs gives them: {voice_id, name, labels, preview_url}."""
    r = httpx.get(f"{EL}/voices", headers=_headers(), timeout=30)
    if r.status_code == 401:
        raise TTSUnavailable(tr("ElevenLabs refused the API key: check it in Settings → Dubbing"))
    r.raise_for_status()
    return r.json().get("voices", [])


def default_voice() -> str:
    """ELEVENLABS_VOICE_ID, else a French voice of the account, else its first voice."""
    vid = config.env("ELEVENLABS_VOICE_ID")
    if vid:
        return vid
    voices = list_voices()

    def is_fr(v):
        labels = {k: str(val).lower() for k, val in (v.get("labels") or {}).items()}
        blob = " ".join(labels.values()) + " " + str(v.get("description") or "").lower()
        return labels.get("language") in ("fr", "french") or "french" in blob or "français" in blob

    for pref in (is_fr, lambda v: True):
        for v in voices:
            if pref(v) and v.get("voice_id"):
                return v["voice_id"]
    raise RuntimeError(tr("The ElevenLabs account has no voices"))


SPEED_RANGE = (0.7, 1.2)  # what ElevenLabs accepts as voice_settings.speed


def clamp_speed(speed: float) -> float:
    lo, hi = SPEED_RANGE
    return round(min(max(float(speed), lo), hi), 2)


def cache_name(text: str, voice: str, model_id: str, speed: float = 1.0) -> str:
    """The file a read line is kept in: its text, voice, model and (when not 1) its speed."""
    key = f"{voice}\n{model_id}\n{text.strip()}"
    if abs(speed - 1.0) > 1e-3:
        key += f"\n{speed:.2f}"
    return hashlib.sha256(key.encode()).hexdigest()[:24] + ".mp3"


def _post(url: str, body: dict) -> httpx.Response:
    """POST a voice request; try again on a dropped connection, a timeout, a 429 or a 5xx (nothing is billed for
    those), never on another answer."""
    for i in range(len(RETRY_PAUSES) + 1):
        try:
            r = httpx.post(url, params={"output_format": "mp3_44100_128"}, headers=_headers(), json=body, timeout=120)
        except (httpx.TransportError, httpx.TimeoutException):
            if i == len(RETRY_PAUSES):
                raise
        else:
            if r.status_code != 429 and r.status_code < 500 or i == len(RETRY_PAUSES):
                return r
        time.sleep(RETRY_PAUSES[i])
    raise AssertionError("unreachable")


def read_line(text: str, voice: str, out_dir: Path, before: str = "", after: str = "", speed: float = 1.0) -> Path:
    """One French line read by `voice` → an mp3 in out_dir, kept: the same text, voice, model and speed are not read
    again. `before` / `after`: the lines around it, so the voice keeps the flow of the scene (not read, not billed).
    `speed`: ElevenLabs' own reading speed, 0.7-1.2 (the owner's "speed" in the dub's sound)."""
    m = model()
    speed = clamp_speed(speed)
    f = out_dir / cache_name(text, voice, m, speed)
    if f.is_file() and f.stat().st_size > 0:
        return f
    out_dir.mkdir(parents=True, exist_ok=True)
    body: dict = {"text": text.strip(), "model_id": m,
                  "voice_settings": {"stability": 0.5, "similarity_boost": 0.75, "style": 0.2, "speed": speed}}
    if before:
        body["previous_text"] = before.strip()[-300:]
    if after:
        body["next_text"] = after.strip()[:300]
    if any(k in m for k in ("flash", "turbo", "v3", "v4")):
        body["language_code"] = "fr"
    r = _post(f"{EL}/text-to-speech/{voice}", body)
    if r.status_code == 401:
        raise TTSUnavailable(tr("ElevenLabs refused the API key: check it in Settings → Dubbing"))
    if r.status_code >= 400:
        raise RuntimeError(tr("ElevenLabs could not read the line “{text}”: {error}", text=text.strip()[:60],
                              error=f"{r.status_code} {r.text[:200]}"))
    part = f.with_suffix(".part")
    part.write_bytes(r.content)
    part.replace(f)
    return f
