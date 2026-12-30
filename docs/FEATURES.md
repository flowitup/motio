# Features

What each screen of Motio does. Setup and settings are in the [README](../README.md), the look in
[DESIGN.md](DESIGN.md).

Motio finds video ideas and hands the ones you pick to the Claude project "Content", which makes the videos. Motio makes
none, except one kind: it dubs a whole film into French and cuts it into parts. It also has a manual algorithm
optimizer that re-encodes a video with POIIKY's multi-layer filter sets. It calls no AI model to judge ideas; only a dub
calls some, and only when you start one.

## Market

What each platform shows as trending now, **one platform at a time**: the tabs YouTube, TikTok, Reels, Douyin, Bilibili.
The page goes on loading as you scroll, and a list is read again after 3 hours or with the round arrow.

- **YouTube**: the most popular videos of a country, by category, through the YouTube Data API with your own free key
  (Settings → General → *YouTube*). **TikTok**: the videos of the 3 hashtags TikTok Creative Center shows a visitor as
  trending in the country. **Reels**: what Facebook suggests to the account of your cookies.txt, not a country's list.
  **Douyin**: today's Top picks (精选). **Bilibili**: what is popular today.
- **Filters**: the country (France, Germany, Vietnam, United States) shows only for YouTube and TikTok, since Douyin and
  Bilibili are always China; the YouTube category; the order (*Picking up*, *Beating their channel*, *Most viewed*,
  *Most liked*, *Newest*, or the platform's own); hide videos already opened.
- **What is growing** (no AI): green is kept for videos gaining views faster now than on average since they were posted
  ("Rising 3.2× faster than its average"). A video far above its channel's usual says "5× the channel's usual" (YouTube:
  the median of the channel's recent uploads, through the API key; TikTok: its followers). "Now" needs two reads of a
  list, at least 30 minutes apart.
- **Rising topics**: the chips under the tabs group the list by hashtag or tag. *niche* marks a topic with few videos
  that pick up. Click one to see only its videos.
- **The search box** filters the list, scans the word on that platform, or takes a pasted link: scan the account, follow
  it, or dub the film. While it is empty it lists what people in the country search for more than usual on Google today
  (Google Trends "Trending now"), with the news behind it; click one to scan it.

## Watching and picking

- Click a video to watch it in the site's own player, with its numbers in a sentence, the videos of the same topic and
  what comes next. All five sites play inside the app; a button opens the original page in your browser.
- **Pick** hands it to Content, for a French video unless you choose German. The bar at the bottom of the window takes a
  note or takes the pick back. **Dub** opens the Dubbing screen with the film's link filled in. **Skip** hides it.
- Keys: J / K or the arrows move, Space opens and closes, P picks, X skips, Esc closes.
- **How hot** a video is (0 to 100) comes from its views per hour, likes and comments.

## Following

Accounts only: YouTube channels and playlists, TikTok and Douyin accounts, Bilibili spaces, Facebook Pages. Paste a link
in the search box (or a bare `@name` for TikTok) to follow it. Lists are in Market, keywords and hashtags in Scan.

- The left column lists the accounts; click one for **its videos by upload day**. *All accounts* shows the new videos of
  everyone, hottest or newest first, with a platform chip and filters (topic, title language, how hot, posted within).
- Motio looks for new videos on its own (Settings → General → *Check followed accounts*) or with the round arrow. A new
  account brings its latest 10 videos, then only unseen ones; scrolling to the end reads older ones, up to 300 an
  account. A Facebook Page is read with your own Facebook cookies and at most every 3 hours.
- Hide many videos at once, or everything under a hotness; the *Hidden* tab brings them back.

## Trending

The keywords people search for right now, one platform at a time: Douyin, Bilibili, Baidu and Toutiao (China), Google
(per country, in the filter; YouTube has no such list since its Trending page closed) and TikTok's hashtags. Each line
shows its rank, how hot it is and how it moved since the read before. *Translate into Vietnamese* puts the Chinese words
into Vietnamese (Claude Haiku on the dubbing key). Click a keyword to scan it: Baidu's and Toutiao's on Douyin, Google's
on YouTube. TikTok shows a visitor 3 hashtags a country; with your TikTok For Business cookies (Settings → Advanced) it
shows more.

## Scan

Choose one platform, then search it: a keyword, a `#hashtag` or an account's link.

- **Douyin and Bilibili:** a keyword is put into Chinese before the scan (Claude Haiku on the dubbing key). Turn
  *Translate to Chinese* off for English words that Douyin uses as they are.
- **Bilibili:** a keyword or hashtag looks at videos posted in the last 7 days, or the last 30 with *Posted in*. Bilibili
  answers with reposts and paid videos too, which Motio leaves out, so the scan reads on (up to five times the count)
  until it has the number of videos asked for.
- 20 to 1000 videos in one scan, shown as a table with a number on each row (or as a grid). Select rows one by one, all
  at once or by number (*Select #1 to 50*), then *Download* them under a batch name, *Save* them for later or *Pick*
  them for Content. *Stop* ends a scan at once and keeps what was read.
- **History** keeps every scan by platform. Open one to see its results again, or *Scan again*: each video then shows
  how many views it gained since the last time and per hour, and the new ones are marked.
- **Filters** work on what was already read, so changing one does not scan again: posted within, title language,
  words in the title.
- *Follow* the account, or save everything as a CSV.
- TikTok and Facebook are read in a headless Chrome: the engine's computer needs Chrome, Chromium or Edge. Douyin shows
  a visitor no search results since late 2026, so a Douyin keyword needs your own douyin.com cookies (Settings →
  Advanced).

Cards carry quick tags: **Short** (one minute or less), **Vertical** (TikTok, Shorts, Reels) and **High engagement**
(likes and comments are 8% of the views or more). *Save for later* keeps a video in Picked → Saved without handing it to
Content.

## Downloads and Jobs

**Downloads:** paste many links (one per line) and a batch name. Each video is downloaded and, with Google Drive signed
in, copied to `Motio/<batch name>/` in your Drive.

**Jobs:** every download, Drive copy, dub, part, optimize job and scan on one board, counted by running, waiting, done,
failed and stopped. A failed download has *Try again*.

Douyin accounts and videos need no login: Motio uses [f2](https://github.com/Johnserf-Seed/f2) first, then yt-dlp.
Details: [DOUYIN_F2.md](DOUYIN_F2.md), [CN_PLATFORMS.md](CN_PLATFORMS.md).

## Picked, and handing over to Content

- **Picked** has a tab for each place a pick can be: *Waiting for Content*, *Taken by Content*, *Made into a video*
  (with the link to Content's video). Change the note or the language, dub the film, or take the pick back.
- **Google Drive** (Settings → General): paste the ID and secret of your own Google OAuth client and sign in with Google
  ([GOOGLE_DRIVE.md](GOOGLE_DRIVE.md)). Each video you pick is then downloaded at once and uploaded to `Motio/` in your
  Drive, in its own folder with its subtitles and an `info.json`. Picked shows *In Google Drive* (a link to the folder),
  or *Save to Drive* to try again.
- The Content project reads the picks through the **connector for Claude** (Settings → Content): it lists new and
  trending videos, picks one itself, reads the idea card with the source's subtitles as text, gets a download link, and
  marks the idea done. The connector never posts, deletes, changes a setting or spends money. Runbook:
  [CONNECTOR.md](CONNECTOR.md).

## Dubbing

Paste a film's link, or press *Dub* on any video. Motio downloads the film, puts the original in your Google Drive (when
signed in), tinyasr writes what is said (Whisper if picked in Settings), Claude writes French lines sized to each
moment, and by default Motio stops so you can read them before any voice is paid for; the button says how many ElevenLabs credits the voice costs. The French
voices are laid over the film's own music and sounds (MDX-Net removes the old voices). A film's page has the player,
dubbed or original, and five tabs:

- **French lines**: change a line or who says it. A line too long for its moment says so.
- **Voices**: an ElevenLabs voice for each speaker.
- **Captions**: French captions drawn on the film or not (an `.srt` is always made), three sizes, and a dark, blurred
  band over the film's own subtitles, placed by hand on that one film.
- **Parts**: cut the dubbed film every N seconds, at the moments Claude suggests, or by hand. Each part ends where a
  French line ends; tall (1080 × 1920, the film in the middle, an optional title) or framed as the film.
- **Log**: what each step said.

A change after the film is made shows which step it starts again from. Keys are in Settings → Dubbing. Content gets the
dubbed film and its parts through the connector (`list_dubs`, `get_dub`).

## Optimize

**Optimize** (Tối ưu thuật toán) is the POIIKY Xuong Video 2.6.8 pipeline in Motio's new look. Add a source by
uploading videos, pasting links, choosing a video from Picked, or reusing an existing source. Pick a platform card
(TikTok, YouTube, Instagram Reels, Facebook, Instagram, YT Shorts) and its intensity, or a quick preset (Soft,
Dynamic, Film grain, Viral clip, Invisible). All picture, sound, metadata, trim, encoder and per-platform layers can
be changed; a logo and several text layers can be overlaid. **Preview 4 s** renders the same graph as the final
output; **Apply** runs the selected sources as separate jobs in the queue, with progress, Stop, Run again, Delete,
source/output comparison and a signed MP4 download. A job keeps its seed and filter list in the queue.

The platform pick loads POIIKY's tuned preset and quality guard: each platform keeps its own geometric layers,
noise/temporal-blend budgets are limited, small sources are not upscaled by default, and the encoder adapts CRF and
maxrate to the frame. Jobs use CPU libx264; nothing is posted automatically.

## Settings

*General* (language, download quality, how often accounts are checked, Google Drive, YouTube key), *Content* (the
connector), *Dubbing* (Claude, ElevenLabs, listening: tinyasr or Whisper), *App & engine* (where the engine runs, its state, updates, and **Tools**: FFmpeg, Chrome, the listening and separation
models, the GPU, with *Check again* and *Download models now*),
*Advanced* (the signed-in browser or cookies.txt, for sites that only answer someone signed in). A bar at the bottom
saves the changes of every tab at once.

## Servers

The engine can run 24/7 on a Hetzner server ([DEPLOY.md](DEPLOY.md)) or on a Windows PC at home over Tailscale
([WINDOWS_SERVER.md](WINDOWS_SERVER.md)). The app then uses it through Settings → App & engine → *Another computer*. The
connector needs the engine on a public https address: Tailscale Funnel, or the Hetzner server behind Caddy.
