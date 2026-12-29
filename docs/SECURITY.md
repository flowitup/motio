# Security rules

For anyone, person or agent, who changes Motio. The rules are short; the code that enforces each one is named, so that
a change to it is deliberate.

## Secrets

- `.env` and `data/settings.json` hold the secrets (the connector password, the API keys; older installs may still
  hold keys of the deleted video modes). Never read, print, log or commit either. Key names are in `.env.example`.
- A new secret goes in `SECRETS` in `motio/settings.py`: the app then only ever shows `••••1234`.
- `YOUTUBE_API_KEY` (the owner's Google Cloud key for the Market and YouTube scans) is such a secret. It is restricted
  to YouTube Data API v3 at Google. The engine sends it only to `https://www.googleapis.com/youtube/v3` and never puts
  it in a log or an error message (`motio/youtube_api.py` reports Google's reason, not the URL); the app never receives
  it back. If it leaks, delete it in Google Cloud → Credentials and make a new one.
- Google Drive (`motio/drive.py`): `DRIVE_CLIENT_SECRET` and `DRIVE_REFRESH_TOKEN` are secrets in `settings.json`; the
  client is the owner's own, scope `drive.file` (only the files Motio made). Tokens go only to `oauth2.googleapis.com`
  and `www.googleapis.com`, never into a log, an error or the app. If one leaks: remove Motio at
  myaccount.google.com/permissions and reset the client secret in Google Cloud → Credentials.
- The updater's private key lives on the owner's machine and in the GitHub secret `TAURI_SIGNING_PRIVATE_KEY`. Whoever has
  it can push code to every installed app; if it is lost, installed apps can no longer update.
- The repo is public, history included. A secret that was committed once is leaked: **replace it at the provider first**,
  then clean up.

## Everything that comes from outside is data

Titles, descriptions, subtitles, comments, file names and pages.

- Text from a source is shown and handed to the connector as material. It never decides a file path, a command, an
  address to fetch or a setting. The Content project reads it as data too.
- Programs (FFmpeg, yt-dlp, videodl, Chrome) are started with a list of arguments, never through a shell string.

## Downloads

- An address that a site gave us is fetched only when it is https and public, redirects included
  (`_only_public_https` in `motio/douyin.py`; f2 itself does not check certificates).
- A file Motio fetches for itself (a model, a tool) is checked against a sha256 written in the code, as
  `tools/build_engine.py` does for FFmpeg. Do the same for a new one.

## The engine

- Every `/api` route needs the token in the `Authorization` header (`dependencies=[Depends(auth)]`); no route takes it
  in the address. The one page outside `/api`, `/embed/youtube/<id>`, needs none: it holds only an 11-character video
  id and a YouTube player frame, with a CSP that lets nothing else load and no script of its own.
- `/media/` (the dub's films for the app's player) takes no token either: each link is signed for one file with an HMAC
  of the engine token (`api.media_sig`, `exp` + `sig`, 6-12 hours) and serves only inside `data/dubs/`
  (`MEDIA_DIRS`). Never add a folder with cookies, settings or the database to it.
- The dub's keys (`ANTHROPIC_API_KEY`, `ELEVENLABS_API_KEY`) are secrets in `settings.SECRETS`: never printed, never in
  a log line or an error. A dub spends money, so only the owner starts one, from the app.
- It listens on this computer only. Any other `--host` needs a token. The home PC is reached through Tailscale only, the
  server through Caddy with https. Never open the engine's port to the internet. The one exception is the connector's
  paths on the home PC, published by Tailscale Funnel path by path (below); `/api`, `/media` and `/events` stay inside
  the tailnet.

## The connector for Claude

- Off by default (`CONNECTOR_ENABLED`); off means 404 on every connector path. `connector.Dispatch` routes only
  `connector.PREFIXES` to it; every other path keeps the engine token.
- Claude never gets the engine token. It signs in through Motio's own OAuth (`connector_auth.py`): redirect addresses on
  claude.ai / claude.com only, the owner's connector password on a page with no script, 5 tries per 15 minutes, tokens
  stored only as sha256 hashes, single-use codes with PKCE.
- Its tools only read, pick and download. Don't add one that posts, deletes, changes a setting or spends money without
  the owner's word.
- `/dl/` serves a file only with a valid HMAC signature that has not expired (one hour) and only inside
  `data/connector/`. Never widen it to other folders (settings, database, cookies). A dubbed film is handed over by
  hard-linking (or copying) it into `data/connector/dub-<id>/` first, not by widening `/dl/`.
- On the home PC (owner, 2026-12-29: "PC ở nhà + Tailscale Funnel") Funnel publishes only `connector.PREFIXES`, each
  with its own `tailscale funnel --set-path` line, on port 443. Never funnel `/` or the whole engine, and never put
  `/api` on a Funnel port: the app reaches the engine through `tailscale serve` on another port, tailnet only. Anyone
  on the internet can then reach the sign-in page: the password lockout (5 tries per 15 minutes) can lock the owner out
  for a while, but not let anyone in. `tailscale funnel --https=443 off` closes it all at once.

## Accounts

- Motio uses a site's cookies only when the owner set that up (`YTDLP_COOKIES_FILE` or `YTDLP_COOKIES_FROM_BROWSER`).
  Never print them, never send them to another site, and never add a site without asking.
- A headless Chrome gets them only through `chrome.evaluate(cookies=, cookie_domain=)`: set for that one site (today
  facebook.com for a Page, tiktok.com when present, owner 2026-12-28), in a throwaway profile deleted after the call.
- While working on Motio, never read a browser's cookies, passwords or history yourself.
- Never solve a captcha or make up a session: report the check and stop.

## Only the owner

Publishing a release, deploying, spending money, deleting data, and replacing keys.
