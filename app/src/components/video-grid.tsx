import { CheckIcon, EyeIcon, HeartIcon, MicrophoneIcon, TrendUpIcon, XIcon } from "@phosphor-icons/react";
import type { ReactNode } from "react";
import { Button } from "@/components/ui/button";
import type { Browse } from "@/components/use-browse";
import { Cover } from "@/components/video-cover";
import type { Clip } from "@/lib/api";
import { isSeen } from "@/lib/seen";
import { cn } from "@/lib/utils";
import { BEATS_CHANNEL, isTall, length, rising, sentence, tagsOf } from "@/lib/video";
import { t } from "@/i18n";

/** "↗ 4,4x": how much faster than its own average, in green. The only colour on a card. */
export function Rise({ clip }: { clip: Clip }) {
  const up = rising(clip);
  if (up == null) return null;
  return (
    <span className="flex items-center gap-0.5 font-semibold text-rise" title={t.video.risingHint(t.short(clip.vph_now ?? 0), t.times(up))}>
      <TrendUpIcon weight="bold" className="size-3.5" aria-hidden />
      {t.times(up)}x
    </span>
  );
}

/** One line of numbers under a title: rising (when it is), views or likes, age. */
export function CardLine({ clip, className }: { clip: Clip; className?: string }) {
  const up = rising(clip) != null;
  const count =
    clip.views != null ? (
      <span>{up ? t.short(clip.views) : t.video.views(t.short(clip.views))}</span>
    ) : clip.likes != null ? (
      <span className="flex items-center gap-1" title={t.video.likes(t.short(clip.likes))}>
        <HeartIcon weight="fill" className="size-3.5" aria-hidden />
        {t.short(clip.likes)}
      </span>
    ) : null;
  const when = clip.pubdate; // when the site gives no date, none is said: the day Motio found it is not its age
  return (
    <p className={cn("mt-[3px] flex items-center gap-[7px] overflow-hidden text-[12.5px] leading-[17px] whitespace-nowrap text-ink-3", className)}>
      <Rise clip={clip} />
      <span className="flex min-w-0 items-center gap-1 truncate">
        {count}
        {count && when && <span aria-hidden>·</span>}
        {when && <span className="truncate">{t.since(when)}</span>}
      </span>
    </p>
  );
}

/** Short, vertical, high engagement: quiet labels under a card's numbers. */
export function Tags({ clip, className }: { clip: Clip; className?: string }) {
  const tags = tagsOf(clip);
  if (!tags.length) return null;
  return (
    <p className={cn("mt-1 flex flex-wrap gap-1", className)}>
      {tags.map(({ tag, pct }) => (
        <span key={tag} title={tag === "engaging" ? t.saved.tagHints.engaging(String(pct)) : t.saved.tagHints[tag]} className="rounded-full bg-white/8 px-1.5 text-[11.5px] leading-[18px] text-ink-2">
          {t.saved.tags[tag]}
        </span>
      ))}
    </p>
  );
}

const ROUND = "grid size-[30px] place-items-center rounded-full backdrop-blur-sm transition";

/** `byline`: the account is said too, on lists that mix several. `heading`: a line over the picture, where a new group
 * starts; "" keeps its place empty, so the pictures of a row stay level. */
export function VideoCard({ clip, browse, tall, byline, heading }: { clip: Clip; browse: Browse; tall?: boolean; byline?: boolean; heading?: string }) {
  const picked = browse.isPicked(clip);
  const at = browse.keyed && !browse.open && browse.clip?.id === clip.id;
  const seen = !!clip.seen_at || isSeen(clip.id);
  const title = clip.title || t.video.noTitle;
  return (
    <li data-clip={clip.id} className="group/card min-w-0 scroll-mt-32 scroll-mb-24">
      {heading != null && (heading ? <h2 className="h-[27px] truncate text-[13.5px] leading-5 font-semibold" title={heading}>{heading}</h2> : <div className="h-[27px]" />)}
      <div className="relative">
        <button type="button" onClick={() => browse.show(clip)} className="block w-full rounded-[11px] text-left" title={clip.uploader ? `${title}\n${clip.uploader}` : title}>
          <span
            className={cn(
              "relative block w-full overflow-hidden after:pointer-events-none after:absolute after:inset-0 after:rounded-[inherit] after:inset-shadow-[0_0_0_1px_rgb(255_255_255/0.055)]",
              tall ? "aspect-[9/15.2] rounded-[13px] after:bg-linear-to-b after:from-transparent after:from-74% after:to-[#0A0A10]/68" : "aspect-video rounded-[11px]",
              at && "outline-2 outline-offset-2 outline-primary",
            )}
          >
            <Cover
              clip={clip}
              className="size-full"
              imgClassName="transition-transform duration-350 ease-[cubic-bezier(0.2,0.7,0.2,1)] group-hover/card:scale-105"
            />
            {!!clip.duration && (
              <span className="absolute right-[7px] bottom-[7px] z-1 rounded-md bg-[#0C0C12]/66 px-1.5 py-px text-xs leading-4 font-medium text-white">
                {length(clip.duration)}
              </span>
            )}
          </span>
          {/* what was opened before is set back, like a visited link */}
          <span className={cn("mt-[9px] line-clamp-2 text-[13.5px] leading-[19px] font-medium tracking-[-0.005em] text-pretty wrap-break-word", seen && !picked ? "text-ink-3" : "text-[#F1F2F5]")}>
            {title}
          </span>
          {clip.title_vi && (
            <span lang="vi" className="mt-0.5 line-clamp-2 text-[12.5px] leading-[17px] text-pretty wrap-break-word text-ink-3">
              {clip.title_vi}
            </span>
          )}
        </button>
        {byline && clip.uploader && <p className="mt-[3px] truncate text-[12.5px] leading-[17px] text-ink-3">{clip.uploader}</p>}
        <CardLine clip={clip} className={cn(byline && clip.uploader && "mt-0")} />
        <Tags clip={clip} />
        <span
          className={cn(
            "absolute top-[7px] right-[7px] z-2 flex -translate-y-[3px] gap-1.5 opacity-0 transition group-focus-within/card:translate-y-0 group-focus-within/card:opacity-100 group-hover/card:translate-y-0 group-hover/card:opacity-100",
            (picked || at) && "translate-y-0 opacity-100",
          )}
        >
          {!picked && (
            <button
              type="button"
              onClick={() => browse.remove(clip)}
              title={browse.hidden ? t.video.unhide : t.video.skip}
              aria-label={browse.hidden ? t.video.unhide : t.video.skip}
              className={cn(ROUND, "bg-[#12131A]/68 text-white hover:bg-[#12131A]/95")}
            >
              {browse.hidden ? <EyeIcon className="size-[18px]" /> : <XIcon weight="bold" className="size-4" />}
            </button>
          )}
          <button
            type="button"
            onClick={() => browse.togglePick(clip)}
            title={picked ? t.video.unpick : t.video.pick}
            aria-label={picked ? t.video.unpick : t.video.pick}
            aria-pressed={picked}
            className={cn(ROUND, picked ? "bg-rise text-on-rise" : "bg-white text-on-primary hover:scale-107")}
          >
            <CheckIcon weight="bold" className="size-4" />
          </button>
        </span>
      </div>
    </li>
  );
}

/** What sets a video apart, on its picture: rising in green, otherwise the best plain fact, or nothing. */
export function HeroPill({ clip, first }: { clip: Clip; first?: string }) {
  const up = rising(clip);
  const plain = up == null ? (clip.outlier != null && clip.outlier >= BEATS_CHANNEL ? t.video.beats(t.times(clip.outlier)) : first) : null;
  if (up == null && !plain) return null;
  return (
    <span
      className={cn(
        "pointer-events-none absolute top-3.5 left-3.5 z-1 flex h-8 items-center gap-1.5 rounded-full bg-[#101117]/76 text-[13.5px] leading-5 font-semibold backdrop-blur-[14px]",
        up != null ? "pr-[13px] pl-[11px] text-rise" : "px-[13px] text-[#F1F2F5]",
      )}
    >
      {up != null && <TrendUpIcon weight="bold" className="size-[17px]" aria-hidden />}
      {up != null ? t.video.rising(t.times(up)) : plain}
    </span>
  );
}

/** The first video of a list, large: three columns wide, its numbers said in a sentence. */
export function VideoHero({ clip, browse, first, onDub }: { clip: Clip; browse: Browse; first?: string; onDub: (c: Clip) => void }) {
  const picked = browse.isPicked(clip);
  const at = browse.keyed && !browse.open && browse.clip?.id === clip.id;
  return (
    <li
      data-hero
      data-clip={clip.id}
      className={cn(
        "relative min-h-[300px] scroll-mt-32 overflow-hidden rounded-2xl bg-blank after:pointer-events-none after:absolute after:inset-0 after:rounded-[inherit] after:bg-[linear-gradient(rgb(12_12_18/0)_34%,rgb(12_12_18/0.3)_52%,rgb(12_12_18/0.64)_72%,rgb(12_12_18/0.84))] after:inset-shadow-[0_0_0_1px_rgb(255_255_255/0.06)]",
        at && "outline-2 outline-offset-2 outline-primary",
      )}
    >
      <Cover key={clip.id} clip={clip} size="large" className="absolute inset-0" />
      <div aria-hidden className="melt absolute inset-x-0 top-[54%] bottom-0" />
      <button type="button" className="absolute inset-0 z-1 rounded-2xl focus-visible:-outline-offset-4" onClick={() => browse.show(clip)} aria-label={`${t.video.open}: ${clip.title || clip.url}`} />
      <HeroPill clip={clip} first={first} />
      <div className="pointer-events-none absolute inset-x-5 bottom-[18px] z-2 text-white">
        <h2 className="line-clamp-2 max-w-[24em] text-[19px] leading-[25px] font-semibold tracking-[-0.02em] text-balance wrap-break-word min-[1140px]:text-[23px] min-[1140px]:leading-[30px]">
          {clip.title || t.video.noTitle}
        </h2>
        {clip.title_vi && (
          <p lang="vi" className="mt-1 line-clamp-2 max-w-[30em] text-[14px] leading-5 text-[#D3D5DC]">
            {clip.title_vi}
          </p>
        )}
        <p className="mt-[5px] line-clamp-2 text-[13.5px] leading-5 text-[#E0E1E6]">{sentence(clip)}</p>
        <div className="pointer-events-auto mt-3.5 flex items-center gap-2">
          <Button onClick={() => browse.togglePick(clip)} aria-pressed={picked} className={cn(picked && "bg-rise text-on-rise not-disabled:hover:bg-rise/90")}>
            <CheckIcon weight="bold" />
            {picked ? t.video.picked : t.video.pick}
          </Button>
          <Button variant="glass" onClick={() => onDub(clip)}>
            <MicrophoneIcon weight="fill" />
            {t.video.dub}
          </Button>
          <Button variant="glass" size="icon" onClick={() => browse.remove(clip)} aria-label={t.video.skip} title={t.video.skip}>
            <XIcon weight="bold" />
          </Button>
          {!!clip.duration && <span className="ml-auto text-[13px] font-medium whitespace-nowrap text-[#E3E4E9]">{length(clip.duration)}</span>}
        </div>
      </div>
    </li>
  );
}

/** The grid itself. Its columns follow its own width (`.video-grid` in index.css). */
export function Grid({ tall, children, className }: { tall?: boolean; children: ReactNode; className?: string }) {
  return (
    <div className="video-grid-box">
      <ul data-shape={tall ? "tall" : undefined} className={cn("video-grid px-4 pt-1 pb-6 min-[1140px]:pr-6 min-[1140px]:pl-5", className)}>
        {children}
      </ul>
    </div>
  );
}

/** Videos as a grid; `hero` gives the first one the large place (on lists of wide pictures, with enough to follow). */
export function VideoGrid({ browse, hero, tall, byline, onDub }: { browse: Browse; hero?: { first?: string } | false; tall?: boolean; byline?: boolean; onDub: (c: Clip) => void }) {
  const { shown } = browse;
  const upright = tall ?? (shown.length > 0 && shown.every((c) => isTall(c.site)));
  const big = hero && !upright && shown.length > 4 ? shown[0] : null;
  return (
    <Grid tall={upright}>
      {big && hero && <VideoHero clip={big} browse={browse} first={hero.first} onDub={onDub} />}
      {(big ? shown.slice(1) : shown).map((c) => (
        <VideoCard key={c.id} clip={c} browse={browse} tall={upright} byline={byline} />
      ))}
    </Grid>
  );
}

/** The grid while its list is read for the first time. */
export function GridSkeleton({ tall, hero }: { tall?: boolean; hero?: boolean }) {
  return (
    <Grid tall={tall}>
      {hero && !tall && <li data-hero className="min-h-[300px] animate-pulse rounded-2xl bg-fill" />}
      {Array.from({ length: 24 }, (_, i) => (
        <li key={i} className="animate-pulse">
          <div className={cn("bg-fill", tall ? "aspect-[9/15.2] rounded-[13px]" : "aspect-video rounded-[11px]")} />
          <div className="mt-3 h-3 w-11/12 rounded-full bg-fill" />
          <div className="mt-2 h-3 w-3/5 rounded-full bg-fill" />
        </li>
      ))}
    </Grid>
  );
}
