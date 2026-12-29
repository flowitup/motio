"""Downloads into the owner's Google Drive (motio/drive.py, the connector's download, the app's API), against a fake
Drive that speaks the REST calls Motio makes."""
import hashlib
import json
import re
import time
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from motio import connector, drive, settings
from tests.test_connector import TOKEN, client, fake_download, on  # noqa: F401  (fixtures)

HEAD = {"authorization": f"Bearer {TOKEN}"}
SIZE = 600 * 1024  # three chunks of 256 KiB


class FakeDrive:
    """Just enough of Google: OAuth device flow, folders, resumable upload, media download, trash, about."""

    def __init__(self):
        self.files: dict[str, dict] = {}
        self.sessions: dict[str, dict] = {}
        self.polls = 0  # device-flow polls so far
        self.pending_polls = 1  # answers "authorization_pending" this many times
        self.bad_md5 = False  # an upload that Drive stores wrongly
        self.calls: list[str] = []
        self.next = 0

    def new_id(self, kind: str) -> str:
        self.next += 1
        return f"{kind}{self.next}"

    def names(self) -> list[str]:
        """Path of every live non-folder file, e.g. Motio/projects/3/final.mp4."""
        def path(f):
            parent = self.files.get(f["parent"])
            return f"{path(parent)}/{f['name']}" if parent else f["name"]
        return sorted(path(f) for f in self.files.values() if not f["folder"] and not f["trashed"])

    def find(self, path: str) -> dict:
        return next(f for f in self.files.values() if not f["folder"] and not f["trashed"]
                    and self.names_of(f) == path)

    def names_of(self, f) -> str:
        parent = self.files.get(f["parent"])
        return f"{self.names_of(parent)}/{f['name']}" if parent else f["name"]

    def handler(self, req: httpx.Request) -> httpx.Response:
        url = urlparse(str(req.url))
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        self.calls.append(f"{req.method} {url.path}")
        host, path = url.netloc, url.path
        if host == "oauth2.googleapis.com" and path == "/device/code":
            return httpx.Response(200, json={"device_code": "dev", "user_code": "ABCD-EFGH", "expires_in": 1800,
                                             "interval": 5, "verification_url": "https://www.google.com/device"})
        if host == "oauth2.googleapis.com" and path == "/token":
            form = parse_qs(req.content.decode())
            if form["grant_type"][0] == "refresh_token":
                if form["refresh_token"][0] != "refresh-1":
                    return httpx.Response(400, json={"error": "invalid_grant", "error_description": "Bad Request"})
                return httpx.Response(200, json={"access_token": "at-1", "expires_in": 3600})
            self.polls += 1
            if self.polls <= self.pending_polls:
                return httpx.Response(428, json={"error": "authorization_pending"})
            return httpx.Response(200, json={"access_token": "at-1", "refresh_token": "refresh-1", "expires_in": 3600})
        if host == "upload.fake":
            return self.upload_chunk(req, path)
        assert req.headers["authorization"] == "Bearer at-1"
        if path == "/drive/v3/about":
            return httpx.Response(200, json={"user": {"emailAddress": "owner@example.com"},
                                             "storageQuota": {"usage": "1000", "limit": "30000000000000"}})
        if path == "/upload/drive/v3/files":
            meta = json.loads(req.content)
            sid = self.new_id("session")
            self.sessions[sid] = {"meta": meta, "data": b""}
            return httpx.Response(200, headers={"Location": f"https://upload.fake/{sid}"})
        if path == "/drive/v3/files" and req.method == "GET":
            m = re.match(r"name = '(.*)' and '(.*)' in parents", q["q"])
            hits = [{"id": i} for i, f in self.files.items() if f["folder"] and f["name"] == m[1]
                    and f["parent"] == m[2] and not f["trashed"]]
            return httpx.Response(200, json={"files": hits})
        if path == "/drive/v3/files" and req.method == "POST":
            body = json.loads(req.content)
            fid = self.new_id("folder")
            self.files[fid] = {"name": body["name"], "parent": body["parents"][0], "folder": True, "trashed": False}
            return httpx.Response(200, json={"id": fid})
        m = re.fullmatch(r"/drive/v3/files/(.+)", path)
        f = self.files.get(m[1]) if m else None
        if not f:
            return httpx.Response(404, json={"error": {"code": 404, "message": "File not found"}})
        if req.method == "PATCH":
            f["trashed"] = json.loads(req.content)["trashed"]
            return httpx.Response(200, json={"id": m[1]})
        data = f["data"]
        rng = req.headers.get("range")
        if rng:
            a, b = re.fullmatch(r"bytes=(\d+)-(\d*)", rng).groups()
            a, b = int(a), int(b) if b else len(data) - 1
            return httpx.Response(206, content=data[a:b + 1],
                                  headers={"Content-Range": f"bytes {a}-{b}/{len(data)}"})
        return httpx.Response(200, content=data)

    def upload_chunk(self, req: httpx.Request, path: str) -> httpx.Response:
        s = self.sessions[path.lstrip("/")]
        total = int(req.headers["content-range"].rsplit("/", 1)[1])
        start = int(re.match(r"bytes (\d+)-", req.headers["content-range"])[1]) if req.content else len(s["data"])
        if req.content:
            assert start == len(s["data"]), "chunk out of order"
            if len(s["data"]) + len(req.content) < total:
                assert len(req.content) % (256 * 1024) == 0, "chunk must be a multiple of 256 KiB"
            s["data"] += req.content
        if len(s["data"]) < total:
            return httpx.Response(308, headers={"Range": f"bytes=0-{len(s['data']) - 1}"} if s["data"] else {})
        fid = self.new_id("file")
        md5 = "0" * 32 if self.bad_md5 else hashlib.md5(s["data"]).hexdigest()  # noqa: S324
        self.files[fid] = {"name": s["meta"]["name"], "parent": s["meta"]["parents"][0], "folder": False,
                           "trashed": False, "data": s["data"]}
        return httpx.Response(200, json={"id": fid, "size": str(total), "md5Checksum": md5})


@pytest.fixture
def fake(monkeypatch):
    f = FakeDrive()
    monkeypatch.setattr(drive, "_transport", httpx.MockTransport(f.handler))
    monkeypatch.setattr(drive, "_sleep", lambda s: None)
    monkeypatch.setattr(drive, "CHUNK", 256 * 1024)
    drive.reset()
    drive._pending.clear()
    yield f
    drive.reset()


@pytest.fixture
def signed_in(fake, monkeypatch):
    monkeypatch.setenv("DRIVE_CLIENT_ID", "cid.apps.googleusercontent.com")
    monkeypatch.setenv("DRIVE_CLIENT_SECRET", "csecret")
    monkeypatch.setenv("DRIVE_REFRESH_TOKEN", "refresh-1")
    return fake


def test_safe_name_keeps_letters_and_drops_path_signs():
    assert drive.safe_name("为什么凌晨3点没有高铁") == "为什么凌晨3点没有高铁"
    assert drive.safe_name('a/b\\c:d*e?"f<g>h|i') == "a b c d e f g h i"
    assert drive.safe_name("../../etc/passwd") == "etc passwd"
    assert drive.safe_name("  ...  ") == "video" and drive.safe_name("") == "video"
    assert drive.safe_name("Ça marche — très bien #1", 12) == "Ça marche tr"
    assert drive.safe_name("x\n\ty\x00z") == "x y z"
    assert drive._q("l'été \\") == "l\\'été \\\\"


def test_sign_in_with_the_device_flow_saves_only_the_refresh_token(fake, monkeypatch):
    with pytest.raises(drive.DriveError, match="client ID and secret"):
        drive.sign_in_start()
    monkeypatch.setenv("DRIVE_CLIENT_ID", "cid.apps.googleusercontent.com")
    monkeypatch.setenv("DRIVE_CLIENT_SECRET", "csecret")
    assert drive.status() == {"client": True, "signed_in": False, "pending": False, "folder": "Motio"}
    start = drive.sign_in_start()
    assert start["code"] == "ABCD-EFGH" and start["url"] == "https://www.google.com/device"
    assert drive.status()["pending"] is True
    assert drive.sign_in_poll() == "pending"
    assert drive.sign_in_poll() == "ok"
    assert settings.load()["DRIVE_REFRESH_TOKEN"] == "refresh-1"
    assert settings.public()["DRIVE_REFRESH_TOKEN"]["value"] == "••••sh-1"  # masked for the app
    st = drive.status()
    assert st["signed_in"] and st["email"] == "owner@example.com" and not st["pending"]
    drive.sign_out()
    assert "DRIVE_REFRESH_TOKEN" not in settings.load() and not drive.enabled()


def test_a_revoked_sign_in_says_so(signed_in, monkeypatch):
    monkeypatch.setenv("DRIVE_REFRESH_TOKEN", "revoked")
    assert "sign in again" in drive.status()["error"]


def _download_dir(tmp_path, size=SIZE):
    src = tmp_path / "dl"
    (src / "video").mkdir(parents=True)
    (src / "subtitles").mkdir()
    (src / "video" / "v.mp4").write_bytes(bytes(range(256)) * (size // 256))
    (src / "subtitles" / "subtitles.zh.srt").write_text("1\n", encoding="utf-8")
    st = {"status": "ready", "at": time.time(), "video": "video/v.mp4", "subtitles": ["subtitles/subtitles.zh.srt"]}
    return src, st


CLIP = {"id": "douyin:7", "site": "douyin", "url": "https://www.douyin.com/video/7", "title": "../a:b'c", "views": 5,
        "pick_note": "hook", "target_lang": "fr"}


def test_copy_in_uploads_video_subtitles_and_info_in_one_folder(signed_in, tmp_path):
    src, st = _download_dir(tmp_path)
    out = drive.copy_in(CLIP, "abc123", src, st)
    assert out["status"] == "copied" and out["folder"].endswith(" douyin a b c - abc123")
    assert out["link"].startswith("https://drive.google.com/drive/folders/folder")
    base = f"Motio/{out['folder']}"
    assert signed_in.names() == [f"{base}/info.json", f"{base}/subtitles.zh.srt", f"{base}/v.mp4"]
    assert signed_in.find(f"{base}/v.mp4")["data"] == (src / "video" / "v.mp4").read_bytes()
    info = json.loads(signed_in.find(f"{base}/info.json")["data"])
    assert info["url"] == CLIP["url"] and info["note"] == "hook" and info["video"] == "v.mp4"
    # a second video reuses the Motio folder
    drive.copy_in({**CLIP, "id": "douyin:8"}, "def456", src, st)
    assert sum(1 for f in signed_in.files.values() if f["folder"] and f["name"] == "Motio") == 1


def test_a_copy_that_comes_back_different_is_binned_and_the_next_try_sends_only_the_rest(signed_in, tmp_path):
    src, st = _download_dir(tmp_path)
    real = drive.upload

    def flaky(path, folder_id):
        if path.name == "subtitles.zh.srt" and not getattr(flaky, "done", False):
            flaky.done = True
            signed_in.bad_md5 = True
            try:
                return real(path, folder_id)
            finally:
                signed_in.bad_md5 = False
        return real(path, folder_id)

    drive.upload = flaky
    try:
        with pytest.raises(drive.DriveError, match="does not match") as e:
            drive.copy_in(CLIP, "abc123", src, st)
        partial = e.value.partial
        assert list(partial["files"]) == ["v.mp4"]
        sent = len([c for c in signed_in.calls if c == "POST /upload/drive/v3/files"])
        out = drive.copy_in(CLIP, "abc123", src, {**st, "drive": {**partial, "status": "failed"}})
    finally:
        drive.upload = real
    assert out["folder"] == partial["folder"]
    assert len([c for c in signed_in.calls if c == "POST /upload/drive/v3/files"]) == sent + 2  # srt + info only
    assert len(signed_in.names()) == 3


def _wait(c, cid):
    v = None
    for _ in range(100):
        v = {x["id"]: x for x in c.get("/api/picked", headers=HEAD).json()["videos"]}.get(cid)
        if v and v["download"] in ("ready", "failed") and v["drive"]:
            return v
        time.sleep(0.05)
    raise AssertionError(v)


def test_app_pick_downloads_into_drive(client, fake_download, signed_in, monkeypatch):  # noqa: F811
    monkeypatch.delenv("DRIVE_REFRESH_TOKEN")
    assert client.post("/api/clips/bilibili:BV1aa/download", headers=HEAD).status_code == 400  # not signed in
    client.post("/api/clips/bilibili:BV1aa/pick", headers=HEAD)  # no download without Drive
    assert fake_download == []
    client.delete("/api/clips/bilibili:BV1aa/pick", headers=HEAD)
    assert client.post("/api/drive/sign-in", headers=HEAD).json()["code"] == "ABCD-EFGH"
    assert client.post("/api/drive/sign-in/check", headers=HEAD).json() == {"state": "pending"}
    assert client.post("/api/drive/sign-in/check", headers=HEAD).json() == {"state": "ok"}
    assert client.get("/api/drive", headers=HEAD).json()["email"] == "owner@example.com"
    client.post("/api/clips/bilibili:BV1aa/pick", headers=HEAD)
    v = _wait(client, "bilibili:BV1aa")
    assert v["download"] == "ready" and v["drive"]["status"] == "copied", v
    assert "为什么凌晨3点没有高铁" in v["drive"]["folder"] and v["drive"]["link"].startswith("https://drive.google")
    assert f"Motio/{v['drive']['folder']}/BiliBili_BV1aa.mp4" in signed_in.names()
    assert fake_download == ["https://www.bilibili.com/video/BV1aa"]
    assert client.post("/api/drive/sign-out", headers=HEAD).json()["signed_in"] is False


def test_a_failed_upload_is_shown_and_tried_again(client, fake_download, signed_in, monkeypatch):  # noqa: F811
    real = drive.copy_in

    def broken(*a, **k):
        raise drive.DriveError("Google Drive error 403: The user's Drive storage quota has been exceeded.")

    monkeypatch.setattr(drive, "copy_in", broken)
    client.post("/api/clips/bilibili:BV1aa/pick", headers=HEAD)
    v = _wait(client, "bilibili:BV1aa")
    assert v["download"] == "ready" and v["drive"]["status"] == "failed" and "quota" in v["drive"]["error"]
    monkeypatch.setattr(drive, "copy_in", real)
    assert client.post("/api/clips/bilibili:BV1aa/download", headers=HEAD).status_code == 200
    for _ in range(100):
        if (connector.drive_of("bilibili:BV1aa") or {}).get("status") == "copied":
            break
        time.sleep(0.05)
    assert connector.drive_of("bilibili:BV1aa")["status"] == "copied"
    assert len(fake_download) == 1  # uploaded again, not downloaded again
