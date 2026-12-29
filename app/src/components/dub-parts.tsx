import { CircleNotchIcon, DownloadSimpleIcon, PlusIcon, ScissorsIcon, SparkleIcon, WarningIcon, XIcon } from "@phosphor-icons/react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode, type RefObject } from "react";
import { isBusy } from "@/components/dub-state";
import { Choice, Pills } from "@/components/form";
import { FilterButton, Notice } from "@/components/page";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Progress } from "@/components/ui/progress";
import type { Api, Dub, DubPart, PartDraft, PartFormat } from "@/lib/api";
import { clock, parseClock } from "@/lib/timecode";
import { cn } from "@/lib/utils";
import { t } from "@/i18n";

type Row = PartDraft & { key: string; startText: string; endText: string };
const toRow = (p: PartDraft | DubPart, k: number): Row => ({
  ...p,
  key: p.id ?? `new-${k}-${Math.random().toString(36).slice(2, 7)}`,
  startText: clock(p.start, true),
  endText: clock(p.end, true),
});
const isBad = (r: Row) => parseClock(r.startText) == null || parseClock(r.endText) == null || r.end <= r.start;
const formats = () => (["tall", "wide"] as const).map((f): [PartFormat, string] => [f, t.dub.formats[f]]);

/** One part: from when to when, its frame and the title drawn on it, then the file once it is made. */
function Part({ api, n, row, saved, locked, onChange, onRemove, onMake }: {
  api: Api;
  n: number;
  row: Row;
  saved?: DubPart;
  locked: boolean;
  onChange: (r: Row) => void;
  onRemove: () => void;
  onMake?: () => void;
}) {
  const st = saved?.status;
  const changed = !saved || saved.start !== row.start || saved.end !== row.end || saved.format !== row.format || saved.title !== row.title;
  const working = st === "running" || st === "queued";
  const time = (k: "startText" | "endText", label: string) => {
    const bad = parseClock(row[k]) == null;
    return (
      <Input
        value={row[k]}
        disabled={locked}
        aria-label={`${label}, ${t.dub.partCount(n)}`}
        aria-invalid={bad || undefined}
        title={bad ? t.dub.badTime : label}
        className="h-[34px] w-[84px] px-2.5 text-center tabular-nums"
        onChange={(e) => {
          const v = parseClock(e.target.value);
          onChange({ ...row, [k]: e.target.value, ...(v != null ? { [k === "startText" ? "start" : "end"]: v } : {}) });
        }}
      />
    );
  };
  return (
    <li className="border-t border-line py-3 first:border-t-0">
      <div className="flex flex-wrap items-center gap-2">
        <span className="w-5 shrink-0 text-[13px] text-ink-3 tabular-nums">{n}</span>
        {time("startText", t.dub.partStart)}
        <span aria-hidden className="text-ink-3">–</span>
        {time("endText", t.dub.partEnd)}
        <span className="w-12 text-[13px] text-ink-3 tabular-nums">{clock(Math.max(0, row.end - row.start))}</span>
        <Choice value={row.format} label={t.dub.format} onChange={(v) => onChange({ ...row, format: v as PartFormat })} options={formats()} className="h-[34px]! w-[148px]" />
        <div className="ml-auto flex items-center gap-1.5 text-[13px] text-ink-3">
          {changed ? (
            t.dub.unsaved
          ) : st === "done" && saved?.url ? (
            <Button size="sm" variant="secondary" nativeButton={false} render={<a href={api.media(saved.url)!} download />}>
              <DownloadSimpleIcon weight="bold" />
              {saved.mb != null ? t.dub.sizeMb(saved.mb) : t.dub.download}
            </Button>
          ) : (
            <span className={cn(st === "failed" && "text-danger")}>
              {st ? t.dub.partStatus[st] : t.dub.partNew}
              {st === "running" && saved?.pct != null && ` ${Math.round(saved.pct)}%`}
            </span>
          )}
          {onMake && !changed && !working && (
            <Button size="sm" variant="secondary" onClick={onMake} disabled={locked}>
              {t.dub.renderOne}
            </Button>
          )}
          <Button variant="ghost" size="icon-xs" onClick={onRemove} disabled={locked} aria-label={t.dub.removePart} title={t.dub.removePart}>
            <XIcon weight="bold" className="size-3.5" />
          </Button>
        </div>
      </div>
      {row.format === "tall" && (
        <Input value={row.title} disabled={locked} maxLength={80} onChange={(e) => onChange({ ...row, title: e.target.value })} aria-label={t.dub.partTitle} placeholder={t.dub.partTitle} lang="fr" className="mt-2 ml-7 h-[34px] w-[calc(100%-1.75rem)]" />
      )}
      {st === "running" && <Progress value={saved?.pct ?? 0} aria-label={t.dub.partStatus.running} className="mt-2.5 ml-7 w-[calc(100%-1.75rem)]" />}
      {st === "failed" && saved?.error && <p className="mt-2 ml-7 text-[12.5px] leading-[18px] break-words text-danger">{saved.error}</p>}
    </li>
  );
}

const Tool = ({ children, action }: { children: ReactNode; action: ReactNode }) => (
  <div className="flex min-h-[62px] flex-wrap items-center gap-x-2.5 gap-y-2 border-t border-line py-3 text-sm first:border-t-0">
    {children}
    <div className="ml-auto">{action}</div>
  </div>
);
function Num({ value, onChange, label, min, max }: { value: string; onChange: (v: string) => void; label: string; min: number; max?: number }) {
  return <Input type="number" min={min} max={max} value={value} onChange={(e) => onChange(e.target.value)} aria-label={label} className="h-[34px] w-16 px-2 text-center" />;
}

/** The dubbed film cut into parts: evenly, where Claude finds the best moments, or by hand from the player's time. */
export function DubParts({ api, dub, video, setDirty }: { api: Api; dub: Dub; video: RefObject<HTMLVideoElement | null>; setDirty: (n: number) => void }) {
  const [rows, setRows] = useState<Row[] | null>(null); // null: the saved parts, live
  const [every, setEvery] = useState("75");
  const [count, setCount] = useState("6");
  const [lo, setLo] = useState("62");
  const [hi, setHi] = useState("90");
  const [format, setFormat] = useState<PartFormat>("tall");
  const shown = rows ?? dub.parts.map(toRow);
  const savedById = new Map(dub.parts.map((p) => [p.id, p]));
  useEffect(() => setDirty(rows ? 1 : 0), [rows, setDirty]);
  const qc = useQueryClient();
  const put = (d: Dub) => qc.setQueryData(["dub", dub.id], d);
  const after = (d: Dub) => {
    put(d);
    setRows(null);
  };
  const clean = (list: Row[]): PartDraft[] => list.map(({ id, start, end, format, title }) => ({ ...(id ? { id } : {}), start, end, format, title }));
  const save = useMutation({ mutationFn: () => api.saveParts(dub.id, clean(shown)), onSuccess: after });
  const make = useMutation({
    mutationFn: async () => {
      const d = rows ? await api.saveParts(dub.id, clean(rows)) : dub;
      const todo = d.parts.filter((p) => p.status !== "done").map((p) => p.id);
      return api.renderParts(dub.id, todo.length ? todo : undefined);
    },
    onSuccess: after,
  });
  const makeOne = useMutation({ mutationFn: (pid: string) => api.renderParts(dub.id, [pid]), onSuccess: put });
  const split = useMutation({ mutationFn: () => api.splitParts(dub.id, Number(every) || 75, format), onSuccess: (r) => setRows(r.parts.map(toRow)) });
  const suggest = useMutation({
    mutationFn: () => api.suggestParts(dub.id, { n: Number(count) || 6, lo: Number(lo) || 62, hi: Number(hi) || 90, format }),
    onSuccess: (r) => setRows(r.parts.map(toRow)),
  });
  const locked = isBusy(dub);
  const edit = (k: number, r: Row | null) => {
    const next = [...shown];
    if (r) next[k] = r;
    else next.splice(k, 1);
    setRows(next);
  };
  const add = () => {
    const at = video.current?.currentTime ?? 0;
    const start = at > 0 ? at : (shown.at(-1)?.end ?? 0);
    const end = Math.min(start + 75, dub.length ?? start + 75);
    setRows([...shown, toRow({ start, end, format, title: "" }, shown.length)]);
  };
  const error = save.error || make.error || makeOne.error || split.error || suggest.error;
  if (dub.status !== "done" || dub.stale) return <p className="px-2.5 py-3 text-sm text-ink-3">{t.dub.partsNeedFilm}</p>;
  return (
    <div className="grid gap-4">
      <div className="rounded-[18px] bg-panel px-4">
        <Tool action={<Pills label={t.dub.format} value={format} onChange={setFormat} options={formats()} />}>
          <span className="font-medium">{t.dub.format}</span>
        </Tool>
        <Tool
          action={
            <Button size="sm" variant="secondary" onClick={() => split.mutate()} disabled={locked || split.isPending}>
              {split.isPending ? <CircleNotchIcon className="animate-spin" /> : <ScissorsIcon weight="bold" />}
              {t.dub.split}
            </Button>
          }
        >
          {t.dub.splitEvery}
          <Num value={every} onChange={setEvery} label={`${t.dub.splitEvery} (${t.dub.seconds})`} min={10} max={900} />
          {t.dub.seconds}
        </Tool>
        <Tool
          action={
            <Button size="sm" variant="secondary" onClick={() => suggest.mutate()} disabled={locked || suggest.isPending}>
              {suggest.isPending ? <CircleNotchIcon className="animate-spin" /> : <SparkleIcon weight="fill" />}
              {t.dub.suggest}
            </Button>
          }
        >
          {t.dub.suggestCount}
          <Num value={count} onChange={setCount} label={t.dub.suggestCount} min={1} max={20} />
          {t.dub.suggestLength}
          <span className="flex items-center gap-1.5">
            <Num value={lo} onChange={setLo} label={t.dub.shortest} min={10} />
            <span aria-hidden className="text-ink-3">–</span>
            <Num value={hi} onChange={setHi} label={t.dub.longest} min={15} />
            {t.dub.seconds}
          </span>
        </Tool>
      </div>
      {error && (
        <Notice tone="danger" icon={<WarningIcon weight="bold" className="size-[18px]" />}>
          {error.message}
        </Notice>
      )}
      {shown.length > 0 && (
        <ul className="rounded-[18px] bg-panel px-4">
          {shown.map((r, k) => (
            <Part
              key={r.key}
              api={api}
              n={k + 1}
              row={r}
              saved={r.id ? savedById.get(r.id) : undefined}
              locked={locked}
              onChange={(next) => edit(k, next)}
              onRemove={() => edit(k, null)}
              onMake={!rows && r.id ? () => makeOne.mutate(r.id!) : undefined}
            />
          ))}
        </ul>
      )}
      <div className="flex flex-wrap items-center gap-2">
        {shown.length > 0 && (
          <Button onClick={() => make.mutate()} disabled={locked || shown.some(isBad) || make.isPending}>
            {make.isPending ? <CircleNotchIcon className="animate-spin" /> : <ScissorsIcon weight="bold" />}
            {t.dub.renderParts}
          </Button>
        )}
        {rows && (
          <>
            <Button variant="secondary" onClick={() => save.mutate()} disabled={locked || shown.some(isBad) || save.isPending}>
              {save.isPending && <CircleNotchIcon className="animate-spin" />}
              {t.dub.saveParts}
            </Button>
            <Button variant="ghost" onClick={() => setRows(null)}>
              {t.common.discard}
            </Button>
          </>
        )}
        <FilterButton onClick={add} disabled={locked}>
          <PlusIcon weight="bold" className="size-4" />
          {t.dub.addPart}
        </FilterButton>
      </div>
      <p className="text-[12.5px] leading-[18px] text-ink-3">{t.dub.partsHint}</p>
    </div>
  );
}
