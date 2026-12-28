import time

import pytest
from fastapi.testclient import TestClient

from motio import api, db, settings, watch

TOKEN = "test-token"
H = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def client():
    with TestClient(api.create_app(TOKEN)) as c:
        yield c


def test_requires_token(client):
    assert client.get("/api/health").status_code == 401
    assert client.get("/api/health", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert client.get(f"/api/health?token={TOKEN}").status_code == 401  # only the header counts
    r = client.get("/api/health", headers=H)
    assert r.status_code == 200
    body = r.json()
    assert body["version"] and "providers" not in body  # Motio no longer calls Claude, a voice or Whisper
    assert 0 < body["disk"]["free"] <= body["disk"]["total"]  # app từ xa hiện ổ của máy chủ còn bao nhiêu


def test_the_youtube_player_page_frames_only_that_video_and_needs_no_token(client):
    # YouTube answers "Error 153" to a player with no Referer; the macOS app (tauri://localhost) sends none, so it
    # frames this http page instead
    r = client.get("/embed/youtube/jNQXAC9IVRw?autoplay=1")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    assert 'src="https://www.youtube-nocookie.com/embed/jNQXAC9IVRw?autoplay=1&rel=0&playsinline=1"' in r.text
    assert r.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "frame-src https://www.youtube-nocookie.com;" in r.headers["content-security-policy"]
    assert "<script" not in r.text
    for bad in ("short", "x" * 12, "abc%22def%3Cg", "a/b"):  # only an 11-character video id
        assert client.get(f"/embed/youtube/{bad}").status_code == 404


def test_video_making_routes_are_gone(client):
    for method, path in (("get", "/api/projects"), ("post", "/api/projects"), ("post", "/api/dubs"),
                         ("get", "/api/trends"), ("get", "/api/stats"), ("get", "/api/templates"),
                         ("get", "/api/channels"), ("get", "/media/motio.sqlite3")):
        assert getattr(client, method)(path, headers=H).status_code in (404, 405), path


def test_settings_roundtrip(client, monkeypatch):
    monkeypatch.setenv("SLACK_WEBHOOK_URL", "https://hooks.slack.com/services/T0/B0/abcd4321")
    s = client.get("/api/settings", headers=H).json()
    assert s["SLACK_WEBHOOK_URL"]["value"] == "••••4321"
    r = client.put("/api/settings", headers=H, json={"REFRESH_EVERY_MIN": "30",
                                                     "SLACK_WEBHOOK_URL": "••••4321"})
    assert r.status_code == 200 and r.json()["REFRESH_EVERY_MIN"]["value"] == "30"
    assert client.put("/api/settings", headers=H, json={"ANTHROPIC_API_KEY": "x"}).status_code == 400  # gone
    assert client.put("/api/settings", headers=H, json={"BAD": 1}).status_code == 400


def test_cors_preflight(client):
    r = client.options("/api/health", headers={"Origin": "tauri://localhost", "Access-Control-Request-Method": "GET",
                                               "Access-Control-Request-Headers": "authorization"})
    assert r.headers.get("access-control-allow-origin") == "tauri://localhost"


def test_scheduled_watch_check(monkeypatch):
    checks = []
    monkeypatch.setattr(watch, "check_all", lambda ids=None, auto=False: checks.append(ids) or {"checked": 0, "new": 0})
    monkeypatch.setattr(api, "SCHED_TICK", 0.01)
    monkeypatch.setattr(api, "FIRST_DELAY", 0.0)
    with TestClient(api.create_app(TOKEN)) as c:
        st = c.get("/api/state", headers=H).json()
        assert st["refresh_every_min"] == 0 and st["next_watch"] is None
        time.sleep(0.1)
        assert checks == []  # off by default
        settings.update({"REFRESH_EVERY_MIN": 30})
        end = time.time() + 3
        while not checks and time.time() < end:
            time.sleep(0.01)
        assert checks == [None]
        st = c.get("/api/state", headers=H).json()
        assert st["next_watch"] == pytest.approx(st["last_watch"] + 1800)
        time.sleep(0.1)
        assert len(checks) == 1  # the next one is in 30 minutes


def test_scheduled_check_sends_one_slack_alert_for_followed_sources(monkeypatch, fake_slack):
    chan = db.add_watch("channel", "youtube", "https://www.youtube.com/@slacktest", "Chan")
    hot = db.add_watch("trending", "bilibili", "bilibili:weekly", "Weekly")
    db.insert_clips([{"id": "youtube:s1", "watch_id": chan, "site": "youtube", "views": 9000, "status": "new",
                      "url": "https://www.youtube.com/watch?v=s1", "title": "<b>Hot & new</b>"},
                     {"id": "bilibili:s2", "watch_id": hot, "site": "bilibili", "url": "https://b/s2",
                      "title": "trending one", "status": "new"}])
    rounds = []
    monkeypatch.setattr(watch, "check_all", lambda ids=None, auto=False: rounds.append(ids) or {
        "checked": 2, "new": 2, "errors": {}, "fresh": ["youtube:s1", "bilibili:s2"]})
    monkeypatch.setattr(api, "SCHED_TICK", 0.01)
    monkeypatch.setattr(api, "FIRST_DELAY", 0.0)
    settings.update({"REFRESH_EVERY_MIN": 30})
    with TestClient(api.create_app(TOKEN)) as c:
        end = time.time() + 3
        while not fake_slack and time.time() < end:
            time.sleep(0.01)
        assert len(fake_slack) == 1 and "1 new videos" in fake_slack[0]
        assert "&lt;b&gt;Hot &amp; new&lt;/b&gt;" in fake_slack[0] and "trending one" not in fake_slack[0]
        assert "fresh" not in c.get("/api/state", headers=H).json()["last_watch_result"]
        c.post("/api/watches/check", headers=H)  # a manual check sends nothing
        end = time.time() + 2
        while len(rounds) < 2 and time.time() < end:
            time.sleep(0.01)
        time.sleep(0.05)
        assert len(fake_slack) == 1
    db.delete_watch(chan)
    db.delete_watch(hot)


def test_categories_are_listed_as_followable_targets(client, monkeypatch):
    monkeypatch.setattr(watch, "check_all", lambda ids=None, auto=False: {"checked": 0, "new": 0})  # no Bilibili
    rows = client.get("/api/categories", headers=H).json()
    assert {"key": "ai", "target": "bilibili:category:ai", "name": "AI & tools", "site": "bilibili"} in rows
    assert {"key": "douyin_feed", "target": "douyin:feed", "name": "Douyin feed", "site": "douyin"} in rows
    assert not [r for r in rows if r["site"] in ("kuaishou", "weibo")]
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
