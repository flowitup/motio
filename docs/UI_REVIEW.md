# UI review checklist

Run it on every pull request that changes `app/src`. The rules are in `docs/DESIGN.md`.

1. **Quiet.** One white button in a group, green only for rising or done, red only for failed or not undoable, no other
   hue: `grep -rnE "(bg|text|border)-(red|green|blue|amber|yellow|pink|violet|purple|orange|cyan)-[0-9]" app/src` finds
   nothing. A card still says only its title and one line of numbers.
2. **Type floor.** Nothing under 12 px: `grep -rnE "text-\[(8|9|10|11)(\.[0-9]+)?px\]" app/src` finds nothing.
3. **Window sizes.** Look at each changed screen at 1440 x 900, 1280 x 820 and 960 x 640, in English and in Vietnamese
   (its texts are longer): nothing runs off the side, is cut or overlaps, or hides under the bar at the bottom. Run
   `pnpm dev` with `VITE_ENGINE_URL` / `VITE_ENGINE_TOKEN` pointing at an engine started with its own `MOTIO_DATA`
   (never the data of an open Motio app), then open `http://localhost:1420/#/<route>`.
4. **The four states.** Reading, empty, failed and full: an empty screen offers the one thing to do, a failure says what
   failed and offers to try again.
5. **Copy.** New text is in both catalogs, says what happens in plain words, and does not depend on where something sits
   ("on the left").
6. **Keyboard and focus.** Tab reaches every control and shows the white ring; Escape closes what is open; an icon-only
   button has an `aria-label`. J / K, Space, P and X still work on a list of videos.
7. **Motion.** Nothing moves by itself but spinners; reduced motion is respected.
8. **WebKit.** The app runs in WebKit on a Mac, in Chromium on Windows. Look at a new kind of control in both: native
   parts (number steppers, scroll bars, selects) and `backdrop-filter` differ. On Linux `pnpm tauri dev` opens
   WebKitGTK.
9. **Evidence.** Say in the pull request what was looked at, with screenshots in English and Vietnamese; screenshots are
   not committed.
10. **Stop what you started.** Dev servers and engines used for the check are stopped afterwards.
