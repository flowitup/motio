"""Skill sets installed from the app: the reference repositories we studied, any public GitHub repository, or a file.

Only the text files of a repository's skill folders are kept, in `data/skills/sets/<slug>/<skill>/`, next to a
`motio.json` that says where the set comes from, its licence and its version. Nothing in a set is run, and none of it
ships with Motio: each set is downloaded from its author's repository to the machine that runs the engine.

No account is needed. GitHub's API lists the files (60 calls an hour without an account), then a small repository comes
as one archive and a big one file by file, only the wanted ones: 2 MB of a 1.3 GB repository.
"""
import io
import json
import os
import re
import shutil
import tarfile
import threading
import time
import zipfile
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path
from typing import BinaryIO
from urllib.parse import quote

import httpx

from . import skills
from .i18n import tr, tr_n

MAX_FILE = 200_000  # bytes: Claude reads at most skills.READ_CHARS of other files in one call
MAX_FILES, MAX_BYTES = 1_000, 12_000_000  # kept of one set, every SKILL.md first
MAX_TEXT = 200_000_000  # bytes of text held in memory while an archive is read
MAX_UPLOAD = 50_000_000
BIG = 60_000_000  # bytes: a repository above this is fetched file by file
_transport = None  # tests: an httpx.MockTransport

# Licence name and whether it forbids commercial use, by words of the licence file; the first match wins.
_LICENCES = (("polyform noncommercial", "PolyForm Noncommercial", True),
             ("attribution-noncommercial", "CC BY-NC", True), ("gnu affero general public", "AGPL-3.0", False),
             ("gnu general public", "GPL", False), ("apache license", "Apache-2.0", False),
             ("mit license", "MIT", False), ("permission is hereby granted, free of charge", "MIT", False))


def catalogue() -> list[dict]:
    """The reference sets, licences read at the source on 2026-12-25. `restricted`: no commercial use, so the app warns
    and leaves the set out of "Install all". `only`: the skill folders to take when the repository has others. `extra`:
    files outside them that the skill needs (`wanted`)."""
    return [
        {"repo": "iart-ai/motion-skills", "title": "Motion Skills", "licence": "MIT",
         "what": tr("Motion design rules: easing, timing, charts, infographics, art direction")},
        {"repo": "doorlessai/explainer-video", "title": "Explainer Video", "licence": "MIT",
         "what": tr("How to make explainers drawn in code. Its 132 styles are already in Studio")},
        {"repo": "doorlessai/stickman-video-director", "title": "Stickman Video Director", "licence": "MIT",
         "what": tr("Stick-figure and whiteboard videos: story, staging, 20 styles")},
        {"repo": "lemomo-ai/lemo-opuscar", "title": "Lemo-Opuscar", "licence": "CC BY-NC 4.0",
         "only": ("plugin/skills/lemo-opuscar",),
         "extra": ("AGENTS.md", "DIRECTOR.md", "TECHNIQUE.md", "MY-STYLES.md", "styles/*/STYLE.md"),
         "what": tr("A director's guide and 99 film styles drawn in code. The author allows it for your own films, "
                    "paid ones too")},
        {"repo": "lumtekvn/lumreels", "title": "LumReels", "licence": "MIT",
         "what": tr("Drives the LumReels video server, so Motio rarely needs it. Its styles are already in Studio")},
        {"repo": "tuzhechen2005/opus-video-skills", "title": "Opus Video Skills", "licence": "MIT",
         "what": tr("Kinetic typography reels and hand-painted animation")},
        {"repo": "artemnovitckii/claude-animation-skills", "title": "Claude Animation Skills", "licence": "MIT",
         "what": tr("16 looks for reels: Vox collage, line art, low-poly, 3D cartoons, maps")},
        {"repo": "charlie947/motion-graphics-skills", "title": "Motion Graphics Skills", "licence": "MIT",
         "what": tr("15 recipes: charts, launch films, loops, Vox-style explainers, motion briefs")},
        {"repo": "alisadiq-ai/favstash-ai-video-editing-skills", "title": "FavStash Editing Skills",
         "licence": "Apache-2.0",  # its publishing skill teaches how to pass duplicate detection: never take it
         "only": ("skills/1-research", "skills/2-scripting", "skills/3-editing", "skills/3-styles-animated",
                  "skills/3-styles-characters", "skills/3-styles-on-camera"),
         "what": tr("Short videos: ideas, hooks and scripts, editing styles, characters")},
        {"repo": "0xS4N4TG/papercut-explainer", "title": "Papercut Explainer", "licence": "MIT",
         "what": tr("Cut-paper explainers: hooks, scripts, storyboards, voice")},
        {"repo": "fahniazz/claude-shorts-skills", "title": "Claude Shorts Skills", "licence": "MIT",
         "what": tr("Cartoon and Minecraft story shorts: scripts, captions, staging")},
        {"repo": "Agents365-ai/video-podcast-maker", "title": "Video Podcast Maker", "licence": "MIT",
         "what": tr("Shot lists and scripts for narrated explainer videos")},
        {"repo": "Tejashmakwana/motionmaxxing", "title": "MotionMaxxing", "licence": "Apache-2.0",
         "what": tr("Directing motion films that do not look generic")},
        {"repo": "Vincentwei1021/video-shotcraft", "title": "Video Shotcraft", "licence": "Apache-2.0",
         "what": tr("Product films: shot cards, beat sync, sound design")},
        {"repo": "Kianzzz/xilo-opus-video", "title": "Xilo Opus Video", "licence": "MIT",
         "what": tr("Choosing how to draw a video in code, with synthesized sound")},
        {"repo": "bangtutorial/bang-motion", "title": "Bang Motion", "licence": "MIT",
         "what": tr("Cinematic motion graphics in HTML and GSAP (in Indonesian)")},
        {"repo": "adunext/adu-motion-video", "title": "Adu Motion Video", "licence": "MIT",
         "what": tr("Motion packs for voice-over videos (in Chinese)")},
        {"repo": "Jackywxsz/motioncool", "title": "MotionCool", "licence": "MIT",
         "what": tr("Full-canvas explainers: sketch, pop collage, pixel RPG (in Chinese)")},
        {"repo": "kajisho5/ffmpeg-skill", "title": "FFmpeg Skill", "licence": "MIT",
         "what": tr("Editing with FFmpeg commands. Claude in Motio runs none, so it rarely needs it")},
        {"repo": "Vincentwei1021/video-talkcraft", "title": "Video Talkcraft", "licence": "PolyForm Noncommercial",
         "restricted": True, "what": tr("Talking videos cut like films: word timing, shot layers (in Chinese)")},
        {"repo": "Vincentwei1021/anything2explainer", "title": "Anything2Explainer",
         "licence": "PolyForm Noncommercial", "restricted": True,
         "what": tr("Dark science explainers from one topic (in Chinese)")},
    ]


# ---------- where a set comes from ----------
@dataclass(frozen=True)
class Source:
    repo: str  # owner/name
    ref: str = "HEAD"
    path: str = ""  # only the skills in this folder of the repository

    @property
    def slug(self) -> str:
        name = self.repo.replace("/", "--") + (f"--{self.path.rsplit('/', 1)[-1]}" if self.path else "")
        return re.sub(r"[^\w.-]", "-", name).lower()


_LINK = re.compile(r"(?:https?://(?:www\.)?github\.com/|git@github\.com:)?([\w-][\w.-]*)/([\w.-]+?)(?:\.git)?"
                   r"(?:/(?:tree|blob)/([^/]+)(?:/(.+?))?)?/?")


def parse(text: str) -> Source:
    """`owner/name`, a GitHub link (also to a folder or a SKILL.md in it), or a pasted `npx skills add owner/name`."""
    m = next((m for w in text.split() if (m := _LINK.fullmatch(re.split(r"[?#]", w)[0]))), None)
    if not m:
        raise ValueError(tr("Not a GitHub repository: {text}", text=text.strip()[:80]))
    return Source(f"{m[1]}/{m[2]}", m[3] or "HEAD", re.sub(r"(^|/)SKILL\.md$", "", m[4] or ""))


def folder() -> Path:
    return skills.folder() / "sets"


# ---------- which files to keep ----------
def _hidden(path: str) -> bool:
    return any(p.startswith(".") or p in skills.SKIP for p in path.split("/"))


def _is_licence(path: str) -> bool:
    return re.match(r"(?i)(licen[cs]e|notice)", path.rsplit("/", 1)[-1]) is not None


def _is_text(path: str, size: int) -> bool:
    return size <= MAX_FILE and (_is_licence(path) or Path(path).suffix.lower() in skills.TEXT)


def wanted(sizes: dict[str, int], name: str, only: Iterable[str] = (), extra: Iterable[str] = ()) -> dict[str, str]:
    """Which files of a repository (path → bytes) to keep, and where in the set: the licence and the text files of the
    skill folders. Hidden folders such as `.claude/skills` hold the skills its authors work with, so they count only
    when there are no others. `name`: what to call a skill at the root. `extra`: patterns of the files that the first
    skill needs from outside its folder; they go to its `library/`."""
    found = [p.removesuffix("SKILL.md").rstrip("/") for p in sizes if p.rsplit("/", 1)[-1] == "SKILL.md"]
    if only:
        found = [r for r in found if any(r == o or r.startswith(f"{o}/") for o in only)]
    found = [r for r in found if not _hidden(r.rpartition("/")[0])] or found
    roots = sorted(r for r in found if not any(r != o and (not o or r.startswith(f"{o}/")) for o in found))
    if not roots:
        return {}
    texts = [p for p, size in sizes.items() if _is_text(p, size)]
    out = {p: p for p in texts if "/" not in p and _is_licence(p)}
    names: set[str] = set()
    for r in roots:
        folder_name = r.rsplit("/", 1)[-1] or name
        while folder_name in names:
            folder_name += "-2"
        names.add(folder_name)
        for p in texts:
            rel = p.removeprefix(f"{r}/") if r else p
            if (not r or rel != p) and not _hidden(rel):
                out[p] = f"{folder_name}/{rel}"
            elif r == roots[0] and any(fnmatchcase(p, x) for x in extra):
                out[p] = f"{folder_name}/library/{p}"
    kept, total = {}, 0
    for p in sorted(out, key=lambda p: (not p.endswith("SKILL.md"), not _is_licence(p), not p.endswith(".md"),
                                        p.count("/"), p))[:MAX_FILES]:
        total += sizes[p]
        if total > MAX_BYTES:
            break
        kept[p] = out[p]
    return kept


# ---------- reading GitHub and archives ----------
def _only_github(request: httpx.Request) -> None:
    """Run before every request, redirects included: only GitHub's own hosts, only https."""
    host = request.url.host
    if request.url.scheme != "https" or not f".{host}".endswith((".github.com", ".githubusercontent.com")):
        raise httpx.RequestError(f"{request.url.scheme}://{host} is not GitHub", request=request)


def _missing(src: Source) -> LookupError:
    return LookupError(tr("Not found on GitHub: {repo}. A private repository cannot be installed", repo=src.repo))


def _listing(http: httpx.Client, src: Source) -> tuple[str, dict[str, int]] | None:
    """(version, {path: bytes}) of a repository; None when the API cannot say (its hourly limit, a huge repository)."""
    r = http.get(f"https://api.github.com/repos/{src.repo}/git/trees/{quote(src.ref, safe='')}",
                 params={"recursive": "1"})
    if r.status_code == 404:
        raise _missing(src)
    data = r.json() if r.status_code == 200 else {}
    if not data.get("tree") or data.get("truncated"):
        return None
    return data["sha"], {e["path"]: e.get("size") or 0 for e in data["tree"]
                         if e.get("type") == "blob" and e.get("mode") != "120000"}  # a link has no text of its own


def _fetch(http: httpx.Client, src: Source, paths: list[str], tell: Callable[[str], None]) -> dict[str, bytes]:
    """These files of a repository, eight at a time."""
    def one(path: str) -> bytes:
        r = http.get(f"https://raw.githubusercontent.com/{src.repo}/{quote(src.ref)}/{quote(path)}")
        r.raise_for_status()
        return r.content

    out: dict[str, bytes] = {}
    with ThreadPoolExecutor(8) as pool:
        for path, data in zip(paths, pool.map(one, paths), strict=True):
            out[path] = data
            if len(out) % 20 == 0:
                tell(tr("Downloading: {done} of {total} files", done=len(out), total=len(paths)))
    return out


class _Download:
    """A response as the file that `tarfile` reads from start to end."""

    def __init__(self, response: httpx.Response, tell: Callable[[str], None]):
        self.chunks, self.tell = response.iter_bytes(1 << 16), tell
        self.rest, self.done, self.told = b"", 0, time.time()

    def read(self, size: int) -> bytes:
        while len(self.rest) < size and (more := next(self.chunks, b"")):
            self.rest += more
            self.done += len(more)
            if time.time() - self.told > 1:
                self.told = time.time()
                self.tell(tr("Downloading: {mb} MB", mb=self.done // 1_000_000))
        out, self.rest = self.rest[:size], self.rest[size:]
        return out


def _texts(entries: Iterator[tuple[str, int, Callable[[], bytes]]]) -> dict[str, bytes]:
    """The text files among the entries (path, size, read) of an archive."""
    out: dict[str, bytes] = {}
    total = 0
    for path, size, read in entries:
        if _is_text(path, size):
            total += size
            if total > MAX_TEXT:
                raise ValueError(tr("Too big to install: more than {n} MB of text", n=MAX_TEXT // 1_000_000))
            out[path] = read()
    return out


def _archive(http: httpx.Client, src: Source, have: str, tell: Callable[[str], None]) -> tuple[str, dict | None]:
    """(commit, its text files) from the .tar.gz of a repository, read as it arrives. No files when the commit is the
    installed one, `have`."""
    with http.stream("GET", f"https://codeload.github.com/{src.repo}/tar.gz/{quote(src.ref)}") as r:
        if r.status_code == 404:
            raise _missing(src)
        r.raise_for_status()
        with tarfile.open(fileobj=_Download(r, tell), mode="r|gz") as tar:
            commit = str(tar.pax_headers.get("comment") or "")
            if commit and commit == have:
                return commit, None
            return commit, _texts((m.name.partition("/")[2], m.size, lambda m=m: tar.extractfile(m).read())
                                  for m in tar if m.isfile())


# ---------- writing a set ----------
def _safe(path: str) -> Path | None:
    """A path from a repository or an archive as one inside the set: no "..", no drive, nothing Windows refuses."""
    parts = [re.sub(r'[<>:"|?*\\\x00-\x1f]', "_", p).rstrip(". ") for p in path.split("/")]
    return Path(*parts) if all(parts) else None


def _licence(texts: Iterable[bytes]) -> tuple[str, bool]:
    text = " ".join(b"\n".join(texts).decode("utf-8", "replace").lower().split())
    return next(((name, restricted) for words, name, restricted in _LICENCES if words in text), ("", False))


def _save(slug: str, content: dict[str, bytes], place: dict[str, str], info: dict) -> int:
    """Write a set and return its number of skills. The one it replaces goes only when the new one is complete."""
    dest, new, old = folder() / slug, folder() / f".new-{slug}", folder() / f".old-{slug}"
    for d in (new, old):
        shutil.rmtree(d, ignore_errors=True)
    for path, rel in place.items():
        target = _safe(rel)
        if target and path in content:
            try:
                (new / target).parent.mkdir(parents=True, exist_ok=True)
                (new / target).write_bytes(content[path])
            except OSError:  # a name or a length this disk refuses: the skill works without that file
                continue
    count = len(skills.find(new))
    if not count:
        shutil.rmtree(new, ignore_errors=True)
        raise ValueError(tr("No SKILL.md found in {path}", path=info["title"]))
    if not info.get("licence"):
        name, restricted = _licence(content[p] for p in place if "/" not in p and _is_licence(p) and p in content)
        info = {**info, "licence": name, "restricted": restricted}
    (new / "motio.json").write_text(json.dumps({**info, "at": time.time()}, ensure_ascii=False, indent=1),
                                    encoding="utf-8")
    if dest.exists():
        os.replace(dest, old)
    os.replace(new, dest)
    shutil.rmtree(old, ignore_errors=True)
    return count


# ---------- install, update, remove ----------
_jobs: dict[str, dict] = {}
_lock = threading.Lock()
_slots = threading.Semaphore(2)  # two downloads at a time


def start(text: str) -> str:
    """Install a repository, or bring it up to date, in the background; `jobs()` tells how it goes. Returns the slug of
    the set. ValueError when `text` is not a repository."""
    src = parse(text)
    known = next((c for c in catalogue() if c["repo"].lower() == src.repo.lower() and not src.path), {})
    src = Source(known.get("repo") or src.repo, src.ref, src.path)
    title = known.get("title") or (f"{src.repo}/{src.path}" if src.path else src.repo)
    with _lock:
        if _jobs.get(src.slug, {}).get("status") == "running":
            return src.slug
        _jobs[src.slug] = {"slug": src.slug, "title": title, "status": "running", "message": tr("Waiting…"),
                           "error": None}
    threading.Thread(target=_run, args=(src, {**known, "title": title}), daemon=True, name="motio-skills").start()
    return src.slug


def _run(src: Source, known: dict) -> None:
    def tell(message: str, **more) -> None:
        with _lock:
            _jobs[src.slug].update(message=message, **more)

    try:
        with _slots:
            tell(tr("Reading the repository…"))
            tell(_install(src, known, tell), status="done")
    except httpx.HTTPError as e:
        tell("", status="failed", error=tr("Could not download from GitHub: {error}", error=str(e)[:200]))
    except Exception as e:  # shown next to the set
        tell("", status="failed", error=str(e)[:300] or type(e).__name__)


def _install(src: Source, known: dict, tell: Callable[[str], None]) -> str:
    """Download a set and write it. Returns what to say about it."""
    name = src.repo.rsplit("/", 1)[-1]
    only = (src.path,) if src.path else known.get("only", ())
    extra = known.get("extra", ())
    have = str(skills._json(folder() / src.slug / "motio.json").get("version") or "")
    version, content = "", None
    with httpx.Client(timeout=30.0, follow_redirects=True, transport=_transport,
                      event_hooks={"request": [_only_github]}) as http:
        listing = _listing(http, src)
        if listing:
            version, sizes = listing
            if version == have:
                return tr("Already up to date")
            if sum(sizes.values()) > BIG:
                try:
                    content = _fetch(http, src, list(wanted(sizes, name, only, extra)), tell)
                except httpx.HTTPStatusError:  # too many files asked for: take the archive, however big
                    pass
        if content is None:
            commit, content = _archive(http, src, have, tell)
            if content is None:
                return tr("Already up to date")
            version = version or commit
    place = wanted({p: len(b) for p, b in content.items()}, name, only, extra)
    count = _save(src.slug, content, place, {
        "title": known["title"], "repo": src.repo, "ref": src.ref, "path": src.path, "version": version,
        "licence": known.get("licence"), "restricted": bool(known.get("restricted"))})
    return tr("Installed: {n}", n=tr_n(count, "skill"))


def update(slug: str) -> str:
    """Bring an installed set up to date. Nothing is downloaded when its repository has not changed."""
    info = skills._json(_dir(slug) / "motio.json")
    if not info.get("repo"):
        raise ValueError(tr("This set came from a file: add the new file instead"))
    ref, path = info.get("ref") or "HEAD", info.get("path")
    return start(f"https://github.com/{info['repo']}/tree/{ref}" + (f"/{path}" if path else ""))


def start_all() -> None:
    """Install every reference set that is not there yet and whose licence allows paid videos."""
    for c in overview()["catalogue"]:
        if not c["installed"] and not c["restricted"]:
            start(c["repo"])


def update_all() -> None:
    for d in folder().glob("[!.]*/motio.json"):
        if skills._json(d).get("repo"):
            update(d.parent.name)


def jobs() -> list[dict]:
    with _lock:
        return [dict(j) for j in _jobs.values()]


def add_file(filename: str, stream: BinaryIO) -> str:
    """Install skills from a file: a `.zip` or `.skill` archive, or one SKILL.md. Returns the slug of the set."""
    data = stream.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise ValueError(tr("File too large (max {n} MB)", n=MAX_UPLOAD // 1_000_000))
    title = Path(filename).stem
    if filename.lower().endswith(".md"):
        title = skills.split(data.decode("utf-8", "replace"))[0].get("name") or title
        content = {"SKILL.md": data[:MAX_FILE]}
    else:
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                content = _texts((i.filename.replace("\\", "/"), i.file_size, lambda i=i: z.read(i))
                                 for i in z.infolist() if not i.is_dir())
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError):  # broken, or locked with a password
            raise ValueError(tr("Not a skill file: use a .zip, a .skill or a SKILL.md")) from None
    name = re.sub(r"[^\w.-]+", "-", title).strip("-.") or "skill"
    slug = f"file--{name.lower()}"
    _save(slug, content, wanted({p: len(b) for p, b in content.items()}, name), {"title": title})
    return slug


def _dir(slug: str) -> Path:
    d = folder() / slug
    if not re.fullmatch(r"[\w-][\w.-]*", slug) or not d.is_dir():
        raise LookupError(tr("Skill set not found"))
    return d


def remove(slug: str) -> None:
    """Delete an installed set: its files and its switches."""
    shutil.rmtree(_dir(slug))
    skills.forget(f"set:{slug}")
    with _lock:
        _jobs.pop(slug, None)


def overview() -> dict:
    """The reference sets with what is installed, and the downloads, for the Skills page."""
    rows = []
    for c in catalogue():
        slug = Source(c["repo"]).slug
        rows.append({"slug": slug, "repo": c["repo"], "title": c["title"], "what": c["what"], "licence": c["licence"],
                     "restricted": bool(c.get("restricted")), "installed": (folder() / slug).is_dir()})
    return {"catalogue": rows, "jobs": jobs()}
