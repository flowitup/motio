import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  Check,
  CheckCheck,
  CircleCheck,
  Copy,
  Download,
  Eraser,
  ExternalLink,
  FolderOpen,
  Link2,
  Loader2,
  OctagonAlert,
  Play,
  RotateCcw,
  Send,
  Trash2,
  TriangleAlert,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { AddVideoFile } from "@/components/add-video-file";
import { ConfirmAction } from "@/components/confirm-action";
import { DeleteProjectDialog } from "@/components/delete-project";
import { ClipEditCard } from "@/components/clip-edit-card";
import { DubBlurCard, DubCompareCard, DubVoicesCard } from "@/components/dub-cards";
import { ExternalA } from "@/components/external-link";
import { Monitor } from "@/components/monitor";
import { PublishCard } from "@/components/publish-card";
import { ScriptCard, type ScriptGate } from "@/components/script-card";
import { ShotsCard } from "@/components/shots-card";
import { SourceEffectsCard } from "@/components/source-effects-card";
import { SourceMasksCard } from "@/components/source-masks-card";
import { ProjectTemplateCard } from "@/components/project-template-card";
import { SourceSoundCard } from "@/components/source-sound-card";
import { Kicker, Led, PageTitle, Panel, Segmented } from "@/components/studio";
import { TimelineStrip, lineAt, useNarration, type Mark } from "@/components/timeline";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { useProjectEvents } from "@/hooks/use-project-events";
import { useApi, type Api, type Channel, type ProjectDetail, type RetryStep, type VideoVersion } from "@/lib/api";
import { fileSlug, saveFile } from "@/lib/download";
import { inTauri, openFolder, useEngine } from "@/lib/engine";
import { imageProviderLabel } from "@/lib/image-models";
import { cn } from "@/lib/utils";
import { t } from "@/i18n";

type Pane = "script" | "sources" | "post" | "check";
const PANES: Pane[] = ["script", "sources", "post", "check"];

// Chạy lại từ các bước này thì Claude viết kịch bản mới, thay bản hiện tại.
const REDO_SCRIPT: RetryStep[] = ["search", "download", "transcribe", "script"];

function SourcesCard({ api, p, active, onQueued }: { api: Api; p: ProjectDetail; active: boolean; onQueued: () => void }) {
  const [text, setText] = useState("");
  const links = text
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean);
  const add = useMutation({
    mutationFn: () => api.addLinks(p.id, links),
    onSuccess: () => {
      setText("");
      onQueued();
    },
  });
  const pinned = new Set(p.meta.links ?? []);
  const sources = p.meta.sources ?? [];
  return (
    <Panel title={t.projects.sources} aside={sources.length ? t.studio.sourceCount(sources.length) : undefined} flush>
      {sources.length > 0 && (
        <ul>
          {sources.map((s, i) => (
            <li key={s.url} className="flex min-w-0 items-start gap-3 border-b px-4 py-3">
              <div className="min-w-0 flex-1 space-y-0.5">
                <div className="text-[13px] leading-5 font-semibold break-all">
                  {s.url.startsWith("file:") ? (
                    <>
                      {s.platform} · {s.title || s.url}
                    </>
                  ) : (
                    <ExternalA href={s.url} className="text-foreground hover:text-cyan">
                      {s.platform} · {s.uploader || s.url}
                    </ExternalA>
                  )}
                </div>
                {s.title && !s.url.startsWith("file:") && (
                  <div lang="zh" className="truncate text-xs leading-[18px] text-muted-foreground">
                    {s.title}
                  </div>
                )}
                <div className="text-xs leading-[18px] text-muted-foreground">
                  {pinned.has(s.url) && t.projects.pasted}
                  {s.delogo && <span className="text-mint">{pinned.has(s.url) ? " · " : ""}{t.delogo.cleaned}</span>}
                </div>
              </div>
              <Link to={`/delogo?target=p${p.id}-${i}`} className="mt-0.5 inline-flex h-6 shrink-0 items-center gap-1.5 text-xs font-medium">
                <Eraser className="size-3.5" />
                {t.delogo.removeLogo}
              </Link>
            </li>
          ))}
        </ul>
      )}
      {p.mode !== "dub" && (
        <div className="grid gap-3 p-4">
          <Textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder={"https://www.douyin.com/video/…\nhttps://x.com/…/status/…"}
            className="h-20 min-h-20 resize-none font-mono text-xs leading-5"
            aria-label={t.projects.addLinks}
          />
          <AddVideoFile api={api} disabled={active} onAdded={(l) => setText((x) => (x.trim() ? `${x.trimEnd()}\n` : "") + l)} />
          <p className="text-xs leading-[18px] text-muted-foreground">{t.projects.addLinksHint}</p>
          <div>
            <Button variant="secondary" onClick={() => add.mutate()} disabled={active || !links.length || add.isPending}>
              {add.isPending ? <Loader2 className="animate-spin" /> : <Link2 />}
              {t.projects.addAndRerun}
            </Button>
          </div>
          {add.error && <p className="text-[13px] text-coral">{add.error.message}</p>}
        </div>
      )}
    </Panel>
  );
}

/** Kết quả kiểm tra chất lượng của lần dựng gần nhất (qa.py): mức chung và từng mục. */
function QualityCard({ qa, held }: { qa: NonNullable<ProjectDetail["meta"]["qa"]>; held: boolean }) {
  const tone = { ok: "text-mint", warn: "text-amber", fail: "text-coral" };
  const Icon = { ok: CircleCheck, warn: TriangleAlert, fail: OctagonAlert };
  const LevelIcon = Icon[qa.level];
  const problems = qa.checks.filter((c) => c.level !== "ok");
  const passed = qa.checks.filter((c) => c.level === "ok");
  return (
    <Panel title={t.qa.card} bodyClassName="grid gap-3">
      {qa.level !== "ok" && (
        <div className={cn("flex items-center gap-2 text-[13px] leading-5 font-semibold", tone[qa.level])}>
          <LevelIcon className="size-4 shrink-0" />
          {t.qa.level[qa.level] ?? qa.level}
        </div>
      )}
      {qa.level === "fail" && held && <p className="text-[13px] leading-5 text-muted-foreground">{t.qa.failNote}</p>}
      {problems.map((c) => (
        <p key={`${c.id}-${c.msg}`} className="text-[13px] leading-5">
          {c.msg}
        </p>
      ))}
      {passed.length > 0 && (
        <div className="flex items-start gap-2 text-xs leading-[18px] text-muted-foreground">
          <CircleCheck className="mt-0.5 size-4 shrink-0 text-mint" />
          <span>{passed.map((c) => c.msg).join(" · ")}</span>
        </div>
      )}
    </Panel>
  );
}

/** Dự án dừng ở cổng duyệt của kênh: duyệt kịch bản (đọc giọng và dựng) hoặc duyệt video (gửi Postiz). A bar under the
 * header, so the way on is in view at every window size. At the script gate, edits not saved yet are saved first. */
function ReviewBar({
  api,
  p,
  channel,
  gate,
  onDone,
  compact,
}: {
  api: Api;
  p: ProjectDetail;
  channel: Channel | undefined;
  gate: ScriptGate | null;
  onDone: () => void;
  compact?: boolean; // only the buttons, for the editor's title bar (the hint becomes their tooltip)
}) {
  const video = p.meta.review === "video";
  const targets = channel?.postiz.length ?? 0;
  const mode = channel?.send_mode ?? "draft";
  const publicNow = video && targets > 0 && mode === "now"; // posts publicly at once: asks first
  const [confirming, setConfirming] = useState(false);
  const names = useQuery({
    queryKey: ["postiz-channels"],
    queryFn: () => api.postizChannels(),
    retry: false,
    staleTime: 60_000,
    enabled: publicNow,
  });
  const approve = useMutation({
    mutationFn: async (send: boolean) => {
      if (!video && gate?.dirty) await gate.save();
      return api.approve(p.id, send);
    },
    onSuccess: onDone,
    onSettled: () => setConfirming(false),
  });
  const blocked = !video && !!gate?.dirty && !gate.valid;
  const pending = approve.isPending;
  const channelNames = (channel?.postiz ?? []).map((id) => names.data?.find((c) => c.id === id)?.name ?? id);
  const hint = [
    video ? t.review.videoHint : t.review.scriptHint,
    video && targets > 0 ? t.review.sendPlan(targets, mode) : "",
  ]
    .filter(Boolean)
    .join(" ");
  const size = compact ? "sm" : "lg";
  const confirm = (
    <ConfirmAction
        open={confirming}
        onOpenChange={setConfirming}
        title={t.publish.nowTitle}
        body={t.publish.nowBody(channelNames)}
        confirm={t.publish.nowConfirm}
        icon={<Send />}
        busy={pending}
        onConfirm={() => approve.mutate(true)}
      />
  );
  const actions = (
    <>
          {video ? (
            <>
              {targets > 0 && (
                <Button variant="secondary" size={size} onClick={() => approve.mutate(false)} disabled={pending}>
                  {pending && !approve.variables ? <Loader2 className="animate-spin" /> : <Check />}
                  {t.review.approveNoSend}
                </Button>
              )}
              <Button
                size={size}
                onClick={() => (publicNow ? setConfirming(true) : approve.mutate(true))}
                disabled={pending}
              >
                {pending && approve.variables ? <Loader2 className="animate-spin" /> : targets ? <Send /> : <CheckCheck />}
                {targets ? t.review.approveSend : t.review.approve}
              </Button>
            </>
          ) : (
            <Button size={size} onClick={() => approve.mutate(true)} disabled={pending || blocked}>
              {pending ? <Loader2 className="animate-spin" /> : <Play />}
              {gate?.dirty ? t.review.saveApproveScript : t.review.approveScript}
            </Button>
          )}
    </>
  );
  if (compact)
    return (
      <div role="group" aria-label={t.studio.review} title={hint} className="flex items-center gap-2">
        {blocked && <span className="text-xs text-amber">{t.review.fixScript}</span>}
        {approve.error && <span className="max-w-56 truncate text-xs text-coral" title={approve.error.message}>{approve.error.message}</span>}
        {actions}
        {confirm}
      </div>
    );
  return (
    <section aria-label={t.studio.review} data-slot="notice" className="shrink-0 border-b border-amber bg-amber/8">
      <div className="flex flex-wrap items-center gap-x-5 gap-y-3 px-6 py-3">
        <div className="flex min-w-0 flex-1 basis-[22rem] items-start gap-3">
          <Led status="review" className="mt-2" />
          <div className="min-w-0 space-y-0.5">
            <h2 className="text-[15px] leading-[22px] font-semibold">{video ? t.review.video : t.review.script}</h2>
            <p className="text-xs leading-[18px] text-muted-foreground">
              {video ? t.review.videoHint : t.review.scriptHint}
              {video && targets > 0 && ` ${t.review.sendPlan(targets, mode)}`}
              {video && targets > 0 && p.ai?.needs_review && ` ${p.ai.provider === "fal" && p.ai.clip_provider === "heygen" ? t.ai.clipReviewNote : t.ai.reviewNote}`}
            </p>
            {blocked && <p className="text-xs leading-[18px] text-amber">{t.review.fixScript}</p>}
            {approve.error && <p className="text-[13px] leading-5 text-coral">{approve.error.message}</p>}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {actions}
        </div>
      </div>
      {confirm}
    </section>
  );
}

/** Where a failed project stopped, why (the last ERROR line of the log) and the one thing to do. */
function FailureBanner({ p, log, busy, onResume }: { p: ProjectDetail; log: string; busy: boolean; onResume: () => void }) {
  const reason = [...log.split("\n")].reverse().map((ln) => /^\d\d:\d\d:\d\d (?:ERROR|LỖI): (.*)$/.exec(ln)?.[1]).find(Boolean);
  return (
    <section role="alert" className="shrink-0 border-b border-coral/60 bg-coral/10">
      <div className="flex flex-wrap items-center gap-x-5 gap-y-3 px-6 py-3">
        <div className="flex min-w-0 flex-1 basis-[22rem] items-start gap-3">
          <OctagonAlert className="mt-0.5 size-5 shrink-0 text-coral" />
          <div className="min-w-0 space-y-0.5">
            <h2 className="text-[15px] leading-[22px] font-semibold">{t.failure.title(p.step)}</h2>
            {reason && <p className="line-clamp-3 text-[13px] leading-5 break-words">{reason}</p>}
            <p className="text-xs leading-[18px] text-muted-foreground">{t.failure.hint}</p>
          </div>
        </div>
        <Button size="lg" onClick={onResume} disabled={busy}>
          {busy ? <Loader2 className="animate-spin" /> : <Play />}
          {t.failure.resume(t.projects.steps[p.retry.auto] ?? p.retry.auto)}
        </Button>
      </div>
    </section>
  );
}

/** Save the finished video, its 16:9 copy and the subtitles (works with a remote engine too). */
function FilesCard({ api, p }: { api: Api; p: ProjectDetail }) {
  const base = fileSlug(p.meta.title || p.title, `motio-${p.id}`);
  const save = useMutation({ mutationFn: ({ rel, name }: { rel: string; name: string; key: string }) => saveFile(api.mediaUrl(rel, p.updated_at), name) });
  const items = [
    p.meta.video && { key: "video", label: t.files.video, rel: p.meta.video, name: `${base}.mp4` },
    p.meta.wide && { key: "wide", label: t.files.wide, rel: p.meta.wide, name: `${base}-16x9.mp4` },
    p.meta.video && { key: "srt", label: t.files.srt, rel: `projects/${p.id}/captions.srt`, name: `${base}.srt` },
  ].filter(Boolean) as { key: string; label: string; rel: string; name: string }[];
  return (
    <Panel title={t.files.title} bodyClassName="grid gap-2">
      {items.map((it) => (
        <Button key={it.key} variant="secondary" className="w-full justify-start" onClick={() => save.mutate(it)} disabled={save.isPending}>
          {save.isPending && save.variables?.key === it.key ? <Loader2 className="animate-spin" /> : <Download />}
          {it.label}
        </Button>
      ))}
      {save.error && <p className="text-[13px] text-coral">{save.error.message}</p>}
    </Panel>
  );
}

/** The post as it will go out: the title in bold, the description, and the #hashtags in mono cyan. */
function PostText({ text }: { text: string }) {
  const [title, ...rest] = text.split("\n\n");
  return (
    <div className="space-y-2 text-[13px] leading-5">
      <div className="font-semibold">{title}</div>
      {rest.length > 0 && (
        <p className="whitespace-pre-wrap text-muted-foreground">
          {rest
            .join("\n\n")
            .split(/(#[\p{L}\p{N}_]+)/u)
            .map((part, i) =>
              part.startsWith("#") ? (
                <span key={i} className="font-mono text-xs text-cyan">
                  {part}
                </span>
              ) : (
                part
              ),
            )}
        </p>
      )}
    </div>
  );
}

export default function ProjectDetailPage() {
  const api = useApi()!;
  const { info } = useEngine();
  const id = Number(useParams().id);
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [copied, setCopied] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [from, setFrom] = useState<RetryStep | null>(null); // null = bước hệ thống đề xuất
  const [view, setView] = useState<VideoVersion>("vertical"); // khổ đang xem khi có bản 16:9
  const [gate, setGate] = useState<ScriptGate | null>(null); // the script form's unsaved edits, for the review bar
  const [time, setTime] = useState(0); // player position and length (seconds)
  const [length, setLength] = useState(0);
  const logRef = useRef<HTMLPreElement>(null);
  const [paneChoice, setPane] = useState<Pane | null>(null); // null = the pane that fits the project's state
  const dubVideo = useRef<HTMLVideoElement>(null); // video lồng tiếng: "Phát cả hai" điều khiển nó cùng video gốc

  const { data: p, error, refetch } = useQuery({ queryKey: ["project", id], queryFn: () => api.project(id) });
  const { data: channels } = useQuery({ queryKey: ["channels"], queryFn: () => api.channels(), staleTime: 30_000 });
  const channel = channels?.find((c) => c.id === p?.meta.channel);
  const script = useQuery({ queryKey: ["script", id], queryFn: () => api.script(id), enabled: !!p?.has_script });
  const narration = useNarration(api, id, p?.updated_at);
  const active = p?.status === "queued" || p?.status === "running";
  const ev = useProjectEvents(api, id, active, () => {
    refetch();
    qc.invalidateQueries({ queryKey: ["projects"] });
    qc.invalidateQueries({ queryKey: ["script", id] });
  });

  // Không chọn bước: chạy tiếp từ bước lỗi (giữ bản bóc lời đã xong); chọn bước: làm lại từ bước đó.
  const retry = useMutation({
    mutationFn: (start: RetryStep | null) => api.retry(id, start ?? undefined),
    onSuccess: () => {
      setFrom(null);
      refetch();
    },
  });

  const status = ev?.status ?? p?.status;
  const pct = ev?.pct ?? p?.pct ?? 0;
  const step = ev?.step ?? p?.step;
  const log = active && ev ? ev.log_tail.join("\n") : (p?.log ?? "");

  useEffect(() => {
    logRef.current?.scrollTo({ top: logRef.current.scrollHeight });
  }, [log]);

  // The voice's measured line spans count only while they are the saved script's own lines (an edit not yet re-rendered makes them stale).
  const nar = narration.data;
  const lines = script.data?.script.lines;
  const marks: Mark[] | null = useMemo(
    () => (nar && lines && nar.texts.length === lines.length && nar.texts.every((x, i) => x === lines[i].text) ? nar.lines : null),
    [nar, lines],
  );

  if (error) return <p className="p-6 text-coral">{error.message}</p>;
  if (!p) return <p className="p-6 text-muted-foreground">{t.common.loading}</p>;

  const post = p.meta.description ? `${p.meta.title ?? p.title}\n\n${p.meta.description}` : "";
  const copy = async () => {
    await navigator.clipboard.writeText(post);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };
  const seek = (sec: number) => {
    if (dubVideo.current) dubVideo.current.currentTime = sec;
  };
  const hasSettings = !!(p.dub || p.source_sound || ((p.masks || p.effects) && !p.clip));
  const pane: Pane =
    paneChoice ?? (status === "failed" ? "check" : p.has_script || p.clip || (p.status === "review" && p.meta.review === "shots") ? "script" : active ? "check" : "sources");
  const playable = !!p.meta.video && (status === "done" || (status === "review" && p.meta.review === "video")) && !deleting;
  const refreshAll = () => {
    refetch();
    qc.invalidateQueries({ queryKey: ["projects"] });
  };
  const usage = p.usage;
  const metaLine = [
    `#${p.id}`,
    t.projects.modes[p.mode] ?? p.mode,
    channel && t.projects.channel(channel.name),
    p.meta.auto && t.projects.auto,
    t.age(p.updated_at),
  ].filter(Boolean);
  const reviewing = status === "review" && p.status === "review" && (p.meta.review === "script" || p.meta.review === "video");

  return (
    <div className="flex h-full min-h-0 flex-col">
      {/* One row, like an editor's title bar: where you are, the steps of the line, and the one way on. */}
      <header className="desk-header flex min-h-14 shrink-0 flex-wrap items-center gap-x-4 gap-y-2 border-b bg-ground px-4 py-2">
        <div className="flex min-w-0 flex-1 basis-64 items-center gap-2">
          <Link to="/projects" className="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-md px-1.5 text-[13px] font-medium text-muted-foreground hover:text-foreground">
            <ArrowLeft className="size-4" />
            {t.projects.back}
          </Link>
          <span aria-hidden className="text-muted-foreground">
            /
          </span>
          <PageTitle title={`${p.meta.title || p.title}\n${metaLine.join(" · ")}`} className="text-base leading-6">
            {p.meta.title || p.title}
          </PageTitle>
        </div>
        <StepChips p={p} status={status ?? p.status} step={step ?? null} />
        <div className="ml-auto flex shrink-0 items-center gap-2">
          {inTauri && info.mode === "local" && (
            <Button variant="ghost" size="icon-sm" onClick={() => openFolder(p.folder)} title={t.projects.openFolder} aria-label={t.projects.openFolder}>
              <FolderOpen />
            </Button>
          )}
          <Button
            variant="ghost"
            size="icon-sm"
            onClick={() => setDeleting(true)}
            disabled={active}
            title={active ? t.projects.deleteBusy : t.projects.delete}
            aria-label={t.projects.delete}
            className="text-coral hover:text-coral"
          >
            <Trash2 />
          </Button>
          {reviewing && <ReviewBar compact api={api} p={p} channel={channel} gate={gate} onDone={refreshAll} />}
          {p.status === "failed" && !active && (
            <Button size="sm" onClick={() => retry.mutate(null)} disabled={retry.isPending}>
              {retry.isPending ? <Loader2 className="animate-spin" /> : <Play />}
              {t.failure.resume(t.projects.steps[p.retry.auto] ?? p.retry.auto)}
            </Button>
          )}
        </div>
      </header>

      {active && (
        <div className="flex shrink-0 items-center gap-4 border-b px-4 py-1.5">
          <span className="text-xs text-cyan">{t.projects.steps[step ?? ""] ?? step}</span>
          <div className="h-1 min-w-0 flex-1 rounded-xs bg-tint/12">
            <div className="h-full rounded-xs bg-cyan transition-all" style={{ width: `${pct}%` }} />
          </div>
          <span className="font-mono text-xs text-muted-foreground tabular-nums">{pct}%</span>
        </div>
      )}
      {retry.error && <p className="shrink-0 border-b px-4 py-2 text-[13px] text-coral">{retry.error.message}</p>}
      {p.meta.send_error && (
        <p className="flex shrink-0 items-center gap-2 border-b px-4 py-2 text-[13px] text-amber">
          <TriangleAlert className="size-4 shrink-0" />
          {t.review.sendError}: {p.meta.send_error}
        </p>
      )}
      <DeleteProjectDialog
        api={api}
        id={p.id}
        title={p.meta.title || p.title}
        open={deleting}
        onOpenChange={setDeleting}
        onDeleted={() => navigate("/projects")}
      />

      {/* The editing desk, laid out like a video editor: the project's material in tabs on the left, the player in the
          middle, the video's settings on the right and the timeline across the bottom; a single page below 1180 px. */}
      <div className="desk grid min-h-0 flex-1 overflow-y-auto min-[1180px]:grid-cols-[440px_minmax(0,1fr)_320px] min-[1180px]:grid-rows-[minmax(0,1fr)_auto] min-[1180px]:overflow-hidden">
        <div className="desk-media order-2 flex min-w-0 flex-col border-r min-[1180px]:order-1 min-[1180px]:overflow-hidden">
          <div className="flex h-11 shrink-0 items-center gap-1 border-b px-2">
            <Segmented
              tabs
              label={t.editor.panes}
              value={pane}
              onChange={setPane}
              options={PANES.map((v) => ({ value: v, label: t.editor.tabs[v] }))}
              className="h-8 w-full [&>button]:flex-1"
            />
          </div>
          <div className="min-h-0 flex-1 min-[1180px]:overflow-y-auto">
            {pane === "script" && (
              <>
                {p.status === "review" && p.meta.review === "shots" && <ShotsCard api={api} id={p.id} onQueued={refreshAll} />}
                {/* A clip has no narration: its cut (in / out marks) and hook take the script's place. */}
                {p.clip ? (
                  <ClipEditCard key={`${p.clip.start}:${p.clip.end}:${p.clip.hook}:${p.updated_at}`} api={api} p={p} active={active} onQueued={() => refetch()} />
                ) : p.has_script ? (
                  <ScriptCard
                    api={api}
                    id={p.id}
                    active={active}
                    canRender={p.retry.steps.includes("render")}
                    measured={marks}
                    playhead={playable ? time : 0}
                    onSeek={playable ? seek : undefined}
                    reviewing={p.status === "review" ? (p.meta.review ?? null) : null}
                    onGate={setGate}
                  />
                ) : (
                  !(p.status === "review" && p.meta.review === "shots") && <p className="p-4 text-[13px] text-muted-foreground">{t.editor.noScript}</p>
                )}
              </>
            )}
            {pane === "sources" && (
              <>
                {p.mode !== "ai" && p.mode !== "studio" && <SourcesCard api={api} p={p} active={active} onQueued={() => refetch()} />}
                {p.ai && (
                  <Panel title={t.ai.card} bodyClassName="space-y-1 text-[13px] leading-5">
                    {p.ai.topic && <div>{p.ai.episode ? `${t.ai.episode(p.ai.episode)} · ${p.ai.topic}` : p.ai.topic}</div>}
                    {p.ai.recap && (
                      <div className="text-xs leading-[18px] text-muted-foreground">
                        {t.ai.recap}: {p.ai.recap}
                      </div>
                    )}
                    <div className="text-muted-foreground">
                      {t.ai.provider}: {imageProviderLabel(p.ai.provider)}
                      {p.ai.scenes != null && ` · ${t.ai.scenes(p.ai.scenes)}`}
                      {!!p.ai.clips && ` · ${t.ai.clipsMade(p.ai.clips)}${p.ai.clip_provider ? ` (${t.ai.clipProviders[p.ai.clip_provider] ?? p.ai.clip_provider})` : ""}`}
                      {!!p.ai.cost && ` · ${t.ai.cost(p.ai.cost, !!p.ai.clips)}`}
                    </div>
                    {p.ai.needs_review && (
                      <div className="text-amber">{p.ai.provider === "fal" && p.ai.clip_provider === "heygen" ? t.ai.clipReviewNote : t.ai.reviewNote}</div>
                    )}
                  </Panel>
                )}
                {p.studio && (
                  <Panel title={t.studioVideo.card} bodyClassName="space-y-1 text-[13px] leading-5">
                    {p.studio.topic && <div>{p.studio.topic}</div>}
                    <div className="text-muted-foreground">
                      {p.studio.style_title ? `${p.studio.style_title}${p.studio.collection ? ` · ${p.studio.collection}` : ""}` : t.studioVideo.auto}
                      {!!p.studio.events && ` · ${t.studioVideo.effects(p.studio.events)}`}
                    </div>
                    {p.studio.issues.length > 0 ? (
                      <div className="text-amber">
                        {t.studioVideo.issues(p.studio.issues.length)}
                        <ul className="mt-1 list-disc pl-5 text-xs leading-[18px]">
                          {p.studio.issues.slice(0, 5).map((x) => (
                            <li key={x}>{x}</li>
                          ))}
                        </ul>
                      </div>
                    ) : (
                      p.status === "done" && <div className="text-muted-foreground">{t.studioVideo.clean}</div>
                    )}
                  </Panel>
                )}
                {p.mode === "topic" && (p.meta.topic || p.meta.subject) && (
                  <Panel title={t.projects.topic} bodyClassName="space-y-1 text-[13px] leading-5">
                    {p.meta.topic && <div>{p.meta.topic}</div>}
                    {p.meta.subject?.angle && <div className="text-muted-foreground">{p.meta.subject.angle}</div>}
                  </Panel>
                )}
                {p.trend && (
                  <Panel title={t.projects.source} bodyClassName="space-y-2 text-[13px] leading-5">
                    <div lang="zh" className="font-medium">
                      {p.trend.title_zh}
                    </div>
                    {p.trend.angle && (
                      <div className="space-y-1">
                        <Kicker>{t.studio.angle}</Kicker>
                        <div>{p.trend.angle}</div>
                      </div>
                    )}
                    {p.trend.url && (
                      <ExternalA href={p.trend.url} className="inline-flex items-center gap-2 font-medium">
                        <ExternalLink className="size-3.5" />
                        {t.studio.openStory}
                      </ExternalA>
                    )}
                  </Panel>
                )}
              </>
            )}
            {pane === "post" && (
              <>
                {post ? (
                  <Panel
                    title={t.projects.post}
                    aside={
                      <button
                        type="button"
                        onClick={copy}
                        className="-mr-4 inline-flex h-10 items-center gap-1.5 border-l px-3.5 font-sans text-xs font-semibold text-foreground hover:bg-raised"
                      >
                        {copied ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}
                        {copied ? t.projects.copied : t.projects.copy}
                      </button>
                    }
                  >
                    <PostText text={post} />
                  </Panel>
                ) : (
                  <p className="p-4 text-[13px] text-muted-foreground">{t.editor.noPost}</p>
                )}
                {playable && <FilesCard api={api} p={p} />}
                {status === "done" && p.meta.video && (
                  <PublishCard
                    api={api}
                    projectId={p.id}
                    channel={channel}
                    history={p.meta.postiz ?? []}
                    hasWide={!!p.meta.wide}
                    sendError={p.meta.send_error ?? null}
                    onSent={() => refetch()}
                  />
                )}
              </>
            )}
            {pane === "check" && (
              <>
                {p.status === "failed" && !active && <FailureBanner p={p} log={p.log} busy={retry.isPending} onResume={() => retry.mutate(null)} />}
                {p.meta.qa && p.meta.video && <QualityCard qa={p.meta.qa} held={p.status === "review" && p.meta.review === "video"} />}
                <Panel title={t.projects.rerunFrom} bodyClassName="grid gap-2">
                  <div className="flex gap-2">
                    <Select value={from ?? p.retry.auto} onValueChange={(v) => v != null && setFrom(v as RetryStep)}>
                      <SelectTrigger className="min-w-0 flex-1" aria-label={t.projects.rerunFrom} disabled={active}>
                        <SelectValue>{(v: string) => t.projects.steps[v] ?? v}</SelectValue>
                      </SelectTrigger>
                      <SelectContent>
                        {p.retry.steps.map((s) => (
                          <SelectItem key={s} value={s}>
                            {t.projects.steps[s]}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                    <Button variant="secondary" onClick={() => retry.mutate(from)} disabled={active || retry.isPending}>
                      {retry.isPending ? <Loader2 className="animate-spin" /> : <RotateCcw />}
                      {t.projects.rerun}
                    </Button>
                  </div>
                  {!active && p.has_script && from !== null && REDO_SCRIPT.includes(from) && (
                    <p className="flex items-center gap-2 text-xs leading-[18px] text-amber">
                      <TriangleAlert className="size-4 shrink-0" />
                      {t.projects.redoReplacesScript}
                    </p>
                  )}
                </Panel>
                <Panel title={t.projects.log} flush>
                  <pre ref={logRef} className="max-h-96 overflow-auto p-4 font-mono text-xs leading-[18px] whitespace-pre-wrap">
                    {log.split("\n").map((ln, i) => {
                      const m = /^(\d\d:\d\d:\d\d) (.*)$/.exec(ln);
                      return m ? (
                        <div key={i} className={/^(ERROR|LỖI):/.test(m[2]) ? "font-medium text-coral" : /Waiting for|Chờ/.test(m[2]) ? "text-amber" : undefined}>
                          <span className="text-muted-foreground">{m[1]}</span> {m[2]}
                        </div>
                      ) : (
                        <div key={i}>{ln}</div>
                      );
                    })}
                  </pre>
                </Panel>
              </>
            )}
          </div>
        </div>

        <div className="desk-stage order-1 flex min-w-0 flex-col items-center border-r bg-monitor min-[1180px]:order-2 min-[1180px]:overflow-y-auto">
          <div className="w-full max-w-[560px]">
            <Monitor
              api={api}
              p={p}
              playable={playable}
              active={active}
              view={view}
              onView={setView}
              videoRef={dubVideo}
              time={time}
              duration={length}
              onTime={(tm, d) => {
                setTime(tm);
                setLength(d);
              }}
            />
            {p.dub && <DubCompareCard api={api} p={p} dubVideo={dubVideo} active={active} onQueued={() => refetch()} />}
          </div>
        </div>

        <div className="desk-inspector order-3 flex min-w-0 flex-col min-[1180px]:overflow-hidden">
          <div className="flex h-11 shrink-0 items-center border-b px-4 font-mono text-xs font-medium tracking-[0.06em] text-muted-foreground uppercase">{t.editor.inspector}</div>
          <div className="min-h-0 flex-1 min-[1180px]:overflow-y-auto">
            {p.dub && (
              <>
                <DubVoicesCard
                  key={p.dub.speakers.map((s) => `${s.label}:${s.voice_id}`).join("|")}
                  api={api}
                  p={p}
                  active={active}
                  onQueued={() => refetch()}
                />
                <DubBlurCard key={`${p.dub.blur}`} api={api} p={p} active={active} onQueued={() => refetch()} />
              </>
            )}
            {p.template && <ProjectTemplateCard key={p.template.template?.key ?? "none"} api={api} p={p} active={active} onQueued={() => refetch()} />}
            {p.source_sound && <SourceSoundCard key={`${p.source_sound.volume}`} api={api} p={p} active={active} onQueued={() => refetch()} />}
            {p.masks && !p.clip && (
              <SourceMasksCard key={(p.meta.sources ?? []).map((s) => s.url).join("|")} api={api} p={p} active={active} onQueued={() => refetch()} />
            )}
            {p.effects && !p.clip && (
              <SourceEffectsCard
                key={`${p.mode}:${(p.meta.sources ?? []).map((s) => s.url).join("|")}`}
                api={api}
                p={p}
                active={active}
                onQueued={() => refetch()}
              />
            )}
            {!hasSettings && <p className="p-4 text-[13px] text-muted-foreground">{t.editor.nothing}</p>}
          </div>
          <div className="desk-cost m-3 shrink-0 rounded-lg border bg-strip px-3 py-2.5 text-xs leading-[18px]">
            <div className="text-muted-foreground">{t.editor.cost}</div>
            <div>
              <span className="font-mono text-[13px] font-semibold tabular-nums">${(usage?.usd ?? 0).toFixed(2)}</span>
              {!!usage?.usd && (
                <span className="text-muted-foreground">
                  {" · "}
                  {t.editor.costParts(
                    usage.usd - (usage.clip_usd ?? 0) - (usage.llm_usd ?? 0) - (usage.picture_usd ?? 0),
                    usage.llm_usd ?? 0,
                    (usage.picture_usd ?? 0) + (usage.clip_usd ?? 0),
                  )}
                </span>
              )}
            </div>
            <div className="mt-1 truncate font-mono text-muted-foreground">{metaLine.join(" · ")}</div>
          </div>
        </div>

        <div className="desk-timeline order-4 min-w-0 border-t bg-panel min-[1180px]:col-span-3 min-[1180px]:h-[180px] min-[1180px]:overflow-y-auto">
          {marks && lines && nar ? (
            <TimelineStrip
              marks={marks}
              texts={lines.map((l) => l.text)}
              words={nar.words}
              total={Math.max(length, nar.duration)}
              playhead={playable ? time : 0}
              active={playable && time > 0 ? lineAt(marks, time) : -1}
              labels={t.editor.tracks}
              onSeek={playable ? seek : () => undefined}
              frame={p.meta.video ? (sec) => api.frameUrl(p.id, sec, p.updated_at) : undefined}
              sourceLevel={p.source_sound ? p.source_sound.volume : null}
            />
          ) : (
            <p className="px-4 py-5 text-[13px] text-muted-foreground">{t.editor.noTimeline}</p>
          )}
        </div>
      </div>
    </div>
  );
}

/** The line a project runs through, as chips: the steps done ticked, the one it is on lit, the gate it waits at named. */
function StepChips({ p, status, step }: { p: ProjectDetail; status: string; step: string | null }) {
  const steps = p.mode === "ai" || p.mode === "studio" ? ["script", "voice", "render"] : ["search", "download", "transcribe", "script", "voice", "render"];
  const gate = p.status === "review" ? p.meta.review : null;
  // Where the line is: the step running or failed, the step after the gate it waits at, or past the end.
  const at =
    status === "done" || gate === "video"
      ? steps.length
      : gate === "script"
        ? steps.indexOf("script")
        : gate === "shots"
          ? steps.indexOf("voice")
          : status === "queued"
            ? 0
            : Math.max(0, steps.indexOf(step ?? ""));
  return (
    <ol aria-label={t.board.stage} className="flex flex-wrap items-center gap-1">
      {steps.map((s, i) => {
        const now = i === at && status !== "done";
        const label = t.editor.steps[s] ?? s;
        return (
          <li
            key={s}
            aria-current={now ? "step" : undefined}
            className={cn(
              "inline-flex h-7 items-center gap-1 rounded-full px-2.5 text-xs leading-4 font-medium whitespace-nowrap",
              now && status === "failed"
                ? "bg-coral font-semibold text-on-hue"
                : now && gate
                  ? "bg-amber font-semibold text-on-amber"
                  : now && status === "running"
                    ? "bg-cyan font-semibold text-on-hue"
                    : i < at
                      ? "text-mint"
                      : "text-muted-foreground",
            )}
          >
            {i < at && <Check className="size-3" />}
            {now && status === "running" && <Loader2 className="size-3 animate-spin" />}
            {now && gate ? t.editor.waiting(label) : label}
          </li>
        );
      })}
      {(status === "done" || gate === "video") && (
        <li
          aria-current="step"
          className={cn(
            "inline-flex h-7 items-center rounded-full px-2.5 text-xs leading-4 font-semibold whitespace-nowrap",
            gate === "video" ? "bg-amber text-on-amber" : "bg-mint text-on-hue",
          )}
        >
          {gate === "video" ? t.editor.videoWaiting : t.editor.finished}
        </li>
      )}
    </ol>
  );
}
