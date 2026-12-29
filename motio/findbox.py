"""Suggests boxes on one film, for the owner to check before the dub covers them: where the film's own burned-in
subtitles sit (`subtitles`) and where a logo stands still (`logos`).

Brought back from the "Xoá logo" tool (PRs #16/#17, deleted in 97cc225) for the dub, on the owner's word
(2026-12-29). Nothing here changes a film: the app shows the boxes, the owner keeps, moves or drops them, and only the
boxes he saved on that one film are used when it is drawn. No OCR, no model, no download.

Subtitles: text that changes from one spoken line to the next. One grey frame in the middle of each of up to FRAMES
lines; per row of pixels, how many letter edges it has (`energy`) and how much they change between frames (`change`);
the band is the run of rows around the best one.
Logos: edges that stay at the same place in most frames while the picture behind them moves.
"""
import subprocess
from pathlib import Path

import numpy as np

from . import config
from .i18n import tr

WIDTH = 320  # px, frames are read at this width for the subtitles
FRAMES = 12  # spoken lines sampled
LETTER = 40  # brightness step (0-255) that counts as a letter's edge
LOWEST = 0.3  # subtitles are looked for below this share of the height (a title card at the top is not a subtitle)
MIN_SCORE = 0.004  # below this the film has no burned-in subtitles
PAD = 0.012  # share of the height added above and below the band

SAMPLES = 32  # frames read to find a logo
SMALL_W = 480
EDGE = 24  # brightness step between two pixels that counts as an edge
PERSIST = 0.6  # a logo's edge is at the same place in >= 60 % of the frames
MIN_MOTION = 0.2  # at least 20 % of the pixels must change, or a logo can't be told from the picture
MAX_BOXES = 4


def frame(src: Path, at: float, width: int = WIDTH) -> np.ndarray | None:
    """One grey frame at `at` s, `width` px wide, as a [h, w] uint8 array (None if FFmpeg reads nothing)."""
    r = subprocess.run([config.ffmpeg(), "-v", "error", "-nostdin", "-ss", f"{max(at, 0):.3f}", "-i", str(src),
                        "-frames:v", "1", "-vf", f"scale={width}:-2,format=gray", "-f", "rawvideo", "pipe:1"],
                       capture_output=True, timeout=60)
    if r.returncode != 0 or not r.stdout or len(r.stdout) % width:
        return None
    return np.frombuffer(r.stdout, np.uint8).reshape(-1, width)


def band(frames: list[np.ndarray]) -> dict | None:
    """{top, height} (shares of the height) of the rows whose letters change between frames, or None."""
    frames = [f for f in frames if f is not None]
    if len(frames) < 3 or len({f.shape for f in frames}) != 1:
        return None
    marks = np.stack([np.abs(np.diff(f.astype(np.int16), axis=1)) >= LETTER for f in frames]).astype(np.float32)
    energy = np.median(marks.mean(axis=2), axis=0)  # [h]
    change = np.abs(np.diff(marks, axis=0)).mean(axis=(0, 2))  # [h]: marks that stay (a logo) give ~0
    score = np.convolve(energy * change, np.ones(3) / 3, mode="same")
    h = score.size
    lo = int(h * LOWEST)
    if lo >= h or score[lo:].max() < MIN_SCORE:
        return None
    peak = lo + int(np.argmax(score[lo:]))
    keep = score >= score[peak] * 0.35
    top, bottom = peak, peak
    while top > lo and keep[top - 1]:
        top -= 1
    while bottom < h - 1 and keep[bottom + 1]:
        bottom += 1
    a = max(top / h - PAD, 0.0)
    b = min((bottom + 1) / h + PAD, 1.0)
    if not 0.02 <= b - a <= 0.35:
        return None
    return {"top": round(a, 4), "height": round(b - a, 4)}


def subtitles(src: Path, spans: list[tuple[float, float]]) -> tuple[dict | None, str | None]:
    """The band of the film's own subtitles from frames in the middle of spoken lines (start, end in s), and why
    none was found."""
    spans = [(a, b) for a, b in spans if b > a]
    if len(spans) < 3:
        return None, tr("Too few spoken lines to find the old subtitles: draw the box yourself")
    step = max(len(spans) / FRAMES, 1)
    picks = [spans[int(k * step)] for k in range(min(FRAMES, len(spans)))]
    found = band([frame(src, (a + b) / 2) for a, b in picks])
    return found, None if found else tr("No burned-in subtitles found: draw the box yourself")


def sample_gray(src: Path, width: int, height: int, duration: float, n: int = SAMPLES) -> np.ndarray:
    """n small grey frames spread over the first 3 minutes, [n, h, w] uint8."""
    sw = max(2, min(SMALL_W, width) // 2 * 2)
    sh = max(2, round(height * sw / max(width, 1) / 2) * 2)
    span = min(duration or 60.0, 180.0)
    r = subprocess.run([config.ffmpeg(), "-v", "error", "-nostdin", "-t", f"{span:.3f}", "-i", str(src), "-an", "-sn",
                        "-vf", f"fps={n / max(span, 0.5):.5f},scale={sw}:{sh},format=gray", "-frames:v", str(n),
                        "-f", "rawvideo", "-"], capture_output=True, timeout=600)
    if r.returncode != 0:
        raise RuntimeError(tr("FFmpeg could not read the video: {error}",
                              error=r.stderr.decode(errors="replace")[-300:]))
    buf = np.frombuffer(r.stdout, np.uint8)
    k = buf.size // (sw * sh)
    return buf[: k * sw * sh].reshape(k, sh, sw)


def _dilate(m: np.ndarray, r: int) -> np.ndarray:
    out = m.copy()
    for s in range(1, r + 1):
        out[s:, :] |= m[:-s, :]
        out[:-s, :] |= m[s:, :]
    rows = out.copy()
    for s in range(1, r + 1):
        out[:, s:] |= rows[:, :-s]
        out[:, :-s] |= rows[:, s:]
    return out


def _local_count(m: np.ndarray, r: int) -> np.ndarray:
    """Số điểm True trong ô (2r+1)² quanh mỗi điểm (ảnh tích phân)."""
    p = np.pad(m.astype(np.int32), r)
    c = np.zeros((p.shape[0] + 1, p.shape[1] + 1), np.int32)
    c[1:, 1:] = p.cumsum(0).cumsum(1)
    k = 2 * r + 1
    return c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]


def _components(m: np.ndarray) -> list[tuple[int, int, int, int]]:
    """Các vùng liền nhau (4 hướng) của mặt nạ: [(y0, x0, y1, x1)], y1/x1 không tính."""
    seen = np.zeros_like(m, dtype=bool)
    h, w = m.shape
    out = []
    for y, x in zip(*np.nonzero(m), strict=True):
        if seen[y, x]:
            continue
        seen[y, x] = True
        stack, y0, x0, y1, x1 = [(y, x)], y, x, y, x
        while stack:
            cy, cx = stack.pop()
            y0, x0, y1, x1 = min(y0, cy), min(x0, cx), max(y1, cy), max(x1, cx)
            for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                if 0 <= ny < h and 0 <= nx < w and m[ny, nx] and not seen[ny, nx]:
                    seen[ny, nx] = True
                    stack.append((ny, nx))
        out.append((int(y0), int(x0), int(y1) + 1, int(x1) + 1))
    return out




def find_static(frames: np.ndarray) -> tuple[list[dict], str | None]:
    """Logos that stand still: edges at the same place in most frames while the picture behind them moves.

    frames: [n, h, w] uint8 grey. Returns boxes as shares of the frame (x, y, w, h), clearest first, and why none was
    found.
    """
    n, h, w = frames.shape
    if n < 6:
        return [], tr("Video is too short to detect the logo: draw a box by hand")
    f = frames.astype(np.int16)
    if (f.std(axis=0) > 10).mean() < MIN_MOTION:
        return [], tr("The picture barely moves, so the logo can't be told apart from it: draw a box by hand")
    gx, gy = np.diff(f, axis=2)[:, :-1, :], np.diff(f, axis=1)[:, :, :-1]
    # edges of the same sign at the same place; the moving picture's edges cancel out in the mean
    steady = np.maximum(np.abs(gx.mean(axis=0)), np.abs(gy.mean(axis=0)))
    present = (np.maximum(np.abs(gx), np.abs(gy)) > EDGE).mean(axis=0)
    static = (steady > EDGE) & (present >= PERSIST)
    static &= _local_count(static, 2) >= 4  # lone points (detail that happens to stand still)
    static[static.mean(axis=1) > 0.5, :] = False  # black bars and frames: long straight lines
    static[:, static.mean(axis=0) > 0.5] = False
    if static.mean() > 0.15:
        return [], tr("Too many static details (fixed frame, black bars…): draw a box by hand")
    r = max(2, w // 60)  # joins the letters of one logo into one block
    found = []
    for y0, x0, y1, x1 in _components(_dilate(static, r)):
        if x1 - x0 > 0.6 * w or y1 - y0 > 0.4 * h:
            continue
        ys, xs = np.nonzero(static[y0:y1, x0:x1])
        if ys.size == 0:
            continue
        ty0, tx0, ty1, tx1 = y0 + ys.min(), x0 + xs.min(), y0 + ys.max() + 2, x0 + xs.max() + 2
        if min(ty1 - ty0, tx1 - tx0) < 3 or (ty1 - ty0) * (tx1 - tx0) < 0.0005 * w * h:
            continue
        found.append((float(steady[y0:y1, x0:x1][static[y0:y1, x0:x1]].sum()), ty0, tx0, ty1, tx1))
    found.sort(reverse=True)
    pad = 4  # px around the logo: its soft edge and shadow
    boxes = []
    for _, y0, x0, y1, x1 in found[:MAX_BOXES]:
        bx, by = max(x0 - pad, 0), max(y0 - pad, 0)
        bw, bh = min(x1 + pad, w) - bx, min(y1 + pad, h) - by
        boxes.append({"x": round(float(bx) / w, 4), "y": round(float(by) / h, 4), "w": round(float(bw) / w, 4),
                      "h": round(float(bh) / h, 4)})
    return boxes, None if boxes else tr("No static logo found: draw a box by hand")


def logos(src: Path, width: int, height: int, duration: float) -> tuple[list[dict], str | None]:
    """Still logos of the film. Subtitles that stay up for seconds can look still too: a box whose middle lies in the
    rows where letters change is dropped."""
    frames = sample_gray(src, width, height, duration)
    boxes, note = find_static(frames)
    sub = band(list(frames))
    if sub and boxes:
        boxes = [b for b in boxes if not sub["top"] <= b["y"] + b["h"] / 2 <= sub["top"] + sub["height"]]
        note = None if boxes else tr("No static logo found: draw a box by hand")
    return boxes, note
