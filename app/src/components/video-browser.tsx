import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, ChevronDown, ChevronUp, Eye, ExternalLink, Flame, Play, Sparkles, TrendingUp, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { HotChip, SiteBadge, mmss } from "@/components/clip-views";
import { ExternalA } from "@/components/external-link";
import { PickButton, PickNote, usePick } from "@/components/pick-for-content";
import { toneText } from "@/components/studio";
import { Button } from "@/components/ui/button";
import { VideoPlayer } from "@/components/video-player";
import type { Api, Clip, MarketClip } from "@/lib/api";
import { isSeen, isSkipped, remember, useSeenVersion } from "@/lib/seen";
import { cn } from "@/lib/utils";
import { t } from "@/i18n";

export type BrowseMode = "grid" | "quick";
/** A run of videos under one header (a platform's list, a scan's platform); the keys move across all of them. */
export type BrowseGroup = { key: string; header?: ReactNode; clips: Clip[]; footer?: ReactNode };

const MODE_STORE = "motio.browse.mode";
export function savedMode(): BrowseMode {
  try {
    return localStorage.getItem(MODE_STORE) === "quick" ? "quick" : "grid";
  } catch {
    return "grid";
  }
}
export function saveMode(m: BrowseMode) {
  try {
    localStorage.setItem(MODE_STORE, m);
  } catch {
    // storage blocked: the choice lasts until the page closes
  }
}

const compact = (n: number) => (n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1e3 ? `${Math.round(n / 1e3)}k` : `${n}`);

/** Seen: the preview was opened. A saved video is also marked in the engine, so other screens know. */
function markSeen(api: Api, c: Clip) {
  if (isSeen(c.id)) return;
  remember("seen", c.id);
  if (!c.scan_row) api.seenClip(c.id).catch(() => undefined); // best effort: the local mark is enough to hide it
}

/** Skip: a saved video is hidden in the engine (it leaves every list); an unsaved Scan row is skipped here. */
function useSkip(api: Api) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (c: Clip) => {
      remember("skipped", c.id);
      if (!c.scan_row) await api.setClipStatus(c.id, "hidden");
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["market"] });
      qc.invalidateQueries({ queryKey: ["clips"] });
    },
  });
}

/** A list's rank and how it moved since the read before (market lists only). */
function RankChip({ clip }: { clip: MarketClip }) {
  if (clip.rank == null) return null;
  const prev = clip.prev_rank;
  const moved = prev == null ? null : prev - clip.rank;
  return (
    <span className="inline-flex items-center gap-1 rounded-md bg-black/80 px-1.5 py-0.5 font-mono text-xs font-semibold text-white tabular-nums">
      #{clip.rank}
      {"prev_rank" in clip && prev === null && (
        <span title={t.market.rankNew} className="text-mint">
          <Sparkles className="size-3" aria-label={t.market.rankNew} />
        </span>
      )}
      {!!moved && moved > 0 && (
        <span title={t.market.rankUp(moved)} className="inline-flex items-center text-mint">
          <ArrowUp className="size-3" aria-label={t.market.rankUp(moved)} />
          {moved}
        </span>
      )}
      {!!moved && moved < 0 && (
        <span title={t.market.rankDown(-moved)} className="inline-flex items-center text-pink">
          <ArrowDown className="size-3" aria-label={t.market.rankDown(-moved)} />
          {-moved}
        </span>
      )}
    </span>
  );
}

const SPEEDUP_SHOWN = 1.5; // motio/growth.py: SPEEDUP_SHOWN, OUTLIER_SHOWN, REACH_SHOWN
const OUTLIER_SHOWN = 3;
const REACH_SHOWN = 10;
const times = (x: number) => (x >= 10 ? x.toFixed(0) : x.toFixed(1));

/** "Picking up" and "beats its channel" (motio/growth.py), shown only past their thresholds. */
export function GrowthChips({ clip, className }: { clip: Clip; className?: string }) {
  const up = clip.speedup != null && clip.speedup >= SPEEDUP_SHOWN;
  const beats = clip.outlier != null && clip.outlier >= OUTLIER_SHOWN;
  const reach = !beats && clip.reach != null && clip.reach >= REACH_SHOWN;
  if (!up && !beats && !reach) return null;
  return (
    <div className={cn("flex flex-wrap items-center gap-1 text-xs font-semibold", className)}>
      {up && (
        <span
          className="inline-flex items-center gap-0.5 rounded-md bg-lime/15 px-1.5 py-0.5 text-lime"
          title={t.market.speedupHint(t.market.perHour(compact(clip.vph_now ?? 0)), times(clip.speedup!))}
        >
          <TrendingUp className="size-3" aria-hidden />
          {t.market.speedup(times(clip.speedup!))}
        </span>
      )}
      {beats && (
        <span
          className="inline-flex items-center gap-0.5 rounded-md bg-orange/15 px-1.5 py-0.5 text-orange"
          title={t.market.outlierHint(times(clip.outlier!), clip.outlier_n ?? 0)}
        >
          <Flame className="size-3" aria-hidden />
          {t.market.outlier(times(clip.outlier!))}
        </span>
      )}
      {reach && (
        <span className="inline-flex items-center gap-0.5 rounded-md bg-orange/15 px-1.5 py-0.5 text-orange" title={t.market.reachHint(times(clip.reach!))}>
          <Flame className="size-3" aria-hidden />
          {t.market.reach(times(clip.reach!))}
        </span>
      )}
    </div>
  );
}

/** The growth numbers in full, for the large view of one video. */
function GrowthLine({ clip }: { clip: Clip }) {
  if (clip.vph == null && clip.vph_now == null) return null;
  return (
    <div className="flex flex-wrap gap-x-3 text-xs text-muted-foreground">
      {clip.vph_now != null ? <span>{t.market.growthNow(t.market.perHour(compact(Math.round(clip.vph_now))))}</span> : clip.rank != null && <span>{t.market.growthWait}</span>}
      {clip.vph != null && <span>{t.market.growthLife(t.market.perHour(compact(Math.round(clip.vph))))}</span>}
    </div>
  );
}

function Stats({ clip, className }: { clip: Clip; className?: string }) {
  return (
    <div className={cn("flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground", className)}>
      <SiteBadge clip={clip} />
      {clip.views != null && <span>{t.clips.views(clip.views)}</span>}
      {clip.likes != null && <span>· {compact(clip.likes)} ♥</span>}
      {(clip.pubdate || !clip.scan_row) && <span>· {t.age(clip.pubdate ?? clip.first_seen)}</span>}
    </div>
  );
}

function Tile({ api, clip, on, onOpen, onSkip, tileRef }: {
  api: Api;
  clip: Clip;
  on: boolean;
  onOpen: () => void;
  onSkip: () => void;
  tileRef: (el: HTMLLIElement | null) => void;
}) {
  const seen = !!clip.seen_at || isSeen(clip.id);
  return (
    <li
      ref={tileRef}
      data-slot="card"
      className={cn("group flex flex-col overflow-hidden rounded-xl border bg-panel", on && "ring-2 ring-cyan ring-offset-2 ring-offset-ground")}
    >
      <button type="button" onClick={onOpen} className="relative block text-left" aria-label={`${t.browse.preview}: ${clip.title || clip.url}`}>
        {clip.thumbnail ? (
          <img src={clip.thumbnail} alt="" loading="lazy" referrerPolicy="no-referrer" className={cn("aspect-video w-full bg-muted object-cover", seen && "opacity-60")} />
        ) : (
          <div className="aspect-video w-full bg-muted" />
        )}
        <span className="absolute top-2 left-2 flex items-center gap-1">
          <HotChip clip={clip} />
          <RankChip clip={clip as MarketClip} />
        </span>
        {seen && (
          <span className="absolute top-2 right-2 inline-flex items-center gap-1 rounded bg-black/75 px-1.5 text-xs text-white">
            <Eye className="size-3" />
            {t.browse.seen}
          </span>
        )}
        <span className="absolute inset-0 flex items-center justify-center opacity-0 transition-opacity group-hover:opacity-100">
          <span className="rounded-full bg-black/70 p-3 text-white">
            <Play className="size-6" />
          </span>
        </span>
        {!!clip.duration && <span className="absolute right-2 bottom-2 rounded bg-black/75 px-1.5 text-xs text-white">{mmss(clip.duration)}</span>}
      </button>
      <div className="flex flex-1 flex-col gap-1.5 p-2.5">
        <div className="card-headline line-clamp-2 text-xs leading-4 font-semibold" title={clip.title}>
          {clip.title || clip.url}
        </div>
        {clip.uploader && <div className="truncate text-xs text-muted-foreground">{clip.uploader}</div>}
        <PickNote clip={clip} className="line-clamp-2 text-xs leading-4" />
        <GrowthChips clip={clip} />
        <Stats clip={clip} className="mt-auto" />
        <div className="flex items-center gap-1 pt-1">
          <PickButton api={api} clip={clip} size="sm" className="flex-1" />
          <Button variant="ghost" size="icon" title={`${t.browse.skip} (X)`} aria-label={t.browse.skip} onClick={onSkip}>
            <X />
          </Button>
        </div>
      </div>
    </li>
  );
}

/** One video large: its player, numbers and the actions. Used by the preview window and by Quick view. */
function Stage({ api, clip, playing, onPlay, onSkip, nav }: {
  api: Api;
  clip: Clip;
  playing: boolean;
  onPlay: () => void;
  onSkip: () => void;
  nav: ReactNode;
}) {
  const { pick, unpick } = usePick(api, clip);
  return (
    <div data-slot="card" className="grid overflow-hidden rounded-2xl border bg-panel lg:grid-cols-[minmax(0,3fr)_minmax(18rem,2fr)]">
      <div className="flex items-center justify-center bg-monitor p-3">
        {playing ? (
          <VideoPlayer clip={clip} />
        ) : (
          <button type="button" onClick={onPlay} className="group relative block w-full" aria-label={`${t.browse.preview}: ${clip.title || clip.url}`}>
            {clip.thumbnail ? (
              <img src={clip.thumbnail} alt="" referrerPolicy="no-referrer" className="aspect-video w-full rounded-xl object-cover" />
            ) : (
              <div className="aspect-video w-full rounded-xl bg-black" />
            )}
            <span className="absolute inset-0 flex items-center justify-center">
              <span className="rounded-full bg-black/70 p-4 text-white transition-transform group-hover:scale-110">
                <Play className="size-8" />
              </span>
            </span>
            {!!clip.duration && <span className="absolute right-3 bottom-3 rounded bg-black/75 px-2 text-sm text-white">{mmss(clip.duration)}</span>}
          </button>
        )}
      </div>
      <div className="flex flex-col gap-3 p-6">
        <div className="flex items-center gap-3">
          {clip.hot != null && (
            <span className="flex items-baseline gap-1" title={t.clips.hotHint}>
              <span className={cn("font-mono text-4xl leading-none font-medium tabular-nums", toneText(clip.hot))}>{clip.hot}</span>
              <span className="text-xs text-muted-foreground">/ 100</span>
            </span>
          )}
          <RankChip clip={clip as MarketClip} />
        </div>
        <h2 className="card-headline font-heading text-lg leading-snug font-semibold">{clip.title || clip.url}</h2>
        {clip.uploader && <div className="text-sm text-muted-foreground">{clip.uploader}</div>}
        <PickNote clip={clip} className="text-sm" />
        <Stats clip={clip} />
        <GrowthChips clip={clip} />
        <GrowthLine clip={clip} />
        <div className="flex flex-wrap gap-x-3 text-xs text-muted-foreground">
          {clip.comments != null && <span>{t.clips.comments(clip.comments)}</span>}
          {clip.category && <span>{clip.category}</span>}
        </div>
        <div className="mt-auto flex flex-wrap items-center gap-2 pt-4">
          <PickButton api={api} clip={clip} />
          <Button variant="outline" onClick={onSkip}>
            <X />
            {t.browse.skip}
          </Button>
          <ExternalA href={clip.url} className="inline-flex items-center gap-1 text-sm text-muted-foreground">
            <ExternalLink className="size-4" />
            {t.browse.openBrowser}
          </ExternalA>
        </div>
        {(pick.error ?? unpick.error) && <p className="text-sm text-destructive">{(pick.error ?? unpick.error)?.message}</p>}
        <div className="flex items-center justify-between gap-3 border-t pt-3 text-xs text-muted-foreground">
          <span className="hidden min-w-0 sm:inline">{t.browse.keys}</span>
          {nav}
        </div>
      </div>
    </div>
  );
}

/**
 * Browse videos with the keyboard: a grid of large pictures, or Quick view (one at a time, its player open).
 * Space = preview, J / K = next / previous, P = pick for Content (French, no note; click the button for a note),
 * X = skip. Skipped videos leave the list; with `hideSeen`, videos seen before this visit are left out too.
 */
export function VideoBrowser({ api, groups, mode, hideSeen, empty, onNearEnd }: {
  api: Api;
  groups: BrowseGroup[];
  mode: BrowseMode;
  hideSeen: boolean;
  empty?: ReactNode;
  /** Quick view came within 3 videos of the end: load more (endless scroll; the grid uses a group's footer). */
  onNearEnd?: () => void;
}) {
  useSeenVersion();
  const skip = useSkip(api);
  // seen during this visit stays on screen (it would jump away under the cursor); seen before is left out
  const visit = useRef(new Set<string>());
  const shown = groups.map((g) => ({
    ...g,
    clips: g.clips.filter(
      (c) => !isSkipped(c.id) && c.status !== "hidden" && !(hideSeen && (c.seen_at || isSeen(c.id)) && !visit.current.has(c.id)),
    ),
  }));
  const flat = useMemo(() => shown.flatMap((g) => g.clips), [shown]);
  const [cursorId, setCursorId] = useState<string | null>(null);
  const [preview, setPreview] = useState(false);
  const [playing, setPlaying] = useState(false);
  const at = Math.max(0, cursorId ? flat.findIndex((c) => c.id === cursorId) : 0);
  // a skipped video leaves the list: the cursor stays at its place, on the next one
  const lastAt = useRef(0);
  const index = cursorId && flat.findIndex((c) => c.id === cursorId) < 0 ? Math.min(lastAt.current, flat.length - 1) : at;
  lastAt.current = index;
  const clip = flat[index];
  const { pick, unpick } = usePick(api, clip ?? ({ id: "", status: "new" } as Clip));
  const tiles = useRef(new Map<string, HTMLLIElement>());

  const go = (i: number) => {
    const next = flat[Math.min(Math.max(0, i), flat.length - 1)];
    if (!next) return;
    setCursorId(next.id);
    setPlaying(mode === "quick");
    tiles.current.get(next.id)?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  };
  const open = (c: Clip) => {
    setCursorId(c.id);
    setPreview(true);
    setPlaying(true);
  };
  const doSkip = (c: Clip) => {
    setCursorId(c.id);
    skip.mutate(c);
  };

  // what is played is seen; Quick view plays the video under the cursor
  useEffect(() => {
    if (clip && playing) {
      visit.current.add(clip.id);
      markSeen(api, clip);
    }
  }, [api, clip, playing]);
  useEffect(() => setPlaying(mode === "quick"), [mode]);
  useEffect(() => {
    if (mode === "quick" && onNearEnd && flat.length && index >= flat.length - 3) onNearEnd();
  }, [mode, onNearEnd, index, flat.length]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement | null;
      if (el && (/^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName) || el.isContentEditable)) return;
      if (e.metaKey || e.ctrlKey || e.altKey || !clip) return;
      if (document.querySelector('[role="alertdialog"]')) return; // the pick form is open
      const k = e.key.toLowerCase();
      if (k === "j" || e.key === "ArrowRight" || (e.key === "ArrowDown" && (preview || mode === "quick"))) {
        e.preventDefault();
        go(index + 1);
      } else if (k === "k" || e.key === "ArrowLeft" || (e.key === "ArrowUp" && (preview || mode === "quick"))) {
        e.preventDefault();
        go(index - 1);
      } else if (e.key === " ") {
        e.preventDefault();
        if (mode === "quick") setPlaying((p) => !p);
        else if (preview) setPreview(false);
        else open(clip);
      } else if (e.key === "Escape" && preview) setPreview(false);
      else if (k === "p" && !pick.isPending && !unpick.isPending) {
        if (clip.picked_at) unpick.mutate();
        else pick.mutate(undefined);
      } else if (k === "x" && !skip.isPending) doSkip(clip);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const nav = (
    <span className="flex shrink-0 items-center gap-1 whitespace-nowrap">
      <span className="font-mono tabular-nums">{t.browse.position(index + 1, flat.length)}</span>
      <Button variant="ghost" size="icon" aria-label="K" onClick={() => go(index - 1)} disabled={index === 0}>
        <ChevronUp />
      </Button>
      <Button variant="ghost" size="icon" aria-label="J" onClick={() => go(index + 1)} disabled={index >= flat.length - 1}>
        <ChevronDown />
      </Button>
    </span>
  );

  const nothing = (
    <div className="py-10 text-center text-sm text-muted-foreground">{groups.some((g) => g.clips.length) ? t.browse.allDone : empty}</div>
  );
  if (mode === "quick")
    return (
      <div className="space-y-3">
        {!clip ? (
          <>
            {shown.map((g) => g.header && <div key={g.key}>{g.header}</div>)}
            {nothing}
          </>
        ) : (
          <>
            {shown.find((x) => x.clips.some((c) => c.id === clip.id))?.header}
            <Stage api={api} clip={clip} playing={playing} onPlay={() => setPlaying(true)} onSkip={() => doSkip(clip)} nav={nav} />
          </>
        )}
      </div>
    );

  return (
    <>
      {clip ? <p className="text-xs text-muted-foreground">{t.browse.keys}</p> : nothing}
      {shown.map((g) =>
        !g.clips.length && !g.header ? null : (
          <section key={g.key} className="space-y-3">
            {g.header}
            {!!g.clips.length && (
              <ul className="grid grid-cols-[repeat(auto-fill,minmax(11.5rem,1fr))] gap-3">
                {g.clips.map((c) => (
                  <Tile
                    key={c.id}
                    api={api}
                    clip={c}
                    on={c.id === clip?.id}
                    onOpen={() => open(c)}
                    onSkip={() => doSkip(c)}
                    tileRef={(el) => {
                      if (el) tiles.current.set(c.id, el);
                      else tiles.current.delete(c.id);
                    }}
                  />
                ))}
              </ul>
            )}
            {g.footer}
          </section>
        ),
      )}
      {preview && clip && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={t.browse.preview}
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4 sm:p-8"
          onClick={(e) => e.target === e.currentTarget && setPreview(false)}
        >
          <div className="relative w-full max-w-6xl">
            <Button variant="secondary" size="icon" className="absolute -top-3 -right-3 z-10 rounded-full" aria-label={t.browse.close} onClick={() => setPreview(false)}>
              <X />
            </Button>
            <Stage api={api} clip={clip} playing onPlay={() => undefined} onSkip={() => doSkip(clip)} nav={nav} />
          </div>
        </div>
      )}
    </>
  );
}
