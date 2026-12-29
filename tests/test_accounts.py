"""Accounts (motio/accounts.py): the videos of a Douyin account, followed or scanned; and the Scan screen's job.

Kuaishou and Weibo were read here too until the owner dropped both sites (2026-12-28)."""
import httpx
import pytest

from motio import accounts, db, douyin, douyin_feed, scan, search, watch

SEC = "MS4wLjABAAAAv7iSuuXDJGDvJkmH_vWkzzCpzTlOqeHq0uT2jXx4tT4"


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(accounts, "_PAUSE", 0)
    with db.conn() as c:
        c.execute("DELETE FROM clip")
        c.execute("DELETE FROM watch")
    yield
    with db.conn() as c:
        c.execute("DELETE FROM clip")
        c.execute("DELETE FROM watch")


# ---------- which account a link means ----------
@pytest.mark.parametrize("text,got", [
    (f"https://www.douyin.com/user/{SEC}?from_tab_name=main", ("douyin", SEC)),
    (f"https://www.iesdouyin.com/share/user/{SEC}", ("douyin", SEC)),
    (f"douyin:user:{SEC}", ("douyin", SEC)),
])
def test_identify(text, got):
    assert accounts.identify(text) == got
    assert accounts.identify(text, expand=False) == got


@pytest.mark.parametrize("text", ["", "panda", "https://weibo.com/u/3266943013", "weibo:user:3266943013",
                                  "https://www.kuaishou.com/profile/3xnh5duxe4aafxk",
                                  "https://www.douyin.com/video/7512345678901234567", "https://evil.example/u/3266943013",
                                  "weibo:hot", "kuaishou:featured"])
def test_identify_ignores_other_links(text):
    assert accounts.identify(text) is None


def test_a_share_link_is_followed_only_inside_the_site(monkeypatch):
    hops = []

    def handler(req: httpx.Request) -> httpx.Response:
        hops.append(str(req.url))
        if req.url.host == "v.douyin.com":
            return httpx.Response(302, headers={"location": f"https://www.iesdouyin.com/share/user/{SEC}?x=1"})
        return httpx.Response(200, text="page")

    monkeypatch.setattr(accounts, "_transport", httpx.MockTransport(handler))
    assert accounts.identify("https://v.douyin.com/abc/") == ("douyin", SEC)
    assert hops == ["https://v.douyin.com/abc/", f"https://www.iesdouyin.com/share/user/{SEC}?x=1"]

    def away(req: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "https://evil.example/u/3266943013"})

    monkeypatch.setattr(accounts, "_transport", httpx.MockTransport(away))
    assert accounts.identify("https://v.douyin.com/abc/") is None


def test_parse_takes_a_link_or_a_bare_id():
    assert accounts.parse("douyin", SEC) == SEC
    assert accounts.parse("douyin", f"https://www.douyin.com/user/{SEC}") == SEC
    for site, text in (("douyin", "123"), ("weibo", "3266943013"), ("kuaishou", "3xnh5duxe4aafxk"), ("youtube", "x")):
        with pytest.raises(ValueError):
            accounts.parse(site, text)


# ---------- Douyin ----------
def _aweme(pid, **kw):
    video = {"duration": 9000, "cover": {"url_list": ["https://p3.douyinpic.com/a.jpg"]}}
    post = {"aweme_id": pid, "desc": f"视频 {pid}", "video": video, "statistics": {"play_count": 0, "digg_count": 321},
            "author": {"nickname": "某某"}, "create_time": 1_787_549_981}
    return {**post, **kw}


def test_douyin_account_pages_until_there_is_no_more(monkeypatch):
    answers = [{"aweme_list": [_aweme("7512345678901234567"), _aweme("7512345678901234568", images=[{"x": 1}])],
                "has_more": 1, "max_cursor": 111},
               {"aweme_list": [_aweme("7512345678901234569")], "has_more": 0, "max_cursor": 0}]
    asked = []

    async def page(sec, cursor):
        asked.append((sec, cursor))
        return answers[len(asked) - 1]

    monkeypatch.setattr(accounts, "_douyin_page", page)
    name, rows = accounts.fetch("douyin", SEC)
    assert asked == [(SEC, 0), (SEC, 111)] and name == "某某"
    # a photo post is out
    assert [r["id"] for r in rows] == ["douyin:7512345678901234567", "douyin:7512345678901234569"]
    assert rows[0]["likes"] == 321 and rows[0]["duration"] == 9


def test_douyin_failure_is_an_account_error(monkeypatch):
    async def page(sec, cursor):
        raise RuntimeError("signature out of date")

    monkeypatch.setattr(accounts, "_douyin_page", page)
    with pytest.raises(accounts.AccountError, match="signature out of date"):
        accounts.fetch("douyin", SEC)


def test_douyin_empty_answer_says_why_it_may_be(monkeypatch):
    async def page(sec, cursor):
        return {"aweme_list": [], "has_more": 0}

    monkeypatch.setattr(accounts, "_douyin_page", page)
    with pytest.raises(accounts.AccountError, match="private, empty"):
        accounts.fetch("douyin", SEC)


# ---------- followed accounts ----------
def _fake_douyin(rows_by_call):
    calls = iter(rows_by_call)

    def read(ident, take):
        return "某某", next(calls)
    return read


def _row(pid, t=1_787_549_981):
    return {"id": f"douyin:{pid}", "site": "douyin", "url": f"https://www.douyin.com/video/{pid}",
            "title": f"视频 {pid}", "uploader": "某某", "duration": 9, "views": 100, "likes": 3, "pubdate": t,
            "thumbnail": None}


def test_follow_an_account_and_check_it(monkeypatch):
    first = [_row("7500000000000000001"), _row("7500000000000000002")]
    then = [_row("7500000000000000003"), _row("7500000000000000001")]
    monkeypatch.setitem(accounts.READERS, "douyin", _fake_douyin([first, then]))
    wid = watch.add(f"https://www.douyin.com/user/{SEC}")
    w = db.get_watch(wid)
    assert (w["kind"], w["site"], w["target"]) == ("account", "douyin", f"douyin:user:{SEC}")
    with pytest.raises(ValueError, match="already"):
        watch.add(f"douyin:user:{SEC}")
    r = watch.check(w)
    assert len(r["new"]) == 2 and r["error"] is None
    assert watch.check(db.get_watch(wid))["new"] == ["douyin:7500000000000000003"]  # only what was not seen


def test_a_kuaishou_or_weibo_source_followed_before_says_it_is_no_longer_read():
    for site, target in (("kuaishou", "kuaishou:user:3xnh5duxe4aafxk"), ("weibo", "weibo:hot")):
        wid = db.add_watch("account" if site == "kuaishou" else "trending", site, target, site)
        r = watch.check(db.get_watch(wid))
        assert r["new"] == [] and "no longer" in r["error"]
        assert db.get_watch(wid)["last_error"] == r["error"]  # one added while the engine runs: marked


def test_kuaishou_and_weibo_sources_are_removed_at_start_but_a_picked_video_stays():
    wid = db.add_watch("trending", "kuaishou", "kuaishou:featured", "Kuaishou")
    keep = db.add_watch("trending", "douyin", "douyin:hot", "Douyin")
    db.insert_clips([{"id": f"kuaishou:{n}", "watch_id": wid, "site": "kuaishou", "url": f"https://k/{n}",
                      "title": "t"} for n in (1, 2)] + [{"id": "douyin:1", "watch_id": keep, "site": "douyin",
                                                         "url": "https://d/1", "title": "t"}])
    with db.conn() as c:
        c.execute("UPDATE clip SET picked_at=1 WHERE id='kuaishou:2'")
        db._drop_sites(c)
    assert db.get_watch(wid) is None and db.get_watch(keep)
    with db.conn() as c:
        left = {r[0] for r in c.execute("SELECT id FROM clip WHERE id IN ('kuaishou:1','kuaishou:2','douyin:1')")}
    assert left == {"kuaishou:2", "douyin:1"}  # the picked one stays for Content


def test_kuaishou_and_weibo_links_cannot_be_followed():
    for link in ("https://www.kuaishou.com/profile/3xnh5duxe4aafxk", "https://weibo.com/u/3266943013"):
        with pytest.raises(ValueError):
            watch.add(link)


# ---------- the cookie reader ----------
def test_site_cookies_reads_only_the_asked_site(tmp_path, monkeypatch):
    jar = tmp_path / "cookies.txt"
    jar.write_text("# Netscape HTTP Cookie File\n"
                   ".douyin.com\tTRUE\t/\tTRUE\t2000000000\tsessionid\tweb_1\n"
                   ".example.com\tTRUE\t/\tTRUE\t2000000000\tsecret\tno\n", encoding="utf-8")
    monkeypatch.setenv("YTDLP_COOKIES_FILE", str(jar))
    assert search.site_cookies("douyin.com") == {"sessionid": "web_1"}
    monkeypatch.setenv("YTDLP_COOKIES_FILE", str(tmp_path / "missing.txt"))
    monkeypatch.delenv("YTDLP_COOKIES_FROM_BROWSER", raising=False)
    assert search.site_cookies("douyin.com") == {}


def test_douyin_f2_is_not_loaded_by_the_tests():
    with pytest.raises(RuntimeError, match="switched off"):
        douyin._f2()


# ---------- scan ----------
def _wait(job_id):
    import time
    for _ in range(200):
        v = scan.view(job_id)
        if v["status"] != "running":
            return v
        time.sleep(0.02)
    raise AssertionError("scan did not finish")


@pytest.fixture
def douyin_account(monkeypatch):
    rows = [_row("7500000000000000001"), _row("7500000000000000002"), _row("7500000000000000003")]
    rows[1]["title"] = "街头美食 成都"

    def read(ident, take):
        if ident != SEC:
            raise accounts.AccountError("Douyin gave no videos for this account (private, empty, or it wants a login)")
        return "某某", [dict(r) for r in rows]
    monkeypatch.setitem(accounts.READERS, "douyin", read)
    return rows


def test_scan_checks_its_input():
    assert scan.check("douyin", "account", f"{SEC}\n\n{SEC}", 50) == ([SEC], 50)
    assert scan.check("youtube", "hashtag", "roblox", 7)[1] == scan.DEFAULT_LIMIT
    for site, mode, text in (("tiktok", "keyword", "x"), ("douyin", "profile", "x"), ("douyin", "account", " \n "),
                             ("weibo", "account", "3266943013"), ("kuaishou", "keyword", "美食"),
                             ("douyin", "account", "\n".join(f"{SEC}{i}" for i in range(11)))):
        with pytest.raises(ValueError):
            scan.check(site, mode, text, 50)


def test_scan_reads_each_line_and_keeps_going_after_a_bad_one(douyin_account):
    v = _wait(scan.start("douyin", "account", f"{SEC}\nnot-an-id", 50)["id"])
    assert v["status"] == "done" and len(v["rows"]) == 3
    assert len(v["errors"]) == 1 and v["errors"][0].startswith("not-an-id")
    r = v["rows"][0]
    assert (r["video_id"], r["views"], r["likes"], r["source"]) == ("7500000000000000001", 100, 3, SEC)
    assert set(r) >= {"id", "url", "title", "uploader", "duration", "pubdate", "thumbnail", "hot", "language"}


def test_scan_optional_keyword_keeps_only_matching_videos(douyin_account):
    v = _wait(scan.start("douyin", "account", SEC, 50, "  成都  美食 ")["id"])
    assert v["keyword"] == "成都 美食" and v["read"] == 3
    assert [r["video_id"] for r in v["rows"]] == ["7500000000000000002"]
    assert len(_wait(scan.start("douyin", "account", SEC, 50)["id"])["rows"]) == 3  # no keyword: nothing dropped


def test_scan_language_and_days_filters(douyin_account):
    import time
    douyin_account[0]["title"] = "How to make the best noodles"
    douyin_account[2]["pubdate"] = time.time() - 60 * 86400
    v = _wait(scan.start("douyin", "account", SEC, 50, lang="zh", days=30)["id"])
    assert v["read"] == 3 and [r["video_id"] for r in v["rows"]] == []  # the fixture's dates are old
    douyin_account[1]["pubdate"] = time.time() - 86400
    v = _wait(scan.start("douyin", "account", SEC, 50, lang="zh", days=30)["id"])
    assert (v["lang"], v["days"]) == ("zh", 30) and [r["video_id"] for r in v["rows"]] == ["7500000000000000002"]


def test_scan_keyword_with_no_match_is_done_not_failed(douyin_account):
    v = _wait(scan.start("douyin", "account", SEC, 50, "nothing like this")["id"])
    assert v["status"] == "done" and v["rows"] == [] and v["read"] == 3 and v["errors"] == []


def test_scan_fails_when_every_line_fails(douyin_account):
    v = _wait(scan.start("douyin", "account", "nope", 50)["id"])
    assert v["status"] == "failed" and v["rows"] == [] and v["errors"]


def test_scan_hashtag_and_keyword_use_the_platform_search(monkeypatch):
    calls = []

    def ytdlp(site, url, limit, w, offset=0):
        calls.append((site, url, limit))
        return [{"id": "youtube:abc", "site": "youtube", "url": "https://www.youtube.com/watch?v=abc", "title": "t",
                 "uploader": "u", "duration": 60, "views": 5, "likes": None, "pubdate": None, "thumbnail": None}]

    monkeypatch.setattr(scan, "_ytdlp", ytdlp)
    assert _wait(scan.start("youtube", "hashtag", "#roblox", 20)["id"])["rows"][0]["views"] == 5
    assert _wait(scan.start("youtube", "keyword", "roblox", 20)["id"])["status"] == "done"
    assert [c[1] for c in calls] == ["https://www.youtube.com/hashtag/roblox", "ytsearch20:roblox"]


def test_scan_douyin_keyword_goes_to_its_search(monkeypatch):
    asked = []

    def douyin_search(word, take=50):
        asked.append((word, take))
        return [{"id": "douyin:7512345678901234567", "site": "douyin",
                 "url": "https://www.douyin.com/video/7512345678901234567", "title": "t", "views": 7}]

    monkeypatch.setattr(douyin_feed, "search", douyin_search)
    assert _wait(scan.start("douyin", "keyword", "美食", 20)["id"])["rows"][0]["views"] == 7
    assert _wait(scan.start("douyin", "hashtag", "#猫", 20)["id"])["status"] == "done"
    assert asked == [("美食", 20), ("猫", 20)]


def test_scan_offers_accounts_and_search_on_every_platform():
    modes = {p["site"]: p["modes"] for p in scan.options()["platforms"]}
    assert set(modes) == set(scan.PLATFORMS) and not {"kuaishou", "weibo"} & set(modes)
    for site in set(scan.PLATFORMS) - {"tiktok", "facebook"}:  # see test_tiktok_facebook.py
        assert {"account", "keyword", "hashtag"} <= set(modes[site])


def test_scan_reports_a_search_refusal_as_the_line_error(monkeypatch):
    def refused(word, take=50):
        raise douyin_feed.FeedError("Douyin asks for a login before it shows search results")

    monkeypatch.setattr(douyin_feed, "search", refused)
    v = _wait(scan.start("douyin", "keyword", "美食", 20)["id"])
    assert v["status"] == "failed" and v["rows"] == []
    assert len(v["errors"]) == 1 and "login" in v["errors"][0]


def test_a_stopped_scan_ends_at_once_and_drops_what_the_read_under_way_brings(monkeypatch):
    import threading
    gate, left = threading.Event(), threading.Event()

    def slow(site, mode, line, limit, offset=0):
        gate.wait(5)
        left.set()
        return [{"id": "douyin:1", "site": "douyin", "url": "https://www.douyin.com/video/1", "title": "late"}]

    monkeypatch.setattr(scan, "_read", slow)
    job = scan.start("douyin", "account", f"{SEC}\n{SEC}2", 50)
    stopped = scan.stop(job["id"])
    assert stopped["status"] == "stopped" and stopped["finished_at"] and not stopped["more"]
    gate.set()
    assert left.wait(5)
    for t in threading.enumerate():
        if t.name == "motio-scan":
            t.join(5)
    assert scan.view(job["id"]) == stopped


def test_scan_next_batch_reads_from_the_offset_and_keeps_the_rows(monkeypatch):
    asked = []

    def read(site, mode, line, limit, offset=0):
        asked.append((line, limit, offset))
        if offset >= 4:
            return []
        return [{"id": f"douyin:75{offset + i:017d}", "site": "douyin", "url": f"https://www.douyin.com/video/{i}",
                 "title": f"t{offset + i}", "views": offset + i} for i in range(limit)]

    monkeypatch.setattr(scan, "_read", read)
    first = _wait(scan.start("douyin", "keyword", "美食", 20)["id"])
    assert len(first["rows"]) == 20 and first["more"] and first["offset"] == 0
    with pytest.raises(ValueError, match="no more"):
        scan.more(_wait(scan.start("douyin", "keyword", "猫", 20, offset=20)["id"])["id"])
    second = _wait(scan.more(first["id"])["id"])
    assert second["offset"] == 20 and second["read"] == 20
    assert [r["title"] for r in second["rows"]] == [f"t{i}" for i in range(20)]  # nothing new past 4: kept rows only
    assert not second["more"]
    assert asked[0] == ("美食", 20, 0) and asked[-1] == ("美食", 20, 20)
    with pytest.raises(KeyError):  # the next batch takes its place: it must not push another platform's scan out
        scan.view(first["id"])


def test_scan_offset_reaches_each_reader(monkeypatch):
    seen = {}

    def fake(key):
        def read(*args, **kw):
            seen[key] = args[1:] + tuple(kw.values())
            return []
        return read

    monkeypatch.setattr(scan.tiktok, "tag_videos", fake("tiktok"))
    monkeypatch.setattr(scan.facebook, "search_videos", fake("fb"))
    monkeypatch.setattr(scan.trending, "search_tag", fake("bili"))
    monkeypatch.setattr(douyin_feed, "search", fake("douyin"))
    for site in ("tiktok", "bilibili", "douyin"):
        scan._read(site, "hashtag", "#x", 100, 200)
    scan._read("facebook", "keyword", "x", 100, 200)
    assert seen == {"tiktok": (100, 200), "fb": (100, 200), "bili": (200, 100, 7), "douyin": (300,)}


def test_tiktok_and_facebook_batches_read_only_their_window(monkeypatch):
    wanted = []

    def items(tag, want):
        wanted.append(want)
        return [("cook", str(7 * 10**18 + i)) for i in range(want)]

    monkeypatch.setattr(scan.tiktok, "tag_items", items)
    monkeypatch.setattr(scan.tiktok, "video", lambda user, vid, watch_id=None: {"id": vid})
    assert [int(r["id"]) - 7 * 10**18 for r in scan.tiktok.tag_videos("x", 3, offset=5)] == [5, 6, 7]
    assert wanted == [8]  # the page is scrolled for 8, only the last 3 are read
    monkeypatch.setattr(scan.facebook, "video_ids", lambda w: pytest.fail("past what Facebook shows: not read"))
    assert scan.facebook.search_videos("x", 10, offset=scan.facebook.MAX_IDS) == []
