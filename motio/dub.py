"""Dub a whole film in French, then cut the dubbed film into parts.

The owner asked for it back on 2026-12-29 ("Revert lại cho mình phần lồng tiếng phim và xử lý phim lồng tiếng, Content
Project sẽ phụ trách phần phim AI 3D"), whole film first and the cutting after ("lồng tiếng nguyên phim rồi cắt phim ra
sau"). The other video modes stay deleted; nothing here posts a video.

Steps, each saving what the next one needs in `<data>/dubs/<id>/`, so a failed or stopped dub continues where it
broke and an edited line is read again alone:

1. download   the film (search.download, the owner's cookies; a video already downloaded for Content is reused)
2. transcribe tinyasr, or Whisper on ASR_ENGINE=whisper (asr.py), cached next to the film
3. translate  Claude writes one French line per original line, with a length budget from its time slot, who speaks
              and tu / vous (batches of BATCH_LINES); then the dub waits for the owner (status "review") with the
              number of ElevenLabs credits the voice will cost, unless he asked not to wait
4. voice      ElevenLabs reads each line (tts.read_line, one voice per speaker), kept by its text and voice
5. background the original music and effects without the voices (separate.py, MDX-Net on the CPU)
6. mix        each line placed where its original line starts, up to MAX_RATE faster when it runs long, the next one
              pushed back when it still overlaps; the background lowered under the voice
7. render     the film's own picture with the mix and burned French captions (subtitles.py), plus an SRT file

Parts: ranges of the dubbed film (typed, split every N seconds at line ends, or suggested by Claude) rendered in the
film's frame or as 9:16 (the picture centred on a blurred copy of itself), each with its captions and an optional title.

Covering the source: a band over its own burned-in subtitles (top and height, blurred or a flat colour) and up to
DELOGO_MAX boxes over a logo that stands still (FFmpeg's delogo fills them from their edges). Both are set by the owner
on one film; `suggest` can propose them (`findbox`, brought back from the old "Xoá logo" tool on the owner's word,
2026-12-29) but only what he saves is used, and neither is carried to the next film.

What the owner can set per film, after Poiiky's "Việt hoá 1-Click" (owner, 2026-12-29): the tone of the translation
(`style`), the sound (`sound`: voice and background volume, ElevenLabs' reading speed, pitch, loudness levelled to
-14 LUFS), the captions' colours and outline (`caption_look`), the original line above the French one (`bilingual`) and
his own logo in a corner (`logo`; one picture for every film, `logo_file`).
"""
import concurrent.futures as cf
import json
import queue
import re
import shutil
import subprocess
import threading
import time
import uuid
import wave
from pathlib import Path

import numpy as np

from . import config, db, drive, findbox, llm, separate, subtitles, tts
from .asr import has_audio
from .i18n import tr

STEPS = ("download", "drive", "transcribe", "translate", "voice", "background", "mix", "render")
STATUSES = ("queued", "running", "review", "done", "failed", "stopped")
MIN_SEG = 1.2  # s: an original line shorter than this joins the next one, so the French line has room
CHARS_PER_SEC = 14  # French speech, characters a second, for the length budget Claude writes to
MAX_RATE = 1.15  # a French line longer than its slot is read up to this much faster
GAP = 0.08  # s of silence at least between two French lines
BATCH_LINES = 50  # original lines Claude translates in one call
MAX_VOICES = 4  # French voices in one film (the main voice and up to 3 more)
SR = 44100
WINDOW = 120.0  # s of audio mixed at a time (a two-hour film is never held in memory whole)
BG_VOLUME = 0.85  # separated background
BG_DUCK = 0.35  # how much the background goes down while a French line is spoken
ORIG_VOLUME = 0.12  # separation failed: the original sound, quiet, under the French voice
READERS = 4  # ElevenLabs requests at the same time
PART_FORMATS = ("wide", "tall")  # the film's own frame | 1080×1920
PART_MIN, PART_MAX = 5.0, 15 * 60.0  # s
MAX_PARTS = 40
MAX_LOG = 40
TALL = (1080, 1920)
STYLES = {  # the tone the owner asks of the translation, several at once (Poiiky's "Đổi văn phong lời dịch")
    "funny": "drôle et léger, avec un jeu de mots quand le sens le permet",
    "viral": "accrocheur et rythmé comme une vidéo virale : phrases courtes, du punch",
    "dramatic": "dramatique, qui fait monter la tension",
    "emotional": "chargé d'émotion, chaleureux",
    "casual": "familier, comme on parle tous les jours",
    "literary": "soigné, presque littéraire",
    "short": "le plus court possible sans perdre le sens",
}
SOUND = {"voice": 100, "background": 100, "speed": 100, "pitch": 0, "enhance": False}
SOUND_LIMITS = {"voice": (0, 200), "background": (0, 200), "speed": (70, 120), "pitch": (-4, 4)}  # %, %, %, semitones
LOUDNORM = "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100"  # "enhance": the level YouTube / TikTok play at
LOGO = {"corner": "tr", "size": 12, "opacity": 90}
LOGO_CORNERS = ("tl", "tr", "bl", "br")
LOGO_LIMITS = {"size": (4, 30), "opacity": (10, 100)}  # % of the frame's width, %
LOGO_MAX = 1024  # px, the longer side of the saved logo
LOGO_UPLOAD_MAX = 20_000_000  # bytes
BAND_MODES = ("blur", "solid")
DELOGO_MAX = 4  # boxes over a logo of the source
CARRY = ("sound", "caption_look", "caption_size", "bilingual", "logo", "burn")  # a new dub starts with the last one's

DUB_SYSTEM = """Tu adaptes en français des films et vidéos étrangers (surtout chinois) pour un doublage. Tu écris ce
que les voix françaises vont dire. Tu réponds uniquement en JSON."""
DUB_PROMPT = """Film : « {title} » ({platform}{uploader}), langue parlée : {language}, durée {duration}.
{part}
Répliques d'origine (i · [début–fin] en secondes · place en caractères · texte) :
{segments}

Pour chaque réplique, écris la réplique française lue à sa place :
- Traduis le sens, naturellement, comme un doubleur : langue parlée, pas de mot à mot.
- Respecte la place : au plus « place » caractères, espaces compris, sinon la voix déborde sur la réplique suivante.
  Raccourcis plutôt que d'allonger. Une réplique inutile (« euh », rire) peut rester vide "".
- Tutoiement ou vouvoiement selon qui parle à qui : amis, famille, enfants → tu ; inconnus, clients, supérieurs → vous ;
  une personne qui parle à la caméra ou au public → vous. Reste cohérent d'une réplique à l'autre.
- Indique qui parle, d'après le contexte : « A », « B »… ou un rôle court (« la mère », « le vendeur »), et si la
  personne a une voix féminine (f) ou masculine (m). Une même personne garde toujours la même étiquette.
- Garde les noms propres ; un nom chinois s'écrit en pinyin. Convertis les unités chinoises (斤, 里) en unités
  françaises.
- N'ajoute aucun fait absent du film.{context}{style}

Réponds :
{{{title_key}"speakers": {{"A": {{"who": "qui c'est, en quelques mots", "gender": "f ou m"}}}},
  "register": "tu, vous ou les deux, et pourquoi, en une phrase",
  "lines": [{{"i": {first}, "speaker": "A", "text": "..."}}]}}"""
FIRST_PART = "Le film est traduit par parties : voici les répliques {first} à {last} sur {n}."
NEXT_PART = """Suite du même film : répliques {first} à {last} sur {n}.
Personnes déjà identifiées : {people}
Registre : {register}
Dernières répliques françaises déjà écrites (pour la continuité) :
{previous}"""
NEXT_CONTEXT = """
- Réutilise les étiquettes des personnes déjà identifiées ; n'en ajoute que pour une nouvelle personne (dans
  « speakers », seulement les nouvelles)."""

PARTS_SYSTEM = ("Tu choisis les meilleurs passages d'un film doublé en français pour des vidéos courtes. "
                "Réponds uniquement en JSON.")
PARTS_PROMPT = """Film doublé : « {title} ». Répliques françaises ([début–fin] en secondes, texte) :
{lines}

Choisis jusqu'à {n} passages continus de {lo} à {hi} secondes, les plus forts pour un public français (une scène
drôle, émouvante, surprenante, une révélation), chacun compréhensible seul : il commence au début d'une réplique et
finit à la fin d'une réplique, sans couper une phrase. Les passages ne se chevauchent pas.
Réponds : {{"parts": [{{"start": s, "end": s, "title": "titre court en français (max 60 caractères)"}}]}}"""
PARTS_CHUNK = 1500.0  # s of dialogue Claude reads in one call


class Stopped(RuntimeError):
    """The owner stopped the dub: it can continue later from the step it was on."""


# ---------- table ----------
SCHEMA = """
CREATE TABLE IF NOT EXISTS dub (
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


def get(did: int) -> dict | None:
    with db.conn() as c:
        return _row(c.execute("SELECT * FROM dub WHERE id=?", (did,)).fetchone())


def list_all(limit: int = 100) -> list[dict]:
    with db.conn() as c:
        return [_row(r) for r in c.execute("SELECT * FROM dub ORDER BY id DESC LIMIT ?", (limit,))]


def update(did: int, *, meta: dict | None = None, log: str | None = None, **fields) -> dict:
    """Changes columns and merges `meta` keys (None deletes a key); `log` adds a line to meta.log."""
    with _lock, db.conn() as c:
        cur = _row(c.execute("SELECT * FROM dub WHERE id=?", (did,)).fetchone())
        if not cur:
            raise LookupError(tr("Dub not found"))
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
        c.execute(f"UPDATE dub SET {', '.join(f'{k}=?' for k in fields)} WHERE id=?", (*fields.values(), did))
    return {**cur, **fields, "meta": m}


def folder(did: int) -> Path:
    return config.DUBS / str(int(did))


def _one(text) -> str:
    return " ".join(str(text or "").split())


def clock(sec: float) -> str:
    sec = max(int(round(sec)), 0)
    h, rest = divmod(sec, 3600)
    return f"{h}:{rest // 60:02d}:{rest % 60:02d}" if h else f"{rest // 60}:{rest % 60:02d}"


def _rel(f: Path) -> str:
    return f.resolve().relative_to(config.DATA.resolve()).as_posix()


# ---------- create / queue ----------
def clean_style(raw) -> list[str]:
    """The tones the owner picked (keys of STYLES), in STYLES' order."""
    if raw in (None, "", False):
        return []
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, list) or any(str(x) not in STYLES for x in raw):
        raise ValueError(tr("Translation style must be among {choices}", choices=", ".join(STYLES)))
    return [k for k in STYLES if k in {str(x) for x in raw}]


def style_text(style: list[str]) -> str:
    if not style:
        return ""
    return "\n- Ton de l'adaptation voulu : " + " ; ".join(STYLES[k] for k in style if k in STYLES) + "."


def create(link: str = "", clip_id: str = "", review: bool = True, style=None) -> int:
    """A new dub of a link or of a video Motio found (clip id). `review`: stop after the translation so the owner
    checks the lines and the voice's cost before ElevenLabs reads anything. `style`: tones for the translation."""
    style = clean_style(style)
    with db.conn() as c:  # the owner's sound, captions and logo stay from one film to the next
        last = _row(c.execute("SELECT * FROM dub ORDER BY id DESC LIMIT 1").fetchone())
    carried = {k: last["meta"][k] for k in CARRY if last and last["meta"].get(k) is not None}
    link = (link or "").strip()
    clip = db.get_clip(clip_id) if clip_id else None
    if clip_id and not clip:
        raise LookupError(tr("Video not found"))
    if clip:
        link = clip["url"]
    if not link.startswith(("http://", "https://")) or len(link) > 2000 or any(ch.isspace() for ch in link):
        raise ValueError(tr("Paste one link to the film (https://…)"))
    now = time.time()
    with _lock, db.conn() as c:
        did = c.execute("INSERT INTO dub (link, clip_id, title, status, step, pct, message, meta, created_at, "
                        "updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (link, clip_id or None, (clip or {}).get("title") or "", "queued", "download", 0,
                         tr("Waiting for its turn"),
                         json.dumps({**carried, "review": bool(review), "style": style}), now, now)).lastrowid
    folder(did).mkdir(parents=True, exist_ok=True)
    return did


_jobs: "queue.Queue[tuple[int, str, object]]" = queue.Queue()
_stop: set[int] = set()
_worker: threading.Thread | None = None
_queued: set[int] = set()


def _ensure_worker() -> None:
    global _worker
    with _lock:
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_work, name="dub", daemon=True)
            _worker.start()


def _work() -> None:
    while True:
        did, kind, arg = _jobs.get()
        try:
            if kind == "run":
                run(did, str(arg))
            elif kind == "parts":
                render_parts(did, list(arg or []))
        except Exception as e:  # noqa: BLE001 — run / render_parts save their own errors; this only keeps the worker
            print(f"motio: dub {did} {kind}: {e}")
        finally:
            with _lock:
                _queued.discard(did)
            _jobs.task_done()


def start(did: int, from_step: str | None = None) -> dict:
    """Queues the dub from `from_step` (default: the step it stopped on). One dub runs at a time."""
    d = get(did)
    if not d:
        raise LookupError(tr("Dub not found"))
    if from_step and from_step not in STEPS:
        raise ValueError(tr("Unknown step: {step}", step=from_step))
    with _lock:
        if did in _queued or d["status"] == "running":
            raise RuntimeError(tr("This dub is already running"))
        _queued.add(did)
        _stop.discard(did)
    stale = d["meta"].get("stale")
    if from_step:
        step = from_step
    elif d["status"] == "review":  # a new tone asks for the translation again
        step = stale if stale and STEPS.index(stale) < STEPS.index("voice") else "voice"
    elif d["status"] == "done":
        step = stale or "render"
    else:  # failed, stopped: where it broke, or earlier when a change since needs it
        step = d["step"] or "download"
        if stale and STEPS.index(stale) < STEPS.index(step):
            step = stale
    d = update(did, status="queued", step=step, error=None, message=tr("Waiting for its turn"))
    _jobs.put((did, "run", step))
    _ensure_worker()
    return d


def stop(did: int) -> dict:
    d = get(did)
    if not d:
        raise LookupError(tr("Dub not found"))
    if d["status"] in ("queued", "running"):
        _stop.add(did)
        if d["status"] == "queued":
            d = update(did, status="stopped", message=tr("Stopped"))
    elif any(p.get("status") in ("queued", "running") for p in d["meta"].get("parts") or []):
        _stop.add(did)  # parts being made: the one making stops, the queued ones are marked stopped
    return d


def delete(did: int) -> None:
    d = get(did)
    if not d:
        raise LookupError(tr("Dub not found"))
    if d["status"] in ("queued", "running") or did in _queued:
        raise RuntimeError(tr("Stop the dub before deleting it"))
    with _lock, db.conn() as c:
        c.execute("DELETE FROM dub WHERE id=?", (did,))
    shutil.rmtree(folder(did), ignore_errors=True)
    from . import connector
    shutil.rmtree(connector.dub_folder(did), ignore_errors=True)  # the links handed to Claude


def recover() -> None:
    """At engine start: a dub left queued or running by a stopped engine is marked stopped (continue it by hand)."""
    with db.conn() as c:
        ids = [r[0] for r in c.execute("SELECT id FROM dub WHERE status IN ('queued', 'running')")]
    for did in ids:
        update(did, status="stopped", message=tr("Motio stopped while this dub was running: continue it"))


def _check(did: int) -> None:
    if did in _stop:
        raise Stopped(tr("Stopped"))


def at(step: str, frac: float = 0.0) -> float:
    """Where a step is on the dub's progress bar, 0-100: `frac` of the way through `step`."""
    return (STEPS.index(step) + frac) / len(STEPS) * 100


def _progress(did: int, step: str, pct: float, message: str | None = None) -> None:
    _check(did)
    fields = {"step": step, "pct": round(max(0.0, min(pct, 100.0)), 1)}
    if message:
        fields["message"] = message[:300]
    update(did, **fields)


# ---------- the owner's settings of one film ----------
def sound_of(d: dict) -> dict:
    return {**SOUND, **((d.get("meta") or {}).get("sound") or {})}


def clean_sound(raw, current: dict | None = None) -> dict:
    """The film's sound: voice and background volume (%), ElevenLabs' speed (%), pitch (semitones), enhance."""
    if not isinstance(raw, dict):
        raise ValueError(tr("The sound settings are a list of values"))
    out = {**SOUND, **(current or {})}
    for k, (lo, hi) in SOUND_LIMITS.items():
        if k in raw:
            try:
                v = float(raw[k])
            except (TypeError, ValueError):
                raise ValueError(tr("{name} must be a number", name=k)) from None
            if not lo <= v <= hi:
                raise ValueError(tr("{name} goes from {lo} to {hi}", name=k, lo=lo, hi=hi))
            out[k] = round(v, 1) if k == "pitch" else int(round(v))
    if "enhance" in raw:
        out["enhance"] = bool(raw["enhance"])
    return out


def logo_file() -> Path:
    """The owner's logo: one picture for every film (data/dubs/logo.png)."""
    return config.DUBS / "logo.png"


def save_logo(data: bytes) -> Path:
    """Keeps the owner's logo as a PNG with its transparency, at most LOGO_MAX px on its longer side."""
    import io

    from PIL import Image, UnidentifiedImageError

    if not data or len(data) > LOGO_UPLOAD_MAX:
        raise ValueError(tr("The logo must be a picture under 20 MB"))
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except (UnidentifiedImageError, OSError):
        raise ValueError(tr("The logo must be a picture (PNG, JPG, WebP)")) from None
    img = img.convert("RGBA")
    img.thumbnail((LOGO_MAX, LOGO_MAX))
    f = logo_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp.png")
    img.save(tmp, "PNG")
    tmp.replace(f)
    return f


def delete_logo() -> None:
    logo_file().unlink(missing_ok=True)


def clean_logo(raw) -> dict | None:
    """Where the logo goes on this film: {corner, size (% of the width), opacity (%)}, or None for no logo."""
    if raw in (None, False, ""):
        return None
    if not isinstance(raw, dict):
        raise ValueError(tr("The logo settings are a list of values"))
    out = dict(LOGO)
    if "corner" in raw:
        if raw["corner"] not in LOGO_CORNERS:
            raise ValueError(tr("The logo goes in one corner: {choices}", choices=", ".join(LOGO_CORNERS)))
        out["corner"] = raw["corner"]
    for k, (lo, hi) in LOGO_LIMITS.items():
        if k in raw:
            try:
                v = int(round(float(raw[k])))
            except (TypeError, ValueError):
                raise ValueError(tr("{name} must be a number", name=k)) from None
            if not lo <= v <= hi:
                raise ValueError(tr("{name} goes from {lo} to {hi}", name=k, lo=lo, hi=hi))
            out[k] = v
    return out


def logo_filter(logo: dict, w: int, h: int, src: str, base: str, out: str) -> str:
    """FFmpeg filters that lay the logo (input `src`) on `base` in its corner, `size` % of the frame's width wide."""
    px = max(round(w * logo["size"] / 100) // 2 * 2, 16)
    m = max(round(min(w, h) * 0.03), 8)
    x = m if logo["corner"] in ("tl", "bl") else f"W-w-{m}"
    y = m if logo["corner"] in ("tl", "tr") else f"H-h-{m}"
    return (f"[{src}]format=rgba,scale={px}:-1,colorchannelmixer=aa={logo['opacity'] / 100:.2f}[lg];"
            f"[{base}][lg]overlay={x}:{y}[{out}]")


def _logo_of(m: dict) -> dict | None:
    """The film's logo settings when it has a logo and the picture exists."""
    logo = m.get("logo")
    return logo if logo and logo_file().is_file() else None


def _captions(m: dict, lines: list[dict], timing: list[dict], w: int, h: int, length: float, bottom: float):
    """(strip, cues, original line of each cue or None) of the French captions with the owner's look."""
    s = subtitles.strip(w, h, m.get("caption_size") or subtitles.DEFAULT_SIZE, bottom=bottom,
                        look=m.get("caption_look"), bilingual=bool(m.get("bilingual")))
    spans = [(t["at"], t["end"]) for t in timing]
    cues = subtitles.cues([_one(ln["text"]) for ln in lines], spans, length, w, s.size)
    originals = subtitles.sources(cues, spans, [_one(ln.get("src")) for ln in lines]) if s.bilingual else None
    return s, cues, originals


# ---------- the steps ----------
def run(did: int, from_step: str = "download") -> None:
    """Runs the steps from `from_step` to the end, or to the review stop after the translation."""
    d = get(did)
    if not d:
        return
    stale = d["meta"].get("stale")
    passed = {"stale": None} if stale in STEPS and STEPS.index(from_step) <= STEPS.index(stale) else None
    update(did, status="running", error=None, meta=passed)
    k = STEPS.index(from_step)
    try:
        for step in STEPS[k:]:
            _progress(did, step, at(step))
            RUNNERS[step](did)
            if step == "translate" and (get(did) or {}).get("meta", {}).get("review", True):
                m = get(did)["meta"]
                update(did, status="review", step="voice", pct=at("voice"),
                       message=tr("Check the French lines, then read the voice ({credits} ElevenLabs credits)",
                                  credits=f"{m.get('credits', 0):,}"),
                       log=tr("Translated: {n} French lines, {chars} characters", n=m.get("lines", 0),
                              chars=f"{m.get('chars', 0):,}"))
                return
        update(did, status="done", step="render", pct=100, message=tr("Dubbed"), meta={"stale": None},
               log=tr("Film dubbed"))
    except Stopped:
        _stop.discard(did)
        cur = get(did) or {}
        update(did, status="stopped", message=tr("Stopped"), log=tr("Stopped at {step}", step=cur.get("step")))
    except Exception as e:  # noqa: BLE001 — the dub shows the error; the next step waits for the owner
        cur = get(did) or {}
        if did in _stop:  # stopped inside a download or a library that wrapped the Stopped in its own error
            _stop.discard(did)
            update(did, status="stopped", message=tr("Stopped"), log=tr("Stopped at {step}", step=cur.get("step")))
            return
        update(did, status="failed", error=str(e)[:600], message=tr("Failed"),
               log=tr("{step} failed: {error}", step=cur.get("step"), error=str(e)[:300]))


def source_path(d: dict) -> Path:
    src = (d.get("meta") or {}).get("source") or {}
    f = config.DATA / src["path"] if src.get("path") else None
    if not f or not f.is_file():
        raise RuntimeError(tr("The film's file is missing: run the dub again from Download"))
    return f


def _from_connector(clip_id: str | None, dest: Path) -> dict | None:
    """The file of a video already downloaded for Content (Picked), linked or copied into the dub's folder."""
    if not clip_id:
        return None
    from . import connector

    st = connector.state(clip_id)
    if st.get("status") != "ready" or not st.get("video"):
        return None
    f = connector.folder(clip_id) / st["video"]
    if not f.is_file():
        return None
    dest.mkdir(parents=True, exist_ok=True)
    out = dest / f.name
    if not out.exists():
        try:
            out.hardlink_to(f)
        except OSError:
            shutil.copy2(f, out)
    return {"path": str(out), "title": st.get("title") or "", "uploader": st.get("uploader") or "",
            "duration": st.get("duration") or 0}


def probe(f: Path) -> dict:
    """Width, height and duration of a video file."""
    r = subprocess.run([config.ffprobe(), "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height:format=duration", "-of", "json", str(f)], capture_output=True,
                       text=True, timeout=120)
    try:
        data = json.loads(r.stdout or "{}")
    except json.JSONDecodeError:
        data = {}
    st = (data.get("streams") or [{}])[0]
    return {"width": int(st.get("width") or 0), "height": int(st.get("height") or 0),
            "duration": float((data.get("format") or {}).get("duration") or 0)}


def _cover(did: int, f: Path, duration: float) -> str | None:
    """A still for the app's list: the most ordinary frame around a tenth of the film, past its titles. A film that
    gives none simply shows no picture."""
    out = folder(did) / "cover.jpg"
    try:
        subprocess.run([config.ffmpeg(), "-y", "-v", "error", "-nostdin", "-ss", f"{duration / 10:.2f}", "-i", str(f),
                        "-vf", "thumbnail=60,scale=640:-2", "-frames:v", "1", "-q:v", "4", str(out)],
                       capture_output=True, timeout=120, check=True)
    except (OSError, subprocess.SubprocessError):
        return None
    return _rel(out) if out.is_file() else None


def _download(did: int) -> None:
    d = get(did)
    src = (d["meta"].get("source") or {})
    if src.get("path") and (config.DATA / src["path"]).is_file():
        return
    out = folder(did) / "source"
    info = _from_connector(d.get("clip_id"), out)
    if not info:
        from . import search

        def hook(st: dict) -> None:
            if st.get("status") == "downloading":
                total = st.get("total_bytes") or st.get("total_bytes_estimate") or 0
                if total:
                    _progress(did, "download", at("download", st.get("downloaded_bytes", 0) / total * 0.98))
                else:
                    _check(did)

        _progress(did, "download", 0, tr("Downloading the film"))
        info = search.download(d["link"], out, cookies=True, hooks=[hook], max_mb=8000)
    f = Path(info["path"])
    p = probe(f)
    if not p["width"]:
        raise RuntimeError(tr("The downloaded file has no picture"))
    source = {"path": _rel(f), "title": info.get("title") or d.get("title") or "", "uploader": info.get("uploader"),
              "platform": info.get("platform") or "", "url": info.get("url") or d["link"], **p}
    update(did, title=d.get("title") or source["title"],
           meta={"source": source, "cover": _cover(did, f, p["duration"])},
           log=tr("Downloaded: {w}×{h}, {length}", w=p["width"], h=p["height"], length=clock(p["duration"])))


def _to_drive(did: int) -> None:
    """Puts the original film in the owner's Google Drive before anything is dubbed (owner, 2026-12-29: "trước khi
    lồng tiếng down bản gốc về google drive đã"): Motio/<date> <site> <title> - dub-<id>/ with an info.json. A picked
    video already uploaded for Content is not sent twice. Without a Google sign-in the dub goes on and says so; a
    failed upload stops the dub at this step, and Make again sends only what is not up yet."""
    d = get(did)
    m = d["meta"]
    before = m.get("drive") or {}
    if before.get("status") == "copied":
        return
    if not drive.enabled():
        update(did, meta={"drive": {"status": "off"}},
               log=tr("Google Drive is not signed in: the original film stays only on this computer"))
        return
    if d.get("clip_id"):
        from . import connector

        picked = connector.drive_of(d["clip_id"]) or {}
        if picked.get("status") == "copied":
            update(did, meta={"drive": {"status": "copied", "folder": picked.get("folder"), "link": picked.get("link"),
                                        "at": time.time()}},
                   log=tr("The original is already in Google Drive: {folder}", folder=picked.get("folder")))
            return
    f = source_path(d)
    src = m.get("source") or {}
    name = before.get("folder") or drive.video_folder_name(
        {"site": src.get("platform") or "", "title": src.get("title") or d.get("title") or ""}, f"dub-{did}")
    files: dict[str, str] = dict(before.get("files") or {})
    _progress(did, "drive", at("drive"), tr("Sending the original film to Google Drive"))
    try:
        fid = drive._folder((drive.ROOT, name))
        rec = {"folder": name, "link": drive.folder_link(fid), "files": files}
        if f.name not in files:
            files[f.name] = drive.upload(f, fid)["id"]
        _check(did)
        if "info.json" not in files:
            info = {"url": src.get("url") or d.get("link"), "platform": src.get("platform"), "title": src.get("title"),
                    "channel": src.get("uploader"), "duration_s": round(src.get("duration") or 0, 1),
                    "size": f"{src.get('width')}x{src.get('height')}", "video": f.name, "dub": did,
                    "downloaded": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            j = folder(did) / "info.json"
            j.write_text(json.dumps({k: v for k, v in info.items() if v not in (None, "", 0)}, ensure_ascii=False,
                                    indent=1), encoding="utf-8")
            files["info.json"] = drive.upload(j, fid)["id"]
    except drive.DriveError as e:
        update(did, meta={"drive": {"status": "failed", "folder": name, "files": files, "error": str(e)[:300]}})
        raise
    update(did, meta={"drive": {"status": "copied", "at": time.time(), **rec}},
           log=tr("Original film in Google Drive: {folder}", folder=f"{drive.ROOT}/{name}"))


def _transcribe(did: int) -> None:
    from . import asr

    d = get(did)
    f = source_path(d)
    if not has_audio(f):
        raise RuntimeError(tr("The film has no sound: there is nothing to dub"))
    _progress(did, "transcribe", at("transcribe"),
              tr("Listening to the film ({engine}): a long film takes a while", engine=asr.runs_on()))
    t = asr.transcribe(f)
    segs = [g for g in t.get("segments") or [] if _one(g.get("text"))]
    if not segs:
        raise RuntimeError(tr("No speech found in this film: there is nothing to dub"))
    update(did, meta={"language": t.get("language")},
           log=tr("Transcribed: {n} lines in {lang}", n=len(segs), lang=t.get("language") or "?"))


def merge_short(segs: list[dict], min_len: float = MIN_SEG, max_gap: float = 0.4) -> list[dict]:
    """Joins an original line shorter than min_len with the next one (the last with the one before), so its French
    line has room."""
    out: list[dict] = []
    for g in segs:
        if out and out[-1]["end"] - out[-1]["start"] < min_len and g["start"] - out[-1]["end"] <= max_gap:
            out[-1] = {"start": out[-1]["start"], "end": g["end"], "text": f"{out[-1]['text']} {g['text']}"}
        else:
            out.append(dict(g))
    if len(out) > 1 and out[-1]["end"] - out[-1]["start"] < min_len and out[-1]["start"] - out[-2]["end"] <= max_gap:
        last = out.pop()
        out[-1] = {"start": out[-1]["start"], "end": last["end"], "text": f"{out[-1]['text']} {last['text']}"}
    return out


def budget(seconds: float) -> int:
    return max(6, int(seconds * CHARS_PER_SEC))


def slots(segs: list[dict], total: float) -> list[tuple[float, float, int]]:
    """(start, until, character budget) of each line: a French line may run until the next original line starts."""
    out = []
    for k, g in enumerate(segs):
        at = float(g["start"])
        until = float(segs[k + 1]["start"]) if k + 1 < len(segs) else max(total, float(g["end"]))
        out.append((round(at, 2), round(until, 2), budget(until - at)))
    return out


def parse_speakers(raw) -> tuple[dict[str, str], dict[str, str]]:
    """Claude's speakers: {label: "who"} and {label: "f" | "m" | ""}."""
    who, gender = {}, {}
    for k, v in (raw.items() if isinstance(raw, dict) else []):
        label = _one(k)[:40]
        if not label:
            continue
        info = v if isinstance(v, dict) else {"who": v}
        who[label] = _one(info.get("who"))[:120]
        g = _one(info.get("gender")).lower()[:1]
        gender[label] = g if g in ("f", "m") else ""
    return who, gender


def _translate(did: int) -> None:
    d = get(did)
    f = source_path(d)
    from . import asr

    t = asr.transcribe(f)
    src = d["meta"].get("source") or {}
    total = float(src.get("duration") or 0) or tts.probe_duration(f)
    segs = merge_short([{"start": float(g["start"]), "end": float(g["end"]), "text": _one(g["text"])}
                        for g in t.get("segments") or [] if _one(g.get("text"))])
    if not segs:
        raise RuntimeError(tr("No speech found in this film: there is nothing to dub"))
    sl = slots(segs, total)
    rows = [f"{k} · [{a:.1f}–{b:.1f}] · {n} · {g['text']}" for k, (g, (a, b, n)) in enumerate(zip(segs, sl,
                                                                                                    strict=True))]
    title = src.get("title") or d.get("title") or ""
    uploader = f" · {src['uploader']}" if src.get("uploader") else ""
    language = t.get("language") or "?"
    got: dict[int, dict] = {}
    speakers: dict = {}
    register, title_fr = "", ""
    n = len(rows)
    for k in range(0, n, BATCH_LINES):
        chunk = rows[k:k + BATCH_LINES]
        last = k + len(chunk) - 1
        _progress(did, "translate", at("translate", k / n),
                  tr("Claude is translating lines {a}–{b} of {n}", a=k + 1, b=last + 1, n=n))
        if k == 0:
            part = FIRST_PART.format(first=0, last=last, n=n) if n > BATCH_LINES else ""
            context, title_key = "", '"title_fr": "titre français du film (max 80 caractères)",\n  '
        else:
            who, _ = parse_speakers(speakers)
            done = [_one(got[i].get("text")) for i in sorted(got) if _one(got[i].get("text"))][-4:]
            part = NEXT_PART.format(first=k, last=last, n=n,
                                    people="; ".join(f"{a} = {b}" for a, b in who.items()) or "?",
                                    register=register or "?", previous="\n".join(f"- {x}" for x in done) or "-")
            context, title_key = NEXT_CONTEXT, ""
        res = llm.ask_json(DUB_PROMPT.format(
            title=title, platform=src.get("platform") or "video", uploader=uploader, language=language,
            duration=clock(total), part=part, segments="\n".join(chunk), context=context, title_key=title_key,
            style=style_text(d["meta"].get("style") or []), first=k), DUB_SYSTEM, effort="medium")
        res = res if isinstance(res, dict) else {}
        for ln in res.get("lines") or []:
            try:
                i = int(ln["i"])
            except (KeyError, TypeError, ValueError):
                continue
            if k <= i <= last:
                got[i] = ln
        if isinstance(res.get("speakers"), dict):
            for label, info in res["speakers"].items():
                speakers.setdefault(label, info)
        if k == 0:
            register = _one(res.get("register"))[:200]
            title_fr = _one(res.get("title_fr"))[:120]
    who, gender = parse_speakers(speakers)
    lines = []
    for k, (g, (a, b, n_chars)) in enumerate(zip(segs, sl, strict=True)):
        r = got.get(k) or {}
        lines.append({"i": k, "at": a, "until": b, "end": round(g["end"], 2), "src": g["text"],
                      "text": _one(r.get("text")), "speaker": _one(r.get("speaker"))[:40], "max": n_chars})
    if not any(ln["text"] for ln in lines):
        raise RuntimeError(tr("Claude returned no French lines"))
    plan = {"title_fr": title_fr, "language": language, "register": register, "speakers": who, "genders": gender,
            "lines": lines}
    save_script(did, plan)
    chars = sum(len(ln["text"]) for ln in lines if ln["text"])
    update(did, title=title_fr or d.get("title"),
           meta={"lines": sum(1 for ln in lines if ln["text"]), "chars": chars, "credits": tts.credits(chars),
                 "speakers": speaker_list(plan)})


def script_file(did: int) -> Path:
    return folder(did) / "script.json"


def load_script(did: int) -> dict:
    try:
        return json.loads(script_file(did).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise RuntimeError(tr("The French lines are missing: run the dub again from Translate")) from None


def save_script(did: int, plan: dict) -> None:
    f = script_file(did)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(f)


def spoken(lines: list[dict]) -> list[dict]:
    return [ln for ln in lines if _one(ln.get("text"))]


def speaker_order(lines: list[dict]) -> list[str]:
    seen: list[str] = []
    for ln in spoken(lines):
        s = _one(ln.get("speaker"))
        if s and s not in seen:
            seen.append(s)
    return seen


def speaker_list(plan: dict) -> list[dict]:
    who, gender = plan.get("speakers") or {}, plan.get("genders") or {}
    lines = spoken(plan["lines"])
    count = {s: sum(1 for ln in lines if ln.get("speaker") == s) for s in speaker_order(plan["lines"])}
    return [{"label": s, "who": who.get(s, ""), "gender": gender.get(s, ""), "lines": count[s]}
            for s in speaker_order(plan["lines"])]


def assign_voices(speakers: list[dict], main: str, pool: list[dict], picks: dict[str, str] | None = None) -> dict:
    """A voice for each speaker: {label: voice id}. The owner's picks stay. The others, in order of appearance, take
    the first unused voice of [main] + the account's voices whose gender fits (a voice of unknown gender fits anyone),
    at most MAX_VOICES different voices; when they run out, the speakers who talk least share the main voice."""
    picks = {k: v for k, v in (picks or {}).items() if v}
    gender_of = {v["voice_id"]: str((v.get("labels") or {}).get("gender") or "").lower()[:1] for v in pool
                 if v.get("voice_id")}
    cands = list(dict.fromkeys([main, *gender_of]))
    used = set(picks.values()) | {main}
    out: dict[str, str] = {}
    first = True
    for sp in sorted(speakers, key=lambda s: -int(s.get("lines") or 0)):
        label = sp["label"]
        if label in picks:
            out[label] = picks[label]
            continue
        if first:  # the speaker with the most lines gets the main voice
            out[label], first = main, False
            continue
        want = sp.get("gender") or ""
        if len(used) >= MAX_VOICES:
            out[label] = main
            continue
        free = [c for c in cands if c not in used]
        fit = [c for c in free if not want or not gender_of.get(c) or gender_of[c] == want]
        choice = (fit or free or [main])[0]
        out[label] = choice
        used.add(choice)
    return out


def _voice(did: int) -> None:
    d = get(did)
    plan = load_script(did)
    lines = spoken(plan["lines"])
    if not lines:
        raise RuntimeError(tr("The dub has no French line to read"))
    main = d["meta"].get("main_voice") or tts.default_voice()
    picks = d["meta"].get("voices") or {}
    speakers = speaker_list(plan)
    need_pool = len(speakers) > 1 and any(sp["label"] not in picks for sp in speakers[1:])
    pool = tts.list_voices() if need_pool else []
    assigned = assign_voices(speakers, main, pool, picks)
    names = {v["voice_id"]: v.get("name") for v in pool}
    update(did, meta={"main_voice": main, "assigned": assigned,
                      "voice_names": {vid: names.get(vid) or vid for vid in set(assigned.values()) | {main}}})
    out = folder(did) / "voice"
    total = len(lines)
    done = 0
    texts = [_one(ln["text"]) for ln in lines]

    speed = sound_of(d)["speed"] / 100

    def read(k: int) -> None:
        ln = lines[k]
        tts.read_line(texts[k], assigned.get(ln.get("speaker") or "", main), out,
                      before=texts[k - 1] if k else "", after=texts[k + 1] if k + 1 < total else "", speed=speed)

    _progress(did, "voice", at("voice"), tr("ElevenLabs is reading {n} French lines", n=total))
    with cf.ThreadPoolExecutor(READERS, thread_name_prefix="tts") as pool_ex:
        futs = [pool_ex.submit(read, k) for k in range(total)]
        try:
            for fut in cf.as_completed(futs):
                fut.result()
                done += 1
                if done % 5 == 0 or done == total:
                    _progress(did, "voice", at("voice", done / total),
                              tr("Read {done} of {n} French lines", done=done, n=total))
        except BaseException:
            for x in futs:
                x.cancel()
            raise
    update(did, log=tr("Voice read: {n} lines, {voices} voices", n=total, voices=len(set(assigned.values()) | {main})))


def voice_file(did: int, d: dict, ln: dict) -> Path:
    m = d["meta"]
    main = m.get("main_voice") or ""
    vid = (m.get("assigned") or {}).get(ln.get("speaker") or "", main) or main
    speed = tts.clamp_speed(sound_of(d)["speed"] / 100)
    return folder(did) / "voice" / tts.cache_name(_one(ln["text"]), vid, tts.model(), speed)


def _background(did: int) -> None:
    d = get(did)
    f = source_path(d)
    bg = folder(did) / "background.wav"
    if bg.is_file():
        return
    try:
        if not separate.model_ready():
            _progress(did, "background", at("background"),
                      tr("Downloading the voice separation AI model (67 MB, first dub only)"))
            separate.ensure_model()
        dur = float((d["meta"].get("source") or {}).get("duration") or 0) or tts.probe_duration(f)
        _progress(did, "background", at("background"),
                  tr("Separating the original voices from the music and sound effects"))
        part = bg.with_name("background.part.wav")
        separate.instrumental(f, part, 0.0, dur, progress=lambda a, b: _progress(
            did, "background", at("background", a / max(b, 1))))
        part.replace(bg)
        update(did, meta={"background": "separated"})
    except Stopped:
        raise
    except Exception as e:  # noqa: BLE001 — the dub still works with the original sound kept quiet
        update(did, meta={"background": "original"},
               log=tr("Could not separate the original voices ({error}): keeping the original sound quietly under "
                      "the French voice", error=str(e)[:160]))


def pitch_filter(semitones: float) -> str:
    """Raise or lower a voice by `semitones` and keep its length: played faster (higher), then slowed back."""
    if abs(semitones) < 0.01:
        return ""
    r = 2 ** (semitones / 12)
    return f"aresample={SR},asetrate={round(SR * r)},aresample={SR},atempo={1 / r:.5f}"


def _decode(path: Path, tempo: float = 1.0, trim: bool = True, pitch: float = 0.0) -> np.ndarray:
    """A voice file as mono float32 at SR, silence cut at both ends, `pitch` semitones higher, read `tempo` times
    faster."""
    af = []
    if trim:
        af.append("silenceremove=start_periods=1:start_threshold=-50dB,areverse,"
                  "silenceremove=start_periods=1:start_threshold=-50dB,areverse")
    if pitch_filter(pitch):
        af.append(pitch_filter(pitch))
    if tempo > 1.001:
        af.append(f"atempo={tempo:.4f}")
    cmd = [config.ffmpeg(), "-v", "error", "-nostdin", "-i", str(path), *(["-af", ",".join(af)] if af else []),
           "-ac", "1", "-ar", str(SR), "-f", "f32le", "pipe:1"]
    r = subprocess.run(cmd, capture_output=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError(tr("ffmpeg could not read the audio: {error}",
                              error=r.stderr.decode(errors="replace")[-300:]))
    return np.frombuffer(r.stdout, np.float32)


def place(slots_: list[tuple[float, float]], lengths: list[float]) -> list[dict]:
    """Each line at its original start (or right after the French line before it while that one still speaks), read
    up to MAX_RATE faster when it is longer than the room before the next line. slots_: (start, until) in the film;
    lengths: how long each read line lasts."""
    out, prev = [], -GAP
    for (at, limit), d in zip(slots_, lengths, strict=True):
        d = max(d, 0.05)
        p = max(at, prev + GAP)
        room = limit - GAP - p
        rate = min(max(d / room, 1.0), MAX_RATE) if room > 0 else MAX_RATE
        end = p + d / rate
        out.append({"at": round(p, 3), "end": round(end, 3), "rate": round(rate, 4)})
        prev = end
    return out


def _mix(did: int) -> None:
    d = get(did)
    f = source_path(d)
    plan = load_script(did)
    lines = spoken(plan["lines"])
    files = [voice_file(did, d, ln) for ln in lines]
    missing = sum(1 for x in files if not x.is_file())
    if missing:
        raise RuntimeError(tr("{n} French lines have no voice yet: run the dub again from Voice", n=missing))
    total = float((d["meta"].get("source") or {}).get("duration") or 0) or tts.probe_duration(f)
    _progress(did, "mix", at("mix"), tr("Placing the French lines"))
    lengths_file = folder(did) / "voice" / "lengths.json"
    try:
        known = json.loads(lengths_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        known = {}
    lengths = []
    for k, x in enumerate(files):
        if x.name not in known:
            known[x.name] = round(len(_decode(x)) / SR, 4)
        lengths.append(known[x.name])
        if k % 50 == 0:
            _check(did)
    lengths_file.write_text(json.dumps(known), encoding="utf-8")
    placed = place([(float(ln["at"]), float(ln["until"])) for ln in lines], lengths)
    end = max(total, placed[-1]["end"] + 0.3)
    timing = [{"i": ln["i"], **p} for ln, p in zip(lines, placed, strict=True)]
    (folder(did) / "timing.json").write_text(json.dumps(timing), encoding="utf-8")
    bg = folder(did) / "background.wav"
    how = "separated" if bg.is_file() else "original"
    snd = sound_of(d)
    voice_gain, back_gain = snd["voice"] / 100, snd["background"] / 100
    out = folder(did) / "mix.wav"
    part = out.with_name("mix.part.wav")
    with wave.open(str(part), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        bg_reader = wave.open(str(bg), "rb") if how == "separated" else None
        try:
            t = 0.0
            while t < end - 1e-6:
                span = min(WINDOW, end - t)
                n = int(round(span * SR))
                voice = np.zeros(n, np.float32)
                for x, p in zip(files, placed, strict=True):
                    if p["end"] <= t or p["at"] >= t + span:
                        continue
                    a = _decode(x, p["rate"], pitch=snd["pitch"])
                    s = int(round((p["at"] - t) * SR))
                    lo, hi = max(s, 0), min(s + len(a), n)
                    if hi > lo:
                        voice[lo:hi] += a[lo - s:hi - s]
                back = _background_window(bg_reader, f, t, n)
                env = envelope(voice)
                vol = (BG_VOLUME if how == "separated" else ORIG_VOLUME) * back_gain
                gain = vol * (1 - BG_DUCK * np.clip(env * 3, 0, 1))
                mixed = back * gain[None, :] + voice[None, :] * voice_gain
                w.writeframes((np.clip(mixed.T, -1, 1) * 32767).astype("<i2").tobytes())
                t += span
                _progress(did, "mix", at("mix", t / end),
                          tr("Mixing the voice and the background: {done} of {total}", done=clock(t), total=clock(end)))
        finally:
            if bg_reader:
                bg_reader.close()
    part.replace(out)
    fast = sum(1 for p in placed if p["rate"] > 1.001)
    late = sum(1 for p, ln in zip(placed, lines, strict=True) if p["at"] > float(ln["at"]) + 0.3)
    update(did, meta={"length": round(end, 2)},
           log=tr("Mixed: {n} lines placed, {fast} read faster, {late} start late", n=len(placed), fast=fast,
                  late=late))


def envelope(voice: np.ndarray, width: int = SR // 5) -> np.ndarray:
    """Share of the last ~0.2 s (centred) where the voice speaks: 0 in silence, 1 while it talks (moving average
    by cumulative sums, so a two-minute window costs no more than a few array passes)."""
    on = (np.abs(voice) > 0.005).astype(np.float32)
    if not on.size:
        return on
    c = np.concatenate([[0.0], np.cumsum(on, dtype=np.float64)])
    half = width // 2
    idx = np.arange(on.size)
    lo, hi = np.clip(idx - half, 0, on.size), np.clip(idx + half, 0, on.size)
    return ((c[hi] - c[lo]) / width).astype(np.float32)


def _background_window(reader, src: Path, t: float, n: int) -> np.ndarray:
    """[2, n] float32 background from t: the separated WAV, else the film's own sound."""
    if reader is not None:
        reader.setpos(min(int(round(t * SR)), reader.getnframes()))
        raw = np.frombuffer(reader.readframes(n), "<i2").astype(np.float32) / 32768
        back = raw.reshape(-1, 2).T if raw.size else np.zeros((2, 0), np.float32)
    else:
        r = subprocess.run([config.ffmpeg(), "-v", "error", "-nostdin", "-ss", f"{t:.3f}", "-t", f"{n / SR:.3f}",
                            "-i", str(src), "-vn", "-ac", "2", "-ar", str(SR), "-f", "f32le", "pipe:1"],
                           capture_output=True, timeout=600)
        raw = np.frombuffer(r.stdout, np.float32) if r.returncode == 0 else np.zeros(0, np.float32)
        back = raw.reshape(-1, 2).T if raw.size else np.zeros((2, 0), np.float32)
    if back.shape[1] < n:
        back = np.pad(back, ((0, 0), (0, n - back.shape[1])))
    return back[:, :n]


def _timing(did: int) -> tuple[list[dict], list[dict]]:
    """(spoken lines, their placed timing) of the last mix."""
    plan = load_script(did)
    try:
        timing = json.loads((folder(did) / "timing.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise RuntimeError(tr("The voice is not mixed yet: run the dub again from Mix")) from None
    by_i = {ln["i"]: ln for ln in plan["lines"]}
    rows = [(by_i[t["i"]], t) for t in timing if t["i"] in by_i and _one(by_i[t["i"]].get("text"))]
    return [r[0] for r in rows], [r[1] for r in rows]


def clean_delogo(raw) -> list[dict] | None:
    """Boxes over the source's logo as shares of its frame: [{x, y, w, h}], or None."""
    if raw in (None, False, "", []):
        return None
    if not isinstance(raw, list):
        raise ValueError(tr("The logo boxes are a list"))
    if len(raw) > DELOGO_MAX:
        raise ValueError(tr("At most {n} boxes", n=DELOGO_MAX))
    out = []
    for b in raw:
        try:
            x, y, w, h = (float(b[k]) for k in ("x", "y", "w", "h"))
        except (KeyError, TypeError, ValueError):
            raise ValueError(tr("Invalid box")) from None
        x, y = max(x, 0.0), max(y, 0.0)
        w, h = min(w, 1 - x), min(h, 1 - y)
        if not findbox.fits(w, h):
            raise ValueError(tr("A logo box must be inside the picture, at most 60 % wide and 40 % tall "
                                "(80 % tall when 12 % wide or less)"))
        out.append({"x": round(x, 4), "y": round(y, 4), "w": round(w, 4), "h": round(h, 4)})
    return out


def delogo_filter(boxes: list[dict] | None, sw: int, sh: int) -> str:
    """FFmpeg delogo for each box, in the source's pixels (a box keeps 1 px from every edge, as delogo needs)."""
    out = []
    for b in boxes or []:
        x0, y0 = max(round(b["x"] * sw), 1), max(round(b["y"] * sh), 1)
        x1, y1 = min(round((b["x"] + b["w"]) * sw), sw - 2), min(round((b["y"] + b["h"]) * sh), sh - 2)
        if x1 - x0 >= 4 and y1 - y0 >= 4:
            out.append(f"delogo=x={x0}:y={y0}:w={x1 - x0}:h={y1 - y0}")
    return ",".join(out)


def cover_filter(m: dict, sw: int, sh: int) -> str:
    """What goes after the source's crop: its logo boxes filled, then the band over its old subtitles."""
    return ",".join(x for x in (delogo_filter(m.get("delogo"), sw, sh), band_filter(m.get("band"))) if x)


def suggest(did: int, what: str) -> dict:
    """Boxes `findbox` proposes on this film, for the owner to check: {band} for the old subtitles or {boxes} for a
    logo that stands still, with a note when nothing was found. Saves nothing."""
    from . import findbox

    d = get(did)
    if not d:
        raise KeyError(did)
    f = source_path(d)
    src = d["meta"].get("source") or {}
    if what == "subtitles":
        try:  # the original lines' times: the old subtitle shows while its line is spoken
            spans = [(float(ln["at"]), float(ln["end"])) for ln in load_script(did)["lines"]]
        except (OSError, KeyError, TypeError, ValueError, RuntimeError):
            spans = []
        if len(spans) < 3:  # not translated yet: what Whisper heard, if it has listened
            try:
                heard = json.loads(f.with_suffix(".transcript.json").read_text(encoding="utf-8"))["segments"]
                spans = [(float(g["start"]), float(g["end"])) for g in heard]
            except (OSError, KeyError, TypeError, ValueError):
                spans = []
        if len(spans) < 3:  # nothing heard yet: frames spread over the film
            dur = float(src.get("duration") or probe(f)["duration"] or 0)
            spans = [(dur * (k + 0.5) / 26 - 0.3, dur * (k + 0.5) / 26 + 0.3) for k in range(1, 25)] if dur > 6 else []
        found, note = findbox.subtitles(f, spans)
        return {"band": found, "note": note}
    if what == "logos":
        info = src if src.get("width") else probe(f)
        boxes, note = findbox.logos(f, int(info["width"]), int(info["height"]), float(info.get("duration") or 0))
        return {"boxes": boxes, "note": note}
    raise ValueError(tr("Look for subtitles or logos"))


def band_filter(band: dict | None) -> str:
    """The band the owner set over the source's own subtitles (top and height as shares of the frame; blurred, or a
    flat colour), or ""."""
    if not band:
        return ""
    top, h = float(band["top"]), float(band["height"])
    if band.get("mode") == "solid":
        return f"drawbox=x=0:y=ih*{top:.4f}:w=iw:h=ih*{h:.4f}:color=0x{band.get('color', '#000000')[1:]}@1:t=fill"
    # the band is blurred hard and darkened (a flat box still lets the old letters show through): a chain to put
    # after the frame's crop, its result goes on like the crop's
    return (f"split[bnA][bnB];[bnB]crop=iw:ih*{h:.4f}:0:ih*{top:.4f},"
            f"boxblur=luma_radius='min(24,h/2-1)':luma_power=3:chroma_radius='min(12,ch/2-1)':chroma_power=3,"
            f"drawbox=x=0:y=0:w=iw:h=ih:color=black@0.45:t=fill[bnC];[bnA][bnC]overlay=0:H*{top:.4f}")


def clean_band(raw) -> dict | None:
    if raw in (None, False, ""):
        return None
    try:
        top, h = float(raw["top"]), float(raw["height"])
    except (KeyError, TypeError, ValueError):
        raise ValueError(tr("The subtitle box needs a top and a height")) from None
    if not (0 <= top < 1 and 0.02 <= h <= 0.5 and top + h <= 1.0001):
        raise ValueError(tr("The subtitle box must be inside the picture, 2 to 50 % of its height"))
    out = {"top": round(top, 4), "height": round(h, 4)}
    mode = raw.get("mode") or "blur"
    if mode not in BAND_MODES:
        raise ValueError(tr("The subtitle box is one of {choices}", choices=", ".join(BAND_MODES)))
    if mode == "solid":
        color = str(raw.get("color") or "#000000").upper()
        if not re.fullmatch(r"#[0-9A-F]{6}", color):
            raise ValueError(tr("A caption colour is written #RRGGBB, not {value}", value=color[:20]))
        out.update(mode="solid", color=color)
    return out


def _ffmpeg(did: int, step: str, cmd: list[str], length: float, lo: float, hi: float, log: Path) -> None:
    """Runs FFmpeg with `-progress`: the dub's percentage goes from lo to hi; stopping the dub stops FFmpeg."""
    with log.open("wb") as err:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err, text=True)
        try:
            for line in proc.stdout or []:
                if line.startswith(("out_time_us=", "out_time_ms=")) and length > 0:
                    us = line.split("=", 1)[1].strip()
                    if us.lstrip("-").isdigit():
                        _progress(did, step, lo + (hi - lo) * min(int(us) / 1e6 / length, 1.0))
        except Stopped:
            proc.kill()
            raise
        finally:
            proc.wait()
    if proc.returncode != 0:
        raise RuntimeError(tr("ffmpeg failed: {error}", error=log.read_text(encoding="utf-8", errors="replace")[-600:]))


def _render(did: int) -> None:
    d = get(did)
    f = source_path(d)
    m = d["meta"]
    src = m.get("source") or {}
    w, h = int(src.get("width") or 0) // 2 * 2, int(src.get("height") or 0) // 2 * 2
    lines, timing = _timing(did)
    length = float(m.get("length") or src.get("duration") or 0)
    work = folder(did) / "work"
    s, cues, originals = _captions(m, lines, timing, w, h, length, 0.06)
    (folder(did) / "film.fr.srt").write_text(subtitles.srt(cues), encoding="utf-8")
    burn = m.get("burn", True)
    out = folder(did) / "film.mp4"
    part = out.with_name("film.part.mp4")
    band = cover_filter(m, int(src.get("width") or 0), int(src.get("height") or 0))
    extra = length - float(src.get("duration") or length)
    base = f"[0:v]crop={w}:{h}:0:0" + (f",{band}" if band else "") + (
        f",tpad=stop_mode=clone:stop_duration={extra + 0.5:.3f}" if extra > 0.05 else "")  # last line runs past
    cmd = [config.ffmpeg(), "-y", "-v", "error", "-nostdin", "-i", str(f), "-i", str(folder(did) / "mix.wav")]
    fc, cur, n_in = f"{base}[v0]", "v0", 2
    if burn:
        _progress(did, "render", at("render"), tr("Drawing {n} French captions", n=len(cues)))
        track = subtitles.write_track(cues, work, s, 0.0, length, originals=originals)
        cmd += ["-f", "concat", "-safe", "0", "-i", str(track)]
        fc += f";[{n_in}:v]format=rgba[cap];[{cur}][cap]overlay=0:{s.y}:eof_action=pass[v1]"
        cur, n_in = "v1", n_in + 1
    logo = _logo_of(m)
    if logo:
        cmd += ["-i", str(logo_file())]
        fc += ";" + logo_filter(logo, w, h, f"{n_in}:v", cur, "v2")
        cur, n_in = "v2", n_in + 1
    cmd += ["-filter_complex", f"{fc};[{cur}]format=yuv420p[v]"]
    cmd += ["-map", "[v]", "-map", "1:a", "-t", f"{length:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf",
            "20", *(["-af", LOUDNORM] if sound_of(d)["enhance"] else []), "-c:a", "aac", "-b:a", "160k",
            "-movflags", "+faststart", "-progress", "pipe:1", "-nostats", str(part)]
    _progress(did, "render", at("render") + 1, tr("Making the dubbed film: {length}", length=clock(length)))
    _ffmpeg(did, "render", cmd, length, at("render") + 1, 99.5, folder(did) / "render.log")
    part.replace(out)
    update(did, meta={"film": _rel(out), "srt": _rel(folder(did) / "film.fr.srt"),
                      "film_mb": round(out.stat().st_size / 1e6, 1), "rendered_at": round(time.time())})


RUNNERS = {"download": _download, "drive": _to_drive, "transcribe": _transcribe, "translate": _translate,
           "voice": _voice, "background": _background, "mix": _mix, "render": _render}


# ---------- editing ----------
def _earliest(a: str | None, b: str) -> str:
    return b if a is None else min(a, b, key=STEPS.index)


def edit(did: int, data: dict) -> dict:
    """Saves the owner's changes: French lines ({i: text}), speakers of lines ({i: label}), a voice per speaker,
    the band over the old subtitles, the caption size, look and bilingual row, burned captions on or off, the tone of
    the translation, the sound, the logo and the review stop. Returns the dub; meta.stale says the film must be made
    again (from which step)."""
    d = get(did)
    if not d:
        raise LookupError(tr("Dub not found"))
    if d["status"] in ("queued", "running"):
        raise RuntimeError(tr("Wait for the dub to stop before changing it"))
    meta: dict = {}
    logs = []
    rerun = None
    if "lines" in data or "speakers_of" in data:
        plan = load_script(did)
        by_i = {ln["i"]: ln for ln in plan["lines"]}
        changed = 0
        for raw_i, text in (data.get("lines") or {}).items():
            ln = by_i.get(int(raw_i))
            if ln is None:
                raise ValueError(tr("Unknown line: {i}", i=raw_i))
            text = _one(text)[:600]
            if text != ln.get("text"):
                ln["text"] = text
                changed += 1
        for raw_i, label in (data.get("speakers_of") or {}).items():
            ln = by_i.get(int(raw_i))
            if ln is None:
                raise ValueError(tr("Unknown line: {i}", i=raw_i))
            label = _one(label)[:40]
            if label != ln.get("speaker"):
                ln["speaker"] = label
                changed += 1
        if changed:
            save_script(did, plan)
            chars = sum(len(ln["text"]) for ln in spoken(plan["lines"]))
            meta.update(lines=len(spoken(plan["lines"])), chars=chars, credits=tts.credits(chars),
                        speakers=speaker_list(plan))
            logs.append(tr("{n} lines changed", n=changed))
            rerun = "voice"
    if "voices" in data:
        raw = data.get("voices")
        if not isinstance(raw, dict):
            raise ValueError(tr("Voices must map each speaker to a voice"))
        picks = dict(d["meta"].get("voices") or {})
        for label, vid in raw.items():
            vid = _one(vid)[:80]
            if vid:
                picks[str(label)[:40]] = vid
            else:
                picks.pop(str(label), None)
        if picks != (d["meta"].get("voices") or {}):
            meta["voices"] = picks
            logs.append(tr("Voices changed"))
            rerun = "voice"
    if "main_voice" in data:
        vid = _one(data.get("main_voice"))[:80]
        if vid != (d["meta"].get("main_voice") or ""):
            meta["main_voice"] = vid or None
            rerun = "voice"
    if "band" in data:
        band = clean_band(data["band"])
        if band != d["meta"].get("band"):
            meta["band"] = band
            logs.append(tr("Box over the old subtitles: {where}",
                           where=f"{round(band['top'] * 100)}–{round((band['top'] + band['height']) * 100)} %")
                        if band else tr("Box over the old subtitles turned off"))
            rerun = rerun or "render"
    if "caption_size" in data:
        size = str(data["caption_size"])
        if size not in subtitles.SIZES:
            raise ValueError(tr("Caption size must be one of {choices}", choices=", ".join(subtitles.SIZES)))
        if size != d["meta"].get("caption_size"):
            meta["caption_size"] = size
            rerun = rerun or "render"
    if "burn" in data:
        burn = bool(data["burn"])
        if burn != d["meta"].get("burn", True):
            meta["burn"] = burn
            rerun = rerun or "render"
    if "style" in data:
        style = clean_style(data["style"])
        if style != (d["meta"].get("style") or []):
            meta["style"] = style
            logs.append(tr("Translation style changed: translate again to use it"))
            rerun = _earliest(rerun, "translate")
    if "sound" in data:
        old = sound_of(d)
        new = clean_sound(data["sound"], d["meta"].get("sound"))
        if new != old:
            meta["sound"] = new
            logs.append(tr("Sound changed"))
            step = ("voice" if new["speed"] != old["speed"] else
                    "mix" if any(new[k] != old[k] for k in ("voice", "background", "pitch")) else "render")
            rerun = _earliest(rerun, step)
    if "caption_look" in data:
        look = subtitles.clean_look(data["caption_look"])
        if look != {**subtitles.LOOK, **(d["meta"].get("caption_look") or {})}:
            meta["caption_look"] = look
            rerun = _earliest(rerun, "render")
    if "bilingual" in data:
        bilingual = bool(data["bilingual"])
        if bilingual != bool(d["meta"].get("bilingual")):
            meta["bilingual"] = bilingual
            rerun = _earliest(rerun, "render")
    if "logo" in data:
        logo = clean_logo(data["logo"])
        if logo and not logo_file().is_file():
            raise ValueError(tr("Add your logo picture first"))
        if logo != d["meta"].get("logo"):
            meta["logo"] = logo
            logs.append(tr("Logo turned on") if logo else tr("Logo turned off"))
            rerun = _earliest(rerun, "render")
    if "delogo" in data:
        boxes = clean_delogo(data["delogo"])
        if boxes != d["meta"].get("delogo"):
            meta["delogo"] = boxes
            logs.append(tr("Logo of the source covered: {n} boxes", n=len(boxes)) if boxes
                        else tr("Logo of the source no longer covered"))
            rerun = _earliest(rerun, "render")
    if "review" in data:
        meta["review"] = bool(data["review"])
    if rerun and d["status"] in ("done", "failed", "stopped", "review"):
        old = (d["meta"].get("stale") or rerun)
        meta["stale"] = min(old, rerun, key=STEPS.index)
    return update(did, meta=meta, log=" · ".join(logs) or None)


# ---------- parts ----------
def clean_part(raw: dict, length: float) -> dict:
    try:
        a, b = float(raw["start"]), float(raw["end"])
    except (KeyError, TypeError, ValueError):
        raise ValueError(tr("A part needs a start and an end")) from None
    a, b = max(a, 0.0), min(b, length) if length else b
    if b - a < PART_MIN or b - a > PART_MAX:
        raise ValueError(tr("A part lasts {lo} s to {hi} min", lo=int(PART_MIN), hi=int(PART_MAX // 60)))
    fmt = raw.get("format") or "tall"
    if fmt not in PART_FORMATS:
        raise ValueError(tr("Part format must be one of {choices}", choices=", ".join(PART_FORMATS)))
    return {"id": str(raw.get("id") or uuid.uuid4().hex[:8])[:16], "start": round(a, 2), "end": round(b, 2),
            "format": fmt, "title": _one(raw.get("title"))[:80]}


def set_parts(did: int, parts: list[dict]) -> dict:
    """Saves the list of parts to cut (rendered files of unchanged parts are kept)."""
    d = get(did)
    if not d:
        raise LookupError(tr("Dub not found"))
    if not isinstance(parts, list) or len(parts) > MAX_PARTS:
        raise ValueError(tr("At most {n} parts", n=MAX_PARTS))
    length = float(d["meta"].get("length") or (d["meta"].get("source") or {}).get("duration") or 0)
    old = {p["id"]: p for p in d["meta"].get("parts") or []}
    out = []
    for raw in parts:
        p = clean_part(raw, length)
        prev = old.get(p["id"])
        if prev and all(prev.get(k) == p[k] for k in ("start", "end", "format", "title")):
            p = {**prev, **p}
        out.append(p)
    return update(did, meta={"parts": out})


def line_ends(did: int) -> list[tuple[float, float]]:
    """(start, end) of each placed French line, in the film."""
    _, timing = _timing(did)
    return [(float(t["at"]), float(t["end"])) for t in timing]


def split_every(spans: list[tuple[float, float]], length: float, every: float, lo: float | None = None) -> list[dict]:
    """Parts of about `every` s back to back, each cut where a French line has ended (never in a line): a cut goes
    after the last line that ends before `every` s, or after the first line past it when none does; a last part
    shorter than `lo` (default half of `every`) joins the one before."""
    lo = every / 2 if lo is None else lo
    out: list[dict] = []
    a = 0.0
    ends = [e for _, e in spans]
    while length - a > 1.0:
        target = a + every
        if target >= length:
            out.append({"start": round(a, 2), "end": round(length, 2)})
            break
        inside = [e for e in ends if a + every * 0.6 <= e <= target]
        if inside:
            b = inside[-1] + 0.3
        else:
            later = [e for e in ends if e > target]
            b = later[0] + 0.3 if later else length
        # never cut in the middle of the next line
        for s, e in spans:
            if s < b < e:
                b = e + 0.3
        b = min(b, length)
        out.append({"start": round(a, 2), "end": round(b, 2)})
        a = b
    if len(out) > 1 and out[-1]["end"] - out[-1]["start"] < lo:
        last = out.pop()
        out[-1]["end"] = last["end"]
    return out


def suggest_parts(did: int, n: int = 6, lo: int = 62, hi: int = 90) -> list[dict]:
    """Claude reads the French lines and suggests the best self-contained moments, snapped to line edges."""
    d = get(did)
    if not d:
        raise LookupError(tr("Dub not found"))
    lines, timing = _timing(did)
    if not lines:
        raise RuntimeError(tr("The dub has no French line yet"))
    rows = [(t["at"], t["end"], _one(ln["text"])) for ln, t in zip(lines, timing, strict=True)]
    found: list[dict] = []
    chunks: list[list[tuple]] = []
    for r in rows:
        if not chunks or r[0] - chunks[-1][0][0] > PARTS_CHUNK:
            chunks.append([])
        chunks[-1].append(r)
    per = max(1, -(-n // len(chunks)))
    for ch in chunks:
        res = llm.ask_json(PARTS_PROMPT.format(title=d.get("title") or "", n=per, lo=lo, hi=hi,
                                               lines="\n".join(f"[{a:.1f}–{b:.1f}] {t}" for a, b, t in ch)),
                           PARTS_SYSTEM, effort="low")
        for p in (res.get("parts") if isinstance(res, dict) else None) or []:
            try:
                a, b = float(p["start"]), float(p["end"])
            except (KeyError, TypeError, ValueError):
                continue
            starts = [x[0] for x in ch]
            ends = [x[1] for x in ch]
            a = min(starts, key=lambda s: abs(s - a)) - 0.2
            b = min(ends, key=lambda e: abs(e - b)) + 0.4
            if b - a >= PART_MIN and not any(a < q["end"] and b > q["start"] for q in found):
                found.append({"start": round(max(a, 0), 2), "end": round(b, 2), "title": _one(p.get("title"))[:80]})
    return sorted(found, key=lambda p: p["start"])[:n]


def queue_parts(did: int, ids: list[str] | None = None) -> dict:
    d = get(did)
    if not d:
        raise LookupError(tr("Dub not found"))
    if d["status"] != "done" or d["meta"].get("stale"):
        raise RuntimeError(tr("Make the dubbed film first, then cut it"))
    parts = d["meta"].get("parts") or []
    if not parts:
        raise ValueError(tr("Add a part first"))
    with _lock:
        if did in _queued:
            raise RuntimeError(tr("This dub is already running"))
        _queued.add(did)
        _stop.discard(did)
    want = set(ids or [p["id"] for p in parts])
    parts = [{**p, "status": "queued", "error": None} if p["id"] in want else p for p in parts]
    d = update(did, meta={"parts": parts})
    _jobs.put((did, "parts", sorted(want)))
    _ensure_worker()
    return d


def _set_part(did: int, pid: str, **fields) -> None:
    with _lock:
        d = get(did)
        parts = [{**p, **fields} if p["id"] == pid else p for p in d["meta"].get("parts") or []]
        update(did, meta={"parts": parts})


def render_parts(did: int, ids: list[str]) -> None:
    for pid in ids:
        d = get(did)
        p = next((x for x in d["meta"].get("parts") or [] if x["id"] == pid), None)
        if not p:
            continue
        if did in _stop:
            _set_part(did, pid, status="stopped")
            continue
        _set_part(did, pid, status="running", pct=0)
        try:
            f = render_part(did, p)
            _set_part(did, pid, status="done", file=_rel(f), pct=100, mb=round(f.stat().st_size / 1e6, 1),
                      srt=_rel(f.with_suffix(".fr.srt")))
        except Stopped:
            _set_part(did, pid, status="stopped")
        except Exception as e:  # noqa: BLE001 — the part shows its error, the others go on
            _set_part(did, pid, status="failed", error=str(e)[:400])
    _stop.discard(did)


def _title_png(path: Path, title: str, w: int, size: int) -> Path:
    from PIL import Image, ImageDraw

    font = subtitles._font(size)
    img = Image.new("RGBA", (w, size * 3 + size // 2), (0, 0, 0, 0))
    dr = ImageDraw.Draw(img)
    words, rows, cur = title.split(), [], ""
    for word in words:
        test = f"{cur} {word}".strip()
        if cur and font.getlength(test) > w * 0.86:
            rows.append(cur)
            cur = word
        else:
            cur = test
    if cur:
        rows.append(cur)
    for k, row in enumerate(rows[:2]):
        dr.text((w / 2, size // 3 + k * round(size * 1.2)), row, font=font, fill=(255, 225, 0, 255), anchor="ma",
                stroke_width=max(size // 12, 2), stroke_fill=(0, 0, 0, 255))
    img.save(path)
    return path


def render_part(did: int, p: dict) -> Path:
    """One part of the dubbed film, with its own captions: the film's frame, or 1080×1920 with the picture centred on
    a blurred, darker copy of itself and the title above."""
    d = get(did)
    f = source_path(d)
    m = d["meta"]
    src = m.get("source") or {}
    sw, sh = int(src.get("width") or 0) // 2 * 2, int(src.get("height") or 0) // 2 * 2
    a, b = float(p["start"]), float(p["end"])
    length = b - a
    lines, timing = _timing(did)
    tall = p["format"] == "tall"
    w, h = TALL if tall else (sw, sh)
    work = folder(did) / "parts" / f"work-{p['id']}"
    s, cues, originals = _captions(m, lines, timing, w, h, float(m.get("length") or b), 0.2 if tall else 0.06)
    track = subtitles.write_track(cues, work, s, a, b, originals=originals)
    out = folder(did) / "parts" / f"part-{p['id']}.mp4"
    out.with_suffix(".fr.srt").write_text(subtitles.srt(cues, a, b), encoding="utf-8")
    band = cover_filter(m, int(src.get("width") or 0), int(src.get("height") or 0))
    pre = f"[0:v]crop={sw}:{sh}:0:0" + (f",{band}" if band else "")
    inputs = [config.ffmpeg(), "-y", "-v", "error", "-nostdin", "-ss", f"{a:.3f}", "-t", f"{length:.3f}", "-i", str(f),
              "-ss", f"{a:.3f}", "-t", f"{length:.3f}", "-i", str(folder(did) / "mix.wav"),
              "-f", "concat", "-safe", "0", "-i", str(track)]
    if tall:
        fc = (f"{pre},split[x][y];"
              f"[y]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,boxblur=12:3,"
              f"eq=brightness=-0.15,scale={w}:{h}[bg];"
              f"[x]scale={w}:-2[fg];[bg][fg]overlay=0:(H-h)/2[v0]")
        last = "v0"
        if p.get("title"):
            title = _title_png(work / "title.png", p["title"], w, round(w * 0.07))
            inputs += ["-i", str(title)]
            fc += f";[3:v]format=rgba[t];[v0][t]overlay=0:{round(h * 0.12)}[v1]"
            last = "v1"
        fc += f";[2:v]format=rgba[cap];[{last}][cap]overlay=0:{s.y}:eof_action=pass[vc]"
    else:
        fc = f"{pre}[v0];[2:v]format=rgba[cap];[v0][cap]overlay=0:{s.y}:eof_action=pass[vc]"
    last = "vc"
    logo = _logo_of(m)
    if logo:
        inputs += ["-i", str(logo_file())]
        fc += ";" + logo_filter(logo, w, h, f"{inputs.count('-i') - 1}:v", last, "vl")
        last = "vl"
    fc += f";[{last}]format=yuv420p[v]"
    level = LOUDNORM + "," if sound_of(d)["enhance"] else ""
    part = out.with_name(out.stem + ".part.mp4")
    cmd = [*inputs, "-filter_complex", fc, "-map", "[v]", "-map", "1:a", "-t", f"{length:.3f}", "-c:v", "libx264",
           "-preset", "veryfast", "-crf", "20", "-c:a", "aac", "-b:a", "160k", "-af", f"{level}afade=t=in:d=0.05,"
           f"afade=t=out:st={max(length - 0.3, 0):.3f}:d=0.3", "-movflags", "+faststart", "-progress", "pipe:1",
           "-nostats", str(part)]

    def tick(pct: float) -> None:
        _check(did)
        _set_part(did, p["id"], pct=round(pct, 1))

    with (work / "ffmpeg.log").open("wb") as err:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err, text=True)
        try:
            for line in proc.stdout or []:
                if line.startswith(("out_time_us=", "out_time_ms=")):
                    us = line.split("=", 1)[1].strip()
                    if us.lstrip("-").isdigit():
                        tick(100 * min(int(us) / 1e6 / length, 1.0))
        except Stopped:
            proc.kill()
            raise
        finally:
            proc.wait()
    if proc.returncode != 0:
        raise RuntimeError(tr("ffmpeg failed: {error}",
                              error=(work / "ffmpeg.log").read_text(encoding="utf-8", errors="replace")[-600:]))
    part.replace(out)
    shutil.rmtree(work, ignore_errors=True)
    return out


# ---------- for the app ----------
def view(d: dict, lines: bool = False) -> dict:
    """A dub for the API: files as /media paths, and the French lines with their timing when `lines`."""
    m = d.get("meta") or {}
    out = {k: d.get(k) for k in ("id", "link", "clip_id", "title", "status", "step", "pct", "message", "error",
                                 "created_at", "updated_at")}
    src = m.get("source") or {}
    out.update(source={k: src.get(k) for k in ("title", "uploader", "platform", "url", "width", "height", "duration")},
               language=m.get("language"), lines=m.get("lines"), chars=m.get("chars"), credits=m.get("credits"),
               speakers=m.get("speakers") or [], voices=m.get("voices") or {}, assigned=m.get("assigned") or {},
               main_voice=m.get("main_voice"), voice_names=m.get("voice_names") or {}, band=m.get("band"),
               caption_size=m.get("caption_size") or subtitles.DEFAULT_SIZE, burn=m.get("burn", True),
               review=m.get("review", True), stale=m.get("stale"), length=m.get("length"),
               film=m.get("film"), srt=m.get("srt"), film_mb=m.get("film_mb"), rendered_at=m.get("rendered_at"),
               background=m.get("background"), parts=m.get("parts") or [], log=m.get("log") or [],
               source_file=src.get("path"), cover=m.get("cover"), style=m.get("style") or [], sound=sound_of(d),
               caption_look={**subtitles.LOOK, **(m.get("caption_look") or {})}, bilingual=bool(m.get("bilingual")),
               logo=m.get("logo"), delogo=m.get("delogo"),
               drive={k: v for k, v in (m.get("drive") or {}).items() if k in ("status", "folder", "link", "error")}
               or None)
    if lines:
        try:
            plan = load_script(d["id"])
        except RuntimeError:
            plan = {"lines": []}
        try:
            timing = {t["i"]: t for t in json.loads((folder(d["id"]) / "timing.json").read_text(encoding="utf-8"))}
        except (OSError, json.JSONDecodeError):
            timing = {}
        out["script"] = [{**ln, "placed": timing.get(ln["i"])} for ln in plan["lines"]]
        out["register"] = plan.get("register")
    return out
