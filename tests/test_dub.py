"""dub.py: the whole film dubbed, edited and cut. Whisper, Claude, ElevenLabs and the separation model are faked; the
FFmpeg steps run for real when FFmpeg is installed (CI on Ubuntu has none)."""
import json
import subprocess
from pathlib import Path

import numpy as np
import pytest

from motio import asr, config, dub, llm, separate, subtitles, tts

has_ffmpeg = bool(config.find("ffmpeg")) and bool(config.find("ffprobe"))
needs_ffmpeg = pytest.mark.skipif(not has_ffmpeg, reason="needs ffmpeg")


# ---------- pure parts ----------
def test_short_original_lines_join_the_next_one():
    segs = [{"start": 0.0, "end": 0.6, "text": "嗯"}, {"start": 0.7, "end": 3.0, "text": "你好"},
            {"start": 5.0, "end": 8.0, "text": "再见"}]
    out = dub.merge_short(segs)
    assert [(g["start"], g["end"], g["text"]) for g in out] == [(0.0, 3.0, "嗯 你好"), (5.0, 8.0, "再见")]


def test_each_line_may_run_until_the_next_one_starts():
    segs = [{"start": 1.0, "end": 2.0}, {"start": 4.0, "end": 5.0}]
    assert dub.slots(segs, 10.0) == [(1.0, 4.0, 42), (4.0, 10.0, 84)]
    assert dub.budget(0.1) == 6


def test_a_long_line_is_read_faster_and_pushes_the_next_one_back():
    placed = dub.place([(0.0, 2.0), (2.0, 4.0), (10.0, 12.0)], [1.0, 3.0, 1.0])
    assert placed[0] == {"at": 0.0, "end": 1.0, "rate": 1.0}
    assert placed[1]["at"] == 2.0 and placed[1]["rate"] == dub.MAX_RATE  # 3 s into 1.92 s: capped
    assert placed[1]["end"] == pytest.approx(2 + 3 / dub.MAX_RATE, abs=1e-3)
    assert placed[2]["at"] == 10.0


def test_split_every_cuts_where_a_line_ends():
    spans = [(t, t + 4.0) for t in range(0, 300, 6)]  # a line every 6 s, 4 s long
    parts = dub.split_every([(float(a), b) for a, b in spans], 300.0, 75)
    assert parts[0]["start"] == 0 and parts[-1]["end"] == 300.0
    for p in parts:
        assert not any(a < p["end"] < b for a, b in spans), p  # never in the middle of a line
        assert 40 <= p["end"] - p["start"] <= 110
    assert all(parts[k]["end"] == parts[k + 1]["start"] for k in range(len(parts) - 1))


def test_voices_go_by_gender_and_the_main_voice_to_who_speaks_most():
    pool = [{"voice_id": "f1", "labels": {"gender": "female"}}, {"voice_id": "m1", "labels": {"gender": "male"}},
            {"voice_id": "m2", "labels": {"gender": "male"}}]
    speakers = [{"label": "A", "gender": "f", "lines": 3}, {"label": "B", "gender": "m", "lines": 9},
                {"label": "C", "gender": "f", "lines": 1}]
    got = dub.assign_voices(speakers, "main", pool)
    assert got["B"] == "main" and got["A"] == "f1" and got["C"] not in ("main", "f1")
    assert dub.assign_voices(speakers, "main", pool, {"A": "m2"})["A"] == "m2"


def test_the_subtitle_box_is_only_what_the_owner_sets():
    assert dub.clean_band(None) is None and dub.band_filter(None) == ""
    assert dub.clean_band({"top": 0.8, "height": 0.15}) == {"top": 0.8, "height": 0.15}
    assert "boxblur" in dub.band_filter({"top": 0.8, "height": 0.15})
    with pytest.raises(ValueError):
        dub.clean_band({"top": 0.9, "height": 0.2})


def test_envelope_is_one_while_the_voice_speaks():
    v = np.zeros(dub.SR * 2, np.float32)
    v[dub.SR // 2:dub.SR] = 0.5
    env = dub.envelope(v)
    assert env[0] == 0 and env[int(dub.SR * 0.75)] == pytest.approx(1.0) and env[-1] == 0


def test_a_link_or_a_found_video_is_needed():
    with pytest.raises(ValueError):
        dub.create("not a link")
    with pytest.raises(LookupError):
        dub.create(clip_id="youtube:nope")


# ---------- the original into Google Drive first ----------
@pytest.fixture
def fake_drive(monkeypatch):
    from motio import drive
    sent, fail = [], {"on": None}

    def upload(path, folder_id):
        if path.name == fail["on"]:
            fail["on"] = None
            raise drive.DriveError("Google Drive error 503: backend")
        sent.append((path.name, folder_id))
        return {"id": f"id-{path.name}"}

    monkeypatch.setattr(drive, "enabled", lambda: True)
    monkeypatch.setattr(drive, "_folder", lambda parts: "F1")
    monkeypatch.setattr(drive, "upload", upload)
    return sent, fail


def _dub_with_source():
    did = dub.create("https://www.bilibili.com/video/BV1ab411c7xx")
    f = dub.folder(did) / "source" / "film.mp4"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(b"film")
    dub.update(did, meta={"source": {"path": dub._rel(f), "title": "测试/片", "platform": "Bilibili",
                                     "url": "https://www.bilibili.com/video/BV1ab411c7xx", "width": 640,
                                     "height": 360, "duration": 12.0}})
    return did


def test_the_original_goes_to_drive_before_the_dub_and_a_retry_sends_only_the_rest(fake_drive):
    sent, fail = fake_drive
    assert dub.STEPS.index("drive") == dub.STEPS.index("download") + 1 < dub.STEPS.index("transcribe")
    did = _dub_with_source()
    fail["on"] = "info.json"
    with pytest.raises(Exception, match="503"):
        dub.RUNNERS["drive"](did)
    d = dub.get(did)["meta"]["drive"]
    assert d["status"] == "failed" and d["files"] == {"film.mp4": "id-film.mp4"}
    assert "/" not in d["folder"] and d["folder"].endswith(f"- dub-{did}")
    dub.RUNNERS["drive"](did)  # Make again: only info.json is sent
    assert [n for n, _ in sent] == ["film.mp4", "info.json"]
    v = dub.view(dub.get(did))
    assert v["drive"]["status"] == "copied" and v["drive"]["link"].endswith("/F1")
    info = json.loads((dub.folder(did) / "info.json").read_text(encoding="utf-8"))
    assert info["video"] == "film.mp4" and info["dub"] == did
    dub.RUNNERS["drive"](did)  # already there: nothing sent again
    assert len(sent) == 2


def test_a_picked_video_already_in_drive_is_not_sent_twice(fake_drive, monkeypatch):
    from motio import connector
    sent, _ = fake_drive
    did = _dub_with_source()
    dub.update(did, clip_id="bilibili:BV1ab411c7xx")
    monkeypatch.setattr(connector, "drive_of", lambda cid: {"status": "copied", "folder": "2026-12-29 x - ab",
                                                             "link": "https://drive.google.com/drive/folders/X"})
    dub.RUNNERS["drive"](did)
    assert not sent and dub.get(did)["meta"]["drive"]["link"].endswith("/X")


def test_without_a_google_sign_in_the_dub_goes_on_and_says_so(monkeypatch):
    from motio import drive
    monkeypatch.setattr(drive, "enabled", lambda: False)
    did = _dub_with_source()
    dub.RUNNERS["drive"](did)
    d = dub.get(did)["meta"]
    assert d["drive"] == {"status": "off"} and "Google Drive" in d["log"][-1]["text"]


# ---------- the whole film, with fakes ----------
def _film(path: Path, seconds: int = 12) -> Path:
    subprocess.run([config.ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=size=640x360:rate=25:"
                    f"duration={seconds}", "-f", "lavfi", "-i", f"sine=frequency=300:duration={seconds}",
                    "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(path)], check=True)
    return path


@pytest.fixture
def fakes(monkeypatch, tmp_path):
    film = _film(tmp_path / "film.mp4")
    calls = {"llm": [], "tts": []}

    def download(url, out_dir, **kw):
        out_dir.mkdir(parents=True, exist_ok=True)
        f = out_dir / "film.mp4"
        f.write_bytes(film.read_bytes())
        return {"path": str(f), "title": "测试", "uploader": "chan", "platform": "Bilibili", "url": url}

    from motio import search
    monkeypatch.setattr(search, "download", download)
    monkeypatch.setattr(asr, "transcribe", lambda f: {"language": "zh", "segments": [
        {"start": 0.5, "end": 3.0, "text": "你好，朋友"}, {"start": 4.0, "end": 6.5, "text": "今天我们去吃饭"},
        {"start": 8.0, "end": 10.5, "text": "好的"}]})

    def ask_json(prompt, system, **kw):
        calls["llm"].append(prompt)
        if "passages" in prompt:
            return {"parts": [{"start": 0.4, "end": 7.0, "title": "Le repas"}]}
        return {"title_fr": "Le repas", "speakers": {"A": {"who": "l'ami", "gender": "m"},
                                                     "B": {"who": "l'amie", "gender": "f"}},
                "register": "tu", "lines": [{"i": 0, "speaker": "A", "text": "Salut, mon ami !"},
                                            {"i": 1, "speaker": "B", "text": "Aujourd'hui, on va manger."},
                                            {"i": 2, "speaker": "A", "text": "D'accord."}]}

    monkeypatch.setattr(llm, "ask_json", ask_json)
    monkeypatch.setattr(tts, "default_voice", lambda: "main")
    monkeypatch.setattr(tts, "list_voices", lambda: [{"voice_id": "fem", "name": "Juliette",
                                                      "labels": {"gender": "female"}}])

    def read_line(text, voice, out_dir, before="", after=""):
        calls["tts"].append((text, voice))
        out_dir.mkdir(parents=True, exist_ok=True)
        f = out_dir / tts.cache_name(text, voice, tts.model())
        if not f.is_file():
            subprocess.run([config.ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i",
                            "sine=frequency=800:duration=1.2", "-c:a", "libmp3lame", str(f)], check=True)
        return f

    monkeypatch.setattr(tts, "read_line", read_line)
    monkeypatch.setattr(separate, "model_ready", lambda: True)

    def instrumental(src, out, start, dur, progress=None, sess=None):
        subprocess.run([config.ffmpeg(), "-v", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                        "-t", f"{dur:.3f}", "-c:a", "pcm_s16le", str(out)], check=True)
        return out

    monkeypatch.setattr(separate, "instrumental", instrumental)
    return calls


def _probe_duration(f: Path) -> float:
    return tts.probe_duration(f)


@needs_ffmpeg
def test_whole_film_is_dubbed_after_the_review_then_edited_and_cut(fakes):
    did = dub.create("https://www.bilibili.com/video/BV1xx411c7mD")
    dub.run(did, "download")
    d = dub.get(did)
    assert d["status"] == "review", d["error"]
    assert d["meta"]["lines"] == 3 and d["meta"]["credits"] == d["meta"]["chars"] > 0
    assert d["title"] == "Le repas" and not fakes["tts"]  # nothing read before the owner says so
    assert d["meta"]["drive"] == {"status": "off"}  # no Google sign-in in tests: the dub goes on
    cover = config.DATA / d["meta"]["cover"]  # a still of the film for the app's list
    assert cover.parent == dub.folder(did) and dub.probe(cover)["width"] == 640
    assert dub.view(d)["cover"] == d["meta"]["cover"]

    dub.run(did, "voice")
    d = dub.get(did)
    assert d["status"] == "done", d["error"]
    film = config.DATA / d["meta"]["film"]
    assert film.is_file() and _probe_duration(film) == pytest.approx(12, abs=0.6)
    srt = (config.DATA / d["meta"]["srt"]).read_text(encoding="utf-8")
    assert "Salut, mon ami\u00a0!" in srt and "D’accord." in srt  # French typography
    voices = {v for _, v in fakes["tts"]}
    assert voices == {"main", "fem"}  # one voice per speaker
    timing = json.loads((dub.folder(did) / "timing.json").read_text())
    assert [t["at"] for t in timing] == [0.5, 4.0, 8.0]

    # an edited line is read again alone, and the film is marked to make again from the voice
    n = len(fakes["tts"])
    d = dub.edit(did, {"lines": {"2": "Ça marche."}, "band": {"top": 0.8, "height": 0.15}})
    assert d["meta"]["stale"] == "voice" and d["meta"]["band"] == {"top": 0.8, "height": 0.15}
    dub.run(did, d["meta"]["stale"])
    assert len(fakes["tts"]) - n == 3 and sum(1 for t, _ in fakes["tts"][n:] if t == "Ça marche.") == 1
    assert dub.get(did)["status"] == "done" and not dub.get(did)["meta"].get("stale")

    # parts: Claude's pick snapped to line edges, then one tall part with a title and one wide part
    sug = dub.suggest_parts(did, 2)
    ends = [t["end"] for t in timing]
    assert sug == [{"start": 0.3, "end": pytest.approx(ends[1] + 0.4, abs=0.01), "title": "Le repas"}]
    d = dub.set_parts(did, [{**sug[0], "format": "tall"}, {"start": 6.5, "end": 12.0, "format": "wide"}])
    ids = [p["id"] for p in d["meta"]["parts"]]
    dub.render_parts(did, ids)
    parts = dub.get(did)["meta"]["parts"]
    assert [p["status"] for p in parts] == ["done", "done"], [p.get("error") for p in parts]
    tall = config.DATA / parts[0]["file"]
    info = dub.probe(tall)
    assert (info["width"], info["height"]) == dub.TALL
    assert info["duration"] == pytest.approx(sug[0]["end"] - 0.3, abs=0.4)
    assert dub.probe(config.DATA / parts[1]["file"])["width"] == 640
    assert "mon ami" in (config.DATA / parts[0]["srt"]).read_text(encoding="utf-8")

    view = dub.view(dub.get(did), lines=True)
    assert [ln["placed"]["at"] for ln in view["script"]] == [0.5, 4.0, 8.0]
    dub.delete(did)
    assert dub.get(did) is None and not dub.folder(did).exists()


@needs_ffmpeg
def test_caption_track_lists_each_caption_with_its_time(tmp_path):
    s = subtitles.strip(640, 360)
    cues = subtitles.cues(["Bonjour à tous.", "Au revoir !"], [(1.0, 2.0), (3.0, 4.0)], 6.0, 640, s.size)
    track = subtitles.write_track(cues, tmp_path, s, 0.0, 6.0)
    rows = track.read_text().splitlines()
    durations = [float(r.split()[1]) for r in rows if r.startswith("duration")]
    assert sum(durations) == pytest.approx(6.0, abs=0.01)
    assert len(list(tmp_path.glob("cap_0*.png"))) == 2
    assert "Au revoir\u00a0!" in subtitles.srt(cues)


def test_a_film_that_gives_no_still_has_no_cover(tmp_path):
    did = dub.create("https://www.bilibili.com/video/BV1xx411c7mD")
    broken = tmp_path / "film.mp4"
    broken.write_bytes(b"not a film")
    assert dub._cover(did, broken, 12.0) is None


def test_a_failed_step_is_kept_and_the_dub_continues_from_it(monkeypatch):
    did = dub.create("https://example.com/v/1")

    def boom(_did):
        raise RuntimeError("network down")

    monkeypatch.setitem(dub.RUNNERS, "download", boom)
    dub.run(did, "download")
    d = dub.get(did)
    assert d["status"] == "failed" and d["step"] == "download" and "network down" in d["error"]
    assert "network down" in d["meta"]["log"][-1]["text"]
    dub.recover()  # a failed dub is not touched at start
    assert dub.get(did)["status"] == "failed"
