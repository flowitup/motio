"""The algorithm optimizer: presets, guards, filter graph and a real FFmpeg smoke test."""
import subprocess
import time

import pytest

from motio import config, optimize


def test_presets_match_the_original_tool():
    payload = optimize.presets_payload()
    assert [p["id"] for p in payload["platforms"]] == [
        "tiktok", "youtube", "reels", "facebook", "instagram", "shorts",
    ]
    assert len(payload["presets"]) == 20
    assert payload["default_preset"] == "tiktok-medium"
    tiktok = payload["presets"]["tiktok-medium"]
    assert tiktok["platform"] == "tiktok"
    assert tiktok["stripMetadata"] and tiktok["gopRandomize"] and tiktok["reEncodeCodec"]
    assert tiktok["tiktokDCTScramble"] and tiktok["outputQuality"] == "high"
    assert not tiktok["mirrorFlip"] and not tiktok["colorBoost"]  # platform presets are invisible
    fb = payload["presets"]["fb-hard"]
    assert fb["platform"] == "facebook" and fb["fbCrossPlatformSig"]
    assert payload["presets"]["quick"]["platform"] == ""
    assert payload["presets"]["quick"]["stripMetadata"] and payload["presets"]["quick"]["gopRandomize"]


def test_options_are_clamped_and_validated():
    o = optimize.normalize_options({
        "speedFactor": 10, "shakeIntensity": -3, "aspectRatio": "nope", "frameStyle": "glow",
        "skipInitialSeconds": 999, "customName": "a/b:c", "text_wm": [{"text": "  hello  ", "size": 999}],
    })
    assert o["speedFactor"] == 1.2 and o["shakeIntensity"] == 0
    assert o["aspectRatio"] == "keep" and o["frameStyle"] == "glow"
    assert o["skipInitialSeconds"] == 300
    assert o["customName"] == "a_b_c"
    assert o["text_wm"][0]["text"] == "hello" and o["text_wm"][0]["size"] == 200


def test_tiktok_guard_keeps_only_its_own_geometry():
    plan = optimize.build_filters({
        "platform": "tiktok", "igCNNEmbedShift": True, "ytFrameBlend": True, "fbEdgeReshape": True,
        "tweakResolution": True, "changeFPS": True, "mirrorFlip": True, "stripMetadata": True,
        "gopRandomize": True, "reEncodeCodec": True, "tiktokDCTScramble": True,
    }, 30.0, {"width": 1080, "height": 1920, "fps": 30}, 7)
    assert "mirrorFlip" in plan["used"] and "tiktokDCTScramble" in plan["used"]
    assert "igCNNEmbedShift" not in plan["used"] and "ytFrameBlend" not in plan["used"]
    assert "fbEdgeReshape" not in plan["used"]
    assert plan["tweak_w"] == 0 and plan["fps_target"] is None
    assert plan["strip_metadata"] and plan["gop_randomize"] and plan["re_encode"]


def test_the_filter_budget_and_audio_limiter():
    plan = optimize.build_filters({
        "platform": "", "filmNoise": True, "tiktokGrainTexture": True, "geqPerFrameNoise": True,
        "tiktokMicroSpeedramp": True, "antiFlagMode": "aggressive", "glitchSlices": True,
        "ytFrameBlend": True, "igTemporalShuffle": True, "audioChorus": True, "audioNormalize": True,
        "spectrogramDistort": True, "silentPadding": True,
    }, 30.0, {"width": 720, "height": 1280, "fps": 30}, 11)
    assert plan["video"].count("tblend=") + plan["video"].count("tmix=") <= 1
    assert plan["video"].count("noise=") <= 3  # filmNoise + two anti-detection noise layers
    assert "alimiter=limit=0.95" in plan["audio"]
    assert "dynaudnorm=" in plan["audio"]
    assert "adelay=" in plan["audio"]
    assert "filter_complex" not in plan["video"]


def test_aspect_ratio_avoids_upscaling_and_stays_even():
    plan = optimize.build_filters({"aspectRatio": "9x16"}, 30.0,
                                  {"width": 720, "height": 1280, "fps": 30}, 1)
    assert plan["output_w"] == 720 and plan["output_h"] == 1280
    assert plan["did_avoid_upscale"]
    assert "scale=720:1280" not in plan["video"]

    plan = optimize.build_filters({"aspectRatio": "1x1", "allowUpscale": True}, 30.0,
                                  {"width": 720, "height": 1280, "fps": 30}, 1)
    assert plan["output_w"] == 1080 and plan["output_h"] == 1080
    assert "crop=1080:1080" in plan["video"]


def test_mirror_short_clip_flips_whole_video():
    short = optimize.build_filters({"mirrorFlip": True}, 8.0,
                                   {"width": 720, "height": 1280, "fps": 30}, 2)
    assert short["video"] == "hflip"
    long = optimize.build_filters({"mirrorFlip": True}, 30.0,
                                  {"width": 720, "height": 1280, "fps": 30}, 2)
    assert "hflip=enable='between(t\\," in long["video"]


def test_seed_makes_the_graph_reproducible():
    opts = {"hueShift": True, "tiktokDCTScramble": True, "randomCrop": True, "stripMetadata": True}
    a = optimize.build_filters(opts, 30.0, {"width": 720, "height": 1280, "fps": 30}, 99)
    b = optimize.build_filters(opts, 30.0, {"width": 720, "height": 1280, "fps": 30}, 99)
    c = optimize.build_filters(opts, 30.0, {"width": 720, "height": 1280, "fps": 30}, 100)
    assert a["video"] == b["video"]
    assert a["video"] != c["video"]


def test_logo_and_text_layers_build_a_complex_graph(tmp_path):
    item = optimize.save_logo(b"fake png", "brand.png")
    plan = optimize.build_filters({
        "logo": {"logo_id": item["id"], "x_frac": 0.1, "y_frac": 0.2, "w_frac": 0.2, "opacity": 0.5},
        "text_wm": [{"text": "Bonjour: 100%", "x_frac": 0.5, "y_frac": 0.8, "size": 40}],
    }, 30.0, {"width": 720, "height": 1280, "fps": 30}, 3, tmp_path)
    assert plan["logo_path"] and plan["text_wm"]
    graph, label = optimize._video_graph(plan, optimize.normalize_options({
        "logo": {"logo_id": item["id"], "x_frac": 0.1, "y_frac": 0.2, "w_frac": 0.2, "opacity": 0.5},
        "text_wm": [{"text": "Bonjour: 100%", "x_frac": 0.5, "y_frac": 0.8, "size": 40}],
    }), {"width": 720, "height": 1280}, tmp_path, 720, 1280)
    assert graph is not None and label == "vout"
    assert "overlay=" in graph and "drawtext=" in graph
    assert "textfile=" in graph


def test_the_ffmpeg_arguments_include_metadata_and_preview_window(tmp_path):
    o = {"stripMetadata": True, "gopRandomize": True, "reEncodeCodec": True}
    opt = optimize.normalize_options(o)
    plan = optimize.build_filters(opt, 12.0, {"width": 720, "height": 1280, "fps": 30}, 4, tmp_path)
    plan["source_path"] = str(tmp_path / "source.mp4")
    out = tmp_path / "output.mp4"
    args = optimize._ffmpeg_args(plan, opt, {"width": 720, "height": 1280, "fps": 30, "has_audio": True},
                                 4, out, tmp_path, preview=False, has_audio=True, duration=12.0)
    assert "-map_metadata" in args and "-1" in args
    assert "-movflags" in args and "+faststart" in args
    assert "-g" in args and "-sc_threshold" in args
    preview = optimize._ffmpeg_args(plan, opt, {"width": 720, "height": 1280, "fps": 30, "has_audio": True},
                                    4, tmp_path / "preview.mp4", tmp_path, preview=True, has_audio=True, duration=12.0)
    assert "-ss" in preview and "-t" in preview and "4.000" in preview
    assert "-map_metadata" not in preview


def test_real_ffmpeg_preview_and_render(tmp_path):
    ffmpeg = config.find("ffmpeg")
    if not ffmpeg:
        pytest.skip("ffmpeg is not installed")
    source = tmp_path / "source.mp4"
    subprocess.run([ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                    "-i", "testsrc2=size=160x284:rate=24", "-f", "lavfi",
                    "-i", "sine=frequency=440:sample_rate=44100", "-t", "2",
                    "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", str(source)], check=True, capture_output=True)
    with source.open("rb") as f:
        jid = optimize.create_upload(f, "source.mp4", {
            "mirrorFlip": True, "colorBoost": True, "stripMetadata": True, "gopRandomize": True,
            "reEncodeCodec": True, "audioChorus": True,
        })
    previous = optimize._preview(jid)
    assert (config.DATA / previous["path"]).is_file()
    optimize.start(jid)
    deadline = time.time() + 90
    job = optimize.get(jid)
    while time.time() < deadline and job and job["status"] in ("draft", "queued", "running"):
        time.sleep(0.25)
        job = optimize.get(jid)
    assert job and job["status"] == "done", job and job.get("error")
    out = config.DATA / job["meta"]["output"]["path"]
    assert out.is_file() and out.stat().st_size > 1000
    info = optimize.probe(out)
    assert info["width"] and info["height"] and info["duration"] > 0 and info["has_audio"]
    assert job["meta"]["filters"]
