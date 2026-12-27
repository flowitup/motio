# Features

What each part of Motio does. Setup and settings are in the [README](../README.md).

Motio finds video ideas and hands the ones you pick to the Claude project "Content", which makes the videos. Motio
makes no video and calls no AI model.

## Finding videos

- **Trending**: videos by category or tag from Bilibili (16 categories, popular, weekly, free tags), plus fresh
  draws from Kuaishou, Douyin (home feed, Featured, hot board) and Weibo, and AcFun / Pear Video lists. Original
  uploads only; no login. They are followed sources like any other and show in the Feed.
- **Followed**: follow YouTube channels and playlists, Bilibili spaces, saved searches, and accounts on Kuaishou,
  Douyin and Weibo. Motio checks them every `REFRESH_EVERY_MIN` minutes or on *Check now*. A new source shows its
  latest 10 videos, then only unseen ones. Bilibili spaces often need the browser-cookie setting. A source's page lists
  every video seen from it by upload day.
- **Scan**: one platform, by account, hashtag or keyword, 1–10 lines, with an optional title filter. The table sorts
  by views, likes or date; pick rows for Content, follow the accounts, or export a CSV. Nothing is saved until you
  pick or follow. Douyin keyword search uses your own douyin.com cookies, or reads the public search site in a
  headless Chrome (needs Chrome, Chromium or Edge installed).
- **Douyin** needs no login: Motio uses [f2](https://github.com/Johnserf-Seed/f2) first, then yt-dlp (which needs
  fresh browser cookies). Details: [DOUYIN_F2.md](DOUYIN_F2.md), [CN_PLATFORMS.md](CN_PLATFORMS.md).

## Handing over to Content

- **Pick for Content** on a Feed video, in the focus view (Enter) or on Scan rows. The pick shows as "Picked for
  Content"; click again to take it back.
- The Content project reads the picks through the **connector for Claude** (Settings → *Content & alerts*): it lists
  new and picked videos, picks one itself, and gets a download link with the source's subtitles when it has some.
  The connector never posts, deletes, changes a setting or spends money. Runbook: [CONNECTOR.md](CONNECTOR.md).

## Alerts

- **Slack alerts**: one message when a scheduled check finds new videos in followed sources. Settings → *Content &
  alerts* → *Send a test*.

## Servers

The engine can run 24/7 on a Hetzner server ([DEPLOY.md](DEPLOY.md)) or on a Windows PC at home over Tailscale
([WINDOWS_SERVER.md](WINDOWS_SERVER.md)). The app then uses it through Settings → *Remote engine*. The connector needs
the engine on a public https address (the Hetzner server behind Caddy).
