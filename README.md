# Motio

A personal desktop app (macOS, Windows) that finds video ideas. It follows channels and accounts, reads trending lists
and scans keywords on Douyin, Bilibili, YouTube, TikTok, Facebook, AcFun and Pear Video, and hands the videos you pick
to a Claude project through its connector (MCP). The Claude project makes the French videos; Motio makes none.

**Flow:** follow / trending / scan (yt-dlp, Douyin through f2) → Feed → *Pick for Content* → the Claude project lists
the picked videos, downloads them with their subtitles, and makes the video.

The app UI is English or Vietnamese (Settings → Language).

## Quick start

**Desktop app (dev):**

```bash
uv sync                       # engine deps, first time only
brew install deno             # yt-dlp needs a JavaScript runtime for YouTube
cd app && pnpm install
pnpm tauri dev                # needs Rust; the app starts the engine with uv
```

The app finds `uv` on PATH, `~/.local/bin`, `~/.cargo/bin` and Homebrew (`MOTIO_UV` overrides). Settings → *Remote
engine* points the app at an engine on another machine (URL + token).

**Installed app:** download the `.dmg` / `.msi` from GitHub Releases. The installers are not code-signed: on macOS use
System Settings → Privacy & Security → *Open Anyway*; on Windows, *More info* → *Run anyway*. The app updates itself
from published releases. No API key is needed.

## What it does

- **Market**: what is trending now in one country (France, Germany, Vietnam, US, China): YouTube's most popular
  videos (your own free YouTube API key), the videos of TikTok's top hashtags in that country, the Reels Facebook suggests to your account
  (cookies.txt), Bilibili and Douyin for China, with each video's rank and how it moved.
- **Following**: new videos from followed YouTube channels and playlists, Bilibili spaces, TikTok and Douyin
  accounts, Facebook Pages and saved searches, plus trending lists (Bilibili rankings and tags, Douyin's hot board,
  Featured tab and home feed, AcFun, Pear Video).
- **Scan**: one box for words, a `#tag` or a link, a country and the platforms; posted in the last 30 days and
  hottest first by default; follow the keyword or account, or export a CSV.
- Market, Following and Scan show large covers or one video at a time with a player inside the app; Space previews,
  J / K move, P picks for Content, X skips. Seen and skipped videos are hidden.
- **Connector for Claude**: an MCP server inside the engine (off by default). A Claude project signs in with a password
  and can list new and picked videos, pick one, and get a download link. It never posts, deletes, changes a setting or
  spends money. Runbook: [docs/CONNECTOR.md](docs/CONNECTOR.md).
- **Slack alerts** when a scheduled check finds new videos.
- **French dub**: dub a whole film into French (Whisper listens, Claude translates, ElevenLabs reads, the film's own
  music and sounds kept), check and change the lines before the voice is paid for, then cut the dubbed film into
  parts (tall 1080×1920 or the film's own frame). A picked video has a Dub button; Content gets the films through the
  connector.

Details: [docs/FEATURES.md](docs/FEATURES.md).

## Command line

```bash
uv run python -m motio watch "<channel link | search words>" [bilibili]
uv run python -m motio check          # check every followed source once
uv run python -m motio clips          # list the new videos
uv run python -m motio engine --port 0 --token <t>
```

## Configuration

Settings changed in the app go to `data/settings.json` and override `.env`; they apply at once.

| Variable | Meaning |
|---|---|
| `REFRESH_EVERY_MIN` | Check followed sources every N minutes (0 = manual; 30 on the server) |
| `SOURCE_QUALITY` | Download height for picked videos: `720`, `1080` (default) or `1440` |
| `UI_LANG` | `en` (default) / `vi`: language of the engine's messages |
| `YTDLP_COOKIES_FILE` / `YTDLP_COOKIES_FROM_BROWSER` | Cookies for sites that need them: a `cookies.txt` (for an engine without a browser) or `chrome` / `safari` / `firefox` / `edge` / `brave` |
| `SLACK_WEBHOOK_URL` | Slack Incoming Webhook for alerts; empty = off |
| `CONNECTOR_ENABLED`, `CONNECTOR_URL`, `CONNECTOR_PASSWORD` | Connector for Claude: on / off, the server's https address, the sign-in password |
| `ANTHROPIC_API_KEY`, `LLM_MODEL` | Claude for the dub's translation and part suggestions (default `claude-opus-5-6`) |
| `ELEVENLABS_API_KEY`, `ELEVENLABS_VOICE_ID`, `ELEVENLABS_MODEL` | ElevenLabs for the dub's French voices |
| `WHISPER_MODEL` | Whisper model for the dub (`small` by default) |
| `MOTIO_FFMPEG`, `MOTIO_FFPROBE`, `MOTIO_DENO`, `MOTIO_CHROME` | Binary paths if not on PATH |

Data (SQLite, cache, the connector's downloads, dubs) lives in `data/`; packaged builds use
`~/Library/Application Support/Motio` (macOS) or `%APPDATA%\Motio` (Windows).

## Engine API

```bash
uv run python -m motio engine --port 0 --token <t>   # prints {"event":"ready","port":N,...}, then serves
```

Every `/api/*` route needs `Authorization: Bearer <t>`. `--host 0.0.0.0` requires `--token`. `--exit-with-stdin` exits
when the parent app closes.

## More docs

| Doc | Topic |
|---|---|
| [docs/FEATURES.md](docs/FEATURES.md) | What each feature does and how to use it |
| [docs/CONNECTOR.md](docs/CONNECTOR.md) | The connector for Claude |
| [docs/RELEASING.md](docs/RELEASING.md) | Build, CI, releases, auto-update, signing key |
| [docs/DEPLOY.md](docs/DEPLOY.md) | Hetzner server (Vietnamese) |
| [docs/WINDOWS_SERVER.md](docs/WINDOWS_SERVER.md) | Engine on a Windows PC at home (Vietnamese) |
| [docs/CN_PLATFORMS.md](docs/CN_PLATFORMS.md), [docs/DOUYIN_F2.md](docs/DOUYIN_F2.md) | Chinese platforms, Douyin through f2 |
| [docs/APP_PLAN.md](docs/APP_PLAN.md), [docs/DESIGN.md](docs/DESIGN.md) | Plan and milestones, UI look |
