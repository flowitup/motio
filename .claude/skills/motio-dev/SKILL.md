---
name: motio-dev
description: Develop Motio (flowitup/motio), the Python engine plus Tauri/React desktop app that turns Chinese hot news, or any topic or pasted video links, into French 9:16 videos. Use for any feature, bug fix, test, CI, release, updater or Hetzner deploy work in that repo; runs every task as ak:brainstorm → ak:cook → ak:git / review-pr / ship.
---

# Motio development

Motio = a Python 3.12 **engine** (`motio/`, FastAPI + SQLite, uv) that runs the video pipeline, and a
**Tauri 2 + React 19 + TypeScript** desktop shell (`app/`) that talks to it over HTTP. Two project modes:
**news** (a NewsNow hot topic) and **topic** (an explainer on any topic and / or pasted video links). Single owner
(Manh Trung, GitHub `yaiba2307`), macOS Apple Silicon + Windows x64. Not a SaaS.

Repo `github.com/flowitup/motio`, **public** since 2026-09-26 (so the updater needs no token): treat
everything pushed as public. Default branch **`master`** (renamed from `main` on 2026-09-26). Owner's local clone: `~/Works/motio`.

## 0. Sources of truth, in order

1. `CLAUDE.md` (repo root): the rules. `docs/MODULES.md`: what each module does and why, read the entry before changing
   one. `docs/SECURITY.md`: tokens, cookies, downloads, the engine's API, Studio pages.
2. `docs/APP_PLAN.md`: scope and milestones (M1 engine API ✓, M2 desktop app ✓, M3 packaging ✓ (engine in
   the installers), Server + Postiz ✓, In-app updates ✓, Blueprint GĐ0 ✓, "Beyond hot news" A topic mode ✓,
   B watchlist ✓ → C French dub (GĐ2 parts 1 + 2 ✓), Windows home server (runbook + script + cookie file + disk space) ✓, Video length 62–90 s ✓, GĐ1 channel profiles + gates + auto-send ✓, GĐ1 16:9 copy +
   auto-make ✓, Slack alerts ✓, GĐ3 part 1 AI video (AI pictures + Ken Burns) ✓, GĐ3 part 2 AI clips (fal H3 Max) ✓, M4 automation later). Anything not in it is a new ask: confirm scope with the owner before
   building it. The owner builds the rest of the blueprint one phase at a time, each brainstormed first.
3. `docs/DEPLOY.md` for the server, `docs/RELEASING.md` for release / updater steps, `docs/FEATURES.md` for what each feature does.
4. Project memory (feature list with status, publishing rules, infra). It goes stale: re-check the code
   before calling anything done.
5. The 25/09 "Xưởng Video" blueprint is the long-term vision only; APP_PLAN wins where they conflict.

This skill lives in the repo at `.claude/skills/motio-dev/SKILL.md` (source of truth, loaded by every Claude Code
session in the repo, cloud included). When a change makes it stale, update it in the same PR.

Talk to the owner in the language they wrote in (usually Vietnamese). Keep summaries short: what works,
what is left, what they must do.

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
- The §6 gates run before any ak step that commits; `/ak:cook` and `/ak:ship` do not replace the render
  smoke for render / tts / pipeline changes.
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
- Never commit `data/` (SQLite, downloaded sources, rendered projects).

## 3. Where things live

| Change | Files |
|---|---|
| Hot-topic fetch, translate, score | `motio/newsnow.py` |
| Source search / download (yt-dlp), pasted links | `motio/search.py` (`YTDLP_COOKIES_FROM_BROWSER` only for pasted links and followed Bilibili spaces; `YTDLP_COOKIES_FILE` wins over it and also covers Bilibili search / downloads: `cookie_file`, `check_cookie_file`, `_cookie_opts`, `_file_cookie_opts`, `_own_cookie_copy`; Bilibili falls back to its own API in `motio/bilibili_dl.py` when yt-dlp cannot read the page); tests `tests/test_search.py`, `tests/test_bilibili_dl.py` |
| Transcription | `motio/asr.py` (mlx-whisper on macOS arm64, faster-whisper elsewhere) |
| Any LLM call | `motio/llm.py` only (`complete`, `ask_json`, `parse_json`) |
| Voice | `motio/tts.py` (ElevenLabs with timestamps, or Gemini TTS one request per line with no alignment: `provider`, `_gemini`, `GEMINI_VOICES`, `voices_of`; `TTS_PROVIDER` / `GEMINI_*` settings; macOS `say` is a dev fallback only), `docs/GEMINI_TTS.md`; tests `tests/test_gemini_tts.py` |
| 9:16 render, overlays | `motio/render.py` (Pillow draws text and karaoke frames, FFmpeg composes; `snap_start` / `snap_end`) |
| French karaoke captions, SRT / ASS | `motio/captions.py` (`word_times`, `french_words`, `build_cues`, `to_srt`, `to_ass`) |
| Scene cuts | `motio/scenes.py` (FFmpeg `select='gt(scene,0.3)'`, cached next to each source) |
| Pipeline steps, retry, links, quota, video length | `motio/pipeline.py` (`STEPS`, `produce`, `resume`, `add_links`, `rerender`, `_subject`, `MIN_SECONDS` / `MAX_SECONDS`, `target_seconds`, `_fit`) |
| Topic mode (explainer from any topic or links) | `motio/topic.py` (prompts, `DURATIONS`, `create`); project `mode` column in `motio/db.py` |
| Settings layer | `motio/settings.py` (`KEYS`, `SECRETS`; `data/settings.json` over `.env`, read at call time) |
| Paths, binaries, OS checks | `motio/config.py` (`which()`, `env()`, `flag()`, `IS_MAC`/`IS_WIN`) |
| JSON API, refresh scheduler | `motio/api.py` (`create_app(token, headless)`; `REFRESH_EVERY_MIN`) |
| CLI / engine entrypoint | `motio/__main__.py` |
| Edit a project's script, delete a project | `motio/edit.py` (`script_view`, `save_script`, `delete`), `pipeline.write_post`; `app/src/components/{script-card,delete-project}.tsx` |
| Postiz posting | `motio/postiz.py` (`publish`, `publish_project`, `project_video`: vertical / wide), `app/src/components/publish-card.tsx` |
| 16:9 copy of a video | `motio/render.py` (`Layout`, `VERTICAL` / `WIDE`, `_compose`, `render(..., wide=True)` → `final_wide.mp4`), `pipeline._voice_render_post` / `send_to_postiz`, profile `wide_postiz`; tests `tests/test_render.py` (needs FFmpeg), `tests/test_pipeline.py` |
| Auto-make above a channel's score (news topics, and new Trending / Followed videos when the profile sets `auto_clips`) | `motio/automake.py` (`profiles`, `plan`, `picks`, `start`, `start_clip`, `make`), `api._refresh(auto=True)` / `_automake` (after the scheduled refresh and the scheduled watch check), `db.count_auto_since`, profile `auto_score` / `auto_daily` / `auto_clips`, CLI `automake`; tests `tests/test_automake.py` |
| Menu: one entry holds several pages as tabs (Discover = Feed / News topics / Scan, Tools = Quick jobs / Remove logo); every page keeps its own route, so old links work | the Feed is `pages/clips.tsx` (followed sources + new videos) with the Trending lists card `components/trending-sources.tsx` (`/trends` redirects to `/clips`); Channels (`ChannelsPanel`) and Stats (`StatsPanel`) are tabs of Settings (`/channels`, `/stats` redirect to `/settings?tab=…`); `app/src/components/section-tabs.tsx` (`SECTIONS`, `SectionTabs`, `inSection`), the rail in `app/src/App.tsx` (`NAV`, `RailItem`), strings `t.nav.discover` / `t.nav.quickJobs`; a page of a section puts `<SectionTabs>` next to its `PageTitle` |
| Review queue (everything waiting at a gate on one screen, keyboard approve, approve all scripts) | `app/src/pages/review.tsx` (route `/review`, opened from the Projects top bar), strings `t.queue`; uses `projectPage({status: "review"})` and `approve` only |
| "Channels" profiles: badge, script style, voice, hashtags, gates, auto-send | `motio/channels.py` (`clean`, `pick`, `attach`, `for_project`, `badge_for`, `next_slot`), `channel` table in `motio/db.py`, `pipeline._await_review` / `_deliver` / `send_to_postiz` / `approve_video`, `/api/channels`, `POST /api/projects/{id}/approve`, `app/src/pages/channels.tsx`, `app/src/components/channel-choice.tsx`; tests `tests/test_channels.py` |
| French dub mode (excerpt, translation to fit, voice placement, subtitle blur, compare) | `motio/dub.py` (`create`, `from_clip`, `pick_excerpt`, `script`, `voice`, `assign_voices`, `speaker_list`, `detect_band`, `render_args`, `view`, `update`), `motio/separate.py` (MDX-Net `ensure_model`, `demix`, `instrumental`), `render.Piece(still=…)` / `blur_filter`, `captions.build_cues(hold=…)`, profile `glossary` / `dub_voices`, `POST /api/dubs` (`whole`), `POST /api/clips/{id}/dub` (`whole`), `PUT /api/projects/{id}/dub`, CLI `dub <link> [start end | whole]`, `app/src/components/dub-cards.tsx`; tests `tests/test_dub.py`, `tests/test_separate.py` |
| Clip mode (best moments of a long video → vertical clips, original sound kept; Claude picks, or the user picks in Clip Studio) | `motio/clipper.py` (`start` / `job_view` background analysis, `moments` / `tidy` / `loud_moments`, `create` / `export`, `clean_clip` / `clean_crop` / `_x_expr`, `follow_face` / `track_job` / `track_project` (+ `motio/facetrack.py`: OpenCV Haar face tracking for the 9:16 frame), `script` (captions + title + hook), `render_clip`, `view` / `update`; `meta.clip`), `pipeline._clip_render_post` (clip branch of `_voice_render_post`; steps: search → download → transcribe → script → voice = render), `write_post(voice=False)`, `POST /api/clipper/analyze`, `GET /api/clipper/{id}`, `POST /api/clipper/export`, `PUT /api/projects/{id}/clip`, `POST /api/clipper/{id}/track`, `POST /api/projects/{id}/clip/track`, CLI `clip`, `ClipConsole` in `app/src/pages/new-video.tsx`, `app/src/pages/clip-studio.tsx`, `app/src/components/clip-edit-card.tsx`; tests `tests/test_clipper.py` (real FFmpeg render of a synthetic video) |
| Hide burned-in text / a fixed watermark on each project source: blurred boxes, logo cover, keep area (zoom) | `motio/masks.py` (`clean_box`, `clean`, `cover_png`, `attach`, `update`, `view`, `MAX_BOXES`, `MIN_KEEP`; `meta.masks[url] = {boxes: [{box, logo}], keep}`), `motio/logos.py` (`list_all`, `add`, `remove`, `path`; `data/logos/`), `render.blur_filter` (one box or a list) + `render_piece` (`blur`, `cover`, `keep`), `masks.attach` in `pipeline._voice_render_post`, `dub.render_args` (subtitle band + boxes), `PUT /api/projects/{id}/masks`, `/api/logos`, `app/src/components/{source-masks-card,logos-card}.tsx`; tests `tests/test_masks.py` (real FFmpeg blur / logo / zoom checks), `tests/test_api.py::test_masks` / `test_logos` |
| Mirror / colour filter per project source (one setting for every scene of an AI video) | `motio/effects.py` (`clean`, `attach`, `update`, `view`, `COLORS`, `AI_KEY`; `meta.effects[url \| "ai"] = {mirror, color}`), `render.COLOR_FILTERS` / `effect_filter` + `render_piece` (`effects`), `effects.attach` in `pipeline._voice_render_post`, `PUT /api/projects/{id}/effects`, `app/src/components/source-effects-card.tsx`; tests `tests/test_effects.py` (real FFmpeg mirror / mono checks), `tests/test_api.py::test_effects` |
| "Remove logo" tool (remove a static logo from a video the user picks) | `motio/delogo.py` (`find_static`, `start` / `run` / `cancel`, targets `p<id>-<i>` / `u<hex>`, scopes via `scope_ranges`: a project source only `used`, an upload `all` / `range`, used parts from the render's `timeline.json` via `pieces` / `merge`, `uncovered` warning after a render), `motio/inpaint.py` (LaMa fill: `ensure_model`, `Patch`, `video(ranges=…)`), `/api/delogo/*`, `app/src/pages/delogo.tsx`; tests `tests/test_delogo.py` |
| Video templates (how a video looks: captions, title band, frame, camera; built-in + the owner's, picked per video / channel / project) | `motio/looks.py` (`DEFAULT`, `clean`, `FONTS`; the default look renders byte-identical to the old output), `motio/video_templates.py` (`builtin`, `listing`, `apply`, `attach`, `look_for`, `from_project`, `preview`, `export` / `import_json`), `motio/assets/fonts/` (OFL only, `tools/build_engine.py --add-data`), `render.py` (`look` through `overlay_png`, `caption_png`, `look_layout`, `camera`, `_backdrop`), `meta.look` / `meta.template`, `template` table, channel field `template`, `/api/templates*`, `PUT /api/projects/{id}/template`, `app/src/pages/templates.tsx`, `components/{template-choice,project-template-card}.tsx`; tests `tests/test_video_templates.py`, `tests/test_api.py` (template tests); sources and licences `docs/TEMPLATES.md` |
| Tools page (download, transcribe, translate subtitles, read aloud, burn subtitles; jobs chain) | `motio/toolbox.py` (`start`, `run`, `recover`, `parse_subs`, `segment_entries`, `translate`, `burn_cues`, `burn_layout`, `RUNNERS`), `/api/tools/*`, `render.write_caption_track(plain=True)`, `app/src/pages/tools.tsx`; tests `tests/test_toolbox.py` |
| Stats page (ElevenLabs characters and estimated cost per project / channel / tool, monthly budget) | `motio/usage.py` (`context`, `record_tts`, `cost`, `for_project`, `summary`, `over_budget`), `tts.synthesize` records, `db.usage` table, `GET /api/stats`, `app/src/pages/stats.tsx`; tests `tests/test_usage.py` |
| AI video mode (scenes from a topic, AI pictures, Ken Burns) | `motio/creator.py` (`create`, `tidy`, `prompt`, `pictures`, `timeline`, `render_args`, `needs_review`, `view`), `motio/images.py` (`make`, `generate`, `check_ready`, `cost`, `key`, `REVIEW_PROVIDERS`, `_transport` test hook), `render.Piece.motion` / `kenburns()`, `pipeline._step_ai_script` / `_finish_script` / `_voice_render_post`, `edit.reroll_picture`, `POST /api/ai`, `POST /api/projects/{id}/scenes/{i}/redo`, `IMAGE_PROVIDER` / `FAL_KEY` (secret) / `IMAGE_STYLE`, `AiForm` in `app/src/pages/projects.tsx`, scene rows in `app/src/components/script-card.tsx`; tests `tests/test_creator.py` (motion render needs FFmpeg) |
| Studio videos (132 styles drawn in code + 279 guided styles Claude writes from a description (`assets/studio/guided/`, `skeleton`, `guide_text`, `playbooks`; lemo's CC BY-NC text never copied): Canvas / WebGL pages played by headless Chrome through Node, narration + adapted page + sound mix) | `motio/studio.py` (`catalog`, `choose`, `windows`, `adapt`, `repair`, `validate`, `check`, `build_scene`, `draw`, `make`, `create`, `view`, `ready`), `motio/studio_audio.py` (`synth_sfx`, `synth_bgm`, `master`), `motio/assets/studio/` (copied `core/` Node scripts, `styles/`, `knowledge/`, `vendor/`, `previews/` from `tools/studio_previews.py`), `pipeline._step_studio_script` / `_voice_render_post`, `POST /api/studio`, `GET /api/studio/styles`, CLI `studio`, `StudioConsole` + `components/studio-styles.tsx`; docs and licences `docs/STUDIO.md`; tests `tests/test_studio.py` (Node tests skip without Node, a browser and FFmpeg) |
| Picture review for AI videos (stop after the pictures, approve / redo each shot, then voice + render) | `motio/shots.py` (`enabled`, `ready`, `make`, `view`, `redo`, `approve`, `approve_all`, `check_continue`, `check_remake`, `NotWaiting`; approval = key of the current picture in `meta.ai.shots`), `creator.create(review_shots=…)` / `creator.make_picture`, gate in `pipeline._voice_render_post` (`REVIEW_STEPS["shots"]`), `/api/projects/{id}/shots/*`, CLI `ai … review` / `approve`, `ShotsCard` in `app/src/components/shots-card.tsx`, switch in `AiConsole` (`app/src/pages/new-video.tsx`); tests in `tests/test_creator.py` (picture review section) |
| Same faces + per-video cast for AI videos (one reference portrait per character, scenes made from it) | `creator.faces_on` / `faces` / `face_prompt` / `face_file` / `make_face`, `creator.make_picture` returns (path, new, usd), `images.make(refs=…)` + `FAL_EDIT_URL` / `REF_PROVIDERS` / `REF_PRICE`, `series.merge` / `for_project`, `shots.face_rows` / `redo_face`, `POST /api/projects/{id}/shots/faces/{i}/redo`, `AiIn.cast` / `same_face`, `FaceTile` in `shots-card.tsx`, Characters box in `AiConsole`; tests in `tests/test_creator.py` and `tests/test_series.py` |
| AI clips (some scenes of an AI video become fal H3 Max clips) | `motio/aiclips.py` (`pick`, `limit`, `prompt`, `make`, `generate`, `check_ready`, `cost`, `used`, `_transport` test hook), `creator.animate` / `creator.timeline(scenes)`, `pipeline._voice_render_post` (after the voice), `usage.record_clip` / `clip_price` / `for_project().clip_usd`, channel field `ai_clips`, project `meta.ai.clip_limit` / `clips`, `AI_CLIP_USD_PER_SEC`; tests in `tests/test_creator.py` (`clip_fake`) |
| Series and characters for AI videos (cast looks in front of picture prompts, episode recaps) | `motio/series.py` (`parse_cast`, `named`, `with_cast`, `earlier`, `block`), `creator.prompt` / `tidy` (`plan["cast"]`, `recap`), `pipeline._step_ai_script`, channel fields `series` / `cast` (`channels.clean` strict), project `meta.ai.episode` / `recap`, Series / Cast fields in `app/src/pages/channels.tsx`; tests `tests/test_series.py` |
| HeyGen Video 1 clips (second `aiclips` provider, forces the video gate) | `aiclips.py` (`PROVIDERS`, `provider`, `_heygen_clip` (job id kept in `<clip>.job`), `trial` / `trial_args`, `REVIEW_PROVIDERS`, `_transport` / `_sleep` hooks), `usage.clip_price(provider)`, `CLIP_PROVIDER` / `HEYGEN_API_KEY` (secret) in `settings.py`, CLI `clipcheck`, `creator.clips_need_review`; tests `tests/test_heygen_clips.py` |
| Quality check after the render | `motio/qa.py` (`run`, `findings`, `repeats`, `check_project`, `failed`), hook in `pipeline._voice_render_post` + `pipeline._why_held` / `_deliver`, `meta.qa`, `QualityCard` in `app/src/pages/project-detail.tsx`; tests `tests/test_qa.py` (real FFmpeg files; `conftest.py` stubs `qa.run` for the tests that fake the render) |
| Followed accounts (Kuaishou / Douyin / Weibo) and the Scan screen (account / hashtag / keyword → table → download, follow, CSV) | `motio/accounts.py` (`identify`, `parse`, `fetch`, `AccountError`, `_weibo` / `_douyin` / `_kuaishou`; test hooks `_transport` / `_douyin_page`; Kuaishou needs the owner's cookies via `search.site_cookies`, a captcha is reported never solved), `watch.classify` / `check` (kind `account`), `motio/scan.py` (`options`, `check`, `start`, `view`, `stop`, `latest`), `/api/scan/*`, `app/src/pages/scan.tsx` (download selected = one Tools download job each); tests `tests/test_accounts.py` |
| Bilibili trending lists as followed sources | `motio/trending.py` (`parse`, `fetch`, `usable`, `clip`, `_transport`, `CATEGORIES`, `_tag` / `_category`, wbi `_signed`), source kind in `watch.py` / `db.py`, quick-add in `app/src/pages/clips.tsx`; tests `tests/test_trending.py` |
| Trending screen: videos by category or tag, voice removed, news off by default | `trending.CATEGORIES` / `bilibili:category:<key>` / `bilibili:tag:<word>`, `GET /api/categories`, `config.news_topics()` (`NEWS_TOPICS`), `meta.mute_source` (`watch.produce(mute_voice=)`, `render.SRC_VOLUME`, `pipeline._voice_render_post`), `app/src/pages/trend-videos.tsx` + `components/clip-card.tsx` (shared with Followed), the old NewsNow page is `/news` (`pages/trends.tsx`) |
| Douyin links downloaded through the f2 package (no cookies) | `motio/douyin.py` (`download`, `_ask` (up to `TRIES` requests), `pick_stream`, `find_id` / `_resolve_id` / `_post_id`, `_save` + `_only_public_https`, `_f2` (background load, `_F2_LOAD_WAIT`), `_is_network_error`, `Unavailable` / `Unreachable`; test hooks `_fetch` / `_client` / `_resolve_host` / `_pause` / `_resolve_id`), hook in `search.download` (f2 first, then yt-dlp on the plain video link), `search.clean_links` (picks the link out of a pasted share sentence), `[[tool.uv.dependency-metadata]]` for `f2` in `pyproject.toml`, `--collect-all f2` in `tools/build_engine.py`; docs `docs/DOUYIN_F2.md`; tests `tests/test_douyin.py`, `conftest.py` switches `douyin._f2` off so no test calls Douyin |
| More Chinese sites for pasted links (Xiaohongshu, Weibo, Xigua, Kuaishou, Haokan, Zhihu) | `motio/platforms.py` (`identify`, `normalize`, `expand`, `hint`), `motio/haokan.py` (`find_id`, `pick`, `download`; `_transport` hook), `motio/kuaishou.py` (runs the `videodl` command, Kuaishou client only), hooks in `search.download`; docs `docs/CN_PLATFORMS.md`; tests `tests/test_platforms.py`, `test_haokan.py`, `test_kuaishou.py`, `test_search.py` (last block) |
| A video file added by hand as a source (Douyin etc.) | `motio/localfile.py` (`save`, `parse`, `check`, `source`), `search.clean_links` / `search.download`, `douyin.is_douyin`, `POST /api/uploads`, `app/src/components/add-video-file.tsx` (New video, project sources, trend links); tests `tests/test_localfile.py` |
| Windows PC at home as the 24/7 engine (Mac = remote client, nothing stored on the Mac) | `tools/windows/motio-server.ps1` (Task Scheduler task "Motio engine", Tailscale-only bind, firewall rule, launcher + token under `%LOCALAPPDATA%\MotioServer`), runbook `docs/WINDOWS_SERVER.md`; `config.disk()` → `/api/health` `disk`, shown in `HealthCard` (`app/src/pages/settings.tsx`) |
| Google Drive as main storage (finished projects and idle sources leave the machine) | `motio/drive.py` (`sign_in_start` / `sign_in_poll`, `upload` (resumable + md5), `offload_project` / `offload_sources` / `sweep` / `start_sync` / `after_done`, `ensure` / `restore_project` / `restore_glob`, `open_stream`, `forget_project`, `purge_orphans`; `_transport` / `_sleep` test hooks), `db.drive_*` (`drive_file`, `drive_folder`), hooks in `pipeline._produce` / `_load_sources` / `saved_narration` / `_deliver` / `approve_video`, `postiz.project_video`, `edit.delete`, `creator.media`, `api` `/media` fallback + `/api/drive*`, `DRIVE_*` settings, Storage section in `app/src/pages/settings.tsx` (`DriveActions`); docs `docs/GOOGLE_DRIVE.md`; tests `tests/test_drive.py` (fake Drive) |
| Connector for Claude (MCP server in the engine: OAuth with a password, six read / pick / download tools, signed `/dl` links; off by default) | `motio/connector.py` (`Connector`, `Dispatch`, `PREFIXES`, `Links`, `start_download`, `_video`, `status`), `motio/connector_auth.py` (`Provider`, `redirect_allowed`, `sign_in_form`), `db.connector_*` + `clip.picked_at` (`set_clip_picked`, `list_picked_clips`, `list_recent_clips`), `CONNECTOR_*` settings, `/api/clips/{id}/pick`, `/api/connector*`, `ConnectorCard` in `app/src/pages/settings.tsx`, pick button in `components/clip-card.tsx` / `pages/scan.tsx`; docs `docs/CONNECTOR.md`; tests `tests/test_connector.py`. SDK tools returning a dict give JSON text only (no structured content) |
| Slack alerts (review / done / failed, one-way Incoming Webhook) | `motio/notify.py` (`valid`, `send`, `project`, `escape`), hooks in `pipeline._await_review` / `_deliver` / `approve_video` / failure handlers, `SLACK_WEBHOOK_URL` (secret), `POST /api/notify/test`, Settings card in `app/src/pages/settings.tsx`; tests `tests/test_notify.py`, `fake_slack` fixture |
| Legacy Jinja dashboard | `motio/web.py` + `templates/` (to be removed; don't extend) |
| UI API client + types | `app/src/lib/api.ts` |
| Engine connection (local/remote) | `app/src/lib/engine.tsx`, `app/src-tauri/src/engine.rs` |
| In-app updater | `app/src-tauri/src/updater.rs`, `app/src/lib/updater.tsx`, `tools/updater_manifest.py` |
| Engine packaging (installers) | `tools/build_engine.py` (PyInstaller onedir), `tools/engine_entry.py`, `tools/fetch_ffmpeg.py` → `app/src-tauri/resources/motio-engine/` |
| Screens | `app/src/pages/{trends,projects,project-detail,settings}.tsx` |
| UI strings | `app/src/i18n.ts` (the only place for UI text: `en` + `vi` catalogs, `t`, `setLang`, `useLang`) |
| Engine messages the app shows | `motio/i18n.py` (`tr`, `tr_n`, Vietnamese in `VI`; language from `UI_LANG`); `tests/test_i18n.py` |
| UI primitives | `app/src/components/ui/*` (shadcn), Tailwind 4 |
| Tauri permissions / config | `app/src-tauri/capabilities/default.json`, `app/src-tauri/tauri.conf.json` |
| Server stack | `Dockerfile`, `deploy/` (compose, Caddyfile, env.example, bootstrap.sh), `docs/DEPLOY.md` |
| GitHub Actions | `.github/workflows/{ci,release,tag-release,deploy}.yml` (§8) |

Project output folder `data/projects/<id>/`: `script.json`, `audio/`, `final.mp4`, `thumb.jpg`,
`post.txt`, `sources.txt`, `captions.srt`, `captions.ass`, and `delogo/<i>/clean.mp4` when a source had its logo
removed (`meta.sources[i].path` then points there, `orig_path` keeps the cached original). Uploads for the logo tool
live in `data/tools/delogo/<hex>/`.

## 4. Non-negotiables

- **Cross-platform engine.** Guard OS code with `platform.system()` (via `config.IS_MAC` / `IS_WIN`),
  use `pathlib`, find binaries through `config.which()` (honours `MOTIO_FFMPEG`, `MOTIO_FFPROBE`,
  bundled `bin/`). No `/opt/homebrew` or `C:\` outside that lookup helper.
- **All LLM calls through `motio/llm.py`, on the Anthropic API only** (owner, 2026-10-08: `claude -p` is gone). The
  main model (`LLM_MODEL`, default `claude-opus-5-5`) writes; `light=True` calls use `LLM_MODEL_FAST` (default
  `claude-haiku-5-5`). Every call is recorded in `usage` (kind `llm`, `usage.PRICES`) and counts in the monthly budget.
- **Language.** The UI is English (default) or Vietnamese, switched in Settings → Language (owner, 2026-09-28).
  Every new UI string goes into **both** catalogs in `app/src/i18n.ts` (`vi: Messages`, so a missing one fails
  `pnpm build`); read `t.…` while rendering, never in a module-level constant, or the switch won't show it. Every new
  engine message the app shows (step label, log line, error) is English inside `tr("… {field}", field=…)` /
  `tr_n(n, "noun")` with its Vietnamese added to `i18n.VI` (`tests/test_i18n.py` fails otherwise; `step("Label", …)`
  translates the label). CLI help and the legacy dashboard stay English. Video content and post text are French. Code, identifiers, commits and the README in English (since PR #10;
  `docs/DEPLOY.md` is still Vietnamese); short comments may be Vietnamese.
- **Content rules.** Keep "Voix off générée par IA." in the post and the platforms' AI flags (AI Act art. 50).
  The owner removed the on-video "Voix de synthèse (IA)" label on 2026-09-26; don't re-add it unless they ask.
  Always write `sources.txt`; sources are never shown on the video or in the post (owner, 2026-10-18). News videos carry an original French script; source clips only illustrate, in short segments.
- **Logo removal stays manual.** The only watermark / logo removal is the "Remove logo" tool (`motio/delogo.py`,
  owner's ask 2026-09-27): the user picks one video (a project source or an upload) and starts it; the owner removed
  the rights confirmation (PR #19) and the per-source rights field (PR #21). A rights value sent through the API is
  still recorded on the source (`meta.sources[i].delogo`) and, once every source is declared, on `meta.rights`: keep
  that. Never apply it automatically in the pipelines or in batch, and **never build** anything that evades
  duplicate / Content ID detection. The second manual path (owner, 2026-10-18) is `motio/masks.py`: only boxes (blur,
  or blur + the owner's logo) and a keep area (zoom) a person drew on a project's source are applied at render; no
  auto-detected, channel-wide or batch box.
- **Mirror / colour filter** (`motio/effects.py`, owner, 2026-10-18) are turned on per source by hand and applied at
  render; never automatic, per channel or in batch. They are not a way to slip someone else's video past duplicate /
  Content ID detection.
- **AI videos never reuse footage, and only some providers are cleared.** `creator.needs_review(proj)` (provider in
  `images.REVIEW_PROVIDERS`: Modal's Qwen 2.1 research licence, the placeholder; or a fal model outside `images.CLEARED_FAL_MODELS`, which is empty) forces the video gate even when the channel has none
  (when it would send to Postiz). Pictures are made right before the voice (`_voice_render_post`), after the script gate, so nothing is paid
  for before a person approves. The post adds "Images générées par IA."; no real, recognizable people in prompts. Real generation needs a
  key (`FAL_KEY`) the sandbox doesn't have: tests use `images._transport` (httpx MockTransport) and the placeholder provider.
  AI clips (`aiclips.py`) are made after the voice and are paid per new clip: they are recorded in `usage` (kind `clip`), stop at
  `MONTHLY_BUDGET_USD`, never fail a video (the scene keeps its picture and camera move), and change the post label to
  "Images et vidéos générées par IA." (`pipeline.write_post(ai_clips=)`, also on script edit). The module is `aiclips`, not
  `clips`: `clips` already means source footage (`ln["clips"]`) and the New videos list.
- **French dubs keep other people's pictures and words.** Like any project a dub is auto-sent to Postiz only through a
  channel profile that lists Postiz channels with its video gate off. The subtitle blur (`dub.detect_band`, the user's box)
  covers the subtitle band only, never a logo; nothing in the dub is built to evade duplicate / Content ID detection.
  The 67 MB separation model is fetched once and sha256-checked (`separate.ensure_model`); dubs must still land in 62–90 s, except the "Whole video" option (`meta.dub.whole`, owner 2026-10-18): it keeps the source's own length, `dub.too_long_to_send` holds one longer than 90 s at the video gate (Reels limit), `tts` reads long scripts in batches (`EL_MAX_CHARS`), `separate.instrumental` works in windows, `dub.mix` mixes in groups, `dub.translate` asks Claude 40 lines at a time.
- **No source rights.** The app does not ask for the source video's rights (owner, 2026-10-18: "remove this for all
  actions that need to put it as mine, we don't mind if the video came from nowhere"): no rights field in the UI or the
  API, and no rights gate — a dub or an explainer is auto-sent like any video through a channel profile that lists
  Postiz channels with its video gate off. Don't add a rights step back unless the owner asks.
- **Video length 62–90 s** (owner rule, 2026-09-26; the dub "Whole video" option and an AI video of a length the owner picks (`creator.is_free`, 30 s–30 min, `pipeline.length_rule`) are the owner's exceptions, 2026-10-18; a finished video over 90 s never goes to Postiz on its own, `pipeline.too_long_to_send`). Every video, news or topic, lasts at least 62 s
  (1 min 2 s) and at most 90 s (Facebook Reels API cap): `pipeline.MIN_SECONDS` / `MAX_SECONDS`,
  `target_seconds()` clamps requests (default 80), `_fit()` has Claude lengthen or shorten the script once,
  and render pads the tail to `MIN_SECONDS`. Don't change these bounds without the owner.
- **Engine protocol.** `python -m motio engine` prints exactly one JSON ready line on stdout
  (`{"event":"ready","port":N,...}`); everything after goes to stderr. Don't `print` to stdout before it.
  `/api/*` needs `Authorization: Bearer`; only `/media/*` and the SSE `/events` route accept `?token=`.
  A non-loopback `--host` requires `--token` (on the server it comes from `MOTIO_TOKEN`).
- **Posting** goes only through Postiz's Public API (`POST /api/projects/{id}/publish`, draft by default).
  Never call TikTok / YouTube / Meta / X APIs directly. Automatic sending happens only for a project whose channel
  profile lists Postiz channels, after its gates (`pipeline._deliver`), once per project; later re-renders don't post
  again. A Postiz failure is logged (`meta.send_error`), never fails the video.
- **Approval gates.** A profile's script gate stops `produce` after the script step with status `review`
  (`meta.review = script`) and frees the worker; the video gate stops after the render (`meta.review = video`).
  `review` is not busy (edit, retry, delete allowed) and ends the SSE stream; `produce` clears a pending review.
  Projects without a profile never stop. The video badge comes from `channels.badge_for` ("ACTU CHINE" only for news
  without a profile).
- **Updater trust.** Never commit the updater private key or any GitHub token, and never compile a token
  into the app. From 0.3.1 (PR #8, repo public) the updater needs no token at all.

## 5. Recipes

**New API route.** Add it inside `create_app` in `motio/api.py` with `dependencies=[Depends(auth)]`;
long work goes on the job queue and returns 202. Add the call + its type to `makeApi` in
`app/src/lib/api.ts`. Test it in `tests/test_api.py` with the `client` fixture (pipeline mocked, no network).

**New setting.** Add the key to `settings.KEYS` (and `SECRETS` if it is a secret, so it is masked as
`••••1234`), read it with `config.env("KEY")` / `config.flag("KEY")` at call time (never at import),
add the control + strings in `settings.tsx` / `i18n.ts`, add the row to the README `.env` table and the
key name to `deploy/env.example` if the server needs it. `.env.example` can't be edited from Claude sessions
(§11), so list new keys in the PR body for the owner to add by hand. Test masking / layering in
`tests/test_settings.py`.

**Pipeline change.** `produce` runs `STEPS` = search → download → transcribe → script → voice (voice +
render + post) for both modes; `_subject(proj)` gives the prompts either the trend (news) or the expanded
topic (topic), and pasted links (`meta.links`) are always used before search fills the rest. Each step saves what the next one needs (`meta.chosen`, `meta.sources`, transcript caches,
`script.json`) so `resume()` can continue from the step that broke, or redo from any step (`POST
/api/projects/{id}/retry {start?}`, CLI `retry <id> [step]`). A new or changed step must keep that true:
update `available_steps` / `resume_point` / `_invalidate` and cover it in `tests/test_pipeline.py`. Keep the
`step(name, pct, log)` progress ranges monotonic. Failures raise; the project is marked `failed`.
Any script or voice change must keep the result inside 62–90 s (§4).

**Topic mode change.** Prompts and `create()` live in `motio/topic.py`; the route is `POST /api/projects`
(`TopicIn`: `topic`, `links`, `links_only`, `duration` in `topic.DURATIONS`), the CLI is
`topic "<topic>" [link ...]` (`""` = links only). Cover it in `tests/test_api.py` / `tests/test_pipeline.py`
with the LLM mocked.

**Render / caption change.** Caption logic (`captions.word_times`, `french_words`, `build_cues`, `to_srt`,
`to_ass`) is tested in `tests/test_captions.py`; timeline and snapping (`render.build_timeline`,
`snap_start`, `snap_end`) in `tests/test_pure.py`; scene detection in `tests/test_scenes.py` (real FFmpeg,
skipped without it). Captions keep ≤ 2 lines of ≤ 42 characters that also fit the frame, and French
typography (NBSP before `: ; ! ?`, « », ’). Then do the render smoke (§6, gate 4) on the Mac and look at a
frame: the spoken word is highlighted (no on-video AI label since PR #12).

**UI change.** Strings in `i18n.ts` (English and Vietnamese), shadcn primitives from `components/ui`, TanStack
Query for data. Follows OS light/dark; check both, and look at the screen in Vietnamese too (longer labels).

**Workflow change.** Edit the YAML, then prove it: `release.yml` builds installers (no release) on any PR
that touches it; `deploy.yml` only runs by hand or with `AUTO_DEPLOY`, so review it line by line and say
it was not run. Updater manifest logic lives in `tools/updater_manifest.py` with
`tests/test_updater_manifest.py`.

## 6. Gates (all green before a commit)

```bash
# 1. Engine lint + tests (CI runs these on Ubuntu and Windows)
uv run ruff check motio tests          # add tools/ when you touch it; CI doesn't lint it
uv run pytest                          # 387 passed with FFmpeg on PATH (01/10); some FFmpeg tests skip without it
# 2. UI typecheck + build
cd app && pnpm build && cd ..
# 3. Rust (Linux needs libwebkit2gtk-4.1-dev libappindicator3-dev librsvg2-dev patchelf first)
cd app/src-tauri && cargo clippy --locked --all-targets -- -D warnings && cd ../..
# 4. Render smoke, for render/tts/pipeline changes (Mac, needs an existing project #1)
uv run python -m motio rerender 1
ffmpeg -y -loglevel error -ss 5 -i data/projects/1/final.mp4 -frames:v 1 /tmp/motio-frame.png   # then look at it
```

- Tests put data in a temp `MOTIO_DATA` (`tests/conftest.py`); never point them at the real `data/`.
- `ruff format` and `cargo fmt` are not enforced (the code uses a 120-col style); don't reformat files.
- Engine smoke: `uv run python -m motio engine --port 0 --token t` prints the ready line, then
  `curl -sS -H "Authorization: Bearer t" http://127.0.0.1:<port>/api/health`.
- UI in a plain browser (no Tauri, e.g. cloud sessions with Playwright): run the engine as above, then
  `cd app && VITE_ENGINE_URL=http://127.0.0.1:<port> VITE_ENGINE_TOKEN=t pnpm dev` and open
  `http://localhost:1420` (already allowed by the engine's CORS). The updater card needs Tauri.
- Full app: `cd app && pnpm tauri dev` (debug builds spawn the engine with uv from the repo root; `MOTIO_UV` /
  `MOTIO_ROOT` override; release builds run the frozen engine from resources; `MOTIO_ENGINE` overrides both). Installing Rust or other system tools: ask the owner first.
- Say plainly what was not run (e.g. "render smoke not run: no project on this machine").

## 7. Ship fallback: commit → PR → CI → merge

Use this when not using `/ak:git`, `/ak:review-pr`, `/ak:ship` (§1).

1. **Commit.** Small, conventional, English: `feat(api): …`, `feat(app): …`, `feat(engine): …`,
   `fix(render): …`, `test: …`, `docs: …`, `ci: …`, `chore: …`. Docs touched by the change (README tables,
   APP_PLAN, DEPLOY, CLAUDE.md layout) go in the same PR.
2. **Push and open the PR** without asking (§1).
3. **PR** against `master`, no template in the repo. Body: Before / After in plain words, a short How, and a
   Verification list (gates with test counts, what was checked on macOS / Windows / in the app).
   ```bash
   git push -u origin feat/<slug>
   gh pr create --base master --title "<commit title>" --body "<body>"
   ```
   In a cloud session without `gh`, use the GitHub MCP tools (`create_pull_request`, draft).
4. **CI** (§8): wait in the background, then keep working:
   ```bash
   RUN=""; for i in $(seq 1 12); do RUN=$(gh run list --branch feat/<slug> --event pull_request --limit 1 --json databaseId -q '.[0].databaseId'); [ -n "$RUN" ] && break; sleep 10; done
   [ -n "$RUN" ] || { echo "no run"; exit 1; }
   gh run watch "$RUN" --exit-status || gh run view "$RUN" --log-failed | tail -80
   ```
   Red CI is work now: reproduce locally, fix, re-run the gates, push. Never skip or disable a test.
5. **Merge** as a merge commit, on the owner's go unless §1 lets you: `gh pr merge <N> --merge --delete-branch`.
6. **After merge:** `git switch master && git pull -q && git branch -d feat/<slug>`. Record any new
   landmine in §11 (propose a skill update) or project memory.

## 8. GitHub Actions workflows

| Workflow | Trigger | Does | Needs |
|---|---|---|---|
| **CI** (`ci.yml`) | every PR, push to `master` | Engine (ubuntu + windows): `uv sync --locked`, ruff, pytest. Desktop app (ubuntu): `pnpm build`, clippy `-D warnings` | nothing |
| **Release** (`release.yml`) | tag `v*`; PRs touching it or `tools/{build_engine,engine_entry,fetch_ffmpeg}.py` (build only); manual | freezes the engine (`uv run --group build python tools/build_engine.py`), `.dmg` + `.app.tar.gz` (macOS arm64), `.msi` + `.exe` (Windows), signed update bundles, draft Release, then `latest.json` from `tools/updater_manifest.py` | secrets `TAURI_SIGNING_PRIVATE_KEY` (+ `_PASSWORD`); tag = app version |
| **Tag release** (`tag-release.yml`) | push to master that changes `version` in `app/src-tauri/tauri.conf.json`; manual (tags the current version if it has no tag) | creates tag `vX.Y.Z` on that commit unless it exists, then `gh workflow run release.yml --ref vX.Y.Z` | none (`GITHUB_TOKEN`: `contents: write`, `actions: write`) |
| **Prune releases** (`prune-releases.yml`) | a release is published; manual (`dry_run` on by default, `keep` = 3) | keeps the 3 newest published GitHub Releases, deletes older ones and drafts older than the newest published (`tools/prune_releases.py`, tests in `tests/test_prune_releases.py`); never the "latest" one; git tags stay | none (`GITHUB_TOKEN`: `contents: write`) |
| **Deploy (Hetzner)** (`deploy.yml`) | manual; push to `master` touching engine / `deploy/` only if var `AUTO_DEPLOY=true` | builds `ghcr.io/flowitup/motio-engine:sha-<commit>`, copies `deploy/` files to `/opt/motio`, `docker compose pull && up -d --wait` | secrets `HETZNER_HOST/USER/SSH_KEY/KNOWN_HOSTS`; var `MOTIO_PLATFORM` for ARM |

Watch any run with `gh run list --workflow <file> --limit 3` and `gh run watch <id> --exit-status`.

## 9. Release + in-app updates

1. Bump the same number in `app/src-tauri/tauri.conf.json`, `app/package.json`, `app/src-tauri/Cargo.toml` (and the
   `motio` entry of `Cargo.lock`) **and** `motio/__init__.py` (the engine reports it: Settings → Engine status shows it,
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
   (PyInstaller onedir + static ffmpeg, ~460 MB, since PR #3 / 0.3.1). Settings → "Remote engine" (URL + token)
   points the app at an engine on another machine, such as the Hetzner server.
5. Updater: the app checks the latest published release on launch and from Settings → "Update app".
   From 0.3.1 (PR #8, repo public) it reads `releases/latest/download/latest.json` with no token, and
   `latest.json` points at the tag's public download links. Publish a release only while the repo is public.
   (0.3.0 used a per-machine read-only token and API asset URLs; it still updates without one once public.)
6. Release notes: the title is `Motio vX.Y.Z` and the notes live in `docs/releases/vX.Y.Z.md` (Changes, Verification,
   Downloads, Full Changelog). After a release exists, the manual **Release notes** workflow (`release-notes.yml`, run it
   from Actions) applies every file there to its GitHub Release; it changes text only, never tags or assets.
7. Old releases: only the 3 newest published Releases stay (owner, 2026-11-21). **Prune releases** (`prune-releases.yml`) runs when
   a release is published and deletes the older Release objects (notes, installers, `latest.json`) and any draft older than
   the newest published one; a newer draft is left alone. Git tags are kept, and `docs/releases/*.md` too (the **Release
   notes** workflow skips a tag with no Release). Deleting is permanent: try it first with Actions → Prune releases → Run
   workflow (dry run is the default).
8. Signing key (one time, owner): `cd app && pnpm tauri signer generate -w ~/.tauri/motio-updater.key`,
   `gh secret set TAURI_SIGNING_PRIVATE_KEY < ~/.tauri/motio-updater.key`, set the password secret; the
   public key sits in `plugins.updater.pubkey`. Losing the private key means installed apps can't update.

## 10. Server (Hetzner + Postiz)

Runbook: `docs/DEPLOY.md`. A Hetzner server runs Caddy, the engine image and NewsNow (2 vCPU / 4 GB is enough when it
only finds and downloads). Self-hosted Postiz (+ Postgres, Redis, Temporal, Elasticsearch) is the compose profile
`postiz` (`COMPOSE_PROFILES=postiz` in `.env`, 4 vCPU / 8 GB+); compose interpolates every service even when its
profile is off, so Postiz secrets are not `:?`-required in `compose.yaml`: `deploy.yml` checks them when the profile is on.

- Creating the server, DNS, `/opt/motio/.env`, GitHub secrets, running **Deploy (Hetzner)**, and anything
  over SSH on the server are production actions: wait for the owner's explicit go each time.
- LLM is the Claude API everywhere (billed per token); Whisper runs on CPU.
- Health: `curl -H "Authorization: Bearer <MOTIO_TOKEN>" https://motio.<domain>/api/health`.
- TikTok / YouTube developer apps stay private until audited: send Postiz drafts until then.

## 11. Landmines

- `mlx-whisper` only installs on macOS arm64; Linux/Windows use `faster-whisper` (CPU int8, CUDA if present).
- CI has no API key: tests must mock the LLM (`llm.ask_json` or the Anthropic client), TTS, ASR, yt-dlp and Postiz.
- macOS `say` fallback exists for dev only; without an ElevenLabs or Gemini key on Windows/Linux, `tts.py` raises
  `TTSUnavailable` with a message the UI shows (in the UI language). Keep it that way, never a silent fallback.
- YouTube often blocks downloads from datacenter IPs ("Sign in to confirm you're not a bot"); Bilibili
  usually works. Expect fewer sources on the server.
- `uv` is not on PATH when the app is launched from Finder / Explorer; `engine.rs` searches common
  locations. Keep that list in sync if you change how uv is found.
- The engine does one video at a time (single worker queue). "Remove logo"
  jobs have their own one-at-a-time queue (`tools` in `api.py`) so a long LaMa run doesn't hold up production.
- Stale `running` projects are marked `failed` on engine start; don't rely on resuming them.
- Whisper runs in the engine's process: `asr.bounded` gives up after `asr.time_limit` (`asr.Stuck`) but cannot stop the
  thread, so the message tells the owner to restart Motio. Don't call `mlx_whisper` / faster-whisper outside `asr.transcribe`.
- A Postiz send that only partly worked is kept in `meta.send_left`; `pipeline.send_to_postiz` must stay the only place
  that auto-sends, or the 9:16 post can go out twice.
- Release asset names feed `tools/updater_manifest.py`: renaming bundles or changing `bundles:` in
  `release.yml` breaks updates unless the manifest targets and its test change too.
- yt-dlp rewrites the file given as `cookiefile` when `YoutubeDL` closes, and the engine runs several threads at once (pipeline
  worker, tools, fetch, scheduler). `search._own_cookie_copy` therefore hands each thread its own temporary copy of
  `YTDLP_COOKIES_FILE`; never pass the configured path to yt-dlp directly. `/media` refuses that file (the token holder must
  not be able to download login cookies), and `settings.update` validates it with yt-dlp's own jar loader.
- Windows home server (`docs/WINDOWS_SERVER.md`, `tools/windows/motio-server.ps1`): written in a Linux sandbox, so only the
  PowerShell parse (`pwsh` `Parser::ParseFile`) and the generated launcher were checked; nothing ran on Windows. `--headless`
  only sets `headless: true` in `/api/health`. The app's updater does not update the Windows engine (reinstall the MSI, rerun
  the script). The frozen Windows engine does not bundle CUDA (`tools/build_engine.py` collects only `faster_whisper` and
  `ctranslate2`), so GPU transcription needs CUDA 12 + cuDNN 9 installed on the PC. Old projects copied from a Mac keep
  absolute Mac paths in `meta.sources[i].path`: `pipeline._load_sources` re-finds plain sources by video id, delogo / dub
  views do not.
- `.claude/settings.json` denies `Read(./.env.*)` and `cat .env*`, which also blocks `.env.example`: Claude
  sessions can't add key names there. Put new keys in the PR body for the owner.
- Homebrew FFmpeg has no libass, so captions are not burned with `subtitles=`: Pillow draws each karaoke
  frame and they go on as one timed PNG stream. `captions.ass` is an export only.
- yt-dlp can't search Douyin or X: those come in as pasted links (`{links, links_only}` on produce,
  `POST /api/projects/{id}/links`). Douyin links go through f2 first (`douyin.py`); X and the yt-dlp fallback use
  browser cookies from `YTDLP_COOKIES_FROM_BROWSER`.
- French runs long: shorten the script rather than speed up TTS (and stay within 62–90 s, §4).
- Installers run the engine frozen by PyInstaller, not uv. A new dependency that loads data files or plugins
  at runtime may need `--collect-all` in `tools/build_engine.py`; `motio.web` (legacy dashboard) is excluded
  from the freeze. Touch the packaging tools and the PR builds the installers, which proves it.
- mlx in the frozen engine needs `mlx.metallib` **next to the `libmlx.dylib` that `core.so` loads** (`_internal/`, not
  `mlx/lib/`), or `import mlx.core` fails with "Failed to load the default metallib" and every transcription in the
  installed app breaks (v0.7.10; `collect_all mlx` alone put it in `mlx/lib/`). `tools/build_engine.py` `fix_mlx` places it
  and `check_mlx` fails the build otherwise; the Release workflow re-checks the built `.app` (Tauri copies PyInstaller's
  symlinks as real files). CI never runs the frozen engine's transcription, so a bump of mlx / PyInstaller is still
  worth one real transcribe in the installed app.
- The LaMa model is not in the installers: `inpaint.ensure_model` downloads it on the first logo run from OpenCV Zoo
  (pinned by sha256, then 6 shape bytes are patched at fixed offsets). If OpenCV ever replaces that file, downloads
  fail with a "sai sha256" error: update `MODEL_URL`, both hashes and `_FREE_DIMS` together. Tests never download it
  (they use a fake session). The model's input width must be a multiple of 16 and height of 8.

## 12. Cleanup (last step)

Stop the engine, `pnpm dev` / `tauri dev`, and any background CI watchers you started. Leave `data/`
alone except for test projects you created and said you would delete. `git status` must be clean or
explained.
