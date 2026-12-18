# CLAUDE.md

Guidance for Claude Code when working in this repository.

## What this is

**Motio** — a personal desktop app (macOS + Windows) that turns trending Chinese news (NewsNow hot lists)
into French 9:16 videos: find source clips (yt-dlp) → transcribe (Whisper) → French voice-over script
(Claude) → voice (ElevenLabs) → render (Pillow overlays + FFmpeg) → deliver (later: Google Drive, Slack,
auto-publish). Single owner, not a SaaS. The current implementation plan is `docs/APP_PLAN.md` — treat it
as authoritative for scope and milestones.

## Layout

- `motio/` — Python 3.12 engine (uv, `package = false`).
  - `config.py` env + paths · `db.py` SQLite (trend, project) · `newsnow.py` fetch/translate/score trends
  - `search.py` yt-dlp search/download (cookies: `YTDLP_COOKIES_FILE` per-thread copy, else browser) · `asr.py` mlx-whisper (macOS arm64) / faster-whisper (elsewhere)
  - `douyin.py` public Douyin videos without a login through the `f2` package (it does Douyin's request signing; Motio only
    calls it): `search.download` tries it first for Douyin links and falls back to yt-dlp when f2 cannot
  - `llm.py` Claude API (Anthropic SDK; main + fast model, each call's cost goes to `usage`) · `tts.py` ElevenLabs or Gemini TTS (`TTS_PROVIDER`, `docs/GEMINI_TTS.md`; macOS `say` fallback for dev only)
  - `looks.py` + `video_templates.py` + `assets/fonts/` video templates (owner, 2026-11-23): a look (caption / title band / frame /
    camera, `meta.look`, `DEFAULT` = what Motio drew before, byte-identical) read by `render.py`; templates are named looks
    (13 built-in `b:<slug>`, the owner's in the `template` table `u:<id>`, JSON import / export, real-renderer previews),
    picked on a new video, as a channel default (`template`), or on the project page (re-render keeps the voice); fonts are
    OFL only (bundled, `tools/build_engine.py --add-data`); ideas from other projects only, never their code or assets;
    sources and licences in `docs/TEMPLATES.md`
  - `render.py` 9:16 composition (+ 16:9 copy, same cut) · `pipeline.py` project steps (`produce`, `resume`, `rerender`); the
    source video's own sound under the French voice is the owner's level `meta.src_volume` (0–1, project page card "Original
    sound", `PUT /api/projects/{id}/source-volume` renders again with the saved voice), else 0 for a trending clip
    (`meta.mute_source`), else `render.SRC_VOLUME`; a dub and an AI video have none (`pipeline.source_sound`)
  - `captions.py` French karaoke cues + SRT/ASS · `scenes.py` scene cuts (FFmpeg scene filter)
  - `topic.py` topic mode: explainer from any topic or video links (prompts, `create`)
  - `creator.py` AI video mode (`mode = "ai"`): Claude writes scenes (spoken line + English picture prompt + camera move),
    one picture per scene, one moving piece per scene (Ken Burns, `render.Piece.motion`); the length is a preset or any length
    from 30 s to 30 min; no source footage; pictures
    from a provider that isn't cleared for monetized channels force the video gate (`creator.needs_review`)
  - `shots.py` picture review for AI videos ("Review the pictures first", `meta.ai.review_shots`): after the pictures are made the
    video waits in `meta.review == "shots"`; each shot is approved by the key of its current picture (a new prompt, seed, style or
    provider un-approves it), redone at once (only that picture is made), a picture the provider cannot make is noted instead of
    stopping the step, and "continue" runs the voice and render (`/api/projects/{id}/shots/*`, `ShotsCard` in the app)
  - `images.py` AI pictures behind one adapter: fal (model picked in Settings, `FAL_IMAGE_MODEL`: `seedream` (Seedream 5 Pro) default; any other is the provider name
    `fal:<model>` with its own cache) / Modal `qwen21-uc` / placeholder; a
    picture is cached by (provider, size, seed, prompt, reference portraits) in `out/scenes/`, so only a new or edited scene
    is made again; a picture made from reference portraits (same faces) goes to fal `qwen-image-edit-2511` (Apache 2.0)
  - `aiclips.py` AI clips for AI videos: a scene's picture becomes a 5 s clip (fal `minimax/h3-max/image-to-video`, or
    HeyGen Video 1 when `CLIP_PROVIDER=heygen`; first frame = the picture, sound dropped) instead of a camera move;
    `creator.animate` picks scenes (`pick`), makes them after the voice, cached in `out/clips/`; a clip that fails or goes
    over `MONTHLY_BUDGET_USD` leaves the scene as it was; HeyGen clips force the video gate (`REVIEW_PROVIDERS`); CLI
    `clipcheck` makes one paid trial clip to compare providers
  - `series.py` AI video series: a channel's `cast` (`Name: look` lines, fictional characters; the look is kept in
    `plan["cast"]` and put in front of every picture prompt that names the character, `creator.prompt`) and `series` (premise;
    each AI episode is written knowing the recaps of the channel's earlier ones, `meta.ai.episode` / `recap`); a video adds its
    own characters (`meta.ai.cast`, `series.for_project`); same faces (`meta.ai.same_face`, on by default, `plan["same_face"]`):
    one reference portrait per character in `out/cast/` and every scene that names them is made from it (`creator.faces`,
    redo a portrait or edit a look on the picture review)
  - `studio.py` + `studio_audio.py` + `assets/studio/` Studio mode (`mode = "studio"`, owner 2026-12-17: copy of doorlessai/explainer-video,
    MIT, credits and licences in `docs/STUDIO.md`): 132 code-drawn styles (Canvas / WebGL pages that are a pure function of
    time) played frame by frame by the copied Node scripts (`render.mjs`, `readcheck.mjs`) in headless Chrome; Claude writes the
    French narration, the voice times it, Claude rewrites the style's page to the narration (`adapt`, `validate` refuses unsafe
    pages, layout check + up to 3 repairs), `studio_audio.master` mixes voice, bed and sound effects at -14 LUFS. 70 / 80 / 90 s
    only. Needs Node.js and a browser (`studio.ready`); neither is bundled. The upstream promotional text was not copied.
    Guided styles (279: lumreels, lemo names, stickman names, `assets/studio/guided/`): no demo page, Claude writes the page
    from a description (`studio.adapt`, `GUIDED_PROMPT`); lemo's CC BY-NC text is never copied; motion-skills playbooks in `knowledge/`.
  - `qa.py` quality check after every render (ffprobe + FFmpeg blackdetect / silencedetect / ebur128, saved as `meta.qa`) and
    warnings for a source, title or script used in the last 30 days; a `fail` holds the video at the gate when the channel
    has Postiz (`pipeline._why_held`), a warning is only shown
  - `trending.py` Bilibili's own ranking (16 categories or all), popular and weekly lists as followed sources in `watch.py`
    (`bilibili:ranking:<rid>`, `bilibili:popular`, `bilibili:weekly`), original uploads only; plus the Trending screen's
    categories (`CATEGORIES`: a ranking and / or Chinese tags, `bilibili:category:<key>`) and free tags (`bilibili:tag:<word>`,
    Bilibili search with the public wbi signature, most played of the last 7 days, paid / film flags read from `wbi/view`);
    Bilibili's "no reprint" tick (~99 % of a ranking) is ignored (owner, 2026-10-16);
    Bilibili redrew its categories in 2025 and froze the old ranking ids, so a ranking is asked with today's id
    (`CURRENT_RID`; the target keeps the old one) and a ranking whose newest video is over `STALE_DAYS` old is reported
    as no longer updated (Life and Chinese animation have none, checked 2026-11-13)
  - `kuaishou_feed.py` Kuaishou's public "Featured" list (`kuaishou:featured`, Trending screen, no login or cookie; a fresh draw
    of ~50 videos each check, not a ranking): `watch.py` follows it like a Bilibili list (site `kuaishou`); each row's signed mp4
    address is kept in `data/cache/kuaishou_media.json` so `kuaishou.download` can fetch it without videodl (videodl only for
    a pasted link); Kuaishou's detail query wants a browser `did` cookie, so it is not read; its search is read for the Scan
    screen with the owner's own cookies (`accounts.search_kuaishou`)
  - `douyin_feed.py` Douyin's home recommendation feed (`douyin:feed`, Trending screen), its Featured tab (`douyin:featured`, 精选, anonymous POST signed by f2), its hot board (`douyin:hot`, owner 2026-11-21: topics from 热点榜 through f2, then the recent videos of the hottest topics read in one headless Chrome on so.douyin.com, `category` = the topic; `docs/DOUYIN_F2.md`) and keyword search (`search`, Scan
    screen): f2 signs the feed (the anonymous `tab/feed`) and Douyin's own search
    (`aweme/v1/web/general/search/single/`, whose endpoint and `PostSearch` model f2 ships without a crawler method, so
    Motio calls f2's `bogus_manager.model_2_endpoint` + `_fetch_get_json` — still no signing code copied). The feed is
    anonymous; Douyin's own search answers an anonymous session with `status_code 2483` "please log in first" (checked
    2026-10-19), so with the owner's own douyin.com cookies set up (`search.site_cookies`) that search is used, and without
    them — or when it refuses — the public search site `so.douyin.com` is read in a headless Chrome instead (`chrome.py`):
    it shows the same results to a visitor with no account (checked live 2026-10-19 from France, 20 and 50 rows for two
    keywords). Feed photos, ads and clips under 15 s are skipped; a row is downloaded like any pasted Douyin link.
  - `chrome.py` a headless Google Chrome for the sites that only answer a real browser (`douyin_feed.search_web`):
    finds Chrome / Chromium / Edge on macOS, Windows and Linux (`MOTIO_CHROME` overrides), starts one with a throwaway
    profile under the data cache, sends the installed browser's own reduced user agent (`Chrome/<major>.0.0.0`; the full
    build number makes Douyin hold the request), waits for the page, and runs one async script in the page over the
    DevTools protocol (`websockets`, which f2 already needs). The page's own search request is made from its context, so
    nothing is signed and no login or captcha is solved; a browser check is reported. One Chrome per call, closed at the
    end; tests fake `evaluate`, no test starts a browser. The engine does not bundle a browser.
  - `weibo_feed.py` Weibo's hot timeline (`weibo:hot`, Trending screen) and keyword search (`search`, Scan screen): the visitor
    cookie comes from Weibo's own guest endpoint (`genvisitor2`, nothing signed), ~10 posts per answer of which about half are
    videos, a fresh draw, no categories; the search (`/ajax/statuses/search`) answers that same guest session with no login
    (checked live 2026-10-19), a time-ordered stream of mostly text/photos, so up to 10 answers are read for the wanted videos;
    each row's mp4 address (http on `*.weibocdn.com`, only that host and only public addresses are fetched) is kept in
    `data/cache/weibo_media.json` so `search.download` gets the file without yt-dlp (`weibo_feed.download`)
  - `feeds.py` AcFun's daily ranking (`acfun:rank`, `acfun:channel:<id>` for 8 sections) and Pear Video's home page
    (`pearvideo:home`) as Trending sources, plus both as pasted links (yt-dlp has an extractor for each, no login; they
    were removed on 2026-10-17 and put back on the owner's word of 2026-10-18: "Thêm AcFun và PearVideo"); Pear Video's
    list has no length, so a row can be a few seconds long
  - `platforms.py` + `haokan.py` more Chinese sites for pasted links (owner, 2026-10-17: Xiaohongshu, Weibo, Xigua, Kuaishou, Haokan):
    `platforms.py` knows the hosts (Xiaohongshu, Weibo, Xigua, Kuaishou, Haokan, Zhihu), fixes link shapes
    yt-dlp does not understand (`normalize`: `weibo.com/2/detail/<id>`, Xigua ids), follows an `xhslink.com` short link
    once (`expand`) and words the hint when a site wants cookies or cannot be downloaded (Kuaishou: add the file);
    `haokan.py` downloads Haokan videos from the address in the phone page (yt-dlp has no extractor); Xigua links are tried on Douyin first (same id, f2, no cookies; the web page is a bot check); `kuaishou.py` runs the separate
    videodl program for Kuaishou (owner 2026-10-17: "dùng videodl"; PolyForm Noncommercial, so never bundled or imported, only
    called as a command, only its Kuaishou client, never its generic parsers that use watermark-removal sites); no feed
    for these sites except as below; details and what was tested in
    `docs/CN_PLATFORMS.md`
  - `accounts.py` + `scan.py` the videos of one account on Kuaishou, Douyin and Weibo (owner, 2026-10-18: follow a channel, and a
    scanner): `accounts.fetch` reads a Weibo profile (guest session, no signing), a Douyin account (f2 signs it) and a
    Kuaishou account (its page answers only a signed-in browser, so it uses the owner's own cookies from the cookie file /
    browser, `search.site_cookies`; a slider captcha is reported, never solved); `watch.py` follows such an account (kind
    `account`, target `<site>:user:<id>`, `accounts.identify` reads the link); `scan.py` is the Scan screen's engine (one
    platform + mode account / hashtag / keyword, 1–10 lines, an optional keyword filter (titles that hold every word; the job
    keeps `read`, the count before it), a background job read by polling, nothing saved or made;
    YouTube / Bilibili go through yt-dlp and `trending.py`; keyword and hashtag also exist on Kuaishou (its search page with the
    owner's own cookies; a guest is answered with the slider captcha), Weibo (its own search, the guest session, no login) and
    Douyin (its own search, f2-signed with a douyin.com login, or read on its public `so.douyin.com` search page in a
    headless Chrome with no account at all))
  - `bilibili_dl.py` a Bilibili video through the site's own JSON API (guest, `wbi/view` + `wbi/playurl`, one mp4 up to 720p with its
    sound; `BV…`, old `av<n>`, `?p=`, `b23.tv`): yt-dlp's Bilibili extractor no longer reads the video page (2026-10-23, also on the newest
    release), so `search.download` tries yt-dlp first (a cookie session may still work) and falls back to this; a series, a film or a
    live link keeps yt-dlp's own answer
  - `localfile.py` a video file added by hand (`POST /api/uploads`) stored as `cache/sources/File_<id>.mp4` and used as the
    link `file:<id>/<name>` wherever links go (`search.clean_links` / `search.download` understand it)
  - `dub.py` French dub mode: one video → excerpt (62–90 s), or the whole video with the "Whole video" option
    (`meta.dub.whole`: no excerpt, no intro/outro, any length; translated 40 lines at a time, voiced in batches, separated
    in windows) → line-by-line translation that fits each original line's
    time (tu/vous, channel glossary, speakers + gender) → one voice per speaker (channel voice + `dub_voices`, or the
    user's pick) placed line by line → original music/sounds kept
    (`separate.py`) → old burned subtitles blurred (auto band or the user's box) → karaoke captions
  - `clipper.py` Clip mode (`mode = "clip"`, owner 2026-11-21, modelled on a "clip studio" video on X): a long video (VOD,
    trailer, reaction) → the best moments as vertical 9:16 clips that KEEP THE ORIGINAL SOUND (no voice-over, no ElevenLabs).
    Two ways, one engine: "Claude picks for me" (`start(..., then=export)` / CLI `clip <link> [count]`: download,
    Whisper, Claude's moments, one project each, through the channel gates / Postiz) and "I'll pick" (Clip Studio screen,
    `/clip-studio`: the same analysis gives suggestions; the user drags the in / out marks on a timeline, drags the 9:16 crop
    frame with positions over time (`meta.clip.crop = {fit, x: [[sec, centre 0..1]]}`, `fit` = whole picture on a blurred
    background) and edits the hook, then `POST /api/clipper/export`). A clip project is one `[start, end]` of the source;
    captions come from the source speech (translated to French when it isn't French, `toolbox.translate`; `off` / `source`
    also possible), the hook is the title band on top, the sound is only levelled (loudnorm). Each clip lasts 15–90 s (owner, 2026-11-21: "từ 15s đi";
    `clipper.MIN_LEN`; every other mode keeps 62–90 s). The post text has no "Voix off générée par IA." (no AI voice: `write_post(voice=False)`).
    Face tracking (`facetrack.py`, OpenCV, added on the owner's OK of 2026-11-21: `opencv-python-headless` 4.x, pinned <5 because
    OpenCV 5 dropped the Haar cascade): every clip's crop positions start from the face (FFmpeg frames at 2 fps, the biggest
    face, gaps filled, median filter, simplified to a few positions); no face / a portrait source / no OpenCV → the frame
    stays centred. The detector is YuNet (`cv2.FaceDetectorYN`, `face_detection_yunet_2023mar.onnx`, opencv_zoo, MIT, 230 KB,
    downloaded once from Hugging Face to `data/models/` with a sha256 check; GitHub's raw host is blocked in the cloud sandbox,
    Hugging Face is not); on a test it found faces of 5 % of the frame width that the Haar cascade missed. While the model
    cannot be downloaded (retried after 10 min) the Haar cascade shipped in the wheel is used. It only finds where a face
    is, never who; the positions stay editable (`POST /api/clipper/{job}/track`, `POST /api/projects/{id}/clip/track`,
    "Follow the face" button).
    `qa.py` runs on a clip too; a finished clip is auto-sent only through a channel with Postiz and its video gate off.
  - `separate.py` voice / music separation for the dub (UVR MDX-Net Inst_HQ_3 ONNX on onnxruntime, model downloaded once to
    `data/models/`, sha256 checked, CPU)
  - `watch.py` followed YouTube channels/playlists, Bilibili spaces, saved searches → `clip` rows ("New videos"); an account's page (`/clips/:id`,
    `GET /api/watches/{id}/videos`, `account.tsx`) lists every video seen from it by upload day: YouTube upload times come
    from the channel's / playlist's RSS feed (a flat list has none), Bilibili's from the video page, a video with no time
    goes last under "Date unknown"
  - `postiz.py` hand finished videos to a self-hosted Postiz (Public API) for posting
  - `drive.py` Google Drive as the main storage (owner, 2026-10-18: "storage chính", 30 TB account): the Drive REST API through
    httpx with the owner's own OAuth client (device flow, scope `drive.file`, `DRIVE_*` settings, tokens only in `settings.json`);
    a finished project's files ≥ 1 MiB and idle `cache/sources/` videos are uploaded (resumable, size + md5 checked) and then
    deleted locally unless `DRIVE_KEEP_LOCAL`; `drive_file` in SQLite says where each went; `/media` streams from Drive when a file
    is not local, `restore_project` / `ensure` bring files back before a run; runbook `docs/GOOGLE_DRIVE.md`
  - `notify.py` Slack alerts: one message to the owner's Incoming Webhook (`SLACK_WEBHOOK_URL`, https://hooks.slack.com only) when a project waits for approval, is done (and whether Postiz took it) or fails; a failure to send is only logged
  - `channels.py` "Channels" profiles (GĐ1): badge, script style, voice, hashtags, script / video approval gates, Postiz
    auto-send after approval (draft / next posting time / now), a 16:9 copy for the Postiz channels ticked for it
    (`final_wide.mp4`, `meta.wide`); projects point to one with `meta.channel`
  - `automake.py` after each scheduled refresh and each scheduled check of the followed sources, make videos for new
    trends at or above a profile's `auto_score` (per-profile `auto_daily` cap); a profile that sets `auto_clips`
    (`explainer` | `dub`, off by default: news topics are off, so a score alone makes nothing) also gets the scored new
    videos of Trending / Followed (`plan`, `make`, `start_clip`); such projects carry `meta.auto`
  - `i18n.py` engine messages in the UI language (`tr`, `tr_n`, Vietnamese in `VI`, `UI_LANG`)
  - `edit.py` edit a project's script from the app (then re-render from the voice step), delete a project
  - `delogo.py` "Remove logo" tool: remove a static logo from a video the user picks (drawn or auto-found boxes); a
    project source is cleaned only where its final video uses it (`timeline.json`), an upload whole or one part
  - `toolbox.py` Tools page: one-off jobs (download / transcribe / translate subtitles / read text aloud / burn subtitles), each a
    `data/tools/jobs/<id>/` (state.json, in/, out/); a job's output feeds another (`file_job`, `subs_job`); burn draws the
    subtitles with the Pillow overlay (`render.write_caption_track(plain=True)`), never FFmpeg libass
  - `usage.py` Stats page: every successful ElevenLabs call is a `usage` row (characters, estimated USD, project /
    channel / tool job from a ContextVar), and so is every Claude call (`llm`), every new AI picture (`picture`, from
    `images.make`) and every AI clip (`clip`); price and monthly budget in Settings; over budget pauses `automake` only
  - `masks.py` what the user draws on each project source to hide burned-in text or a fixed watermark: blurred boxes
    (optionally covered with a logo) and a keep area (zoom); `meta.masks` keyed by source link, applied at render on
    the source picture only (`render.render_piece`: `blur`, `cover`, `keep`)
  - `effects.py` mirror / colour filter the user turns on per project source (one setting for a whole AI video);
    `meta.effects` keyed by source link (`"ai"` for an AI video), applied at render on the source picture
    (`render.render_piece`: `effects`)
  - `logos.py` the owner's logo library (Settings → Logos), RGBA PNGs in `data/logos/`, served under `/media/logos/`
  - `inpaint.py` LaMa AI fill for the logo tool (onnxruntime, model downloaded once to `data/models/`, frame by frame)
  - `web.py` + `templates/` legacy Jinja dashboard (to be replaced by the JSON API in M1)
  - `__main__.py` CLI
- `app/` — Tauri 2 + React + TypeScript desktop shell (created in M2).
- `deploy/` + `Dockerfile` — Hetzner server stack (engine + Postiz + Caddy), runbook `docs/DEPLOY.md`.
- `.claude/hooks/office_hook.py` — reports this project's Claude threads to the Flowitup Office (office.flowitup.com); the
  office lives in `github.com/flowitup/office`, which also holds the hook's source and `install-hook.py` to refresh it here.
- `tools/windows/motio-server.ps1` — runs the installed engine 24/7 on a Windows PC at home (Task Scheduler, Tailscale
  only), runbook `docs/WINDOWS_SERVER.md`; the app uses it as a Remote engine and keeps no video on the Mac.
- `tools/` — dev scripts. `docs/` — plans and notes.
- `.claude/skills/motio-dev/` — the dev playbook skill (workflow, gates, ship, release, server rules).
- `data/` — runtime data (SQLite, downloaded sources, rendered projects). Never commit.
- `.env` — secrets. Never read, print, or commit it.

## Commands

```bash
uv sync
uv run python -m motio refresh              # fetch + score hot topics
uv run python -m motio trends               # list scored topics
uv run python -m motio produce <trend_id>   # full pipeline for one topic
uv run python -m motio rerender <project>   # voice + render again from script.json
uv run python -m motio topic "<topic>" [link ...]   # explainer on any topic and/or video links ("" = links only)
uv run python -m motio ai "<topic>" [70|80|90] [ai clips]   # video made only of AI pictures (IMAGE_PROVIDER=placeholder to try it free)
uv run python -m motio dub <link> [start end | whole]  # French dub of one video (times in seconds; none = whole video if short, else Claude picks; whole = the whole video, any length)
uv run python -m motio watch "<channel link | search words>" [bilibili]   # follow a source and check it now
uv run python -m motio check                # check every followed source · `clips` lists the new videos
uv run python -m motio approve <project> [nosend]  # approve a script / video waiting at a channel's gate
uv run python -m motio automake             # make the trends that meet a channel's auto-make score now
uv run python -m motio retry <project> [step]  # continue from the failed step, or redo from search|download|transcribe|script|voice|render (render keeps the voice)
uv run python -m motio delete <project>     # delete a project and its folder (source cache kept)
uv run python -m motio serve                # legacy dashboard on :8765
# after M1:
uv run python -m motio engine --port 0 --token <t>
# after M2:
cd app && pnpm install && pnpm tauri dev
# release: bump the version (files listed in the dev skill, §9; tests/test_version.py checks them), then
# merging the bump PR to master tags vX.Y.Z (tag-release.yml) and CI builds .dmg/.msi into a draft GitHub Release;
# by hand it is still: git tag vX.Y.Z && git push origin vX.Y.Z
```

CI (`.github/workflows/ci.yml`) runs ruff + pytest (Ubuntu, Windows), `pnpm build` and `cargo clippy -D warnings`
on every PR; keep them green.

## Conventions

- The UI is English (default) or Vietnamese, picked in Settings → Language (owner, 2026-09-28). Every UI string lives
  in both catalogs of `app/src/i18n.ts` (`vi` is typed as `en`, so a missing string fails `pnpm build`). Engine
  messages the app shows (steps, logs, errors) are written in English inside `tr()` / `tr_n()` from `motio/i18n.py`
  with their Vietnamese in `i18n.VI` (`tests/test_i18n.py` fails when one is missing); the app sets the engine's
  `UI_LANG`. CLI help and the legacy dashboard stay English. Video content is French.
- Code, identifiers and commit messages in English; short comments may be Vietnamese.
- UI look (type floor 12 px, caption style, window sizes, motion): `docs/DESIGN.md`; check a UI change against `docs/UI_REVIEW.md`.
- The engine must stay cross-platform: guard OS-specific code with `platform.system()`, use `pathlib`,
  never hardcode `/opt/homebrew` or `C:\` paths outside a lookup helper.
- All LLM calls go through `motio/llm.py` and the Anthropic API (owner, 2026-10-08: $200/month API budget, `claude -p`
  is gone). Light work (scoring, picking) passes `light=True` for the fast model; every call is recorded in `usage`.
- Sources are never credited on the video or in the post (owner, 2026-10-18: the credit switches, the daily video cap
  and `NEWS_SOURCES` were removed); always write `sources.txt` in the project folder.
- Source rights are not declared (owner, 2026-10-18: "remove this for all actions that need to put it as mine, we
  don't mind if the video came from nowhere"): no rights field in the app or the API, and no rights gate — a dub or
  an explainer is auto-sent like any video through a channel profile that lists Postiz channels with its video gate
  off. Don't add a rights step back unless the owner asks.
- AI disclosure (AI Act art. 50): every post keeps "Voix off générée par IA." and the platforms' AI flags (TikTok
  `video_made_with_ai`). The owner removed the on-video "Voix de synthèse (IA)" label on 2026-09-26; don't re-add it
  unless they ask.
- AI video (`motio/creator.py`): every post keeps "Voix off générée par IA." and adds "Images générées par IA." (the
  platforms' AI flags stay on). No fal model is cleared for a monetized channel yet (`images.CLEARED_FAL_MODELS` is empty; owner 2026-10-10 dropped Qwen-Image from the list; add a model there once its terms are read), so a video made with fal pictures, and a video
  made with the Modal provider (Qwen Research Licence, no safety filter) or the placeholder always stops at the video
  gate (`images.REVIEW_PROVIDERS`), and the pictures are made right before the voice so a script gate stops before any
  picture is paid for. Never make a picture of a real, recognizable person. AI clips (`motio/aiclips.py`, channel profile
  `ai_clips` or a per-video count, off by default) change the post label to "Images et vidéos générées par IA."; they are
  paid per new clip (`AI_CLIP_USD_PER_SEC`, recorded in the `usage` table) and stop when the monthly budget is reached.
- Trending (owner, 2026-10-16): the Trending screen shows videos by category or tag from Chinese video platforms
  (Bilibili by category or tag; Kuaishou's featured list, Douyin's home feed and Weibo's hot videos are fresh draws, not rankings, with no category; Xiaohongshu, Xigua and Haokan have no public list, so they stay paste-a-link). NewsNow hot news is off by default
  (`NEWS_TOPICS`, `config.news_topics()`; the "News topics" page and the refresh only exist when it is on). A video made
  from a clip removes the source's own voice: an explainer mutes the source (`meta.mute_source`, `ClipProduceIn.mute_voice`,
  on by default), a dub separates the voice and keeps the music (`dub.py`). Nothing from here is sent on its own unless
  the channel profile lists Postiz channels and its video gate is off; source rights are no longer declared (owner,
  2026-10-18).
- Every video lasts 62–90 s (owner's minimum of 1 min 2 s; Facebook Reels API maximum): `pipeline.MIN_SECONDS` /
  `MAX_SECONDS`, enforced after the voice, not only in the prompt. The one exception is a dub made with the "Whole
  video" option (owner, 2026-10-18: "giữ trọn video gốc"): it lasts as long as the source. The other is an AI video
  whose length the owner picks (owner, 2026-10-18: "tôi có thể chọn thời gian"): `creator.is_free`, 30 s to 30 min, not
  one of the 70 / 80 / 90 s presets; `pipeline.length_rule` fits it to ±10 % up to `creator.LONG` (150 s), and writes a
  longer one part by part (`creator.write_long`) without fitting or trimming it. Any finished video longer than
  `MAX_SECONDS` is never sent to Postiz on its own (`pipeline.too_long_to_send`, `meta.seconds`, held at the video gate).
- Douyin: `motio/douyin.py` downloads public videos with the `f2` package (Johnserf-Seed/f2, Apache-2.0), added on the
  owner's go of 2026-10-02 (what it does, the test results and how to bump f2: `docs/DOUYIN_F2.md`). f2 is a pinned
  dependency and does Douyin's request signing (`a_bogus`, `msToken`, `ttwid`); never copy that signing code into this
  repo, so a newer f2 brings the new signatures when Douyin changes them. Douyin has to say why a post is gone (removed,
  private, photos) for the download to be final; every other failure (offline, signature out of date, a 403, an answer
  with no post and no reason) falls back to yt-dlp on the plain `douyin.com/video/<id>` link (the id comes from
  `douyin.find_id`, which follows a short link once; `search.download` hands it to f2 and builds the link from it), whose
  extractor needs fresh browser cookies (a guest session is enough), and last to a video file added by hand
  (`localfile.py`). When f2 could not connect at all (`douyin.Unreachable`), yt-dlp still gets its turn, but if it fails
  with its cookie hint the error says "Could not connect to Douyin" instead (yt-dlp asks for cookies even when offline;
  any other yt-dlp error is shown as it is); a link with no id that cannot be fetched without a connection stops there.
  The Scan screen's Douyin keyword search (`douyin_feed.search`) has two readers. Douyin's own search API is signed by f2
  (`_search_page`: f2 has the endpoint and the `PostSearch` model but no crawler method, so Motio calls its signing
  helpers — still nothing copied), and that answers an anonymous session with `status_code 2483` ("please log in
  first"), so it is used only with the owner's own douyin.com cookies. With no account, `search_web` reads Douyin's
  public search site `so.douyin.com` in a headless Chrome (`chrome.py`): the page's own unsigned search request is made
  from the page context, so the result cards are the same `aweme_info` rows; a plain HTTP client gets the anti-spam
  answer and a browser that keeps the "HeadlessChrome" agent gets the captcha page, hence the real reduced user agent
  and the page-context request. Both paths report a login or a browser check; no captcha or fake session is ever made.
  Both paths are checked live on the owner's Mac: the signed path with the owner's own douyin.com cookies (2026-10-19:
  20 rows for "美食", 10 for "旅行") and the browser path with no account. On macOS 27 another app cannot read Chrome's
  cookie store even with Full Disk Access, so the cookie file exported from inside Chrome is the cookie source there.
  f2 is imported lazily and once, in a background thread that `_f2()` waits for 15 s at most (importing it asks Douyin
  for an `msToken`, and f2 itself retries for ~135 s when packets are dropped; the load goes on and is used by the next
  download if it ends well; a failed import is not started again for two minutes), its logger
  is parked on a `NullHandler` so it makes no `./logs` folder, it gets empty stand-in modules for `browser_cookie3` and
  `execjs` (not installed: LGPL cookie-store reader and a JavaScript runner for livestreams), and tests switch it off
  (`conftest.py`). f2 does not check TLS certificates, so a stream link from its reply is fetched only when it is https to
  a public address, redirects included; keep that check when touching `_save`.
- Logo/watermark removal exists only as the manual "Remove logo" tool (`motio/delogo.py`): the user picks one video and
  starts processing without a rights confirmation form. Preserve previously recorded rights metadata. Never run it
  automatically in the news / topic pipelines or as a batch step, and never add features that evade duplicate /
  Content ID detection. The other manual path (owner, 2026-10-18) is `motio/masks.py`: boxes the user draws on a
  project's source (burned-in text, a watermark that stays in place) are blurred, optionally covered with one of the
  owner's logos (`motio/logos.py`), and a drawn keep area zooms the rest out of the frame, all at render; nothing finds
  or places a box by itself, and there is no channel-wide or batch box.
- Mirror / colour filter (`motio/effects.py`, owner, 2026-10-18) are editing effects: a person turns them on per source
  on the project page (one setting for a whole AI video) and they are applied at render; never apply them automatically,
  per channel or in batch, and they are not a way to slip someone else's video past duplicate / Content ID detection.
- A dub (`motio/dub.py`) keeps someone else's pictures and words: like any project it is auto-sent to Postiz only
  through a channel profile that lists Postiz channels with its video gate off. The subtitle blur covers only the
  subtitle band, never a logo (logo removal stays the manual tool), and nothing in a dub is built to dodge duplicate /
  Content ID detection.
- Browsers (owner, 2026-10-17): when a task needs a browser (Claude in Chrome, browser-use, a Playwright or DevTools
  window), use the owner's own Chrome with their profile (already signed in), not a fresh throwaway profile. Chrome will
  not let a program drive the profile in daily use, so attach to their running Chrome through the Claude in Chrome
  extension; never read or print its cookies, passwords or history.
- Before committing: `uv run ruff check motio` (add ruff as a dev dependency if missing),
  `uv run pytest`, and for render changes `uv run python -m motio rerender 1` + inspect a frame.

## Git

Remote `github.com/flowitup/motio` (private). One branch per milestone (`feat/<name>`), small commits,
open a PR with `gh pr create`. Ask the owner before pushing or opening PRs.
