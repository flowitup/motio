---
name: motio-dev
description: Develop Motio (flowitup/motio), the Python engine plus Tauri/React desktop app that follows channels and accounts, reads trending lists and scans keywords on Chinese platforms and YouTube, and hands the picked videos to the owner's Claude project "Content" through an MCP connector. Use for any feature, bug fix, test, CI, release, updater or server work in that repo; runs every task as ak:brainstorm → ak:cook → ak:git / review-pr / ship.
---

# Motio development

Motio = a Python 3.12 **engine** (`motio/`, FastAPI + SQLite, uv) that follows sources, reads trending lists, scans
accounts / hashtags / keywords and serves the connector for Claude, and a **Tauri 2 + React 19 + TypeScript** desktop
shell (`app/`) that talks to it over HTTP. Since 2026-12-28 it makes no video and calls no AI model: the owner's
Claude project "Content" makes the French videos from what Motio hands over. Single owner (Manh Trung, GitHub
`yaiba2307`), macOS Apple Silicon + Windows x64. Not a SaaS.

Repo `github.com/flowitup/motio`, **public** since 2026-09-26 (so the updater needs no token): treat everything pushed
as public. Default branch **`master`**. Owner's local clone: `~/Works/motio`.

## 0. Sources of truth, in order

1. `CLAUDE.md` (repo root): the rules. `docs/MODULES.md`: what each module does and why, read the entry before changing
   one. `docs/SECURITY.md`: tokens, cookies, downloads, the engine's API, the connector.
2. `docs/APP_PLAN.md`: scope ("Scope since 28/12/2026: an idea finder" at the top). Anything not in it is a new ask:
   confirm scope with the owner before building it.
3. `docs/CONNECTOR.md` for the connector, `docs/DEPLOY.md` for the server, `docs/RELEASING.md` for release / updater
   steps, `docs/FEATURES.md` for what each feature does.
4. Project memory. It goes stale: re-check the code before calling anything done.

This skill lives in the repo at `.claude/skills/motio-dev/SKILL.md` (source of truth, loaded by every Claude Code
session in the repo, cloud included). When a change makes it stale, update it in the same PR.

Talk to the owner in the language they wrote in (usually Vietnamese). Keep summaries short: what works, what is left,
what they must do.

## 1. ak workflows (how every task runs)

Every Motio task follows the owner's `ak` skills, in this order, the same way as on Folio:

1. **`/ak:brainstorm`** first. Explore the ask against APP_PLAN and the code, weigh the options, and agree
   one approach with the owner before any code is written. Nothing gets built from an unagreed idea.
2. **`/ak:cook`** builds the agreed approach on a `feat/<slug>` branch (§2), following §3–§5 and passing
   the §6 gates. The cook report goes to `plans/reports/cook-YYMMDD-HHMM-<slug>.md` and names what was
   verified and what was not (e.g. "Render smoke not run", "Not tested on Windows").
3. Then the git loop:

| Step | ak skill | Fallback here |
|---|---|---|
| Stage + conventional commit, push, open the PR | `/ak:git` | §7.1–7.3 |
| Review the PR in place, apply findings, merge, watch CI to green | `/ak:review-pr <N>` (`--fix`, `--merge`) | §7.4–7.6 |
| Whole chain: tests → review → commit → push → PR (→ reviewed merge) | `/ak:ship` | §6 + §7 |
| Docs touched by the change (README, docs/FEATURES.md, docs/RELEASING.md, APP_PLAN, DEPLOY, CLAUDE.md) | `/ak:docs` | §7.1 checklist |

Use the ak skills whenever they are installed. The fallback in this file is for sessions without them
(cloud sessions: do the brainstorm and cook steps by hand in the same order, then §7 with the GitHub MCP
tools instead of `gh`), or for long unattended runs where the scripts background better.

Motio rules that hold whichever path you take:
- `plans/` (plans, cook reports, screenshots) is local working material: `plans/` is not in Motio's
  `.gitignore`, so stage files explicitly and never commit it unless the owner asks.
- The §6 gates run before any ak step that commits.
- Push and open the PR without asking (CLAUDE.md, owner 2026-12-25), with the proof in it: what was run, what was
  seen, what was not checked.
- Merge without asking only docs, tests, wording and changes behind a switch that is off, once CI is green. Everything
  else waits for the owner's go (`--merge` included). Motio merges with **merge commits**
  ("Merge pull request #N"), not squash: make sure the merge step keeps that.
- PRs target `master`. A release tag, a deploy run, or anything on the server is never part of an ak run
  (§8, §9).

## 2. Start of a session

```bash
cd ~/Works/motio
git fetch -q origin && git status -sb
git switch -c feat/<slug> origin/master      # one branch per milestone / feature
uv sync                                      # engine deps (+ ruff, pytest)
cd app && pnpm install && cd ..              # only if touching the app
```

- Old clones may still have `main`: `git branch -m main master && git branch -u origin/master master &&
  git remote set-head origin -a`.
- Never read, print, or commit `.env` (settings deny `cat .env*`). Use `.env.example` for key names.
- Never commit `data/` (SQLite, cache, the connector's downloads).

## 3. Where things live

| Change | Files |
|---|---|
| Followed sources (channels, playlists, spaces, accounts, saved searches, trending lists) → `clip` rows | `motio/watch.py` (`SITES`, `classify`, `add`, `check`, `check_all`), `db.py` (`watch`, `clip`), `/api/watches*`; tests `tests/test_watch.py` |
| Bilibili rankings, categories and tags | `motio/trending.py` (`CATEGORIES`, `fetch`, wbi `_signed`); tests `tests/test_trending.py` |
| Douyin (f2: downloads, home feed, Featured, hot board, search) | `motio/douyin.py`, `motio/douyin_feed.py`, `motio/chrome.py`; docs `docs/DOUYIN_F2.md`; tests `tests/test_douyin*.py`, `conftest.py` switches f2 off |
| AcFun, Pear Video, Haokan, Xiaohongshu links (Kuaishou, Weibo dropped 2026-12-28) | `motio/feeds.py`, `motio/platforms.py`, `motio/haokan.py`; docs `docs/CN_PLATFORMS.md` |
| Accounts and the Scan screen | `motio/accounts.py`, `motio/scan.py`, `/api/scan/*`, `app/src/pages/scan.tsx`; tests `tests/test_accounts.py` |
| One source video downloaded (yt-dlp, cookies) | `motio/search.py` (`download`, `site_cookies`, `_own_cookie_copy`), `motio/bilibili_dl.py`; tests `tests/test_search.py` |
| Connector for Claude (MCP, OAuth, signed `/dl` links) | `motio/connector.py`, `motio/connector_auth.py`, `CONNECTOR_*` settings, `Connector` in `app/src/pages/settings.tsx`; docs `docs/CONNECTOR.md`; tests `tests/test_connector.py`. SDK tools returning a dict give JSON text only (no structured content) |
| Settings layer | `motio/settings.py` (`KEYS`, `SECRETS`; `data/settings.json` over `.env`, read at call time) |
| Paths, binaries, OS checks | `motio/config.py` (`which()`, `env()`, `flag()`, `IS_MAC`/`IS_WIN`) |
| JSON API, the scheduled check | `motio/api.py` (`create_app(token, headless)`; `REFRESH_EVERY_MIN`) |
| CLI / engine entrypoint | `motio/__main__.py` (`watch`, `check`, `clips`, `engine`) |
| Engine messages the app shows | `motio/i18n.py` (`tr`, Vietnamese in `VI`, `UI_LANG`); `tests/test_i18n.py` |
| Screens | `app/src/pages/{market,clips,account,scan,picked,dubs,dub,settings}.tsx` (`clips` = Following); what they share: `components/page.tsx` (head, tabs, chips, filters, search box), `video-grid.tsx`, `viewer.tsx`, `use-browse.ts` (cursor and keys), `endless.tsx`, `pick-bar.tsx`; the look: `app/src/index.css`, `docs/DESIGN.md` |
| Menu (the column on the left) | `app/src/components/app-menu.tsx`, the shell in `app/src/App.tsx` |
| UI API client + types | `app/src/lib/api.ts` |
| UI strings | `app/src/i18n.ts` (`en` + `vi` catalogs, `t`, `setLang`, `useLang`) |
| Engine connection (local/remote) | `app/src/lib/engine.tsx`, `app/src-tauri/src/engine.rs` |
| In-app updater | `app/src-tauri/src/updater.rs`, `app/src/lib/updater.tsx`, `tools/updater_manifest.py` |
| The dub's listening (tinyasr, Whisper) | `motio/asr.py` (`TINYASR_REV`, `TINYASR_FILES`, `lines`), `asr/` (the `motio-asr` Rust command), `tools/build_asr.py` (`--smoke`); tests `tests/test_asr.py`, `cargo test` in `asr/` |
| Engine packaging (installers) | `tools/build_engine.py` (PyInstaller onedir), `tools/engine_entry.py`, `tools/fetch_ffmpeg.py` → `app/src-tauri/resources/motio-engine/` |
| Windows PC at home as the 24/7 engine | `tools/windows/motio-server.ps1`, `docs/WINDOWS_SERVER.md` |
| Server stack | `Dockerfile`, `deploy/` (compose, Caddyfile, env.example, bootstrap.sh), `docs/DEPLOY.md` |
| GitHub Actions | `.github/workflows/{ci,release,tag-release,deploy}.yml` (§7) |

## 4. Non-negotiables

- **Cross-platform engine.** Guard OS code with `platform.system()` (via `config.IS_MAC` / `IS_WIN`), use `pathlib`,
  find binaries through `config.which()` (honours `MOTIO_FFMPEG`, `MOTIO_FFPROBE`, bundled `bin/`). No `/opt/homebrew`
  or `C:\` outside that lookup helper.
- **No model call to judge ideas** (owner, 2026-12-28): the Content project judges them. How hot a video is comes from
  its own figures. The French dub (`motio/dub.py`, owner 2026-12-29) is the one place Motio listens (tinyasr, or Whisper), calls Claude and
  ElevenLabs, and only when the owner starts a dub in the app.
- **Language.** The UI is English (default) or Vietnamese (Settings → General). Every new UI string goes into **both**
  catalogs in `app/src/i18n.ts` (`vi: Messages`, so a missing one fails `pnpm build`); read `t.…` while rendering, never
  in a module-level constant. Every new engine message the app shows is English inside `tr("… {field}", field=…)` with
  its Vietnamese added to `i18n.VI` (`tests/test_i18n.py` fails otherwise). CLI help stays English. Code, identifiers,
  commits and the README in English (`docs/DEPLOY.md` is Vietnamese); short comments may be Vietnamese.
- **Public content or the owner's own session.** Read what a visitor sees, or what the owner's own exported
  cookies.txt / browser cookies show. Never solve a captcha, make up a session or copy f2's signing code; report a
  login wall or a browser check and stop.
- **The connector never posts, deletes, changes a setting or spends money.** Don't add a tool that does without the
  owner's word.
- **Never build** anything that evades duplicate / Content ID detection.

## 5. Recipes

**New API route.** Add it inside `create_app` in `motio/api.py` with `dependencies=[Depends(auth)]`; long work runs in
the `fetch` executor. Add the call + its type to `makeApi` in `app/src/lib/api.ts`. Test it in `tests/test_api.py` with
the `client` fixture (no network).

**New setting.** Add the key to `settings.KEYS` (and `SECRETS` if it is a secret, so it is masked as `••••1234`), read
it with `config.env("KEY")` / `config.flag("KEY")` at call time (never at import), add the control + strings in
`settings.tsx` / `i18n.ts`, add the row to the README table and the key name to `deploy/env.example` if the server
needs it. Test masking / layering in `tests/test_settings.py`.

**New source or platform.** Add the reader next to its siblings (`*_feed.py` for a list, `accounts.py` for an
account, `scan.py` for the Scan screen), register it in `watch.SITES` / `watch.classify`, fake its network in the tests
(`_transport` hooks, no live call in CI), and write in `docs/MODULES.md` what was checked live, when, and from where.

**UI change.** Strings in `i18n.ts` (English and Vietnamese), shadcn primitives from `components/ui`, TanStack Query
for data. Check the look against `docs/UI_REVIEW.md`, and look at the screen in Vietnamese too (longer labels).

**Workflow change.** Edit the YAML, then prove it: `release.yml` builds installers (no release) on any PR that touches
it; `deploy.yml` only runs by hand or with `AUTO_DEPLOY`, so review it line by line and say it was not run.

## 6. Gates (all green before a commit)

```bash
# 1. Engine lint + tests (CI runs these on Ubuntu and Windows)
uv run ruff check motio tests          # add tools/ when you touch it; CI doesn't lint it
uv run pytest
# 2. UI typecheck + build
cd app && pnpm build && cd ..
# 3. Rust (Linux needs libwebkit2gtk-4.1-dev libappindicator3-dev librsvg2-dev patchelf first)
cd app/src-tauri && cargo clippy --locked --all-targets -- -D warnings && cd ../..
```

- Tests put data in a temp `MOTIO_DATA` (`tests/conftest.py`); never point them at the real `data/`.
- `ruff format` and `cargo fmt` are not enforced (the code uses a 120-col style); don't reformat files.
- Engine smoke: `uv run python -m motio engine --port 0 --token t` prints the ready line (or an `error` line and exits
  when another engine already holds that data folder's `engine.lock`), then
  `curl -sS -H "Authorization: Bearer t" http://127.0.0.1:<port>/api/health`.
- UI in a plain browser (no Tauri, e.g. cloud sessions with Playwright): run the engine as above, then
  `cd app && VITE_ENGINE_URL=http://127.0.0.1:<port> VITE_ENGINE_TOKEN=t pnpm dev` and open `http://localhost:1420`
  (already allowed by the engine's CORS). The updater card needs Tauri.
- The real app on Linux (a cloud session too): with the packages of gate 3 and `mkdir -p
  app/src-tauri/resources/motio-engine`, `pnpm tauri dev` or `pnpm tauri build --debug --no-bundle` opens it in
  WebKitGTK, the closest there is to the Mac's WebKit (`xvfb-run` when there is no screen). `backdrop-filter` is not
  drawn there and videos need GStreamer's codecs.
- Say plainly what was not run (e.g. "not tested on Windows").

## 7. Ship fallback: commit → PR → CI → merge

Use this when not using `/ak:git`, `/ak:review-pr`, `/ak:ship` (§1).

1. **Commit.** Small, conventional, English: `feat(api): …`, `feat(app): …`, `feat(engine): …`,
   `fix(scan): …`, `test: …`, `docs: …`, `ci: …`, `chore: …`. Docs touched by the change (README tables,
   APP_PLAN, DEPLOY, CLAUDE.md layout) go in the same PR.
2. **Push and open the PR** without asking (§1).
3. **PR** against `master`, no template in the repo. Body: Before / After in plain words, a short How, and a
   Verification list (gates with test counts, what was checked on macOS / Windows / in the app).
   ```bash
   git push -u origin feat/<slug>
   gh pr create --base master --title "<commit title>" --body "<body>"
   ```
   In a cloud session without `gh`, use the GitHub MCP tools (`create_pull_request`, draft).
4. **CI** (§7 table below): wait in the background, then keep working:
   ```bash
   RUN=""; for i in $(seq 1 12); do RUN=$(gh run list --branch feat/<slug> --event pull_request --limit 1 --json databaseId -q '.[0].databaseId'); [ -n "$RUN" ] && break; sleep 10; done
   [ -n "$RUN" ] || { echo "no run"; exit 1; }
   gh run watch "$RUN" --exit-status || gh run view "$RUN" --log-failed | tail -80
   ```
   Red CI is work now: reproduce locally, fix, re-run the gates, push. Never skip or disable a test.
5. **Merge** as a merge commit, on the owner's go unless §1 lets you: `gh pr merge <N> --merge --delete-branch`.
6. **After merge:** `git switch master && git pull -q && git branch -d feat/<slug>`. Record any new
   landmine in §11 (propose a skill update) or project memory.

### GitHub Actions workflows

| Workflow | Trigger | Does | Needs |
|---|---|---|---|
| **CI** (`ci.yml`) | every PR, push to `master` | Engine (ubuntu + windows): `uv sync --locked`, ruff, pytest. Desktop app (ubuntu): `pnpm build`, clippy `-D warnings` | nothing |
| **Release** (`release.yml`) | tag `v*`; PRs touching it or `tools/{build_engine,engine_entry,fetch_ffmpeg}.py` (build only); manual | freezes the engine (`uv run --group build python tools/build_engine.py`), `.dmg` + `.app.tar.gz` (macOS arm64), `.msi` + `.exe` (Windows), signed update bundles, draft Release, then `latest.json` from `tools/updater_manifest.py` | secrets `TAURI_SIGNING_PRIVATE_KEY` (+ `_PASSWORD`); tag = app version |
| **Tag release** (`tag-release.yml`) | push to master that changes `version` in `app/src-tauri/tauri.conf.json`; manual (tags the current version if it has no tag) | creates tag `vX.Y.Z` on that commit unless it exists, then `gh workflow run release.yml --ref vX.Y.Z` | none (`GITHUB_TOKEN`: `contents: write`, `actions: write`) |
| **Prune releases** (`prune-releases.yml`) | a release is published; manual (`dry_run` on by default, `keep` = 1) | keeps the newest published GitHub Release, deletes older ones and drafts older than the newest published (`tools/prune_releases.py`, tests in `tests/test_prune_releases.py`); never the "latest" one; git tags stay | none (`GITHUB_TOKEN`: `contents: write`) |
| **Warm Rust cache** (`warm-rust-cache.yml`) | Monday + Thursday 02:23 UTC; push to master changing it; manual | `pnpm tauri build --no-bundle` on macOS + Windows and saves the Rust cache on master under the shared key `tauri-release`, which release builds (tags) read; a tag can't read another tag's cache, so without it each release compiles every crate | nothing |
| **Deploy (Hetzner)** (`deploy.yml`) | manual; push to `master` touching engine / `deploy/` only if var `AUTO_DEPLOY=true` | builds `ghcr.io/flowitup/motio-engine:sha-<commit>`, copies `deploy/` files to `/opt/motio`, `docker compose pull && up -d --wait` | secrets `HETZNER_HOST/USER/SSH_KEY/KNOWN_HOSTS`; var `MOTIO_PLATFORM` for ARM |

Watch any run with `gh run list --workflow <file> --limit 3` and `gh run watch <id> --exit-status`.

## 8. Release + in-app updates

1. Bump the same number in `app/src-tauri/tauri.conf.json`, `app/package.json`, `app/src-tauri/Cargo.toml` (and the
   `motio` entry of `Cargo.lock`) **and** `motio/__init__.py` (the engine reports it: Settings → App & engine shows it,
   which is how an out-of-date remote engine shows; `tests/test_version.py` fails when they differ), add
   `docs/releases/vX.Y.Z.md`, PR, merge. The in-app update replaces only the engine inside the app: a remote engine
   (Hetzner, the Windows PC) is updated separately, and the notes say so.
2. Merging the bump PR to master tags it: **Tag release** (`tag-release.yml`) sees `app/src-tauri/tauri.conf.json` change
   version, checks `app/package.json` and `motio/__init__.py` agree, creates `vX.Y.Z` on the merge commit (skips an existing
   tag) and starts **Release** on it with `workflow_dispatch` (a tag made with `GITHUB_TOKEN` does not trigger the tag-push
   build; a dispatch does, so no secret). Cloud sessions can't push tags, so this replaces the by-hand step; a tag the owner
   pushes by hand (`git tag vX.Y.Z && git push origin vX.Y.Z`) still works and the workflow then skips it. The tag must equal
   that version; a tag build without the signing secret fails on purpose. A bump that must not release is not a thing: don't
   change the app version on master unless it is a release.
3. The workflow leaves a **draft** Release with installers and `latest.json`. Installed apps only see an
   update once the owner **publishes** the draft.
4. Installers are unsigned (Gatekeeper "Open Anyway" / SmartScreen "Run anyway") and **bundle the engine**
   (PyInstaller onedir + static ffmpeg + `motio-asr`, the tinyasr program `tools/build_asr.py` builds with Rust; Whisper,
   mlx on a Mac, came back with the dub on 2026-12-29 and is the fallback since tinyasr, 2026-12-30). Settings → App & engine → "Another
   computer" (address + token) points the app at an engine on another machine, such as the Hetzner server.
5. Updater: the app checks the latest published release on launch and from Settings → App & engine.
   From 0.3.1 (PR #8, repo public) it reads `releases/latest/download/latest.json` with no token, and
   `latest.json` points at the tag's public download links. Publish a release only while the repo is public.
   (0.3.0 used a per-machine read-only token and API asset URLs; it still updates without one once public.)
6. Release notes: the title is `Motio vX.Y.Z` and the notes live in `docs/releases/vX.Y.Z.md` (Changes, Verification,
   Downloads, Full Changelog). The Release workflow puts the tag's file on the draft itself (title + body), so it must
   be in the bump PR. After editing a file of a release that already exists, the manual **Release notes** workflow
   (`release-notes.yml`, run it from Actions) applies every file there to its GitHub Release; it changes text only.
7. Old releases: only the newest published Release stays (owner: 3 on 2026-11-21, 1 on 2026-12-28). **Prune releases** (`prune-releases.yml`) runs when
   a release is published and deletes the older Release objects (notes, installers, `latest.json`) and any draft older than
   the newest published one; a newer draft is left alone. Git tags are kept, and `docs/releases/*.md` too (the **Release
   notes** workflow skips a tag with no Release). Deleting is permanent: try it first with Actions → Prune releases → Run
   workflow (dry run is the default).
8. Signing key (one time, owner): `cd app && pnpm tauri signer generate -w ~/.tauri/motio-updater.key`,
   `gh secret set TAURI_SIGNING_PRIVATE_KEY < ~/.tauri/motio-updater.key`, set the password secret; the
   public key sits in `plugins.updater.pubkey`. Losing the private key means installed apps can't update.

### Server (Hetzner)

Runbook: `docs/DEPLOY.md`. A Hetzner server runs Caddy and the engine image (2 vCPU / 4 GB is enough: it only finds and
downloads). Self-hosted Postiz (+ Postgres, Redis, Temporal, Elasticsearch) is the compose profile
`postiz` (`COMPOSE_PROFILES=postiz` in `.env`, 4 vCPU / 8 GB+); compose interpolates every service even when its
profile is off, so Postiz secrets are not `:?`-required in `compose.yaml`: `deploy.yml` checks them when the profile is on.

- Creating the server, DNS, `/opt/motio/.env`, GitHub secrets, running **Deploy (Hetzner)**, and anything
  over SSH on the server are production actions: wait for the owner's explicit go each time.
- Health: `curl -H "Authorization: Bearer <MOTIO_TOKEN>" https://motio.<domain>/api/health`.

## Landmines

- CI has no network to the platforms: tests fake yt-dlp, f2, Chrome and every site reader.
- YouTube often blocks downloads from datacenter IPs ("Sign in to confirm you're not a bot"); Bilibili usually works.
  Expect fewer sources on the server.
- `uv` is not on PATH when the app is launched from Finder / Explorer; `engine.rs` searches common locations. Keep that
  list in sync if you change how uv is found.
- Release asset names feed `tools/updater_manifest.py`: renaming bundles or changing `bundles:` in `release.yml` breaks
  updates unless the manifest targets and its test change too.
- yt-dlp rewrites the file given as `cookiefile` when `YoutubeDL` closes, and the engine runs several threads at once.
  `search._own_cookie_copy` therefore hands each thread its own temporary copy of `YTDLP_COOKIES_FILE`; never pass the
  configured path to yt-dlp directly. `settings.update` validates it with yt-dlp's own jar loader.
- `.claude/settings.json` denies `Read(./.env.*)` and `cat .env*`, which also blocks reading `.env.example`.
- Installers run the engine frozen by PyInstaller, not uv. A new dependency that loads data files or plugins at runtime
  may need `--collect-all` in `tools/build_engine.py`; `--collect-submodules mcp` breaks the Windows build (`mcp.cli`
  needs `typer`), so only `mcp.server`, `mcp.shared` and `mcp.types` are collected. Touch the packaging tools and the PR
  builds the installers, which proves it.
- The Release job "Build (macOS)" is sometimes cancelled when GitHub has no macOS arm64 runner ("not acquired by
  Runner"): re-run the failed job, it is not the code.
- An older database still holds the tables of the deleted video modes (`project`, `trend`, `channel`, `usage`, ...);
  nothing reads them and nothing may drop them without the owner's word.

## 9. Cleanup (last step)

Stop the engine, `pnpm dev` / `tauri dev`, and any background CI watchers you started. Leave `data/`
alone except for test data you created and said you would delete. `git status` must be clean or
explained.
