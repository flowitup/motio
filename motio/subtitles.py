"""French captions of a dubbed film, drawn with Pillow and laid over the picture by FFmpeg.

The captions are a strip of PNG pictures as wide as the frame, one picture per caption, listed in an FFmpeg concat
file with how long each one shows (an empty picture between captions). No libass: Homebrew's FFmpeg on a Mac has
none. `cues` builds the captions from the placed lines (≤ 2 lines of ≤ 42 characters, French typography, captions.py).
"""
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from . import captions, config

SIZES = {"small": 0.042, "medium": 0.052, "large": 0.064}  # font size as a share of the frame's shorter side
DEFAULT_SIZE = "medium"
HOLD = 1.2  # s a caption stays after its line ends when the next line is still far


@dataclass
class Strip:
    w: int  # frame width
    h: int  # frame height
    size: int  # font size in px
    bottom: int  # px from the bottom of the frame to the bottom of the strip

    @property
    def line(self) -> int:
        return round(self.size * 1.25)

    @property
    def height(self) -> int:
        return captions.MAX_LINES * self.line + round(self.size * 0.5)

    @property
    def y(self) -> int:
        return max(self.h - self.bottom - self.height, 0)


def strip(w: int, h: int, size: str = DEFAULT_SIZE, bottom: float = 0.06) -> Strip:
    """The caption strip of a w×h frame: font size from `size`, the strip's bottom `bottom` of the height up."""
    px = max(round(min(w, h) * SIZES.get(size, SIZES[DEFAULT_SIZE])), 12)
    return Strip(w, h, px, round(h * bottom))


def _font(size: int) -> ImageFont.FreeTypeFont:
    for p in config.font_candidates():
        if p and Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default(size)


def cues(texts: list[str], spans: list[tuple[float, float]], total: float, width: int, size: int) -> list[captions.Cue]:
    """Captions for lines read at `spans` (start, end in s): each line cut into ≤ 2-line captions that fit `width`
    px at `size` px, French typography; a caption goes off HOLD s after its words when the next one is far."""
    font = _font(size)
    room = width * 0.88

    def fits(text: str) -> bool:
        return font.getlength(text) <= room and len(text) <= captions.MAX_CHARS + 8

    words = captions.word_times(texts, [{"start": a, "end": b} for a, b in spans])
    return captions.build_cues(words, total, fits=fits, hold=HOLD)


def _picture(path: Path, cue: captions.Cue | None, s: Strip, font: ImageFont.FreeTypeFont) -> Path:
    img = Image.new("RGBA", (s.w, s.height), (0, 0, 0, 0))
    if cue:
        d = ImageDraw.Draw(img)
        stroke = max(round(s.size * 0.09), 2)
        for i, ln in enumerate(cue.lines):
            text = " ".join(w.text for w in ln)
            y = round(s.size * 0.2) + i * s.line
            d.text((s.w / 2, y), text, font=font, fill=(255, 255, 255, 255), anchor="ma", stroke_width=stroke,
                   stroke_fill=(0, 0, 0, 255))
    img.save(path)
    return path


def write_track(all_cues: list[captions.Cue], work: Path, s: Strip, start: float = 0.0,
                end: float | None = None) -> Path:
    """Draws the captions that fall in [start, end] (times moved by -start) and writes the concat list."""
    work.mkdir(parents=True, exist_ok=True)
    for old in work.glob("cap_*.png"):
        old.unlink(missing_ok=True)
    font = _font(s.size)
    end = end if end is not None else max((c.end for c in all_cues), default=0.0)
    rows = ["ffconcat version 1.0"]
    blank = _picture(work / "cap_blank.png", None, s, font)
    t = 0.0
    k = 0
    for c in all_cues:
        a, b = max(c.start, start) - start, min(c.end, end) - start
        if b - a <= 0.01:
            continue
        if a > t + 0.005:
            rows += [f"file '{blank.name}'", f"duration {a - t:.3f}"]
        f = _picture(work / f"cap_{k:05d}.png", c, s, font)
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
