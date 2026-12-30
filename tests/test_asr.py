"""Listening: tinyasr (the default) and Whisper (ASR_ENGINE=whisper); a transcription that never returns must not hold
the single worker queue forever."""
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
    monkeypatch.setenv("ASR_ENGINE", "whisper")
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
    monkeypatch.setenv("ASR_ENGINE", "whisper")  # the GPU only matters to Whisper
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


# tinyasr (owner 2026-12-30: tinyasr instead of Whisper)

def test_tinyasr_is_the_default_and_whisper_a_setting(monkeypatch):
    monkeypatch.delenv("ASR_ENGINE", raising=False)
    assert asr.engine() == "tinyasr" and asr.engine_name() == "tinyasr" and asr.runs_on() == "tinyasr, CPU"
    assert asr.device_state() == {"device": "cpu", "compute_type": "int4", "gpu": False, "problem": None}
    monkeypatch.setenv("ASR_ENGINE", "Whisper")
    assert asr.engine() == "whisper" and asr.engine_name() in ("faster-whisper", "mlx-whisper")
    monkeypatch.setenv("ASR_ENGINE", "anything else")
    assert asr.engine() == "tinyasr"


def test_every_language_has_one_recognizer():
    assert asr.model_for("zh") == "zh.tzf" and asr.model_for("ZH") == "zh.tzf"
    assert asr.model_for("yue") == "yue.tzf"
    assert asr.model_for("en") == "en-ru-uk.tzf"  # in four files: the preferred one
    assert asr.model_for("fr") == "fr-de.tzf" and asr.model_for("de") == "fr-de.tzf"
    assert asr.model_for("uz-Cyrl") == "uz.tzf" and asr.model_for("no") == "nl-sv-no-da-is-af.tzf"
    assert asr.model_for("xx") is None and asr.model_for("") is None
    langs = asr.languages()
    assert "zh" in langs and "fr" in langs and len(langs) == len(set(langs))
    assert all(asr.model_for(c) for c in langs)
    for name, (sha, size) in asr.TINYASR_FILES.items():
        assert len(sha) == 64 and size > 1_000_000, name


def _w(text, start, end, join=True):
    return [text, start, end, join]


def test_lines_cut_at_sentence_ends_and_pauses():
    pieces = [[_w("去", 0.1, 0.3, False), _w("年。", 0.3, 1.2), _w("我", 1.3, 1.5), _w("们", 1.5, 1.6),
               _w("好", 3.0, 3.2), _w("吗？", 3.2, 3.6)],
              [_w("Hello,", 5.0, 5.4, False), _w("world.", 5.5, 6.1, False)]]
    assert asr.lines(pieces) == [
        {"start": 0.1, "end": 1.2, "text": "去年。"},
        {"start": 1.3, "end": 1.6, "text": "我们"},  # a 1.4 s pause starts a new line
        {"start": 3.0, "end": 3.6, "text": "好吗？"},
        {"start": 5.0, "end": 6.1, "text": "Hello, world."},  # words with spaces
    ]


def test_long_sentences_end_at_a_comma_then_anywhere():
    words = [_w("字，" if k % 10 == 9 else "字", k * 0.5, k * 0.5 + 0.45) for k in range(60)]  # 30 s, no full stop
    out = asr.lines([words])
    assert len(out) >= 3
    assert all(g["end"] - g["start"] <= asr.LONGEST for g in out)
    assert out[0]["text"].endswith("，") and out[0]["end"] - out[0]["start"] >= asr.SOFT_AT


def test_a_short_sentence_end_waits_for_more():
    # "嗯。" alone is too short for a line of its own: it stays with what follows
    out = asr.lines([[_w("嗯。", 0.0, 0.3), _w("好", 0.4, 0.6), _w("的。", 0.6, 1.5)]])
    assert out == [{"start": 0.0, "end": 1.5, "text": "嗯。好的。"}]


class _Program:
    """A stand-in for the motio-asr program: what each command prints."""

    def __init__(self, lang="zh", words=None, code=0, err=""):
        self.calls = []
        self.lang, self.code, self.err = lang, code, err
        self.words = words or [[_w("你好。", 0.5, 1.6)], [_w("再见。", 3.0, 4.2)]]

    def __call__(self, cmd, **kw):
        import json
        import subprocess
        self.calls.append(cmd)
        if cmd[1] == "detect":
            out = json.dumps({"language": self.lang, "p": 0.9})
        else:
            out = "\n".join(json.dumps({"words": w}, ensure_ascii=False) for w in self.words)
        return subprocess.CompletedProcess(cmd, self.code, out, self.err)


@pytest.fixture
def tiny(tmp_path, monkeypatch):
    monkeypatch.delenv("ASR_ENGINE", raising=False)
    monkeypatch.delenv("ASR_LANGUAGE", raising=False)
    monkeypatch.setattr(asr, "tinyasr_bin", lambda: "/bin/motio-asr")
    monkeypatch.setattr(asr, "tinyasr_file", lambda name: tmp_path / name)
    monkeypatch.setattr(asr, "has_audio", lambda p: True)
    monkeypatch.setattr(asr, "_wav", lambda p: p)
    prog = _Program()
    monkeypatch.setattr(asr.subprocess, "run", prog)
    return prog


def test_tinyasr_detects_the_language_then_listens(tiny, tmp_path):
    src = tmp_path / "v.mp4"
    src.write_bytes(b"x")
    got = asr.transcribe(src)
    assert got == {"language": "zh", "engine": "tinyasr", "segments": [
        {"start": 0.5, "end": 1.6, "text": "你好。"}, {"start": 3.0, "end": 4.2, "text": "再见。"}]}
    detect, listen = tiny.calls
    assert detect[1] == "detect" and "zh" in detect[detect.index("--candidates") + 1].split(",")
    assert listen[1] == "transcribe" and listen[listen.index("--lang") + 1] == "zh"
    assert listen[listen.index("--model") + 1].endswith("zh.tzf")
    assert asr.transcribe(src) == got and len(tiny.calls) == 2  # cached next to the film


def test_asr_language_skips_detection(tiny, tmp_path, monkeypatch):
    monkeypatch.setenv("ASR_LANGUAGE", "fr")
    src = tmp_path / "v.mp4"
    src.write_bytes(b"x")
    assert asr.transcribe(src)["language"] == "fr"
    assert [c[1] for c in tiny.calls] == ["transcribe"]
    assert tiny.calls[0][tiny.calls[0].index("--model") + 1].endswith("fr-de.tzf")


def test_no_speech_gives_no_lines(tiny, tmp_path):
    tiny.lang = None
    src = tmp_path / "v.mp4"
    src.write_bytes(b"x")
    assert asr.transcribe(src) == {"language": None, "engine": "tinyasr", "segments": []}


def test_a_language_tinyasr_lacks_says_what_to_do(tiny, tmp_path):
    tiny.lang = "xx"
    src = tmp_path / "v.mp4"
    src.write_bytes(b"x")
    with pytest.raises(RuntimeError, match="Whisper"):
        asr.transcribe(src)
    assert not src.with_suffix(".transcript.json").exists()


def test_a_failing_program_gives_its_last_error_line(tiny, tmp_path):
    tiny.code, tiny.err = 1, "progress 0.10\nmodel: not a tzf file"
    src = tmp_path / "v.mp4"
    src.write_bytes(b"x")
    with pytest.raises(RuntimeError, match="not a tzf file"):
        asr.transcribe(src)


def test_a_stuck_program_is_stopped(tiny, tmp_path, monkeypatch):
    import subprocess

    def hang(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, kw["timeout"])
    monkeypatch.setattr(asr.subprocess, "run", hang)
    monkeypatch.setenv("ASR_LANGUAGE", "zh")
    src = tmp_path / "v.mp4"
    src.write_bytes(b"x")
    with pytest.raises(asr.Stuck):
        asr.transcribe(src)


def test_without_the_program_the_dub_says_so(tiny, tmp_path, monkeypatch):
    monkeypatch.setattr(asr, "tinyasr_bin", lambda: None)
    monkeypatch.setenv("ASR_LANGUAGE", "zh")
    src = tmp_path / "v.mp4"
    src.write_bytes(b"x")
    with pytest.raises(RuntimeError, match="build_asr"):
        asr.transcribe(src)


def test_model_files_are_checked_and_unpacked(tmp_path, monkeypatch):
    import gzip
    import hashlib

    import httpx

    body = b"model bytes" * 1000
    packed = gzip.compress(body)
    monkeypatch.setattr(asr, "tinyasr_dir", lambda: tmp_path / "m")
    monkeypatch.setitem(asr.TINYASR_FILES, "zh.tzf", (hashlib.sha256(packed).hexdigest(), len(packed)))
    seen = []

    def handler(request):
        seen.append(str(request.url))
        return httpx.Response(200, content=packed)
    client = httpx.Client(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(httpx, "stream", client.stream)
    got = asr.tinyasr_file("zh.tzf")
    assert got.read_bytes() == body and seen[0].endswith(f"{asr.TINYASR_REV}/models/zh.tzf.gz")
    assert sorted(p.name for p in (tmp_path / "m").iterdir()) == ["zh.tzf"]  # no part files left
    assert asr.tinyasr_file("zh.tzf") == got and len(seen) == 1

    monkeypatch.setitem(asr.TINYASR_FILES, "yue.tzf", ("0" * 64, 1))
    with pytest.raises(RuntimeError, match="checksum"):
        asr.tinyasr_file("yue.tzf")
    assert not (tmp_path / "m" / "yue.tzf").exists()
    assert sorted(p.name for p in (tmp_path / "m").iterdir()) == ["zh.tzf"]


def test_tools_show_tinyasr_and_no_gpu(monkeypatch, tmp_path):
    from motio import tools
    monkeypatch.delenv("ASR_ENGINE", raising=False)
    monkeypatch.delenv("ASR_LANGUAGE", raising=False)
    monkeypatch.setattr(asr, "tinyasr_dir", lambda: tmp_path)
    monkeypatch.setattr(asr, "tinyasr_bin", lambda: "/bin/motio-asr")
    got = tools.check()
    assert got["whisper"]["engine"] == "tinyasr" and got["whisper"]["model"] == "silero_vad + tinylid + zh"
    assert not got["whisper"]["ok"] and got["whisper"]["device"] == "cpu"
    assert got["gpu"]["kind"] is None
    for name in ("silero_vad.onnx", "tinylid.bin", "zh.tzf"):
        (tmp_path / name).write_bytes(b"x")
    assert tools.check()["whisper"]["ok"]
    monkeypatch.setenv("ASR_LANGUAGE", "en")
    assert tools.check()["whisper"]["model"] == "silero_vad + tinylid + en-ru-uk"
