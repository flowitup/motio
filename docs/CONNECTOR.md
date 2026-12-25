# Connector for Claude

Motio's engine can act as a remote MCP server, so that a Claude project (the owner's "Content" project, owner
2026-12-25) can ask what is new, let the owner pick videos in the chat, and download the picked files to make the video
there. Motio only finds, follows and downloads; making the video happens in the Claude project.

Off by default (`CONNECTOR_ENABLED`). While it is off, every connector path answers 404.

## What Claude can do

Six tools, all read-only except picking and downloading. There is no tool that posts, deletes, changes a setting,
makes a video or spends money.

| Tool | What it does |
|---|---|
| `list_new_videos(hours, source_id, limit)` | New videos of the Feed (followed sources and Trending lists) seen in the last hours (default 48, at most 50 videos) |
| `list_sources()` | The followed sources: channels, accounts, keywords, trending lists |
| `check_sources()` | Starts a check of the followed sources now, in the background (same as "Check now") |
| `pick_video(video_id)` | Marks a video as picked and downloads it on the engine, once |
| `get_video(video_id)` | Download state; once ready: title, length, size, the source's own subtitles when it has some, and download links that last one hour |
| `list_picked()` | Picked videos not yet used |

The app shows the same "Picked for Claude" mark: a pick in the app (Feed, Trending, Scan) shows in `list_picked`, and a
pick in the chat shows in the app.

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

Tokens are stored only as sha256 hashes in SQLite (`connector_token`). Settings → Publishing → Connector →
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

1. The engine runs on the server behind Caddy (`docs/DEPLOY.md`) with `MOTIO_DOMAIN` pointing at it.
2. In the Motio app (pointed at the server) → Settings → Publishing → Connector: turn it on, set the server address and a
   password, save.
3. claude.ai → Settings → Connectors → Add custom connector → paste the address → sign in with the password. Then attach
   the connector to the Content project.
4. The Content project's cloud environment must be allowed to download from `MOTIO_DOMAIN`.

## What was checked, what was not

- Tests (`tests/test_connector.py`): off = 404, the engine API still needs its token, OAuth metadata and 401 challenge,
  registration allow-list, full flow (sign-in, code, token, refresh rotation, revoke), wrong / expired tokens, lockout,
  tools, pick and download (faked), signed links (tampered, other key, expired, outside the folder).
- A real MCP SDK client against a local engine: sign-in, six tools, a real Bilibili download and its signed link.
- Not checked: claude.ai itself (token exchange with custom connectors has had bugs reported in 2026), downloads from a
  datacenter IP other than Bilibili, the frozen engine.
