"""The optimizer's routes and signed media links."""
import json
import queue
import time
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from motio import api, config, optimize

TOKEN = "test-token"
H = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(optimize, "_ensure_worker", lambda: None)  # routes only queue
    monkeypatch.setattr(optimize, "_jobs", queue.Queue())  # an old worker from another test must not consume it
    with TestClient(api.create_app(TOKEN)) as c:
        yield c


def _probe_ok(path, **_kw):
    return {"width": 720, "height": 1280, "fps": 30.0, "duration": 12.0, "has_audio": True, "size": 1000}


def test_a_link_job_is_created_as_a_draft_and_can_be_queued_and_stopped(client):
    assert client.post("/api/optimize", json={"link": "no link"}, headers=H).status_code == 400
    assert client.post("/api/optimize", json={"link": "https://x.com/v/1"}).status_code == 401
    r = client.post("/api/optimize", json={"links": ["https://x.com/v/1", "https://x.com/v/2"]}, headers=H)
    assert r.status_code == 201, r.text
    jobs = r.json()["jobs"]
    assert len(jobs) == 2 and all(j["status"] == "draft" and j["step"] == "source" for j in jobs)
    jid = jobs[0]["id"]
    assert client.get(f"/api/optimize/{jid}", headers=H).json()["link"] == "https://x.com/v/1"
    assert jid in [j["id"] for j in client.get("/api/optimize", headers=H).json()]

    r = client.post(f"/api/optimize/{jid}/run", headers=H,
                    json={"options": {"mirrorFlip": True, "stripMetadata": True}})
    assert r.status_code == 202, r.text
    assert r.json()["status"] == "queued" and r.json()["options"]["mirrorFlip"] is True
    assert client.post(f"/api/optimize/{jid}/run", headers=H).status_code == 409
    r = client.post(f"/api/optimize/{jid}/stop", headers=H)
    assert r.status_code == 200 and r.json()["status"] == "stopped"
    assert client.delete(f"/api/optimize/{jid}", headers=H).json() == {"deleted": jid}
    assert client.get(f"/api/optimize/{jid}", headers=H).status_code == 404


def test_upload_creates_a_source_and_reuses_it_without_duplicating_the_bytes(client, monkeypatch):
    monkeypatch.setattr(optimize, "probe", _probe_ok)
    r = client.post("/api/optimize/upload", headers=H,
                    files={"files": ("clip.mp4", b"fake video bytes", "video/mp4")},
                    data={"options": json.dumps({"colorBoost": True}), "run": "false"})
    assert r.status_code == 201, r.text
    job = r.json()["jobs"][0]
    jid = job["id"]
    assert job["status"] == "draft" and job["source"]["width"] == 720
    source = optimize.folder(jid) / "source.mp4"
    assert source.read_bytes() == b"fake video bytes"

    r = client.post("/api/optimize", headers=H, json={"source_job_id": jid, "run": False})
    assert r.status_code == 201, r.text
    clone = r.json()["jobs"][0]
    assert clone["id"] != jid and clone["source"]["width"] == 720
    assert (optimize.folder(clone["id"]) / "source.mp4").read_bytes() == b"fake video bytes"

    r = client.post("/api/optimize", headers=H, json={"source_job_id": jid, "run": False})
    assert r.status_code == 201


def test_upload_rejects_non_video_and_bad_options(client, monkeypatch):
    monkeypatch.setattr(optimize, "probe", _probe_ok)
    r = client.post("/api/optimize/upload", headers=H,
                    files={"files": ("notes.txt", b"hello", "text/plain")})
    assert r.status_code == 400
    r = client.post("/api/optimize/upload", headers=H,
                    files={"files": ("clip.mp4", b"fake", "video/mp4")},
                    data={"options": "not-json"})
    assert r.status_code == 400


def test_preview_route_returns_a_signed_url_and_requires_one_job(client, monkeypatch):
    monkeypatch.setattr(optimize, "probe", _probe_ok)
    r = client.post("/api/optimize/upload", headers=H,
                    files={"files": ("clip.mp4", b"fake", "video/mp4")})
    jid = r.json()["jobs"][0]["id"]
    preview_file = optimize.folder(jid) / "preview.mp4"
    preview_file.write_bytes(b"preview bytes")
    monkeypatch.setattr(optimize, "_preview", lambda _jid, _options=None: {
        "path": f"optimize/{jid}/preview.mp4", "at": time.time(), "duration": 4.0,
    })
    r = client.post(f"/api/optimize/{jid}/preview", headers=H, json={"options": {"mirrorFlip": True}})
    assert r.status_code == 200, r.text
    url = r.json()["preview"]["url"]
    assert url.startswith(f"/media/optimize/{jid}/preview.mp4?") and TOKEN not in url
    assert client.get(url).content == b"preview bytes"
    assert client.get(f"/media/optimize/{jid}/preview.mp4").status_code == 404
    q = parse_qs(urlparse(url).query)
    assert client.get(f"/media/optimize/{jid}/preview.mp4?exp={q['exp'][0]}&sig={q['sig'][0]}").status_code == 200


def test_media_and_logo_upload_are_scoped_to_the_optimizer_folder(client):
    data = b"\x89PNG\r\n\x1a\nfake logo"
    r = client.post("/api/optimize/logo", headers=H, files={"logo": ("brand.png", data, "image/png")})
    assert r.status_code == 200, r.text
    item = r.json()
    assert item["name"] == "brand" and item["url"].startswith("/media/optimize/logos/")
    assert client.get(item["url"]).content == data

    # the signed media route still refuses data outside optimize/dubs
    (config.DATA / "motio.sqlite3").touch()
    assert client.get("/media/motio.sqlite3?exp=9999999999&sig=0").status_code == 404
    assert client.get("/media/optimize/logos/../../motio.sqlite3?exp=9999999999&sig=0").status_code == 404


def test_patch_options_and_bulk_run(client, monkeypatch):
    monkeypatch.setattr(optimize, "probe", _probe_ok)
    ids = []
    for i in range(2):
        r = client.post("/api/optimize/upload", headers=H,
                        files={"files": (f"clip{i}.mp4", b"fake", "video/mp4")})
        ids.append(r.json()["jobs"][0]["id"])
    jid = ids[0]
    r = client.patch(f"/api/optimize/{jid}", headers=H, json={"options": {"colorBoost": True}, "customName": "out"})
    assert r.status_code == 200, r.text
    assert r.json()["options"]["colorBoost"] is True and r.json()["options"]["customName"] == "out"
    r = client.post("/api/optimize/bulk", headers=H, json={"job_ids": ids, "options": {"stripMetadata": True}})
    assert r.status_code == 202, r.text
    assert [j["status"] for j in r.json()["jobs"]] == ["queued", "queued"]
    assert all(j["options"]["stripMetadata"] for j in r.json()["jobs"])
