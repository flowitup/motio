"""The connector for Claude (motio/connector.py, motio/connector_auth.py): switch, OAuth sign-in, tools, links."""
import base64
import hashlib
import json
import shutil
import time
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from motio import api, connector, db, settings

TOKEN = "engine-token"
BASE = "http://localhost:8765"
CALLBACK = "https://claude.ai/api/mcp/auth_callback"
PASSWORD = "correct horse battery"
VERSION = "2025-06-18"


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setenv("CONNECTOR_ENABLED", "true")
    monkeypatch.setenv("CONNECTOR_URL", BASE)
    monkeypatch.setenv("CONNECTOR_PASSWORD", PASSWORD)
    with db.conn() as c:
        c.execute("DELETE FROM connector_token")
        c.execute("DELETE FROM connector_client")
        c.execute("DELETE FROM clip")
    shutil.rmtree(connector.folder_root(), ignore_errors=True)
    now = time.time()
    db.insert_clips([
        {"id": "bilibili:BV1aa", "watch_id": None, "site": "bilibili", "url": "https://www.bilibili.com/video/BV1aa",
         "title": "为什么凌晨3点没有高铁", "uploader": "UP主", "duration": 124, "views": 9000, "status": "new"},
        {"id": "bilibili:BV1old", "watch_id": None, "site": "bilibili", "url": "https://www.bilibili.com/video/BV1old",
         "title": "旧视频", "status": "old"}])
    with db.conn() as c:
        c.execute("UPDATE clip SET first_seen=? WHERE id='bilibili:BV1aa'", (now - 3600,))


@pytest.fixture
def client(on):
    with TestClient(api.create_app(TOKEN), base_url=BASE) as c:
        yield c


def _pkce() -> tuple[str, str]:
    verifier = "v" * 64
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    return verifier, challenge


def _register(c, uris=(CALLBACK,)):
    return c.post("/register", json={"redirect_uris": list(uris), "client_name": "Claude",
                                     "token_endpoint_auth_method": "none",
                                     "grant_types": ["authorization_code", "refresh_token"]})


def _sign_in(c, password=PASSWORD) -> dict:
    """Register, authorize, type the password, exchange the code: the tokens (and the client id)."""
    cid = _register(c).json()["client_id"]
    verifier, challenge = _pkce()
    r = c.get("/authorize", params={"response_type": "code", "client_id": cid, "redirect_uri": CALLBACK,
                                    "code_challenge": challenge, "code_challenge_method": "S256", "state": "st8",
                                    "scope": "motio"}, follow_redirects=False)
    assert r.status_code == 302, r.text
    page = urlsplit(r.headers["location"])
    assert page.path == "/connector/sign-in"
    rid = parse_qs(page.query)["request"][0]
    form = c.get(f"/connector/sign-in?request={rid}")
    assert form.status_code == 200 and "password" in form.text and form.headers["x-frame-options"] == "DENY"
    r = c.post("/connector/sign-in", data={"request": rid, "password": password, "action": "allow"},
               follow_redirects=False)
    assert r.status_code == 303, r.text
    back = urlsplit(r.headers["location"])
    assert f"{back.scheme}://{back.netloc}{back.path}" == CALLBACK
    q = parse_qs(back.query)
    assert q["state"] == ["st8"]
    tok = c.post("/token", data={"grant_type": "authorization_code", "code": q["code"][0], "redirect_uri": CALLBACK,
                                 "client_id": cid, "code_verifier": verifier})
    assert tok.status_code == 200, tok.text
    return {**tok.json(), "client_id": cid, "code": q["code"][0], "verifier": verifier}


def _mcp(c, access: str):
    """An MCP session over Streamable HTTP; returns call(method, params) → result."""
    head = {"authorization": f"Bearer {access}", "accept": "application/json, text/event-stream",
            "content-type": "application/json"}
    n = {"id": 0}

    def post(body):
        r = c.post("/mcp", headers=head, content=json.dumps(body))
        assert r.status_code in (200, 202), r.text
        if r.status_code == 202 or not r.text.strip():
            return r, None
        if r.headers["content-type"].startswith("text/event-stream"):
            data = [ln[5:].strip() for ln in r.text.splitlines() if ln.startswith("data:")]
            return r, json.loads(data[-1])
        return r, r.json()

    r, init = post({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {
        "protocolVersion": VERSION, "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}}})
    assert init["result"]["serverInfo"]["name"] == "Motio"
    sid = r.headers.get("mcp-session-id")
    if sid:
        head["mcp-session-id"] = sid
    head["mcp-protocol-version"] = VERSION
    post({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def call(method, params=None):
        n["id"] += 1
        _, out = post({"jsonrpc": "2.0", "id": n["id"], "method": method, "params": params or {}})
        assert "error" not in out, out
        return out["result"]

    return call


def _tool(call, name, **args) -> dict:
    res = call("tools/call", {"name": name, "arguments": args})
    assert not res.get("isError"), res
    return res.get("structuredContent") or json.loads(res["content"][0]["text"])


# ---------- switch ----------
def test_off_by_default_every_connector_path_is_404(monkeypatch):
    with TestClient(api.create_app(TOKEN), base_url=BASE) as c:
        for path in ("/mcp", "/authorize", "/token", "/register", "/.well-known/oauth-authorization-server",
                     "/connector/sign-in", "/dl/abc.def"):
            assert c.get(path).status_code == 404, path
        assert c.get("/api/health", headers={"authorization": f"Bearer {TOKEN}"}).status_code == 200
    monkeypatch.setenv("CONNECTOR_ENABLED", "true")  # on but no address: still off
    with TestClient(api.create_app(TOKEN), base_url=BASE) as c:
        assert c.get("/mcp").status_code == 404


def test_engine_api_still_needs_its_own_token(client):
    assert client.get("/api/clips").status_code == 401
    assert client.get("/api/connector", headers={"authorization": f"Bearer {TOKEN}"}).json()["enabled"] is True


# ---------- sign-in ----------
def test_metadata_and_401_challenge(client):
    meta = client.get("/.well-known/oauth-authorization-server").json()
    assert meta["issuer"].rstrip("/") == BASE and meta["registration_endpoint"].endswith("/register")
    assert "S256" in meta["code_challenge_methods_supported"]
    r = client.post("/mcp", json={})
    assert r.status_code == 401 and "resource_metadata" in r.headers["www-authenticate"]
    prm = client.get("/.well-known/oauth-protected-resource/mcp").json()
    assert prm["resource"] == f"{BASE}/mcp"


def test_only_claude_or_this_computer_can_register(client):
    assert _register(client, ["https://evil.example/cb"]).status_code == 400
    assert _register(client, [CALLBACK, "https://evil.example/cb"]).status_code == 400
    assert _register(client, ["http://claude.ai/api/mcp/auth_callback"]).status_code == 400  # https only
    assert _register(client, [CALLBACK]).status_code == 201
    assert _register(client, ["https://claude.com/api/mcp/auth_callback"]).status_code == 201
    assert _register(client, ["http://localhost:6274/oauth/callback"]).status_code == 201


def test_full_flow_tools_refresh_and_revoke(client):
    t = _sign_in(client)
    assert t["token_type"].lower() == "bearer" and t["expires_in"] == 3600 and t["refresh_token"]
    # the code works once
    again = client.post("/token", data={"grant_type": "authorization_code", "code": t["code"],
                                        "redirect_uri": CALLBACK, "client_id": t["client_id"],
                                        "code_verifier": t["verifier"]})
    assert again.status_code == 400
    call = _mcp(client, t["access_token"])
    names = {x["name"] for x in call("tools/list")["tools"]}
    assert names == {"list_new_videos", "list_trending", "list_sources", "check_sources", "pick_video", "get_idea",
                     "get_video", "list_picked", "mark_done", "list_dubs", "get_dub"}
    vids = _tool(call, "list_new_videos", hours=24)["videos"]
    assert [v["id"] for v in vids] == ["bilibili:BV1aa"]  # the "old" one is not new
    assert vids[0]["title"] == "为什么凌晨3点没有高铁" and vids[0]["picked"] is False

    # a refresh replaces both tokens; the old ones stop working
    r = client.post("/token", data={"grant_type": "refresh_token", "refresh_token": t["refresh_token"],
                                    "client_id": t["client_id"]})
    assert r.status_code == 200, r.text
    new = r.json()
    assert new["access_token"] != t["access_token"]
    assert client.post("/mcp", headers={"authorization": f"Bearer {t['access_token']}"}, json={}).status_code == 401
    assert client.post("/token", data={"grant_type": "refresh_token", "refresh_token": t["refresh_token"],
                                       "client_id": t["client_id"]}).status_code == 400
    assert isinstance(_tool(_mcp(client, new["access_token"]), "list_sources")["sources"], list)

    # Settings → sign out everywhere
    st = client.get("/api/connector", headers={"authorization": f"Bearer {TOKEN}"}).json()
    assert st["sessions"] == 1 and st["clients"] == 1 and st["mcp_url"] == f"{BASE}/mcp"
    assert client.post("/api/connector/revoke", headers={"authorization": f"Bearer {TOKEN}"}).status_code == 200
    assert client.post("/mcp", headers={"authorization": f"Bearer {new['access_token']}"}, json={}).status_code == 401
    assert client.get("/api/connector", headers={"authorization": f"Bearer {TOKEN}"}).json()["clients"] == 0


def test_bad_and_expired_tokens_are_refused(client):
    assert client.post("/mcp", headers={"authorization": "Bearer nope"}, json={}).status_code == 401
    t = _sign_in(client)
    with db.conn() as c:  # make the access token expire
        c.execute("UPDATE connector_token SET expires_at=? WHERE kind='access'", (time.time() - 1,))
    assert client.post("/mcp", headers={"authorization": f"Bearer {t['access_token']}"}, json={}).status_code == 401


def test_wrong_password_then_lockout(client):
    cid = _register(client).json()["client_id"]
    _verifier, challenge = _pkce()
    r = client.get("/authorize", params={"response_type": "code", "client_id": cid, "redirect_uri": CALLBACK,
                                         "code_challenge": challenge, "code_challenge_method": "S256"},
                   follow_redirects=False)
    rid = parse_qs(urlsplit(r.headers["location"]).query)["request"][0]
    for _ in range(5):
        bad = client.post("/connector/sign-in", data={"request": rid, "password": "wrong", "action": "allow"},
                          follow_redirects=False)
        assert bad.status_code == 401 and "Wrong password" in bad.text
    locked = client.post("/connector/sign-in", data={"request": rid, "password": PASSWORD, "action": "allow"},
                         follow_redirects=False)
    assert locked.status_code == 401 and "15 minutes" in locked.text


def test_deny_and_expired_page(client):
    cid = _register(client).json()["client_id"]
    _verifier, challenge = _pkce()
    r = client.get("/authorize", params={"response_type": "code", "client_id": cid, "redirect_uri": CALLBACK,
                                         "code_challenge": challenge, "code_challenge_method": "S256", "state": "s"},
                   follow_redirects=False)
    rid = parse_qs(urlsplit(r.headers["location"]).query)["request"][0]
    r = client.post("/connector/sign-in", data={"request": rid, "action": "deny"}, follow_redirects=False)
    assert r.status_code == 303 and "error=access_denied" in r.headers["location"]
    assert client.get(f"/connector/sign-in?request={rid}").status_code == 400  # used up
    r = client.post("/connector/sign-in", data={"request": "made-up", "password": PASSWORD, "action": "allow"},
                    follow_redirects=False)
    assert r.status_code == 400 and "expired" in r.text


def test_no_password_set_refuses_sign_in(client, monkeypatch):
    monkeypatch.delenv("CONNECTOR_PASSWORD")
    with pytest.raises(AssertionError):
        _sign_in(client, password="")


# ---------- pick and download ----------
@pytest.fixture
def fake_download(monkeypatch):
    calls = []

    def download(url, out_dir, max_height=None, cookies=False, hooks=None):
        calls.append(url)
        out_dir.mkdir(parents=True, exist_ok=True)
        f = out_dir / "BiliBili_BV1aa.mp4"
        f.write_bytes(b"\x00" * 2048)
        return {"path": str(f), "url": url, "title": "为什么凌晨3点没有高铁", "duration": 124.0, "uploader": "UP主"}

    def subtitles(url, out):
        out.mkdir(parents=True, exist_ok=True)
        s = out / "subtitles.ai-zh.srt"
        s.write_bytes("1\n00:00:00,000 --> 00:00:02,000\n你好\n".encode())  # no \r\n on Windows
        return [s]

    monkeypatch.setattr(connector.search, "download", download)
    monkeypatch.setattr(connector, "_subtitles", subtitles)
    return calls


def _wait_ready(call, vid):
    for _ in range(100):
        out = _tool(call, "get_video", video_id=vid)
        if out["status"] in ("ready", "failed"):
            return out
        time.sleep(0.05)
    raise AssertionError(out)


def test_pick_download_and_links(client, fake_download):
    call = _mcp(client, _sign_in(client)["access_token"])
    assert "error" in _tool(call, "pick_video", video_id="bilibili:nope")
    picked = _tool(call, "pick_video", video_id="bilibili:BV1aa")
    assert picked["download"]["status"] in ("downloading", "ready") and picked["video"]["picked"] is True
    out = _wait_ready(call, "bilibili:BV1aa")
    assert out["status"] == "ready", out
    assert fake_download == ["https://www.bilibili.com/video/BV1aa"]
    assert out["file"]["name"] == "BiliBili_BV1aa.mp4" and out["subtitles"][0]["name"] == "subtitles.ai-zh.srt"
    link = urlsplit(out["file"]["url"])
    assert f"{link.scheme}://{link.netloc}" == BASE and link.path.startswith("/dl/")
    r = client.get(link.path)
    assert r.status_code == 200 and r.content == b"\x00" * 2048
    assert "attachment" in r.headers["content-disposition"] and "authorization" not in r.request.headers
    assert client.get(urlsplit(out["subtitles"][0]["url"]).path).text.endswith("你好\n")
    # picking again does not download again
    _tool(call, "pick_video", video_id="bilibili:BV1aa")
    assert len(fake_download) == 1
    assert [v["id"] for v in _tool(call, "list_picked")["videos"]] == ["bilibili:BV1aa"]


def test_failed_download_says_why(client, monkeypatch):
    def broken(*a, **k):
        raise RuntimeError("HTTP Error 412: Precondition Failed")

    monkeypatch.setattr(connector.search, "download", broken)
    call = _mcp(client, _sign_in(client)["access_token"])
    _tool(call, "pick_video", video_id="bilibili:BV1aa")
    out = _wait_ready(call, "bilibili:BV1aa")
    assert out["status"] == "failed" and "412" in out["error"] and "file" not in out


def test_links_tampered_expired_or_outside_are_refused(on, monkeypatch):
    links = connector.Links(TOKEN)
    d = connector.folder("bilibili:BV1aa")
    d.mkdir(parents=True, exist_ok=True)
    f = d / "v.mp4"
    f.write_bytes(b"x")
    tok = links.sign(f).rsplit("/dl/", 1)[1]
    assert links.resolve(tok) == f.resolve()
    payload, sig = tok.split(".")
    assert links.resolve(payload + "." + sig[:-1] + ("A" if sig[-1] != "A" else "B")) is None
    assert connector.Links("another-engine-token").resolve(tok) is None
    assert links.resolve(links.sign(f, ttl=-5).rsplit("/dl/", 1)[1]) is None

    def forged(rel: str) -> str:  # a link made with the right key but naming a file outside the connector folder
        p = connector._b64(json.dumps({"p": rel, "e": int(time.time() + 60)}).encode())
        import hashlib as h
        import hmac
        s = connector._b64(hmac.new(links._key, p.encode(), h.sha256).digest()[:20])
        return f"{p}.{s}"

    assert links.resolve(forged("../motio.sqlite3")) is None
    assert links.resolve(forged("../settings.json")) is None
    assert links.resolve(forged("")) is None


def test_link_paths_through_the_engine(client):
    assert client.get("/dl/garbage").status_code == 404
    assert client.get("/dl/").status_code == 404


# ---------- app: pick from a card or a Scan row ----------
def test_app_pick_unpick_and_scan_row(client):
    head = {"authorization": f"Bearer {TOKEN}"}
    assert client.post("/api/clips/bilibili:BV1aa/pick", headers=head).json()["picked_at"]
    assert [c["id"] for c in db.list_picked_clips()] == ["bilibili:BV1aa"]
    assert client.delete("/api/clips/bilibili:BV1aa/pick", headers=head).json()["picked_at"] is None
    row = {"id": "douyin:7", "site": "douyin", "url": "https://www.douyin.com/video/7", "title": "扫描"}
    assert client.post("/api/clips/douyin:7/pick", headers=head).status_code == 404
    assert client.post("/api/clips/douyin:7/pick", headers=head, json={"row": {**row, "url": "file:///etc"}}) \
        .status_code == 404
    r = client.post("/api/clips/douyin:7/pick", headers=head, json={"row": row})
    assert r.status_code == 200 and r.json()["status"] == "old" and r.json()["picked_at"]


# ---------- settings ----------
def test_settings_check_url_and_password():
    with pytest.raises(ValueError):
        settings.update({"CONNECTOR_URL": "http://motio.example.com"})  # not https
    with pytest.raises(ValueError):
        settings.update({"CONNECTOR_URL": "https://motio.example.com/mcp"})  # the server address, not /mcp
    with pytest.raises(ValueError):
        settings.update({"CONNECTOR_PASSWORD": "short"})
    out = settings.update({"CONNECTOR_URL": "https://motio.example.com", "CONNECTOR_PASSWORD": "long enough pass"})
    assert out["CONNECTOR_PASSWORD"]["secret"] and out["CONNECTOR_PASSWORD"]["value"].startswith("••••")
    assert out["CONNECTOR_URL"]["value"] == "https://motio.example.com"


# ---------- idea card, states and done ----------
def test_idea_card_note_lang_taken_and_done(client, fake_download, monkeypatch):
    sent = []
    monkeypatch.setattr(connector.notify, "enabled", lambda: True)
    monkeypatch.setattr(connector.notify, "send", sent.append)
    call = _mcp(client, _sign_in(client)["access_token"])
    assert "error" in _tool(call, "get_idea", video_id="bilibili:BV1aa")  # not picked yet
    assert "error" in _tool(call, "pick_video", video_id="bilibili:BV1aa", lang="es")
    picked = _tool(call, "pick_video", video_id="bilibili:BV1aa", note="giữ đoạn đầu", lang="fr")
    assert picked["video"]["pick"] == {**picked["video"]["pick"], "state": "waiting", "note": "giữ đoạn đầu",
                                       "lang": "fr"}
    assert [v["id"] for v in _tool(call, "list_picked", state="waiting")["videos"]] == ["bilibili:BV1aa"]
    _wait_ready(call, "bilibili:BV1aa")
    idea = _tool(call, "get_idea", video_id="bilibili:BV1aa")
    assert idea["subtitles"] == [{"lang": "ai-zh", "text": "你好"}]
    assert idea["video"]["pick"]["state"] == "taken" and idea["video"]["hot"] is not None
    out = _tool(call, "list_picked")
    assert out["counts"] == {"waiting": 0, "taken": 1, "done": 0}
    assert "error" in _tool(call, "mark_done", video_id="bilibili:BV1aa", url="javascript:alert(1)")
    done = _tool(call, "mark_done", video_id="bilibili:BV1aa", url="https://www.tiktok.com/@me/video/1")
    assert done["video"]["pick"]["state"] == "done"
    assert done["video"]["pick"]["done_url"] == "https://www.tiktok.com/@me/video/1"
    assert len(sent) == 1 and "https://www.tiktok.com/@me/video/1" in sent[0] and "为什么凌晨3点没有高铁" in sent[0]
    head = {"authorization": f"Bearer {TOKEN}"}
    assert client.get("/api/picked?state=done", headers=head).json()["videos"][0]["done_url"].startswith("https://")
    assert client.get("/api/picked?state=bad", headers=head).status_code == 400
    # unpicking forgets the pick
    client.delete("/api/clips/bilibili:BV1aa/pick", headers=head)
    c = db.get_clip("bilibili:BV1aa")
    assert c["pick_note"] is None and c["done_at"] is None and c["pick_state"] is None


def test_app_pick_with_note_and_language(client):
    head = {"authorization": f"Bearer {TOKEN}"}
    assert client.post("/api/clips/bilibili:BV1aa/pick", headers=head, json={"lang": "xx"}).status_code == 400
    body = {"note": " góc nhìn Pháp ", "lang": "de"}
    c = client.post("/api/clips/bilibili:BV1aa/pick", headers=head, json=body).json()
    assert c["pick_note"] == "góc nhìn Pháp" and c["target_lang"] == "de" and c["pick_state"] == "waiting"
    c = client.post("/api/clips/bilibili:BV1aa/pick", headers=head).json()  # again: the note stays
    assert c["pick_note"] == "góc nhìn Pháp" and c["target_lang"] == "de"


def test_trending_lists_are_listed_apart(client):
    call = _mcp(client, _sign_in(client)["access_token"])
    old = db.find_watch("bilibili", "bilibili:popular")  # an earlier test's starter set may follow it already
    wid = old["id"] if old else db.add_watch("trending", "bilibili", "bilibili:popular", "Popular")
    db.insert_clips([{"id": "bilibili:BV1hot", "watch_id": wid, "site": "bilibili", "url": "https://b/1",
                      "title": "热门", "views": 500000, "likes": 40000, "pubdate": time.time() - 7200,
                      "category": "生活", "rank": 1, "status": "old"}])
    trend = _tool(call, "list_trending")["videos"]
    assert [v["id"] for v in trend] == ["bilibili:BV1hot"] and trend[0]["topic"] == "生活" and trend[0]["rank"] == 1
    assert "bilibili:BV1hot" not in [v["id"] for v in _tool(call, "list_new_videos")["videos"]]
    assert _tool(call, "list_new_videos", min_hot=101)["videos"] == []
    db.delete_watch(wid)  # other tests follow bilibili:popular themselves


def test_new_videos_by_title_language(client):
    call = _mcp(client, _sign_in(client)["access_token"])
    wid = db.add_watch("channel", "youtube", "https://www.youtube.com/@langtest", "Lang test")
    now = time.time()
    db.insert_clips([{"id": "youtube:vi1", "watch_id": wid, "site": "youtube", "url": "https://y/vi1",
                      "title": "Món ăn đường phố Sài Gòn", "views": 900, "pubdate": now - 3600, "status": "new"},
                     {"id": "youtube:fr1", "watch_id": wid, "site": "youtube", "url": "https://y/fr1",
                      "title": "Recette facile pour les enfants", "views": 900, "pubdate": now - 3600,
                      "status": "new"}])
    vi = _tool(call, "list_new_videos", source_id=wid, language="vi")["videos"]
    assert [v["id"] for v in vi] == ["youtube:vi1"] and vi[0]["language"] == "vi"
    both = _tool(call, "list_new_videos", source_id=wid)["videos"]
    assert {v["language"] for v in both} == {"vi", "fr"}
    db.delete_watch(wid)


def test_transcript_of_srt_vtt_and_ass(tmp_path):
    srt = tmp_path / "a.zh.srt"
    srt.write_text("1\n00:00:00,000 --> 00:00:01,000\n<i>你好</i>\n\n2\n00:00:01,000 --> 00:00:02,000\n你好\n\n"
                   "3\n00:00:02,000 --> 00:00:03,000\n世界\n", encoding="utf-8")
    assert connector.transcript(srt) == "你好\n世界"
    vtt = tmp_path / "b.vi_VN.vtt"
    vtt.write_text("WEBVTT\nKind: captions\n\n00:00.000 --> 00:01.000\nxin chào\n", encoding="utf-8")
    assert connector.transcript(vtt) == "xin chào"
    ass = tmp_path / "c.ass"
    ass.write_text("[Events]\nDialogue: 0,0:00:00.00,0:00:01.00,Default,,0,0,0,,{\\an8}dòng một\\Ndòng hai\n",
                   encoding="utf-8")
    assert connector.transcript(ass) == "dòng một dòng hai"
    assert connector._sub_lang("subtitles.ai-zh.srt") == "ai-zh"


def test_dubbed_films_and_parts_are_handed_over_by_link(client):
    from motio import dub
    did = dub.create("https://www.bilibili.com/video/BV1dub")
    (dub.folder(did) / "parts").mkdir(parents=True, exist_ok=True)
    (dub.folder(did) / "film.mp4").write_bytes(b"film" * 512)
    (dub.folder(did) / "film.fr.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nSalut\n", encoding="utf-8",
                                                newline="")  # the same bytes on Windows
    (dub.folder(did) / "parts" / "part-a1.mp4").write_bytes(b"part" * 256)
    dub.update(did, status="done", title="Le repas", meta={
        "film": f"dubs/{did}/film.mp4", "srt": f"dubs/{did}/film.fr.srt", "length": 300.0, "lines": 80,
        "parts": [{"id": "a1", "start": 0, "end": 75, "format": "tall", "title": "Début", "status": "done",
                   "file": f"dubs/{did}/parts/part-a1.mp4"},
                  {"id": "b2", "start": 75, "end": 150, "format": "wide", "title": ""}]})
    call = _mcp(client, _sign_in(client)["access_token"])
    listed = _tool(call, "list_dubs")["dubs"]
    card = next(x for x in listed if x["id"] == did)
    assert card["title"] == "Le repas" and [p["ready"] for p in card["parts"]] == [True, False]
    assert "error" in _tool(call, "get_dub", dub_id=999999)
    out = _tool(call, "get_dub", dub_id=did)
    r = client.get(urlsplit(out["film"]["url"]).path)
    assert r.status_code == 200 and r.content == b"film" * 512
    assert client.get(urlsplit(out["film"]["subtitles_fr"]).path).text.endswith("Salut\n")
    assert client.get(urlsplit(out["parts"][0]["url"]).path).content == b"part" * 256
    assert "url" not in out["parts"][1] and out["parts"][0]["subtitles_fr"] is None
    # a new render (a new file) is handed over again, not the old one
    new = dub.folder(did) / "film.part.mp4"
    new.write_bytes(b"new!" * 100)
    new.replace(dub.folder(did) / "film.mp4")
    out = _tool(call, "get_dub", dub_id=did)
    assert client.get(urlsplit(out["film"]["url"]).path).content == b"new!" * 100
    dub.delete(did)
    assert not connector.dub_folder(did).exists()
