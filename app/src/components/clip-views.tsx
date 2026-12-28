import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, ExternalLink, EyeOff } from "lucide-react";
import { useEffect, useState } from "react";
import { ExternalA } from "@/components/external-link";
import { PickButton, PickNote, usePick } from "@/components/pick-for-content";
import { HUE_BORDER, HUE_TEXT, SITE_HUE, toneText } from "@/components/studio";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { Api, Clip } from "@/lib/api";
import { cn } from "@/lib/utils";
import { t } from "@/i18n";

export const mmss = (s: number) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, "0")}`;

/** Hide a clip or show it again: the second action of every layout. */
function useHide(api: Api, clip: Clip) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (s: "new" | "hidden") => api.setClipStatus(clip.id, s),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["clips"] });
      qc.invalidateQueries({ queryKey: ["watches"] });
      qc.invalidateQueries({ queryKey: ["market"] });
    },
  });
}

/** How hot a clip is, on its picture: 0-100 from its own numbers. */
export function HotChip({ clip, className }: { clip: Clip; className?: string }) {
  if (clip.hot == null) return null;
  return (
    <span title={t.clips.hotHint} className={cn("rounded-md bg-black/80 px-2 py-0.5 font-mono text-lg leading-6 font-semibold tabular-nums text-white", className)}>
      <span className={toneText(clip.hot)} style={{ filter: "brightness(1.6)" }}>{clip.hot}</span>
    </span>
  );
}

export function SiteBadge({ clip, site = clip?.site }: { clip?: Clip; site?: string }) {
  const hue = site ? SITE_HUE[site] : undefined;
  return (
    <Badge variant="outline" className={cn("font-mono font-semibold uppercase", hue && [HUE_BORDER[hue], HUE_TEXT[hue]])}>
      {site ? (t.clips.sites[site] ?? site) : ""}
    </Badge>
  );
}

/** Grid layout: a poster wall. The picture leads, the hot number sits on it, the two actions are one row below. */
export function ClipTile({ api, clip }: { api: Api; clip: Clip }) {
  const status = useHide(api, clip);
  const title = clip.title || clip.url;
  return (
    <li data-slot="card" className="group flex flex-col overflow-hidden rounded-xl border bg-panel">
      <ExternalA href={clip.url} className="relative block">
        {clip.thumbnail ? (
          <img src={clip.thumbnail} alt="" loading="lazy" referrerPolicy="no-referrer" className="aspect-video w-full bg-muted object-cover" />
        ) : (
          <div className="aspect-video w-full bg-muted" />
        )}
        <HotChip clip={clip} className="absolute top-2 left-2" />
        {!!clip.duration && <span className="absolute right-2 bottom-2 rounded bg-black/75 px-1.5 text-xs text-white">{mmss(clip.duration)}</span>}
      </ExternalA>
      <div className="flex flex-1 flex-col gap-2 p-3">
        <div className="card-headline line-clamp-2 text-[13px] leading-[18px] font-semibold">{title}</div>
        <PickNote clip={clip} className="line-clamp-2 text-xs leading-4" />
        <div className="mt-auto flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
          <SiteBadge clip={clip} />
          {clip.views != null && <span>{t.clips.views(clip.views)}</span>}
          <span>· {t.age(clip.first_seen)}</span>
        </div>
        <div className="flex items-center gap-1 pt-1">
          <>
              <PickButton api={api} clip={clip} size="sm" className="flex-1" />
              <Button
                variant="ghost"
                size="icon"
                title={clip.status === "hidden" ? t.clips.unhide : t.clips.hide}
                aria-label={clip.status === "hidden" ? t.clips.unhide : t.clips.hide}
                disabled={status.isPending}
                onClick={() => status.mutate(clip.status === "hidden" ? "new" : "hidden")}
              >
                <EyeOff />
              </Button>
          </>
        </div>
      </div>
    </li>
  );
}

/** Focus layout: one video at a time, large, decided with the keyboard (Enter = pick it, H = hide, ← → = browse). */
export function ClipFocus({ api, list }: { api: Api; list: Clip[] }) {
  const [i, setI] = useState(0);
  const at = Math.min(i, Math.max(0, list.length - 1));
  const clip = list[at];
  const current = clip ?? ({ id: "", status: "new" } as Clip);
  const status = useHide(api, current);
  const { pick, unpick } = usePick(api, current);
  const step = (d: number) => setI((n) => Math.min(Math.max(0, Math.min(n, list.length - 1) + d), list.length - 1));
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement | null;
      if (el && /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName)) return;
      if (e.metaKey || e.ctrlKey || e.altKey || !clip) return;
      if (e.key === "ArrowRight") step(1);
      else if (e.key === "ArrowLeft") step(-1);
      else if (e.key === "Enter" && !pick.isPending && !unpick.isPending) {
        e.preventDefault();
        // Enter = chọn nhanh (không ghi chú, tiếng Pháp); bấm lại thì bỏ chọn
        if (clip.picked_at) unpick.mutate();
        else pick.mutate(undefined);
      } else if (e.key.toLowerCase() === "h" && !status.isPending) status.mutate(clip.status === "hidden" ? "new" : "hidden");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });
  if (!clip) return null;
  const title = clip.title || clip.url;
  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between text-sm text-muted-foreground">
        <span className="font-mono tabular-nums">{at + 1} / {list.length}</span>
        <span className="hidden text-xs sm:inline">{t.clips.focusKeys}</span>
      </div>
      <div data-slot="card" className="grid overflow-hidden rounded-2xl border bg-panel lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <ExternalA href={clip.url} className="relative block bg-monitor">
          {clip.thumbnail ? (
            <img src={clip.thumbnail} alt="" referrerPolicy="no-referrer" className="aspect-video size-full object-cover" />
          ) : (
            <div className="aspect-video w-full" />
          )}
          {!!clip.duration && <span className="absolute right-3 bottom-3 rounded bg-black/75 px-2 text-sm text-white">{mmss(clip.duration)}</span>}
        </ExternalA>
        <div className="flex flex-col gap-3 p-6">
          {clip.hot != null && (
            <div className="flex items-baseline gap-2" title={t.clips.hotHint}>
              <span className={cn("font-mono text-5xl leading-none font-medium tabular-nums", toneText(clip.hot))}>{clip.hot}</span>
              <span className="text-xs text-muted-foreground uppercase">/ 100</span>
            </div>
          )}
          <h2 className="card-headline font-heading text-xl leading-snug font-semibold">{title}</h2>
          <PickNote clip={clip} className="text-sm" />
          <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
            <SiteBadge clip={clip} />
            {clip.uploader && <span>{clip.uploader}</span>}
            {clip.views != null && <span>· {t.clips.views(clip.views)}</span>}
            {clip.likes != null && <span>· {t.clips.likes(clip.likes)}</span>}
            {clip.comments != null && <span>· {t.clips.comments(clip.comments)}</span>}
            <ExternalA href={clip.url} className="inline-flex items-center gap-1">
              <ExternalLink className="size-3" aria-label={t.clips.openOriginal} />
            </ExternalA>
          </div>
          <div className="mt-auto flex flex-wrap items-center gap-2 pt-4">
            <PickButton api={api} clip={clip} size="lg" />
            <Button
              size="lg"
              variant="outline"
              disabled={status.isPending}
              onClick={() => status.mutate(clip.status === "hidden" ? "new" : "hidden")}
            >
              <EyeOff />
              {clip.status === "hidden" ? t.clips.unhide : t.clips.hide}
            </Button>
            <div className="ml-auto flex gap-1">
              <Button variant="ghost" size="icon" aria-label="←" onClick={() => step(-1)} disabled={at === 0}>
                <ChevronLeft />
              </Button>
              <Button variant="ghost" size="icon" aria-label="→" onClick={() => step(1)} disabled={at >= list.length - 1}>
                <ChevronRight />
              </Button>
            </div>
          </div>
          {(status.error ?? pick.error ?? unpick.error) && (
            <p className="text-sm text-destructive">{(status.error ?? pick.error ?? unpick.error)?.message}</p>
          )}
        </div>
      </div>
    </div>
  );
}
