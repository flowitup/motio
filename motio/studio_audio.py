"""Procedural sound for studio scenes: 14 Foley cues, 6 background beds, the voice-ducked mix, mastered to -14 LUFS.

Ported into Motio from explainer-video's `core/audio/synth_audio.py` and `mix_master.py` (MIT, Crazy Mei; see
motio/assets/studio/LICENSE-explainer-video). The sounds are synthesized with NumPy / SciPy, so there are no sample
packs and no keys. What changed: the two scripts are one module, the helpers take `pathlib` paths, FFmpeg is found
through `config.ffmpeg()`, and the command line is gone (`python -m motio studio` is the entry point).
"""
import math
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np
from scipy import signal

from . import config

SR = 48000


def soft_clip(x: np.ndarray, drive: float = 1.0) -> np.ndarray:
    return np.tanh(x * drive)


def adsr_env(n: int, attack: float, decay: float, sustain: float, release: float) -> np.ndarray:
    a = max(1, int(attack * SR))
    d = max(1, int(decay * SR))
    r = max(1, int(release * SR))
    s_len = max(0, n - a - d - r)
    if a + d + r > n:
        scale = n / float(a + d + r)
        a = max(1, int(a * scale))
        d = max(1, int(d * scale))
        r = max(1, n - a - d)
        s_len = 0
    env = np.concatenate([
        np.linspace(0.0, 1.0, a, endpoint=False),
        np.linspace(1.0, sustain, d, endpoint=False),
        np.full(s_len, sustain),
        np.linspace(sustain, 0.0, r, endpoint=True),
    ])
    if len(env) < n:
        env = np.pad(env, (0, n - len(env)))
    return env[:n]


def stereo_pan(mono: np.ndarray, pan: float = 0.0) -> np.ndarray:
    """Equal-power stereo panner (-1.0 left .. +1.0 right)."""
    angle = (np.clip(pan, -1.0, 1.0) + 1.0) * (math.pi / 4.0)
    left = mono * math.cos(angle)
    right = mono * math.sin(angle)
    return np.stack([left, right], axis=-1)


# ---------------------------------------------------------------------------
# 14 Studio Foley Sound Effects
# ---------------------------------------------------------------------------

def synth_sfx(kind: str, seed: int = 42, pan: float = 0.0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    k = kind.lower().strip()

    if k == "whoosh":
        dur = 0.36
        n = int(dur * SR)
        noise = rng.standard_normal(n)
        b, a = signal.butter(3, [220 / (SR / 2), 2600 / (SR / 2)], btype="band")
        swept = signal.lfilter(b, a, noise)
        t = np.linspace(0, 1, n)
        env = np.sin(np.pi * t) ** 1.8
        # Subtle stereo motion
        left = swept * env * np.linspace(1.0, 0.45, n)
        right = swept * env * np.linspace(0.45, 1.0, n)
        return np.stack([left, right], axis=-1) * 0.34

    if k == "pop":
        dur = 0.11
        n = int(dur * SR)
        t = np.arange(n) / SR
        freq = 160 + 460 * np.exp(-t * 42)
        phase = 2 * np.pi * np.cumsum(freq) / SR
        sig = np.sin(phase) * np.exp(-t * 32)
        return stereo_pan(sig * 0.42, pan)

    if k in ("click", "ui_click"):
        dur = 0.045
        n = int(dur * SR)
        t = np.arange(n) / SR
        sig = (np.sin(2 * np.pi * 1850 * t) * 0.65 + np.sin(2 * np.pi * 3400 * t) * 0.35) * np.exp(-t * 130)
        return stereo_pan(sig * 0.35, pan)

    if k in ("keystroke", "typewriter"):
        dur = 0.055
        n = int(dur * SR)
        t = np.arange(n) / SR
        burst = rng.standard_normal(n) * np.exp(-t * 170)
        b, a = signal.butter(2, [900 / (SR / 2), 5500 / (SR / 2)], btype="band")
        sig = signal.lfilter(b, a, burst) + np.sin(2 * np.pi * 920 * t) * np.exp(-t * 140) * 0.3
        return stereo_pan(sig * 0.32, pan)

    if k in ("marker", "highlighter"):
        dur = 0.28
        n = int(dur * SR)
        t = np.linspace(0, 1, n)
        noise = rng.standard_normal(n)
        b, a = signal.butter(2, [1600 / (SR / 2), 6200 / (SR / 2)], btype="band")
        felt = signal.lfilter(b, a, noise) * (np.sin(np.pi * t) ** 0.7)
        return stereo_pan(felt * 0.18, pan)

    if k == "riser":
        dur = 0.85
        n = int(dur * SR)
        t = np.linspace(0, 1, n)
        freq = 140 * (4.2 ** (t ** 1.7))
        phase = 2 * np.pi * np.cumsum(freq) / SR
        noise = rng.standard_normal(n)
        b, a = signal.butter(2, [400 / (SR / 2), 4500 / (SR / 2)], btype="band")
        shimmer = signal.lfilter(b, a, noise) * (t ** 2.2) * 0.35
        sig = (np.sin(phase) * 0.55 + shimmer) * (t ** 1.6) * np.linspace(1.0, 0.0, n) ** 0.12
        return stereo_pan(sig * 0.32, pan)

    if k in ("sub_drop", "impact", "stomp"):
        dur = 0.58
        n = int(dur * SR)
        t = np.arange(n) / SR
        freq = 44 + 125 * np.exp(-t * 19)
        phase = 2 * np.pi * np.cumsum(freq) / SR
        punch = rng.standard_normal(n) * np.exp(-t * 85) * 0.25
        sig = soft_clip(np.sin(phase) * np.exp(-t * 6.2) + punch, 1.35)
        return stereo_pan(sig * 0.48, pan)

    if k == "chime":
        dur = 0.65
        n = int(dur * SR)
        t = np.arange(n) / SR
        sig = (
            np.sin(2 * np.pi * 880 * t) * 0.55
            + np.sin(2 * np.pi * 1318.5 * t) * 0.30
            + np.sin(2 * np.pi * 1760 * t) * 0.15
        ) * np.exp(-t * 5.8)
        return stereo_pan(sig * 0.30, pan)

    if k == "radar_ping":
        dur = 0.52
        n = int(dur * SR)
        t = np.arange(n) / SR
        sig = np.sin(2 * np.pi * 1480 * t) * np.exp(-t * 7.5) * (1 - np.exp(-t * 250))
        return stereo_pan(sig * 0.28, pan)

    if k in ("paper_flip", "paper"):
        dur = 0.19
        n = int(dur * SR)
        t = np.linspace(0, 1, n)
        noise = rng.standard_normal(n)
        b, a = signal.butter(2, [1200 / (SR / 2), 7500 / (SR / 2)], btype="band")
        crisp = signal.lfilter(b, a, noise) * np.exp(-((t - 0.22) ** 2) / 0.035)
        return stereo_pan(crisp * 0.26, pan)

    if k == "data_tick":
        dur = 0.032
        n = int(dur * SR)
        t = np.arange(n) / SR
        sig = np.sin(2 * np.pi * 2450 * t) * np.exp(-t * 210)
        return stereo_pan(sig * 0.22, pan)

    if k == "glitch":
        dur = 0.14
        n = int(dur * SR)
        t = np.arange(n) / SR
        sq = np.sign(np.sin(2 * np.pi * (320 + 900 * ((t * 37) % 1)) * t))
        sig = sq * np.exp(-t * 18)
        return stereo_pan(sig * 0.20, pan)

    if k == "shutter":
        dur = 0.12
        n = int(dur * SR)
        t = np.arange(n) / SR
        c1 = rng.standard_normal(n) * np.exp(-t * 160)
        c2 = np.roll(rng.standard_normal(n) * np.exp(-t * 180), int(0.042 * SR))
        c2[: int(0.042 * SR)] = 0
        return stereo_pan((c1 + c2) * 0.25, pan)

    # Default: stamp
    dur = 0.26
    n = int(dur * SR)
    t = np.arange(n) / SR
    thud = np.sin(2 * np.pi * (65 + 180 * np.exp(-t * 38)) * t) * np.exp(-t * 16)
    snap = rng.standard_normal(n) * np.exp(-t * 95) * 0.45
    return stereo_pan(soft_clip(thud + snap, 1.4) * 0.42, pan)


# ---------------------------------------------------------------------------
# 6 Procedural Ambient BGM Underscore Generators
# ---------------------------------------------------------------------------

CHORD_PROGRESSIONS = {
    "editorial_pulse": [
        [220.0, 261.63, 329.63, 392.0],
        [174.61, 220.0, 261.63, 349.23],
        [196.0, 246.94, 293.66, 392.0],
        [164.81, 196.0, 246.94, 329.63],
    ],
    "minimal_pad": [
        [130.81, 196.0, 246.94, 293.66],
        [110.0, 164.81, 220.0, 261.63],
    ],
    "cyber_grid": [
        [110.0, 164.81, 220.0, 246.94],
        [87.31, 130.81, 174.61, 220.0],
        [98.0, 146.83, 196.0, 246.94],
    ],
    "docu_drone": [
        [73.42, 110.0, 146.83, 220.0],
        [65.41, 98.0, 146.83, 196.0],
    ],
    "bento_warm": [
        [261.63, 329.63, 392.0, 493.88],
        [220.0, 261.63, 329.63, 392.0],
        [174.61, 220.0, 261.63, 329.63],
        [196.0, 246.94, 293.66, 392.0],
    ],
    "finance_drive": [
        [146.83, 220.0, 293.66, 349.23],
        [130.81, 196.0, 261.63, 329.63],
        [116.54, 174.61, 233.08, 293.66],
        [130.81, 196.0, 261.63, 329.63],
    ],
}


def synth_bgm(style: str, duration: float, seed: int = 7) -> np.ndarray:
    total_n = max(1, int(duration * SR))
    chords = CHORD_PROGRESSIONS.get(style, CHORD_PROGRESSIONS["editorial_pulse"])
    bar_dur = 3.2 if style not in ("minimal_pad", "docu_drone") else 4.8
    bar_n = int(bar_dur * SR)
    num_bars = math.ceil(total_n / bar_n) + 1

    left = np.zeros(num_bars * bar_n, dtype=np.float64)
    right = np.zeros(num_bars * bar_n, dtype=np.float64)

    for b_idx in range(num_bars):
        chord = chords[b_idx % len(chords)]
        start = b_idx * bar_n
        t = np.arange(bar_n) / SR
        env = adsr_env(bar_n, 0.45, 0.4, 0.78, 0.55)

        pad_l = np.zeros(bar_n)
        pad_r = np.zeros(bar_n)
        for i, freq in enumerate(chord):
            detune = 1.0025 if i % 2 == 0 else 0.9975
            pad_l += np.sin(2 * np.pi * freq * t) * (0.28 / len(chord))
            pad_r += np.sin(2 * np.pi * (freq * detune) * t + 0.35) * (0.28 / len(chord))

        # Subtle rhythmic pulse for active explainer styles
        if style in ("editorial_pulse", "cyber_grid", "finance_drive", "bento_warm"):
            step_dur = bar_dur / 8.0
            for s_idx in range(8):
                st = int(s_idx * step_dur * SR)
                plen = min(int(step_dur * 0.85 * SR), bar_n - st)
                if plen <= 0:
                    continue
                pt = np.arange(plen) / SR
                arp_f = chord[s_idx % len(chord)] * 2.0
                pluck = np.sin(2 * np.pi * arp_f * pt) * np.exp(-pt * 9.5) * 0.085
                if s_idx % 2 == 0:
                    pad_l[st : st + plen] += pluck
                    pad_r[st : st + plen] += pluck * 0.6
                else:
                    pad_l[st : st + plen] += pluck * 0.6
                    pad_r[st : st + plen] += pluck

        left[start : start + bar_n] += pad_l * env
        right[start : start + bar_n] += pad_r * env

    # Warm lowpass filter so BGM never clashes with narrator voice frequencies
    b, a = signal.butter(2, 2200 / (SR / 2), btype="low")
    left = signal.lfilter(b, a, left[:total_n])
    right = signal.lfilter(b, a, right[:total_n])

    # Smooth fade-in and fade-out
    fade_in = min(int(0.6 * SR), total_n // 4)
    fade_out = min(int(1.1 * SR), total_n // 3)
    if fade_in > 1:
        ramp = np.linspace(0.0, 1.0, fade_in)
        left[:fade_in] *= ramp
        right[:fade_in] *= ramp
    if fade_out > 1:
        ramp = np.linspace(1.0, 0.0, fade_out)
        left[-fade_out:] *= ramp
        right[-fade_out:] *= ramp

    return np.stack([left, right], axis=-1) * 0.45


def write_wav_stereo(path: str | Path, audio: np.ndarray) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    clipped = np.clip(audio, -0.99, 0.99)
    pcm = (clipped * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


SFX_NAMES = ("whoosh", "pop", "click", "keystroke", "marker", "riser", "sub_drop", "chime", "radar_ping",
             "paper_flip", "data_tick", "glitch", "shutter", "stamp")
BGM_STYLES = tuple(CHORD_PROGRESSIONS)
DUCK_DB = -9.0  # the bed drops this much under the voice
VOICE_OFFSET = 0.25  # seconds before the voice starts


def _run(cmd: list) -> None:
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def read_wav_stereo(path: str | Path) -> np.ndarray:
    """Any audio file as 48 kHz stereo floats in [-1, 1], through FFmpeg."""
    with tempfile.TemporaryDirectory() as tmp:
        norm = Path(tmp) / "norm.wav"
        _run([config.ffmpeg(), "-y", "-i", str(path), "-ar", str(SR), "-ac", "2", "-c:a", "pcm_s16le", str(norm)])
        with wave.open(str(norm), "rb") as wf:
            raw = wf.readframes(wf.getnframes())
    return (np.frombuffer(raw, dtype=np.int16).astype(np.float64) / 32768.0).reshape(-1, 2)


def ducking_envelope(voice: np.ndarray | None, total_n: int, duck_db: float = DUCK_DB) -> np.ndarray:
    """Gain (1 = untouched) for the background bed: it sinks by `duck_db` while the narrator speaks."""
    env = np.ones(total_n, dtype=np.float64)
    if voice is None or len(voice) == 0:
        return env
    vlen = min(len(voice), total_n)
    peak = np.max(np.abs(voice[:vlen]), axis=1)
    win = max(1, int(0.12 * SR))  # level detector, 120 ms
    level = np.convolve(peak, np.ones(win) / win, mode="same")
    active = (level > 0.015).astype(np.float64)
    rel = max(1, int(0.22 * SR))  # attack / release, 220 ms
    smooth = np.convolve(active, np.ones(rel) / rel, mode="same")
    duck_gain = 10.0 ** (duck_db / 20.0)
    env[:vlen] = 1.0 - np.clip(smooth * 1.25, 0.0, 1.0) * (1.0 - duck_gain)
    return env


def master(duration: float, out: Path, bgm: str = "editorial_pulse", bgm_gain: float = 0.28,
           events: list | None = None, voice: str | Path | None = None, voice_offset: float = VOICE_OFFSET) -> dict:
    """Mix the voice, the bed (ducked under the voice) and the scene's sound events `[{t, sfx, gain, pan}]`, then
    master to -14 LUFS / -1.5 dBTP (FFmpeg loudnorm). Writes a 48 kHz stereo WAV to `out`."""
    voice_arr = None
    if voice and Path(voice).is_file():
        voice_arr = read_wav_stereo(voice)
        duration = max(duration, voice_offset + len(voice_arr) / SR + 0.6)
    total_n = max(int(duration * SR), 1)
    mix = np.zeros((total_n, 2), dtype=np.float64)

    shifted = None
    if voice_arr is not None:
        shifted = np.zeros((total_n, 2), dtype=np.float64)
        start = int(voice_offset * SR)
        n = min(len(voice_arr), total_n - start)
        if n > 0:
            shifted[start:start + n] = voice_arr[:n]
        mix += shifted * 0.95
    if bgm and bgm != "none":
        bed = synth_bgm(bgm, duration) * bgm_gain
        if shifted is not None:
            bed *= ducking_envelope(shifted, total_n)[:, None]
        mix += bed[:total_n]

    placed = 0
    for i, ev in enumerate(events or []):
        name = ev.get("sfx") or ev.get("type")
        if not name:
            continue
        clip = synth_sfx(name, seed=100 + i * 17, pan=float(ev.get("pan", 0.0))) * float(ev.get("gain", 0.72))
        start = max(0, int(float(ev.get("t", 0.0)) * SR))
        n = min(len(clip), total_n - start)
        if n > 0:
            mix[start:start + n] += clip[:n]
            placed += 1

    peak = float(np.max(np.abs(mix)))
    if peak > 0.96:  # headroom before loudnorm
        mix *= 0.92 / peak
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "mix.wav"
        write_wav_stereo(raw, mix)
        _run([config.ffmpeg(), "-y", "-i", str(raw), "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", str(SR), "-ac",
              "2", str(out)])
    return {"duration": round(duration, 3), "bgm": bgm, "sfx": placed, "voice": voice_arr is not None}
