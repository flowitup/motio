import { ArrowSquareOutIcon, BookmarkSimpleIcon, CheckCircleIcon, CircleNotchIcon, CloudArrowUpIcon, GoogleDriveLogoIcon, MicrophoneIcon, PencilSimpleIcon, WarningIcon, XIcon } from "@phosphor-icons/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { useNavigate } from "react-router";
import { ConfirmAction } from "@/components/confirm-action";
import { ExternalA } from "@/components/external-link";
import { ActionItem, ActionMenu, Empty, HeadRow, HeadTabs, Notice, PageHead } from "@/components/page";
import { usePick, usePicked } from "@/components/pick-for-content";
import { Button } from "@/components/ui/button";
import { useBrowse, type Browse } from "@/components/use-browse";
import { Cover } from "@/components/video-cover";
import { VideoGrid } from "@/components/video-grid";
import { Viewer } from "@/components/viewer";
import { useApi, type Api, type Clip, type Lang, type PickState } from "@/lib/api";
import { useDubFilm } from "@/lib/dub";
import { openExternal } from "@/lib/engine";
import { showPickBar } from "@/lib/pick-bar";
import { useGlow } from "@/lib/shell";
import { cn } from "@/lib/utils";
import { coverOf, length } from "@/lib/video";
import { t } from "@/i18n";

const STATES: PickState[] = ["waiting", "taken", "done"];
type Tab = PickState | "saved";

/** Saved for later (owner, 2026-12-29, from Poiiky): kept to look at again, nothing handed to Content. */
function SavedTab({ api }: { api: Api }) {
  const navigate = useNavigate();
  const saved = useQuery({ queryKey: ["saved"], queryFn: () => api.saved() });
  const dub = useDubFilm();
  const browse = useBrowse(api, saved.data ?? [], { all: true });
  if (saved.error)
    return (
      <div className="px-4 pb-4 min-[1140px]:pr-6 min-[1140px]:pl-5">
        <Notice tone="danger" icon={<WarningIcon weight="bold" className="size-[18px]" />}>
          {saved.error.message}
        </Notice>
      </div>
    );
  if (saved.isSuccess && !saved.data.length)
    return (
      <Empty
        icon={<BookmarkSimpleIcon />}
        title={t.saved.empty}
        action={
          <Button variant="secondary" onClick={() => navigate("/scan")}>
            {t.nav.scan}
          </Button>
        }
      >
        {t.saved.emptyText}
      </Empty>
    );
  return (
    <>
      <div className="px-4 pb-24 min-[1140px]:pr-6 min-[1140px]:pl-5">
        <VideoGrid browse={browse} hero={false} byline onDub={dub} />
      </div>
      {browse.open && <Viewer browse={browse} onDub={dub} />}
    </>
  );
}

/** Where the file is: on its way, in the owner's Google Drive, or what went wrong. Nothing while there is nothing to say. */
function FileState({ clip }: { clip: Clip }) {
  const { drive, download } = clip;
  if (drive?.status === "copied") {
    const said = (
      <>
        <GoogleDriveLogoIcon weight="fill" className="size-4" />
        {t.picked.inDrive}
      </>
    );
    return (
      <span title={drive.folder && t.picked.driveFolder(drive.folder)}>
        {drive.link ? (
          <ExternalA href={drive.link} className="flex items-center gap-1.5 text-ink-2 hover:text-white">
            {said}
          </ExternalA>
        ) : (
          <span className="flex items-center gap-1.5 text-ink-2">{said}</span>
        )}
      </span>
    );
  }
  if (download === "downloading")
    return (
      <span className="flex items-center gap-1.5 text-ink-2">
        <CircleNotchIcon className="size-3.5 animate-spin" />
        {t.picked.downloading}
      </span>
    );
  if (drive?.status === "failed" || download === "failed")
    return (
      <span className="flex items-center gap-1.5 text-danger" title={drive?.error}>
        <WarningIcon weight="bold" className="size-3.5" />
        {drive?.status === "failed" ? t.picked.driveFailed : t.picked.downloadFailed}
      </span>
    );
  return download === "ready" ? <span>{t.picked.fileReady}</span> : null;
}

/** Sends the video to the owner's Google Drive while it is not there (or its copy failed). */
function DriveButton({ api, clip }: { api: Api; clip: Clip }) {
  const qc = useQueryClient();
  const go = useMutation({ mutationFn: () => api.downloadClip(clip.id), onSettled: () => qc.invalidateQueries({ queryKey: ["picked"] }) });
  if (clip.drive?.status === "copied" || clip.download === "downloading") return null;
  return (
    <Button variant="secondary" size="sm" onClick={() => go.mutate()} disabled={go.isPending} title={go.error?.message} className={cn(go.error && "text-danger")}>
      {go.isPending ? <CircleNotchIcon className="animate-spin" /> : go.error ? <WarningIcon weight="bold" /> : <CloudArrowUpIcon />}
      {clip.download === "ready" ? t.picked.toDriveAgain : t.picked.toDrive}
    </Button>
  );
}

const Dot = () => <span aria-hidden>·</span>;

/** One picked video: its cover, what Content was asked, where the file is, and Content's own video once it is made. */
function PickedRow({ api, clip, browse, driveOn, onDub, onRemove }: { api: Api; clip: Clip; browse: Browse; driveOn: boolean; onDub: (c: Clip) => void; onRemove: (c: Clip) => void }) {
  const lang = clip.target_lang && clip.target_lang in t.pick.langs ? t.pick.langs[clip.target_lang as Lang] : null;
  const at = browse.keyed && !browse.open && browse.clip?.id === clip.id;
  const when = clip.done_at != null ? null : clip.taken_at != null ? t.picked.takenAgo(t.age(clip.taken_at)) : clip.picked_at != null ? t.picked.pickedAgo(t.age(clip.picked_at)) : null;
  const facts: ReactNode[] = [t.clips.sites[clip.site] ?? clip.site, clip.uploader, lang, when].filter(Boolean);
  return (
    <li data-clip={clip.id} className={cn("flex scroll-mt-32 scroll-mb-24 items-center gap-4 rounded-2xl p-2.5 transition-colors hover:bg-white/4 min-[1140px]:gap-5", at && "outline-2 outline-primary")}>
      <button type="button" onClick={() => browse.show(clip)} className="relative shrink-0 overflow-hidden rounded-[11px]" aria-label={`${t.video.open}: ${clip.title || clip.url}`}>
        <Cover clip={clip} className="aspect-video w-[152px] min-[1140px]:w-[192px]" />
        {!!clip.duration && <span className="absolute right-[7px] bottom-[7px] rounded-md bg-[#0C0C12]/66 px-1.5 py-px text-xs leading-4 font-medium text-white">{length(clip.duration)}</span>}
      </button>
      <div className="min-w-0 flex-1">
        <button type="button" onClick={() => browse.show(clip)} className="line-clamp-2 rounded-md text-left text-[15px] leading-[21px] font-semibold tracking-[-0.01em] text-pretty">
          {clip.title || t.video.noTitle}
        </button>
        {clip.pick_note && <p className="mt-1 line-clamp-3 text-[13.5px] leading-[19px] text-ink-2">“{clip.pick_note}”</p>}
        <p className="mt-1.5 flex flex-wrap items-center gap-x-1.5 text-[12.5px] leading-[18px] text-ink-3">
          {facts.map((f, i) => (
            <span key={i} className="flex gap-1.5">
              {i > 0 && <Dot />}
              {f}
            </span>
          ))}
        </p>
        <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 text-[12.5px] leading-[18px] text-ink-3 empty:hidden">
          {clip.pick_state === "done" && (
            <span className="flex items-center gap-1.5 font-medium text-rise">
              <CheckCircleIcon weight="fill" className="size-4" />
              {t.picked.doneAgo(t.age(clip.done_at))}
            </span>
          )}
          <FileState clip={clip} />
        </div>
      </div>
      <div className="flex shrink-0 items-center gap-1.5">
        {clip.done_url ? (
          <Button size="sm" variant="secondary" onClick={() => openExternal(clip.done_url!)}>
            <ArrowSquareOutIcon weight="bold" />
            {t.picked.openDone}
          </Button>
        ) : (
          <>
            {driveOn && <DriveButton api={api} clip={clip} />}
            <Button size="sm" variant="secondary" onClick={() => onDub(clip)}>
              <MicrophoneIcon weight="fill" />
              {t.video.dub}
            </Button>
          </>
        )}
        <ActionMenu label={t.picked.more}>
          <ActionItem onClick={() => showPickBar({ kind: "change", clip })}>
            <PencilSimpleIcon />
            {t.picked.change}
          </ActionItem>
          <ActionItem onClick={() => openExternal(clip.url)}>
            <ArrowSquareOutIcon />
            {t.video.original}
          </ActionItem>
          {clip.done_url && (
            <ActionItem onClick={() => onDub(clip)}>
              <MicrophoneIcon />
              {t.video.dub}
            </ActionItem>
          )}
          <ActionItem rule danger onClick={() => onRemove(clip)}>
            <XIcon />
            {t.picked.remove}
          </ActionItem>
        </ActionMenu>
      </div>
    </li>
  );
}

/** Picked: the videos handed to Content, by where they stand (waiting for it, taken by it, made into a video). */
export default function PickedPage() {
  const api = useApi()!;
  const navigate = useNavigate();
  const [tab, setTab] = useState<Tab>("waiting");
  const state: PickState = tab === "saved" ? "waiting" : tab;
  const savedList = useQuery({ queryKey: ["saved"], queryFn: () => api.saved(), staleTime: 30_000 });
  const picked = useQuery({
    queryKey: ["picked", state],
    queryFn: () => api.picked(state),
    enabled: tab !== "saved",
    // a download is running: look again soon, to show when it is in Drive
    refetchInterval: (q) => (q.state.data?.videos.some((v) => v.download === "downloading") ? 4_000 : 30_000),
  });
  const drive = useQuery({ queryKey: ["drive"], queryFn: () => api.drive() });
  const isPicked = usePicked();
  const { unpick } = usePick(api);
  const dub = useDubFilm();
  const [asking, setAsking] = useState<Clip | null>(null);
  const browse = useBrowse(api, (picked.data?.videos ?? []).filter(isPicked), { all: true });
  const { shown } = browse;
  useGlow(shown[0] && coverOf(shown[0], "card"));
  // a waiting pick comes back whole with the bar's undo; what Content did with the others would be lost
  const remove = (c: Clip) => (c.pick_state === "waiting" ? unpick(c) : setAsking(c));
  const counts = picked.data?.counts;
  return (
    <>
      <PageHead>
        <HeadRow>
          <HeadTabs<Tab>
            label={t.picked.label}
            value={tab}
            onChange={setTab}
            tabs={[...STATES.map((id) => ({ id: id as Tab, label: t.pick.states[id], count: counts?.[id] })), { id: "saved", label: t.saved.tab, count: savedList.data?.length }]}
          />
        </HeadRow>
      </PageHead>
      {tab === "saved" ? (
        <SavedTab api={api} />
      ) : (
      <>
      {picked.error && (
        <div className="px-4 pb-4 min-[1140px]:pr-6 min-[1140px]:pl-5">
          <Notice tone="danger" icon={<WarningIcon weight="bold" className="size-[18px]" />}>
            {picked.error.message}
          </Notice>
        </div>
      )}
      {picked.isLoading ? (
        <ul className="grid gap-1 px-1.5 min-[1140px]:px-2.5">
          {Array.from({ length: 6 }, (_, i) => (
            <li key={i} className="flex animate-pulse items-center gap-5 p-2.5">
              <span className="aspect-video w-[152px] rounded-[11px] bg-fill min-[1140px]:w-[192px]" />
              <span className="grid flex-1 gap-2.5">
                <span className="h-4 w-3/5 rounded-full bg-fill" />
                <span className="h-3 w-2/5 rounded-full bg-fill" />
              </span>
            </li>
          ))}
        </ul>
      ) : shown.length ? (
        <ul className="grid max-w-[1180px] gap-1 px-1.5 pb-24 min-[1140px]:px-2.5">
          {shown.map((c) => (
            <PickedRow key={c.id} api={api} clip={c} browse={browse} driveOn={!!drive.data?.signed_in} onDub={dub} onRemove={remove} />
          ))}
        </ul>
      ) : (
        picked.isSuccess && (
          <Empty
            icon={<BookmarkSimpleIcon />}
            title={t.picked.empty[state]}
            action={
              state === "waiting" && (
                <Button variant="secondary" onClick={() => navigate("/market")}>
                  {t.picked.openMarket}
                </Button>
              )
            }
          >
            {t.picked.emptyHint[state]}
          </Empty>
        )
      )}
      {browse.open && <Viewer browse={browse} onDub={dub} />}
      </>
      )}
      <ConfirmAction
        open={!!asking}
        onOpenChange={(open) => !open && setAsking(null)}
        title={t.picked.removeTitle}
        body={
          <>
            {asking?.title && <span className="mb-1 block text-ink">{asking.title}</span>}
            {t.picked.removeBody}
          </>
        }
        confirm={t.picked.remove}
        destructive
        onConfirm={() => {
          if (asking) unpick(asking, true);
          setAsking(null);
        }}
      />
    </>
  );
}
