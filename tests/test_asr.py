"""Whisper guard: a transcription that never returns must not hold the single worker queue forever."""
import threading

import pytest

from motio import asr


def test_bounded_returns_the_value_and_passes_errors_on():
    assert asr.bounded(lambda: 7, 5) == 7
    with pytest.raises(ZeroDivisionError):
        asr.bounded(lambda: 1 / 0, 5)


def test_bounded_gives_up_on_a_call_that_hangs():
    gate = threading.Event()
    try:
        with pytest.raises(asr.Stuck) as e:
            asr.bounded(gate.wait, 0.05)
        assert "restart Motio" in str(e.value)
    finally:
        gate.set()  # let the abandoned thread end


def test_time_limit_grows_with_the_audio(tmp_path):
    wav = tmp_path / "a.16k.wav"
    wav.write_bytes(b"\0" * 32000 * 60)  # one minute of 16 kHz mono 16-bit
    assert asr.time_limit(wav) == asr.TIMEOUT_BASE + 60 * asr.TIMEOUT_PER_SECOND
    assert asr.time_limit(tmp_path / "missing.wav") == asr.TIMEOUT_BASE


def test_transcribe_fails_instead_of_waiting_forever(tmp_path, monkeypatch):
    src = tmp_path / "v.mp4"
    src.write_bytes(b"x")
    gate = threading.Event()
    monkeypatch.setattr(asr, "has_audio", lambda p: True)
    monkeypatch.setattr(asr, "_wav", lambda p: p)
    monkeypatch.setattr(asr, "_whisper", lambda wav: gate.wait())
    monkeypatch.setattr(asr, "time_limit", lambda wav: 0.05)
    try:
        with pytest.raises(asr.Stuck):
            asr.transcribe(src)
        assert not src.with_suffix(".transcript.json").exists()  # nothing cached: the next try transcribes again
    finally:
        gate.set()


def test_samples_read_the_16k_wav_as_floats(tmp_path):
    import wave

    import numpy as np

    f = tmp_path / "a.16k.wav"
    with wave.open(str(f), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(np.array([0, 16384, -32768, 32767], dtype="<i2").tobytes())
    got = asr.samples(f)
    assert got.dtype == np.float32 and got.tolist() == [0.0, 0.5, -1.0, 32767 / 32768]


# GPU or CPU (QA 2026-12-29: a GTX 1050 has no float16 and the PC had no CUDA 12 libraries, so every dub failed)

class _CT2:
    """A stand-in for ctranslate2: how many cards and which compute types the card offers."""

    def __init__(self, cards, types):
        self.cards, self.types = cards, types

    def get_cuda_device_count(self):
        return self.cards

    def get_supported_compute_types(self, device):
        return set(self.types)


@pytest.fixture
def gpu(monkeypatch):
    import sys
    monkeypatch.setattr(asr.config, "IS_APPLE_SILICON", False)
    monkeypatch.setattr(asr, "_cuda_failed", {"error": None})
    monkeypatch.setattr(asr, "_faster", {})
    monkeypatch.setattr(asr, "_missing_libs", lambda: [])

    def put(cards=1, types=("float16", "int8_float32", "float32")):
        monkeypatch.setitem(sys.modules, "ctranslate2", _CT2(cards, types))
    return put


def test_no_card_runs_on_the_cpu(gpu):
    gpu(cards=0)
    assert asr.faster_device() == ("cpu", "int8")
    assert asr.device_state() == {"device": "cpu", "compute_type": "int8", "gpu": False, "problem": None}


def test_a_card_without_float16_gets_a_type_it_runs(gpu):
    gpu(types=("int8", "int8_float32", "float32"))  # compute 6.1, like a GTX 1050
    assert asr.faster_device() == ("cuda", "int8_float32")
    gpu(types=("float16", "int8_float16", "int8"))
    assert asr.faster_device() == ("cuda", "float16")


def test_missing_cuda_libraries_keep_whisper_on_the_cpu(gpu, monkeypatch):
    gpu()
    monkeypatch.setattr(asr, "_missing_libs", lambda: ["cublas64_12.dll"])
    assert asr.faster_device() == ("cpu", "int8")
    state = asr.device_state()
    assert state["gpu"] and state["device"] == "cpu" and "cublas64_12.dll" in state["problem"]
    assert asr.runs_on() == "faster-whisper, CPU"


def _fake_whisper(monkeypatch, fails_on_cuda):
    import sys
    import types
    made = []

    class Model:
        def __init__(self, name, device, compute_type):
            made.append((name, device, compute_type))
            self.device = device

        def transcribe(self, audio, **kw):
            if self.device == "cuda" and fails_on_cuda(kw):
                raise RuntimeError("Library cublas64_12.dll is not found or cannot be loaded")
            seg = types.SimpleNamespace(start=0.0, end=1.0, text=" bonjour ")
            return iter([seg]), types.SimpleNamespace(language="zh")

    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=Model))
    return made


def test_a_card_that_fails_its_first_second_falls_back_to_the_cpu(gpu, monkeypatch):
    gpu()
    made = _fake_whisper(monkeypatch, lambda kw: True)
    model = asr.faster_model()
    assert model.device == "cpu"
    assert [m[1:] for m in made] == [("cuda", "float16"), ("cpu", "int8")]
    assert "cublas64_12.dll" in asr.device_state()["problem"]
    assert asr.faster_device() == ("cpu", "int8")  # remembered: the next film does not try the card again


def test_a_card_that_fails_on_the_film_finishes_it_on_the_cpu(gpu, monkeypatch, tmp_path):
    import wave

    gpu()
    made = _fake_whisper(monkeypatch, lambda kw: kw.get("vad_filter"))  # passes the one-second test, fails on the film
    wav = tmp_path / "a.16k.wav"
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\0\0" * 1600)
    segs, lang = asr._whisper(wav)
    assert segs == [{"start": 0.0, "end": 1.0, "text": "bonjour"}] and lang == "zh"
    assert [m[1] for m in made] == ["cuda", "cpu"]


def test_tools_say_where_whisper_runs(gpu, monkeypatch):
    from motio import tools
    gpu()
    monkeypatch.setattr(asr, "_missing_libs", lambda: ["cudnn64_9.dll"])
    g = tools.gpu()
    assert g["kind"] == "cuda" and not g["usable"] and "cudnn64_9.dll" in g["problem"]
    assert tools._runs_on() == {"device": "cpu", "compute_type": "int8"}
