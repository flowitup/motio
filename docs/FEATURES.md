# Features

What each part of Motio does. Setup and settings are in the [README](../README.md).

Motio finds video ideas and hands the ones you pick to the Claude project "Content", which makes the videos. Motio
makes no video and calls no AI model.

## Finding videos

- **Trending**: videos by category or tag from Bilibili (16 categories, popular, weekly, free tags), plus Douyin's
  hot board, Featured tab and home feed (fresh draws), and AcFun / Pear Video lists. Kuaishou and Weibo were dropped
  (owner, 2026-12-28). Original
  uploads only; no login. They are followed sources like any other and show in the Feed.
- **Followed**: follow YouTube channels and playlists, Bilibili spaces, TikTok accounts (`tiktok.com/@name` or the
  bare handle) and hashtags, Facebook Pages, saved searches on YouTube, Bilibili and Facebook, and Douyin accounts. Motio checks them every `REFRESH_EVERY_MIN` minutes or on *Check now*. A new source shows its
  latest 10 videos, then only unseen ones. Bilibili spaces often need the browser-cookie setting. A source's page lists
  every video seen from it by upload day.
- **Scan**: one platform, by account, hashtag or keyword, 1–10 lines, with an optional title filter. The table sorts
  by views, likes or date; pick rows for Content, follow the accounts, or export a CSV. Nothing is saved until you
  pick or follow. Douyin keyword search uses your own douyin.com cookies, or reads the public search site in a
  headless Chrome (needs Chrome, Chromium or Edge installed).
- **TikTok and Facebook**: TikTok accounts and hashtags (`#tag` or the tag link) need no login. A Facebook keyword
  needs no login either; a Facebook Page is read with your own Facebook cookies (Settings → Browser cookies). Hashtags,
  keywords and Pages open the site's page in a headless Chrome (needs Chrome, Chromium or Edge), then read each video's
  public page; the scheduled check reads each at most every 3 hours, *Check now* at once.
- **Douyin** needs no login: Motio uses [f2](https://github.com/Johnserf-Seed/f2) first, then yt-dlp (which needs
  fresh browser cookies). Details: [DOUYIN_F2.md](DOUYIN_F2.md), [CN_PLATFORMS.md](CN_PLATFORMS.md).

## Handing over to Content

- The Feed shows how **hot** each video is (0-100, from its views per hour, likes and comments; no AI) and filters by
  platform, topic, language, minimum hot and posting date, hottest or newest first.
- **Market**: the Feed's first tab shows what is trending in one country (FR, DE, VN, US, CN): YouTube's most popular
  videos by category through the YouTube Data API (Settings → *YouTube API key*), the videos of the 3 hashtags TikTok
  Creative Center shows a visitor as trending in the country, the Reels Facebook suggests to the account in your cookies.txt (not per country), Bilibili and Douyin for
  China. Each video shows its rank and whether it is new or climbing; a list is read again after 3 hours.
- **Growth on the Market** (no AI): a video gaining views faster now than on average since it was posted shows
  "×3.2 now" (picking up), one far above its channel's usual views "×5 channel" (YouTube: median of the channel's
  recent uploads through the API key; TikTok: "×20 followers"). Order a list by list order, picking up or beats its
  channel. **Rising topics** groups the country's videos by hashtag or tag: views per hour now, speed-up, how many beat
  their channel, and a *Niche* badge for few videos that pick up; click one to see its videos. **Rising on Google**
  lists what people in the country search for more than usual today (Google Trends "Trending now"), with the news
  behind it; click a search to scan it. "Now" needs two reads of a list, 30 minutes apart at least.
- **Language filter** on Following and on Scan results: Vietnamese, French, German, English or Chinese, guessed from
  the title (no AI). A Scan in a country keeps that country's language; a YouTube keyword is searched in that country
  when a YouTube API key is set. Otherwise YouTube, TikTok and Facebook answer for the country of the machine Motio
  runs on.
- **Pick for Content** on a Feed video or on Scan rows, with an optional note and the video's language (French or
  German); in the focus view Enter picks at once in French. Click again to take it back.
- **Google Drive** (Settings → *General*): paste the ID and secret of your own Google OAuth client and sign in with
  Google ([GOOGLE_DRIVE.md](GOOGLE_DRIVE.md)). Each video you pick is then downloaded at once and uploaded to `Motio/`
  in your Drive, in its own folder with its subtitles and an `info.json`; Picked shows "in Google Drive" (a link to the
  folder), or a *Download to Drive* button to try again.
- **Picked** lists the picks by where they stand: waiting for Content, taken by Content, made into a video (with the
  link to Content's video).
- The Content project reads the picks through the **connector for Claude** (Settings → *Content*): it lists
  new and trending videos, picks one itself, reads the idea card with the source's subtitles as text, gets a download
  link, and marks the idea done.
  The connector never posts, deletes, changes a setting or spends money. Runbook: [CONNECTOR.md](CONNECTOR.md).

## French dub

- **Dub** (menu, or the *Dub* button on a picked video): paste a link, Motio downloads the film, puts the original in
  your Google Drive (when signed in, Settings → General), Whisper writes what is
  said, Claude writes French lines sized to each moment, and (by default) Motio stops so you can read them before any
  voice is paid for. Change a line, who says it, each speaker's ElevenLabs voice, then *Read the voice*. The French
  voices are laid over the film's own music and sounds (MDX-Net removes the old voices).
- **Captions & band**: French captions burned in or not (an `.srt` is always made), three sizes, and a blurred band
  over the film's own subtitles, placed by hand on that one film.
- **Parts**: the dubbed film is cut afterwards: every N seconds, Claude's suggested 62-90 s moments, or parts you add
  at the playhead. Each ends on a French line end; tall (1080×1920, the film on a blurred copy, an optional title) or
  the film's own frame.
- Keys in Settings → *Dub*. Content gets the dubbed film and its parts through the connector (`list_dubs`,
  `get_dub`).

## Servers

The engine can run 24/7 on a Hetzner server ([DEPLOY.md](DEPLOY.md)) or on a Windows PC at home over Tailscale
([WINDOWS_SERVER.md](WINDOWS_SERVER.md)). The app then uses it through Settings → *Remote engine*. The connector needs
the engine on a public https address (the Hetzner server behind Caddy).
