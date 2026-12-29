import { CaretRightIcon, CircleNotchIcon, MicrophoneIcon, WarningIcon } from "@phosphor-icons/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router";
import { DubState, dubFacts, isBusy, isWorking, KeysNotice, Still } from "@/components/dub-state";
import { StyleChips } from "@/components/dub-style";
import { Empty, HeadRow, Notice, PageHead, SearchBox } from "@/components/page";
import { Button, buttonVariants } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { Cover } from "@/components/video-cover";
import { useApi, type Api, type Clip, type Dub, type DubStyle } from "@/lib/api";
import { filmOf } from "@/lib/dub";
import { useGlow } from "@/lib/shell";
import { clock } from "@/lib/timecode";
import { cn } from "@/lib/utils";
import { coverOf, length } from "@/lib/video";
import { t } from "@/i18n";

const PAD = "px-4 min-[1140px]:pr-6 min-[1140px]:pl-5";
const Length = ({ children }: { children: string }) => (
  <span className="absolute right-[7px] bottom-[7px] rounded-md bg-[#0C0C12]/66 px-1.5 py-px text-xs leading-4 font-medium text-white">{children}</span>
);

/** The film the screen was opened with ("Dub" on a video): nothing is downloaded or spent before the white button. */
function Film({ film, made, pending, onStart, onCancel }: { film: Clip; made?: Dub; pending: boolean; onStart: () => void; onCancel: () => void }) {
  return (
    <section aria-label={t.dub.start} className="flex items-center gap-5 rounded-[20px] bg-panel p-3.5">
      <div className="relative shrink-0 overflow-hidden rounded-[13px]">
        <Cover clip={film} size="large" className="aspect-video w-[220px] min-[1140px]:w-[272px]" />
        {!!film.duration && <Length>{length(film.duration)}</Length>}
      </div>
      <div className="min-w-0 flex-1">
        <h2 className="line-clamp-2 text-[19px] leading-[26px] font-semibold tracking-[-0.02em] text-pretty">{film.title || film.url}</h2>
        <p className="mt-1 truncate text-[13.5px] text-ink-3">{[t.clips.sites[film.site] ?? film.site, film.uploader].filter(Boolean).join(" · ")}</p>
        {made && (
          <p className="mt-2 text-[13.5px] text-ink-2">
            {t.dub.already}{" "}
            <Link to={`/dubs/${made.id}`} className={buttonVariants({ variant: "link", size: "text" })}>
              {t.dub.openIt}
            </Link>
          </p>
        )}
        <div className="mt-4 flex flex-wrap gap-2">
          <Button onClick={onStart} disabled={pending}>
            {pending ? <CircleNotchIcon className="animate-spin" /> : <MicrophoneIcon weight="fill" />}
            {t.dub.start}
          </Button>
          <Button variant="ghost" onClick={onCancel}>
            {t.confirm.cancel}
          </Button>
        </div>
      </div>
    </section>
  );
}

/** One dubbed film: its still, where it stands, and what it waits for. The whole row opens it. */
function DubRow({ api, dub }: { api: Api; dub: Dub }) {
  const len = dub.length || dub.source.duration;
  return (
    <li className="group relative flex items-center gap-4 rounded-2xl p-2.5 transition-colors hover:bg-white/4 has-[a:focus-visible]:outline-2 has-[a:focus-visible]:outline-primary min-[1140px]:gap-5">
      <span className="relative shrink-0 overflow-hidden rounded-[11px]">
        <Still api={api} dub={dub} className="aspect-video w-[152px] min-[1140px]:w-[192px]" />
        {!!len && <Length>{clock(len)}</Length>}
      </span>
      <div className="min-w-0 flex-1">
        <Link to={`/dubs/${dub.id}`} className="line-clamp-2 text-[15px] leading-[21px] font-semibold tracking-[-0.01em] text-pretty outline-none after:absolute after:inset-0 after:rounded-2xl">
          {dub.title || dub.source.title || dub.link}
        </Link>
        <p className="mt-1 truncate text-[12.5px] leading-[18px] text-ink-3">{[dubFacts(dub), t.age(dub.updated_at)].filter(Boolean).join(" · ")}</p>
        <DubState dub={dub} className="mt-1.5 text-[13px] leading-[18px]" />
        {isWorking(dub) && (
          <span role="progressbar" aria-label={t.dub.steps[dub.step]} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(dub.pct)} className="mt-2 block h-1 max-w-[420px] overflow-hidden rounded-full bg-fill-2">
            <span className="block h-full rounded-full bg-primary transition-[width] duration-300" style={{ width: `${dub.pct}%` }} />
          </span>
        )}
      </div>
      {dub.status === "review" ? (
        <span aria-hidden className={cn(buttonVariants({ size: "sm" }), "group-hover:bg-[#E9EAEE]")}>
          {t.dub.status.review}
        </span>
      ) : dub.status === "running" ? (
        <span className="shrink-0 pr-2 text-[15px] font-semibold text-ink-2 tabular-nums">{Math.round(dub.pct)}%</span>
      ) : (
        <CaretRightIcon weight="bold" className="mr-2 size-4 shrink-0 text-ink-3" />
      )}
    </li>
  );
}

/** Dubbing: whole films dubbed into French in Motio, newest first, under the box that starts a new one. */
export default function DubsPage() {
  const api = useApi()!;
  const qc = useQueryClient();
  const navigate = useNavigate();
  const { state } = useLocation();
  const film = filmOf(state);
  const [link, setLink] = useState((state as { link?: string } | null)?.link ?? "");
  const [review, setReview] = useState(true);
  const [style, setStyle] = useState<DubStyle[]>([]);
  const dubs = useQuery({
    queryKey: ["dubs"],
    queryFn: () => api.dubs(),
    refetchInterval: (q) => (q.state.data?.some(isBusy) ? 3_000 : 20_000),
  });
  const create = useMutation({
    mutationFn: (what: { link?: string; clip_id?: string }) => api.createDub({ ...what, review, style }),
    onSuccess: (d) => {
      qc.invalidateQueries({ queryKey: ["dubs"] });
      navigate(`/dubs/${d.id}`);
    },
  });
  const list = dubs.data;
  const failed = create.error ?? dubs.error;
  const latest = list?.find((d) => d.urls.cover);
  useGlow(film ? coverOf(film, "card") : latest && api.media(latest.urls.cover));
  const start = () => {
    if (link.trim()) create.mutate({ link: link.trim() });
  };
  return (
    <>
      <PageHead>
        <HeadRow className="gap-2.5">
          <SearchBox wide icon="link" autoFocus={!!link && !film} value={link} onChange={setLink} onSubmit={start} placeholder={t.dub.linkPlaceholder} label={t.dub.link} />
          <Button variant={film ? "secondary" : "default"} onClick={start} disabled={!link.trim() || create.isPending}>
            {create.isPending && !film && <CircleNotchIcon className="animate-spin" />}
            {t.video.dub}
          </Button>
        </HeadRow>
        <HeadRow className="flex-wrap gap-x-6 gap-y-2">
          <label className="flex h-[34px] items-center gap-3 text-[13.5px] text-ink-2" title={t.dub.reviewHint}>
            <Switch checked={review} onCheckedChange={setReview} />
            {t.dub.review}
          </label>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-2" title={t.dub.styleHint}>
            <span className="text-[13.5px] text-ink-2">{t.dub.style}</span>
            <StyleChips value={style} onChange={setStyle} />
          </div>
        </HeadRow>
      </PageHead>
      <div className={cn("grid max-w-[1180px] gap-3 pb-3 empty:hidden", PAD)}>
        <KeysNotice api={api} />
        {failed && (
          <Notice tone="danger" icon={<WarningIcon weight="bold" className="size-[18px]" />}>
            {failed.message}
          </Notice>
        )}
        {film && (
          <Film
            film={film}
            made={list?.find((d) => d.clip_id === film.id || d.link === film.url)}
            pending={create.isPending}
            // a video the engine knows brings the file already downloaded for Content; a row of Scan has only its link
            onStart={() => create.mutate(film.scan_row ? { link: film.url } : { clip_id: film.id, link: film.url })}
            onCancel={() => navigate("/dubs", { replace: true })}
          />
        )}
      </div>
      {dubs.isLoading ? (
        <ul className="grid gap-1 px-1.5 min-[1140px]:px-2.5">
          {Array.from({ length: 3 }, (_, i) => (
            <li key={i} className="flex animate-pulse items-center gap-5 p-2.5">
              <span className="aspect-video w-[152px] rounded-[11px] bg-fill min-[1140px]:w-[192px]" />
              <span className="grid flex-1 gap-2.5">
                <span className="h-4 w-3/5 rounded-full bg-fill" />
                <span className="h-3 w-2/5 rounded-full bg-fill" />
              </span>
            </li>
          ))}
        </ul>
      ) : list?.length ? (
        <ul className="grid max-w-[1180px] gap-1 px-1.5 pb-24 min-[1140px]:px-2.5">
          {list.map((d) => (
            <DubRow key={d.id} api={api} dub={d} />
          ))}
        </ul>
      ) : (
        list &&
        !film && (
          <Empty icon={<MicrophoneIcon />} title={t.dub.empty}>
            {t.dub.emptyHint}
          </Empty>
        )
      )}
    </>
  );
}
