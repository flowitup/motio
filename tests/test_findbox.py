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


# ---------- from the real dub on the owner's PC (QA 2026-12-29) ----------
def test_subtitles_shown_in_only_a_third_of_the_frames_are_still_found():
    """Frames taken between two subtitles have none: half the frames without one hid them from the median."""
    frames = _frames(n=24)
    for k, f in enumerate(frames):
        if k % 3:
            f[150:162] = f[100:112]  # no subtitle in two frames of three
    band = findbox.band(frames)
    assert band and band["top"] <= 150 / 180 <= band["top"] + band["height"]


def test_moments_fall_inside_the_spoken_lines():
    spans = [(0.0, 2.0), (10.0, 20.0), (30.0, 31.0)]
    got = findbox.moments(spans)
    assert len(got) == 24 and all(any(a < t < b for a, b in spans) for t in got)
    assert sum(10 < t < 20 for t in got) == 8  # several inside a long line, not only its middle
    many = [(float(k), k + 0.5) for k in range(100)]
    assert len(findbox.moments(many)) == 24


def test_red_letters_on_a_dark_picture_are_found_in_colour():
    """Red and the dark picture are about the same grey: only the colour shows the letters' edges."""
    g = _panning(logo=False) // 2 + 0  # a dark picture, grey 0-127
    rgb = np.repeat(g[..., None], 3, axis=3)
    red = np.array([200, 0, 30], np.uint8)  # grey ≈ 63: inside the picture's own range
    for y in (20, 34):
        rgb[:, y:y + 3, 380:460] = red
    rgb[:, 20:37, 380:383] = red
    rgb[:, 20:37, 457:460] = red
    assert not any(_holds(b, 382, 22, 76, 13) for b in findbox.find_static(findbox.gray(rgb))[0])  # grey misses it
    boxes, note = findbox.find_static(rgb)
    assert note is None and boxes and _holds(boxes[0], 382, 22, 76, 13)


def test_a_column_of_letters_down_one_side_is_kept_and_one_line_of_text_is_one_box():
    frames = _panning(logo=False)
    frames[:, 60:200:10, 462:470] = 255  # letters down the right side: 140 px of 270, 8 px wide
    frames[:, 15:25, 100:160:4] = 255  # one line of text in two parts...
    frames[:, 15:25, 172:240:4] = 255  # ...12 px apart
    boxes, note = findbox.find_static(frames)
    assert note is None and len(boxes) == 2
    assert any(_holds(b, 462, 60, 8, 131) for b in boxes)
    assert any(_holds(b, 100, 15, 137, 10) for b in boxes)
