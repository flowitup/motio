"""TikTok accounts and Facebook search keywords as followed sources, with yt-dlp and the browser faked."""
import time

import pytest

from motio import chrome, db, facebook, scan, watch

TT = "https://www.tiktok.com/@cook.daily"


class FakeYDL:
    pages: dict = {}

    def __init__(self, opts):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def extract_info(self, url, download=False, process=True):
        r = FakeYDL.pages[url]
        if isinstance(r, Exception):
            raise r
        return r


def _tt(ids):
    return [{"id": i, "ie_key": "TikTok", "url": f"{TT}/video/{i}", "title": f"Clip {i}", "view_count": 5000,
             "like_count": 300, "comment_count": 12, "timestamp": 1_790_000_000, "duration": 31,
             "thumbnails": [{"id": "cover", "url": f"https://p16.example/{i}.jpg"},
                            {"id": "dynamicCover", "url": f"https://p16.example/{i}.gif"}]} for i in ids]


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    with db.conn() as c:
        c.execute("DELETE FROM clip")
        c.execute("DELETE FROM watch")
    FakeYDL.pages = {}
    monkeypatch.setattr(watch, "YoutubeDL", FakeYDL)
    monkeypatch.setattr(facebook, "YoutubeDL", FakeYDL)
    monkeypatch.setattr(watch, "_feed_dates", lambda w, info: {})


@pytest.mark.parametrize("text,site,kind,target", [
    ("https://www.tiktok.com/@cook.daily?lang=fr", "youtube", "channel", TT),
    ("@cook.daily", "tiktok", "channel", TT),
    ("cook.daily", "tiktok", "channel", TT),
    ("https://www.facebook.com/watch/search/?q=n%E1%BA%A5u%20%C4%83n", "youtube", "search", "nấu ăn"),
    ("  mẹo   nấu ăn ", "facebook", "search", "mẹo nấu ăn"),
])
def test_classify(text, site, kind, target):
    w = watch.classify(text, site)
    assert (w["kind"], w["target"]) == (kind, target)
    assert w["site"] in ("tiktok", "facebook")


@pytest.mark.parametrize("text,site,says", [
    ("https://www.tiktok.com/@cook.daily/video/7300000000000000001", "youtube", "single video"),
    ("https://www.facebook.com/reel/2140518443517872", "youtube", "single video"),
    ("https://www.facebook.com/somepage", "youtube", "needs a login"),
    ("street food", "tiktok", "Search works only"),
])
def test_classify_rejects(text, site, says):
    with pytest.raises(ValueError, match=says):
        watch.classify(text, site)


def test_a_tiktok_account_lists_its_videos_with_numbers_and_cover():
    wid = watch.add(TT)
    FakeYDL.pages[TT] = {"title": "cook.daily", "uploader": None, "channel": None,
                         "entries": _tt([f"73{n:017d}" for n in range(12)])}
    r = watch.check(db.get_watch(wid))
    assert r["error"] is None and len(r["new"]) == watch.FIRST_TAKE
    clip = db.get_clip(r["new"][0])
    assert clip["site"] == "tiktok" and clip["url"] == f"{TT}/video/{clip['id'].partition(':')[2]}"
    assert clip["views"] == 5000 and clip["likes"] == 300 and clip["comments"] == 12
    assert clip["thumbnail"].endswith(".jpg") and clip["uploader"] == "@cook.daily"
    assert db.get_watch(wid)["name"] == "@cook.daily"


def test_facebook_titles_lose_their_counts_head_and_author_tail():
    title, likes = facebook.clean_title("2.8M views · 31K reactions | #comngon #amthuc | Duy Nấu Ăn", "Duy Nấu Ăn")
    assert (title, likes) == ("#comngon #amthuc", 31000)
    assert facebook.clean_title("Plain title", None) == ("Plain title", None)
    assert facebook.clean_title("17K reactions · 1.1K shares | Thịt kho tiêu #nauan | Út Thân", "Út Thân") == (
        "Thịt kho tiêu #nauan", 17000)
    assert facebook.clean_title("3 món ngon | Bếp", "Bếp") == ("3 món ngon", None)


def _fb_video(vid, views=1000):
    return {"id": vid, "title": f"{views} views · 1.2K reactions | Món {vid} | Bếp Nhà", "uploader": "Bếp Nhà",
            "view_count": views, "timestamp": 1_790_000_000, "duration": 40.5, "thumbnail": "https://scontent/x.jpg"}


def test_facebook_search_reads_ids_from_the_page_then_each_video(monkeypatch):
    asked = []
    monkeypatch.setattr(chrome, "evaluate", lambda url, script, timeout=60: asked.append(url) or {
        "ids": ["111111111", "222222222", "nope", "333333333"]})
    FakeYDL.pages = {facebook.WATCH + "111111111": _fb_video("111111111", 9000),
                     facebook.WATCH + "222222222": RuntimeError("removed"),
                     facebook.WATCH + "333333333": _fb_video("333333333")}
    rows = facebook.search_videos("nấu ăn", 10, watch_id=7)
    assert asked == [facebook.SEARCH_PAGE + "n%E1%BA%A5u%20%C4%83n"]
    assert [r["id"] for r in rows] == ["facebook:111111111", "facebook:333333333"]
    assert rows[0] == {**rows[0], "site": "facebook", "watch_id": 7, "title": "Món 111111111",
                            "uploader": "Bếp Nhà", "views": 9000, "likes": 1200,
                            "url": "https://www.facebook.com/watch/?v=111111111"}


def test_facebook_search_errors_are_clear(monkeypatch):
    monkeypatch.setattr(chrome, "evaluate", lambda *a, **k: {"ids": [], "title": "Log in"})
    with pytest.raises(facebook.FeedError, match="no video"):
        facebook.video_ids("x")

    def missing(*a, **k):
        raise chrome.Missing("no chrome")
    monkeypatch.setattr(chrome, "evaluate", missing)
    with pytest.raises(facebook.FeedError, match="Chrome"):
        facebook.video_ids("x")


def test_a_facebook_keyword_is_followed_and_rests_three_hours_on_scheduled_rounds(monkeypatch):
    reads = []
    monkeypatch.setattr(facebook, "search_videos", lambda word, limit, watch_id: reads.append(word) or [
        {"id": "facebook:444444444", "watch_id": watch_id, "site": "facebook", "url": facebook.WATCH + "444444444",
         "title": "Món ngon", "uploader": "Bếp", "duration": 30, "views": 100, "likes": 5, "comments": None,
         "thumbnail": None, "pubdate": time.time()}])
    wid = watch.add("nấu ăn", "facebook")
    first = watch.check_all(auto=True)
    assert first["new"] == 1 and reads == ["nấu ăn"]
    assert watch.check_all(auto=True)["checked"] == 0  # read less than 3 h ago: skipped by the schedule
    assert watch.check_all()["checked"] == 1  # "Check now" reads it at once
    db.update_watch(wid, last_checked=time.time() - facebook.SEARCH_REST - 1)
    assert watch.check_all(auto=True)["checked"] == 1 and len(reads) == 3


def test_scan_offers_tiktok_accounts_and_facebook_keywords():
    modes = {p["site"]: p["modes"] for p in scan.options()["platforms"]}
    assert modes["tiktok"] == ["account"] and modes["facebook"] == ["keyword"]
