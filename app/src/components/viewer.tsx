import { ArrowSquareOutIcon, CaretLeftIcon, CaretRightIcon, CheckIcon, MicrophoneIcon, XIcon } from "@phosphor-icons/react";
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { PickNote } from "@/components/pick-for-content";
import { SaveButton } from "@/components/save-for-later";
import { Button } from "@/components/ui/button";
import type { Browse } from "@/components/use-browse";
import { Cover } from "@/components/video-cover";
import { CardLine, Tags } from "@/components/video-grid";
import { VideoPlayer } from "@/components/video-player";
import type { Clip } from "@/lib/api";
import { openExternal } from "@/lib/engine";
import { cn } from "@/lib/utils";
import { coverOf, isTall, isUpright, movement, rising, sentence } from "@/lib/video";
import { t } from "@/i18n";

const SIDE = 3; // videos listed beside the player

/** Everything else that is known about a video, quietly: how fast it gains, its rank, likes and comments. */
function Facts({ clip }: { clip: Clip }) {
  const facts = [
    clip.vph_now != null ? t.video.perHour(t.short(clip.vph_now)) : clip.vph != null ? t.video.perHourLife(t.short(clip.vph)) : null,
    clip.rank != null ? [t.video.rank(clip.rank), movement(clip)].filter(Boolean).join(", ") : null,
    clip.views != null && clip.likes != null ? t.video.likes(t.short(clip.likes)) : null,
    clip.comments != null ? t.video.comments(t.short(clip.comments)) : null,
  ].filter((x): x is string => !!x);
  return (
    <ul className="mt-4 grid gap-1 text-[13px] leading-[19px] text-ink-3">
      {facts.map((f) => (
        <li key={f}>{f}</li>
      ))}
      {clip.hot != null && <li title={t.video.hotHint}>{t.video.hot(clip.hot)}</li>}
    </ul>
  );
}

/** One line of the list beside the player. */
function SideRow({ clip, onOpen }: { clip: Clip; onOpen: () => void }) {
  const tall = isTall(clip.site);
  return (
    <button
      type="button"
      onClick={onOpen}
      className={cn(
        "-ml-1.5 grid w-[calc(100%+6px)] items-center gap-3 rounded-xl p-1.5 text-left transition-colors hover:bg-fill",
        tall ? "grid-cols-[46px_minmax(0,1fr)]" : "grid-cols-[88px_minmax(0,1fr)] min-[1140px]:grid-cols-[116px_minmax(0,1fr)]",
      )}
    >
      <Cover clip={clip} className={cn("rounded-lg", tall ? "h-[70px]" : "aspect-video")} />
      <span className="min-w-0">
        <span className="line-clamp-2 text-[13.5px] leading-[18px] font-medium">{clip.title || t.video.noTitle}</span>
        {clip.title_vi && (
          <span lang="vi" className="line-clamp-1 text-[12px] leading-4 text-ink-3">
            {clip.title_vi}
          </span>
        )}
        <CardLine clip={clip} className="text-[#A5A8B3]" />
      </span>
    </button>
  );
}

/**
 * Watching one video, over the whole page but the menu: the site's own player, what is known about the video, the two
 * things to do with it, and what comes next. Drawn in the shell's stage (App.tsx), so it covers the page's head too.
 */
export function Viewer({ browse, topic, onDub }: { browse: Browse; topic?: { tag: string; ids: Set<string> } | null; onDub: (c: Clip) => void }) {
  const { clip, index, shown, isPicked } = browse;
  const box = useRef<HTMLDivElement>(null);
  const [cover, setCover] = useState<{ id: string; w: number; h: number } | null>(null);
  // The page behind waits: no clicks, no tab stops. The focus comes back to where it was.
  useEffect(() => {
    const page = document.querySelector("main");
    const before = document.activeElement as HTMLElement | null;
    page?.setAttribute("inert", "");
    box.current?.focus();
    return () => {
      page?.removeAttribute("inert");
      before?.focus({ preventScroll: true });
    };
  }, []);
  const stage = document.getElementById("stage");
  if (!clip || !stage) return null;

  const picked = isPicked(clip);
  const upright = isUpright(clip, cover?.id === clip.id ? cover : null);
  const same = topic && topic.ids.has(clip.id) ? shown.filter((c) => topic.ids.has(c.id) && c.id !== clip.id) : [];
  const topical = same.length > 1; // a topic of one more video is no list: show what comes next instead
  const side = topical ? same.slice(0, SIDE) : shown.slice(index + 1, index + 1 + SIDE);
  const up = rising(clip);
  const light = coverOf(clip, "card");
  const said = sentence(clip, false);
  return createPortal(
    <div
      ref={box}
      role="dialog"
      aria-modal="true"
      aria-label={clip.title || t.video.noTitle}
      tabIndex={-1}
      className="absolute inset-0 z-2 grid animate-fade grid-cols-[minmax(0,1fr)_270px] items-center gap-5 bg-ground py-[18px] pr-5 pl-[84px] outline-none min-[1140px]:grid-cols-[minmax(0,1fr)_348px] min-[1140px]:gap-7 min-[1140px]:py-6 min-[1140px]:pr-8 min-[1140px]:pl-[88px]"
    >
      <div aria-hidden className="glow-viewer pointer-events-none absolute inset-0 overflow-hidden opacity-62">
        {light && <img key={light} src={light} alt="" referrerPolicy="no-referrer" className="animate-fade" />}
      </div>
      <div
        className={cn(
          "relative justify-self-center overflow-hidden rounded-[18px] bg-monitor shadow-[0_30px_80px_rgb(0_0_0/0.45)]",
          upright ? "aspect-[9/16] h-[calc(100dvh-36px)] max-w-full min-[1140px]:h-[calc(100dvh-48px)]" : "aspect-video w-full max-w-[calc((100dvh-48px)*1.7778)]",
        )}
      >
        {/* Douyin does not say which way a video stands: its cover's shape does. */}
        {clip.site === "douyin" && cover?.id !== clip.id && (
          <Cover key={clip.id} clip={clip} size="large" className="absolute inset-0 opacity-0" onSize={(s) => setCover({ id: clip.id, ...s })} />
        )}
        <VideoPlayer key={clip.id} clip={clip} />
      </div>
      <div className="relative flex max-h-full min-h-0 flex-col self-stretch overflow-y-auto pt-1 [scrollbar-width:none]">
        <div className="mb-[26px] flex shrink-0 justify-end gap-2">
          <Button variant="glass" size="icon" onClick={() => browse.go(index - 1)} disabled={index === 0} aria-label={t.video.previous} title={t.video.previous}>
            <CaretLeftIcon weight="bold" />
          </Button>
          <Button variant="glass" size="icon" onClick={() => browse.go(index + 1)} disabled={index >= shown.length - 1} aria-label={t.video.next} title={t.video.next}>
            <CaretRightIcon weight="bold" />
          </Button>
          <Button variant="glass" size="icon" onClick={browse.close} aria-label={t.video.close} title={t.video.close}>
            <XIcon weight="bold" />
          </Button>
        </div>
        <h2 className="line-clamp-6 shrink-0 text-xl leading-[26px] font-semibold tracking-[-0.02em] text-balance wrap-break-word min-[1140px]:text-2xl min-[1140px]:leading-[31px]">{clip.title || t.video.noTitle}</h2>
        {clip.title_vi && (
          <p lang="vi" className="mt-1.5 line-clamp-3 text-[15px] leading-[21px] text-ink-2">
            {clip.title_vi}
          </p>
        )}
        {clip.uploader && <p className="mt-2 text-sm text-ink-2">{clip.uploader}</p>}
        <p className="mt-[18px] text-sm leading-[22px] text-pretty text-ink-2">
          {said && `${said[0].toUpperCase()}${said.slice(1)}. `}
          {up != null && <b className="font-semibold text-rise">{t.video.rising(t.times(up))}.</b>}
        </p>
        <Tags clip={clip} className="mt-2" />
        <PickNote clip={clip} className="mt-2 text-sm" />
        <div className="mt-5 flex shrink-0 flex-wrap gap-2">
          <Button onClick={() => browse.togglePick(clip)} aria-pressed={picked} title={picked ? t.video.unpick : undefined} className={cn(picked && "bg-rise text-on-rise not-disabled:hover:bg-rise/90")}>
            <CheckIcon weight="bold" />
            {picked ? t.video.picked : t.video.pick}
          </Button>
          <SaveButton clip={clip} />
          <Button variant="glass" onClick={() => onDub(clip)}>
            <MicrophoneIcon weight="fill" />
            {t.video.dub}
          </Button>
          {!picked && (
            <Button variant="glass" size="icon" onClick={() => browse.remove(clip)} aria-label={browse.hidden ? t.video.unhide : t.video.skip} title={browse.hidden ? t.video.unhide : t.video.skip}>
              <XIcon weight="bold" />
            </Button>
          )}
          <Button variant="glass" size="icon" onClick={() => openExternal(clip.url)} aria-label={t.video.original} title={t.video.original}>
            <ArrowSquareOutIcon weight="bold" />
          </Button>
        </div>
        <Facts clip={clip} />
        {side.length > 0 && (
          <section className="mt-auto shrink-0 pt-[22px]">
            <h3 className="mb-2.5 text-sm font-semibold">{topical && topic ? t.video.sameTopic(topic.tag) : t.video.upNext}</h3>
            {side.map((c) => (
              <SideRow key={c.id} clip={c} onOpen={() => browse.show(c)} />
            ))}
          </section>
        )}
      </div>
    </div>,
    stage,
  );
}
