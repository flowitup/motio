"""Studio mode ("Studio"): a French explainer drawn in code, in one of 132 scene styles.

All of this comes from the explainer-video project (MIT, Crazy Mei, https://github.com/doorlessai/explainer-video,
copied at commit ceeea8f; credit and licence in `assets/studio/LICENSE-explainer-video`) and now lives inside Motio:
the styles and their runtime (`assets/studio/styles`, `core/runtime`), three.js and playwright-core (`vendor/`), the
render and layout-check scripts (`core/render/*.mjs`, run with Node), the skill's playbooks (`knowledge/`, in Claude's
instructions below) and the sound (`studio_audio.py`, ported to Python).

How a video is made (`make`): the script and the voice are Motio's own (the usual steps); then Claude adapts the chosen
style's demo page to the narration (every on-screen word in French, scene windows from the voice's real timings), the
layout check runs on it (text inside the frame, no collisions, no blank or frozen picture; at most `REPAIRS` repair
rounds), headless Chrome plays the page frame by frame into FFmpeg (9:16, and 16:9 for the channels' wide copy), and
`studio_audio` mixes the voice, the style's background bed (ducked under the voice) and the scene's sound cues at
-14 LUFS. Needs Node.js and a Chrome / Chromium / Edge on the machine (the engine bundles neither).

The page Claude writes is run by Chrome, so it is checked first (`validate`): only the runtime and three.js may be
imported, no network, no storage, no eval; and the local server it is loaded from sends a Content-Security-Policy that
refuses everything outside itself.
"""
import json
import re
import shutil
import subprocess
import threading
import time
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

from . import chrome, config, db, llm, studio_audio
from .i18n import tr

MODE = "studio"
ASSETS = Path(__file__).parent / "assets" / "studio"
REV = "1"  # bump when the copied assets or scripts change: the work folder is rebuilt
UPSTREAM = "ceeea8fd35496b102381beea4924c22fc4d66b53"
DURATIONS = (70, 80, 90)  # the 62–90 s window of every Motio video (pipeline.MIN_SECONDS / MAX_SECONDS)
REPAIRS = 3  # repair rounds for a page whose layout check fails (upstream's bound)
SPEECH_OFFSET = studio_audio.VOICE_OFFSET  # the voice starts this long after 0: scene time = video time
FPS = 30
SCENE_TOKENS = 40000  # a whole page is written (thinking counts in this budget)
NODE_TIMEOUT = 3 * 3600  # a long 3D video on a machine with no GPU
CHECK_TIMEOUT = 300
MIN_STD = 4.5  # upstream's blank-picture threshold (grey-level standard deviation of a screenshot)
MIN_MOTION = 1.2  # and its frozen-picture threshold (mean difference between two screenshots)
MAX_PAGE = 200_000  # characters in a page Claude writes
HEAVY = 110_000  # a demo page longer than this (maps with embedded geometry) cannot be rewritten in one answer
ASPECTS = ("9:16", "16:9")

_lock = threading.Lock()


class StudioError(RuntimeError):
    pass


def is_studio(proj: dict | None) -> bool:
    return bool(proj) and proj.get("mode") == MODE


# ───────────────────────────── the styles ─────────────────────────────

def _size(folder: Path) -> int:
    try:
        return (folder / "demo" / "index.html").stat().st_size
    except OSError:
        return 0


@lru_cache(maxsize=1)
def _guided() -> tuple[dict, ...]:
    """Styles that have no demo page, only a written description for Claude to draw from (`assets/studio/guided/`):
    LumReels' guidance files (MIT), looks named after Lemo-Opuscar's groups and stickman styles (descriptions ours)."""
    try:
        data = json.loads((ASSETS / "guided" / "catalog.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ()
    return tuple({**d, "heavy": False, "guided": True} for d in data if isinstance(d, dict) and d.get("id"))


@lru_cache(maxsize=1)
def catalog() -> list[dict]:
    """Every style: id, source, collection, title, tagline, palette, background bed, best-for lines. In catalogue order:
    the 132 styles with a demo page first, then the guided ones (`guided: True`)."""
    rows = []
    for f in sorted((ASSETS / "styles").glob("*/style.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        rows.append({"id": d.get("id") or f.parent.name, "collection": d.get("station") or "",
                     "collection_title": d.get("stationTitleEn") or "", "title": d.get("titleEn") or f.parent.name,
                     "tagline": d.get("taglineEn") or "", "palette": [c for c in d.get("palette") or [] if
                                                                       isinstance(c, str)][:6],
                     "bgm": d.get("bgm") or "editorial_pulse", "best_for": d.get("bestForEn") or [],
                     "order": int(d.get("order") or 0), "heavy": _size(f.parent) > HEAVY,
                     "source": "explainer-video", "guided": False})
    return sorted(rows, key=lambda r: (r["order"], r["id"])) + [dict(g) for g in _guided()]


def style(style_id: str) -> dict:
    for s in catalog():
        if s["id"] == style_id:
            return s
    raise ValueError(tr("Unknown Studio style: {style}", style=style_id))


def collections() -> list[dict]:
    """[{id, title, count}] in catalogue order, for the picker."""
    seen: dict[str, dict] = {}
    for s in catalog():
        row = seen.setdefault(s["collection"], {"id": s["collection"], "title": s["collection_title"], "count": 0})
        row["count"] += 1
    return list(seen.values())


def preview(style_id: str) -> Path | None:
    """The poster of a style, when one is shipped or was made (`assets/studio/previews/<id>.jpg`)."""
    p = ASSETS / "previews" / f"{style(style_id)['id']}.jpg"
    return p if p.is_file() else None


# ─────────────────────────── the work folder ───────────────────────────

def node() -> str:
    exe = config.find("node")
    if not exe:
        raise StudioError(tr("Node.js is not installed: the Studio needs it (nodejs.org), then try again"))
    return exe


def browser() -> Path:
    exe = chrome.find()
    if not exe:
        raise StudioError(tr("Google Chrome, Chromium or Microsoft Edge is not installed: the Studio needs a browser"))
    return exe


def ready() -> tuple[bool, str]:
    """Whether Node.js and a browser are on this machine; the second value says what is missing."""
    try:
        node()
        browser()
    except StudioError as e:
        return False, str(e)
    return True, ""


def work() -> Path:
    """A writable copy of the copied project (`data/studio/work-<rev>/`): the scripts find `node_modules` next to
    them, and the pages Claude writes go in `scenes/`. Rebuilt when REV changes."""
    root = config.DATA / "studio" / f"work-{REV}"
    with _lock:
        if (root / ".ready").is_file():
            return root
        shutil.rmtree(root, ignore_errors=True)
        root.mkdir(parents=True)
        for name in ("core", "styles", "knowledge"):
            shutil.copytree(ASSETS / name, root / name)
        shutil.copytree(ASSETS / "vendor", root / "node_modules")  # vendor/ is node_modules/ (a name Git and the
        (root / "package.json").write_text(json.dumps({"name": "motio-studio", "private": True, "type": "module"}),
                                           encoding="utf-8")                      # bundlers might skip)
        (root / "scenes").mkdir()
        (root / ".ready").write_text(UPSTREAM, encoding="utf-8")
    return root


def _env() -> dict:
    import os
    env = dict(os.environ)
    env["MOTIO_FFMPEG"] = config.ffmpeg()
    env["MOTIO_CHROME"] = str(browser())
    return env


def _node(script: str, args: list[str], timeout: float, on_progress=None) -> dict:
    """Run one of the copied scripts and return its last JSON line. A non-zero exit still returns that line when it
    is JSON (the layout check exits 2 when it finds problems); anything else raises."""
    cmd = [node(), str(work() / "core" / "render" / script), *args]
    flags = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if config.IS_WIN else {}
    proc = subprocess.Popen(cmd, cwd=work(), env=_env(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            encoding="utf-8", errors="replace", **flags)
    last, errors = None, []
    deadline = time.monotonic() + timeout
    err_thread = threading.Thread(target=lambda: errors.extend(proc.stderr.readlines()[-30:]), daemon=True)
    err_thread.start()
    try:
        for line in proc.stdout:
            line = line.strip()
            if line.startswith("{"):
                try:
                    last = json.loads(line)
                except ValueError:
                    continue
                if on_progress and "progress" in last:
                    on_progress(float(last["progress"]))
            if time.monotonic() > deadline:
                proc.kill()
                raise StudioError(tr("The scene took too long to draw and was stopped"))
        proc.wait(timeout=30)
    finally:
        if proc.poll() is None:
            proc.kill()
    err_thread.join(1)
    if last is None or ("ok" not in last and "passed" not in last):
        raise StudioError(tr("The scene could not be drawn: {error}",
                             error=(" ".join(errors) or f"exit {proc.returncode}")[-400:]))
    if last.get("ok") is False:
        raise StudioError(tr("The scene could not be drawn: {error}", error=last.get("error") or ""))
    return last


# ───────────────────────────── Claude's part ─────────────────────────────

@lru_cache(maxsize=8)
def knowledge(extra: tuple[str, ...] = ()) -> str:
    """The skill's playbooks, as one block for Claude's instructions. `extra`: motion-skills playbooks (MIT, iart.ai)
    by name, each cut to 9,000 characters."""
    parts = []
    for name in ("workflow", "retention-hooks", "director-playbook", "dual-aspect-qa"):
        f = ASSETS / "knowledge" / f"{name}.md"
        if f.is_file():
            parts.append(f.read_text(encoding="utf-8").strip())
    for name in extra:
        f = ASSETS / "knowledge" / "motion-skills" / name / "SKILL.md"
        if f.is_file():
            parts.append(re.sub(r"\A---.*?---\s*", "", f.read_text(encoding="utf-8"), flags=re.S)[:9000].strip())
    return "\n\n---\n\n".join(parts)


_DATA_WORDS = re.compile(r"chart|graph|data|stat|figure|number|ticker|finance|map|timeline", re.I)


def playbooks(s: dict, guide: str = "") -> tuple[str, ...]:
    """Which motion-skills playbooks go with a guided style: direction and easing always, chart / infographic ones when
    the style is about data."""
    names = ["motion-art-direction", "animation-principles"]
    if _DATA_WORDS.search(f"{s.get('title', '')} {s.get('tagline', '')} {' '.join(s.get('best_for') or [])}"):
        names += ["chart-animation", "animated-infographic"]
    return tuple(names)


SCRIPT_SYSTEM = """Tu es créateur de vidéos explicatives pour une chaîne francophone (TikTok, Reels, Shorts), sur tous
les sujets. La vidéo est dessinée en code (scènes animées, pas de photos ni de séquences filmées) : tu écris la
voix off, et chaque ligne devient un moment de l'animation. Style : clair, vivant, précis, phrases courtes, sans
sensationnalisme. Tu réponds uniquement en JSON."""

SCRIPT_PROMPT = """Sujet : {topic}
Style visuel choisi : « {title} » ({tagline})

Écris un script de voix off en français de {n_min} à {n_max} lignes, {w_min}–{w_max} mots au total
(≈ {sec} secondes) :
- Ligne 1 : une accroche de 14 mots maximum qui ouvre sur un paradoxe visuel, un chiffre frappant ou un contraste
  (jamais « Bienvenue »).
- Chaque ligne fait au plus 20 mots et porte UNE idée ou UN chiffre, pour que l'image change à chaque ligne.
- Explique, donne le contexte, compare, apporte une analyse. Termine par une question ou une ouverture.
- Tu peux ajouter des connaissances générales bien établies, mais n'invente aucun fait précis (chiffre, nom, date,
  citation) dont tu n'es pas sûr. Reste neutre sur les sujets politiques.{extra}

Réponds avec :
{{"title_fr": "titre final (max 80 caractères)",
  "lines": [{{"text": "..."}}],
  "description": "2 phrases pour la description du post, sans hashtags",
  "hashtags": ["#...", "..."]}}"""

CHOOSE_SYSTEM = "You pick the best video style for a topic from a catalogue. Answer only with JSON."
CHOOSE_PROMPT = """Topic of a short French explainer video (9:16): {topic}

Catalogue (id | title | best for):
{rows}

Pick the ONE style whose visual language fits this topic best (a chart style for data, a map style for geography, a
dossier style for an investigation, a typographic style for an idea, and so on).
Answer: {{"style": "<id>", "why": "one sentence"}}"""

ADAPT_SYSTEM = """You adapt one scene page of a code-drawn video style to a new video. The page is an ES-module HTML
file for the explainer-video runtime (Canvas / Three.js), run by headless Chrome, played frame by frame.

""" + "{knowledge}" + """

HARD RULES
- Answer with the COMPLETE HTML file and nothing else: no explanation, no Markdown fence.
- Keep the demo's imports (only /core/runtime/*.js, "three" and /node_modules/three/... are allowed), its drawing code,
  its camera and its look: you change the CONTENT, not the craft. Keep the number and kind of acts of the demo unless
  the narration has fewer lines than it has acts (then merge acts).
- The page must stay a pure function of the time t: no Math.random(), no Date.now(), no fetch / XMLHttpRequest /
  WebSocket / eval / localStorage / cookies / external URLs / iframes. Use createRng(seed) and noise2D for randomness.
- Everything drawn on screen is in FRENCH (short: a headline of at most 6 words, a figure, a label), about the video's
  topic and the narration line of that moment. Numbers and names only if the topic or the narration gives them, or they
  are well-established facts; never invent a statistic. No real person's likeness, no real logo or brand unless the
  narration names it.
- Portrait 9:16: draw with st.isPortrait and st.safe, keep every text box at least 14 px inside the frame and out of
  the bottom 220 px (the platforms' own buttons), one big idea per beat, no two labels overlapping.
- DURATION is the total given. SCENES are contiguous windows covering 0..DURATION whose boundaries fall on the
  start of a narration line. CAPTIONS: one entry per narration line, text = the line exactly, start/end = its window
  (the first starts at the first line's start). EVENTS: keep the demo's sound cues but move them to the new scene
  starts and beats; sfx names must be among: whoosh, pop, click, keystroke, marker, riser, sub_drop, chime, radar_ping,
  paper_flip, data_tick, glitch, shutter, stamp (the demo may also use impact, stomp, ui_click, typewriter,
  highlighter, paper). Set stage.meta.narration to the lines joined by a space."""

ADAPT_PROMPT = """STYLE: {id} · {title} — {tagline}

STYLE.md:
{style_md}

DEMO PAGE (quality bar and the code to adapt):
<demo>
{demo}
</demo>

THE VIDEO TO MAKE
Title (French): {video_title}
Topic: {topic}
Aspect: 9:16 portrait (1080×1920), 30 fps.
DURATION = {total:.2f} seconds.
Narration lines (the voice speaks them in this order; windows in seconds):
{lines}

Return the complete adapted page."""

GUIDED_PROMPT = """STYLE: {id} · {title} — {tagline}

This style has no ready page. Below is its written description, then ONE reference page that shows how this runtime
works (imports, ExplainerStage, scenes, captions, events, the quality bar). WRITE A NEW PAGE from scratch that has the
look, layout, colours, motion and rhythm of the description, using the reference page only for the runtime's API and
structure. The description may be written for another engine (slots, files, fonts, timings of its own): take its
look and motion, ignore its engine instructions, and use only the fonts and libraries the reference page uses.

STYLE DESCRIPTION:
<style>
{guide}
</style>

REFERENCE PAGE (API and structure only, not the look):
<demo>
{demo}
</demo>

THE VIDEO TO MAKE
Title (French): {video_title}
Topic: {topic}
Aspect: 9:16 portrait (1080×1920), 30 fps.
DURATION = {total:.2f} seconds.
Narration lines (the voice speaks them in this order; windows in seconds):
{lines}

Return the complete new page."""

REPAIR_PROMPT = """The page below was checked and has problems. Fix ONLY what the problems need (move or shorten text,
change coordinates, split a crowded beat, repair the error) and return the COMPLETE corrected page, nothing else.

PROBLEMS
{problems}

PAGE
<page>
{page}
</page>"""


def lines_for(duration_sec: int) -> tuple[int, int]:
    """Number of script lines: one idea per line, a change of picture each (a little fewer than the AI mode's)."""
    return max(6, round(duration_sec / 7.5)), max(8, round(duration_sec / 5.0))


def choose(topic: str) -> str:
    """Let Claude pick a style id for a topic (the "Let Claude choose" option); falls back to the first style of the
    explainer collection when the answer is not an id."""
    rows = "\n".join(f"{s['id']} | {s['title']} | {'; '.join(s['best_for'][:2])}" for s in catalog() if not s["heavy"])
    r = llm.ask_json(CHOOSE_PROMPT.format(topic=topic, rows=rows), CHOOSE_SYSTEM, effort="low", light=True)
    picked = str(r.get("style") if isinstance(r, dict) else "").strip()
    ids = {s["id"] for s in catalog() if not s["heavy"]}
    return picked if picked in ids else "infographics-flat-motion"


def _clean_page(text: str) -> str:
    """Claude's answer without a Markdown fence or words around the page."""
    m = re.search(r"<!DOCTYPE html>.*</html>", text, re.S | re.I) or re.search(r"<html.*</html>", text, re.S | re.I)
    return (m.group(0) if m else text).strip()


def windows(plan: dict, nar: dict, total: float) -> list[dict]:
    """The narration lines with their windows in video time (the voice enters SPEECH_OFFSET late)."""
    lines, spans = plan["lines"], nar.get("lines") or []
    out = []
    for i, ln in enumerate(lines):
        a = (spans[i]["start"] if i < len(spans) else 0.0) + SPEECH_OFFSET
        b = (spans[i]["end"] if i < len(spans) else nar["duration"]) + SPEECH_OFFSET
        out.append({"text": ln["text"], "start": round(a, 2), "end": round(min(b, total), 2)})
    return out


def skeleton(technique: list[str]) -> str:
    """The demo page a guided style is written from: a small 2D page, or the smallest Three.js one for a 3D look."""
    want3d = any(t in ("three", "webgl-shader") for t in technique or [])
    best, size = "infographics-flat-motion", None
    if want3d:
        for c in catalog():
            f = ASSETS / "styles" / c["id"] / "demo" / "index.html"
            if c.get("guided") or c["heavy"] or not f.is_file():
                continue
            txt = f.read_text(encoding="utf-8")
            if "from 'three'" in txt or 'from "three"' in txt:
                if size is None or len(txt) < size:
                    best, size = c["id"], len(txt)
    return (ASSETS / "styles" / best / "demo" / "index.html").read_text(encoding="utf-8")


def guide_text(s: dict) -> str:
    """The written description of a guided style: LumReels' guidance file, or ours (group, palette, one line)."""
    if s.get("guide"):
        return (ASSETS / "guided" / s["guide"]).read_text(encoding="utf-8")[:14000]
    pal = ", ".join(s.get("palette") or [])
    return (f"Look: {s['title']} ({'; '.join(s.get('best_for') or [])}).\n{s['tagline']}\n"
            f"Suggested palette: {pal}.\nNo reference page exists: design the look yourself from this name and "
            "description, with what Canvas 2D or Three.js can draw. Keep one clear idea per beat.")


def adapt(style_id: str, title: str, topic: str, wins: list[dict], total: float) -> str:
    s = style(style_id)
    if s.get("guided"):
        lines = "\n".join(f"{i + 1}. [{w['start']:.2f}–{w['end']:.2f}] {w['text']}" for i, w in enumerate(wins))
        system = ADAPT_SYSTEM.replace("{knowledge}", knowledge(playbooks(s)))
        out = llm.complete(GUIDED_PROMPT.format(id=s["id"], title=s["title"], tagline=s["tagline"],
                                                guide=guide_text(s), demo=skeleton(s.get("technique") or []),
                                                video_title=title, topic=topic, total=total, lines=lines),
                           system, max_tokens=SCENE_TOKENS, effort="low", task="studio")
        return _clean_page(out)
    base = ASSETS / "styles" / s["id"]
    demo = (base / "demo" / "index.html").read_text(encoding="utf-8")
    style_md = (base / "STYLE.md").read_text(encoding="utf-8")[:6000] if (base / "STYLE.md").is_file() else ""
    lines = "\n".join(f"{i + 1}. [{w['start']:.2f}–{w['end']:.2f}] {w['text']}" for i, w in enumerate(wins))
    system = ADAPT_SYSTEM.replace("{knowledge}", knowledge())
    out = llm.complete(ADAPT_PROMPT.format(id=s["id"], title=s["title"], tagline=s["tagline"], style_md=style_md,
                                           demo=demo, video_title=title, topic=topic, total=total, lines=lines),
                       system, max_tokens=SCENE_TOKENS, effort="low", task="studio")
    return _clean_page(out)


def repair(page: str, problems: list[str]) -> str:
    out = llm.complete(REPAIR_PROMPT.format(problems="\n".join(f"- {p}" for p in problems[:30]), page=page),
                       ADAPT_SYSTEM.replace("{knowledge}", ""), max_tokens=SCENE_TOKENS, effort="low")
    return _clean_page(out)


# ───────────────────── checking a page before it is drawn ─────────────────────

_FORBIDDEN = [
    (r"\bfetch\s*\(", "network call (fetch)"), (r"XMLHttpRequest", "network call (XMLHttpRequest)"),
    (r"\bWebSocket\b", "WebSocket"), (r"sendBeacon", "sendBeacon"), (r"importScripts", "importScripts"),
    (r"\beval\s*\(", "eval"), (r"new\s+Function\b", "new Function"), (r"\bimport\s*\(", "dynamic import"),
    (r"document\s*\.\s*cookie", "cookies"), (r"\b(local|session)Storage\b", "storage"), (r"indexedDB", "indexedDB"),
    (r"window\s*\.\s*open\b", "window.open"), (r"<iframe", "iframe"), (r"<object|<embed", "embedded object"),
    (r"<link\b[^>]*\bhref", "external stylesheet"), (r"\bnavigator\s*\.\s*(clipboard|geolocation|mediaDevices)",
                                                   "browser device access"),
    (r"\bWorker\s*\(", "worker"), (r"location\s*(\.\s*(href|assign|replace)\s*)?=[^=]", "navigation"),
]
_URL = re.compile(r"https?://[^\s\"'`)<>]+")
_ALLOWED_URL = ("http://www.w3.org/",)
_IMPORT = re.compile(r"""(?:from|import)\s*["']([^"']+)["']""")
_SCRIPT_SRC = re.compile(r"<script\b[^>]*\bsrc\s*=", re.I)


def validate(page: str) -> list[str]:
    """What makes a page unsafe or unusable to run, before Chrome sees it (empty = fine). The layout problems come
    later, from the layout check."""
    problems = []
    if len(page) > MAX_PAGE:
        problems.append("the page is far too long")
    if "ExplainerStage" not in page:
        problems.append("the page does not use ExplainerStage")
    for pattern, name in _FORBIDDEN:
        if re.search(pattern, page):
            problems.append(f"not allowed: {name}")
    for url in _URL.findall(page):
        if not url.startswith(_ALLOWED_URL):
            problems.append(f"not allowed: external address {url[:60]}")
            break
    if _SCRIPT_SRC.search(page):
        problems.append("not allowed: a script loaded from a file (put the code inline)")
    for spec in _IMPORT.findall(page):
        if not (spec == "three" or spec.startswith("/core/runtime/") or spec.startswith("/node_modules/three/")
                or spec.startswith("./")):
            problems.append(f"not allowed: import of {spec[:60]}")
    impure = ((r"Math\s*\.\s*random\s*\(", "Math.random()"), (r"Date\s*\.\s*now\s*\(", "Date.now()"),
              (r"new\s+Date\s*\(\s*\)", "new Date()"), (r"performance\s*\.\s*now\s*\(", "performance.now()"))
    for pattern, name in impure:
        if re.search(pattern, page):
            problems.append(f"the page must be a pure function of t: remove {name}")
    return problems


def pixel_stats(shots: list[str]) -> dict:
    """Grey-level standard deviation of the least varied screenshot, and the largest mean difference between two
    consecutive screenshots: upstream's blank / frozen picture checks, done here with Pillow."""
    grays = []
    for p in shots:
        with Image.open(p) as im:
            grays.append(im.convert("L"))
    stds = [ImageStat.Stat(g).stddev[0] for g in grays]
    diffs = [ImageStat.Stat(ImageChops.difference(grays[i], grays[i + 1])).mean[0] for i in range(len(grays) - 1)]
    return {"min_std": min(stds) if stds else 0.0, "max_motion": max(diffs) if diffs else 10.0}


def check(rel: str, aspects: tuple[str, ...] = ("9:16",), shots: Path | None = None) -> list[str]:
    """The layout check on a page of the work folder (`rel` = path under it or a style id): the list of problems."""
    out = Path(shots) if shots else work() / "scenes" / "_check"
    shutil.rmtree(out, ignore_errors=True)
    rep = _node("readcheck.mjs", [rel, "--aspect", "both" if len(aspects) > 1 else aspects[0], "--shots", str(out)],
                CHECK_TIMEOUT)
    if rep.get("error"):
        raise StudioError(tr("The layout check could not run: {error}", error=rep["error"]))
    problems = []
    for aspect, a in (rep.get("aspects") or {}).items():
        problems += a.get("issues") or []
        stats = pixel_stats(a.get("shots") or [])
        if stats["min_std"] < MIN_STD:
            problems.append(f"[{aspect}] blank or near-uniform frame (pixel std {stats['min_std']:.1f})")
        if stats["max_motion"] < MIN_MOTION:
            problems.append(f"[{aspect}] frozen picture: nothing moves across the timeline")
    return problems


def build_scene(pid: int, style_id: str, title: str, topic: str, wins: list[dict], total: float, step,
                page: str | None = None) -> tuple[Path, list[str]]:
    """Adapt the style to the narration, check it, repair up to REPAIRS times. Returns the page (relative path under
    the work folder) and the layout problems that were left (a page that is unsafe never gets here: it raises)."""
    root = work()
    folder = root / "scenes" / str(pid)
    folder.mkdir(parents=True, exist_ok=True)
    rel = f"scenes/{pid}/index.html"
    if page is None:
        step("Scenes", 72, tr("Claude is adapting the style “{style}” to the narration",
                              style=style(style_id)["title"]))
        page = adapt(style_id, title, topic, wins, total)
    left: list[str] = []
    for attempt in range(REPAIRS + 1):
        problems = validate(page)
        unsafe = bool(problems)
        if not unsafe:
            (folder / "index.html").write_text(page, encoding="utf-8")
            step("Scenes", 76 + attempt, tr("Checking the layout (round {n})", n=attempt + 1))
            problems = check(rel)
        left = problems
        if not problems:
            break
        if attempt == REPAIRS:
            if unsafe:
                raise StudioError(tr("Claude's scene page was refused: {problems}", problems="; ".join(problems[:3])))
            break
        step("Scenes", 76 + attempt, tr("Fixing {n} layout problems (round {round})", n=len(problems),
                                        round=attempt + 1))
        page = repair(page, problems)
    (folder / "index.html").write_text(page, encoding="utf-8")
    return Path(rel), left


# ───────────────────────────── drawing and sound ─────────────────────────────

def draw(rel: str | Path, out: Path, aspect: str, progress=None, duration: float | None = None) -> dict:
    """Play a page of the work folder into a silent MP4 (and a poster): {duration, events}."""
    poster = out.with_suffix(".jpg")
    more = ["--duration", str(duration)] if duration else []  # a short trial of a page
    return _node("render.mjs", [str(rel), "--aspect", aspect, "--fps", str(FPS), "--out", str(out), "--poster",
                                str(poster), *more], NODE_TIMEOUT, progress)


def _srt(wins: list[dict]) -> str:
    def t(x: float) -> str:
        ms = round(x * 1000)
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"

    return "".join(f"{i}\n{t(w['start'])} --> {t(w['end'])}\n{w['text']}\n\n" for i, w in enumerate(wins, 1))


def _run(cmd: list) -> None:
    flags = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if config.IS_WIN else {}
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", **flags)
    if r.returncode:
        raise StudioError(f"ffmpeg: {r.stderr[-300:]}")


def make(pid: int, plan: dict, nar: dict, out: Path, step, *, style_id: str, topic: str, min_total: float,
         wide: bool = False) -> dict:
    """The video of a studio project from its script and voice: adapt, check, draw, mix, join. Returns what
    `render.render` returns (video, thumb, wide, duration, pieces, captions) plus `issues` (layout problems left)."""
    total = round(max(nar["duration"] + 0.6 + SPEECH_OFFSET, min_total), 2)
    wins = windows(plan, nar, total)
    title = plan["title_fr"]
    rel, left = build_scene(pid, style_id, title, topic, wins, total, step)
    (out / "captions.srt").write_text(_srt(wins), encoding="utf-8")
    sound = style(style_id)["bgm"]
    final, extra = out / "final.mp4", out / "final_wide.mp4"
    result = None
    for aspect, target in (("9:16", final), *((("16:9", extra),) if wide else ())):
        silent = out / f"scene_{aspect.replace(':', 'x')}.mp4"
        step("Render", 80, tr("Drawing the {aspect} video", aspect=aspect))
        res = draw(rel, silent, aspect, lambda p, a=aspect: step("Render", 80 + int(14 * p), None))
        result = result or res
        if res.get("pageErrors"):
            step("Render", 94, tr("The scene page reported an error: {error}", error=res["pageErrors"][0][:160]))
        wav = out / "audio" / "studio_master.wav"
        if aspect == "9:16":
            studio_audio.master(total, wav, bgm=sound, events=[e for e in res.get("events") or [] if e.get("sfx")],
                                voice=nar["audio"])
        _run([config.ffmpeg(), "-y", "-v", "error", "-i", str(silent), "-i", str(wav), "-map", "0:v", "-map", "1:a",
              "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-t", f"{total:.2f}", "-movflags", "+faststart",
              str(target)])
        silent.unlink(missing_ok=True)
        silent.with_suffix(".jpg").unlink(missing_ok=True)
    thumb = out / "thumb.jpg"
    _run([config.ffmpeg(), "-y", "-v", "error", "-ss", "1.2", "-i", str(final), "-frames:v", "1", "-q:v", "3",
          str(thumb)])
    db.update_project(pid, meta={"studio": {**((db.get_project(pid) or {}).get("meta", {}).get("studio") or {}),
                                            "issues": left[:20], "events": len(result.get("events") or []),
                                            "bgm": sound}})
    return {"video": str(final), "thumb": str(thumb), "wide": str(extra) if wide else None, "duration": total,
            "pieces": len(wins), "captions": len(wins), "issues": left}


# ───────────────────────────── the project ─────────────────────────────

def create(topic_text: str, duration: int = 80, style_id: str = "") -> int:
    """Create a Studio project (not started). ValueError (translated) when something is missing or wrong. `style_id`
    empty = Claude picks one when the script is written."""
    text = re.sub(r"\s+", " ", str(topic_text or "")).strip()[:300]
    if not text:
        raise ValueError(tr("Enter a topic for the Studio video"))
    if duration not in DURATIONS:
        raise ValueError(tr("Duration must be 70, 80 or 90 seconds"))
    if style_id and style(style_id)["heavy"]:
        raise ValueError(tr("This style is too large to adapt yet: pick another"))
    pid = db.create_project(None, text, mode=MODE)
    db.update_project(pid, log=tr("Studio video: {topic} · {duration} s", topic=text, duration=duration),
                      meta={"topic": text, "duration": duration, "studio": {"style": style_id or None}})
    return pid


def view(proj: dict) -> dict | None:
    """What the project page shows: the style, its collection, and the layout problems the check left."""
    if not is_studio(proj):
        return None
    meta = proj.get("meta") or {}
    st = meta.get("studio") or {}
    s = next((x for x in catalog() if x["id"] == st.get("style")), None)
    return {"topic": meta.get("topic"), "style": st.get("style"), "style_title": s["title"] if s else None,
            "collection": s["collection_title"] if s else None, "bgm": st.get("bgm"),
            "issues": st.get("issues") or [], "events": st.get("events")}
