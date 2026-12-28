# Chinese video sites besides Bilibili and Douyin

Owner's ask of 2026-10-17: more source videos from Xiaohongshu, Weibo, Xigua, Kuaishou and Haokan (Baidu). AcFun and Pear Video
were added in a first version, removed on 2026-10-17 and put back on the owner's word of 2026-10-18 (see "Trending feeds");
Zhihu stays because the owner asked to test it. Weibo and Kuaishou were dropped on 2026-12-28 ("Bỏ weibo và kuaishou
đi, tập trung bilibi và douyin"): their readers, lists, account follow and scans are gone; what was learned about them
stays in git history. Research and options:
`motio/plans/research-261017-cn-video-platforms.md` in the project files. What is built is below. Everything here
removes the source's own voice like every other clip, and does nothing to hide where a video came from. Source rights
are no longer declared anywhere (owner, 2026-10-18).

## What works, per site

Checked from a cloud sandbox on 2026-10-16 with real links, through `search.download` (yt-dlp 2026.8.19). A person's own
Mac or PC may fare differently, and the sandbox's proxy resets connections now and then, so a failed try was repeated.

| Site | Pasted link | Followed list | Notes |
|---|---|---|---|
| Xiaohongshu | yt-dlp `XiaoHongShu`, downloaded a public note (960p, no cookies). `xhslink.com` short links are followed once | no | Many notes want a logged-in session: a cookies file or browser (Settings) is used; the error says so |
| Xigua | A link is first tried on **Douyin** under the same id (`search._xigua_on_douyin`, f2, no cookies): Xigua mirrored many videos there. Otherwise yt-dlp `Ixigua`, which asks for cookies | no | Cookie-free only for videos that are also on Douyin (tested: `7296116808145175092`, 480p, 1136 s; 8 older ids were not). The web page is a bot check, the mobile page is app-only, videodl fails too. Videos not on Douyin need a cookies file or the file added by hand. If the user has set cookies, yt-dlp is tried first. Ids are written `…/<id>/` because yt-dlp drops the last digit of an id with nothing after it |
| Haokan | `haokan.py`: the phone page carries the mp4 (`curVideoMeta.clarityUrl`), 360p to 720p+, no cookies | no | Needs the phone User-Agent; the desktop one gets an empty page. The home page lists no feed we could read |
| Zhihu | yt-dlp `Zhihu` got a 403 without cookies | no | Needs cookies. **Not tested with real cookies.** |

## Checked again on a Mac, 2026-10-17 (cookies off)

- Xiaohongshu: two public video notes downloaded without cookies, but only with the link as the site gives it, with
  `?xsec_token=…`. The same note without the token fails with "No video formats found"; Motio now says to paste the full
  link or the share link. (`normalize` keeps the query, so a pasted full link works.)
- Xigua: three links fail with yt-dlp's "Cookies … are needed" and show the cookie hint. The web site now sends visitors
  to "open the app", so cookies may not be enough: still unknown. A headless Chromium with no login gets a guest session
  but the mobile page carries no video data either. The Douyin route above is the cookie-free way.
- Zhihu: from the Mac two `zvideo` links answered 403 and showed the cookie hint; from the cloud sandbox the same day a
  `zvideo` downloaded with no cookies (476p, 93 s), so it depends on the network or the day. Browsing Zhihu without a login hits a verification page.
- Haokan: two fresh videos downloaded; an old id from a search had been removed and gave "no such video".
- The cookies-on run is still to do: the browser cookie stores could not be read from the Remote Control session.

## Trending feeds (2026-10-18)

Owner's question: why does Trending show only Bilibili? Only Bilibili, Douyin, AcFun and Pear Video (and, before they were dropped, Kuaishou and Weibo) have a list that a plain visitor can read:
- **Douyin**: the home recommendation feed through f2 (`douyin_feed.py`, Trending → "Douyin · Home feed"): fresh draw, no category. The cloud sandbox cannot reach Douyin's API, so it was tried on the owner's Mac (result below).
- **AcFun** (`feeds.py`, Trending → "AcFun · …"): the daily ranking `acfun.cn/rest/pc-direct/rank/channel?channelId=<id>&rankPeriod=DAY`
  answers JSON with no login (up to 100 videos with length, views, likes, upload time); `channelId` empty = all sections,
  eight sections are offered. Read from a cloud sandbox on 2026-10-16; on 2026-10-18 `acfun.cn` did not answer at all from the
  sandbox (timeouts on the home page too), so today's run of this source is only covered by mocked tests.
- **Pear Video** (`feeds.py`, Trending → "Pear Video · Today"): the home page lists the day's clips as `video_<id>` links
  with a title (no length or view count, so a row can be a few seconds long). Checked 2026-10-18 from the sandbox: 15 clips
  read, one downloaded through `search.download` (yt-dlp `PearVideo`, 406x720 h264 + aac, 9 s).
- Xiaohongshu: its feed is only readable in a logged-in browser (checked in the owner's Chrome: `/explore` lists ~30 cards, ~60 %
  video, with title and likes; every note link carries a per-session `xsec_token`), and its API needs a signed header. Motio does
  not copy that signing, so it stays paste-a-link. Xigua (unreachable) and Zhihu (hot list readable, but only text questions)
  also stay paste-a-link.

## Accounts and the Scan screen (2026-10-18)

Owner's ask: follow a channel on Douyin (Kuaishou and Weibo too, until 2026-12-28), and a scanner (platform, link / id / hashtag / keyword, results table).
- **Douyin**: f2's `fetch_user_post` (signed by f2, `sec_user_id`), same anonymous session as a download. Its keyword
  search is `general/search/single/`, also signed by f2, but Douyin answers an anonymous session with `status_code: 2483`
  "please log in first" (2026-10-19) — see below.
- Hashtag / keyword scans: YouTube (`ytsearch`, `/hashtag/`), Bilibili (tag search, up to 20) and Douyin (its own search with a login, or its public
  `so.douyin.com` search page in a headless Chrome with no account) — see below.
- Xiaohongshu, Haokan, Xigua: no account page that a visitor can read (see above), so no account follow.

### Keyword / hashtag search (2026-10-19, the owner's Mac)

- **Douyin** (`douyin_feed.search`): two readers. With the owner's own douyin.com cookies (Settings → Browser cookies) it
  uses Douyin's own search API, signed by f2; that API answers an anonymous session with `status_code 2483` "please log in
  first", so it needs the login. Checked live with the owner's account (cookies exported from Chrome): 20 rows for "美食"
  and 10 for "旅行". On macOS 27 another app cannot read Chrome's cookie store even with Full Disk Access, so the cookie
  source there is a `cookies.txt` file exported from inside Chrome (extension), not the browser option. With no account it
  reads the public search site `so.douyin.com` in a headless Chrome (`motio/chrome.py`, real reduced user agent, the
  page's own unsigned search request made from the page context): live from France, 20 rows for "美食" in 12 s and 50 for
  "旅行" in 15 s. A browser verification Douyin asks for is reported, never solved. The engine needs Google Chrome /
  Chromium / Edge installed for that reader (`MOTIO_CHROME` overrides); details in `docs/DOUYIN_F2.md`.

## Where it lives

- `motio/platforms.py`: hosts, `identify`, `normalize` (link shapes), `expand` (short links), `hint`.
- `motio/haokan.py`: Haokan download (public https only, same guard as Douyin's CDN fetch).
- `search.download`: `expand` and `normalize` first, then Haokan (own downloader), then yt-dlp;
  a login/403 error from a site that may want cookies becomes `platforms.hint`.
- Tests: `tests/test_platforms.py`, `test_haokan.py`, the last block of `test_search.py`. They use
  mocked transports; the real sites were checked by hand (above), not in CI.

## Adding a site

A new site with a yt-dlp extractor: add a `Platform` in `platforms.py`, its extractor key in `EXTRACTORS`, and a test in
`test_platforms.py`.

## Still open

- Xigua with real browser cookies (for videos not on Douyin), Zhihu with cookies, and Xiaohongshu notes that need a login: try them on the Mac.
- A Xiaohongshu / Haokan feed (category or account page): none could be read without a login.
