import { ArrowLeftIcon, ArrowSquareOutIcon, ArrowsClockwiseIcon, UsersThreeIcon, WarningIcon } from "@phosphor-icons/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { useNavigate, useParams } from "react-router";
import { Empty, FilterButton, Filters, HeadRow, HeadTitle, Notice, PageHead } from "@/components/page";
import { useBrowse } from "@/components/use-browse";
import { Grid, GridSkeleton, VideoCard } from "@/components/video-grid";
import { Viewer } from "@/components/viewer";
import { useApi, type Clip } from "@/lib/api";
import { useDubFilm } from "@/lib/dub";
import { openExternal } from "@/lib/engine";
import { useGlow } from "@/lib/shell";
import { cn } from "@/lib/utils";
import { coverOf, isTall } from "@/lib/video";
import { watchName } from "@/lib/watch";
import { t } from "@/i18n";

const UNKNOWN = "unknown";

/** The local calendar day of a video (YYYY-MM-DD), or UNKNOWN when its upload date could not be read. */
const dayOf = (at: number | null) => {
  if (!at) return UNKNOWN;
  const d = new Date(at * 1000);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

/** "Today", "Yesterday", or the date; `sample` is any video of that day. */
function dayLabel(key: string, sample: Clip) {
  if (key === UNKNOWN) return t.account.unknownDate;
  const now = Date.now() / 1000;
  if (key === dayOf(now)) return t.account.today;
  if (key === dayOf(now - 86_400)) return t.account.yesterday;
  return t.day(sample.pubdate!);
}

/** The videos of one followed account, newest upload first; the day is written over the first video of each day. */
export default function AccountPage() {
  const api = useApi()!;
  const qc = useQueryClient();
  const navigate = useNavigate();
  const dub = useDubFilm();
  const id = Number(useParams().id);
  const watches = useQuery({ queryKey: ["watches"], queryFn: () => api.watches() });
  const state = useQuery({
    queryKey: ["state"],
    queryFn: () => api.state(),
    refetchInterval: (q) => (q.state.data?.watching ? 1_500 : 30_000),
    refetchIntervalInBackground: true,
  });
  const videos = useQuery({ queryKey: ["clips", "account", id], queryFn: () => api.watchVideos(id) });
  const watching = !!state.data?.watching;

  // a check that ends brings the new videos
  useEffect(() => {
    if (watching) return;
    qc.invalidateQueries({ queryKey: ["clips"] });
    qc.invalidateQueries({ queryKey: ["watches"] });
  }, [watching, qc]);

  const check = useMutation({
    mutationFn: () => api.checkWatch(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["state"] }),
  });

  const w = watches.data?.find((x) => x.id === id);
  const browse = useBrowse(api, videos.data ?? []);
  useGlow(browse.shown[0] && coverOf(browse.shown[0], "card"));
  const tall = !!w && isTall(w.site);
  const problem = videos.error?.message ?? check.error?.message ?? w?.last_error;
  const checkHint = watching ? t.following.checking : w?.last_checked ? t.following.check(t.age(w.last_checked)) : t.following.checkNow;

  return (
    <>
      <PageHead>
        <HeadRow className="gap-3">
          <FilterButton onClick={() => navigate("/clips")} className="-ml-1.5 px-2" title={t.account.back} aria-label={t.account.back}>
            <ArrowLeftIcon weight="bold" className="size-5" />
          </FilterButton>
          <HeadTitle>{w ? watchName(w) : ""}</HeadTitle>
        </HeadRow>
        <HeadRow>
          <p className="min-w-0 truncate text-[13.5px] leading-[34px] text-[#B4B7C2]">
            {w && [t.clips.sites[w.site] ?? w.site, t.account.videos(browse.shown.length), !w.enabled && t.following.paused].filter(Boolean).join(" · ")}
          </p>
          <Filters>
            {w && /^https?:/.test(w.target) && (
              <FilterButton onClick={() => openExternal(w.target)}>
                <ArrowSquareOutIcon className="size-[18px]" />
                {t.following.openPage}
              </FilterButton>
            )}
            <FilterButton onClick={() => check.mutate()} disabled={watching || check.isPending || !w} className="px-2" title={checkHint} aria-label={checkHint}>
              <ArrowsClockwiseIcon className={cn("size-[18px]", watching && "animate-spin")} />
            </FilterButton>
          </Filters>
        </HeadRow>
      </PageHead>
      {problem && (
        <div className="px-4 pb-4 min-[1140px]:pr-6 min-[1140px]:pl-5">
          <Notice tone="danger" icon={<WarningIcon weight="bold" className="size-[18px]" />}>
            {problem}
          </Notice>
        </div>
      )}
      {videos.isLoading ? (
        <GridSkeleton tall={tall} />
      ) : browse.shown.length ? (
        <Grid tall={tall}>
          {browse.shown.map((c, i) => {
            const day = dayOf(c.pubdate);
            const first = day !== dayOf(browse.shown[i - 1]?.pubdate ?? null) || i === 0;
            return <VideoCard key={c.id} clip={c} browse={browse} tall={tall} heading={first ? dayLabel(day, c) : ""} />;
          })}
        </Grid>
      ) : (
        videos.isSuccess && <Empty icon={<UsersThreeIcon />} title={t.account.empty} />
      )}
      {browse.open && <Viewer browse={browse} onDub={dub} />}
    </>
  );
}
