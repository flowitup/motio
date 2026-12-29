# Connector for Claude

Motio's engine can act as a remote MCP server, so that a Claude project (the owner's "Content" project, owner
2026-12-25) can ask what is new, let the owner pick videos in the chat, and download the picked files to make the video
there. Motio only finds, follows and downloads; making the video happens in the Claude project.

Off by default (`CONNECTOR_ENABLED`). While it is off, every connector path answers 404.

## What Claude can do

Eleven tools, all read-only except picking, downloading and recording where a pick stands (taken, done). There is no
tool that posts, deletes, changes a setting, makes a video or spends money; a dub is started only in the app.

| Tool | What it does |
|---|---|
| `list_new_videos(hours, source_id, platform, min_hot, language, limit)` | New videos of followed channels, accounts and searches seen in the last hours (default 48), hottest first, with views, likes, comments, `hot` and the title's `language`; `language` (vi, fr, de, en, zh) keeps one |
| `list_trending(source_id, platform, hours, limit)` | Videos on the followed trending lists (Douyin hot board, Bilibili rankings…), hottest first |
| `list_sources()` | The followed sources: channels, accounts, keywords, trending lists |
| `check_sources()` | Starts a check of the followed sources now, in the background (same as "Check now") |
| `pick_video(video_id, note, lang)` | Picks a video for a video in `lang` (`fr` or `de`, default `fr`) with a note, and downloads it on the engine, once |
| `get_idea(video_id)` | The idea card of a picked video: numbers, the owner's note and language, the source's own subtitles as text (at most 2 languages, 20,000 characters each); marks the pick "taken" |
| `mark_done(video_id, url)` | Content made a video from this idea; `url` is its https link (optional). The owner sees it under Picked → Done |
| `get_video(video_id)` | Download state; once ready: title, length, size, the source's own subtitles when it has some, and download links that last one hour; `google_drive` (`folder`: its path under My Drive, `link`) once the video is uploaded to the owner's Google Drive |
| `list_dubs()` | Films the owner dubbed into French in Motio, newest first, with their status (`review` while the owner checks the lines, `done` when the French film is ready) and parts |
| `get_dub(dub_id)` | One dubbed film: links to the French film, its `.srt`, and each made part (`tall` 1080×1920 or `wide`) with its subtitles; links last one hour |
| `list_picked(state)` | Picked videos, with counts: `waiting` (Content has not read the idea), `taken`, `done` |

`hot` (0-100) comes from the video's own numbers (`motio/hot.py`): views per hour since it was posted, plus likes and
comments per view. Motio makes no model call to judge ideas; Content judges them.

The app shows the same "Picked for Content" mark: a pick in the app (Market, Following, Scan) shows in `list_picked`, and a
pick in the chat shows in the app. The app's Picked page lists the picks by where they stand.

## How it is reached

```
claude.ai ──https──▶ Caddy ──▶ engine :8765
                               /mcp                 the MCP server (Streamable HTTP)
                               /authorize /token /register /revoke /.well-known/oauth-*   OAuth
                               /connector/sign-in   the password page
                               /dl/<signed>         one file of one picked video, one hour
                               /api/...             the app's API, engine token as before
```

`connector.Dispatch` sends only these paths to the connector; everything else goes to the engine's own API, which keeps
needing the engine token. The engine token is never given to Claude.

## Sign-in

claude.ai connects to a custom connector with OAuth. Motio is its own small OAuth server for one person
(`motio/connector_auth.py`, built on the MCP SDK's auth routes):

1. claude.ai registers itself (dynamic client registration). Only redirect addresses on `claude.ai` / `claude.com`
   (and localhost, for tests) are accepted.
2. The owner sees Motio's sign-in page and types the **connector password** (`CONNECTOR_PASSWORD`, at least 12
   characters, a secret: the app shows `••••1234`). Five wrong passwords within 15 minutes lock the page until the oldest of them is 15 minutes old.
3. Code (5 min, single use, PKCE S256) → access token (1 hour) + refresh token (30 days, rotated on each use).

Tokens are stored only as sha256 hashes in SQLite (`connector_token`). Settings → Content →
"Sign out everywhere" deletes every token and registration; claude.ai then asks for the password again.

## Download links

`get_video` returns links like `https://motio.example.com/dl/<payload>.<signature>`: an HMAC (key derived from the engine
token) over the file path and an expiry one hour ahead. `/dl` serves the file only if the signature matches, the link
has not expired, and the path is a file inside `data/connector/`. Changing the engine token invalidates every link.

Downloaded videos go to `data/connector/<sha1(id)[:16]>/` (`video.*`, `subs.srt` when the source has subtitles,
`state.json`).

## Settings

| Key | |
|---|---|
| `CONNECTOR_ENABLED` | `true` turns it on |
| `CONNECTOR_URL` | The server's public https address, e.g. `https://motio.example.com` (no path); http only on localhost |
| `CONNECTOR_PASSWORD` | The password typed on the sign-in page (secret, ≥ 12 characters) |

The address to paste in claude.ai is `CONNECTOR_URL` + `/mcp` (Settings shows it with a Copy button).

## Set up (owner)

1. The engine runs on the server behind Caddy (`docs/DEPLOY.md`) with `MOTIO_DOMAIN` pointing at it, or on the home PC
   behind Tailscale Funnel (next section).
2. In the Motio app (pointed at the server) → Settings → Content: turn the connector on, set the server address and a
   password, save.
3. claude.ai → Settings → Connectors → Add custom connector → paste the address → sign in with the password. Then attach
   the connector to the Content project.
4. The Content project's cloud environment must be allowed to download from `MOTIO_DOMAIN`.

## On the home Windows PC (Tailscale Funnel)

Since 2026-12-29 the owner runs the connector on the home PC instead of a server ("PC ở nhà + Tailscale Funnel"):
free, but the PC has to stay on. Tailscale Funnel gives the PC a public https address,
`https://<pc>.<tailnet>.ts.net`, and forwards only the paths listed to the engine. The rest of the engine stays
inside the tailnet.

```
claude.ai ──https──▶ Funnel :443 ──▶ 127.0.0.1:8765   only /mcp /authorize /token /register /revoke
                                                     /.well-known/ /connector/ /dl/
Motio apps ─tailnet─▶ Serve :8443 ──▶ 127.0.0.1:8765   everything, engine token as before
```

1. **One engine, at a fixed address.** The desktop app starts its own engine on a random port, which Funnel can't
   point at. Run the engine as the scheduled task instead (`docs/WINDOWS_SERVER.md`) with
   `--host 127.0.0.1 --port 8765` and the app's data folder (`%APPDATA%\Motio`, the default when `MOTIO_DATA` is not
   set). Then set the PC's app to Settings → App & engine → *Another computer*, `http://127.0.0.1:8765` with that token, so that
   only one engine uses the database.
2. **Tailscale** (admin console, once): turn on HTTPS certificates and Funnel. The PC's name then appears in the public
   certificate log.
3. **Serve and Funnel**, in PowerShell on the PC:

   ```powershell
   $ts = "C:\Program Files\Tailscale\tailscale.exe"
   # tailnet only: the whole engine, for the Mac app (https://<pc>.<tailnet>.ts.net:8443 + token)
   & $ts serve --bg --https=8443 http://127.0.0.1:8765
   # internet: only the connector's paths, each forwarded with its path kept
   foreach ($p in '/mcp','/authorize','/token','/register','/revoke','/.well-known/','/connector/','/dl/') {
     & $ts funnel --bg --set-path $p "http://127.0.0.1:8765$p"
   }
   & $ts funnel status
   ```

   `/.well-known/` is published as a whole because Tailscale matches by path; the engine sends only
   `/.well-known/oauth-*` to the connector, and any other `/.well-known/` path to its own API, which needs the engine
   token. Never funnel `/` or port 8443. `tailscale funnel --https=443 off` takes the connector off the internet again.
4. **Settings → Content**: connector on, address `https://<pc>.<tailnet>.ts.net` (no port), a password. Then
   steps 3 and 4 of "Set up" above, with that address + `/mcp`.

Checked on the PC (2026-12-29, Motio 0.7.36 installed, Tailscale 1.104.5): the installed engine serves the connector
(metadata 200, `/mcp` 401), and `tailscale serve --set-path /mcp http://127.0.0.1:8799/mcp` (and `/.well-known/`
the same way) reached a test engine with the path kept, over https inside the tailnet. Not yet checked: the same paths
through Funnel from the internet, and claude.ai signing in through it.

## What was checked, what was not

- Tests (`tests/test_connector.py`): off = 404, the engine API still needs its token, OAuth metadata and 401 challenge,
  registration allow-list, full flow (sign-in, code, token, refresh rotation, revoke), wrong / expired tokens, lockout,
  tools, pick and download (faked), signed links (tampered, other key, expired, outside the folder).
- A real MCP SDK client against a local engine: sign-in, six tools, a real Bilibili download and its signed link.
- 2026-12-28, a real MCP SDK client (`mcp` 2.4, Streamable HTTP) against a local engine fed from the cloud with no
  account: sign-in, all nine tools, `pick_video` with a note and `lang` fr, `get_idea` (state taken, the Facebook
  video's own subtitles as text), `mark_done` with a link (state done), and four real downloads (Facebook, TikTok,
  Bilibili, Douyin) served by their signed `/dl/` links.
- Not checked: claude.ai itself (token exchange with custom connectors has had bugs reported in 2026), downloads from a
  datacenter IP other than Bilibili, the frozen engine.
