import numpy as np

from motio import findbox


def _frames(n=12, h=180, w=320, seed=1):
    """Moving noise pictures (a film), each with a different line of 'letters' near the bottom and the same logo."""
    rng = np.random.default_rng(seed)
    out = []
    for k in range(n):
        f = (rng.random((h, w)) * 60 + 60).astype(np.uint8)
        f = np.repeat(f[:, ::8], 8, axis=1)[:, :w]  # soft blocks, few sharp edges
        cols = np.random.default_rng(k + 10).random(w) > 0.5  # this line's letters
        f[150:162, 40:280][:, cols[40:280]] = 250
        f[10:30, 260:300] = 0
        f[14:26, 266:294] = 255  # the logo: same place every frame
        out.append(f)
    return out


def test_the_old_subtitles_are_the_rows_whose_letters_change():
    band = findbox.band(_frames())
    assert band and band["top"] <= 150 / 180 <= band["top"] + band["height"]
    assert band["top"] + band["height"] <= 165 / 180 + 0.03 and band["height"] < 0.15


def test_a_logo_that_stands_still_is_not_a_subtitle_and_nothing_is_found_on_a_bare_film():
    frames = _frames()
    for f in frames:
        f[150:162] = f[100:112]  # no subtitles left
    assert findbox.band(frames) is None


def _panning(n=24, h=270, w=480, logo=True, bars=0, seed=0) -> np.ndarray:
    """Soft noise panning sideways (a moving camera) and a white-edged logo standing still at the top right."""
    rng = np.random.default_rng(seed)
    world = rng.integers(0, 256, (h, w + 4 * n)).astype(np.float32)
    world = (world + np.roll(world, 1, 0) + np.roll(world, 1, 1) + np.roll(world, 1, (0, 1))) / 4
    out = np.stack([world[:, 4 * i: 4 * i + w] for i in range(n)]).astype(np.uint8)
    if logo:
        out[:, 20:22, 380:460] = 255
        out[:, 48:50, 380:460] = 255
        out[:, 20:50, 380:382] = 255
        out[:, 20:50, 458:460] = 255
        out[:, 30:40, 395:445:6] = 255
    if bars:
        out[:, :bars] = 0
        out[:, h - bars:] = 0
    return out


def _holds(b, x, y, w, h, W=480, H=270):
    return b["x"] * W <= x and b["y"] * H <= y and (b["x"] + b["w"]) * W >= x + w and (b["y"] + b["h"]) * H >= y + h


def test_a_logo_that_stands_still_is_found():
    boxes, note = findbox.find_static(_panning())
    assert note is None and len(boxes) == 1 and _holds(boxes[0], 380, 20, 80, 30)
    assert boxes[0]["w"] * 480 < 100 and boxes[0]["h"] * 270 < 45
    boxes, note = findbox.find_static(_panning(bars=12))
    assert note is None and len(boxes) == 1 and _holds(boxes[0], 380, 20, 80, 30)


def test_no_logo_or_no_motion_gives_no_box():
    assert findbox.find_static(_panning(logo=False))[0] == []
    boxes, note = findbox.find_static(np.repeat(_panning(n=1), 24, axis=0))
    assert boxes == [] and "barely moves" in note
    assert findbox.find_static(_panning(n=3))[0] == []
