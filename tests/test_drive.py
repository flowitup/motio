"""Downloads into the owner's Google Drive folder (motio/drive.py, the connector's download, the app's API)."""
import json
import time
from pathlib import Path

import pytest

from motio import connector, drive, settings
from tests.test_connector import TOKEN, client, fake_download, on  # noqa: F401  (fixtures)

HEAD = {"authorization": f"Bearer {TOKEN}"}


def test_safe_name_keeps_letters_and_drops_path_signs():
    assert drive.safe_name("为什么凌晨3点没有高铁") == "为什么凌晨3点没有高铁"
    assert drive.safe_name('a/b\\c:d*e?"f<g>h|i') == "a b c d e f g h i"
    assert drive.safe_name("../../etc/passwd") == "etc passwd"
    assert drive.safe_name("  ...  ") == "video" and drive.safe_name("") == "video"
    assert drive.safe_name("Ça marche — très bien #1", 12) == "Ça marche tr"
    assert drive.safe_name("x\n\ty\x00z") == "x y z"


def test_check_folder(tmp_path):
    assert drive.check_folder(str(tmp_path / "Motio")) == tmp_path / "Motio"  # the last part is made
    assert (tmp_path / "Motio").is_dir() and not list((tmp_path / "Motio").iterdir())
    with pytest.raises(ValueError, match="full path"):
        drive.check_folder("My Drive/Motio")
    with pytest.raises(ValueError, match="does not exist"):
        drive.check_folder(str(tmp_path / "no" / "such"))


def test_settings_check_and_store_the_folder(tmp_path):
    out = settings.update({"DRIVE_FOLDER": str(tmp_path / "Motio")})
    assert out["DRIVE_FOLDER"]["value"] == str(tmp_path / "Motio") and drive.folder() == tmp_path / "Motio"
    with pytest.raises(ValueError):
        settings.update({"DRIVE_FOLDER": "relative/path"})
    settings.update({"DRIVE_FOLDER": None})
    assert drive.folder() is None


def test_detect_finds_my_drive_in_mirror_mode(tmp_path, monkeypatch):
    monkeypatch.setattr(drive.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(drive.platform, "system", lambda: "Linux")
    assert drive.detect() == []
    (tmp_path / "Mon Drive").mkdir()  # French Windows names it so
    assert drive.detect() == [str(tmp_path / "Mon Drive" / "Motio")]


def test_detect_on_a_mac_reads_cloudstorage(tmp_path, monkeypatch):
    monkeypatch.setattr(drive.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(drive.platform, "system", lambda: "Darwin")
    (tmp_path / "Library" / "CloudStorage" / "GoogleDrive-someone" / "My Drive").mkdir(parents=True)
    (tmp_path / "Library" / "CloudStorage" / "OneDrive-x" / "My Drive").mkdir(parents=True)
    assert drive.detect() == [str(tmp_path / "Library" / "CloudStorage" / "GoogleDrive-someone" / "My Drive" / "Motio")]


def test_copy_in_puts_video_subtitles_and_info_in_one_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("DRIVE_FOLDER", str(tmp_path / "Drive" / "Motio"))
    (tmp_path / "Drive").mkdir()
    src = tmp_path / "dl"
    (src / "video").mkdir(parents=True)
    (src / "subtitles").mkdir()
    (src / "video" / "v.mp4").write_bytes(b"\x01" * 10)
    (src / "subtitles" / "subtitles.zh.srt").write_text("1\n", encoding="utf-8")
    clip = {"id": "douyin:7", "site": "douyin", "url": "https://www.douyin.com/video/7", "title": "../a:b", "views": 5,
            "pick_note": "hook", "target_lang": "fr"}
    st = {"status": "ready", "at": time.time(), "video": "video/v.mp4", "subtitles": ["subtitles/subtitles.zh.srt"]}
    out = drive.copy_in(clip, "abc123", src, st)
    dest = tmp_path / "Drive" / "Motio" / out["folder"]
    assert out["status"] == "copied" and out["folder"].endswith(" douyin a b - abc123")
    assert sorted(p.name for p in dest.iterdir()) == ["info.json", "subtitles.zh.srt", "v.mp4"]
    info = json.loads((dest / "info.json").read_text(encoding="utf-8"))
    assert info["url"] == clip["url"] and info["note"] == "hook" and info["video"] == "v.mp4"
    # a second copy goes to the same folder
    assert drive.copy_in(clip, "abc123", src, {**st, "drive": out})["folder"] == out["folder"]
    assert drive.in_drive(out["folder"]) == f"Motio/{out['folder']}"
    assert len(list((tmp_path / "Drive" / "Motio").iterdir())) == 1


def _wait(c, cid):
    for _ in range(100):
        v = {x["id"]: x for x in c.get("/api/picked", headers=HEAD).json()["videos"]}.get(cid)
        if v and v["download"] in ("ready", "failed") and v["drive"]:
            return v
        time.sleep(0.05)
    raise AssertionError(v)


def test_app_pick_downloads_into_drive(client, fake_download, tmp_path, monkeypatch):  # noqa: F811
    assert client.post("/api/clips/bilibili:BV1aa/download", headers=HEAD).status_code == 400  # no folder yet
    assert client.get("/api/drive", headers=HEAD).json()["folder"] == ""
    target = tmp_path / "Mon Drive" / "Motio"
    (tmp_path / "Mon Drive").mkdir()
    assert client.put("/api/settings", headers=HEAD, json={"DRIVE_FOLDER": str(target)}).status_code == 200
    assert client.get("/api/drive", headers=HEAD).json()["ok"] is True
    client.post("/api/clips/bilibili:BV1aa/pick", headers=HEAD)
    v = _wait(client, "bilibili:BV1aa")
    assert v["download"] == "ready" and v["drive"]["status"] == "copied", v
    dest = target / v["drive"]["folder"]
    assert (dest / "BiliBili_BV1aa.mp4").read_bytes() == b"\x00" * 2048 and (dest / "subtitles.ai-zh.srt").is_file()
    assert "为什么凌晨3点没有高铁" in v["drive"]["folder"]
    assert fake_download == ["https://www.bilibili.com/video/BV1aa"]


def test_a_failed_copy_is_shown_and_tried_again(client, fake_download, tmp_path, monkeypatch):  # noqa: F811
    (tmp_path / "Drive").mkdir()
    monkeypatch.setenv("DRIVE_FOLDER", str(tmp_path / "Drive"))
    real = drive.copy_in

    def broken(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(drive, "copy_in", broken)
    client.post("/api/clips/bilibili:BV1aa/pick", headers=HEAD)
    v = _wait(client, "bilibili:BV1aa")
    assert v["download"] == "ready" and v["drive"] == {"status": "failed", "error": "disk full"}
    monkeypatch.setattr(drive, "copy_in", real)
    assert client.post("/api/clips/bilibili:BV1aa/download", headers=HEAD).status_code == 200
    for _ in range(100):
        if (connector.drive_of("bilibili:BV1aa") or {}).get("status") == "copied":
            break
        time.sleep(0.05)
    assert connector.drive_of("bilibili:BV1aa")["status"] == "copied"
    assert len(fake_download) == 1  # copied again, not downloaded again
    assert any(Path(tmp_path / "Drive").iterdir())
