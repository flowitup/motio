"""Scan on one platform with Chinese keywords, scan history, Trending keywords, Saved, bulk download, Jobs, Tools."""
import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from motio import api, batch, connector, db, jobs, scan, scan_history, tiktok, tools, trending, trends, zh

TOKEN = "t"
H = {"Authorization": f"Bearer {TOKEN}"}


def _wait(job_id, saved=True):
    for _ in range(300):
        v = scan.view(job_id)
        if v["status"] != "running" and (not saved or v["status"] not in ("done", "failed") or v.get("saved")):
            return v
        time.sleep(0.02)
    raise AssertionError("scan did not finish")


def _clip(n, views=100, site="bilibili"):
    return {"id": f"{site}:BV{n:010d}", "site": site, "url": f"https://www.bilibili.com/video/BV{n:010d}",
            "title": f"视频 {n}", "uploader": "up", "views": views, "pubdate": time.time() - 3600}


@pytest.fixture
def no_claude(monkeypatch):
    asked = []

    def ask(words, lang):
        asked.append((tuple(words), lang))
        return [{"cat videos": "猫咪视频", "roblox": "罗布乐思"}.get(w, f"{w}-{lang}") for w in words]

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.setattr(zh, "_ask", ask)
    return asked


# ---------- zh ----------
def test_translate_keeps_chinese_and_asks_claude_once(no_claude):
    assert zh.translate(["cat videos", "猫"], "zh") == {"cat videos": "猫咪视频", "猫": "猫"}
    assert zh.translate(["cat videos"], "zh") == {"cat videos": "猫咪视频"}
    assert no_claude == [(("cat videos",), "zh")]  # the second time comes from the word_tr table


def test_translate_without_a_key_says_so(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(zh.TranslateError, match="Anthropic API key"):
        zh.translate(["never asked before"], "zh")


# ---------- scan ----------
def test_a_chinese_platform_scans_the_keyword_in_chinese(monkeypatch, no_claude):
    seen = []

    def read(site, mode, line, limit, offset=0):
        seen.append(line)
        return [_clip(1)] if offset == 0 else []

    monkeypatch.setattr(scan, "_read", read)
    v = _wait(scan.start("bilibili", "keyword", "roblox", 20)["id"])
    assert v["status"] == "done" and seen == ["罗布乐思"] and v["translated"] == {"roblox": "罗布乐思"}
    assert v["rows"][0]["source"] == "roblox"  # the row says what the owner typed
    seen.clear()
    v = _wait(scan.start("bilibili", "keyword", "roblox", 20, translate=False)["id"])
    assert seen == ["roblox"] and v["translated"] == {}  # the switch keeps English words as they are
    seen.clear()
    _wait(scan.start("youtube", "keyword", "roblox", 20)["id"])
    assert seen == ["roblox"]  # only Douyin and Bilibili are translated


def test_a_scan_without_a_key_searches_the_words_as_typed(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(scan, "_read", lambda *a, **k: [_clip(2)])
    v = _wait(scan.start("douyin", "keyword", "an untranslated word", 20)["id"])
    assert v["status"] == "done" and v["rows"] and v["errors"][0].startswith("Not translated")


def test_a_big_bilibili_scan_reads_batches_until_the_site_has_no_more(monkeypatch):
    calls = []

    def read(site, mode, line, limit, offset=0):
        calls.append((limit, offset))
        return [_clip(offset + i) for i in range(limit)] if offset < 250 else []

    monkeypatch.setattr(scan, "_read", read)
    v = _wait(scan.start("bilibili", "keyword", "猫", 500)["id"])
    assert calls == [(100, 0), (100, 100), (100, 200), (100, 300)] and len(v["rows"]) == 300


def test_a_tiktok_account_is_read_from_its_page(monkeypatch):
    got = []

    def account(handle, limit, watch_id=None):
        got.append((handle, limit))
        return [{**_clip(3, site="tiktok"), "id": "tiktok:1", "site": "tiktok"}]

    monkeypatch.setattr(tiktok, "account_videos", account)
    v = _wait(scan.start("tiktok", "account", "https://www.tiktok.com/@khaby.lame", 50)["id"])
    assert got == [("khaby.lame", 50)] and v["rows"][0]["id"] == "tiktok:1"


def test_scanning_again_says_which_videos_gained_views(monkeypatch):
    views = {"n": 100}
    monkeypatch.setattr(scan, "_read", lambda *a, **k: [_clip(7, views["n"]), _clip(8, 50)] if not k.get("offset")
                        and (len(a) < 5 or not a[4]) else [])
    first = _wait(scan.start("bilibili", "account", "space 123 again", 20)["id"])
    assert first["versus"] is None
    views["n"] = 700
    second = _wait(scan.start("bilibili", "account", "space 123 again", 20)["id"])
    row = next(r for r in second["rows"] if r["id"] == _clip(7)["id"])
    assert second["versus"]["run_id"] == first["id"] and row["gain"] == 600 and row["gain_h"] > 0
    runs = scan_history.runs("bilibili")
    assert [r["id"] for r in runs[:2]] == [second["id"], first["id"]]
    kept = scan_history.get(second["id"])
    assert kept["rows"][0]["gain"] is not None and kept["lines"] == ["space 123 again"]


# ---------- trends ----------
def _sites(request: httpx.Request) -> httpx.Response:
    host = request.url.host
    if host == "s.search.bilibili.com":
        return httpx.Response(200, json={"list": [{"keyword": "黎曼猜想", "heat_score": 7000},
                                                  {"keyword": "流浪地球3", "heat_score": 6000}]})
    if host == "top.baidu.com":
        return httpx.Response(200, json={"data": {"cards": [{"content": [
            {"isTop": True, "query": "置顶"}, {"query": "健身课", "hotScore": "7714564", "desc": "免费"}]}]}})
    if host == "www.toutiao.com":
        return httpx.Response(200, json={"data": [{"Title": "国补", "QueryWord": "国补 手机", "HotValue": "4128"}]})
    return httpx.Response(404)


def test_the_chinese_boards_are_read_and_keep_their_heat(monkeypatch):
    monkeypatch.setattr(trends, "_transport", httpx.MockTransport(_sites))
    trends._cache.clear()
    b = trends.view("bilibili")
    assert [(i["word"], i["heat"], i["rank"]) for i in b["items"]] == [("黎曼猜想", 7000, 1), ("流浪地球3", 6000, 2)]
    assert b["scan_site"] == "bilibili" and b["country"] == "CN"
    baidu = trends.view("baidu")
    assert [i["word"] for i in baidu["items"]] == ["健身课"] and baidu["items"][0]["note"] == "免费"
    assert baidu["scan_site"] == "douyin"
    assert trends.view("toutiao")["items"][0] == {"word": "国补 手机", "heat": 4128, "rank": 1, "vi": None}


def test_a_failed_board_keeps_the_last_good_read(monkeypatch):
    monkeypatch.setattr(trends, "_transport", httpx.MockTransport(_sites))
    trends._cache.clear()
    trends.view("bilibili", now=1000)
    monkeypatch.setattr(trends, "_transport", httpx.MockTransport(lambda r: httpx.Response(412)))
    again = trends.view("bilibili", now=1000 + trends.REST)
    assert "412" in again["error"] and len(again["items"]) == 2


def test_trending_keywords_are_translated_into_vietnamese(monkeypatch, no_claude):
    monkeypatch.setattr(trends, "_transport", httpx.MockTransport(_sites))
    trends._cache.clear()
    got = trends.translate("bilibili")
    assert got["items"][0]["vi"] == "黎曼猜想-vi"


def test_tiktok_hashtags_open_a_hashtag_scan(monkeypatch):
    monkeypatch.setattr(tiktok, "trending_tags", lambda c: ["doumbe", "jakepaul"])
    trends._cache.clear()
    v = trends.view("tiktok", "fr")
    assert [i["word"] for i in v["items"]] == ["#doumbe", "#jakepaul"]
    assert (v["country"], v["scan_site"], v["scan_mode"], v["logged_in"]) == ("FR", "tiktok", "hashtag", False)
    with pytest.raises(ValueError):
        trends.view("weibo")


# ---------- API: saved, batch, jobs, tools ----------
@pytest.fixture
def client():
    with TestClient(api.create_app(TOKEN)) as c:
        yield c


def test_save_for_later_keeps_a_scan_row_without_picking_it(client):
    row = {**_clip(41), "id": "bilibili:BV0000000041"}
    r = client.post("/api/clips/bilibili:BV0000000041/save", json={"row": row}, headers=H)
    assert r.status_code == 200 and r.json()["saved_at"] and not r.json()["picked_at"]
    assert [c["id"] for c in client.get("/api/saved", headers=H).json()][:1] == ["bilibili:BV0000000041"]
    client.delete("/api/clips/bilibili:BV0000000041/save", headers=H)
    assert "bilibili:BV0000000041" not in [c["id"] for c in client.get("/api/saved", headers=H).json()]
    assert client.post("/api/clips/nope:1/save", headers=H).status_code == 404


def test_links_become_clips_with_their_platform_and_id():
    assert batch.clip_of("https://www.youtube.com/watch?v=jNQXAC9IVRw")["id"] == "youtube:jNQXAC9IVRw"
    assert batch.clip_of("https://www.bilibili.com/video/BV1GJ411x7h7/")["id"] == "bilibili:BV1GJ411x7h7"
    assert batch.clip_of("https://www.douyin.com/video/7300000000000000001")["id"] == "douyin:7300000000000000001"
    assert batch.clip_of("https://www.tiktok.com/@a/video/7300000000000000002")["site"] == "tiktok"
    assert batch.clip_of("https://example.com/a.mp4")["id"].startswith("web:u")
    assert batch.links("https://a.com/1, https://a.com/1\nnot a link https://b.com/2") == [
        "https://a.com/1", "https://b.com/2"]
    assert batch.clean_name('my/batch: "one"') == "my-batch- -one"


def test_a_bulk_download_queues_every_video_under_its_batch(client, monkeypatch):
    asked = []
    monkeypatch.setattr(connector, "start_download",
                        lambda cid, submit, name="": asked.append((cid, name)) or {"status": "downloading"})
    r = client.post("/api/batch", json={"links": "https://www.youtube.com/watch?v=jNQXAC9IVRw\nhttps://b23.tv/x",
                                        "rows": [_clip(51)], "name": "Mèo tuần 1"}, headers=H)
    assert r.status_code == 202, r.text
    assert r.json()["count"] == 3 and {n for _, n in asked} == {"Mèo tuần 1"}
    assert db.get_clip("youtube:jNQXAC9IVRw")["status"] == "old"  # not shown in the Feed
    assert client.post("/api/batch", json={"links": "nothing"}, headers=H).status_code == 400


def test_jobs_list_downloads_dubs_and_scans(client):
    cid = "youtube:jobsjobsjob"
    connector._write_state(cid, {"status": "failed", "at": time.time(), "error": "HTTP 403", "cid": cid,
                                 "batch": "B1", "title": "a video"})
    d = connector.folder("youtube:readyreadyre")
    connector._write_state("youtube:readyreadyre", {"status": "ready", "at": time.time(), "cid": "youtube:readyreadyre",
                                                    "video": "video/a.mp4", "title": "ok",
                                                    "drive": {"status": "copied", "folder": "x", "link": "https://d"}})
    assert d.is_dir()
    got = client.get("/api/jobs", headers=H).json()
    mine = {(j["kind"], j["id"]): j for j in got["jobs"]}
    assert mine[("download", cid)]["status"] == "failed" and mine[("download", cid)]["retry"]
    assert mine[("download", cid)]["batch"] == "B1"
    assert mine[("drive", "youtube:readyreadyre")]["status"] == "done"
    assert got["counts"]["total"] == len(jobs.collect()["jobs"]) or got["counts"]["total"] >= 2
    failed = client.get("/api/jobs?status=failed", headers=H).json()["jobs"]
    assert all(j["status"] == "failed" for j in failed)


def test_tools_check_names_every_tool(client, monkeypatch):
    monkeypatch.setattr(tools, "whisper_ready", lambda: False)
    got = client.get("/api/tools", headers=H).json()
    assert {"ffmpeg", "ffprobe", "js_runtime", "chrome", "whisper", "separation", "gpu", "download"} <= set(got)
    assert got["whisper"]["ok"] is False and got["separation"]["model"].endswith(".onnx")


def test_scan_history_api_opens_a_run_and_scans_it_again(client, monkeypatch):
    monkeypatch.setattr(scan, "_read", lambda *a, **k: [_clip(61)])
    first = _wait(scan.start("youtube", "keyword", "history api", 20)["id"])
    runs = client.get("/api/scan/history?site=youtube", headers=H).json()
    assert runs["counts"]["youtube"] >= 1 and runs["runs"][0]["id"] == first["id"]
    opened = client.get(f"/api/scan/history/{first['id']}", headers=H).json()
    assert opened["rows"][0]["id"] == _clip(61)["id"] and json.dumps(opened)
    again = client.post(f"/api/scan/history/{first['id']}/again", headers=H)
    assert again.status_code == 202 and _wait(again.json()["id"])["versus"]["run_id"] == first["id"]
    assert client.get("/api/scan/history/nope", headers=H).status_code == 404


# ---------- fixes from the test on the owner's PC (2026-12-29) ----------
def test_bilibili_pages_on_while_the_site_gives_hits_even_if_most_are_dropped(monkeypatch):
    calls = []

    def read(site, mode, line, limit, offset=0):
        calls.append(offset)
        out = trending.Batch(_clip(offset + i) for i in range(23))  # 100 hits, 23 usable
        out.hits = limit if offset < 300 else 0
        return out

    monkeypatch.setattr(scan, "_read", read)
    v = _wait(scan.start("bilibili", "keyword", "猫", 200)["id"])
    assert calls == [0, 100, 200, 300] and len(v["rows"]) == 92 and v["next"] == 400
    calls.clear()
    v = _wait(scan.start("bilibili", "keyword", "狗", 1000)["id"])
    assert calls == [0, 100, 200, 300] and v["status"] == "done"


def test_a_bilibili_scan_reads_on_until_it_has_the_count_asked_up_to_five_times_it(monkeypatch):
    calls = []

    def read(site, mode, line, limit, offset=0):
        calls.append(offset)
        out = trending.Batch(_clip(offset + i) for i in range(min(23, limit)))
        out.hits = limit
        return out

    monkeypatch.setattr(scan, "_read", read)
    v = _wait(scan.start("bilibili", "keyword", "猫", 50)["id"])
    assert calls == [0, 50, 77] and len(v["rows"]) == 50  # 23 + 23 kept, then the 4 still missing
    calls.clear()
    v = _wait(scan.start("bilibili", "keyword", "狗", 500)["id"])
    assert calls == list(range(0, 1000, 100)) and v["next"] == 1000 and not v["more"]


def test_tiktok_presses_view_more_only_with_a_login(monkeypatch):
    from motio import chrome, search
    seen = []

    def evaluate(url, script, **kw):
        seen.append(("SIGNED && " in script, "for (let i = 0; true &&" in script))
        return {"tags": ["doumbe"], "href": url}

    monkeypatch.setattr(chrome, "evaluate", evaluate)
    monkeypatch.setattr(search, "site_cookies", lambda d: {})
    assert tiktok.trending_tags("fr") == ["doumbe"]
    monkeypatch.setattr(search, "site_cookies", lambda d: {"sessionid_ads": "x"})
    tiktok.trending_tags("fr")
    assert seen == [(False, False), (False, True)]
    assert tiktok.signed_in({"sid_tt": "1"}) and not tiktok.signed_in({"tt_csrf": "1"}) and not tiktok.signed_in(None)


def test_a_bulk_download_takes_the_videos_own_title(monkeypatch, tmp_path):
    from motio import search
    row = batch.clip_of("https://www.bilibili.com/video/BV1R3STzQEhZ")
    db.insert_clips([row])
    out = tmp_path / "v.mp4"
    out.write_bytes(b"x")
    monkeypatch.setattr(search, "download", lambda url, d, cookies=True: {"path": str(out), "title": "猫的一天",
                                                                         "uploader": "up主", "duration": 61})
    monkeypatch.setattr(connector, "_subtitles", lambda url, d: [])
    monkeypatch.setattr(connector, "folder", lambda cid: tmp_path)
    monkeypatch.setattr(connector.drive, "enabled", lambda: False)
    connector._download(row["id"])
    c = db.get_clip(row["id"])
    assert (c["title"], c["uploader"], c["duration"]) == ("猫的一天", "up主", 61)
    db.fill_clip(row["id"], "other", None, None)  # a known title stays
    assert db.get_clip(row["id"])["title"] == "猫的一天"


def test_a_failed_scan_shows_in_history_and_jobs_and_a_kept_scan_reopens(client, monkeypatch):
    def read(site, mode, line, limit, offset=0):
        raise RuntimeError("Douyin no longer shows a visitor search results")

    monkeypatch.setattr(scan, "_read", read)
    v = _wait(scan.start("douyin", "keyword", "funny cat", 50, translate=False)["id"])
    assert v["status"] == "failed"
    assert any(r["id"] == v["id"] and r["status"] == "failed" for r in scan_history.runs("douyin"))
    assert any(j["id"] == v["id"] and j["status"] == "failed" for j in jobs.collect("scan")["jobs"])
    with scan._lock:
        scan._jobs.pop(v["id"])  # as after a restart of the engine
    got = client.get(f"/api/scan/{v['id']}", headers=H)
    assert got.status_code == 200 and got.json()["status"] == "failed"
    assert client.get("/api/scan/nope", headers=H).status_code == 404


def test_a_bilibili_keyword_can_search_the_last_30_days(monkeypatch, no_claude):
    asked = []
    monkeypatch.setattr(scan.trending, "search_tag", lambda word, offset, take, days: asked.append(days) or [])
    _wait(scan.start("bilibili", "keyword", "猫", 50, translate=False, window=30)["id"])
    _wait(scan.start("bilibili", "keyword", "狗", 50, translate=False)["id"])
    assert asked == [30, 7]
    assert next(p for p in scan.options()["platforms"] if p["site"] == "bilibili")["windows"] == [7, 30]
    with pytest.raises(ValueError):
        scan.start("bilibili", "keyword", "猫", 50, window=14)


def test_bilibili_search_asks_for_the_chosen_window(monkeypatch):
    sent = {}
    monkeypatch.setattr(trending, "_signed", lambda client, q: q)
    monkeypatch.setattr(trending, "_get", lambda client, path, q: sent.update(q) or {"result": []})
    trending._search(None, "猫", days=30)
    assert sent["pubtime_end_s"] - sent["pubtime_begin_s"] == 30 * 86400


def test_bilibili_scans_take_turns_and_say_when_bilibili_refused_videos(monkeypatch):
    """QA 2026-12-29: "猫" alone gave 197 videos, beside two other Bilibili scans 51, and no error."""
    import threading
    gate, inside, most = threading.Event(), [], []

    def read(site, mode, line, limit, offset=0):
        inside.append(line)
        most.append(len(inside))
        if line == "猫":
            gate.wait(5)
        inside.remove(line)
        out = trending.Batch([_clip(1 if line == "猫" else 2)])
        out.hits, out.blocked = 1, (3 if line == "狗" else 0)
        return out

    monkeypatch.setattr(scan, "_read", read)
    first = scan.start("bilibili", "keyword", "猫", 20, translate=False)["id"]
    for _ in range(200):
        if inside:
            break
        time.sleep(0.01)
    second = scan.start("bilibili", "keyword", "狗", 20, translate=False)["id"]
    for _ in range(200):
        if "Waiting for the other Bilibili scan" in (scan.view(second)["message"] or ""):
            break
        time.sleep(0.01)
    assert "Waiting for the other Bilibili scan" in scan.view(second)["message"]
    gate.set()
    a, b = _wait(first), _wait(second)
    assert max(most) == 1  # never two at once
    assert a["status"] == b["status"] == "done" and not a["errors"]
    assert b["errors"] == ["狗: Bilibili refused 3 videos for too many requests: scan again in a few minutes"]


def test_a_waiting_bilibili_scan_can_be_stopped(monkeypatch):
    import threading
    gate = threading.Event()
    monkeypatch.setattr(scan, "_read", lambda *a, **k: gate.wait(5) and [])
    first = scan.start("bilibili", "keyword", "猫", 20, translate=False)["id"]
    time.sleep(0.05)
    second = scan.start("bilibili", "keyword", "狗", 20, translate=False)["id"]
    time.sleep(0.05)
    assert scan.stop(second)["status"] == "stopped"
    gate.set()
    assert _wait(first)["status"] == "done"
    time.sleep(1.2)
    assert not scan._bilibili_turn.busy()


def test_bilibili_scans_read_in_the_order_they_were_started(monkeypatch):
    """PC test 2026-12-30: the third scan read before the second."""
    import threading
    gate, order = threading.Event(), []

    def read(site, mode, line, limit, offset=0):
        order.append(line)
        if line == "猫":
            gate.wait(5)
        return []

    def waiting(job):
        for _ in range(300):
            if "Waiting for the other Bilibili scan" in (scan.view(job)["message"] or ""):
                return
            time.sleep(0.01)

    monkeypatch.setattr(scan, "_read", read)
    jobs = [scan.start("bilibili", "keyword", "猫", 20, translate=False)["id"]]
    for _ in range(200):
        if order:
            break
        time.sleep(0.01)
    for word in ("狗", "鱼", "鸟"):
        jobs.append(scan.start("bilibili", "keyword", word, 20, translate=False)["id"])
        waiting(jobs[-1])
    gate.set()
    for job in jobs:
        _wait(job)
    assert order == ["猫", "狗", "鱼", "鸟"]


def test_a_window_lists_every_word_seen_in_it(monkeypatch):
    """24 h … 30 days (owner, 2026-12-30): Motio remembers each read, as no board gives a visitor its past."""
    words = {"now": [{"keyword": "黎曼猜想", "heat_score": 7000}, {"keyword": "流浪地球3", "heat_score": 6000}]}
    monkeypatch.setattr(trends, "_transport", httpx.MockTransport(
        lambda r: httpx.Response(200, json={"list": words["now"]})))
    trends._cache.clear()
    with db.conn() as c:
        c.execute("DELETE FROM trend_word")
    day = 86400
    trends.view("bilibili", now=100 * day - 10 * day)  # ten days ago
    words["now"] = [{"keyword": "跨年", "heat_score": 9000}, {"keyword": "黎曼猜想", "heat_score": 5000}]
    trends.view("bilibili", now=100 * day - 2 * day)  # two days ago
    words["now"] = [{"keyword": "元旦", "heat_score": 100}]
    now = trends.view("bilibili", now=100 * day)
    assert [i["word"] for i in now["items"]] == ["元旦"] and now["window"] == "now"
    assert now["since"] == 90 * day
    day1 = trends.view("bilibili", now=100 * day, window="24h")
    assert [i["word"] for i in day1["items"]] == ["元旦"]
    week = trends.view("bilibili", now=100 * day, window="7d")
    assert [(i["word"], i["heat"], i["rank"]) for i in week["items"]] == [
        ("跨年", 9000, 1), ("黎曼猜想", 7000, 2), ("元旦", 100, 3)]  # its best heat, hottest first
    assert week["items"][1]["first_at"] == 90 * day and week["items"][1]["reads"] == 2
    month = trends.view("bilibili", now=100 * day, window="30d")
    assert {i["word"] for i in month["items"]} == {"跨年", "黎曼猜想", "流浪地球3", "元旦"}
    with pytest.raises(ValueError):
        trends.view("bilibili", window="1y")


def test_keep_reading_fills_the_china_boards(monkeypatch):
    read = []
    monkeypatch.setattr(trends, "_read", lambda board, country: read.append(board) or [
        {"word": f"{board}词", "heat": 1, "rank": 1}])
    trends._cache.clear()
    with db.conn() as c:
        c.execute("DELETE FROM trend_word")
    trends.keep_reading(now=5000)
    assert read == list(trends.HISTORY_BOARDS)
    trends.keep_reading(now=5000 + 60)  # fresh: not read again
    assert read == list(trends.HISTORY_BOARDS)
    assert db.trend_words("douyin", "CN", 0)[0]["word"] == "douyin词"
