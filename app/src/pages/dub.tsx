import {
  ArrowCounterClockwiseIcon,
  ArrowLeftIcon,
  ArrowSquareOutIcon,
  CircleNotchIcon,
  DownloadSimpleIcon,
  MicrophoneIcon,
  PlayIcon,
  StopIcon,
  TrashIcon,
  WarningIcon,
} from "@phosphor-icons/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState, type ReactNode, type RefObject } from "react";
import { useNavigate, useParams } from "react-router";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { DubCaptions, type Band, type Boxes } from "@/components/dub-captions";
import { DubLines } from "@/components/dub-lines";
import { DubParts } from "@/components/dub-parts";
import { DubState, dubFacts, isBusy, isWorking, KeysNotice, OriginalInDrive, StepBar } from "@/components/dub-state";
import { DubStyleTab } from "@/components/dub-style";
import { DubVoices } from "@/components/dub-voices";
import { ActionItem, ActionMenu, Chip, ChipRow, FilterButton, HeadRow, HeadTitle, Notice, PageHead } from "@/components/page";
import { SaveBar } from "@/components/save-bar";
import { Button } from "@/components/ui/button";
import { useUnsavedGuard } from "@/hooks/use-unsaved-guard";
import { useApi, type Api, type Dub } from "@/lib/api";
import { useDubChange, type DubDraft } from "@/lib/dub";
import { openExternal } from "@/lib/engine";
import { useGlow } from "@/lib/shell";
import { cn } from "@/lib/utils";
import { t } from "@/i18n";

const TABS = ["lines", "voices", "style", "look", "parts", "log"] as const;
type Tab = (typeof TABS)[number];
type Which = "film" | "original";

// The film stays in sight on the left while its lines, voices, captions and parts are worked on at the right.
const GRID = "grid grid-cols-[minmax(280px,38%)_minmax(0,1fr)] gap-x-6 min-[1140px]:gap-x-8";
const PAD = "px-4 min-[1140px]:pr-6 min-[1140px]:pl-5";

/** A box dragged over the picture, as parts of it. */
function Drawer({ onBox }: { onBox: (b: { x: number; y: number; w: number; h: number }) => void }) {
  const [from, setFrom] = useState<{ x: number; y: number } | null>(null);
  const [to, setTo] = useState<{ x: number; y: number } | null>(null);
  const where = (e: React.PointerEvent<HTMLDivElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    return { x: Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)), y: Math.max(0, Math.min(1, (e.clientY - r.top) / r.height)) };
  };
  const box = from && to ? { x: Math.min(from.x, to.x), y: Math.min(from.y, to.y), w: Math.abs(to.x - from.x), h: Math.abs(to.y - from.y) } : null;
  return (
    <div
      className="absolute inset-0 cursor-crosshair touch-none"
      onPointerDown={(e) => {
        e.currentTarget.setPointerCapture(e.pointerId);
        setFrom(where(e));
        setTo(where(e));
      }}
      onPointerMove={(e) => from && setTo(where(e))}
      onPointerUp={() => {
        if (box && box.w > 0.01 && box.h > 0.01) onBox({ x: box.x, y: box.y, w: Math.min(box.w, 0.6), h: Math.min(box.h, 0.4) });
        setFrom(null);
        setTo(null);
      }}
    >
      {box && <span className="absolute border-2 border-dashed border-white bg-white/15" style={{ left: `${box.x * 100}%`, top: `${box.y * 100}%`, width: `${box.w * 100}%`, height: `${box.h * 100}%` }} />}
    </div>
  );
}

/** The film in its own frame, so the boxes over the old subtitles and the logo sit where they will be drawn. */
function Player({ api, dub, which, video, at, band, boxes = [], onBox }: {
  api: Api;
  dub: Dub;
  which: Which;
  video: RefObject<HTMLVideoElement | null>;
  at: RefObject<number>; // where to start: the dubbed film and the original open at the same moment
  band: Band;
  boxes?: Boxes;
  onBox?: (b: Boxes[number]) => void; // drawing a box over the source's logo
}) {
  const src = api.media(which === "film" ? dub.urls.film : dub.urls.source_file);
  const w = dub.source.width || 16;
  const h = dub.source.height || 9;
  if (!src) return <div className="grid aspect-video place-items-center rounded-2xl bg-blank px-6 text-center text-sm text-ink-3">{t.dub.noFilm}</div>;
  return (
    <div className="relative mx-auto w-full overflow-hidden rounded-2xl bg-black" style={{ aspectRatio: `${w} / ${h}`, maxWidth: `calc((100dvh - 380px) * ${w / h})` }}>
      <video
        ref={video}
        key={src}
        src={src}
        poster={api.media(dub.urls.cover) ?? undefined}
        controls
        preload="metadata"
        onLoadedMetadata={(e) => {
          if (at.current) e.currentTarget.currentTime = at.current;
        }}
        className="absolute inset-0 size-full"
      />
      {band && (
        <div
          aria-hidden
          className="pointer-events-none absolute inset-x-0 border-y-2 border-dashed border-white/80 bg-black/70"
          style={{ top: `${band.top * 100}%`, height: `${band.height * 100}%`, ...(band.mode === "solid" ? { background: band.color } : {}) }}
        />
      )}
      {boxes.map((b, k) => (
        <span
          key={k}
          aria-hidden
          className="pointer-events-none absolute grid place-items-center border-2 border-dashed border-white/90 bg-black/45 text-[11px] font-semibold text-white"
          style={{ left: `${b.x * 100}%`, top: `${b.y * 100}%`, width: `${b.w * 100}%`, height: `${b.h * 100}%` }}
        >
          {k + 1}
        </span>
      ))}
      {onBox && <Drawer onBox={onBox} />}
    </div>
  );
}

/** Where the dub stands, and the one thing to do next. */
function Status({ api, dub }: { api: Api; dub: Dub }) {
  const run = useDubChange(dub.id, () => api.runDub(dub.id));
  const stop = useDubChange(dub.id, () => api.stopDub(dub.id));
  const error = run.error ?? stop.error;
  const step = t.dub.steps[dub.step] ?? dub.step;
  const stale = dub.status === "done" && dub.stale;
  const go = (icon: ReactNode, label: string) => (
    <Button onClick={() => run.mutate(undefined)} disabled={run.isPending}>
      {run.isPending ? <CircleNotchIcon className="animate-spin" /> : icon}
      {label}
    </Button>
  );
  const [title, hint, action] =
    dub.status === "queued"
      ? [t.dub.status.queued, null, null]
      : dub.status === "running"
        ? [step, dub.message, null]
        : dub.status === "review"
          ? [t.dub.reviewWaits, t.dub.readVoiceHint, go(<MicrophoneIcon weight="fill" />, t.dub.readVoice(dub.credits ?? 0))]
          : dub.status === "failed"
            ? [t.dub.failedAt(step), dub.error, go(<PlayIcon weight="fill" />, t.dub.continue)]
            : dub.status === "stopped"
              ? [t.dub.stoppedAt(step), dub.message === t.dub.status.stopped ? null : dub.message, go(<PlayIcon weight="fill" />, t.dub.continue)]
              : stale
                ? [t.dub.stale, t.dub.staleHint(t.dub.steps[stale]), go(<ArrowCounterClockwiseIcon weight="bold" />, t.dub.makeAgain)]
                : [null, null, null];
  const files = !isWorking(dub) && dub.urls.film;
  return (
    <section aria-label={t.dub.status[dub.status]} className="mt-4 grid gap-2.5">
      {title ? (
        <h2 className={cn("flex items-baseline gap-3 text-[15px] leading-[22px] font-semibold", dub.status === "failed" && "text-danger")}>
          <span className="min-w-0 flex-1">{title}</span>
          {dub.status === "running" && <span className="text-ink-2 tabular-nums">{Math.round(dub.pct)}%</span>}
        </h2>
      ) : (
        <DubState dub={dub} className="text-[15px] leading-[22px]" />
      )}
      {dub.status !== "done" && <StepBar dub={dub} />}
      {hint && <p className={cn("text-[13px] leading-[19px] break-words text-pretty", dub.status === "failed" ? "text-danger" : "text-ink-2")}>{hint}</p>}
      <div className="flex flex-wrap items-center gap-2 empty:hidden">
        {isBusy(dub) ? (
          <Button variant="secondary" onClick={() => stop.mutate(undefined)} disabled={stop.isPending}>
            {stop.isPending ? <CircleNotchIcon className="animate-spin" /> : <StopIcon weight="fill" />}
            {t.dub.stop}
          </Button>
        ) : (
          action
        )}
        {files && (
          <Button variant={stale || isBusy(dub) ? "secondary" : "default"} nativeButton={false} render={<a href={api.media(dub.urls.film)!} download />}>
            <DownloadSimpleIcon weight="bold" />
            {t.dub.downloadFilm}
            {dub.film_mb != null && <span className="font-normal opacity-70">{t.dub.sizeMb(dub.film_mb)}</span>}
          </Button>
        )}
        {files && dub.urls.srt && (
          <Button variant="secondary" nativeButton={false} render={<a href={api.media(dub.urls.srt)!} download />}>
            {t.dub.downloadSrt}
          </Button>
        )}
      </div>
      {error && (
        <p role="alert" className="text-[13px] text-danger">
          {error.message}
        </p>
      )}
    </section>
  );
}

function Log({ dub }: { dub: Dub }) {
  if (!dub.log.length) return <p className="px-2.5 py-3 text-sm text-ink-3">{t.dub.noLog}</p>;
  return (
    <ol className="grid gap-2.5 px-2.5 py-1">
      {[...dub.log].reverse().map((l, k) => (
        <li key={k} className="grid grid-cols-[52px_minmax(0,1fr)] gap-3 text-[13.5px] leading-5">
          <span className="text-ink-3 tabular-nums">{t.clock(l.at)}</span>
          <span className="break-words text-ink-2">{l.text}</span>
        </li>
      ))}
    </ol>
  );
}

/** One dubbed film: the film and where it stands on the left; its French lines, voices, captions, parts and log on the right. */
export default function DubPage() {
  const api = useApi()!;
  const qc = useQueryClient();
  const navigate = useNavigate();
  const id = Number(useParams().id);
  const q = useQuery({
    queryKey: ["dub", id],
    queryFn: () => api.dub(id),
    refetchInterval: (query) => (query.state.data && isBusy(query.state.data) ? 2_000 : 15_000),
  });
  const dub = q.data;
  const [tab, setTab] = useState<Tab>("lines");
  const [seen, setSeen] = useState<Tab[]>(["lines"]); // the voices are read from ElevenLabs only once their tab is opened
  const [dirty, setDirty] = useState<Partial<Record<Tab, number>>>({});
  const mark = useMemo(() => {
    const one = (k: Tab) => (n: number) => setDirty((d) => ((d[k] ?? 0) === n ? d : { ...d, [k]: n }));
    return Object.fromEntries(TABS.map((k) => [k, one(k)])) as Record<Tab, (n: number) => void>;
  }, []);
  const guard = useUnsavedGuard(Object.values(dirty).some((n) => n > 0));
  // one Save for every tab: each tab hands over what it changed, and Save sends it all in one edit (QA 2026-12-29)
  const drafts = useRef<Partial<Record<Tab, DubDraft>>>({});
  const draft = useMemo(
    () =>
      Object.fromEntries(
        TABS.map((k) => [
          k,
          (d: DubDraft) => {
            drafts.current[k] = d;
            mark[k](d.n);
          },
        ]),
      ) as Record<Tab, (d: DubDraft) => void>,
    [mark],
  );
  const open = () => TABS.map((k) => drafts.current[k]).filter((d): d is DubDraft => !!d && d.n > 0);
  const saveAll = useMutation({
    mutationFn: async () => {
      const todo = open();
      const body = Object.assign({}, ...todo.map((d) => d.body?.() ?? {}));
      let last: Dub | undefined = Object.keys(body).length ? await api.editDub(id, body) : undefined;
      if (last) qc.setQueryData(["dub", id], last);
      for (const d of todo) if (d.save) last = await d.save();
      return { last, todo };
    },
    onSuccess: ({ last, todo }) => {
      if (last) qc.setQueryData(["dub", id], last);
      qc.invalidateQueries({ queryKey: ["dubs"] });
      todo.forEach((d) => d.saved?.());
    },
  });
  const unsaved = Object.values(dirty).reduce((a, n) => a + (n ?? 0), 0);

  const video = useRef<HTMLVideoElement>(null);
  const at = useRef(0);
  const hasFilm = !!dub?.urls.film;
  const [which, setWhich] = useState<Which>("film");
  useEffect(() => setWhich(hasFilm ? "film" : "original"), [hasFilm]); // the film was just made
  const seek = (to: number) => {
    const v = video.current;
    if (!v) return;
    v.currentTime = to;
    void v.play().catch(() => {});
  };

  const [band, setBand] = useState<Band | undefined>(undefined); // undefined: as saved
  const [boxes, setBoxes] = useState<Boxes | undefined>(undefined);
  const [drawing, setDrawing] = useState(false);
  const [asking, setAsking] = useState(false);
  const del = useMutation({
    mutationFn: () => api.deleteDub(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["dubs"] });
      navigate("/dubs");
    },
  });
  useGlow(dub && api.media(dub.urls.cover));
  const page = dub?.source.url || dub?.link;

  return (
    <>
      <PageHead>
        <HeadRow className="gap-3">
          <FilterButton onClick={() => navigate("/dubs")} className="-ml-1.5 px-2" title={t.dub.back} aria-label={t.dub.back}>
            <ArrowLeftIcon weight="bold" className="size-5" />
          </FilterButton>
          <HeadTitle>{dub ? dub.title || dub.source.title || dub.link : ""}</HeadTitle>
          {dub && (
            <ActionMenu label={t.dub.more}>
              {page && /^https?:/.test(page) && (
                <ActionItem onClick={() => openExternal(page)}>
                  <ArrowSquareOutIcon />
                  {t.video.original}
                </ActionItem>
              )}
              <ActionItem danger disabled={isBusy(dub)} onClick={() => setAsking(true)}>
                <TrashIcon />
                {t.dub.delete}
              </ActionItem>
            </ActionMenu>
          )}
        </HeadRow>
        {dub && (
          <div className={GRID}>
            <div role="group" aria-label={t.dub.which} className="flex h-[34px] gap-2">
              {dub.urls.film && dub.urls.source_file && (
                <>
                  {(["film", "original"] as const).map((k) => (
                    <Chip
                      key={k}
                      on={which === k}
                      onClick={() => {
                        at.current = video.current?.currentTime ?? 0;
                        setWhich(k);
                      }}
                    >
                      {t.dub[k]}
                    </Chip>
                  ))}
                </>
              )}
            </div>
            <ChipRow label={t.dub.tabsLabel}>
              {TABS.map((k) => (
                <Chip
                  key={k}
                  on={tab === k}
                  onClick={() => {
                    setTab(k);
                    setSeen((s) => (s.includes(k) ? s : [...s, k]));
                  }}
                >
                  {t.dub.tabs[k]}
                  {(dirty[k] ?? 0) > 0 && <span role="img" aria-label={t.dub.unsaved} title={t.dub.unsaved} className="size-1.5 rounded-full bg-current" />}
                </Chip>
              ))}
            </ChipRow>
          </div>
        )}
      </PageHead>
      {q.error && (
        <div className={cn("pb-4", PAD)}>
          <Notice tone="danger" icon={<WarningIcon weight="bold" className="size-[18px]" />}>
            {q.error.message}
          </Notice>
        </div>
      )}
      {!dub && q.isLoading && (
        <div className={cn(GRID, PAD, "animate-pulse")}>
          <span className="aspect-video rounded-2xl bg-fill" />
          <span className="grid content-start gap-4">
            {Array.from({ length: 5 }, (_, i) => (
              <span key={i} className="h-10 rounded-xl bg-fill" />
            ))}
          </span>
        </div>
      )}
      {dub && (
        <div className={cn(GRID, PAD)}>
          <aside className="sticky top-[112px] self-start pb-6">
            <Player
              api={api}
              dub={dub}
              which={which}
              video={video}
              at={at}
              band={tab === "look" ? (band === undefined ? dub.band : band) : null}
              boxes={tab === "look" ? (boxes ?? dub.delogo ?? []) : []}
              onBox={
                tab === "look" && drawing
                  ? (b) => {
                      setBoxes([...(boxes ?? dub.delogo ?? []), b].slice(0, 4));
                      setDrawing(false);
                    }
                  : undefined
              }
            />
            <p className="mt-3 text-[12.5px] leading-[18px] text-ink-3">{dubFacts(dub)}</p>
            <OriginalInDrive drive={dub.drive} className="mt-1" />
            <Status api={api} dub={dub} />
          </aside>
          <div className="max-w-[820px] min-w-0 pb-24">
            <KeysNotice api={api} className="mb-4" />
            {/* A tab that was opened stays mounted, so its unsaved changes survive a switch of tab. */}
            {TABS.filter((k) => seen.includes(k)).map((k) => (
              <div key={k} hidden={tab !== k}>
                {k === "lines" ? (
                  <DubLines dub={dub} onSeek={seek} draft={draft.lines} />
                ) : k === "voices" ? (
                  <DubVoices api={api} dub={dub} draft={draft.voices} />
                ) : k === "style" ? (
                  <DubStyleTab dub={dub} draft={draft.style} />
                ) : k === "look" ? (
                  <DubCaptions
                    api={api}
                    dub={dub}
                    band={band === undefined ? dub.band : band}
                    setBand={setBand}
                    boxes={boxes ?? dub.delogo ?? []}
                    setBoxes={setBoxes}
                    drawing={drawing}
                    setDrawing={setDrawing}
                    draft={draft.look}
                  />
                ) : k === "parts" ? (
                  <DubParts api={api} dub={dub} video={video} draft={draft.parts} />
                ) : (
                  <Log dub={dub} />
                )}
              </div>
            ))}
            {!isBusy(dub) && (
              <SaveBar
                n={unsaved}
                pending={saveAll.isPending}
                error={saveAll.error?.message}
                onSave={() => saveAll.mutate()}
                onDiscard={() => open().forEach((d) => d.discard())}
              />
            )}
          </div>
        </div>
      )}
      <ConfirmDialog
        open={asking}
        onOpenChange={setAsking}
        title={t.dub.deleteTitle}
        description={t.dub.deleteBody}
        confirmLabel={t.dub.delete}
        onConfirm={() => del.mutate()}
        pending={del.isPending}
        error={del.error?.message}
      />
      {guard}
    </>
  );
}
