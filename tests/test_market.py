import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from motio import api, chrome, db, market, scan, settings, tiktok, youtube_api

TOKEN = "t"
H = {"Authorization": f"Bearer {TOKEN}"}


def _item(vid: str, views: int = 1000, cat: str = "26") -> dict:
    snippet = {"title": f"Video {vid}", "channelTitle": "Chef", "publishedAt": "2026-12-27T10:00:00Z"}
    return {"id": vid, "snippet": {**snippet, "categoryId": cat, "thumbnails": {"high": {"url": f"https://i.ytimg.com/{vid}.jpg"}}},
            "statistics": {"viewCount": str(views), "likeCount": "50", "commentCount": "5"},
            "contentDetails": {"duration": "PT1M2S"}}


@pytest.fixture
def youtube(monkeypatch):
    """A fake YouTube Data API: records the requests, answers mostPopular / search / videos."""
    seen: list[httpx.Request] = []

    def handle(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        q = req.url.params
        if q.get("key") != "k":
            return httpx.Response(400, json={"error": {"errors": [{"reason": "keyInvalid"}], "message": "bad key"}})
        if req.url.path.endswith("/search"):
            return httpx.Response(200, json={"items": [{"id": {"videoId": "s1"}}, {"id": {"videoId": "s2"}}]})
        if q.get("chart") == "mostPopular":
            if q.get("pageToken"):
                return httpx.Response(200, json={"items": [_item("p3")]})
            return httpx.Response(200, json={"items": [_item("p1", 5000), _item("p2")], "nextPageToken": "n"})
        return httpx.Response(200, json={"items": [_item(i) for i in q["id"].split(",")]})

    monkeypatch.setattr(youtube_api, "_transport", httpx.MockTransport(handle))
    settings.update({"YOUTUBE_API_KEY": "k"})
    return seen


def test_duration():
    assert youtube_api.seconds("PT1H2M3S") == 3723
    assert youtube_api.seconds("PT45S") == 45
    assert youtube_api.seconds("P1DT1S") == 86401
    assert youtube_api.seconds("") is None and youtube_api.seconds("PT") is None


def test_most_popular_pages_and_ranks(youtube):
    rows = youtube_api.most_popular("fr", "26", 100)
    assert [r["id"] for r in rows] == ["youtube:p1", "youtube:p2", "youtube:p3"]
    assert [r["rank"] for r in rows] == [1, 2, 3]
    first = rows[0]
    assert first["views"] == 5000 and first["likes"] == 50 and first["duration"] == 62
    assert first["category"] == "Howto & style" and first["url"] == "https://www.youtube.com/watch?v=p1"
    q = youtube[0].url.params
    assert q["regionCode"] == "FR" and q["videoCategoryId"] == "26" and q["chart"] == "mostPopular"


def test_no_key_says_where_to_add_it(youtube):
    settings.update({"YOUTUBE_API_KEY": ""})
    with pytest.raises(youtube_api.ApiError, match="Settings"):
        youtube_api.most_popular("FR")


def test_google_error_reason_without_the_key(youtube):
    settings.update({"YOUTUBE_API_KEY": "wrong"})
    with pytest.raises(youtube_api.ApiError) as e:
        youtube_api.most_popular("FR")
    assert "keyInvalid" in str(e.value) and "wrong" not in str(e.value)


def test_search_in_a_country(youtube):
    rows = youtube_api.search("recette", "FR", 20, after=time.time() - 86400, language="fr")
    assert [r["id"] for r in rows] == ["youtube:s1", "youtube:s2"]
    q = youtube[0].url.params
    assert q["regionCode"] == "FR" and q["relevanceLanguage"] == "fr" and q["order"] == "viewCount"
    assert q["publishedAfter"].endswith("Z")


def test_keys_per_country():
    assert market.keys("fr") == ["youtube:FR:0", "tiktok:FR", "facebook:reels", "bilibili:popular"]
    assert market.keys("CN") == ["bilibili:popular"]  # Douyin left the Market (owner, 2026-12-30)
    with pytest.raises(ValueError):
        market.keys("XX")
    with pytest.raises(ValueError):
        market.keys("FR", "999")


def test_save_keeps_the_rank_before():
    key = "youtube:DE:0"
    a = {"id": "youtube:m1", "site": "youtube", "url": "https://www.youtube.com/watch?v=m1", "title": "A", "views": 10}
    b = {**a, "id": "youtube:m2", "url": "https://www.youtube.com/watch?v=m2", "title": "B"}
    c = {**a, "id": "youtube:m3", "url": "https://www.youtube.com/watch?v=m3", "title": "C"}
    db.market_save(key, [{**a, "rank": 1}, {**b, "rank": 2}], None)
    assert [r["prev_rank"] for r in db.market_clips(key)] == [1, 2]  # first read: nothing moved, nothing new
    db.market_save(key, [{**b, "rank": 1, "views": 99}, {**a, "rank": 2}, {**c, "rank": 3}], None)
    rows = db.market_clips(key)
    assert [(r["id"], r["rank"], r["prev_rank"]) for r in rows] == [
        ("youtube:m2", 1, 2), ("youtube:m1", 2, 1), ("youtube:m3", 3, None)]
    assert rows[0]["views"] == 99 and rows[0]["status"] == "market"
    db.market_save(key, None, "boom")  # a failed read keeps the list
    assert len(db.market_clips(key)) == 3 and db.market_meta([key])[key]["error"] == "boom"
    db.set_clip_status("youtube:m1", "hidden")
    assert [r["id"] for r in db.market_clips(key)] == ["youtube:m2", "youtube:m3"]


def test_view_reads_stale_lists_in_the_background(monkeypatch):
    read: list[str] = []

    def fake(key):
        read.append(key)
        return [{"id": f"tiktok:{len(read)}", "site": "tiktok", "url": "https://www.tiktok.com/@a/video/1",
                 "title": key, "rank": 1, "pubdate": time.time() - 3600}]

    monkeypatch.setattr(market, "read", fake)
    first = market.view("VN")
    assert first["country"] == "VN" and [x["key"] for x in first["lists"]] == market.keys("VN")
    for _ in range(50):
        if not market.view("VN", now=time.time())["reading"]:
            break
        time.sleep(0.05)
    assert sorted(read) == sorted(market.keys("VN"))
    again = market.view("VN")  # fresh: not read again
    assert sorted(read) == sorted(market.keys("VN")) and again["lists"][1]["videos"][0]["title"] == "tiktok:VN"


def test_view_records_errors(monkeypatch):
    def broken(key):
        raise youtube_api.ApiError("no key")

    monkeypatch.setattr(market, "read", broken)
    market.refresh("youtube:US:0")
    assert db.market_meta(["youtube:US:0"])["youtube:US:0"]["error"] == "no key"


def test_api_market_and_seen(monkeypatch):
    monkeypatch.setattr(market, "start", lambda key, unless_read_after=None: False)
    with TestClient(api.create_app(TOKEN)) as c:
        opts = c.get("/api/market/options", headers=H).json()
        assert opts["countries"][0] == "FR" and opts["youtube_key"] is False and "26" in opts["youtube_categories"]
        assert c.get("/api/market?country=ZZ", headers=H).status_code == 400
        body = c.get("/api/market?country=FR", headers=H).json()
        assert [x["site"] for x in body["lists"]] == ["youtube", "tiktok", "facebook", "bilibili"]
        assert body["window"] == "24h" and [x["windowed"] for x in body["lists"]] == [False, True, False, True]
        assert c.get("/api/market?country=FR&window=2y", headers=H).status_code == 400
        db.market_save("tiktok:FR", [{"id": "tiktok:9", "site": "tiktok", "url": "https://www.tiktok.com/@a/video/9",
                                      "title": "x", "rank": 1}], None)
        assert c.post("/api/clips/tiktok:9/seen", headers=H).status_code == 200
        assert db.get_clip("tiktok:9")["seen_at"]
        assert c.post("/api/clips/nope:1/seen", headers=H).status_code == 404


def test_scan_youtube_keyword_in_a_country(youtube):
    job = scan.start("youtube", "keyword", "recette", 20, country="fr")
    for _ in range(100):
        job = scan.view(job["id"])
        if job["status"] != "running":
            break
        time.sleep(0.05)
    assert job["status"] == "done" and job["country"] == "FR"
    assert [r["id"] for r in job["rows"]] == ["youtube:s1", "youtube:s2"]
    assert any(r.url.path.endswith("/search") for r in youtube)
    assert json.dumps(job)  # the app reads it as JSON


def test_tiktok_trending_keeps_recent_videos_in_the_country_language_most_viewed_first(monkeypatch):
    pages: list[str] = []

    def page(url, script, **kw):
        pages.append(url)
        return {"href": url, "tags": ["doumbe", "merrychristmas", "bad tag", "doumbe"]}

    now = time.time()

    def card(plays, lang="fr", days=1, desc="KO"):
        return {"user": "u", "desc": desc, "t": int(now - days * 86400), "plays": plays, "lang": lang}

    pages_items = {
        "doumbe": [("u", "1" * 18, card(500)), ("u", "2" * 18, card(9000)),
                   ("u", "3" * 18, card(10**6, days=45)),  # too old
                   ("u", "8" * 18, card(10**6, days=12)),  # older than this week and a half: a hashtag's old top
                   ("u", "4" * 18, None)],  # no numbers from the page: no language, no date
        "merrychristmas": [("u", "1" * 18, card(500)),  # under two hashtags: once
                           ("u", "5" * 18, card(10**7, lang="en")),  # another language
                           ("u", "6" * 18, card(10**6, desc="#LIVEIncentiveProgram #PaidPartnership")),  # LIVE ad
                           ("u", "7" * 18, card(2000, days=0.1))],  # 2.4 h old: fewer views, growing fastest
    }
    monkeypatch.setattr(chrome, "evaluate", page)
    monkeypatch.setattr(tiktok, "tag_items", lambda tag, want: pages_items[tag])
    monkeypatch.setattr(tiktok, "video", lambda *a, **k: pytest.fail("a tag page card is enough"))
    rows = tiktok.trending_videos("fr", take=12, lang="fr")
    assert "countryCode=FR&region=FR" in pages[0] and "period=7" in pages[0] and "period=30" in pages[1]
    assert [(r["id"], r["views"], r["category"], r["rank"]) for r in rows] == [
        ("tiktok:" + "2" * 18, 9000, "#doumbe", 1), ("tiktok:" + "7" * 18, 2000, "#merrychristmas", 2),
        ("tiktok:" + "1" * 18, 500, "#doumbe", 3)]
    month = tiktok.trending_videos("fr", take=12, lang="fr", days=30)  # the Market's pool: 30 days
    assert ("tiktok:" + "8" * 18) in [r["id"] for r in month] and ("tiktok:" + "3" * 18) not in [r["id"] for r in month]
    pages_items["doumbe"] = pages_items["merrychristmas"] = [("u", "5" * 18, card(10**7, lang="en"))]
    with pytest.raises(tiktok.FeedError, match=r"\(#doumbe, #merrychristmas\) had no recent video"):
        tiktok.trending_videos("fr", lang="fr")


def test_tiktok_trending_refuses_another_countrys_list(monkeypatch):
    monkeypatch.setattr(chrome, "evaluate", lambda url, script, **kw: {
        "href": url.replace("region=DE", "region=US"), "tags": ["christmaseve"]})
    with pytest.raises(tiktok.FeedError, match="no hashtag for DE"):
        tiktok.trending_tags("DE")
    monkeypatch.setattr(chrome, "evaluate", lambda url, script, **kw: {"href": url, "tags": []})
    with pytest.raises(tiktok.FeedError, match="no hashtag for DE"):
        tiktok.trending_tags("DE")


def _row(site: str, vid: str, rank: int) -> dict:
    return {"id": f"{site}:{vid}", "site": site, "url": f"https://example.com/{vid}", "title": vid, "rank": rank}


def test_more_appends_the_next_videos_of_a_list(monkeypatch):
    """The Market's endless scroll (owner, 2026-12-29): ranks go on, nothing shows as new or moved."""
    db.market_save("youtube:FR:0", [_row("youtube", f"y{i}", i) for i in range(1, 51)], None)
    asked = []
    monkeypatch.setattr(youtube_api, "most_popular", lambda c, cat, take: asked.append(take) or
                        [_row("youtube", f"y{i}", i) for i in range(1, min(take, 120) + 1)])
    assert market.more("youtube:FR:0") == {"added": 50, "end": False}
    rows = db.market_clips("youtube:FR:0", 500)
    assert len(rows) == 100 and rows[-1]["rank"] == 100 and rows[-1]["prev_rank"] == 100 and asked == [100]
    assert market.more("youtube:FR:0") == {"added": 20, "end": True}  # the chart ends at 120

    db.market_save("bilibili:popular", [_row("bilibili", "b0", 1)], None)
    assert market.more("bilibili:popular") == {"added": 0, "end": True}  # a pool shows all of a window at once
    assert market.more("tiktok:FR") == {"added": 0, "end": True}


def test_api_market_more(monkeypatch):
    monkeypatch.setattr(market, "more", lambda key: {"added": 2, "end": False, "key": key})
    with TestClient(api.create_app(TOKEN)) as c:
        assert c.post("/api/market/more", headers=H, json={"key": "douyin:featured"}).json()["key"] == "douyin:featured"


def test_a_windowed_list_keeps_a_pool_of_30_days_and_shows_one_window():
    """Bilibili and TikTok by window (owner, 2026-12-30): the most viewed videos posted in it."""
    now = time.time()
    h = 3600

    def row(vid, views, hours):
        return {**_row("bilibili", vid, 0), "views": views, "pubdate": now - hours * h}

    first = [row("a", 900, 2), row("b", 5000, 50), row("c", 10**6, 24 * 20), row("old", 10**7, 24 * 40)]
    rows, kept = market._pool(first, [], now)
    assert [r["id"] for r in rows] == ["bilibili:c", "bilibili:b", "bilibili:a"] and not kept  # 40 days: out
    db.market_save("bilibili:popular", rows, None, kept)
    rows, kept = market._pool([row("d", 300, 1), {**row("a", 2000, 2)}], db.market_clips("bilibili:popular", 900), now)
    assert [r["id"] for r in rows] == ["bilibili:a", "bilibili:d"]  # this read, with a's new count
    assert [r["id"] for r in kept] == ["bilibili:c", "bilibili:b"]  # the last read's, not seen again: they stay
    db.market_save("bilibili:popular", rows, None, kept)
    pool = db.market_clips("bilibili:popular", 900)
    day = market.windowed(pool, "24h", now)
    assert [(v["id"], v["views"], v["rank"]) for v in day] == [("bilibili:a", 2000, 1), ("bilibili:d", 300, 2)]
    assert [v["id"] for v in market.windowed(pool, "72h", now)] == ["bilibili:b", "bilibili:a", "bilibili:d"]
    assert [v["id"] for v in market.windowed(pool, "30d", now)][0] == "bilibili:c"
    with pytest.raises(ValueError):
        market.check_window("1y")
