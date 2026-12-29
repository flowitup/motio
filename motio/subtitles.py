"""French captions of a dubbed film, drawn with Pillow and laid over the picture by FFmpeg.

The captions are a strip of PNG pictures as wide as the frame, one picture per caption, listed in an FFmpeg concat
file with how long each one shows (an empty picture between captions). No libass: Homebrew's FFmpeg on a Mac has
none. `cues` builds the captions from the placed lines (≤ 2 lines of ≤ 42 characters, French typography, captions.py).
The owner sets the look per film (`look`: text colour, outline colour and width) and may add the original line above
the French one, smaller (`bilingual`; `sources` gives each caption its original line).
"""
import re
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from . import captions, config
from .i18n import tr

SIZES = {"small": 0.042, "medium": 0.052, "large": 0.064}  # font size as a share of the frame's shorter side
DEFAULT_SIZE = "medium"
HOLD = 1.2  # s a caption stays after its line ends when the next line is still far
OUTLINES = {"none": 0.0, "thin": 0.05, "normal": 0.09, "thick": 0.14}  # outline width as a share of the font size
LOOK = {"color": "#FFFFFF", "outline": "#000000", "width": "normal"}
SOURCE_SCALE = 0.62  # the original line of bilingual captions, against the French font size


@dataclass
class Strip:
    w: int  # frame width
    h: int  # frame height
    size: int  # font size in px
    bottom: int  # px from the bottom of the frame to the bottom of the strip
    color: tuple[int, int, int] = (255, 255, 255)
    outline: tuple[int, int, int] = (0, 0, 0)
    width: float = OUTLINES["normal"]  # outline, share of the font size
    bilingual: bool = False  # a row for the original line above the French one

    @property
    def line(self) -> int:
        return round(self.size * 1.25)

    @property
    def source_size(self) -> int:
        return max(round(self.size * SOURCE_SCALE), 10)

    @property
    def top(self) -> int:
        """Room above the French lines: the original line, when bilingual."""
        return round(self.source_size * 1.3) if self.bilingual else 0

    @property
    def height(self) -> int:
        return self.top + captions.MAX_LINES * self.line + round(self.size * 0.5)

    @property
    def y(self) -> int:
        return max(self.h - self.bottom - self.height, 0)


def rgb(value, default: str = "#FFFFFF") -> tuple[int, int, int]:
    v = str(value or default).strip().lstrip("#")
    if not re.fullmatch(r"[0-9A-Fa-f]{6}", v):
        v = default.lstrip("#")
    return int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16)


def clean_look(raw) -> dict:
    """The owner's caption look: {color, outline: "#RRGGBB", width: none | thin | normal | thick}."""
    raw = raw if isinstance(raw, dict) else {}
    out = dict(LOOK)
    for k in ("color", "outline"):
        if raw.get(k) is not None:
            v = str(raw[k]).strip()
            if not re.fullmatch(r"#[0-9A-Fa-f]{6}", v):
                raise ValueError(tr("A caption colour is written #RRGGBB, not {value}", value=v[:20]))
            out[k] = v.upper()
    if raw.get("width") is not None:
        if raw["width"] not in OUTLINES:
            raise ValueError(tr("Outline must be one of {choices}", choices=", ".join(OUTLINES)))
        out["width"] = raw["width"]
    return out


def strip(w: int, h: int, size: str = DEFAULT_SIZE, bottom: float = 0.06, look: dict | None = None,
          bilingual: bool = False) -> Strip:
    """The caption strip of a w×h frame: font size from `size`, the strip's bottom `bottom` of the height up, the
    owner's `look` (colours, outline) and a row for the original line when `bilingual`."""
    px = max(round(min(w, h) * SIZES.get(size, SIZES[DEFAULT_SIZE])), 12)
    lk = {**LOOK, **(look or {})}
    return Strip(w, h, px, round(h * bottom), rgb(lk["color"]), rgb(lk["outline"], "#000000"),
                 OUTLINES.get(lk["width"], OUTLINES["normal"]), bilingual)


def _first_font(paths: list[str], size: int) -> ImageFont.FreeTypeFont:
    for p in paths:
        if p and Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default(size)


def _font(size: int) -> ImageFont.FreeTypeFont:
    return _first_font(config.font_candidates(), size)


def _cjk_font(size: int) -> ImageFont.FreeTypeFont:
    return _first_font(config.cjk_font_candidates(), size)


def fit(text: str, font, room: float) -> str:
    """`text` cut to `room` px with an ellipsis (by letter, so Chinese without spaces is cut too)."""
    text = " ".join(str(text or "").split())
    if font.getlength(text) <= room:
        return text
    while text and font.getlength(text + "…") > room:
        text = text[:-1]
    return text.rstrip() + "…"


def sources(all_cues: list[captions.Cue], spans: list[tuple[float, float]], originals: list[str]) -> list[str]:
    """The original line under each caption: the line whose span overlaps the caption most."""
    out = []
    for c in all_cues:
        best, score = "", 0.0
        for (a, b), text in zip(spans, originals, strict=True):
            o = min(b, c.end) - max(a, c.start)
            if o > score:
                best, score = text, o
        out.append(best)
    return out


def cues(texts: list[str], spans: list[tuple[float, float]], total: float, width: int, size: int) -> list[captions.Cue]:
    """Captions for lines read at `spans` (start, end in s): each line cut into ≤ 2-line captions that fit `width`
    px at `size` px, French typography; a caption goes off HOLD s after its words when the next one is far."""
    font = _font(size)
    room = width * 0.88

    def fits(text: str) -> bool:
        return font.getlength(text) <= room and len(text) <= captions.MAX_CHARS + 8

    words = captions.word_times(texts, [{"start": a, "end": b} for a, b in spans])
    return captions.build_cues(words, total, fits=fits, hold=HOLD)


def _picture(path: Path, cue: captions.Cue | None, s: Strip, font: ImageFont.FreeTypeFont, source: str = "",
             source_font: ImageFont.FreeTypeFont | None = None) -> Path:
    img = Image.new("RGBA", (s.w, s.height), (0, 0, 0, 0))
    if cue:
        d = ImageDraw.Draw(img)
        stroke = round(s.size * s.width)
        if s.width > 0:
            stroke = max(stroke, 2)
        rows = [" ".join(w.text for w in ln) for ln in cue.lines]
        y0 = s.top + round(s.size * 0.2)
        if s.bilingual and source and source_font is not None:
            d.text((s.w / 2, y0 - s.top), fit(source, source_font, s.w * 0.9), font=source_font,
                   fill=(*s.color, 235), anchor="ma", stroke_width=max(round(s.source_size * s.width), 1 if s.width
                                                                       else 0), stroke_fill=(*s.outline, 255))
        for i, text in enumerate(rows):
            d.text((s.w / 2, y0 + i * s.line), text, font=font, fill=(*s.color, 255), anchor="ma",
                   stroke_width=stroke, stroke_fill=(*s.outline, 255))
    img.save(path)
    return path


def write_track(all_cues: list[captions.Cue], work: Path, s: Strip, start: float = 0.0,
                end: float | None = None, originals: list[str] | None = None) -> Path:
    """Draws the captions that fall in [start, end] (times moved by -start) and writes the concat list.
    `originals`: the original line of each caption (`sources`), drawn above it when the strip is bilingual."""
    work.mkdir(parents=True, exist_ok=True)
    for old in work.glob("cap_*.png"):
        old.unlink(missing_ok=True)
    font = _font(s.size)
    source_font = _cjk_font(s.source_size) if s.bilingual else None
    end = end if end is not None else max((c.end for c in all_cues), default=0.0)
    rows = ["ffconcat version 1.0"]
    blank = _picture(work / "cap_blank.png", None, s, font)
    t = 0.0
    k = 0
    for n, c in enumerate(all_cues):
        a, b = max(c.start, start) - start, min(c.end, end) - start
        if b - a <= 0.01:
            continue
        if a > t + 0.005:
            rows += [f"file '{blank.name}'", f"duration {a - t:.3f}"]
        f = _picture(work / f"cap_{k:05d}.png", c, s, font, (originals or [])[n] if originals else "", source_font)
        rows += [f"file '{f.name}'", f"duration {b - max(a, t):.3f}"]
        t, k = b, k + 1
    if end - start > t + 0.005:
        rows += [f"file '{blank.name}'", f"duration {end - start - t:.3f}"]
    rows.append(f"file '{blank.name}'")  # concat ignores the last file's duration
    lst = work / "captions.ffconcat"
    lst.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return lst


def srt(all_cues: list[captions.Cue], start: float = 0.0, end: float | None = None) -> str:
    """SRT of the captions in [start, end], times moved by -start."""
    end = end if end is not None else float("inf")
    inside = []
    for c in all_cues:
        a, b = max(c.start, start), min(c.end, end)
        if b - a > 0.01:
            inside.append(captions.Cue(a - start, b - start, c.lines))
    return captions.to_srt(inside)
