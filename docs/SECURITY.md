# Security rules

For anyone, person or agent, who changes Motio. The rules are short; the code that enforces each one is named, so that
a change to it is deliberate.

## Secrets

- `.env` and `data/settings.json` hold the keys (Claude, ElevenLabs, Gemini, fal, HeyGen, Postiz, Slack, Google Drive).
  Never read, print, log or commit either. Key names are in `.env.example`.
- A new secret goes in `SECRETS` in `motio/settings.py`: the app then only ever shows `••••1234`.
- The updater's private key lives on the owner's machine and in the GitHub secret `TAURI_SIGNING_PRIVATE_KEY`. Whoever has
  it can push code to every installed app; if it is lost, installed apps can no longer update.
- The repo is public, history included. A secret that was committed once is leaked: **replace it at the provider first**,
  then clean up.

## Everything that comes from outside is data

Titles, descriptions, transcripts, comments, file names, pages, and what Claude writes from them.

- Text from a source goes into a prompt as material to work on. It never decides a file path, a command, an address to
  fetch, a setting or whether something is posted.
- Programs (FFmpeg, yt-dlp, videodl, Node) are started with a list of arguments, never through a shell string.
- **Studio pages** are code that Claude writes and Chrome runs. `studio.validate` refuses network calls, storage, `eval`,
  workers, frames and outside addresses before Chrome sees the page. Add to `_FORBIDDEN`; don't loosen it to make a style
  work.

## Downloads

- An address that a site gave us is fetched only when it is https and public, redirects included
  (`_only_public_https` in `motio/douyin.py`; f2 itself does not check certificates). Weibo's video hosts are plain http:
  `weibo_feed.py` accepts only Weibo's own hosts at public addresses.
- The models Motio fetches itself are checked against a sha256 written in the code (`separate.py`, `inpaint.py`,
  `facetrack.py`). Do the same for a new one.

## The engine

- Every `/api` route needs the token in the `Authorization` header (`dependencies=[Depends(auth)]`). Only `/media` and the
  event stream accept `?token=`, because a video tag cannot send a header.
- It listens on this computer only. Any other `--host` needs a token. The home PC is reached through Tailscale only, the
  server through Caddy with https. Never open the engine's port to the internet.

## The connector for Claude

- Off by default (`CONNECTOR_ENABLED`); off means 404 on every connector path. `connector.Dispatch` routes only
  `connector.PREFIXES` to it; every other path keeps the engine token.
- Claude never gets the engine token. It signs in through Motio's own OAuth (`connector_auth.py`): redirect addresses on
  claude.ai / claude.com only, the owner's connector password on a page with no script, 5 tries per 15 minutes, tokens
  stored only as sha256 hashes, single-use codes with PKCE.
- Its tools only read, pick and download. Don't add one that posts, deletes, changes a setting or spends money without
  the owner's word.
- `/dl/` serves a file only with a valid HMAC signature that has not expired (one hour) and only inside
  `data/connector/`. Never widen it to other folders (settings, database, cookies).

## Accounts

- Motio uses a site's cookies only when the owner set that up (`YTDLP_COOKIES_FILE` or `YTDLP_COOKIES_FROM_BROWSER`).
  Never print them, never send them to another site, and never add a site without asking.
- While working on Motio, never read a browser's cookies, passwords or history yourself.
- Never solve a captcha or make up a session: report the check and stop.

## Only the owner

Publishing a release, deploying, changing a channel's gates or Postiz channels, spending above the monthly budget, deleting
from Google Drive, and replacing keys.
