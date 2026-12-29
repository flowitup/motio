"""TikTok accounts and Facebook search keywords as followed sources, with yt-dlp and the browser faked."""
import time

import pytest

from motio import chrome, db, facebook, scan, search, tiktok, watch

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
    monkeypatch.setattr(tiktok, "YoutubeDL", FakeYDL)
    monkeypatch.setattr(search, "site_cookies", lambda domain: {})
    monkeypatch.setattr(watch, "_feed_dates", lambda w, info: {})


@pytest.mark.parametrize("text,site,kind,target", [
    ("https://www.tiktok.com/@cook.daily?lang=fr", "youtube", "channel", TT),
    ("@cook.daily", "tiktok", "channel", TT),
    ("cook.daily", "tiktok", "channel", TT),
    ("https://www.facebook.com/watch/search/?q=n%E1%BA%A5u%20%C4%83n", "youtube", "search", "nấu ăn"),
    ("  mẹo   nấu ăn ", "facebook", "search", "mẹo nấu ăn"),
    ("https://www.facebook.com/BepNha/videos?ref=x", "youtube", "channel", "https://www.facebook.com/BepNha"),
    ("https://m.facebook.com/profile.php?id=100012345678", "youtube", "channel",
     "https://www.facebook.com/profile.php?id=100012345678"),
    ("https://www.tiktok.com/tag/nauan?lang=vi", "youtube", "search", "nauan"),
    ("#nauan", "tiktok", "search", "nauan"),
])
def test_classify(text, site, kind, target):
    w = watch.classify(text, site)
    assert (w["kind"], w["target"]) == (kind, target)
    assert w["site"] in ("tiktok", "facebook")


@pytest.mark.parametrize("text,site,says", [
    ("https://www.tiktok.com/@cook.daily/video/7300000000000000001", "youtube", "single video"),
    ("https://www.facebook.com/reel/2140518443517872", "youtube", "single video"),
    ("https://www.facebook.com/groups/bep", "youtube", "can be followed"),
    ("#nấu ăn", "tiktok", "one word"),
    ("street food", "tiktok", "Search works only"),
])
def test_classify_rejects(text, site, says):
    with pytest.raises(ValueError, match=says):
        watch.classify(text, site)


def _cards(n, start=1_790_000_000):
    return [["cook.daily", f"73{i:017d}", {"user": "cook.daily", "name": "Cook Daily", "desc": f"Clip {i}",
             "t": start + i, "dur": 31, "cover": f"https://p16.example/{i}.jpg", "plays": 5000, "likes": 300,
             "comments": 12}] for i in range(n)]


def test_a_tiktok_account_is_read_from_its_page_in_chrome(monkeypatch):
    asked = []
    monkeypatch.setattr(chrome, "evaluate", lambda url, script, **k: asked.append((url, k.get("before"))) or {
        "items": _cards(12)})
    monkeypatch.setattr(tiktok, "video", lambda *a, **k: pytest.fail("every card had its numbers"))
    wid = watch.add(TT)
    r = watch.check(db.get_watch(wid))
    assert asked == [(tiktok.USER_PAGE + "cook.daily", tiktok.HOOK)]  # no yt-dlp for the list
    assert r["error"] is None and len(r["new"]) == watch.FIRST_TAKE
    newest = db.get_clip(r["new"][0])
    assert newest["id"] == f"tiktok:73{11:017d}"  # newest first, whatever the page order (pinned videos)
    assert newest["url"] == f"{TT}/video/73{11:017d}" and newest["pubdate"] == 1_790_000_011
    assert newest["views"] == 5000 and newest["likes"] == 300 and newest["comments"] == 12
    assert newest["thumbnail"].endswith(".jpg") and newest["uploader"] == "Cook Daily"
    assert db.get_watch(wid)["name"] == "@cook.daily"


def test_a_tiktok_account_page_with_no_video_is_an_error(monkeypatch):
    monkeypatch.setattr(chrome, "evaluate", lambda *a, **k: {"items": [], "title": "TikTok"})
    wid = watch.add(TT)
    r = watch.check(db.get_watch(wid))
    assert r["new"] == [] and "no video for this account" in r["error"]


def test_tiktok_handles_from_links_and_names():
    assert tiktok.clean_handle("https://www.tiktok.com/@khaby.lame") == "khaby.lame"
    assert tiktok.clean_handle("@khaby.lame") == tiktok.clean_handle("khaby.lame/") == "khaby.lame"


def test_youtube_lists_ask_yt_dlp_for_their_approximate_dates():
    assert watch._opts("youtube", 15)["extractor_args"] == {"youtubetab": {"approximate_date": [""]}}
    assert "extractor_args" not in watch._opts("bilibili", 15)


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
    monkeypatch.setattr(chrome, "evaluate", lambda url, script, **k: asked.append(url) or {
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
    first = watch.check_all([wid], auto=True)  # a saved search is read only when asked for (Following is accounts)
    assert first["new"] == 1 and reads == ["nấu ăn"]
    assert watch.check_all([wid], auto=True)["checked"] == 0  # read less than 3 h ago: skipped by the schedule
    assert watch.check_all([wid])["checked"] == 1  # "Check now" reads it at once
    db.update_watch(wid, last_checked=time.time() - facebook.SEARCH_REST - 1)
    assert watch.check_all([wid], auto=True)["checked"] == 1 and len(reads) == 3


def test_scan_offers_tiktok_accounts_and_hashtags_facebook_pages_and_keywords():
    modes = {p["site"]: p["modes"] for p in scan.options()["platforms"]}
    assert modes["tiktok"] == ["account", "hashtag"] and modes["facebook"] == ["account", "keyword"]


def test_a_facebook_page_needs_the_owners_own_login(monkeypatch):
    monkeypatch.setattr(chrome, "evaluate", lambda *a, **k: pytest.fail("no browser without cookies"))
    with pytest.raises(facebook.FeedError, match="your own Facebook login"):
        facebook.page_videos("https://www.facebook.com/BepNha")
    monkeypatch.setattr(search, "site_cookies", lambda domain: {"c_user": "1", "xs": "s"} if domain == "facebook.com"
                        else {})
    asked = []

    def page(url, script, timeout=60, cookies=None, cookie_domain=""):
        asked.append((url, cookies, cookie_domain))
        return {"ids": ["555555555"] if url.endswith("/reels") else []}
    monkeypatch.setattr(chrome, "evaluate", page)
    FakeYDL.pages = {facebook.WATCH + "555555555": _fb_video("555555555", 4000)}
    rows = facebook.page_videos("https://www.facebook.com/BepNha", watch_id=3)
    assert [r["id"] for r in rows] == ["facebook:555555555"] and rows[0]["uploader"] == "Bếp Nhà"
    assert asked == [("https://www.facebook.com/BepNha/videos", {"c_user": "1", "xs": "s"}, "facebook.com"),
                     ("https://www.facebook.com/BepNha/reels", {"c_user": "1", "xs": "s"}, "facebook.com")]


def test_cookies_go_to_their_own_site_only():
    jar = chrome._cookie_params({"c_user": "1"}, "facebook.com")
    assert jar == [{"name": "c_user", "value": "1", "domain": ".facebook.com", "path": "/", "secure": True}]


def test_a_tiktok_hashtag_reads_the_tag_page_then_each_video(monkeypatch):
    asked = []
    monkeypatch.setattr(chrome, "evaluate", lambda url, script, **k: asked.append((url, k.get("cookies"))) or {
        "items": [["bep.nha", "7300000000000000001"], ["x", "7300000000000000002"], ["bad user!", "1"],
                  ["bep.nha", "7300000000000000003"]]})
    FakeYDL.pages = {f"https://www.tiktok.com/@bep.nha/video/{i}": {
        "id": i, "title": f"Món {i}", "uploader": "bep.nha", "channel": "Bếp Nhà", "view_count": 900, "like_count": 50,
        "comment_count": 4, "timestamp": 1_790_000_000, "duration": 30,
        "thumbnails": [{"id": "cover", "url": "https://p16.example/c.jpg"}]}
        for i in ("7300000000000000001", "7300000000000000003")}
    rows = tiktok.tag_videos("#nauan", 10, watch_id=5)
    assert asked == [(tiktok.TAG_PAGE + "nauan", None)]
    assert [r["id"] for r in rows] == ["tiktok:7300000000000000001", "tiktok:7300000000000000003"]
    assert rows[0] == {**rows[0], "site": "tiktok", "watch_id": 5, "uploader": "Bếp Nhà", "views": 900,
                       "thumbnail": "https://p16.example/c.jpg", "url": "https://www.tiktok.com/@bep.nha/video/7300000000000000001"}


def test_a_tiktok_hashtag_takes_the_numbers_the_tag_page_itself_loaded(monkeypatch):
    asked = []
    card = {"user": "bep.nha", "name": "Bếp Nhà", "desc": "Món  ngon\n#nauan", "t": 1_790_000_000, "dur": 49,
            "cover": "https://p16.example/c.jpg", "plays": 151200, "likes": 9536, "comments": 52}
    monkeypatch.setattr(chrome, "evaluate", lambda url, script, **k: asked.append(k.get("before")) or {
        "items": [["bep.nha", "7300000000000000001", card], ["xx", "7300000000000000002", None],
                  ["yy", "7300000000000000003", {"plays": None}]]})
    read = []
    monkeypatch.setattr(tiktok, "video", lambda user, vid, watch_id=None: read.append(vid) or (
        {"id": f"tiktok:{vid}", "views": 1} if vid.endswith("2") else None))
    rows = tiktok.tag_videos("nauan", 10, watch_id=5)
    assert asked == [tiktok.HOOK]  # the page keeps its own item_list answers; Motio sends no request of its own
    assert read == ["7300000000000000002", "7300000000000000003"]  # yt-dlp only where the page gave no numbers
    assert [r["id"] for r in rows] == ["tiktok:7300000000000000001", "tiktok:7300000000000000002"]
    assert rows[0] == {"id": "tiktok:7300000000000000001", "watch_id": 5, "site": "tiktok",
                       "url": "https://www.tiktok.com/@bep.nha/video/7300000000000000001", "title": "Món ngon #nauan",
                       "uploader": "Bếp Nhà", "duration": 49, "views": 151200, "likes": 9536, "comments": 52,
                       "thumbnail": "https://p16.example/c.jpg", "pubdate": 1_790_000_000,
                       "channel_id": "tiktok:bep.nha", "followers": None}


def test_a_tiktok_card_without_a_safe_cover_keeps_its_numbers():
    row = tiktok.card_row("u.1", "7300000000000000001", {"plays": "12", "cover": "javascript:x", "likes": -1})
    assert row["views"] == 12 and row["thumbnail"] is None and row["likes"] is None and row["uploader"] == "@u.1"


def test_a_tiktok_hashtag_is_followed_and_rests_like_facebook(monkeypatch):
    monkeypatch.setattr(tiktok, "tag_videos", lambda tag, limit, watch_id: [
        {"id": "tiktok:7300000000000000009", "watch_id": watch_id, "site": "tiktok", "url": "https://t/9",
         "title": "Món", "uploader": "Bếp", "duration": 30, "views": 100, "likes": 5, "comments": 1,
         "thumbnail": None, "pubdate": time.time()}])
    wid = watch.add("#nauan", "tiktok")
    assert watch.check_all([wid], auto=True)["new"] == 1
    assert watch.check_all([wid], auto=True)["checked"] == 0


def test_a_known_youtube_video_without_a_date_gets_the_lists_approximate_date(monkeypatch):
    yt = "https://www.youtube.com/@cook"
    wid = watch.add(yt)
    db.insert_clips([{"id": "youtube:abc", "watch_id": wid, "site": "youtube",
                      "url": "https://www.youtube.com/watch?v=abc", "title": "Old", "uploader": "Cook",
                      "duration": 60, "views": 10, "thumbnail": None, "status": "new"}])
    entry = {"id": "abc", "ie_key": "Youtube", "url": "https://www.youtube.com/watch?v=abc", "title": "Old",
             "view_count": 10, "timestamp": 1_790_000_000}
    FakeYDL.pages = {f"{yt}/{tab}": {"channel": "Cook", "entries": [entry]} for tab in watch.YT_TABS}
    monkeypatch.setattr(watch, "_feed_dates", lambda w, info: {})
    watch.check(db.get_watch(wid))
    assert db.get_clip("youtube:abc")["pubdate"] == 1_790_000_000
