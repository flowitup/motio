# Scene workflow (adapted from explainer-video, MIT)

Rewritten for Motio from the upstream `skills/explainer-video/SKILL.md`; upstream's promotional sections are left out.
Credit and licence: `../LICENSE-explainer-video`.

1. **Pick a style** (132 in `styles/INDEX.md`; each has `STYLE.md` and a `demo/index.html` that is the quality bar) and
   an aspect: 9:16 (1080x1920) for Motio's videos, 16:9 (1920x1080) for the wide copy. Scenes use `st.isPortrait` and
   `st.safe`, so one file works in both.
2. **Narration and shot plan** (`retention-hooks.md`, `director-playbook.md`): a hook in the first 0-3.5 s (a visual
   paradox, a stark number, a counterintuitive contrast, never "Welcome"); change the visual focus or camera every
   3.5-5 s. The voice's real timings drive `sceneWindow(t, start, end)`.
3. **Scene HTML**: an ES module that imports `/core/runtime/*.js` (and `three`), is a pure function of `t` (no
   `Math.random()`, no `Date.now()`; use `createRng(seed)` and `noise2D`), has 4-6 camera acts through
   `resolveScene(t, SCENES)` with `drawCutTransition`, wraps beats in `st.useCamera(...)`, draws text through
   `st.drawText` / `st.drawParagraph` / `st.drawChip` (so the layout check sees it), captions with
   `drawStyledCaptions`, and lists sound `events: [{ t, sfx, gain }]` from the 14 built-in cues.
4. **Layout check** (`dual-aspect-qa.md`): text at least 14 px inside the frame, labels overlapping by at most 32 %, no
   blank or frozen frames. On failure fix the layout and check again, at most 3 repair passes.
5. **Audio**: narration + the style's background bed ducked under the voice + the scene's sound events, mastered to
   -14 LUFS / -1.5 dBTP. Then render and look at 2-3 frames before delivery.
