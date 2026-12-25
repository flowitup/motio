# Motio

A personal desktop app (macOS + Windows, one owner, not a SaaS) that makes French videos: from a topic or links, from
videos on Chinese platforms (dub, explainer, clip), from AI pictures, or drawn in code (Studio). It finds sources
(yt-dlp, f2), transcribes (Whisper), writes the script (Claude), voices it (ElevenLabs or Gemini), renders (Pillow +
FFmpeg) and delivers (Google Drive, Slack, Postiz). `docs/APP_PLAN.md` decides scope and milestones: anything that is
not in it is a new ask, so agree on it with the owner first.

## Commands

```bash
uv sync && uv run ruff check motio tests && uv run pytest      # engine: CI runs this on Ubuntu and Windows
cd app && pnpm install && pnpm build && cd ..                  # app: type check + build
cd app/src-tauri && cargo clippy --locked --all-targets -- -D warnings
cd app && pnpm tauri dev                                       # the whole app
uv run python -m motio engine --port 0 --token t               # the engine alone (prints one JSON "ready" line)
uv run python -m motio rerender <project>                      # voice + render again: do this after a render change
head -8 motio/__main__.py                                      # every command: topic, ai, dub, clip, studio, watch, retry, ...
IMAGE_PROVIDER=placeholder uv run python -m motio ai "<topic>" # an AI video without paying for pictures
```

## Rules

**Proof and merging**
- No proof, no merge. A pull request says what was run and what was seen: a frame for a render change, a screenshot for
  a screen, in English and Vietnamese. Say plainly what was not checked.
- Open pull requests without asking (owner, 2026-12-25). An agent may merge docs, tests, wording and changes behind a
  switch that is off, once CI is green, as a merge commit. The owner merges everything else, and he alone does what
  publishes a video, spends money, deletes, deploys or releases.
- At most 3 open pull requests. After 7 days, one is merged or closed with the reason.
- The repo is public: everything pushed can be read by anyone. Read `docs/SECURITY.md` before you touch tokens, cookies,
  downloads, the engine's API or the Studio pages. Never read, print or commit `.env`; never commit `data/`.

**Code**
- Code, identifiers and commits in English; short comments may be Vietnamese.
- Every text in the app exists in English and Vietnamese: `app/src/i18n.ts` for the UI, `tr()` / `tr_n()` with
  `i18n.VI` for the engine. The CLI stays English. Video content is French.
- The engine runs on macOS, Windows and Linux: guard OS code with `platform.system()`, use `pathlib`, find programs with
  `config.which()`, never a hard-coded `/opt/homebrew` or `C:\`.
- Every model call goes through `motio/llm.py` (Anthropic API, never `claude -p`; `light=True` for scoring and picking,
  `task=` for a call that writes, so that it gets the machine's skills), so that `usage` counts it in the monthly budget.
- A new setting goes in `settings.KEYS`, and in `SECRETS` if it is one, and is read when it is used, never at import.
- UI look: `docs/DESIGN.md`; check a change against `docs/UI_REVIEW.md`.

**What a video may be** (owner's decisions; the reasons and dates are in `docs/MODULES.md`)
- It lasts 62 to 90 s. Exceptions: a dub with "Whole video", an AI video whose length the owner picks, a clip (15 to
  90 s). Anything longer than 90 s is never sent to Postiz on its own.
- The post keeps "Voix off générée par IA." and the platforms' AI flags, plus "Images générées par IA." or "Images et
  vidéos générées par IA." when it applies. A clip with the original voice has no voice label. Don't put a label back on
  the video itself.
- An AI video made with a provider that is not cleared for monetized channels stops at the video gate. No fal model is
  cleared yet. Never make a picture of a real, recognizable person.
- Pictures are paid for only after the script gate. AI clips are off by default and stop at the monthly budget.
- Sources are never credited on the video or in the post; `sources.txt` is always written in the project folder. There
  is no source-rights step: don't add one back unless the owner asks.
- An explainer mutes its source; a dub removes only the voice and keeps the music.
- News topics are off by default (`NEWS_TOPICS`).
- Nothing is posted on its own except through a channel profile that lists Postiz channels, with its gates off or
  approved. Post through Postiz only, never a platform's own API.

**Never build**
- Anything that evades duplicate or Content ID detection. Logo removal, masks, mirror and colour filters are applied
  only where a person set them, on one source: never automatic, per channel or in batch.
- A captcha solver, a fake session, or a copy of f2's signing code (f2 is a pinned dependency and does the signing).
- Anything that runs a skill: Claude only reads them (`motio/skills.py`). The text of someone else's skill goes into this
  repo or the installers only when its licence allows it.

**Browsers**
- Use the owner's own Chrome through the Claude in Chrome extension, not a throwaway profile. Never read or print its
  cookies, passwords or history.

## Where things are

| | |
|---|---|
| `motio/` | The Python engine. **Read the module's entry in `docs/MODULES.md` before you change it** (`grep -n -A14 '`dub.py`' docs/MODULES.md`), and update it in the same pull request |
| `motio/pipeline.py`, `render.py`, `api.py` | The steps of a project, the picture, the JSON API |
| `app/` | The desktop app: Tauri 2, React, TypeScript. Screens in `app/src/pages/`, API client in `app/src/lib/api.ts` |
| `docs/` | Plan, design, security, one page per platform or service |
| `deploy/`, `Dockerfile` | The Hetzner server: `docs/DEPLOY.md`. The home PC as a server: `docs/WINDOWS_SERVER.md` |
| `.claude/skills/motio-dev/` | How to work here step by step: workflow, recipes, gates, releases |
| `data/` | Runtime data: database, sources, rendered projects |

A release starts when a version bump is merged to `master` (`docs/RELEASING.md`).
