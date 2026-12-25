import json
import time

import pytest
from fastapi.testclient import TestClient

from motio import api, config, db, newsnow, pipeline, render, settings, watch

TOKEN = "test-token"
H = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def seeded(monkeypatch):
    """Hai tin (80 và 40 điểm) và pipeline giả, chưa tạo app."""
    with db.conn() as c:
        c.execute("DELETE FROM project")
        c.execute("DELETE FROM trend")
    db.upsert_trend({"id": "douyin:1", "source": "douyin", "ext_id": "1", "url": "https://x", "title_zh": "中文",
                     "title_fr": "Titre", "angle": "angle", "reason": "r", "keywords": {"zh": ["中文"]},
                     "score": 80, "rank": 1})
    db.upsert_trend({"id": "weibo:2", "source": "weibo", "ext_id": "2", "url": "https://y", "title_zh": "微博",
                     "title_fr": "Autre", "score": 40, "rank": 2})

    def fake_produce(pid, **kw):
        db.update_project(pid, status="running", step="Render", pct=50,
                          log="rendering" + (f" from {kw['start']}" if kw else ""))
        out = config.PROJECTS / str(pid)
        out.mkdir(parents=True, exist_ok=True)
        (out / "script.json").write_text("{}", encoding="utf-8")
        (out / "final.mp4").write_bytes(b"0123456789" * 10)
        db.update_project(pid, status="done", step="Done", pct=100, log="finished",
                          meta={"video": f"projects/{pid}/final.mp4"})

    monkeypatch.setattr(pipeline, "produce", fake_produce)
    monkeypatch.setattr(pipeline, "rerender", fake_produce)
    monkeypatch.setattr(pipeline, "resume", lambda pid, start=None: fake_produce(pid))


@pytest.fixture
def client(seeded):
    with TestClient(api.create_app(TOKEN)) as c:
        yield c


def _wait_done(client, pid, timeout=5):
    end = time.time() + timeout
    while time.time() < end:
        p = client.get(f"/api/projects/{pid}", headers=H).json()
        if p["status"] in ("done", "failed"):
            return p
        time.sleep(0.02)
    raise AssertionError("project did not finish")


def test_requires_token(client):
    assert client.get("/api/health").status_code == 401
    assert client.get("/api/health", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert client.get(f"/api/health?token={TOKEN}").status_code == 401  # query chỉ cho media / SSE
    r = client.get("/api/health", headers=H)
    assert r.status_code == 200
    body = r.json()
    assert body["version"] and {"llm", "tts", "asr"} <= body["providers"].keys()
    assert 0 < body["disk"]["free"] <= body["disk"]["total"]  # app từ xa hiện ổ của máy chủ còn bao nhiêu


def test_trends_filter(client):
    assert [t["id"] for t in client.get("/api/trends", headers=H).json()] == ["douyin:1", "weibo:2"]
    ts = client.get("/api/trends?source=weibo", headers=H).json()
    assert [t["id"] for t in ts] == ["weibo:2"] and ts[0]["source_name"] == "Weibo"


def test_produce_flow_events_and_media(client):
    r = client.post("/api/trends/douyin:1/produce", headers=H)
    assert r.status_code == 202
    pid = r.json()["project_id"]
    p = _wait_done(client, pid)
    assert p["status"] == "done" and p["trend"]["id"] == "douyin:1" and "finished" in p["log"]
    assert [x["id"] for x in client.get("/api/projects", headers=H).json()] == [pid]

    with client.stream("GET", f"/api/projects/{pid}/events?token={TOKEN}") as s:
        text = "".join(s.iter_text())
    data = json.loads(text.split("data: ", 1)[1].split("\n", 1)[0])
    assert data["status"] == "done" and data["pct"] == 100 and data["log_tail"][-1].endswith("finished")
    assert "event: end" in text

    video = p["meta"]["video"]
    assert client.get(f"/media/{video}").status_code == 401
    m = client.get(f"/media/{video}?token={TOKEN}", headers={"Range": "bytes=0-9"})
    assert m.status_code == 206 and m.content == b"0123456789"


def test_produce_unknown_trend(client):
    assert client.post("/api/trends/nope:1/produce", headers=H).status_code == 404


def test_rerender(client):
    pid = client.post("/api/trends/douyin:1/produce", headers=H).json()["project_id"]
    _wait_done(client, pid)
    assert client.post(f"/api/projects/{pid}/rerender", headers=H).status_code == 202
    assert _wait_done(client, pid)["status"] == "done"
    assert client.post("/api/projects/999/rerender", headers=H).status_code == 404


def test_source_volume(client, monkeypatch):
    pid = client.post("/api/trends/douyin:1/produce", headers=H).json()["project_id"]
    _wait_done(client, pid)
    assert client.get(f"/api/projects/{pid}", headers=H).json()["source_sound"]["chosen"] is False
    r = client.put(f"/api/projects/{pid}/source-volume", headers=H, json={"volume": 0.4})  # no saved voice here
    assert r.status_code == 200 and r.json()["queued"] is False
    assert client.get(f"/api/projects/{pid}", headers=H).json()["source_sound"] == {
        "volume": 0.4, "default": render.SRC_VOLUME, "chosen": True}
    asked = []
    monkeypatch.setattr(pipeline, "available_steps", lambda i: ["render"])

    def resume(i, start=None):
        asked.append((i, start))
        db.update_project(i, status="done")

    monkeypatch.setattr(pipeline, "resume", resume)
    r = client.put(f"/api/projects/{pid}/source-volume", headers=H, json={"volume": 0.2})
    assert r.status_code == 200 and r.json()["queued"] is True and r.json()["project"]["meta"]["src_volume"] == 0.2
    _wait_done(client, pid)
    assert asked == [(pid, "render")]
    assert client.put(f"/api/projects/{pid}/source-volume", headers=H, json={"volume": "loud"}).status_code == 422
    assert client.put("/api/projects/999/source-volume", headers=H, json={"volume": 0.4}).status_code == 404
    dubbed = db.create_project(None, "dub", mode="dub")
    db.update_project(dubbed, status="done")
    assert client.put(f"/api/projects/{dubbed}/source-volume", headers=H, json={"volume": 0.4}).status_code == 400


def test_masks(client, monkeypatch):
    pid = client.post("/api/trends/douyin:1/produce", headers=H).json()["project_id"]
    _wait_done(client, pid)
    assert client.get(f"/api/projects/{pid}", headers=H).json()["masks"] is None  # no source yet
    assert client.put(f"/api/projects/{pid}/masks", headers=H, json={"sources": []}).status_code == 400
    db.update_project(pid, meta={"sources": [{"url": "https://a", "path": "/gone.mp4", "duration": 30.0}]})
    box = [0.82, 0.03, 0.14, 0.07]
    one = {"boxes": [box]}
    r = client.put(f"/api/projects/{pid}/masks", headers=H, json={"sources": [one]})  # no saved voice here
    assert r.status_code == 200 and r.json()["queued"] is False
    assert r.json()["project"]["masks"] == [{"media": None, "duration": 30.0, "boxes": [{"box": box, "logo": None}],
                                             "keep": None}]
    asked = []
    monkeypatch.setattr(pipeline, "available_steps", lambda i: ["render"])

    def resume(i, start=None):
        asked.append((i, start))
        db.update_project(i, status="done")

    monkeypatch.setattr(pipeline, "resume", resume)
    r = client.put(f"/api/projects/{pid}/masks", headers=H, json={"sources": [one]})
    assert r.json()["queued"] is False and not asked  # same boxes: nothing to render again
    r = client.put(f"/api/projects/{pid}/masks", headers=H, json={"sources": [{**one, "keep": [0.1, 0, 0.8, 0.8]}]})
    assert r.status_code == 200 and r.json()["queued"] is True
    _wait_done(client, pid)
    assert asked == [(pid, "render")]
    assert client.put(f"/api/projects/{pid}/masks", headers=H,
                      json={"sources": [{"boxes": [[0.1, 0.1, 0.001, 0.1]]}]}).status_code == 400
    assert client.put("/api/projects/999/masks", headers=H, json={"sources": []}).status_code == 404
    db.update_project(pid, status="running")
    assert client.put(f"/api/projects/{pid}/masks", headers=H, json={"sources": [{}]}).status_code == 409


def test_effects(client, monkeypatch):
    pid = client.post("/api/trends/douyin:1/produce", headers=H).json()["project_id"]
    _wait_done(client, pid)
    assert client.get(f"/api/projects/{pid}", headers=H).json()["effects"] is None  # no source yet
    db.update_project(pid, meta={"sources": [{"url": "https://a", "path": "/gone.mp4"}]})
    on = {"mirror": True, "color": "warm"}
    asked = []
    monkeypatch.setattr(pipeline, "available_steps", lambda i: ["render"])

    def resume(i, start=None):
        asked.append((i, start))
        db.update_project(i, status="done")

    monkeypatch.setattr(pipeline, "resume", resume)
    r = client.put(f"/api/projects/{pid}/effects", headers=H, json={"sources": [on]})
    assert r.status_code == 200 and r.json()["queued"] is True
    assert r.json()["project"]["effects"]["sources"] == [{"media": None, **on}]
    _wait_done(client, pid)
    assert asked == [(pid, "render")]
    r = client.put(f"/api/projects/{pid}/effects", headers=H, json={"sources": [on]})
    assert r.json()["queued"] is False and len(asked) == 1  # same effects: nothing to render again
    assert client.put(f"/api/projects/{pid}/effects", headers=H,
                      json={"sources": [{"color": "neon"}]}).status_code == 400
    assert client.put("/api/projects/999/effects", headers=H, json={"sources": []}).status_code == 404
    db.update_project(pid, status="running")
    assert client.put(f"/api/projects/{pid}/effects", headers=H, json={"sources": [{}]}).status_code == 409


def test_logos(client):
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGBA", (40, 20), (0, 128, 255, 255)).save(buf, "PNG")
    r = client.post("/api/logos", headers=H, files={"file": ("brand.png", buf.getvalue(), "image/png")})
    assert r.status_code == 201 and r.json()["name"] == "brand"
    lid = r.json()["id"]
    assert [lg["id"] for lg in client.get("/api/logos", headers=H).json()] == [lid]
    assert client.get(f"/media/logos/{lid}.png?token={TOKEN}").status_code == 200
    bad = client.post("/api/logos", headers=H, files={"file": ("x.png", b"nope", "image/png")})
    assert bad.status_code == 400
    assert client.delete(f"/api/logos/{lid}", headers=H).json() == {"deleted": lid}
    assert client.delete(f"/api/logos/{lid}", headers=H).status_code == 404
    assert client.get("/api/logos", headers=H).json() == []


def test_skills(client, tmp_path, monkeypatch):
    import io
    import shutil

    from motio import skill_sets, skills

    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.setattr(skill_sets, "_jobs", {})
    shutil.rmtree(skills.folder(), ignore_errors=True)
    mine = tmp_path / "mine/hooks"
    mine.mkdir(parents=True)
    (mine / "SKILL.md").write_text("---\nname: hooks\ndescription: Strong openings\n---\nAsk.", encoding="utf-8")

    def group(view, kind):
        return next((g for g in view["groups"] if g["kind"] == kind), None)

    view = client.get("/api/skills", headers=H).json()
    assert view["on"] is False and view["machine"] and len(view["catalogue"]) == 21 and view["jobs"] == []
    assert len(group(view, "builtin")["skills"]) == 7

    r = client.post("/api/skills", headers=H, json={"source": str(tmp_path / "mine")})
    assert r.status_code == 202
    folder = group(r.json(), "folder")
    sid = folder["skills"][0]["id"]
    assert client.get("/api/skills/read", headers=H, params={"id": sid}).json()["text"].endswith("Ask.")
    off = client.put("/api/skills", headers=H, json={"id": sid, "on": False}).json()
    assert group(off, "folder")["skills"][0]["on"] is False and off["active"] == view["active"]
    assert group(client.delete(f"/api/skills/{folder['id']}", headers=H).json(), "folder") is None

    up = client.post("/api/skills/upload", headers=H, files={"file": ("SKILL.md", (mine / "SKILL.md").read_bytes())})
    assert up.status_code == 201 and group(up.json(), "set")["id"] == "set:file--hooks"
    assert client.post("/api/skills/update", headers=H, json={"slug": "file--hooks"}).status_code == 400
    assert client.post("/api/skills/update", headers=H, json={}).status_code == 202  # nothing from GitHub to update
    assert group(client.delete("/api/skills/set:file--hooks", headers=H).json(), "set") is None

    started = []
    monkeypatch.setattr(skill_sets, "start", started.append)
    client.post("/api/skills", headers=H, json={"source": "owner/name"})
    client.post("/api/skills", headers=H, json={"all": True})
    assert started[0] == "owner/name" and len(started) == 1 + 19  # all but the two noncommercial ones

    for call, code in ((client.get("/api/skills/read?id=nope", headers=H), 404),
                       (client.put("/api/skills", headers=H, json={"id": "nope", "on": True}), 404),
                       (client.post("/api/skills", headers=H, json={"source": str(tmp_path / "none")}), 400),
                       (client.post("/api/skills/update", headers=H, json={"slug": "none"}), 404),
                       (client.post("/api/skills/upload", headers=H, files={"file": ("a.zip", io.BytesIO(b"x"))}), 400),
                       (client.delete("/api/skills/set:none", headers=H), 404),
                       (client.delete("/api/skills/builtin", headers=H), 400),
                       (client.get("/api/skills"), 401)):
        assert call.status_code == code, call.text
    shutil.rmtree(skills.folder(), ignore_errors=True)


def test_retry(client):
    pid = db.create_project("douyin:1", "x")
    db.update_project(pid, status="failed", log="ERROR")
    p = client.get(f"/api/projects/{pid}", headers=H).json()
    assert p["retry"] == {"auto": "search", "steps": ["search"]}
    assert client.post(f"/api/projects/{pid}/retry", headers=H, json={"start": "voice"}).status_code == 409
    assert client.post(f"/api/projects/{pid}/retry", headers=H, json={"start": "nope"}).status_code == 400
    r = client.post(f"/api/projects/{pid}/retry", headers=H)
    assert r.status_code == 202 and r.json()["start"] == "search"
    assert _wait_done(client, pid)["status"] == "done"
    assert client.post("/api/projects/999/retry", headers=H).status_code == 404


def test_produce_with_links(client):
    r = client.post("/api/trends/douyin:1/produce", headers=H,
                    json={"links": ["https://www.douyin.com/video/1", " https://x.com/a/status/2 "]})
    assert r.status_code == 202
    meta = client.get(f"/api/projects/{r.json()['project_id']}", headers=H).json()["meta"]
    assert meta["links"] == ["https://www.douyin.com/video/1", "https://x.com/a/status/2"]
    bad = client.post("/api/trends/douyin:1/produce", headers=H, json={"links": ["douyin.com/1"]})
    assert bad.status_code == 400
    empty = client.post("/api/trends/douyin:1/produce", headers=H, json={"links": [], "links_only": True})
    assert empty.status_code == 400


def test_create_topic_project(client):
    r = client.post("/api/projects", headers=H, json={"topic": "gấu trúc", "links": ["https://fb.watch/abc"],
                                                      "duration": 90})
    assert r.status_code == 202
    pid = r.json()["project_id"]
    p = _wait_done(client, pid)
    assert p["mode"] == "topic" and p["trend"] is None and p["title"] == "gấu trúc"
    assert p["meta"]["duration"] == 90 and "rights" not in p["meta"] and not p["meta"]["links_only"]
    # hết khai báo quyền nguồn (chủ, 2026-10-18): route cũ đã bỏ
    assert client.patch(f"/api/projects/{pid}", headers=H, json={"rights": "licensed"}).status_code == 405
    assert client.post("/api/projects", headers=H, json={}).status_code == 400
    assert client.post("/api/projects", headers=H, json={"topic": "x", "duration": 10}).status_code == 400
    only = client.post("/api/projects", headers=H, json={"links": ["https://www.douyin.com/video/1"]}).json()
    assert db.get_project(only["project_id"])["meta"]["links_only"] is True


def test_add_links_queues_retry(client):
    pid = db.create_project("douyin:1", "x")
    db.update_project(pid, status="failed", meta={"chosen": [{"url": "https://yt/0"}]})
    r = client.post(f"/api/projects/{pid}/links", headers=H, json={"links": ["https://x.com/a/status/2"]})
    assert r.status_code == 202 and r.json()["start"] == "download"
    p = _wait_done(client, pid)
    assert [c["url"] for c in p["meta"]["chosen"]] == ["https://yt/0", "https://x.com/a/status/2"]
    assert client.post(f"/api/projects/{pid}/links", headers=H, json={"links": []}).status_code == 400


def test_edit_script(client):
    pid = client.post("/api/trends/douyin:1/produce", headers=H).json()["project_id"]
    _wait_done(client, pid)
    plan = {"title_fr": "Titre", "description": "D.", "hashtags": ["#Chine"],
            "lines": [{"text": f"ligne {i}", "clips": [{"src": 0, "start": 5, "end": 9}]} for i in range(4)]}
    (config.PROJECTS / str(pid) / "script.json").write_text(json.dumps(plan), encoding="utf-8")
    assert client.get(f"/api/projects/{pid}", headers=H).json()["has_script"] is True
    v = client.get(f"/api/projects/{pid}/script", headers=H).json()
    assert v["script"]["lines"][0]["text"] == "ligne 0" and v["max_seconds"] == pipeline.MAX_SECONDS
    body = {**v["script"], "lines": [*v["script"]["lines"][:3], {"text": "nouvelle ligne"}]}
    r = client.put(f"/api/projects/{pid}/script", headers=H, json=body)
    assert r.status_code == 200 and r.json()["script"]["lines"][3] == {"text": "nouvelle ligne", "clips": []}
    assert "Script edited" in client.get(f"/api/projects/{pid}", headers=H).json()["log"]
    short = client.put(f"/api/projects/{pid}/script", headers=H, json={**body, "lines": body["lines"][:2]})
    assert short.status_code == 400 and "3" in short.json()["detail"]
    db.update_project(pid, status="running")
    assert client.put(f"/api/projects/{pid}/script", headers=H, json=body).status_code == 409
    empty = db.create_project(None, "x", mode="topic")
    assert client.get(f"/api/projects/{empty}", headers=H).json()["has_script"] is False
    assert client.get(f"/api/projects/{empty}/script", headers=H).status_code == 404
    assert client.get("/api/projects/999/script", headers=H).status_code == 404


def test_delete_project(client):
    pid = client.post("/api/trends/douyin:1/produce", headers=H).json()["project_id"]
    _wait_done(client, pid)
    assert client.get("/api/trends", headers=H).json()[0]["status"] == "used"
    db.update_project(pid, status="running")
    assert client.delete(f"/api/projects/{pid}", headers=H).status_code == 409
    db.update_project(pid, status="done")
    r = client.delete(f"/api/projects/{pid}", headers=H)
    assert r.status_code == 200 and r.json() == {"deleted": pid}
    assert client.get(f"/api/projects/{pid}", headers=H).status_code == 404
    assert not (config.PROJECTS / str(pid)).exists()
    assert client.get("/api/trends", headers=H).json()[0]["status"] == "new"  # hiện lại nút Làm video
    assert client.delete("/api/projects/999", headers=H).status_code == 404


def test_media_blocks_traversal_and_settings(client):
    settings.update({"ELEVENLABS_API_KEY": "secret-key-1234"})
    assert client.get(f"/media/settings.json?token={TOKEN}").status_code == 404
    assert client.get(f"/media/../pyproject.toml?token={TOKEN}").status_code == 404
    assert client.get(f"/media/%2e%2e/pyproject.toml?token={TOKEN}").status_code == 404


def test_media_never_serves_the_cookie_file(client):
    jar = config.CACHE / "cookies.txt"  # inside a served folder: still never served once it is the cookie file
    jar.write_text("# Netscape HTTP Cookie File\n.bilibili.com\tTRUE\t/\tTRUE\t2000000000\tSESSDATA\tsecret\n")
    assert client.get(f"/media/cache/cookies.txt?token={TOKEN}").status_code == 200
    settings.update({"YTDLP_COOKIES_FILE": str(jar)})
    assert client.get(f"/media/cache/cookies.txt?token={TOKEN}").status_code == 404
    jar.unlink()


def test_media_serves_only_what_the_engine_made_not_the_database_or_env(client):
    assert (config.DATA / "motio.sqlite3").is_file()
    (config.DATA / ".env").write_text("ANTHROPIC_API_KEY=sk-secret\n")
    (config.CACHE / ".env.local").write_text("x=1\n")
    for p in ("motio.sqlite3", ".env", "cache/.env.local", "models/x.onnx", "projects/../motio.sqlite3"):
        assert client.get(f"/media/{p}?token={TOKEN}").status_code == 404, p
    (config.DATA / ".env").unlink()
    (config.CACHE / ".env.local").unlink()


def test_settings_roundtrip(client, monkeypatch):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "env-key-4321")
    s = client.get("/api/settings", headers=H).json()
    assert s["ELEVENLABS_API_KEY"]["value"] == "••••4321"
    r = client.put("/api/settings", headers=H, json={"LLM_MODEL": "opus", "ELEVENLABS_API_KEY": "••••4321"})
    assert r.status_code == 200 and r.json()["LLM_MODEL"]["value"] == "opus"
    assert config.env("ELEVENLABS_API_KEY") == "env-key-4321"
    assert client.put("/api/settings", headers=H, json={"BAD": 1}).status_code == 400


def test_voices_without_key(client):
    assert client.get("/api/voices", headers=H).status_code == 409


def test_stale_projects_marked_failed_on_startup():
    pid = db.create_project("douyin:1", "x")
    db.update_project(pid, status="running")
    with TestClient(api.create_app(TOKEN)):
        pass
    p = db.get_project(pid)
    assert p["status"] == "failed" and "engine stopped" in p["log"]


def test_cors_preflight(client):
    r = client.options("/api/health", headers={"Origin": "tauri://localhost", "Access-Control-Request-Method": "GET",
                                               "Access-Control-Request-Headers": "authorization"})
    assert r.headers.get("access-control-allow-origin") == "tauri://localhost"


def test_publish_to_postiz(client, fake_postiz):
    assert client.get("/api/health", headers=H).json()["postiz"] is True
    chans = client.get("/api/postiz/channels", headers=H).json()
    assert [(c["id"], c["provider"]) for c in chans] == [("tt1", "tiktok"), ("yt1", "youtube")]

    pid = client.post("/api/trends/douyin:1/produce", headers=H).json()["project_id"]
    _wait_done(client, pid)
    r = client.post(f"/api/projects/{pid}/publish", headers=H, json={"channels": ["tt1"], "mode": "draft"})
    assert r.status_code == 200 and r.json()["posts"] == [{"postId": "p0", "integration": "tt1"}]
    p = client.get(f"/api/projects/{pid}", headers=H).json()
    assert [e["mode"] for e in p["meta"]["postiz"]] == ["draft"] and "Postiz (draft): Motio TikTok" in p["log"]
    assert p["meta"]["video"] == f"projects/{pid}/final.mp4"  # meta cũ giữ nguyên

    bad = client.post(f"/api/projects/{pid}/publish", headers=H, json={"channels": ["tt1"], "mode": "schedule"})
    assert bad.status_code == 400


def test_publish_the_16_9_copy(client, fake_postiz):
    pid = client.post("/api/trends/douyin:1/produce", headers=H).json()["project_id"]
    _wait_done(client, pid)
    body = {"channels": ["yt1"], "mode": "draft", "version": "wide"}
    assert client.post(f"/api/projects/{pid}/publish", headers=H, json=body).status_code == 409  # chưa có bản 16:9
    (config.PROJECTS / str(pid) / "final_wide.mp4").write_bytes(b"w")
    db.update_project(pid, meta={"wide": f"projects/{pid}/final_wide.mp4"})
    r = client.post(f"/api/projects/{pid}/publish", headers=H, json=body)
    assert r.status_code == 200
    p = client.get(f"/api/projects/{pid}", headers=H).json()
    assert p["meta"]["postiz"][-1]["version"] == "wide" and "Postiz (draft, 16:9): Motio YouTube" in p["log"]
    bad = client.post(f"/api/projects/{pid}/publish", headers=H, json={**body, "version": "square"})
    assert bad.status_code == 400


def test_publish_needs_config_and_finished_video(client):
    assert client.get("/api/postiz/channels", headers=H).status_code == 409
    pid = db.create_project("douyin:1", "x")
    assert client.post(f"/api/projects/{pid}/publish", headers=H, json={"channels": ["tt1"]}).status_code == 409
    assert client.post("/api/projects/999/publish", headers=H, json={"channels": ["tt1"]}).status_code == 404


def test_scheduled_refresh(monkeypatch):
    monkeypatch.setenv("NEWS_TOPICS", "true")
    calls, checks = [], []
    monkeypatch.setattr(newsnow, "refresh", lambda: calls.append(time.time()) or {"new": 0, "scored": 0, "errors": {}})
    monkeypatch.setattr(watch, "check_all", lambda ids=None: checks.append(ids) or {"checked": 0, "new": 0})
    monkeypatch.setattr(api, "SCHED_TICK", 0.01)
    monkeypatch.setattr(api, "FIRST_DELAY", 0.0)
    with TestClient(api.create_app(TOKEN)) as c:
        st = c.get("/api/state", headers=H).json()
        assert st["refresh_every_min"] == 0 and st["next_refresh"] is None
        time.sleep(0.1)
        assert calls == [] and checks == []  # tắt theo mặc định
        settings.update({"REFRESH_EVERY_MIN": 30})
        end = time.time() + 3
        while not calls and time.time() < end:
            time.sleep(0.01)
        assert len(calls) == 1
        st = c.get("/api/state", headers=H).json()
        assert st["refresh_every_min"] == 30 and st["next_refresh"] == pytest.approx(st["last_refresh"] + 1800)
        while not checks and time.time() < end:
            time.sleep(0.01)
        assert checks == [None]  # nguồn theo dõi: cùng nhịp với tin hot
        st = c.get("/api/state", headers=H).json()
        assert st["next_watch"] == pytest.approx(st["last_watch"] + 1800)
        time.sleep(0.1)
        assert len(calls) == 1 and len(checks) == 1  # lần sau là 30 phút nữa


def test_news_topics_are_off_by_default_and_never_fetched(monkeypatch):
    calls = []
    monkeypatch.setattr(newsnow, "refresh", lambda: calls.append(1) or {"new": 0})
    with TestClient(api.create_app(TOKEN)) as c:
        assert c.get("/api/state", headers=H).json()["news_topics"] is False
        assert c.post("/api/trends/refresh", headers=H).status_code == 202
        time.sleep(0.2)
        assert calls == [] and c.get("/api/state", headers=H).json()["last_result"] is None
        settings.update({"NEWS_TOPICS": "true"})
        assert c.get("/api/state", headers=H).json()["news_topics"] is True
        c.post("/api/trends/refresh", headers=H)
        end = time.time() + 3
        while not calls and time.time() < end:
            time.sleep(0.01)
        assert calls == [1]


def test_categories_are_listed_as_followable_targets(client, monkeypatch):
    monkeypatch.setattr(watch, "check_all", lambda ids=None: {"checked": 0, "new": 0})  # no Bilibili in tests
    rows = client.get("/api/categories", headers=H).json()
    assert {"key": "ai", "target": "bilibili:category:ai", "name": "AI & tools", "site": "bilibili"} in rows
    assert {"key": "kuaishou_featured", "target": "kuaishou:featured", "name": "Kuaishou featured",
            "site": "kuaishou"} in rows
    assert {"key": "douyin_feed", "target": "douyin:feed", "name": "Douyin feed", "site": "douyin"} in rows
    assert {"key": "weibo_hot", "target": "weibo:hot", "name": "Weibo hot videos", "site": "weibo"} in rows
    assert {"key": "pearvideo_home", "target": "pearvideo:home", "name": "Pear Video · today",
            "site": "pearvideo"} in rows  # and AcFun's sections
    assert {"key": "acfun_rank", "target": "acfun:rank", "name": "AcFun ranking · all sections",
            "site": "acfun"} in rows
    assert len({r["key"] for r in rows}) == len(rows)
    assert [r["key"] for r in rows][:5] == ["bilibili_popular", "bilibili_weekly", "bilibili_ranking_all", "tech", "ai"]
    assert {"key": "douyin_featured", "target": "douyin:featured", "name": "Douyin featured",
            "site": "douyin"} in rows
    assert {"key": "douyin_hot", "target": "douyin:hot", "name": "Douyin hot board", "site": "douyin"} in rows
    for r in rows:  # every one can be followed as it is
        body = {"target": r["target"], "site": r["site"]}
        assert client.post("/api/watches", headers=H, json=body).status_code == 201
    assert client.get("/api/categories").status_code == 401


def test_scheduled_refresh_auto_makes_trends_above_a_channel_score(seeded, monkeypatch):
    monkeypatch.setenv("NEWS_TOPICS", "true")
    monkeypatch.setattr(newsnow, "refresh", lambda: {"new": 0, "scored": 0, "errors": {}})
    monkeypatch.setattr(watch, "check_all", lambda ids=None: {"checked": 0, "new": 0})
    monkeypatch.setattr(api, "SCHED_TICK", 0.01)
    monkeypatch.setattr(api, "FIRST_DELAY", 0.0)
    with TestClient(api.create_app(TOKEN)) as c:
        ch = c.post("/api/channels", headers=H, json={"name": "Chine", "auto_score": 75, "auto_daily": 1,
                                                       "gate_script": False, "gate_video": False}).json()
        assert ch["auto_score"] == 75 and ch["wide_postiz"] == []
        settings.update({"REFRESH_EVERY_MIN": 30})
        end = time.time() + 3
        while not c.get("/api/state", headers=H).json()["last_auto"] and time.time() < end:
            time.sleep(0.02)
        auto = c.get("/api/state", headers=H).json()["last_auto"]
        assert auto and len(auto["projects"]) == 1  # douyin:1 (80) đạt 75; weibo:2 (40) thì không
        p = _wait_done(c, auto["projects"][0])
        assert p["trend_id"] == "douyin:1" and p["meta"]["auto"] is True and p["meta"]["channel"] == ch["id"]


def test_channels_crud(client):
    assert client.get("/api/channels", headers=H).json() == []
    bad = client.post("/api/channels", headers=H, json={"name": "x", "send_mode": "schedule", "postiz": ["tt1"]})
    assert bad.status_code == 400 and "posting time" in bad.json()["detail"]
    a = client.post("/api/channels", headers=H, json={"name": "Chine Express", "badge": "ACTU CHINE", "default": True})
    assert a.status_code == 201 and a.json()["default"] is True and a.json()["gate_script"] is True
    b = client.post("/api/channels", headers=H, json={"name": "Tech", "hashtags": ["tech"], "default": True}).json()
    got = client.get("/api/channels", headers=H).json()
    assert [(c["name"], c["default"]) for c in got] == [("Chine Express", False), ("Tech", True)]
    up = client.put(f"/api/channels/{b['id']}", headers=H, json={"name": "Tech FR", "duration": 90})
    assert up.status_code == 200 and up.json()["duration"] == 90 and up.json()["default"] is False
    assert client.put("/api/channels/999", headers=H, json={"name": "x"}).status_code == 404
    assert client.delete(f"/api/channels/{b['id']}", headers=H).status_code == 200
    assert client.delete(f"/api/channels/{b['id']}", headers=H).status_code == 404


def test_produce_picks_the_channel(client):
    ch = client.post("/api/channels", headers=H, json={"name": "Chine", "duration": 70, "default": True,
                                                        "gate_script": False, "gate_video": False}).json()
    pid = client.post("/api/trends/douyin:1/produce", headers=H).json()["project_id"]  # không nói: kênh mặc định
    meta = _wait_done(client, pid)["meta"]
    assert meta["channel"] == ch["id"] and meta["duration"] == 70
    pid = client.post("/api/trends/douyin:1/produce", headers=H, json={"channel": 0}).json()["project_id"]
    assert "channel" not in _wait_done(client, pid)["meta"]
    assert client.post("/api/trends/douyin:1/produce", headers=H, json={"channel": 999}).status_code == 400
    r = client.post("/api/projects", headers=H, json={"topic": "gấu trúc", "channel": ch["id"], "duration": 90})
    meta = _wait_done(client, r.json()["project_id"])["meta"]
    assert meta["channel"] == ch["id"] and meta["duration"] == 90  # chủ đề: giữ độ dài đã chọn


def test_approve_script_then_video(client, fake_postiz):
    ch = client.post("/api/channels", headers=H, json={"name": "Chine", "postiz": ["tt1"]}).json()
    pid = client.post("/api/trends/douyin:1/produce", headers=H, json={"channel": ch["id"]}).json()["project_id"]
    _wait_done(client, pid)
    assert client.post(f"/api/projects/{pid}/approve", headers=H).status_code == 409  # không chờ duyệt

    db.update_project(pid, status="review", step="Awaiting script approval", meta={"review": "script"})
    r = client.post(f"/api/projects/{pid}/approve", headers=H)
    assert r.status_code == 202 and r.json()["review"] == "script"
    p = _wait_done(client, pid)
    assert p["meta"]["review"] is None and "Script approved" in p["log"] and "from voice" in p["log"]

    db.update_project(pid, status="review", step="Awaiting video approval", meta={"review": "video"})
    assert client.post(f"/api/projects/{pid}/approve", headers=H, json={"send": True}).status_code == 202
    p = _wait_done(client, pid)
    assert p["status"] == "done" and [e["profile"] for e in p["meta"]["postiz"]] == [ch["id"]]


def test_starting_a_video_without_the_keys_it_needs_is_refused_before_a_project_exists(client, monkeypatch):
    before = len(client.get("/api/projects", headers=H).json())
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    r = client.post("/api/projects", headers=H, json={"topic": "pandas"})
    assert r.status_code == 409 and "ANTHROPIC_API_KEY" in r.json()["detail"]
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    monkeypatch.setattr(api, "voice_ready", lambda: False)  # a Linux / Windows machine without a voice
    r = client.post("/api/ai", headers=H, json={"topic": "a lighthouse"})
    assert r.status_code == 409 and "ELEVENLABS_API_KEY" in r.json()["detail"]
    assert len(client.get("/api/projects", headers=H).json()) == before


def _make(name, mode="topic", status="done", **meta):
    pid = db.create_project(None, name, mode=mode)
    db.update_project(pid, status=status, meta=meta)
    return pid


def test_projects_list_filters_and_load_more(client):
    a = _make("Pandas géants", channel=7)
    b = _make("Cuisine du Sichuan", mode="ai", channel=8, title="Sichuan en 80 s")
    c = _make("Pandas roux", status="failed")
    ids = lambda **q: [p["id"] for p in client.get("/api/projects", headers=H, params=q).json()]  # noqa: E731
    assert ids() == [c, b, a]
    assert ids(channel=7) == [a] and ids(channel=8) == [b] and ids(channel=0) == [c]
    assert ids(mode="ai") == [b] and ids(status="failed") == [c]
    assert ids(q="panda") == [c, a] and ids(q="sichuan") == [b]  # the list title or meta.title
    assert ids(q=f"#{a}") == [a] and ids(q="100%") == []  # % and _ are not wildcards
    assert ids(limit=2) == [c, b] and ids(limit=2, before=b) == [a]  # load more, by id
    assert ids(channel=7, mode="ai") == []


def test_project_counts_and_recent_failures(client):
    _make("a", status="review")
    _make("b", status="running")
    old = _make("c", status="failed")
    _make("d", status="failed")
    with db.conn() as conn:
        conn.execute("UPDATE project SET updated_at = ? WHERE id = ?", (time.time() - 30 * 86400, old))
    n = client.get("/api/projects/counts", headers=H).json()
    assert n == {"queued": 0, "running": 1, "review": 1, "done": 0, "failed": 2, "failed_recent": 1}


def test_trends_know_their_project_and_can_be_hidden(client):
    pid = client.post("/api/trends/douyin:1/produce", headers=H).json()["project_id"]
    first = client.get("/api/trends", headers=H).json()[0]
    assert first["id"] == "douyin:1" and first["status"] == "used" and first["project_id"] == pid
    assert client.get("/api/trends", headers=H).json()[1]["project_id"] is None
    assert client.patch("/api/trends/weibo:2", headers=H, json={"hidden": True}).status_code == 200
    assert [t["id"] for t in client.get("/api/trends", headers=H).json()] == ["douyin:1"]
    client.patch("/api/trends/douyin:1", headers=H, json={"hidden": True})  # already made: stays visible
    assert len(client.get("/api/trends", headers=H).json()) == 1
    client.patch("/api/trends/weibo:2", headers=H, json={"hidden": False})
    assert len(client.get("/api/trends", headers=H).json()) == 2
    assert client.patch("/api/trends/nope", headers=H, json={"hidden": True}).status_code == 404


def test_resend_follows_the_channel_settings(client, fake_postiz):
    ch = client.post("/api/channels", headers=H, json={"name": "Chine", "postiz": ["tt1"], "gate_script": False,
                                                        "gate_video": False, "send_mode": "draft"}).json()
    pid = client.post("/api/trends/douyin:1/produce", headers=H, json={"channel": ch["id"]}).json()["project_id"]
    p = _wait_done(client, pid)
    assert "postiz" not in p["meta"] or p["meta"]["postiz"] == []  # the fake produce sends nothing
    r = client.post(f"/api/projects/{pid}/resend", headers=H)
    assert r.status_code == 200 and r.json() == {"sent": True, "error": None}
    p = client.get(f"/api/projects/{pid}", headers=H).json()
    assert p["status"] == "done" and p["step"] == "Done" and [e["profile"] for e in p["meta"]["postiz"]] == [ch["id"]]
    other = client.post("/api/trends/weibo:2/produce", headers=H, json={"channel": 0}).json()["project_id"]
    _wait_done(client, other)
    assert client.post(f"/api/projects/{other}/resend", headers=H).status_code == 409  # no channel, nothing to follow
    db.update_project(pid, status="running")
    assert client.post(f"/api/projects/{pid}/resend", headers=H).status_code == 409
    assert client.post("/api/projects/999/resend", headers=H).status_code == 404


def test_failed_project_in_the_list_carries_its_error(client):
    pid = _make("x", status="failed")
    db.update_project(pid, log="ERROR: Could not download the video: HTTP 412")
    db.update_project(pid, log="rerun later")
    ok = _make("y")
    rows = {p["id"]: p for p in client.get("/api/projects", headers=H).json()}
    assert rows[pid]["error"] == "Could not download the video: HTTP 412"
    assert "error" not in rows[ok]


# ---------- video templates ----------
def test_templates_api_crud_import_export(client):
    for row in db.list_templates():  # the database is shared by the whole run
        db.delete_template(row["id"])
    got = client.get("/api/templates", headers=H).json()
    assert got[0]["key"] == "b:classic" and all(t["preview"] for t in got) and all(t["builtin"] for t in got)
    made = client.post("/api/templates", headers=H, json={"name": "Mine", "look": {"caption": {"font": "anton"}}})
    assert made.status_code == 201 and made.json()["key"].startswith("u:")
    key = made.json()["key"]
    assert client.post("/api/templates", headers=H, json={"name": ""}).status_code == 400
    up = client.put(f"/api/templates/{key}", headers=H, json={"name": "Mine 2", "duration": 90})
    assert up.status_code == 200 and up.json()["name"] == "Mine 2" and up.json()["duration"] == 90
    assert client.put("/api/templates/b:impact", headers=H, json={"name": "x"}).status_code == 400
    assert client.put("/api/templates/u:999", headers=H, json={"name": "x"}).status_code == 404
    exported = client.get(f"/api/templates/{key}/export", headers=H).json()
    assert exported["motio_template"] == 1 and exported["name"] == "Mine 2"
    imp = client.post("/api/templates/import", headers=H, json={"json_text": json.dumps(exported)})
    assert imp.status_code == 201 and imp.json()["key"] != key
    assert client.post("/api/templates/import", headers=H, json={"json_text": "nope"}).status_code == 400
    assert client.delete(f"/api/templates/{key}", headers=H).status_code == 200
    assert client.delete(f"/api/templates/{key}", headers=H).status_code == 404
    assert client.delete("/api/templates/b:impact", headers=H).status_code == 400
    assert client.get("/api/templates").status_code in (401, 403)


def test_new_video_takes_the_picked_template_or_the_channels(client):
    ch = client.post("/api/channels", headers=H, json={"name": "Chine", "default": True, "gate_script": False,
                                                        "gate_video": False, "template": "b:tall"}).json()
    assert ch["template"] == "b:tall"
    pid = client.post("/api/trends/douyin:1/produce", headers=H).json()["project_id"]
    assert _wait_done(client, pid)["meta"]["template"]["key"] == "b:tall"
    pid = client.post("/api/trends/douyin:1/produce", headers=H, json={"template": "b:neon"}).json()["project_id"]
    meta = _wait_done(client, pid)["meta"]
    assert meta["template"]["key"] == "b:neon" and meta["look"]["caption"]["glow"] == "#00C8FF"
    pid = client.post("/api/trends/douyin:1/produce", headers=H, json={"template": "none"}).json()["project_id"]
    assert "look" not in _wait_done(client, pid)["meta"]
    body = {"topic": "gấu trúc", "template": "b:comic"}
    pid = client.post("/api/projects", headers=H, json=body).json()["project_id"]
    assert _wait_done(client, pid)["meta"]["template"]["key"] == "b:comic"


def test_project_template_apply_save_and_clear(client):
    pid = client.post("/api/trends/douyin:1/produce", headers=H, json={"channel": 0}).json()["project_id"]
    done = _wait_done(client, pid)
    assert done["template"] == {"template": None, "classic": True}
    r = client.put(f"/api/projects/{pid}/template", headers=H, json={"key": "b:impact"})
    assert r.status_code == 200 and r.json()["project"]["template"]["template"]["key"] == "b:impact"
    assert client.put(f"/api/projects/{pid}/template", headers=H, json={"key": "b:nope"}).status_code == 404
    saved = client.post(f"/api/projects/{pid}/template/save", headers=H, json={"name": "From video"})
    assert saved.status_code == 201 and saved.json()["look"]["caption"]["font"] == "anton"
    assert client.post("/api/projects/9999/template/save", headers=H, json={"name": "x"}).status_code == 404
    r = client.put(f"/api/projects/{pid}/template", headers=H, json={"key": None})
    assert r.json()["project"]["template"]["classic"] is True


def test_look_preview_draws_without_saving(client):
    before = len(client.get("/api/templates", headers=H).json())
    r = client.post("/api/templates/preview", headers=H, json={"look": {"caption": {"font": "bebas", "upper": True}}})
    assert r.status_code == 200 and r.json()["preview"].startswith("cache/templates/")
    assert (config.DATA / r.json()["preview"]).exists()
    assert client.post("/api/templates/preview", headers=H, json={"look": {}}).json()["preview"] == \
        client.get("/api/templates", headers=H).json()[0]["preview"]  # the classic look: same picture
    assert len(client.get("/api/templates", headers=H).json()) == before  # nothing was saved
