# Motio UI design rules

One look, dark only. The owner accepted it on 2026-12-29 ("ok đấy, bạn implement cho tôi đi") after turning down three
others; it replaced "Neon Studio", its ten themes and the font choice. The tokens live in `app/src/index.css`, the
shared parts in `app/src/components/`. This file records the rules they follow, so a new screen matches without copying
a neighbour.

## The idea

Motio is for looking at videos. Their pictures carry the colour and everything around them stays quiet.

- **One thing at a time.** One source, one list of accounts or one group of settings, chosen with the big tabs at the
  top. Never a row for each source (owner, 2026-12-29: "sao cho hiện 1 source 1 lúc thôi").
- **Many small covers a row** ("bố trí lại grid cho nhỏ đi nhiều video 1 hàng hơn"), and the list goes on as the page is
  scrolled ("cứ kéo xuống thì load liên tục như douyin top pick"). No pages, no "next" button.
- **A card says little**: its title and one line of numbers. No badge, no score, no name of the site (the tab says it).
  The rest is in the viewer, in a sentence and a few quiet lines.
- **Green means rising**: a video that gains views faster now than on average. Its only other use is a check or a dot
  for "done" (picked, dubbed, connected). Red is for what failed or cannot be undone. There is no third hue: a new state
  is said in words.
- **White is the button to press.** One in a group; the others are a quiet fill.

## Colour

| Token | Value | For |
|---|---|---|
| `ground` | `#15161D` | the window |
| `panel` · `raised` · `pressed` | `#20222C` · `#2B2D39` · `#444757` | a block of a form · a bar that floats · a held control |
| `menu` · `monitor` · `blank` | `#272935` · `#0D0E13` · `#23252F` | menus · behind a playing video · a cover that has not loaded |
| `fill` · `fill-2` · `line` | white at 8 % · 14 % · 8 % | chips, inputs, quiet buttons · the same, hovered · hairlines |
| `ink` · `ink-2` · `ink-3` | `#F5F6F8` · `#C9CBD3` · `#9599A6` | text · second text · numbers and hints |
| `primary` · `on-primary` | `#FFFFFF` · `#15161D` | the button to press, the focus ring |
| `rise` · `on-rise` · `rise-deep` | `#4FE0A2` · `#07301D` · `#0A7448` | rising · text on it · rising on a white chip |
| `danger` | `#FF8F85` | failed, or cannot be undone |

Text keeps 4.5:1 on what is behind it; nothing is dimmer than `ink-3`. Text on a picture sits on `melt` or on a dark
pill, never on the picture itself. Depth comes from the fills; only what floats (menus, bars) has a shadow
(`shadow-float`).

The one decoration is the light at the top of a page (`.glow`): the first video's own picture, blurred. A page chooses
it with `useGlow` (`lib/shell.ts`); it dims once the page is scrolled.

## Type

- Be Vietnam Pro for everything, numbers too (owner, 2026-11-21), in 400, 500, 600 and 700. Bundled: the app works
  offline. Chinese uses the system's font. Figures all have one width (`tnum` on `body`).
- Big tabs and page titles 21 px (19 px in a narrow window), the hero 23 px, a block's title 15 px, body 14 / 20 px, a
  card's title 13.5 px, its numbers 12.5 px. **Nothing is smaller than 12 px.**
- Sentence case. No capitals, no monospace labels, no label over a title.
- Icons are Phosphor (`@phosphor-icons/react`), regular; `bold` under 18 px, `fill` on a picture.

## Layout

- The window is 1280 × 820 and never smaller than 960 × 640 (`tauri.conf.json`, dark frame). There is no phone or tablet
  layout. One breakpoint, 1140 px, gives the head more room; the video grid counts its columns from its own width
  (`.video-grid`): 7 wide or 8 upright covers at 1440, 6 or 7 at 1280, 4 or 5 at the smallest.
- A 76 px column on the left (`app-menu.tsx`): Market, Following, Scan, Picked, Dubbing, Optimize, and Settings at the
  bottom, icon over name. Only Picked has a count: the videos waiting for Content.
- A page starts with `PageHead`, which sticks: big tabs or one title, the search box at the right, then a row of chips
  and the filters. The content starts under it at the same 16 px (20 px from 1140) as the tabs.
- Settings and other long forms are `Section`s of `Row`s: what it is on the left, its control on the right.
- A video opens in the page's place, beside the menu (`viewer.tsx`): the site's own player, the video's numbers, Pick
  and Dub, and what comes next. Escape goes back to the same place in the list.
- What a click did is said in the bar at the bottom (`pick-bar.tsx`), with its undo.

## The parts

| Part | File |
|---|---|
| Head, tabs, search box, chips, filters, menus, notices, empty pages | `components/page.tsx` |
| Grid, card, hero, skeleton | `components/video-grid.tsx`, `components/video-cover.tsx` |
| Going through a list: cursor, keys, pick, skip | `components/use-browse.ts` |
| Endless scroll | `components/endless.tsx` |
| Forms: block, line, pills, choice, save bar | `components/section.tsx`, `form.tsx`, `save-bar.tsx` |
| Button, input, select, switch, dialog (shadcn on Base UI) | `components/ui/*` |
| Not for a new screen: what Optimize was built from, before this look | `components/optimize-parts.tsx`, and five colour names in `index.css` |
| Which numbers are worth saying, and how | `lib/video.ts` (the thresholds are those of `motio/growth.py`) |

## Behaviour

- Keys on every list of videos: J / K or the arrows move, Space opens and closes, P picks, X skips. A letter key does
  nothing until the cursor shows. The big tabs move with the left and right arrows.
- Filters act at once on what is there. A choice that must read again says so while it reads.
- An empty page says what the screen is for and offers the one thing to do. An error says what failed and offers to try
  again; what was already read stays on screen.
- Anything that cannot be undone asks first (`ConfirmDialog`, never `window.confirm`). A form with unsaved changes asks
  before leaving (`useUnsavedGuard`).

## Motion

Motion answers a click: colours change in 150 to 300 ms, a bar comes up in 220 ms, a cover grows a little under the
mouse. Spinners are the only loop. `prefers-reduced-motion: reduce` turns the rest off (`index.css`).

## Words

Every text is in both catalogs of `app/src/i18n.ts` (English and Vietnamese). Short, plain, and about the person's work:
"Pick", not "Send to pipeline". A text does not depend on where something sits ("on the left").
