import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, Eye, Loader2, Plus, RotateCcw, Sparkles, Square, Trash2, Upload, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ChangeEvent } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { Choice, Field } from "@/components/form";
import { Section } from "@/components/section";
import { LedLabel, PageTitle, TopBar, type ProjectStatus } from "@/components/studio";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { useApi, type Api, type OptimizeJob, type OptimizeOptions, type OptimizeStatus, type OptimizeText } from "@/lib/api";
import { clock } from "@/lib/timecode";
import { cn } from "@/lib/utils";
import { t, useLang } from "@/i18n";

const IMAGE_FIELDS = [
  "mirrorFlip", "blurEdges", "colorBoost", "filmNoise", "randomTilt", "vignette", "strobeBar", "randomCrop",
  "halfSplitSpeed", "rgbShift", "glitchSlices", "lumaSharpen", "lensDistort", "pixelate", "scanLines", "hueShift",
  "subtleZoom", "colorJitter", "randomEraseShuffle",
];
const AUDIO_FIELDS = [
  "audioLowpass", "audioHighpass", "audioBassBoost", "audioReverb", "muteOriginal", "audioChorus",
  "audioNormalize", "spectrogramDistort", "silentPadding",
];
const ANTI_FIELDS = [
  "stripMetadata", "randomTrimEdges", "tweakResolution", "changeFPS", "reEncodeCodec", "gopRandomize",
  "invisibleBorder", "temporalShift", "geqPerFrameNoise", "allowUpscale", "ensureMinDuration",
];
const PLATFORM_FIELDS = [
  "tiktokDCTScramble", "tiktokPixelShift", "tiktokFormantShift", "tiktokStereoDelay", "tiktokMicroSpeedramp",
  "tiktokGrainTexture", "ytWaveformMorph", "ytColorChannelSwap", "ytSceneReAnchor", "ytSubHarmonicInject",
  "ytFrameBlend", "ytAudioPhaseInvert", "fbAudibleMagicDesync", "fbLuminanceGradient", "fbCrossPlatformSig",
  "fbHarmonicDistort", "fbEdgeReshape", "fbAudioMicroStutter", "igCNNEmbedShift", "igTemporalShuffle",
  "igAudioSilkScrub", "igMotionTexture", "igOriginalitySpoofing", "igColorEmbedBreak",
];

const optLed = (s: OptimizeStatus): ProjectStatus =>
  s === "draft" || s === "stopped" ? "queued" : s;
const isBusy = (j: OptimizeJob) => j.status === "queued" || j.status === "running";

function fmtSize(n?: number | null): string {
  if (!n) return "";
  return n > 1024 * 1024 ? `${(n / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`;
}

function sourceBits(j: OptimizeJob): string {
  const s = j.source;
  const bits: string[] = [];
  if (s?.width && s?.height) bits.push(`${s.width}×${s.height}`);
  if (s?.duration) bits.push(clock(s.duration));
  if (s?.fps) bits.push(`${Math.round(s.fps)} fps`);
  if (s?.has_audio === false) bits.push(t.optimize.noSound);
  if (!s && j.link) bits.push(t.optimize.sourcePending);
  return bits.join(" · ");
}

function JobStatus({ job }: { job: OptimizeJob }) {
  return <LedLabel status={optLed(job.status)}>{t.optimize.statuses[job.status] ?? job.status}</LedLabel>;
}

function Range({
  label, value, min, max, step, onChange, format,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  onChange: (v: number) => void;
  format?: (v: number) => string;
}) {
  return (
    <label className="grid gap-1.5 text-xs text-muted-foreground">
      <span className="flex items-center justify-between gap-2">
        <span>{label}</span>
        <span className="font-mono tabular-nums text-foreground">{format ? format(value) : value}</span>
      </span>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
        className="w-full accent-cyan"
        aria-label={label}
      />
    </label>
  );
}

function ToggleGrid({
  fields, options, set,
}: {
  fields: string[];
  options: OptimizeOptions;
  set: (key: string, value: unknown) => void;
}) {
  return (
    <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
      {fields.map((k) => (
        <label key={k} className="flex items-center gap-2.5 rounded-lg border border-hairline bg-raised/40 px-3 py-2 text-[13px]">
          <Switch size="sm" checked={!!options[k]} onCheckedChange={(v) => set(k, v)} />
          <span>{t.optimize.fields[k] ?? k}</span>
        </label>
      ))}
    </div>
  );
}

function EnumField({ options, set, name }: { options: OptimizeOptions; set: (k: string, v: unknown) => void; name: string }) {
  const values = (t.optimize.enums as Record<string, Record<string, string>>)[name] ?? {};
  return (
    <Field label={t.optimize.fields[name] ?? name}>
      <Choice
        value={String(options[name] ?? Object.keys(values)[0] ?? "")}
        onChange={(v) => set(name, v)}
        options={Object.entries(values)}
        className="w-full"
        label={t.optimize.fields[name] ?? name}
      />
    </Field>
  );
}

function LogoEditor({
  api, options, set, logoUrl, onLogoUrl, uploaded,
}: {
  api: Api;
  options: OptimizeOptions;
  set: (key: string, value: unknown) => void;
  logoUrl: string | null;
  onLogoUrl: (url: string | null) => void;
  uploaded: (name: string) => void;
}) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [error, setError] = useState<string | null>(null);
  const upload = useMutation({
    mutationFn: (file: File) => api.uploadOptimizeLogo(file),
    onSuccess: (r) => {
      onLogoUrl(r.url);
      uploaded(r.name);
      set("logo", { logo_id: r.id, x_frac: 0.85, y_frac: 0.85, w_frac: 0.1, opacity: 1 });
      setError(null);
    },
    onError: (e: Error) => setError(e.message),
  });
  const logo = options.logo as { logo_id: string; x_frac: number; y_frac: number; w_frac: number; opacity: number } | null;
  const pick = (e: ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0];
    e.target.value = "";
    if (f) upload.mutate(f);
  };
  return (
    <div className="grid gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <input ref={fileRef} type="file" accept="image/png,image/jpeg,image/webp" className="hidden" onChange={pick} />
        <Button type="button" variant="outline" size="sm" onClick={() => fileRef.current?.click()} disabled={upload.isPending}>
          {upload.isPending ? <Loader2 className="animate-spin" /> : <Upload />}
          {logo ? t.optimize.logo.replace : t.optimize.logo.upload}
        </Button>
        {logo && (
          <>
            <label className="flex items-center gap-2 text-[13px]">
              <Switch size="sm" checked onCheckedChange={(v) => (v ? undefined : set("logo", null))} />
              {t.optimize.logo.enabled}
            </label>
            <Button type="button" variant="ghost" size="sm" onClick={() => { set("logo", null); onLogoUrl(null); }}>
              <X />
              {t.optimize.logo.remove}
            </Button>
          </>
        )}
        <span className="text-xs text-muted-foreground">{t.optimize.logo.hint}</span>
      </div>
      {error && <p role="alert" className="text-xs text-destructive">{error}</p>}
      {logo && (
        <div className="grid gap-3 sm:grid-cols-2">
          {logoUrl && (
            <div className="flex items-center justify-center rounded-lg border bg-black/30 p-2 sm:col-span-2">
              <img src={logoUrl} alt="Logo" className="max-h-16 max-w-full object-contain" />
            </div>
          )}
          <div className="sm:col-span-2">
            <p className="mb-1.5 text-xs text-muted-foreground">{t.optimize.logo.position}</p>
            <div className="flex flex-wrap gap-1.5">
              {([
                ["tl", t.optimize.logo.topLeft, 0.06, 0.06],
                ["tr", t.optimize.logo.topRight, 0.84, 0.06],
                ["bl", t.optimize.logo.bottomLeft, 0.06, 0.84],
                ["br", t.optimize.logo.bottomRight, 0.84, 0.84],
              ] as const).map(([key, label, x, y]) => (
                <Button key={key} type="button" variant="outline" size="xs"
                  onClick={() => set("logo", { ...logo, x_frac: x, y_frac: y })}>
                  {label}
                </Button>
              ))}
            </div>
          </div>
          <Range label={t.optimize.logo.x} value={logo.x_frac} min={0} max={1} step={0.01}
            format={(v) => `${Math.round(v * 100)}%`} onChange={(v) => set("logo", { ...logo, x_frac: v })} />
          <Range label={t.optimize.logo.y} value={logo.y_frac} min={0} max={1} step={0.01}
            format={(v) => `${Math.round(v * 100)}%`} onChange={(v) => set("logo", { ...logo, y_frac: v })} />
          <Range label={t.optimize.logo.size} value={logo.w_frac} min={0.02} max={0.5} step={0.01}
            format={(v) => `${Math.round(v * 100)}%`} onChange={(v) => set("logo", { ...logo, w_frac: v })} />
          <Range label={t.optimize.logo.opacity} value={logo.opacity} min={0.05} max={1} step={0.05}
            format={(v) => `${Math.round(v * 100)}%`} onChange={(v) => set("logo", { ...logo, opacity: v })} />
        </div>
      )}
    </div>
  );
}

function TextLayers({ list, onChange }: { list: OptimizeText[]; onChange: (next: OptimizeText[]) => void }) {
  const add = () => onChange([...list, {
    text: "", x_frac: 0.5, y_frac: 0.85, size: 32, color: "#ffffff", opacity: 1,
    outline: true, outline_color: "#000000", shadow: false, bg_color: "",
  }]);
  const patch = (i: number, p: Partial<OptimizeText>) => onChange(list.map((x, idx) => (idx === i ? { ...x, ...p } : x)));
  return (
    <div className="grid gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <Button type="button" variant="outline" size="sm" onClick={add}><Plus />{t.optimize.text.add}</Button>
        <span className="text-xs text-muted-foreground">{t.optimize.text.empty}</span>
      </div>
      {list.map((layer, i) => (
        <div key={i} className="grid gap-3 rounded-lg border bg-raised/30 p-3">
          <div className="flex items-start gap-2">
            <Textarea rows={2} value={layer.text} placeholder={t.optimize.text.placeholder}
              onChange={(e) => patch(i, { text: e.target.value })} className="min-h-12 flex-1" />
            <Button type="button" variant="ghost" size="icon-sm" onClick={() => onChange(list.filter((_, idx) => idx !== i))}
              aria-label={t.optimize.text.remove}>
              <Trash2 />
            </Button>
          </div>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Field label={t.optimize.text.size}>
              <Input type="number" min={8} max={200} value={layer.size}
                onChange={(e) => patch(i, { size: Number(e.target.value) || 32 })} />
            </Field>
            <Field label={t.optimize.text.color}>
              <input type="color" value={layer.color} onChange={(e) => patch(i, { color: e.target.value })}
                className="h-8 w-full rounded-md border border-input bg-background px-1" aria-label={t.optimize.text.color} />
            </Field>
            <Range label={t.optimize.text.opacity} value={layer.opacity} min={0} max={1} step={0.05}
              format={(v) => `${Math.round(v * 100)}%`} onChange={(v) => patch(i, { opacity: v })} />
            <div className="flex flex-wrap items-end gap-x-4 gap-y-2">
              <label className="flex items-center gap-2 text-xs">
                <Switch size="sm" checked={layer.outline} onCheckedChange={(v) => patch(i, { outline: v })} />
                {t.optimize.text.outline}
              </label>
              <label className="flex items-center gap-2 text-xs">
                <Switch size="sm" checked={layer.shadow} onCheckedChange={(v) => patch(i, { shadow: v })} />
                {t.optimize.text.shadow}
              </label>
            </div>
            <Range label={t.optimize.text.x} value={layer.x_frac} min={0} max={1} step={0.01}
              format={(v) => `${Math.round(v * 100)}%`} onChange={(v) => patch(i, { x_frac: v })} />
            <Range label={t.optimize.text.y} value={layer.y_frac} min={0} max={1} step={0.01}
              format={(v) => `${Math.round(v * 100)}%`} onChange={(v) => patch(i, { y_frac: v })} />
          </div>
        </div>
      ))}
    </div>
  );
}

function JobCard({
  api, job, onStop, onRetry, onDelete, stopping, retrying,
}: {
  api: NonNullable<ReturnType<typeof useApi>>;
  job: OptimizeJob;
  onStop: (id: number) => void;
  onRetry: (job: OptimizeJob) => void;
  onDelete: (job: OptimizeJob) => void;
  stopping: boolean;
  retrying: boolean;
}) {
  const busy = isBusy(job);
  const src = api.media(job.urls.source);
  const out = api.media(job.urls.output);
  const prev = api.media(job.urls.preview);
  return (
    <div className="grid gap-3 rounded-lg border bg-panel p-4">
      <div className="flex flex-wrap items-start gap-3">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <p className="truncate font-medium">{job.title || job.source?.title || job.link || `#${job.id}`}</p>
            <Badge variant="outline">{t.optimize.steps[job.step] ?? job.step}</Badge>
            {job.preset && <Badge variant="secondary">{job.preset}</Badge>}
          </div>
          <p className="mt-1 text-xs text-muted-foreground">{sourceBits(job)}</p>
        </div>
        <JobStatus job={job} />
      </div>
      {(busy || job.status === "failed") && (
        <div className="grid gap-1.5">
          {busy && (
            <div role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(job.pct)}
              className="h-1.5 w-full overflow-hidden rounded-full bg-lift">
              <div className="h-full rounded-full bg-cyan transition-[width] duration-300" style={{ width: `${job.pct}%` }} />
            </div>
          )}
          <p className={cn("text-xs", job.status === "failed" ? "text-destructive" : "text-muted-foreground")}>
            {job.status === "failed" ? job.error || job.message : `${t.optimize.steps[job.step] ?? job.step} · ${job.message ?? ""}`}
          </p>
        </div>
      )}
      {(job.output || job.urls.output || prev) && (
        <div className="grid gap-3 sm:grid-cols-2">
          {src && (
            <div className="grid gap-1">
              <p className="text-xs text-muted-foreground">{t.optimize.original}</p>
              <video src={src} controls preload="metadata" className="w-full rounded-md bg-black" />
            </div>
          )}
          {out ? (
            <div className="grid gap-1">
              <p className="text-xs text-muted-foreground">{t.optimize.output}</p>
              <video src={out} controls preload="metadata" className="w-full rounded-md bg-black" />
            </div>
          ) : prev ? (
            <div className="grid gap-1">
              <p className="text-xs text-muted-foreground">{t.optimize.previewLabel}</p>
              <video src={prev} controls preload="metadata" className="w-full rounded-md bg-black" />
            </div>
          ) : null}
        </div>
      )}
      {job.output && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
          {job.output.width && job.output.height && <span>{job.output.width}×{job.output.height}</span>}
          {job.output.duration ? <span>{clock(job.output.duration)}</span> : null}
          {job.output.size ? <span>{fmtSize(job.output.size)}</span> : null}
          {job.filters.length > 0 && <span>{t.optimize.filtersUsed(job.filters.length)}</span>}
          {job.seed != null && <span>{t.optimize.seed(job.seed)}</span>}
          {job.audio_dropped && <span className="text-amber">{t.optimize.audioDropped}</span>}
        </div>
      )}
      {job.warnings.length > 0 && (
        <p className="text-xs text-amber">{t.optimize.warnings}: {job.warnings.join(" · ")}</p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        {busy && (
          <Button type="button" variant="outline" size="sm" onClick={() => onStop(job.id)} disabled={stopping}>
            {stopping ? <Loader2 className="animate-spin" /> : <Square />}
            {t.optimize.stop}
          </Button>
        )}
        {!busy && job.status !== "draft" && (
          <Button type="button" variant="outline" size="sm" onClick={() => onRetry(job)} disabled={retrying}>
            {retrying ? <Loader2 className="animate-spin" /> : <RotateCcw />}
            {t.optimize.retry}
          </Button>
        )}
        {out && (
          <a href={out} download={job.download_name}
            className="inline-flex h-8 items-center gap-1.5 rounded-md px-2 text-xs font-semibold text-cyan hover:bg-raised">
            <Download className="size-3.5" />
            {t.optimize.download}
          </a>
        )}
        {!busy && (
          <Button type="button" variant="ghost" size="sm" onClick={() => onDelete(job)}>
            <Trash2 />
            {t.optimize.delete}
          </Button>
        )}
      </div>
    </div>
  );
}

export default function OptimizePage() {
  useLang();
  const api = useApi()!;
  const qc = useQueryClient();
  const navigate = useNavigate();
  const { id } = useParams();
  const jobsQ = useQuery({
    queryKey: ["optimize"],
    queryFn: () => api.optimizeJobs(),
    refetchInterval: (q) => (q.state.data?.some(isBusy) ? 2_000 : 15_000),
  });
  const presetsQ = useQuery({ queryKey: ["optimize-presets"], queryFn: () => api.optimizePresets(), staleTime: Infinity });
  const pickedQ = useQuery({ queryKey: ["picked"], queryFn: () => api.picked(), staleTime: 60_000 });
  const jobs = jobsQ.data ?? [];
  const sources = useMemo(() => jobs.filter((j) => j.source || j.link), [jobs]);
  const queuedJobs = useMemo(() => jobs.filter((j) => j.status !== "draft"), [jobs]);
  const [options, setOptions] = useState<OptimizeOptions>({});
  const [platformId, setPlatformId] = useState("");
  const [level, setLevel] = useState("");
  const [quickId, setQuickId] = useState("");
  const [selected, setSelected] = useState<number[]>([]);
  const [link, setLink] = useState("");
  const [pickedId, setPickedId] = useState("");
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [logoUrl, setLogoUrl] = useState<string | null>(null);
  const [logoName, setLogoName] = useState("");
  const [deleting, setDeleting] = useState<OptimizeJob | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const loadedId = useRef<number | null>(null);
  const autoSelected = useRef(false);
  const presets = presetsQ.data;

  useEffect(() => {
    if (presets && Object.keys(options).length === 0) {
      setOptions({ ...presets.presets[presets.default_preset] });
      setPlatformId("tiktok");
      setLevel("medium");
    }
  }, [presets, options]);

  useEffect(() => {
    if (!id) {
      loadedId.current = null;
      return;
    }
    const j = jobs.find((x) => x.id === Number(id));
    if (!j || loadedId.current === j.id) return;
    loadedId.current = j.id;
    setSelected([j.id]);
    if (j.options && Object.keys(j.options).length) setOptions({ ...j.options });
    setPreviewUrl(j.urls.preview ?? null);
    setLogoUrl(j.logo_url);
    setPlatformId(j.platform || "");
    setLevel(j.preset?.split("-").pop() || "");
    setQuickId("");
  }, [id, jobs]);

  useEffect(() => {
    if (autoSelected.current || id || selected.length || !sources.length) return;
    autoSelected.current = true;
    const first = sources.find((j) => j.status === "draft") ?? sources[0];
    if (first) setSelected([first.id]);
  }, [id, selected.length, sources]);

  const invalidate = () => qc.invalidateQueries({ queryKey: ["optimize"] });
  const addLink = useMutation({
    mutationFn: (links: string[]) => api.createOptimize({ links, options, run: false }),
    onSuccess: (r) => {
      const ids = r.jobs.map((j) => j.id);
      setSelected(ids);
      setLink("");
      invalidate();
      if (ids.length) navigate(`/optimize/${ids[0]}`);
    },
  });
  const upload = useMutation({
    mutationFn: (files: File[]) => api.uploadOptimize(files, options, false),
    onSuccess: (r) => {
      const ids = r.jobs.map((j) => j.id);
      setSelected(ids);
      invalidate();
      if (ids.length) navigate(`/optimize/${ids[0]}`);
    },
  });
  const addPicked = useMutation({
    mutationFn: (ids: string[]) => api.createOptimize({ clip_ids: ids, options, run: false }),
    onSuccess: (r) => {
      const ids = r.jobs.map((j) => j.id);
      setSelected(ids);
      setPickedId("");
      invalidate();
      if (ids.length) navigate(`/optimize/${ids[0]}`);
    },
  });
  const preview = useMutation({
    mutationFn: () => api.previewOptimize(selected[0], options),
    onSuccess: (r) => {
      setPreviewUrl(r.preview.url);
      invalidate();
    },
  });
  const apply = useMutation({
    mutationFn: async () => {
      if (selected.length === 1) return { jobs: [await api.runOptimize(selected[0], options)] };
      return api.bulkOptimize(selected, options);
    },
    onSuccess: invalidate,
  });
  const stopJob = useMutation({ mutationFn: (jid: number) => api.stopOptimize(jid), onSuccess: invalidate });
  const retryJob = useMutation({
    mutationFn: (job: OptimizeJob) => api.runOptimize(job.id, job.options),
    onSuccess: invalidate,
  });
  const deleteJob = useMutation({
    mutationFn: (jid: number) => api.deleteOptimize(jid),
    onSuccess: (_, jid) => {
      setSelected((s) => s.filter((x) => x !== jid));
      setDeleting(null);
      invalidate();
    },
  });

  const set = (key: string, value: unknown) => {
    setOptions((o) => ({ ...o, [key]: value }));
    setPreviewUrl(null);
  };
  const applyPlatform = (cardId: string, presetId: string, levelId: string) => {
    if (!presets) return;
    const p = presets.presets[presetId];
    if (!p) return;
    setOptions({ ...p });
    setPlatformId(cardId);
    setLevel(levelId);
    setQuickId("");
    setPreviewUrl(null);
  };
  const applyQuick = (qid: string, presetId: string) => {
    if (!presets) return;
    const p = presets.presets[presetId];
    if (!p) return;
    setOptions({ ...p });
    setPlatformId("");
    setLevel("");
    setQuickId(qid);
    setPreviewUrl(null);
  };
  const toggle = (jid: number) => {
    setSelected((s) => (s.includes(jid) ? s.filter((x) => x !== jid) : [...s, jid]));
    setPreviewUrl(null);
  };
  const onFiles = (e: ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files ?? []);
    e.target.value = "";
    if (files.length) upload.mutate(files);
  };
  const selectedJobs = jobs.filter((j) => selected.includes(j.id));
  const busySelected = selectedJobs.some(isBusy);
  const firstSelected = selectedJobs[0];
  const shownPreview = previewUrl ?? firstSelected?.urls.preview ?? null;
  const activeCount = Object.entries(options).filter(([k, v]) => {
    if (k === "logo" || k === "text_wm" || k === "customName" || k === "platform") return false;
    if (typeof v === "boolean") return v;
    if (typeof v === "number") return v !== 0 && v !== 1;
    return false;
  }).length;
  const error = preview.error || apply.error || upload.error || addLink.error || stopJob.error || retryJob.error
    || deleteJob.error || addPicked.error;

  return (
    <>
      <TopBar>
        <PageTitle>{t.nav.optimize}</PageTitle>
        <span className="ml-auto text-xs text-muted-foreground">{t.optimize.selected(selected.length)}</span>
      </TopBar>
      <div className="max-w-[1500px] space-y-5 p-6">
        <p className="text-sm text-muted-foreground">{t.optimize.hint}</p>
        {presetsQ.error && <p role="alert" className="text-sm text-destructive">{presetsQ.error.message}</p>}
        {error && <p role="alert" className="text-sm text-destructive">{error.message}</p>}

        <Section id="sources" title={t.optimize.sources} aside={`${sources.length}`} bodyClassName="grid gap-4">
          <p className="text-xs text-muted-foreground">{t.optimize.sourcesHint}</p>
          <div className="flex flex-wrap items-start gap-2">
            <input ref={fileRef} type="file" accept="video/*" multiple className="hidden" onChange={onFiles} />
            <Button type="button" variant="outline" onClick={() => fileRef.current?.click()} disabled={upload.isPending}>
              {upload.isPending ? <Loader2 className="animate-spin" /> : <Upload />}
              {upload.isPending ? t.optimize.uploading : t.optimize.addFiles}
            </Button>
            <Textarea value={link} onChange={(e) => setLink(e.target.value)} rows={1}
              placeholder={t.optimize.linkPlaceholder} className="min-h-9 w-full max-w-md flex-1" />
            <Button type="button" variant="outline"
              onClick={() => addLink.mutate(link.split(/\n+/).map((s) => s.trim()).filter(Boolean))}
              disabled={!link.trim() || addLink.isPending}>
              {addLink.isPending ? <Loader2 className="animate-spin" /> : <Plus />}
              {t.optimize.addLink}
            </Button>
          </div>
          {!!pickedQ.data?.videos.length && (
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs text-muted-foreground">{t.optimize.fromPicked}</span>
              <Choice value={pickedId} onChange={setPickedId}
                options={pickedQ.data.videos.map((v) => [v.id, v.title || v.id] as [string, string])}
                className="w-full max-w-md" label={t.optimize.fromPicked} />
              <Button type="button" variant="outline" size="sm" disabled={!pickedId || addPicked.isPending}
                onClick={() => pickedId && addPicked.mutate([pickedId])}>
                {addPicked.isPending ? <Loader2 className="animate-spin" /> : <Plus />}
                {t.optimize.addPicked}
              </Button>
            </div>
          )}
          {jobsQ.isLoading && <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
            {Array.from({ length: 3 }, (_, i) => <Skeleton key={i} className="h-24 rounded-lg" />)}
          </div>}
          {!jobsQ.isLoading && sources.length === 0 && <p className="py-6 text-center text-sm text-muted-foreground">{t.optimize.noSources}</p>}
          {sources.length > 0 && (
            <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
              {sources.map((j) => (
                <div key={j.id} className={cn("rounded-lg border p-3 transition-colors", selected.includes(j.id) ? "border-cyan bg-cyan/5" : "bg-raised/30")}>
                  <label className="flex cursor-pointer items-start gap-2.5">
                    <input type="checkbox" checked={selected.includes(j.id)} onChange={() => toggle(j.id)}
                      className="mt-0.5 size-4 shrink-0 accent-cyan" aria-label={j.title || j.link || `#${j.id}`} />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-[13px] font-medium">{j.title || j.source?.title || j.link || `#${j.id}`}</span>
                      <span className="mt-0.5 block truncate text-xs text-muted-foreground">{sourceBits(j)}</span>
                    </span>
                  </label>
                  <div className="mt-2 flex items-center justify-between gap-2">
                    <JobStatus job={j} />
                    <Link to={`/optimize/${j.id}`} className="text-xs text-cyan underline underline-offset-2 hover:text-cyan-hover">
                      {t.optimize.workbench}
                    </Link>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Section>

        <Section id="workbench" title={t.optimize.workbench} aside={t.optimize.optionsActive(activeCount)} bodyClassName="grid gap-5">
          <div className="grid gap-2">
            <h3 className="text-xs font-semibold tracking-[0.06em] text-muted-foreground uppercase">{t.optimize.platform}</h3>
            <p className="text-xs text-muted-foreground">{t.optimize.platformHint}</p>
            <div className="grid gap-2 md:grid-cols-2 xl:grid-cols-3">
              {presets?.platforms.map((card) => (
                <div key={card.id} className={cn("rounded-lg border p-3", platformId === card.id ? "border-cyan bg-cyan/5" : "bg-raised/30")}>
                  <button type="button" className="w-full text-left"
                    onClick={() => {
                      const lv = card.levels.find((l) => l.preset === card.default) ?? card.levels[0];
                      if (lv) applyPlatform(card.id, lv.preset, lv.id);
                    }}>
                    <span className="flex items-center justify-between gap-2">
                      <span className="text-[13px] font-semibold">{card.name}</span>
                      <Badge variant="outline">{card.badge}</Badge>
                    </span>
                    <span className="mt-1 block text-[11px] text-muted-foreground">{card.engine}</span>
                  </button>
                  <div className="mt-2 flex flex-wrap items-center gap-1.5">
                    <span className="text-[11px] text-muted-foreground">{t.optimize.intensity}</span>
                    {card.levels.map((lv) => (
                      <Button key={lv.id} type="button" size="xs"
                        variant={platformId === card.id && level === lv.id ? "default" : "outline"}
                        onClick={() => applyPlatform(card.id, lv.preset, lv.id)}>
                        {t.optimize.levels[lv.id] ?? lv.id}
                      </Button>
                    ))}
                  </div>
                </div>
              ))}
              {!presets && Array.from({ length: 6 }, (_, i) => <Skeleton key={i} className="h-28 rounded-lg" />)}
            </div>
          </div>
          <div className="grid gap-2">
            <h3 className="text-xs font-semibold tracking-[0.06em] text-muted-foreground uppercase">{t.optimize.quickPresets}</h3>
            <div className="flex flex-wrap gap-1.5">
              {presets?.quick.map((q) => (
                <Button key={q.id} type="button" size="sm" variant={quickId === q.id ? "default" : "outline"}
                  onClick={() => applyQuick(q.id, q.preset)}>
                  <Sparkles />
                  {t.optimize.presetNames[q.id] ?? q.id}
                </Button>
              ))}
            </div>
            <p className="text-xs text-muted-foreground">{t.optimize.quickHint}</p>
          </div>

          <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_auto] lg:items-end">
            <div className="flex flex-wrap items-center gap-2">
              <Button type="button" onClick={() => (selected.length === 1 ? preview.mutate() : null)}
                disabled={selected.length !== 1 || busySelected || preview.isPending}
                title={selected.length !== 1 ? t.optimize.previewNeedsOne : undefined}>
                {preview.isPending ? <Loader2 className="animate-spin" /> : <Eye />}
                {preview.isPending ? t.optimize.previewing : t.optimize.preview}
              </Button>
              <Button type="button" onClick={() => apply.mutate()} disabled={!selected.length || busySelected || apply.isPending}>
                {apply.isPending ? <Loader2 className="animate-spin" /> : <Sparkles />}
                {apply.isPending ? t.optimize.applying : t.optimize.apply(selected.length)}
              </Button>
              {selected.length !== 1 && (
                <span className="text-xs text-muted-foreground">{t.optimize.previewNeedsOne}</span>
              )}
              {busySelected && <span className="text-xs text-amber">{t.optimize.busySelected}</span>}
            </div>
            {shownPreview && (
              <div className="w-full max-w-md lg:w-96">
                <p className="mb-1 text-xs text-muted-foreground">{t.optimize.previewLabel}</p>
                <video key={shownPreview} src={shownPreview} controls autoPlay muted className="w-full rounded-lg bg-black" />
              </div>
            )}
          </div>
          {preview.isError && <p role="alert" className="text-xs text-destructive">{preview.error.message}</p>}

          <Section title={t.optimize.groups.visual} collapsible defaultOpen bodyClassName="grid gap-4">
            <ToggleGrid fields={IMAGE_FIELDS} options={options} set={set} />
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <EnumField name="frameStyle" options={options} set={set} />
              <Field label={t.optimize.fields.frameColor}>
                <input type="color" value={String(options.frameColor || "#0a0f1f")}
                  onChange={(e) => set("frameColor", e.target.value)} className="h-8 w-full rounded-md border border-input bg-background px-1"
                  aria-label="frame color" />
              </Field>
              <EnumField name="splitTone" options={options} set={set} />
              <Range label={t.optimize.fields.speedFactor} value={Number(options.speedFactor ?? 1)} min={0.85} max={1.2} step={0.01}
                format={(v) => `${v.toFixed(2)}×`} onChange={(v) => set("speedFactor", v)} />
              <Range label={t.optimize.fields.shakeIntensity} value={Number(options.shakeIntensity ?? 0)} min={0} max={3} step={0.1}
                format={(v) => v.toFixed(1)} onChange={(v) => set("shakeIntensity", v)} />
            </div>
          </Section>

          <Section title={t.optimize.groups.audio} collapsible bodyClassName="grid gap-4">
            <ToggleGrid fields={AUDIO_FIELDS} options={options} set={set} />
            <div className="max-w-xs"><EnumField name="audioPitch" options={options} set={set} /></div>
          </Section>

          <Section title={t.optimize.groups.anti} collapsible bodyClassName="grid gap-4">
            <ToggleGrid fields={ANTI_FIELDS} options={options} set={set} />
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <EnumField name="sharpnessMode" options={options} set={set} />
              <Field label={t.optimize.fields.skipInitialSeconds}>
                <Input type="number" min={0} max={300} value={Number(options.skipInitialSeconds ?? 0)}
                  onChange={(e) => set("skipInitialSeconds", Math.max(0, Math.min(300, Number(e.target.value) || 0)))} />
              </Field>
            </div>
          </Section>

          <Section title={t.optimize.groups.platform} collapsible bodyClassName="grid gap-3">
            <p className="text-xs text-muted-foreground">{t.optimize.advancedNote}</p>
            <ToggleGrid fields={PLATFORM_FIELDS} options={options} set={set} />
          </Section>

          <Section title={t.optimize.groups.output} collapsible bodyClassName="grid gap-4">
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              <EnumField name="aspectRatio" options={options} set={set} />
              <EnumField name="outputQuality" options={options} set={set} />
              <Field label={t.optimize.customName}>
                <Input value={String(options.customName ?? "")} placeholder={t.optimize.customNamePlaceholder}
                  onChange={(e) => set("customName", e.target.value)} />
              </Field>
            </div>
          </Section>

          <Section title={t.optimize.groups.brand} collapsible bodyClassName="grid gap-5">
            <div className="grid gap-2">
              <h4 className="text-xs font-semibold tracking-[0.06em] text-muted-foreground uppercase">{t.optimize.logo.title}</h4>
              {logoName && <p className="text-xs text-muted-foreground">{logoName}</p>}
              <LogoEditor api={api} options={options} set={set} logoUrl={logoUrl} onLogoUrl={setLogoUrl} uploaded={setLogoName} />
            </div>
            <div className="grid gap-2 border-t pt-4">
              <h4 className="text-xs font-semibold tracking-[0.06em] text-muted-foreground uppercase">{t.optimize.text.title}</h4>
              <TextLayers list={(options.text_wm as OptimizeText[] | undefined) ?? []} onChange={(v) => set("text_wm", v)} />
            </div>
          </Section>
        </Section>

        <Section id="queue" title={t.optimize.queue} aside={`${queuedJobs.length}`} bodyClassName="grid gap-3">
          {jobsQ.isLoading && <Skeleton className="h-36 rounded-lg" />}
          {!jobsQ.isLoading && queuedJobs.length === 0 && <p className="py-6 text-center text-sm text-muted-foreground">{t.optimize.emptyQueue}</p>}
          {queuedJobs.map((j) => (
            <JobCard key={j.id} api={api} job={j} onStop={stopJob.mutate} onRetry={retryJob.mutate} onDelete={setDeleting}
              stopping={stopJob.isPending} retrying={retryJob.isPending} />
          ))}
        </Section>
        <ConfirmDialog
          open={deleting !== null}
          onOpenChange={(o) => !o && setDeleting(null)}
          title={t.optimize.deleteTitle}
          description={t.optimize.deleteBody}
          confirmLabel={t.optimize.delete}
          onConfirm={() => deleting && deleteJob.mutate(deleting.id)}
          pending={deleteJob.isPending}
          error={deleteJob.error?.message}
        />
      </div>
    </>
  );
}
