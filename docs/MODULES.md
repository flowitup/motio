# Module notes

What each part of Motio does and why it is built that way, with the owner's decisions and their dates. `CLAUDE.md` holds
the rules; this file holds the detail. Read the entry of a module before you change it, and update it in the same pull
request:

```bash
grep -n -A14 '`watch.py`' docs/MODULES.md
```

Motio finds video ideas and hands them over; it no longer makes videos (owner, 2026-12-27: "Motio sẽ dành cho follow,
tìm trending video trên các nền tảng, tìm ý tưởng ... rồi truyền cho project Content qua connector"; 2026-12-28: every
video mode deleted, "xoá hết cho nhẹ app"). Videos are made in the owner's Claude project "Content", which reads Motio
through the connector. The video rules that used to live here (lengths, AI labels, credits, logo removal) moved with
that work: a copy is in the project files as `motio/content/luat-video.md`, and the code is in git history before this
change.

One exception came back (owner, 2026-12-29: "Revert lại cho mình phần lồng tiếng phim và xử lý phim lồng tiếng, Content
Project sẽ phụ trách phần phim AI 3D", then "lồng tiếng nguyên phim rồi cắt phim ra sau"): the French dub of a whole
film, and the parts cut from the dubbed film. It is its own small feature (`dub.py`, the Dub screen), not the old
projects and pipeline; the other video modes, AI films and the masking pages, mirror and colour filters stay deleted
(the dub covers old subtitles and a logo only where the owner saves boxes on one film).

## Files

- `motio/` — Python 3.12 engine (uv, `package = false`).
  - `config.py` env + paths (`MOTIO_DATA`, `CACHE`), program lookup (`which`, `ffmpeg`, `ffprobe`, `js_runtimes`),
    `SOURCE_QUALITY` · `settings.py` the settings the app can change (`KEYS`, `SECRETS`), read at call time ·
    `db.py` SQLite: `watch`, `clip` (with the pick: `picked_at`, `pick_note`, `target_lang`, `taken_at`, `done_at`,
    `done_url`, `seen_at`), `market` + `market_rank` (the Market's lists and the rank at the read before), `connector_client`, `connector_token` (an older database keeps the tables of the deleted video modes;
    nothing reads them, nothing drops them); every clip row it returns carries `hot`, `language` and `pick_state` ·
    `hot.py` how hot a video is, 0-100, from its own numbers only (views per hour since posted, likes and comments per
    view; owner 2026-12-28: no model call) · `language.py` the language of a title (vi, fr, de, en, zh, or "" when
    unsure) from its letters and common words, no model, no download: Following, Scan and `list_new_videos` filter on
    it, because no site lets a visitor choose a country (owner, 2026-12-28, picked "filter by language" over a
    YouTube API key for a real country); a scan row carries it too
  - `search.py` yt-dlp download of one source video (cookies: `YTDLP_COOKIES_FILE` per-thread copy, else browser;
    Douyin through `douyin.py` first, Bilibili through `bilibili_dl.py` when yt-dlp fails, Haokan through `haokan.py`; yt-dlp's temp files go next to the video, `paths`) · `qa.py` only `probe` (ffprobe of a downloaded file)
  - `douyin.py` public Douyin videos without a login through the `f2` package (it does Douyin's request signing; Motio only
    calls it): `search.download` tries it first for Douyin links and falls back to yt-dlp when f2 cannot
  - `trending.py` Bilibili's own ranking (16 categories or all), popular and weekly lists as followed sources in `watch.py`
    (`bilibili:ranking:<rid>`, `bilibili:popular`, `bilibili:weekly`), original uploads only; plus the Trending screen's
    categories (`CATEGORIES`: a ranking and / or Chinese tags, `bilibili:category:<key>`) and free tags (`bilibili:tag:<word>`,
    Bilibili search with the public wbi signature, most played of the last 7 days (a Scan keyword can ask for 30, `WINDOWS`, owner 2026-12-29), paid / film flags read from `wbi/view`);
    Bilibili's "no reprint" tick (~99 % of a ranking) is ignored (owner, 2026-10-16); `usable` drops only `copyright` 2
    (a reprint): 3 means the uploader left it empty, and dropping it lost 26 of the 50 popular videos (2026-12-30);
    `market_pool` is the Market's Bilibili list (2026-12-30): popular pages, the all-site ranking and
    `x/web-interface/newlist_rank` (the most played videos of each sub-category, `ZONES`, posted in a date range, no
    signature; its index runs about a day and a half behind) over 3, 7 and 30 days, joined by id, the last 31 days;
    Bilibili redrew its categories in 2025 and froze the old ranking ids, so a ranking is asked with today's id
    (`CURRENT_RID`; the target keeps the old one) and a ranking whose newest video is over `STALE_DAYS` old is reported
    as no longer updated (Life and Chinese animation have none, checked 2026-11-13)
  - `douyin_feed.py` Douyin's home recommendation feed (`douyin:feed`, Trending screen), its Featured tab (`douyin:featured`, 精选, anonymous POST signed by f2), its hot board (`douyin:hot`, owner 2026-11-21: topics from 热点榜 through f2, then the recent videos of the hottest topics read in one headless Chrome on so.douyin.com, `category` = the topic; `docs/DOUYIN_F2.md`) and keyword search (`search`, Scan
    screen): f2 signs the feed (the anonymous `tab/feed`) and Douyin's own search
    (`aweme/v1/web/general/search/single/`, whose endpoint and `PostSearch` model f2 ships without a crawler method, so
    Motio calls f2's `bogus_manager.model_2_endpoint` + `_fetch_get_json` — still no signing code copied). The feed is
    anonymous; Douyin's own search answers an anonymous session with `status_code 2483` "please log in first" (checked
    2026-10-19), so with the owner's own douyin.com cookies set up (`search.site_cookies`) that search is used, and without
    them — or when it refuses — the public search site `so.douyin.com` is read in a headless Chrome instead (`chrome.py`):
    it showed the same results to a visitor with no account (checked live 2026-10-19 from France, 20 and 50 rows for two
    keywords), but since late 2026 it answers every visitor search with an empty list ("搜索结果为空" even for 美食,
    checked 2026-12-29 from the owner's PC), so an empty answer with no cookies (search, and every hot topic empty) says
    to set the owner's douyin.com cookies instead of "no videos". Feed photos, ads and clips under 15 s are skipped; a row is downloaded like any pasted Douyin link.
  - `chrome.py` a headless Google Chrome for the sites that only answer a real browser (`douyin_feed.search_web`,
    `facebook`, `tiktok`; `cookies=` sets the owner's own cookies for one site only):
    finds Chrome / Chromium / Edge on macOS, Windows and Linux (`MOTIO_CHROME` overrides), starts one with a throwaway
    profile under the data cache, sends the installed browser's own reduced user agent (`Chrome/<major>.0.0.0`; the full
    build number makes Douyin hold the request), waits for the page, and runs one async script in the page over the
    DevTools protocol (`websockets`, which f2 already needs); `before=` adds a script the page runs before its own
    (TikTok: copies of the page's own answers). The page's own search request is made from its context, so
    nothing is signed and no login or captcha is solved; a browser check is reported. One Chrome per call, closed at the
    end; tests fake `evaluate`, no test starts a browser. The engine does not bundle a browser.
  - `feeds.py` AcFun's daily ranking (`acfun:rank`, `acfun:channel:<id>` for 8 sections) and Pear Video's home page
    (`pearvideo:home`) as Trending sources, plus both as pasted links (yt-dlp has an extractor for each, no login; they
    were removed on 2026-10-17 and put back on the owner's word of 2026-10-18: "Thêm AcFun và PearVideo"); Pear Video's
    list has no length, so a row can be a few seconds long
  - `platforms.py` + `haokan.py` more Chinese sites for pasted links (owner, 2026-10-17: Xiaohongshu, Xigua, Haokan; Weibo and
    Kuaishou dropped on 2026-12-28): `platforms.py` knows the hosts (Xiaohongshu, Xigua, Haokan, Zhihu, AcFun, Pear Video),
    fixes link shapes yt-dlp does not understand (`normalize`: Xigua ids), follows an `xhslink.com` short link once
    (`expand`) and words the hint when a site wants cookies;
    `haokan.py` downloads Haokan videos from the address in the phone page (yt-dlp has no extractor); Xigua links are tried on Douyin first (same id, f2, no cookies; the web page is a bot check); no feed
    for these sites; details and what was tested in
    `docs/CN_PLATFORMS.md`
  - `accounts.py` + `scan.py` the videos of one Douyin account (owner, 2026-10-18: follow a channel, and a scanner;
    Kuaishou and Weibo dropped on 2026-12-28: "Bỏ weibo và kuaishou đi, tập trung bilibi và douyin"): `accounts.fetch`
    reads a Douyin account (f2 signs it); `watch.py` follows such an account (kind `account`, target
    `<site>:user:<id>`, `accounts.identify` reads the link); a source followed earlier on Kuaishou or Weibo is deleted at start with its unpicked videos (`db.DROPPED_SITES`,
    owner 2026-12-28: "xoá Kuaishou ở phần following"; a video picked for Content stays). `scan.py` is the Scan screen's engine (one platform of YouTube, Bilibili,
    Douyin, TikTok, Facebook + mode account / hashtag / keyword, 1–10 lines, a background job read by polling; a finished scan is
    kept by `scan_history.py`, nothing made). Every row carries `hot` (`hot.py`) and `language`. Filters, all optional, because a scan of every
    language and age was too thin to find a video in (owner, 2026-12-28): a keyword filter (titles that hold every
    word), the video's language (`lang`, one of `language.LANGUAGES`, from the title) and "posted within" (`days`, 0 / 7 /
    30 / 90; a row with no date is kept). The job keeps `read`, the count before the filters. A scan reads one batch
    per line (100 by default); the page asks for the next one as it is scrolled (`scan.more`, `POST
    /api/scan/{id}/more`; owner, 2026-12-29: "tôi cần cứ kéo xuống (scroll down) thì load liên tục"), from `offset`
    with the same lines and filters, keeping the rows so far, up to the 1000th video of a line (owner, 2026-12-28:
    "quét 100 video 1 lần"); the job that goes on takes the place of the one before. `scan.stop` ends a job at once
    with the rows it has: the line being read finishes in its thread and its answer is dropped. Since the redesign of
    2026-12-29 the app sends `days` only for a YouTube keyword asked through the API key and never `lang` or
    `keyword`: it filters what was read, so another filter needs no new scan. yt-dlp lists start at the offset (`playliststart`); Douyin and Bilibili
    searches and Douyin accounts read the earlier pages again; a TikTok tag page is scrolled (`tiktok.MAX_SCROLL_IDS`)
    and only the batch is read video by video; Facebook shows a visitor about 30 and no more. Since 2026-12-29 (owner: "Phần quét phải chọn
    platform rồi tìm, không tìm cùng 1 lúc như vậy, nếu ở platform trung quốc thì phải dịch sang tiếng trung rồi hẵng
    quét") the app scans one platform at a time, as a table with a # column, up to 1000 videos in one go (`LIMITS`;
    Bilibili is read 100 at a time, `PAGED`, until its search gives fewer hits than asked: `trending.Batch.hits` counts
    them before `usable` drops reposts and paid videos; the others in one read). One Bilibili scan reads at a time, the
    others wait in the order they were started (`_bilibili_turn`); videos Bilibili refuses for too many requests (`trending.Blocked`) are read again
    one at a time after a pause (`RETRY_WAITS`), and those still refused are counted (`Batch.blocked`) and said in the
    scan's errors (QA 2026-12-29: three at once kept 51 of 197 videos without a word); a Douyin or Bilibili keyword is first put into
    Chinese by `zh.py` unless the scan says `translate: false` (the owner's switch, for English words that Douyin uses
    as they are), and the job keeps `translated` (word → Chinese words searched). YouTube / Bilibili go through yt-dlp and `trending.py`; Douyin
    keyword and hashtag through its own search, f2-signed with a douyin.com login, or its public `so.douyin.com` search
    page in a headless Chrome with no account; TikTok scans accounts and hashtags (`tiktok.py`), Facebook keywords and
    Pages (`facebook.py`, a Page with the owner's Facebook cookies). A scan can name a country (`country`, one of `market.COUNTRIES`): a YouTube
    keyword then goes through the owner's YouTube API key in that country (`_youtube_in`) when a key is set, and the
    app shows titles in the country's language for the other platforms (an account is shown whole)
  - Features from Poiiky's "Xưởng Video" (owner, 2026-12-29: "Làm hết cả 6 cái"): `zh.py` puts keywords into Chinese
    (or Vietnamese) with Claude Haiku on the dubbing key (`llm.ask_json(light=True)`, the owner's pick for the Market's
    translations), cached in the `word_tr` table; translating a search word is not judging an idea. `trends.py` the
    Trending screen (owner: "thêm 1 tab trending để hiện cách từ khoá đang trending trên các nền tảng"): one board at a
    time, read at most every 30 min, the last good read kept on an error, the rank at the read before: Douyin's hot
    board (f2), Bilibili's hot words (`s.search.bilibili.com/main/hotword`), Baidu's realtime board, Toutiao's hot board,
    Google Trends for a country (YouTube has no list since its Trending page closed) and TikTok's hashtags from Creative
    Center (`tiktok.trending_tags`: a visitor sees 3 a country, and the page's "View more" button sends a visitor to
    the login page, so it is pressed only with the owner's TikTok For Business cookies, `tiktok.signed_in`). A word opens a scan of it (`SCAN_SITE`: Baidu and
    Toutiao on Douyin, Google on YouTube) or is copied (owner, 2026-12-30: "cho 2 nút, 1 là mở trong quét 2 là chép
    riêng"). No board gives its past, so every read is kept in `trend_word` (first and last seen, best rank and heat,
    reads; 45 days) and the engine reads the China boards every 30 min on its own (`keep_reading`); a window (`WINDOWS`
    24h, 72h, 7d, 30d; owner: "tất cả từ khoá hot trending 24h trước, 72h trước, 1 tuần và 1 tháng trước") lists every
    word seen in it, and `since` says how far back Motio remembers. `scan_history.py` keeps the last 200 finished or failed scans (`scan_run`; `GET /api/scan/{id}` falls back to it
    after a restart), reopens one
    and compares a scan with the same scan before it (gain and gain per hour of each video, `fresh` for a new one).
    `batch.py` many links (or Scan rows) downloaded under a batch name; `connector._download` gives a video known only by its link the
    title, account and length of its download (`db.fill_clip`) and writes `batch` into the file's state and `drive.copy_in` puts the video in `Motio/<batch>/`. `jobs.py` one board of downloads, Drive copies,
    dubs and their parts, optimize jobs and scans, counted by status; a failed download can be tried again.
    `tools.py` Settings → Tools: FFmpeg, ffprobe, JavaScript runtime, Chrome, the listening program and model (tinyasr's
    files, or Whisper's) and the separation model on disk, where listening runs (tinyasr: CPU; Whisper: CPU, GPU, Apple
    Silicon, and a GPU it cannot use with the reason), and "Download models now" in a thread. `db.set_clip_saved` / `list_saved_clips` "Save for later" (`clip.saved_at`),
    nothing handed to Content
  - `bilibili_dl.py` a Bilibili video through the site's own JSON API (guest, `wbi/view` + `wbi/playurl`, one mp4 up to 720p with its
    sound; `BV…`, old `av<n>`, `?p=`, `b23.tv`): yt-dlp's Bilibili extractor no longer reads the video page (2026-10-23, also on the newest
    release), so `search.download` tries yt-dlp first (a cookie session may still work) and falls back to this; a series, a film or a
    live link keeps yt-dlp's own answer
  - `facebook.py` Facebook video search for a keyword (owner, 2026-12-28: ideas from Vietnamese Facebook; a keyword is
    read at most every 3 h by the scheduled round, `SEARCH_REST`): `facebook.com/watch/search/?q=` shows a signed-out
    visitor a login wall, but the page it sends already carries the ids of the videos it found (`"video_id":"…"` in its
    HTML, checked live 2026-12-28 from a cloud machine: "nấu ăn" gave about ten). `chrome.py` opens the page, nothing is
    clicked and no login or captcha is solved; each id is then read by yt-dlp on its public `watch/?v=` page (title,
    author, views, reactions, length, date). `/reel/<id>` and a Page's videos ask for a login, so a Page (`facebook.com/
    <name>` or `profile.php?id=`, kind `channel`) is read with the owner's own Facebook cookies (owner, 2026-12-28):
    `search.site_cookies("facebook.com")` must hold `c_user` (a signed-in session), else a clear error and no browser;
    `chrome.evaluate(cookies=, cookie_domain=)` sets them for `.facebook.com` only, in the throwaway profile, then the
    Page's `/videos` (then `/reels`) page is read the same way. Not run live with a real login. No id at all is reported
    on the source as an error, since Facebook changes its pages often. `reels_videos` reads the Reels tab of the owner's own session (cookies.txt) for the Market
  - `tiktok.py` TikTok accounts (`account_videos`, 2026-12-29) and hashtags (owner, 2026-12-28): an account is its
    `tiktok.com/@name` page in a headless Chrome, its own `/api/post/item_list/` answers kept by the same `HOOK`, scrolled
    as deep as asked and sorted by date (pinned videos come first on the page), because from the owner's PC every run of
    yt-dlp's account extractor ended in "Failed to parse JSON" (TikTok's list answer was empty). yt-dlp's tag and search
    extractors are empty without a session, but
    TikTok's `tiktok.com/tag/<name>` page in a headless Chrome links its first videos as `/@user/video/<id>` (live
    2026-12-28, no account: "#nauan" gave 30). Each video's numbers (title, author, views, likes, comments, length, date,
    cover) come from the answers the page's own `/api/challenge/item_list/` requests get: `HOOK`, passed as
    `chrome.evaluate(before=…)`, keeps a copy in the page, Motio sends no request of its own. Only a video without those
    numbers is read by yt-dlp on its own page, because from the owner's Windows PC (home, France, 2026-12-28) TikTok
    answered every yt-dlp video page with "Unexpected response" while the tag page gave 30 videos with numbers. The owner's tiktok.com
    cookies are set if they exist, never needed. Followed as kind `search`, site `tiktok` (`#tag` or the tag link); the Market's `trending_videos(country)` reads the 3 hashtags TikTok
    Creative Center's hashtag tab shows a visitor for a country over 7 and 30 days (its video tab falls back to the US and
    asks for a login since 12/2026, checked from a home connection; `&industry=` in the link changes nothing for a
    visitor, 2026-12-30), then each hashtag's tag page the same way (150 videos each), the last 30 days, most viewed first. A tag page is the same in every country and TikTok gives a visitor no country per video (`locationCreated` empty), so the
    Market keeps only videos of the last 10 days whose text TikTok detected as the country's language (`textLanguage`,
    `market.LANGUAGE`), drops TikTok's LIVE paid-partnership ads (`_PROMO`), and sorts by views per hour since posting
    (a tag page lists the hashtag's all-time top, so by total views month-old videos led; owner 2026-12-29: "nó không
    đúng với các trending hiện nay"). A visitor gets no per-country video chart (Creative Center: 3 hashtags; Explore:
    a mixed-country feed), so this stays "rising in this week's 3 hashtags", not TikTok's own trending; when nothing is left it
    says so with the hashtags, never fills the list with other videos (owner, 2026-12-28: Vietnam showed French LIVE ads
    152 days old, because the visitor's top hashtags there were #liveiseasy and #justgolive)
  - `watch.py` followed YouTube channels/playlists, Bilibili spaces, TikTok accounts (`tiktok.com/@name` or a bare
    handle, kind `channel`, read by `tiktok.account_videos` in Chrome with views, likes, comments and date, no login;
    owner 2026-12-28: TikTok by account only), saved searches (YouTube, Bilibili, Facebook;
    `check_all(auto=True)` is the scheduled round and skips a source read in Chrome (`BROWSER_SOURCES`: Facebook keyword
    or Page, TikTok hashtag) less than 3 h ago, "Check now" reads it at once) → `clip` rows ("New videos"); an account's page (`/clips/:id`,
    `GET /api/watches/{id}/videos`, `account.tsx`) lists every video seen from it by upload day: YouTube upload times come
    from yt-dlp's flat list with `approximate_date` ("3 days ago" read as a time; without it every video of a followed
    channel showed "1 minute ago", the time Motio first saw it, and was scored as a week old) and the channel's /
    playlist's RSS feed, Bilibili's from the video page, a video with no time
    goes last under "Date unknown". Following is accounts only (`ACCOUNT_KINDS`: account, channel, space, playlist;
    owner, 2026-12-29: "phần đang theo dõi bây giờ tập trung là theo dõi account trên các nền tảng, vì nó duplicate với
    douyin và bilibili ở phần thị trường", and on the card "Chỉ còn tài khoản"): a followed list (kind `trending`) and a
    saved search (kind `search`) are no longer in the round nor shown, the Market shows the lists and Scan searches
    keywords; `POST /api/watches` refuses them; saved rows stay in the database and `check_all([id])` still reads one.
    Following's endless scroll: `POST /api/watches/more {watch_id?}` → `watch.more` shows again the videos stored as
    "old" when an account was added, then reads each account `MORE_STEP` (20) videos deeper than it holds (`check(w,
    depth=…)`, 300 at most; a Facebook Page has no more), storing them as new
  - `market.py` + `youtube_api.py` the Market (owner, 2026-12-28: "phải lấy các video trending, xu hướng từ các
    nguồn như Youtube, bilibili, Tiktok, Facebook reels để đánh giá được thị trường", "phải chia theo quốc gia nữa nhá"):
    one country at a time (`COUNTRIES` FR, DE, VN, US, CN), each a few lists keyed `<site>:<country>[:<category>]`:
    `youtube:FR:0` YouTube's most popular videos in that country for one YouTube category (`youtube_api.most_popular`,
    `videos.list chart=mostPopular regionCode=`, the owner's own key `YOUTUBE_API_KEY`, 1 quota unit a read; YouTube
    removed its Trending page on 2025-07-21), `tiktok:FR` the videos of the hashtags TikTok Creative Center shows as trending in that
    country over 7 days (`tiktok.trending_videos`: the hashtag tab in a headless Chrome as a visitor, 3 hashtags, its
    internal API is not called; then each tag page; it answered a cloud machine on 2026-12-30), `facebook:reels` the Reels tab Facebook shows the owner's own account
    (`facebook.reels_videos`, cookies.txt, a second account is safer; Facebook's pick for that account, not a country's
    chart), and `bilibili:popular` (`trending.market_pool`). Douyin left the Market on 2026-12-30 (owner: "phần thị
    trường không cần phải có douyin, vì tôi có nick douyin và app douyin hàng ngày"): its hot words are on Trending.
    Bilibili and TikTok are windowed (`WINDOWED`, owner 2026-12-30: "những video nhiều lượt xem nhất trong vòng 24h
    trước, 72 giờ trước, 1 tuần trước, 1 tháng trước"): each read keeps a pool of the last `POOL_DAYS` (30), the top 200
    of each window and up to 900 in all, earlier reads' videos included, and `view(window=)` shows the videos posted in
    the window, most viewed first (`windowed` on the list; no endless scroll). AcFun, Pear and Haokan are not in the
    Market (still followable). A list is read in a background thread when someone looks at it and it is older than
    `REST` (3 h) or on "Refresh"; `db.market_save` keeps the ranked list (`market`, `market_rank`) and the rank each
    video had at the read before, so the app shows new and climbing videos (the first read shows none as moved); a
    failed read keeps the last list and its error. New videos are stored with status `market`, so they stay out of
    Following's "New". `GET /api/market/options` (`tiktok_login`: the app says when TikTok is read as a visitor),
    `GET /api/market?country=&category=&force=&window=`. Endless scroll (owner,
    2026-12-29: "tôi cần cứ kéo xuống (scroll down) thì load liên tục như douyin top pick", "cả ở phần thị trường
    nữa"): `POST /api/market/more {key}` → `market.more` appends the next videos to one list (`db.market_append`,
    ranks go on, none counts as new or moved): YouTube deeper into its chart (200 at most); the windowed lists and
    Facebook have no more; a list holds 300 at most and the next scheduled read starts it over. The Bilibili list gets a Vietnamese line
    under each title (`translate.py`, below). `youtube_api.search` is
    the YouTube keyword search in one country (`search.list regionCode= relevanceLanguage=`, 100 units), which Scan uses
    when a key is set. The key goes in the query string to googleapis.com only; an error carries Google's reason, never
    the URL
  - `growth.py`, `topics.py`, `google_trends.py` how videos and topics grow (owner, 2026-12-29: "cái quan trọng nhiều
    khi không phải lấy video nhiều view nhất, mà tìm được niche giữa các trends đang hot dần dần", then "Implement cả
    google trends API luôn"). No model call. Every Market read keeps each video's view count in `clip_views` (12 kept,
    a count within 15 min of the last replaces it); `growth.annotate` adds `vph` (views/h since posted), `vph_now`
    (views/h between the last reads at least 30 min apart), `speedup` (now ÷ lifetime, from 6 h old), `outlier`
    (views ÷ the channel's median: `channel_base`, filled for YouTube channels after each YouTube list read by
    `youtube_api.channel_medians`, about 2 API units a channel once a day, newest 48 h of uploads left out; otherwise the
    median of the channel's videos Motio has seen, from 5) and `reach` (views ÷ followers, TikTok tag pages give them).
    Rows carry `channel_id` ("<site>:<id>": YouTube channelId, Bilibili mid, TikTok uniqueId, Douyin sec_uid),
    `followers` and `tags` (YouTube's own tags, JSON). `topics.rising` groups a country's Market videos by tag (title
    hashtags, YouTube tags, the TikTok hashtag or Bilibili category; #fyp and the like left out; 2 videos at least),
    sums their views/h now, compares with their lifetime rate, counts videos beating their channel and flags a niche
    (5 videos at most, picking up or beating their channel). `google_trends` reads Google's public "Trending now" feed
    (`trends.google.com/trending/rss?geo=FR`, no key, once an hour per country, not CN): Google's official Trends API is
    an alpha for approved testers and gives interest over time, not today's rising searches. `GET
    /api/market/rising?country=&category=&force=`. Checked live from a cloud machine on 2026-12-29: Bilibili popular,
    TikTok FR tag pages and the FR feed read fine; YouTube medians only against a fake API. TikTok Creative Center's
    keyword tab is not shown to a visitor (checked in the owner's Chrome on the home PC, 2026-12-29) and its keywords
    come from ads, so it is not read
  - `dub.py` the French dub (owner, 2026-12-29): one row per film in the `dub` table, files in `data/dubs/<id>/`, one
    worker thread. Steps `download` (yt-dlp, or the connector's copy of a picked video) → `drive` (owner, 2026-12-29:
    "trước khi lồng tiếng down bản gốc về google drive đã": the original film and an info.json go to
    `Motio/<date> <site> <title> - dub-<id>/` in My Drive through `drive.py`; a picked video already uploaded is not
    sent twice; not signed in = the dub goes on and says so; a failed upload stops the dub there and Make again sends
    only what is missing) → `transcribe` (`asr.py`) →
    `translate` (Claude through `llm.ask_json`: French lines sized to each slot, speakers, title, tu/vous) → stop for
    review when the owner asked for it (`status` "review": the app edits lines, speakers, voices before any voice is
    paid for) → `voice` (`tts.py`, one ElevenLabs voice per speaker) → `background` (`separate.py`, the film without its
    voices) → `mix` (numpy, in windows; a line too long is read up to 1.25× faster, the background ducked under it) →
    `render` (libx264, French captions burned in through `captions.py` or not, `.srt` always, `subtitles.py`). The
    download also keeps a still of the film (`cover.jpg`) for the app's list; a dub made before 2026-12-29 has none. `edit()`
    marks the first step a change makes stale, and Make again starts there. Covering the source: a band over its own
    subtitles (blurred and darkened, or a flat colour) and up to 4 boxes over a logo that stands still (FFmpeg
    `delogo`), applied only where the owner saved them on that one film, never carried to the next; "Find"
    (`findbox.py`, `POST /api/dubs/{id}/find`, owner 2026-12-29, brought back from the old "Xoá logo" tool deleted in
    97cc225) proposes them and saves nothing. It reads 24 frames inside the spoken lines (the script's, else what
    Whisper heard), counts a row's letters from the frames that have them (a subtitle is up in a quarter of the frames),
    and finds logos in colour (red letters), a line of text as one box and a column of letters down one side
    (QA 2026-12-29 on a real Douyin film: the bottom subtitle, red warning words and a vertical line were missed).
    A box is at most 60 % wide and 40 % tall, or 12 % wide and 80 % tall for such a column: `findbox.fits`, which
    `clean_delogo` checks too, so every box Find gives can be saved (PC test 2026-12-30: a 48 % column was refused). What the owner sets per film after Poiiky's "Việt hoá 1-Click"
    (2026-12-29): the tone of the translation (`style`), the sound (voice and background volume, ElevenLabs speed,
    pitch, loudness -14 LUFS), caption colours and outline, the original line above the French (`bilingual`) and his
    own logo in a corner (`logo`, one picture `data/dubs/logo.png`); a new dub starts with the last dub's sound,
    captions and logo (`CARRY`). Left out on purpose: removing music "to dodge copyright", automatic or batch covering,
    voice cloning, several languages at once. Parts are cut
    from the dubbed film afterwards ("lồng tiếng nguyên phim rồi cắt phim ra sau"): split every N s, or Claude suggests
    62-90 s moments, or the owner adds them; each part ends on a French line end, 5 s to 15 min, `wide` (the film's
    own frame) or `tall` (1080×1920, the film centred on a blurred copy, an optional title). API under `/api/dubs`;
    files reach the app through `/media/` links signed per file (`api.media_url`), never the token in the address
  - `asr.py` listening, cached as `<film>.transcript.json` (`language`, `engine`, `segments`). **tinyasr** by default
    (owner 2026-12-30: "Thay thế tinyasr cho whisper ở trên máy windows và dùng cái này cho motio thay vì whisper"):
    github.com/dkaraush/tinyasr (Apache-2.0; int4 Zipformer recognizers of 30-40 MB, 75 languages, Silero VAD, tinylid
    for the spoken language), pinned at `TINYASR_REV`. The engine runs `motio-asr` (asr/, a Rust command around the
    library, built by `tools/build_asr.py`, which fetches only the library's sources at the pin; bundled in `bin/` next
    to FFmpeg) as its own process, so a stuck run is killed at `time_limit` and a crash leaves the engine up: `detect`
    (tinylid over the speech of the first 3 min, among the languages tinyasr has, unless `ASR_LANGUAGE` names one), then
    `transcribe` (one JSON line of timed words per piece). `lines()` turns the words into Whisper-like segments: a new
    line after a 0.8 s pause, at a sentence end once a line lasts 1 s, at a comma after 4 s, anywhere after 10 s. Model
    files download from raw.githubusercontent.com at the pin into `data/models/tinyasr/<rev>/`, the .gz checked against
    `TINYASR_FILES` (SHA-256) and unpacked; a first Chinese dub fetches 43 MB (VAD, tinylid, zh). The other Python
    bindings on PyPI (`tinyasr`, GPL-3.0, no Windows wheel, an older library version) were not used. Measured
    2026-12-30 in a cloud container (4 cores) on two Bilibili films in Mandarin, 142 s and 366 s: tinyasr 5 s and 11 s
    with the language found (zh, p 0.97 / 0.95), faster-whisper large-v3-turbo CPU int8 77 s and 251 s; the words were as
    good on both, each with its own mistakes (no reference text), tinyasr with punctuation, its lines longer (median
    2.9 s against 1.6 s). `ASR_ENGINE=whisper` (Settings → Dubbing → Listening) brings Whisper back:
    Whisper: mlx-whisper on a Mac, faster-whisper elsewhere (`WHISPER_MODEL`, large-v3-turbo by default). faster-whisper
    gets the 16 kHz samples as an array (`samples()`), because PyAV 19 fails on `open(metadata_errors=)` with a path
    `faster_device()`: the NVIDIA card with the best type it runs (`get_supported_compute_types`: a GTX 10xx has no
    float16), and only when the CUDA 12 libraries load (cuBLAS 12, cuDNN 9); a card that fails one second of silence or a
    film leaves Whisper on the CPU (int8) until the engine restarts (owner's PC, GTX 1050, QA 2026-12-29: every dub
    failed; owner: "ok dùng CPU trước đi"). `device_state()` says where it runs, for Settings → Tools
  - `optimize.py` + `optimize_presets.py` the algorithm optimizer (owner, 2026-12-29: "implement vào motio ... phần tối
    ưu thuật toán từ poiiky ... làm full như trên đi"): one row per job in the `optimize_job` table, files in
    `data/optimize/<id>/` and logos in `data/optimize/logos/`, one worker thread. Ported from POIIKY Xuong Video 2.6.8's
    `/api/remix` page: six platform cards with their `selectPlatform`-resolved presets, five quick presets, the picture
    and sound filter builders, metadata/trim/encoder options, random timeline shuffle after 20 s, optional keep-first-N
    seconds, logo overlay, multi-layer drawtext overlay, a 4-second preview with the same graph, batch jobs and a stop
    flag. The platform guards (no cross-platform geometric warps, noise/temporal-blend budgets, no default upscale,
    adaptive CRF/maxrate, yuv420p/even dimensions) are kept from the source; the audio flags that POIIKY had disabled
    are replaced by safe equalizer/compressor/all-pass versions, and an AAC failure retries without sound. CPU libx264
    only. API under `/api/optimize`; files reach the app through signed `/media/optimize/...` links. Real-FFmpeg tests
    cover all 20 presets plus preview/render, logo+text, skip, half-split and shuffle. The old 27-filter `/api/filters`
    service is not wired into this screen; a job can reuse its source (`source_job_id`) but copying its output as a new
    source is not a separate library entry. The screen (`pages/optimize.tsx`) is drawn in the app's look of 2026-12-29
    with `PageHead`, `Section`, `Chip` and the shared form/button controls; no legacy Studio parts remain
  - `separate.py` MDX-Net ONNX (UVR-MDX-NET-Inst_HQ_3, sha256 in the code) for the background without voices,
    downloaded once to `data/models/` · `llm.py` Claude through the `anthropic` SDK (`ANTHROPIC_API_KEY`, `LLM_MODEL`),
    used only by `dub.py` and `translate.py` · `translate.py` Vietnamese titles for the Market's Douyin and Bilibili
    videos (owner, 2026-12-29: "sẽ có dòng chữ nhỏ tiếng việt dưới titre mỗi video", by "Claude Haiku, dùng khoá lồng
    tiếng"): after a read or a "more" of those lists, the titles with no `clip.title_vi` go to Claude Haiku 40 at a time
    and are kept, so each is translated once; no key or a failure only leaves the line out · `tts.py` ElevenLabs (`ELEVENLABS_API_KEY`, `ELEVENLABS_VOICE_ID`, `ELEVENLABS_MODEL`) ·
    `captions.py` caption strips drawn with Pillow · `subtitles.py` `.srt` with French typography
  - `connector.py` + `connector_auth.py` the connector for Claude (owner, 2026-12-25: videos are made in a Claude project,
    Motio only finds and hands them over; served from the home PC through Tailscale Funnel since 2026-12-29, or a server): an MCP server (official `mcp` SDK, Streamable HTTP) inside
    the engine at `/mcp`, off by default (`CONNECTOR_ENABLED`, every connector path 404 while off). `Dispatch` sends only
    `PREFIXES` to it, so `/api` keeps the engine token. Eleven tools: `list_new_videos`, `list_trending`, `list_sources`,
    `check_sources`, `pick_video` (note, `lang` fr/de), `get_idea` (idea card with the source's subtitles as text; marks
    the pick taken), `mark_done` (https link), `get_video`, `list_dubs`, `get_dub`, `list_picked`; none
    posts, deletes, changes a setting, makes a video or spends money (a dub starts only from the app). `get_dub` links
    the dubbed film, its `.srt` and each part: the file is hard-linked (or copied) into `data/connector/dub-<id>/` first,
    so `/dl/` stays confined to `data/connector/`. A pick sets `clip.picked_at` (the app's "Pick for Content" button does the same) and downloads once into
    `data/connector/<sha1(id)[:16]>/` with the source's subtitles when it has some; `get_video` gives `/dl/` links signed
    with an HMAC of the engine token, one hour, confined to that folder. Sign-in: Motio is a one-person OAuth server
    (`connector_auth.Provider`): claude.ai / claude.com redirect addresses only, a password page (`CONNECTOR_PASSWORD`,
    ≥ 12 characters, 5 tries per 15 min), PKCE, 1-hour access + 30-day rotating refresh tokens stored as sha256 in
    `connector_token`; "Sign out everywhere" = `POST /api/connector/revoke`. The MCP app is built lazily for
    `CONNECTOR_URL` and rebuilt when it changes; its lifespan runs in the engine's lifespan (`Connector.running`). Tools
    return a dict, which the SDK sends as JSON text (no structured content). Runbook `docs/CONNECTOR.md`
  - `drive.py` downloads into the owner's Google Drive (owner, 2026-12-28, Drive API on the owner's word): httpx, no
    extra package. Google's device flow with the owner's own OAuth client (`DRIVE_CLIENT_ID`, `DRIVE_CLIENT_SECRET`,
    scope `drive.file`), refresh token in `settings.json` (`DRIVE_REFRESH_TOKEN`, a secret). `copy_in` uploads a
    finished connector download (video, subtitles, `info.json`) to `Motio/<date> <site> <title> - <hash>/` in My Drive:
    resumable upload in 16 MiB chunks, then Drive's size and md5 must equal the file's (a different copy goes to Drive's
    bin). Titles are cut to safe names and escaped in Drive queries. Folder ids are cached in memory only. The download
    stays in `data/connector/` for the connector's links. `connector._to_drive` records the upload in the download's
    `state.json` (`drive`: folder, link, file ids; a failed try keeps what is already up so the next sends only the
    rest); `connector.fetch` is the app's "Download to Drive"; a pick in the app starts the download once signed in.
    API: `GET /api/drive`, `POST /api/drive/sign-in`, `/sign-in/check`, `/sign-out`, `POST /api/clips/{id}/download`.
    Runbook `docs/GOOGLE_DRIVE.md`
  - `i18n.py` engine messages in the UI language (`tr`, Vietnamese in `VI`, `UI_LANG`); `tests/test_i18n.py` fails when
    a message has no Vietnamese or a Vietnamese entry is no longer used
  - `api.py` the JSON API the app calls (token in the `Authorization` header): health, state, settings, followed sources,
    clips (pick with note and language / unpick / hide / seen, `sort=hot|new`; an empty `note` removes the note, a
    pick with none keeps it), picked videos by state (`/api/picked`),
    the Market (`/api/market`), Scan jobs, connector status, dubs (`/api/dubs`, `/api/voices`) and the signed `/media/`
    links to their files (HMAC of the engine token per file, 6-12 h, only inside `data/dubs/`); the scheduled check of
    followed sources. One page needs no token: `/embed/youtube/<id>`, YouTube's player in an http page, because the
    player answers "Error 153" with no Referer and the macOS app's page (tauri://localhost) sends none (checked
    2026-12-28 in Chromium)
  - `__main__.py` CLI: `watch`, `check`, `clips`, `engine` (the default; the engine moves into its data folder first, since the
    desktop app starts it in `C:\Windows\system32` or `/`, where a temp file cannot be written). Only one engine runs on
    a data folder: it holds `engine.lock` there (`lock_data`, an OS lock that ends with the process), and a second one
    prints `{"event": "error", "message": …}` in place of the ready line and exits with code 3; the app shows that
    message. Two engines on one folder share one SQLite file: on Windows the app that the installer reopened after an
    in-app update started its own engine next to the background one (2026-12-29)
- `app/` — Tauri 2 + React + TypeScript desktop shell. Redesigned on 2026-12-29 after Douyin's Top picks page (owner: "bỏ
  các cái hàng ngang cho từng source như này đi thiết kế kiểu khác nhé, sao cho hiện 1 source 1 lúc thôi", then "ok
  đấy, bạn implement cho tôi đi" on the drawn design): one dark look (the ten themes and the font choice are gone), a
  rail on the left, one source at a time, small covers seven in a row at 1440 px; the rules are in `docs/DESIGN.md`.
  - `pages/`: `market.tsx`, `clips.tsx` (Following), `account.tsx` (one account, a date line where the day changes),
    `scan.tsx`, `picked.tsx`, `dubs.tsx` (the films), `dub.tsx` (one film), `settings.tsx`
  - `components/`: `page.tsx` (sticky head, tabs, chips, filters menu, search box: every screen starts from these),
    `video-grid.tsx` (the cards and the large first one), `viewer.tsx` + `video-player.tsx` (a video in its site's own
    player), `use-browse.ts` (what is shown, the cursor, keys J / K / arrows / Space / P / X; opened and skipped
    videos are remembered in `localStorage` and hidden), `endless.tsx`, `pick-bar.tsx`, `dub-*.tsx`, `ui/` (shadcn on
    Base UI)
  - `lib/`: `api.ts` (client and types), `engine.tsx`, `store.ts` (what the app remembers), `scan.ts` (what was typed →
    one scan per platform, CSV), `stable-order.ts` (videos keep their place while a list loads more), `video.ts`
- `deploy/` + `Dockerfile` — Hetzner server stack (engine + optional Postiz + Caddy), runbook `docs/DEPLOY.md`.
- `tools/windows/motio-server.ps1` — runs the installed engine 24/7 on a Windows PC at home (`docs/WINDOWS_SERVER.md`).
- `tools/` — dev and build scripts (`build_engine.py` freezes the engine for the installers). `docs/` — plans and notes.
- `.claude/skills/motio-dev/` — the dev playbook skill (workflow, gates, ship, release, server rules).
- `data/` — runtime data (SQLite, cache, the connector's downloads). Never commit.
- `.env` — secrets. Never read, print, or commit it.

## Longer notes

### Trending

- Trending (owner, 2026-10-16; shown in the Market since 2026-12-28): videos by category or tag from Chinese video platforms
  (Bilibili by category or tag; Douyin's home feed is a fresh draw, not
  a ranking, with no category; Kuaishou and Weibo were dropped on 2026-12-28; Xiaohongshu, Xigua and Haokan have no public list).

### Douyin

- Douyin: `motio/douyin.py` downloads public videos with the `f2` package (Johnserf-Seed/f2, Apache-2.0), added on the
  owner's go of 2026-10-02 (what it does, the test results and how to bump f2: `docs/DOUYIN_F2.md`). f2 is a pinned
  dependency and does Douyin's request signing (`a_bogus`, `msToken`, `ttwid`); never copy that signing code into this
  repo, so a newer f2 brings the new signatures when Douyin changes them. Douyin has to say why a post is gone (removed,
  private, photos) for the download to be final; every other failure (offline, signature out of date, a 403, an answer
  with no post and no reason) falls back to yt-dlp on the plain `douyin.com/video/<id>` link (the id comes from
  `douyin.find_id`, which follows a short link once; `search.download` hands it to f2 and builds the link from it), whose
  extractor needs fresh browser cookies (a guest session is enough). When f2 could not connect at all (`douyin.Unreachable`), yt-dlp still gets its turn, but if it fails
  with its cookie hint the error says "Could not connect to Douyin" instead (yt-dlp asks for cookies even when offline;
  any other yt-dlp error is shown as it is); a link with no id that cannot be fetched without a connection stops there.
  The Scan screen's Douyin keyword search (`douyin_feed.search`) has two readers. Douyin's own search API is signed by f2
  (`_search_page`: f2 has the endpoint and the `PostSearch` model but no crawler method, so Motio calls its signing
  helpers — still nothing copied), and that answers an anonymous session with `status_code 2483` ("please log in
  first"), so it is used only with the owner's own douyin.com cookies. With no account, `search_web` reads Douyin's
  public search site `so.douyin.com` in a headless Chrome (`chrome.py`): the page's own unsigned search request is made
  from the page context, so the result cards are the same `aweme_info` rows; a plain HTTP client gets the anti-spam
  answer and a browser that keeps the "HeadlessChrome" agent gets the captcha page, hence the real reduced user agent
  and the page-context request. Both paths report a login or a browser check; no captcha or fake session is ever made.
  Both paths are checked live on the owner's Mac: the signed path with the owner's own douyin.com cookies (2026-10-19:
  20 rows for "美食", 10 for "旅行") and the browser path with no account. On macOS 27 another app cannot read Chrome's
  cookie store even with Full Disk Access, so the cookie file exported from inside Chrome is the cookie source there.
  f2 is imported lazily and once, in a background thread that `_f2()` waits for 15 s at most (importing it asks Douyin
  for an `msToken`, and f2 itself retries for ~135 s when packets are dropped; the load goes on and is used by the next
  download if it ends well; a failed import is not started again for two minutes), its logger
  is parked on a `NullHandler` so it makes no `./logs` folder, it gets empty stand-in modules for `browser_cookie3` and
  `execjs` (not installed: LGPL cookie-store reader and a JavaScript runner for livestreams), and tests switch it off
  (`conftest.py`). f2 does not check TLS certificates, so a stream link from its reply is fetched only when it is https to
  a public address, redirects included; keep that check when touching `_save`.
