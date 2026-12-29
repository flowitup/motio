"""The dub's routes and /media: signed links to files under data/dubs only, never the engine token in an address."""
import time
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from motio import api, config, dub

TOKEN = "test-token"
H = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(dub, "_ensure_worker", lambda: None)  # nothing runs: the routes only queue
    with TestClient(api.create_app(TOKEN)) as c:
        yield c


def _finished(did: int) -> None:
    f = dub.folder(did) / "film.mp4"
    f.write_bytes(b"\x00\x00\x00\x18ftypmp42 fake film")
    (dub.folder(did) / "film.fr.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nSalut\n", encoding="utf-8",
                                                newline="")  # the same bytes on Windows
    dub.update(did, status="done", meta={"film": f"dubs/{did}/film.mp4", "srt": f"dubs/{did}/film.fr.srt",
                                         "length": 120.0})


def test_a_dub_is_made_from_a_link_and_its_film_comes_through_a_signed_link(client):
    assert client.post("/api/dubs", json={"link": "no link"}, headers=H).status_code == 400
    assert client.post("/api/dubs", json={"link": "https://x.com/v/1"}).status_code == 401
    r = client.post("/api/dubs", json={"link": "https://www.bilibili.com/video/BV1"}, headers=H)
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["status"] == "queued" and d["step"] == "download" and d["review"] is True
    did = d["id"]
    assert client.post(f"/api/dubs/{did}/run", headers=H).status_code == 409  # already queued
    assert did in [x["id"] for x in client.get("/api/dubs", headers=H).json()]

    _finished(did)
    d = client.get(f"/api/dubs/{did}", headers=H).json()
    url = d["urls"]["film"]
    assert url.startswith(f"/media/dubs/{did}/film.mp4?") and TOKEN not in url
    r = client.get(url)
    assert r.status_code == 200 and r.content.startswith(b"\x00\x00\x00\x18ftyp")
    assert client.get(d["urls"]["srt"]).text.endswith("Salut\n")
    assert client.get(f"/api/dubs/{did}", headers=H).json()["urls"]["film"] == url  # same link on the next poll

    q = parse_qs(urlparse(url).query)
    assert client.get(f"/media/dubs/{did}/film.mp4").status_code == 404  # no signature
    assert client.get(f"/media/dubs/{did}/film.mp4?token={TOKEN}").status_code == 404  # the token is not a key
    assert client.get(f"/media/dubs/{did}/film.fr.srt?exp={q['exp'][0]}&sig={q['sig'][0]}").status_code == 404
    old = int(time.time()) - 10
    assert client.get(f"/media/dubs/{did}/film.mp4?exp={old}&sig={q['sig'][0]}").status_code == 404


def test_media_serves_nothing_outside_the_dubs(client):
    (config.DATA / "motio.sqlite3").touch()
    for path in ("motio.sqlite3", "connector/x.mp4", "../etc/passwd", "dubs/../motio.sqlite3"):
        assert client.get(f"/media/{path}?exp=9999999999&sig=0").status_code == 404, path


def test_edit_parts_and_split(client, monkeypatch):
    did = dub.create("https://www.bilibili.com/video/BV2")
    _finished(did)
    monkeypatch.setattr(dub, "line_ends", lambda _did: [(float(t), t + 4.0) for t in range(0, 120, 6)])
    r = client.post(f"/api/dubs/{did}/parts/split", json={"every": 40, "format": "tall"}, headers=H)
    assert r.status_code == 200, r.text
    parts = r.json()["parts"]
    assert parts[0]["start"] == 0 and parts[-1]["end"] == 120.0 and {p["format"] for p in parts} == {"tall"}
    assert client.post(f"/api/dubs/{did}/parts/split", json={"every": 3}, headers=H).status_code == 400

    r = client.put(f"/api/dubs/{did}/parts", json={"parts": parts}, headers=H)
    assert r.status_code == 200 and len(r.json()["parts"]) == len(parts)
    assert all(p.get("status") is None and p["url"] is None for p in r.json()["parts"])
    bad = client.put(f"/api/dubs/{did}/parts", json={"parts": [{"start": 0, "end": 1}]}, headers=H)
    assert bad.status_code == 400

    r = client.patch(f"/api/dubs/{did}", json={"caption_size": "large", "burn": False}, headers=H)
    assert r.status_code == 200 and r.json()["caption_size"] == "large" and r.json()["stale"] == "render"
    assert client.patch(f"/api/dubs/{did}", json={"band": {"top": 0.95, "height": 0.2}}, headers=H).status_code == 400

    assert client.delete(f"/api/dubs/{did}", headers=H).json() == {"deleted": did}
    assert client.get(f"/api/dubs/{did}", headers=H).status_code == 404
    assert not dub.folder(did).exists()


def test_the_owners_logo_is_sent_once_and_every_dub_links_it(client, tmp_path):
    from PIL import Image

    src = tmp_path / "logo.png"
    Image.new("RGBA", (64, 32), (0, 0, 0, 0)).save(src)
    r = client.post("/api/dubs/logo", files={"logo": ("logo.png", src.read_bytes(), "image/png")}, headers=H)
    assert r.status_code == 200, r.text
    url = r.json()["url"]
    assert url.startswith("/media/dubs/logo.png?") and client.get(url).status_code == 200
    assert client.post("/api/dubs/logo", files={"logo": ("x.png", b"nope", "image/png")}, headers=H).status_code == 400
    did = client.post("/api/dubs", json={"link": "https://www.bilibili.com/video/BV1", "style": ["viral"]},
                      headers=H).json()["id"]
    d = client.get(f"/api/dubs/{did}", headers=H).json()
    assert d["urls"]["logo"] and d["style"] == ["viral"]
    assert client.delete("/api/dubs/logo", headers=H).json() == {"url": None}
    assert client.get(f"/api/dubs/{did}", headers=H).json()["urls"]["logo"] is None
