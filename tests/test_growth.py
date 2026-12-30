import time

import httpx
import pytest
from fastapi.testclient import TestClient

from motio import api, db, google_trends, growth, market, settings, topics, youtube_api

TOKEN = "t"
H = {"Authorization": f"Bearer {TOKEN}"}
HOUR = 3600


def _row(cid: str, views: int, **kw) -> dict:
    return {"id": cid, "site": cid.split(":")[0], "url": f"https://example.com/{cid}", "title": kw.pop("title", cid),
            "uploader": "u", "views": views, **kw}


def _wipe():
    with db.conn() as c:
        for t in ("clip", "clip_views", "channel_base", "market", "market_rank"):
            c.execute(f"DELETE FROM {t}")
    google_trends._cache.clear()


@pytest.fixture(autouse=True)
def clean():
    _wipe()
    yield
    _wipe()


def _save_at(monkeypatch, at: float, key: str, rows: list[dict]) -> None:
    monkeypatch.setattr(db.time, "time", lambda: at)
    db.market_save(key, rows, None)


def test_views_are_kept_at_each_read_and_give_the_speed_now(monkeypatch):
    t0 = 1_800_000_000.0
    pub = t0 - 20 * HOUR
    _save_at(monkeypatch, t0, "bilibili:popular", [_row("bilibili:a", 20_000, pubdate=pub)])
    _save_at(monkeypatch, t0 + 60, "bilibili:popular", [_row("bilibili:a", 20_100, pubdate=pub)])  # too soon: replaces
    assert db.views_history(["bilibili:a"])["bilibili:a"] == [(t0 + 60, 20_100)]
    _save_at(monkeypatch, t0 + 60 + 2 * HOUR, "bilibili:popular", [_row("bilibili:a", 30_100, pubdate=pub)])
    rows = growth.annotate(db.market_clips("bilibili:popular"), now=t0 + 2 * HOUR)
    r = rows[0]
    assert r["vph_now"] == 5000.0  # 10 000 views in 2 h
    assert r["vph"] == round(30_100 / 22, 1)
    assert r["speedup"] == round(5000 / (30_100 / 22), 2) and r["speedup"] > 3


def test_a_young_video_has_no_speedup_and_one_read_no_speed_now(monkeypatch):
    t0 = 1_800_000_000.0
    _save_at(monkeypatch, t0, "k", [_row("youtube:y", 1000, pubdate=t0 - 2 * HOUR)])
    _save_at(monkeypatch, t0 + HOUR, "k", [_row("youtube:y", 5000, pubdate=t0 - 2 * HOUR)])
    r = growth.annotate(db.market_clips("k"), now=t0 + HOUR)[0]
    assert r["vph_now"] == 4000.0 and r["speedup"] is None  # 3 h old: every young video looks fast
    _save_at(monkeypatch, t0, "k2", [_row("youtube:z", 1000, pubdate=t0 - 50 * HOUR)])
    r = growth.annotate(db.market_clips("k2"), now=t0)[0]
    assert r["vph_now"] is None and r["speedup"] is None and r["vph"] == 20.0


def test_kept_counts_are_capped(monkeypatch):
    t0 = 1_800_000_000.0
    for i in range(db.VIEWS_KEPT + 5):
        _save_at(monkeypatch, t0 + i * HOUR, "k", [_row("youtube:c", 100 + i)])
    snaps = db.views_history(["youtube:c"])["youtube:c"]
    assert len(snaps) == db.VIEWS_KEPT and snaps[-1][1] == 100 + db.VIEWS_KEPT + 4


def test_outlier_from_the_channel_median_or_from_videos_seen(monkeypatch):
    now = time.time()
    db.set_channel_bases({"youtube:UC1": (2000.0, 15)})
    db.insert_clips([_row(f"tiktok:{i}", v, channel_id="tiktok:cook") for i, v in enumerate([100, 200, 300, 400, 500])])
    rows = growth.annotate([_row("youtube:x", 10_000, channel_id="youtube:UC1"),
                            _row("tiktok:x", 3000, channel_id="tiktok:cook", followers=1000),
                            _row("tiktok:y", 3000, channel_id="tiktok:new")], now)
    assert rows[0]["outlier"] == 5.0 and rows[0]["outlier_n"] == 15
    assert rows[1]["outlier"] == 10.0 and rows[1]["outlier_n"] == 5  # median of 5 seen videos = 300
    assert rows[1]["reach"] == 3.0
    assert rows[2]["outlier"] is None and rows[2]["reach"] is None  # 0 videos seen, no followers


def test_stale_channels_only_for_the_site_and_after_a_day():
    db.set_channel_bases({"youtube:fresh": (1.0, 3)})
    rows = [{"channel_id": "youtube:fresh"}, {"channel_id": "youtube:new"}, {"channel_id": "tiktok:x"}, {}]
    assert growth.stale_channels(rows, "youtube") == ["youtube:new"]
    assert growth.stale_channels(rows, "youtube", now=time.time() + 2 * growth.BASE_TTL) == ["youtube:fresh",
                                                                                            "youtube:new"]


def test_channel_medians_reads_recent_uploads_and_skips_the_newest(monkeypatch):
    now = time.time()
    old = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 10 * 86400))
    new = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 3600))
    views = {"v1": 100, "v2": 300, "v3": 200, "v4": 9_999_999}
    calls = []

    def handle(req: httpx.Request) -> httpx.Response:
        calls.append(req.url.path.rsplit("/", 1)[1])
        q = req.url.params
        if req.url.path.endswith("/channels"):
            item = {"id": "UC1", "contentDetails": {"relatedPlaylists": {"uploads": "UU1"}}}
            return httpx.Response(200, json={"items": [item]})
        if req.url.path.endswith("/playlistItems"):
            return httpx.Response(200, json={"items": [{"contentDetails": {"videoId": v}} for v in views]})
        return httpx.Response(200, json={"items": [
            {"id": v, "statistics": {"viewCount": str(views[v])}, "snippet": {"publishedAt": new if v == "v4" else old}}
            for v in q["id"].split(",")]})

    monkeypatch.setattr(youtube_api, "_transport", httpx.MockTransport(handle))
    settings.update({"YOUTUBE_API_KEY": "k"})
    assert youtube_api.channel_medians(["youtube:UC1", "tiktok:x"]) == {"youtube:UC1": (200.0, 3)}
    assert calls == ["channels", "playlistItems", "videos"]


def test_youtube_clip_keeps_channel_and_tags():
    c = youtube_api.clip({"id": "a", "snippet": {"title": "t", "channelId": "UC9", "tags": ["cuisine", "recette", 3]},
                          "statistics": {}, "contentDetails": {}})
    assert c["channel_id"] == "youtube:UC9" and c["tags"] == ["cuisine", "recette"]
    db.market_save("youtube:FR:0", [c], None)
    assert db.market_clips("youtube:FR:0")[0]["tags"] == '["cuisine", "recette"]'


def test_topics_group_by_tag_and_flag_niches():
    def v(cid, tags, vph, vph_now=None, speedup=None, outlier=None, ch=None, title=""):
        return {"id": cid, "site": cid.split(":")[0], "title": title, "tags": tags, "vph": vph, "vph_now": vph_now,
                "speedup": speedup, "outlier": outlier, "channel_id": ch or cid, "thumbnail": None}

    clips = [v("youtube:1", ["Recette"], 1000, 3000, 3.0, ch="a"),
             v("tiktok:2", None, 500, 1500, 3.0, outlier=6.0, title="Gratin facile #recette #fyp", ch="b"),
             v("youtube:3", ["foot"], 50_000, 20_000, 0.4, ch="c"),
             v("youtube:4", ["foot"], 40_000, 10_000, 0.25, ch="d"),
             v("youtube:5", ["seul"], 99_999)]
    for i in range(6, 13):  # a big topic: 7 videos, not a niche
        clips.append(v(f"youtube:{i}", ["noel"], 100, 150, 1.5))
    out = {t["tag"]: t for t in topics.rising(clips)}
    assert "seul" not in out and "fyp" not in out  # one video is no topic; #fyp says nothing
    r = out["recette"]
    assert r["videos"] == 2 and r["channels"] == 2 and r["vph_now"] == 4500 and r["speedup"] == 3.0
    assert r["beats"] == 1 and r["niche"] and r["sites"] == ["tiktok", "youtube"]
    assert sorted(r["clip_ids"]) == ["tiktok:2", "youtube:1"]
    assert out["foot"]["speedup"] == round(30_000 / 90_000, 2) and not out["foot"]["niche"]
    assert out["noel"]["videos"] == 7 and not out["noel"]["niche"]
    assert [t["tag"] for t in topics.rising(clips)][:2] == ["recette", "foot"]  # 4 500 × 3 > 30 000 × 0.33


def test_tags_of_reads_hashtags_tags_and_category():
    c = {"title": "Le meilleur #Gratin de #gratin #2026", "tags": '["Gratin", "fromage"]', "category": "#cuisine"}
    assert topics.tags_of(c) == ["gratin", "fromage", "cuisine"]


RSS = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss xmlns:ht="https://trends.google.com/trending/rss" version="2.0"><channel>
<item><title>Gratin dauphinois</title><ht:approx_traffic>20K+</ht:approx_traffic>
<pubDate>Mon, 28 Dec 2026 17:20:00 -0800</pubDate><ht:picture>https://img.example/a.jpg</ht:picture>
<ht:news_item><ht:news_item_title>La recette</ht:news_item_title><ht:news_item_url>https://news.example/a</ht:news_item_url>
<ht:news_item_source>Le Monde</ht:news_item_source></ht:news_item>
<ht:news_item><ht:news_item_title>Bad</ht:news_item_title><ht:news_item_url>javascript:alert(1)</ht:news_item_url></ht:news_item>
</item>
<item><title>snap</title><ht:approx_traffic>100+</ht:approx_traffic><pubDate>junk</pubDate></item>
<item><title>  </title></item>
</channel></rss>"""


def test_google_trends_parse():
    items = google_trends.parse(RSS)
    assert [i["term"] for i in items] == ["Gratin dauphinois", "snap"]
    a = items[0]
    assert a["traffic"] == 20_000 and a["traffic_text"] == "20K+" and a["picture"] == "https://img.example/a.jpg"
    assert a["news"] == [{"title": "La recette", "url": "https://news.example/a", "source": "Le Monde"}]
    assert a["started"] == 1_798_507_200.0
    assert items[1]["traffic"] == 100 and items[1]["started"] is None
    with pytest.raises(google_trends.TrendsError):
        google_trends.parse(b"<rss><oops")


def test_google_trends_cache_and_errors_keep_the_last_list(monkeypatch):
    answers = [httpx.Response(200, content=RSS), httpx.Response(503)]
    asked = []

    def handle(req):
        asked.append(req.url.params["geo"])
        return answers.pop(0)

    monkeypatch.setattr(google_trends, "_transport", httpx.MockTransport(handle))
    first = google_trends.searches("fr", now=1000.0)
    assert len(first["items"]) == 2 and first["error"] is None and asked == ["FR"]
    assert google_trends.searches("FR", now=1000.0 + 60)["checked_at"] == 1000.0  # cached: no read
    again = google_trends.searches("FR", now=1000.0 + google_trends.REST + 1)
    assert len(again["items"]) == 2 and "503" in again["error"]
    with pytest.raises(google_trends.TrendsError):
        google_trends.fetch("CN")


def test_rising_route(monkeypatch):
    monkeypatch.setattr(market, "start", lambda *a, **k: False)  # no background read of the other lists
    monkeypatch.setattr(google_trends, "_transport", httpx.MockTransport(lambda req: httpx.Response(200, content=RSS)))
    posted = time.time() - 3600  # TikTok's list is shown by window: its videos need a date
    db.market_save("tiktok:FR", [_row("tiktok:1", 1000, title="a #recette", pubdate=posted),
                                 _row("tiktok:2", 2000, title="b #recette", pubdate=posted)], None)
    with TestClient(api.create_app(TOKEN)) as c:
        r = c.get("/api/market/rising?country=FR", headers=H)
        assert r.status_code == 200
        body = r.json()
        assert body["country"] == "FR" and body["topics"][0]["tag"] == "recette"
        assert body["google"]["items"][0]["term"] == "Gratin dauphinois"
        cn = c.get("/api/market/rising?country=CN", headers=H).json()
        assert cn["google"] == {"items": [], "checked_at": None, "error": None}
        assert c.get("/api/market/rising?country=XX", headers=H).status_code == 400
        videos = c.get("/api/market?country=FR", headers=H).json()["lists"]
        tik = next(x for x in videos if x["key"] == "tiktok:FR")
        assert {"vph", "vph_now", "speedup", "outlier", "reach"} <= set(tik["videos"][0])


def test_a_youtube_read_fetches_channel_medians_once(monkeypatch):
    rows = [_row("youtube:a", 100, channel_id="youtube:UC1"), _row("youtube:b", 100, channel_id="youtube:UC1")]
    monkeypatch.setattr(market, "read", lambda key: rows)
    asked = []
    monkeypatch.setattr(youtube_api, "channel_medians", lambda chs: asked.append(chs) or {"youtube:UC1": (50.0, 5)})
    market.refresh("youtube:FR:0")
    market.refresh("youtube:FR:0")
    assert asked == [["youtube:UC1"]]
    assert db.channel_bases(["youtube:UC1"])["youtube:UC1"]["median"] == 50.0
