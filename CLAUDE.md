# Motio

A personal desktop app (macOS + Windows, one owner, not a SaaS) that finds video ideas: it follows accounts and
channels, reads trending lists and scans keywords on Douyin, Bilibili, YouTube, TikTok, Facebook and more (yt-dlp, f2),
and hands the videos the owner picks to the Claude project "Content" through its connector (MCP). Content makes the
French videos and AI 3D films; Motio makes none, except one: it dubs a whole film into French, then cuts the dubbed film
into parts (owner, 2026-12-27, 2026-12-28 and 2026-12-29). `docs/APP_PLAN.md` decides scope and milestones:
anything that is not in it is a new ask, so agree on it with the owner first.

## Commands

```bash
uv sync && uv run ruff check motio tests && uv run pytest      # engine: CI runs this on Ubuntu and Windows
cd app && pnpm install && pnpm build && cd ..                  # app: type check + build
cd app/src-tauri && cargo clippy --locked --all-targets -- -D warnings
cd app && pnpm tauri dev                                       # the whole app
uv run python -m motio engine --port 0 --token t               # the engine alone (prints one JSON "ready" line)
uv run python -m motio check                                   # check every followed source once
head -8 motio/__main__.py                                      # every command: watch, check, clips, engine
```

## Rules

**Proof and merging**
- No proof, no merge. A pull request says what was run and what was seen: a screenshot for a screen, in English and
  Vietnamese. Say plainly what was not checked.
- **Someone else reviews.** A pull request with more than 500 lines of code is reviewed by an agent that did not write
  it and has not read the chat: `.github/REVIEW_PROMPT.md`. It blocks only on a bug it made appear, for 2 rounds at
  most, then signs in the description. The check "Proof and separate review" stays red without it.
- Open pull requests without asking (owner, 2026-12-25). An agent may merge docs, tests, wording and changes behind a
  switch that is off, once CI is green, as a merge commit. The owner merges everything else, and he alone does what
  publishes a video, spends money, deletes, deploys or releases.
- At most 3 open pull requests. After 7 days, one is merged or closed with the reason.
- The repo is public: everything pushed can be read by anyone. Read `docs/SECURITY.md` before you touch tokens, cookies,
  downloads, the engine's API or the connector. Never read, print or commit `.env`; never commit `data/`.

**Code**
- Code, identifiers and commits in English; short comments may be Vietnamese.
- Every text in the app exists in English and Vietnamese: `app/src/i18n.ts` for the UI, `tr()` with `i18n.VI` for the
  engine. The CLI stays English.
- The engine runs on macOS, Windows and Linux: guard OS code with `platform.system()`, use `pathlib`, find programs with
  `config.which()`, never a hard-coded `/opt/homebrew` or `C:\`.
- Motio makes no model call to judge ideas: the Content project judges them (owner, 2026-12-28). How hot a video is
  comes from its own numbers (views, likes, comments, age). The one exception is the French dub (`motio/dub.py`,
  owner 2026-12-29): tinyasr listens (Whisper when the owner picks it, owner 2026-12-30), Claude translates and suggests parts, ElevenLabs reads, and only when the owner
  starts a dub in the app. Claude Haiku also translates the Market's Douyin and Bilibili titles into Vietnamese with the
  same key (`motio/translate.py`, owner 2026-12-29): a translation, not a judgement.
- A new setting goes in `settings.KEYS`, and in `SECRETS` if it is one, and is read when it is used, never at import.
- UI look: `docs/DESIGN.md`; check a change against `docs/UI_REVIEW.md`.

**What Motio may do** (owner's decisions; the reasons and dates are in `docs/MODULES.md`)
- Read what a visitor with no account sees, or what the owner's own exported cookies.txt or browser session shows.
- The connector lists, picks, downloads and records where a pick stands (taken, done); it never posts, deletes, changes
  a setting or spends money.
- Sources are never credited by Motio; the Content project decides what a video says.

**Browsers**
- Use the owner's own Chrome through the Claude in Chrome extension, not a throwaway profile. Never read or print its
  cookies, passwords or history.

## Where things are

| | |
|---|---|
| `motio/` | The Python engine. **Read the module's entry in `docs/MODULES.md` before you change it** (`grep -n -A14 '`watch.py`' docs/MODULES.md`), and update it in the same pull request |
| `motio/watch.py`, `scan.py`, `connector.py`, `api.py` | Followed sources, the Scan screen, the connector for Claude, the JSON API |
| `motio/dub.py` + `asr.py`, `separate.py`, `llm.py`, `tts.py`, `captions.py`, `subtitles.py` | The French dub of a whole film and the parts cut from it |
| `app/` | The desktop app: Tauri 2, React, TypeScript. Screens in `app/src/pages/`, API client in `app/src/lib/api.ts` |
| `docs/` | Plan, design, security, one page per platform or service |
| `deploy/`, `Dockerfile` | The Hetzner server: `docs/DEPLOY.md`. The home PC as a server: `docs/WINDOWS_SERVER.md` |
| `.claude/skills/motio-dev/` | How to work here step by step: workflow, recipes, gates, releases |
| `data/` | Runtime data: database, cache, the connector's downloads |

A release starts when a version bump is merged to `master` (`docs/RELEASING.md`).
