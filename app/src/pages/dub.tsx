import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Download, Loader2, Mic, Play, Plus, RotateCcw, Scissors, Sparkles, Square, Trash2, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ReactNode, type RefObject } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { Choice, Field } from "@/components/form";
import { Section } from "@/components/section";
import { PageTitle, Segmented, TopBar } from "@/components/studio";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { useUnsavedGuard } from "@/hooks/use-unsaved-guard";
import { DUB_STEPS, useApi, type Api, type Dub, type DubEdit, type DubLine, type DubPart, type PartDraft, type PartFormat } from "@/lib/api";
import { clock, parseClock } from "@/lib/timecode";
import { cn } from "@/lib/utils";
import { Bar, DubSource, DubStatusLabel, isBusy, KeysNotice } from "@/pages/dubs";
import { t } from "@/i18n";

type Tab = "lines" | "voices" | "look" | "parts" | "log";
const TABS: Tab[] = ["lines", "voices", "look", "parts", "log"];
const PAGE = 120; // lines shown at a time (a two-hour film has well over a thousand)
const SELECT = "h-8 rounded-md border border-input bg-background px-2 text-[13px] focus-visible:border-cyan focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan";

/** Saves a change and puts the dub the engine answers in the cache. */
function useDubMutation<T>(id: number, fn: (v: T) => Promise<Dub>, done?: () => void) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (d) => {
      qc.setQueryData(["dub", id], d);
      qc.invalidateQueries({ queryKey: ["dubs"] });
      done?.();
    },
  });
}

// ---------- the player ----------
type Band = { top: number; height: number } | null;

/** The dubbed film (or the original before it is made), sized to the film's own frame so the box over the old subtitles sits where it will be drawn. */
function Player({ api, dub, video, band }: { api: Api; dub: Dub; video: RefObject<HTMLVideoElement | null>; band: Band }) {
  const [which, setWhich] = useState<"film" | "original">(dub.urls.film ? "film" : "original");
  const hasFilm = !!dub.urls.film;
  useEffect(() => setWhich(hasFilm ? "film" : "original"), [hasFilm]); // the film was just made (or deleted)
  const src = api.media(which === "film" ? dub.urls.film : dub.urls.source_file);
  const w = dub.source.width || 16;
  const h = dub.source.height || 9;
  return (
    <div className="space-y-2">
      {dub.urls.film && dub.urls.source_file && (
        <Segmented
          label={t.dub.film}
          value={which}
          onChange={setWhich}
          options={[
            { value: "film", label: t.dub.film },
            { value: "original", label: t.dub.original },
          ]}
          className="h-9"
        />
      )}
      {src ? (
        <div className="relative mx-auto w-full overflow-hidden rounded-lg bg-black" style={{ aspectRatio: `${w} / ${h}`, maxWidth: `calc(58vh * ${w / h})` }}>
          <video ref={video} key={src} src={src} controls preload="metadata" className="absolute inset-0 size-full" />
          {band && (
            <div
              aria-hidden
              className="pointer-events-none absolute inset-x-0 border-y-2 border-dashed border-amber bg-black/70"
              style={{ top: `${band.top * 100}%`, height: `${band.height * 100}%` }}
            />
          )}
        </div>
      ) : (
        <div className="flex aspect-video items-center justify-center rounded-lg border border-dashed text-sm text-muted-foreground">{t.dub.noFilm}</div>
      )}
    </div>
  );
}

// ---------- progress and actions ----------
function Steps({ dub }: { dub: Dub }) {
  const at = DUB_STEPS.indexOf(dub.step);
  return (
    <ol className="flex flex-wrap gap-1.5">
      {DUB_STEPS.map((s, i) => {
        const done = dub.status === "done" || i < at || (dub.status === "review" && i < at);
        const now = i === at && dub.status !== "done";
        return (
          <li
            key={s}
            aria-current={now ? "step" : undefined}
            className={cn(
              "rounded-md border px-2 py-1 text-xs whitespace-nowrap",
              done && "border-mint/40 text-mint",
              now && (dub.status === "failed" ? "border-coral text-coral" : dub.status === "review" ? "border-amber text-amber" : "border-cyan text-cyan"),
              !done && !now && "text-muted-foreground",
            )}
          >
            {t.dub.steps[s]}
          </li>
        );
      })}
    </ol>
  );
}

function Status({ api, dub }: { api: Api; dub: Dub }) {
  const navigate = useNavigate();
  const [asking, setAsking] = useState(false);
  const run = useDubMutation(dub.id, () => api.runDub(dub.id));
  const stop = useDubMutation(dub.id, () => api.stopDub(dub.id));
  const del = useMutation({ mutationFn: () => api.deleteDub(dub.id), onSuccess: () => navigate("/dubs") });
  const busy = isBusy(dub);
  const error = run.error || stop.error;
  let action: ReactNode = null;
  if (busy) {
    action = (
      <Button variant="outline" onClick={() => stop.mutate(undefined)} disabled={stop.isPending}>
        {stop.isPending ? <Loader2 className="animate-spin" /> : <Square />}
        {t.dub.stop}
      </Button>
    );
  } else if (dub.status === "review") {
    action = (
      <Button onClick={() => run.mutate(undefined)} disabled={run.isPending}>
        {run.isPending ? <Loader2 className="animate-spin" /> : <Mic />}
        {t.dub.readVoice(dub.credits ?? 0)}
      </Button>
    );
  } else if (dub.status === "failed" || dub.status === "stopped") {
    action = (
      <Button onClick={() => run.mutate(undefined)} disabled={run.isPending}>
        {run.isPending ? <Loader2 className="animate-spin" /> : <Play />}
        {t.dub.continue}
      </Button>
    );
  } else if (dub.status === "done" && dub.stale) {
    action = (
      <Button onClick={() => run.mutate(undefined)} disabled={run.isPending}>
        {run.isPending ? <Loader2 className="animate-spin" /> : <RotateCcw />}
        {t.dub.makeAgain}
      </Button>
    );
  }
  return (
    <Section id="status" title={t.dub.status[dub.status] ?? dub.status} aside={dub.status === "running" ? `${Math.round(dub.pct)} %` : undefined} bodyClassName="grid gap-3">
      <Steps dub={dub} />
      {(dub.status === "running" || dub.status === "queued") && <Bar pct={dub.pct} label={t.dub.steps[dub.step]} />}
      {dub.message && dub.status !== "failed" && <p className="text-sm">{dub.message}</p>}
      {dub.status === "failed" && dub.error && <p role="alert" className="text-sm break-words text-destructive">{dub.error}</p>}
      {dub.status === "review" && <p className="text-xs text-muted-foreground">{t.dub.readVoiceHint}</p>}
      {dub.stale && dub.status !== "running" && <p className="text-xs text-amber">{t.dub.staleHint(t.dub.steps[dub.stale])}</p>}
      <div className="flex flex-wrap items-center gap-2">
        {action}
        {!busy && (
          <Button variant="destructive" onClick={() => setAsking(true)}>
            <Trash2 />
            {t.dub.delete}
          </Button>
        )}
      </div>
      {error && <p role="alert" className="text-sm text-destructive">{error.message}</p>}
      {dub.urls.film && (
        <div className="flex flex-wrap gap-x-4 gap-y-1 border-t pt-3 text-sm">
          <a href={api.media(dub.urls.film)!} download className="inline-flex items-center gap-1.5 text-cyan hover:text-cyan-hover">
            <Download className="size-4" />
            {t.dub.downloadFilm}
            {dub.film_mb != null && <span className="text-xs text-muted-foreground">({t.dub.sizeMb(dub.film_mb)})</span>}
          </a>
          {dub.urls.srt && (
            <a href={api.media(dub.urls.srt)!} download className="inline-flex items-center gap-1.5 text-cyan hover:text-cyan-hover">
              <Download className="size-4" />
              {t.dub.downloadSrt}
            </a>
          )}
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
    </Section>
  );
}

// ---------- French lines ----------
function SaveBar({ n, pending, onSave, onDiscard, error, label }: { n: number; pending: boolean; onSave: () => void; onDiscard: () => void; error?: string; label?: string }) {
  if (!n && !error) return null;
  return (
    <div className="sticky bottom-24 z-10 flex w-fit max-w-full flex-wrap items-center gap-3 rounded-xl border bg-monitor/95 px-3 py-2 shadow-lg backdrop-blur">
      <Button onClick={onSave} disabled={!n || pending}>
        {pending && <Loader2 className="animate-spin" />}
        {label ?? t.dub.saveLines(n)}
      </Button>
      <Button variant="ghost" onClick={onDiscard} disabled={pending}>
        {t.dub.discard}
      </Button>
      {error && <span role="alert" className="text-sm text-destructive">{error}</span>}
    </div>
  );
}

function LineRow({ line, text, speaker, speakers, locked, onText, onSpeaker, onSeek }: {
  line: DubLine;
  text: string;
  speaker: string;
  speakers: string[];
  locked: boolean;
  onText: (v: string) => void;
  onSpeaker: (v: string) => void;
  onSeek: (at: number) => void;
}) {
  const long = line.max != null && text.length > line.max * 1.15; // past what reading faster (≤ 1.15×) absorbs
  const at = line.placed?.at ?? line.at;
  return (
    <li className="grid gap-2 border-b py-2.5 last:border-b-0 @3xl:grid-cols-[5.5rem_minmax(0,1fr)_minmax(0,1.4fr)_8rem] @3xl:items-start">
      <button type="button" onClick={() => onSeek(at)} className="w-fit font-mono text-xs text-cyan tabular-nums hover:text-cyan-hover" title={t.dub.preview}>
        {clock(at, true)}
      </button>
      <p className="text-[13px] text-muted-foreground" lang="zh">
        {line.src}
      </p>
      <div className="grid gap-1">
        <Textarea rows={1} value={text} onChange={(e) => onText(e.target.value)} disabled={locked} aria-label={`${t.dub.lineFrench} ${clock(line.at)}`} placeholder={t.dub.lineSilent} lang="fr" className={cn("min-h-9 py-1.5", long && "border-amber")} />
        {long && <p className="text-xs text-amber">{t.dub.lineTooLong(text.length, line.max!)}</p>}
      </div>
      <select value={speaker} onChange={(e) => onSpeaker(e.target.value)} disabled={locked} aria-label={t.dub.lineSpeaker} className={SELECT}>
        {[...new Set([speaker, ...speakers])].filter(Boolean).map((s) => (
          <option key={s} value={s}>
            {s}
          </option>
        ))}
      </select>
    </li>
  );
}

function LinesTab({ api, dub, onSeek, setDirty }: { api: Api; dub: Dub; onSeek: (at: number) => void; setDirty: (n: number) => void }) {
  const [texts, setTexts] = useState<Record<number, string>>({});
  const [who, setWho] = useState<Record<number, string>>({});
  const [shown, setShown] = useState(PAGE);
  const lines = dub.script ?? [];
  const byI = useMemo(() => new Map(lines.map((l) => [l.i, l])), [lines]);
  const textChanges = Object.entries(texts).filter(([i, v]) => byI.get(Number(i))?.text !== v);
  const whoChanges = Object.entries(who).filter(([i, v]) => byI.get(Number(i))?.speaker !== v);
  const n = textChanges.length + whoChanges.length;
  useEffect(() => setDirty(n), [n, setDirty]);
  const reset = () => {
    setTexts({});
    setWho({});
  };
  const save = useDubMutation(dub.id, (body: DubEdit) => api.editDub(dub.id, body), reset);
  const locked = isBusy(dub);
  if (!lines.length) return <p className="py-8 text-center text-sm text-muted-foreground">{t.dub.noLines}</p>;
  const speakers = dub.speakers.map((s) => s.label);
  return (
    <div className="@container space-y-3">
      {dub.register && t.dub.register(dub.register) && <p className="text-xs text-muted-foreground">{t.dub.register(dub.register)}</p>}
      <ul className="rounded-lg border bg-panel px-4">
        {lines.slice(0, shown).map((l) => (
          <LineRow
            key={l.i}
            line={l}
            text={texts[l.i] ?? l.text}
            speaker={who[l.i] ?? l.speaker}
            speakers={speakers}
            locked={locked}
            onText={(v) => setTexts((d) => ({ ...d, [l.i]: v }))}
            onSpeaker={(v) => setWho((d) => ({ ...d, [l.i]: v }))}
            onSeek={onSeek}
          />
        ))}
      </ul>
      {shown < lines.length && (
        <Button variant="outline" onClick={() => setShown((s) => s + PAGE)}>
          {t.dub.lineCount(Math.min(PAGE, lines.length - shown))} +
        </Button>
      )}
      <SaveBar
        n={n}
        pending={save.isPending}
        error={save.error?.message}
        onDiscard={reset}
        onSave={() => save.mutate({ ...(textChanges.length ? { lines: Object.fromEntries(textChanges) } : {}), ...(whoChanges.length ? { speakers_of: Object.fromEntries(whoChanges) } : {}) })}
      />
    </div>
  );
}

// ---------- voices ----------
function VoicesTab({ api, dub, setDirty }: { api: Api; dub: Dub; setDirty: (n: number) => void }) {
  const voices = useQuery({ queryKey: ["voices"], queryFn: () => api.voices(), staleTime: 10 * 60_000, retry: 0 });
  const [picks, setPicks] = useState<Record<string, string>>({});
  const [main, setMain] = useState<string | null>(null);
  const changes = Object.entries(picks).filter(([k, v]) => (dub.voices[k] ?? "") !== v);
  const mainChanged = main !== null && main !== (dub.main_voice ?? "");
  const n = changes.length + (mainChanged ? 1 : 0);
  useEffect(() => setDirty(n), [n, setDirty]);
  const reset = () => {
    setPicks({});
    setMain(null);
  };
  const save = useDubMutation(dub.id, (body: DubEdit) => api.editDub(dub.id, body), reset);
  const list = voices.data ?? [];
  const name = (id: string) => list.find((v) => v.voice_id === id)?.name ?? dub.voice_names[id] ?? id;
  const options: [string, string][] = [["", t.dub.voiceAuto], ...list.map((v): [string, string] => [v.voice_id, [v.name, v.labels.gender, v.labels.accent].filter(Boolean).join(" · ")])];
  const locked = isBusy(dub);
  const play = (url: string | null) => url && void new Audio(url).play().catch(() => {});
  return (
    <div className="space-y-4">
      {voices.error && (
        <p role="alert" className="text-sm text-destructive">
          {t.dub.voicesError} {voices.error.message}
        </p>
      )}
      <Section id="main-voice" title={t.dub.mainVoice} bodyClassName="grid gap-2">
        <Field label={t.dub.mainVoice} hint={t.dub.mainVoiceHint}>
          <Choice value={main ?? dub.main_voice ?? ""} onChange={setMain} options={options} />
        </Field>
      </Section>
      <Section id="speakers" title={t.dub.speakers} bodyClassName="grid gap-3">
        {dub.speakers.length === 0 && <p className="text-sm text-muted-foreground">{t.dub.noLines}</p>}
        {dub.speakers.map((s) => {
          const pick = picks[s.label] ?? dub.voices[s.label] ?? "";
          const used = dub.assigned[s.label];
          const preview = list.find((v) => v.voice_id === (pick || used))?.preview_url ?? null;
          return (
            <div key={s.label} className="grid items-center gap-2 border-b pb-3 last:border-b-0 last:pb-0 @md:grid-cols-[minmax(0,1fr)_16rem_auto]">
              <div className="min-w-0">
                <div className="font-medium">
                  {s.label} {s.who && <span className="font-normal text-muted-foreground">· {s.who}</span>}
                </div>
                <div className="text-xs text-muted-foreground">
                  {[t.dub.gender[s.gender], t.dub.speakerLines(s.lines), used && t.dub.voiceUsed(name(used))].filter(Boolean).join(" · ")}
                </div>
              </div>
              <Choice label={`${t.dub.speakers}: ${s.label}`} value={pick} onChange={(v) => setPicks((d) => ({ ...d, [s.label]: v }))} options={options} />
              <Button variant="ghost" size="sm" onClick={() => play(preview)} disabled={!preview}>
                <Play />
                {t.dub.preview}
              </Button>
            </div>
          );
        })}
      </Section>
      {!locked && (
        <SaveBar
          n={n}
          label={t.dub.saveVoices}
          pending={save.isPending}
          error={save.error?.message}
          onDiscard={reset}
          onSave={() => save.mutate({ ...(changes.length ? { voices: Object.fromEntries(changes) } : {}), ...(mainChanged ? { main_voice: main ?? "" } : {}) })}
        />
      )}
    </div>
  );
}

// ---------- captions and the box over the old subtitles ----------
function LookTab({ api, dub, band, setBand, setDirty }: { api: Api; dub: Dub; band: Band; setBand: (b: Band) => void; setDirty: (n: number) => void }) {
  const [size, setSize] = useState(dub.caption_size);
  const [burn, setBurn] = useState(dub.burn);
  const same = (a: Band, b: Band) => (!a && !b) || (!!a && !!b && Math.abs(a.top - b.top) < 1e-4 && Math.abs(a.height - b.height) < 1e-4);
  const n = (size !== dub.caption_size ? 1 : 0) + (burn !== dub.burn ? 1 : 0) + (same(band, dub.band) ? 0 : 1);
  useEffect(() => setDirty(n), [n, setDirty]);
  const reset = () => {
    setSize(dub.caption_size);
    setBurn(dub.burn);
    setBand(dub.band);
  };
  const save = useDubMutation(dub.id, (body: DubEdit) => api.editDub(dub.id, body));
  const pct = (v: number) => Math.round(v * 1000) / 10;
  const setPct = (key: "top" | "height", raw: string) => {
    const v = Number(raw.replace(",", "."));
    if (!Number.isFinite(v)) return;
    const cur = band ?? { top: 0.8, height: 0.12 };
    setBand({ ...cur, [key]: Math.max(0, Math.min(100, v)) / 100 });
  };
  return (
    <div className="space-y-4">
      <Section id="captions" title={t.dub.captions} bodyClassName="grid items-start gap-4 @md:grid-cols-2">
        <label className="grid gap-1">
          <span className="flex items-center justify-between gap-4 text-[13px]">
            {t.dub.burn}
            <Switch checked={burn} onCheckedChange={setBurn} />
          </span>
          <span className="text-xs text-muted-foreground">{t.dub.burnHint}</span>
        </label>
        <Field label={t.dub.captionSize}>
          <Segmented
            label={t.dub.captionSize}
            value={size}
            onChange={setSize}
            options={(["small", "medium", "large"] as const).map((s) => ({ value: s, label: t.dub.sizes[s] }))}
            className="h-10 w-full"
          />
        </Field>
      </Section>
      <Section id="band" title={t.dub.band} bodyClassName="grid gap-4">
        <label className="grid gap-1">
          <span className="flex items-center justify-between gap-4 text-[13px]">
            {t.dub.bandOn}
            <Switch checked={!!band} onCheckedChange={(on) => setBand(on ? (dub.band ?? { top: 0.8, height: 0.12 }) : null)} />
          </span>
          <span className="text-xs text-muted-foreground">{t.dub.bandHint}</span>
        </label>
        {band && (
          <div className="grid gap-4 @md:grid-cols-2">
            <Field label={t.dub.bandTop}>
              <Input type="number" min={0} max={95} step={0.5} value={pct(band.top)} onChange={(e) => setPct("top", e.target.value)} />
            </Field>
            <Field label={t.dub.bandHeight}>
              <Input type="number" min={2} max={40} step={0.5} value={pct(band.height)} onChange={(e) => setPct("height", e.target.value)} />
            </Field>
          </div>
        )}
      </Section>
      {!isBusy(dub) && (
        <SaveBar
          n={n}
          label={t.dub.saveLook}
          pending={save.isPending}
          error={save.error?.message}
          onDiscard={reset}
          onSave={() =>
            save.mutate({
              ...(size !== dub.caption_size ? { caption_size: size } : {}),
              ...(burn !== dub.burn ? { burn } : {}),
              ...(same(band, dub.band) ? {} : { band }),
            })
          }
        />
      )}
    </div>
  );
}

// ---------- parts ----------
type Row = PartDraft & { key: string; startText: string; endText: string };
const toRow = (p: PartDraft | DubPart, k: number): Row => ({ ...p, key: p.id ?? `new-${k}-${Math.random().toString(36).slice(2, 7)}`, startText: clock(p.start, true), endText: clock(p.end, true) });

function PartRow({ api, row, saved, locked, onChange, onRemove, onRender }: {
  api: Api;
  row: Row;
  saved?: DubPart;
  locked: boolean;
  onChange: (r: Row) => void;
  onRemove: () => void;
  onRender?: () => void;
}) {
  const bad = (txt: string) => parseClock(txt) == null;
  const st = saved?.status;
  const changed = saved && (saved.start !== row.start || saved.end !== row.end || saved.format !== row.format || saved.title !== row.title);
  return (
    <li className="grid gap-3 border-b py-3 last:border-b-0 @3xl:grid-cols-[7rem_7rem_11rem_minmax(0,1fr)_auto] @3xl:items-end">
      {(["startText", "endText"] as const).map((k) => (
        <Field key={k} label={k === "startText" ? t.dub.partStart : t.dub.partEnd} hint={bad(row[k]) ? <span className="text-destructive">{t.dub.badTime}</span> : undefined}>
          <Input
            value={row[k]}
            disabled={locked}
            aria-invalid={bad(row[k]) || undefined}
            className="font-mono tabular-nums"
            onChange={(e) => {
              const v = parseClock(e.target.value);
              onChange({ ...row, [k]: e.target.value, ...(v != null ? { [k === "startText" ? "start" : "end"]: v } : {}) });
            }}
          />
        </Field>
      ))}
      <Field label={t.dub.format}>
        <Choice value={row.format} onChange={(v) => onChange({ ...row, format: v as PartFormat })} options={(["tall", "wide"] as const).map((f): [string, string] => [f, t.dub.formats[f]])} />
      </Field>
      <Field label={t.dub.partTitle}>
        <Input value={row.title} disabled={locked || row.format !== "tall"} maxLength={80} onChange={(e) => onChange({ ...row, title: e.target.value })} />
      </Field>
      <div className="flex flex-wrap items-center gap-2 @3xl:justify-end">
        <span className="font-mono text-xs text-muted-foreground tabular-nums">{clock(Math.max(0, row.end - row.start))}</span>
        {!saved ? (
          <span className="text-xs text-amber">{t.dub.partsDraft}</span>
        ) : changed ? (
          <span className="text-xs text-amber">{t.dub.partsDraft}</span>
        ) : st === "done" && saved.url ? (
          <a href={api.media(saved.url)!} download className="inline-flex items-center gap-1 text-sm text-cyan hover:text-cyan-hover">
            <Download className="size-4" />
            {t.dub.download}
            {saved.mb != null && <span className="text-xs text-muted-foreground">({t.dub.sizeMb(saved.mb)})</span>}
          </a>
        ) : (
          <span className={cn("text-xs", st === "failed" ? "text-destructive" : "text-muted-foreground")} title={saved.error ?? undefined}>
            {st ? t.dub.partStatus[st] : t.dub.partNew}
            {st === "running" && saved.pct != null && ` ${Math.round(saved.pct)} %`}
          </span>
        )}
        {onRender && saved && !changed && st !== "running" && st !== "queued" && (
          <Button variant="outline" size="sm" onClick={onRender} disabled={locked}>
            <Scissors />
            {t.dub.renderOne}
          </Button>
        )}
        <Button variant="ghost" size="icon-sm" onClick={onRemove} disabled={locked} aria-label={t.dub.removePart} title={t.dub.removePart}>
          <X />
        </Button>
      </div>
      {st === "running" && <Bar pct={saved?.pct ?? 0} label={t.dub.partStatus.running} className="@3xl:col-span-5" />}
      {st === "failed" && saved?.error && <p className="text-xs break-words text-destructive @3xl:col-span-5">{saved.error}</p>}
    </li>
  );
}

function PartsTab({ api, dub, video, setDirty }: { api: Api; dub: Dub; video: RefObject<HTMLVideoElement | null>; setDirty: (n: number) => void }) {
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
  const after = (d: Dub) => {
    qc.setQueryData(["dub", dub.id], d);
    setRows(null);
  };
  const clean = (list: Row[]): PartDraft[] => list.map(({ id, start, end, format, title }) => ({ ...(id ? { id } : {}), start, end, format, title }));
  const save = useMutation({ mutationFn: () => api.saveParts(dub.id, clean(shown)), onSuccess: after });
  const saveAndRender = useMutation({
    mutationFn: async () => {
      const d = rows ? await api.saveParts(dub.id, clean(rows)) : dub;
      const todo = d.parts.filter((p) => p.status !== "done").map((p) => p.id);
      return api.renderParts(dub.id, todo.length ? todo : undefined);
    },
    onSuccess: after,
  });
  const renderOne = useMutation({ mutationFn: (pid: string) => api.renderParts(dub.id, [pid]), onSuccess: (d) => qc.setQueryData(["dub", dub.id], d) });
  const split = useMutation({
    mutationFn: () => api.splitParts(dub.id, Number(every) || 75, format),
    onSuccess: (r) => setRows(r.parts.map(toRow)),
  });
  const suggest = useMutation({
    mutationFn: () => api.suggestParts(dub.id, { n: Number(count) || 6, lo: Number(lo) || 62, hi: Number(hi) || 90, format }),
    onSuccess: (r) => setRows(r.parts.map(toRow)),
  });
  const ready = dub.status === "done" && !dub.stale;
  const locked = isBusy(dub);
  const edit = (k: number, r: Row | null) => {
    const next = [...shown];
    if (r) next[k] = r;
    else next.splice(k, 1);
    setRows(next);
  };
  const add = () => {
    const at = video.current?.currentTime ?? 0;
    const last = shown.at(-1)?.end ?? 0;
    const start = at > 0 ? at : last;
    const end = Math.min(start + 75, dub.length ?? start + 75);
    setRows([...shown, toRow({ start, end, format, title: "" }, shown.length)]);
  };
  const error = save.error || saveAndRender.error || renderOne.error || split.error || suggest.error;
  const badRow = shown.some((r) => parseClock(r.startText) == null || parseClock(r.endText) == null || r.end <= r.start);
  if (!ready) return <p className="py-8 text-center text-sm text-muted-foreground">{t.dub.partsNeedFilm}</p>;
  return (
    <div className="@container space-y-4">
      <p className="text-sm text-muted-foreground">{t.dub.partsHint}</p>
      <Section id="make-parts" title={t.dub.parts} bodyClassName="grid gap-4">
        <div className="flex flex-wrap items-end gap-3">
          <Field label={t.dub.format}>
            <Segmented label={t.dub.format} value={format} onChange={setFormat} options={(["tall", "wide"] as const).map((f) => ({ value: f, label: t.dub.formats[f] }))} className="h-10" />
          </Field>
          <Field label={t.dub.splitEvery}>
            <Input type="number" min={10} max={900} value={every} onChange={(e) => setEvery(e.target.value)} className="w-24" />
          </Field>
          <Button variant="outline" onClick={() => split.mutate()} disabled={locked || split.isPending}>
            {split.isPending ? <Loader2 className="animate-spin" /> : <Scissors />}
            {t.dub.split}
          </Button>
        </div>
        <div className="flex flex-wrap items-end gap-3">
          <Field label={t.dub.suggestCount}>
            <Input type="number" min={1} max={20} value={count} onChange={(e) => setCount(e.target.value)} className="w-20" />
          </Field>
          <Field label={t.dub.suggestLength}>
            <div className="flex items-center gap-1.5">
              <Input type="number" min={10} value={lo} onChange={(e) => setLo(e.target.value)} className="w-20" aria-label={`${t.dub.suggestLength} min`} />
              <span aria-hidden>–</span>
              <Input type="number" min={15} value={hi} onChange={(e) => setHi(e.target.value)} className="w-20" aria-label={`${t.dub.suggestLength} max`} />
            </div>
          </Field>
          <Button variant="outline" onClick={() => suggest.mutate()} disabled={locked || suggest.isPending}>
            {suggest.isPending ? <Loader2 className="animate-spin" /> : <Sparkles />}
            {t.dub.suggest}
          </Button>
        </div>
      </Section>
      {shown.length > 0 && (
        <ul className="rounded-lg border bg-panel px-4">
          {shown.map((r, k) => (
            <PartRow
              key={r.key}
              api={api}
              row={r}
              saved={r.id ? savedById.get(r.id) : undefined}
              locked={locked}
              onChange={(next) => edit(k, next)}
              onRemove={() => edit(k, null)}
              onRender={!rows && r.id ? () => renderOne.mutate(r.id!) : undefined}
            />
          ))}
        </ul>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="outline" onClick={add} disabled={locked}>
          <Plus />
          {t.dub.addPart}
        </Button>
        {rows && (
          <>
            <Button variant="outline" onClick={() => save.mutate()} disabled={locked || badRow || save.isPending}>
              {save.isPending && <Loader2 className="animate-spin" />}
              {t.dub.saveParts}
            </Button>
            <Button variant="ghost" onClick={() => setRows(null)}>
              {t.dub.discard}
            </Button>
          </>
        )}
        {shown.length > 0 && (
          <Button onClick={() => saveAndRender.mutate()} disabled={locked || badRow || saveAndRender.isPending}>
            {saveAndRender.isPending ? <Loader2 className="animate-spin" /> : <Scissors />}
            {t.dub.renderParts}
          </Button>
        )}
      </div>
      {error && <p role="alert" className="text-sm text-destructive">{error.message}</p>}
    </div>
  );
}

function LogTab({ dub }: { dub: Dub }) {
  if (!dub.log.length) return <p className="py-8 text-center text-sm text-muted-foreground">{t.dub.noLog}</p>;
  return (
    <ol className="space-y-1.5 rounded-lg border bg-panel p-4">
      {[...dub.log].reverse().map((l, k) => (
        <li key={k} className="grid grid-cols-[5rem_minmax(0,1fr)] gap-3 text-[13px]">
          <span className="font-mono text-xs text-muted-foreground tabular-nums">{t.clock(l.at)}</span>
          <span className="break-words">{l.text}</span>
        </li>
      ))}
    </ol>
  );
}

/** One dub: the film, where the dub stands, then the French lines, voices, captions, parts and log. */
export default function DubPage() {
  const api = useApi()!;
  const id = Number(useParams().id);
  const q = useQuery({
    queryKey: ["dub", id],
    queryFn: () => api.dub(id),
    refetchInterval: (query) => (query.state.data && isBusy(query.state.data) ? 2_000 : 15_000),
  });
  const [tab, setTab] = useState<Tab>("lines");
  const [dirty, setDirtyMap] = useState<Record<string, number>>({});
  const setDirtyFor = useMemo(() => {
    const make = (k: Tab) => (n: number) => setDirtyMap((d) => (d[k] === n ? d : { ...d, [k]: n }));
    return Object.fromEntries(TABS.map((k) => [k, make(k)])) as Record<Tab, (n: number) => void>;
  }, []);
  const guard = useUnsavedGuard(Object.values(dirty).some((n) => n > 0));
  const video = useRef<HTMLVideoElement>(null);
  const [band, setBand] = useState<Band | undefined>(undefined);
  const dub = q.data;
  useEffect(() => {
    if (dub && band === undefined) setBand(dub.band);
  }, [dub, band]);
  const seek = (at: number) => {
    const v = video.current;
    if (!v) return;
    v.currentTime = at;
    void v.play().catch(() => {});
  };
  return (
    <>
      <TopBar>
        <Link to="/dubs" aria-label={t.dub.back} title={t.dub.back} className="-ml-2 flex size-9 shrink-0 items-center justify-center rounded-md text-muted-foreground hover:bg-raised hover:text-foreground">
          <ArrowLeft className="size-5" />
        </Link>
        <PageTitle title={dub?.title}>{dub?.title || dub?.source.title || t.nav.dubs}</PageTitle>
        {dub && <DubStatusLabel dub={dub} className="ml-auto" />}
      </TopBar>
      <div className="space-y-5 p-6">
        {q.error && <p role="alert" className="text-sm text-destructive">{q.error.message}</p>}
        {q.isLoading && <Skeleton className="aspect-video w-full max-w-3xl rounded-lg" />}
        {dub && (
          <>
            <KeysNotice api={api} />
            <DubSource dub={dub} />
            <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_24rem]">
              <Player api={api} dub={dub} video={video} band={tab === "look" ? (band ?? null) : null} />
              <Status api={api} dub={dub} />
            </div>
            <Segmented tabs label={t.nav.dubs} value={tab} onChange={setTab} options={TABS.map((k) => ({ value: k, label: <>{t.dub.tabs[k]}{(dirty[k] ?? 0) > 0 && <span aria-hidden className="size-2 rounded-full bg-amber" />}</> }))} className="h-10 max-w-full" />
            <div role="tabpanel">
              {/* Every tab stays mounted, so its unsaved changes survive a switch of tab. */}
              <div hidden={tab !== "lines"}>
                <LinesTab api={api} dub={dub} onSeek={seek} setDirty={setDirtyFor.lines} />
              </div>
              <div hidden={tab !== "voices"}>{tab === "voices" || dirty.voices ? <VoicesTab api={api} dub={dub} setDirty={setDirtyFor.voices} /> : null}</div>
              <div hidden={tab !== "look"}>
                <LookTab api={api} dub={dub} band={band ?? null} setBand={setBand} setDirty={setDirtyFor.look} />
              </div>
              <div hidden={tab !== "parts"}>
                <PartsTab api={api} dub={dub} video={video} setDirty={setDirtyFor.parts} />
              </div>
              <div hidden={tab !== "log"}>
                <LogTab dub={dub} />
              </div>
            </div>
          </>
        )}
      </div>
      {guard}
    </>
  );
}
