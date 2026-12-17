# Studio (videos drawn in code)

Owner's ask, 2026-12-17 (thread "Learn from explainer-video reference"): copy all of the features and skills of
[doorlessai/explainer-video](https://github.com/doorlessai/explainer-video) (MIT, commit `ceeea8fd35496b102381beea4924c22fc4d66b53`)
into Motio, built with Node, run locally.

## What it does

A Studio video (`mode = "studio"`, New video → *Studio*, `POST /api/studio`, CLI `studio "<topic>" [style] [70|80|90]`)
has no source footage and no pictures from an image model. Each of the 132 styles is a web page (Canvas / WebGL /
Three.js) that is a pure function of time `t`, drawn by headless Chrome frame by frame:

1. Claude writes the French narration, one idea per line (`pipeline._step_studio_script`). With no style picked, a
   light Claude call chooses one (`studio.choose`).
2. The voice (ElevenLabs or Gemini, as for every video) gives each line's timing.
3. Claude rewrites the chosen style's demo page to that narration, in French (`studio.adapt`); windows come from the
   voice timings plus 0.25 s.
4. `studio.validate` refuses an unsafe page (no network, no `eval`, no `Math.random`, only the vendored imports). The
   Node layout check (`readcheck.mjs`: text at least 14 px inside the frame, overlap at most 32 %, no JS errors) plus a
   blank / frozen frame check in Python run up to 3 repair rounds.
5. `render.mjs` plays the page into FFmpeg: 9:16, and 16:9 when the channel sends a wide copy.
6. `studio_audio.master` mixes the voice, the style's music bed (ducked -9 dB) and the sound effects the page lists
   (`window.EV`) at -14 LUFS / -1.5 dBTP. Quality check and Postiz delivery are the same as any video.

Lengths are the 70 / 80 / 90 s presets (62-90 s rule). The post keeps "Voix off générée par IA."; there are no pictures
of real people. Five styles are very large pages Claude cannot rewrite in one answer (`vox-halftone`,
`finance-diorama-3d`, `polity-year-morph`, `eastory-frontline-map`, `geopolitics-chokepoint`): they ship but cannot be picked.

## What needs what

- Node.js and Google Chrome / Chromium / Edge on the machine that runs the engine (`studio.ready()`); the engine does
  not bundle either. Works on the Mac; the Hetzner server and the Windows PC need both installed first.
- Speed (software rendering, no GPU): about 2 s of work per video second for a 2D style, about 10 s for a 3D one.
- `scipy` (sound synthesis) is a dependency.

## Where it lives

- `motio/studio.py` (catalog, choose, adapt, repair, validate, check, make), `motio/studio_audio.py` (14 sound effects,
  6 music beds, ducking, loudness), `pipeline._step_studio_script` / `_voice_render_post`.
- `motio/assets/studio/`: `core/` (runtime and the Node scripts, trimmed and changed: `render.mjs`, `readcheck.mjs`,
  `server.mjs` with a Content-Security-Policy), `styles/` (132 styles with `STYLE.md`, `style.json`, demo page),
  `knowledge/` (the playbooks as Claude's prompt notes), `vendor/` (three.js 0.170.0, playwright-core 1.65.2),
  `previews/` (posters, `tools/studio_previews.py`).
- App: `StudioConsole` (`new-video.tsx`), `StudioStyles` picker, project card; strings `t.studioVideo`.

## Credits and licences

explainer-video: MIT, Copyright (c) 2026 Crazy Mei (`motio/assets/studio/LICENSE-explainer-video`). three.js: MIT
(`LICENSE-three`). playwright-core: Apache-2.0 (`LICENSE-playwright-core`). The upstream skill's promotional text and
tracking links were not copied. Not copied: the paid-voice adapter and edge-tts helper (Motio has ElevenLabs and
Gemini), the MCP server, the gallery / trailer / marketing tooling. Not done yet: the "GitHub repo to launch video" payload.
