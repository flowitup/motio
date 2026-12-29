import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, CloudUpload, ExternalLink, Loader2, Mic } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router";
import { ExternalA } from "@/components/external-link";
import { PickButton } from "@/components/pick-for-content";
import { HUE_BORDER, HUE_TEXT, PageTitle, ScoreBadge, SITE_HUE, TopBar } from "@/components/studio";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useApi, type Api, type Clip, type Lang, type PickState } from "@/lib/api";
import { cn } from "@/lib/utils";
import { t } from "@/i18n";

const STATES: PickState[] = ["waiting", "taken", "done"];

/** "Download to Drive" while the video is not in the owner's Google Drive folder yet (or its copy failed). */
function DriveButton({ api, clip }: { api: Api; clip: Clip }) {
  const qc = useQueryClient();
  const go = useMutation({
    mutationFn: () => api.downloadClip(clip.id),
    onSettled: () => qc.invalidateQueries({ queryKey: ["picked"] }),
  });
  if (clip.drive?.status === "copied") return null;
  const busy = go.isPending || clip.download === "downloading";
  return (
    <div className="grid justify-items-end gap-1">
      <Button variant="outline" size="sm" onClick={() => go.mutate()} disabled={busy}>
        {busy ? <Loader2 className="animate-spin" /> : <CloudUpload />}
        {clip.download === "ready" ? t.picked.toDriveAgain : t.picked.toDrive}
      </Button>
      {go.error && <span role="alert" className="max-w-56 text-right text-xs text-destructive">{go.error.message}</span>}
    </div>
  );
}

/** Dub the whole video into French in Motio: the dub opens and stops for the French lines before the voice is read. */
function DubButton({ api, clip }: { api: Api; clip: Clip }) {
  const navigate = useNavigate();
  const start = useMutation({ mutationFn: () => api.createDub({ clip_id: clip.id }), onSuccess: (d) => navigate(`/dubs/${d.id}`) });
  return (
    <div className="flex flex-col items-end gap-1">
      <Button variant="outline" size="sm" onClick={() => start.mutate()} disabled={start.isPending} title={t.dub.fromPickedHint}>
        {start.isPending ? <Loader2 className="animate-spin" /> : <Mic />}
        {t.dub.fromPicked}
      </Button>
      {start.error && <span role="alert" className="max-w-48 text-right text-xs text-destructive">{start.error.message}</span>}
    </div>
  );
}

/** One picked video: what Content was asked (note, language), where it stands, the file and Content's video once done. */
function PickedRow({ api, clip, driveOn }: { api: Api; clip: Clip; driveOn: boolean }) {
  const hue = SITE_HUE[clip.site];
  const lang = clip.target_lang && clip.target_lang in t.pick.langs ? t.pick.langs[clip.target_lang as Lang] : null;
  return (
    <Card className="gap-2 p-4">
      <div className="flex items-start gap-4">
        <ExternalA href={clip.url} className="hidden shrink-0 sm:block">
          {clip.thumbnail ? (
            <img src={clip.thumbnail} alt="" loading="lazy" referrerPolicy="no-referrer" className="aspect-video w-36 rounded-md bg-muted object-cover" />
          ) : (
            <div className="aspect-video w-36 rounded-md bg-muted" />
          )}
        </ExternalA>
        {clip.hot != null && (
          <span title={t.clips.hotHint}>
            <ScoreBadge score={clip.hot} />
          </span>
        )}
        <div className="min-w-0 flex-1 space-y-1">
          <div className="card-headline font-medium leading-snug">{clip.title || clip.url}</div>
          {clip.pick_note && <div className="text-sm">“{clip.pick_note}”</div>}
          <div className="flex flex-wrap items-center gap-2 pt-1 text-xs text-muted-foreground">
            <Badge variant="outline" className={cn("font-mono font-semibold uppercase", hue && [HUE_BORDER[hue], HUE_TEXT[hue]])}>
              {t.clips.sites[clip.site] ?? clip.site}
            </Badge>
            {lang && <span>{lang}</span>}
            {clip.uploader && <span>· {clip.uploader}</span>}
            {clip.picked_at != null && <span>· {t.picked.pickedAgo(t.age(clip.picked_at))}</span>}
            {clip.taken_at != null && <span>· {t.picked.takenAgo(t.age(clip.taken_at))}</span>}
            {clip.download && !(clip.drive?.status === "copied") && <span>· {t.picked.download[clip.download]}</span>}
            {clip.drive?.status === "copied" && clip.drive.folder && (
              <span title={t.picked.driveFolder(clip.drive.folder)}>
                ·{" "}
                {clip.drive.link ? (
                  <ExternalA href={clip.drive.link} className="text-mint underline underline-offset-2">
                    {t.picked.inDrive}
                  </ExternalA>
                ) : (
                  <span className="text-mint">{t.picked.inDrive}</span>
                )}
              </span>
            )}
            {clip.drive?.status === "failed" && (
              <span className="text-destructive" title={clip.drive.error}>· {t.picked.driveFailed}</span>
            )}
            <ExternalA href={clip.url} className="inline-flex items-center gap-1">
              <ExternalLink className="size-3" aria-label={t.clips.openOriginal} />
            </ExternalA>
          </div>
          {clip.pick_state === "done" && (
            <div className="flex flex-wrap items-center gap-2 pt-1 text-sm">
              <CheckCircle2 className="size-4 text-mint" />
              {t.picked.doneAgo(t.age(clip.done_at))}
              {clip.done_url && (
                <ExternalA href={clip.done_url} className="underline underline-offset-2">
                  {t.picked.openDone}
                </ExternalA>
              )}
            </div>
          )}
        </div>
        <div className="flex shrink-0 flex-col items-end gap-2">
          <PickButton api={api} clip={clip} size="sm" />
          {driveOn && <DriveButton api={api} clip={clip} />}
          <DubButton api={api} clip={clip} />
        </div>
      </div>
    </Card>
  );
}

/** Picked: the videos handed to Content, by where they stand (waiting for Content, taken by it, made into a video). */
export default function PickedPage() {
  const api = useApi()!;
  const [state, setState] = useState<PickState>("waiting");
  const picked = useQuery({
    queryKey: ["picked", state],
    queryFn: () => api.picked(state),
    // a download is running: look again soon, to show when it is in Drive
    refetchInterval: (q) => (q.state.data?.videos.some((v) => v.download === "downloading") ? 4_000 : 30_000),
  });
  const drive = useQuery({ queryKey: ["drive"], queryFn: () => api.drive() });
  const driveOn = !!drive.data?.signed_in;
  const counts = picked.data?.counts;
  return (
    <>
      <TopBar>
        <PageTitle>{t.nav.picked}</PageTitle>
      </TopBar>
      <div className="mx-auto max-w-5xl space-y-5 p-6">
        <p className="text-sm text-muted-foreground">{t.picked.hint}</p>
        <div className="flex items-end gap-1 border-b">
          {STATES.map((s) => (
            <button
              key={s}
              type="button"
              aria-pressed={state === s}
              onClick={() => setState(s)}
              className={cn(
                "-mb-px border-b-2 px-3 py-2 text-sm transition-colors",
                state === s ? "border-primary font-medium" : "border-transparent text-muted-foreground hover:text-foreground",
              )}
            >
              {t.pick.states[s]}
              {counts && <span className="ml-1.5 font-mono text-xs tabular-nums text-muted-foreground">{counts[s]}</span>}
            </button>
          ))}
        </div>
        {picked.error && <p className="text-sm text-destructive">{picked.error.message}</p>}
        <div className="space-y-3">
          {picked.isLoading && Array.from({ length: 3 }, (_, i) => <Skeleton key={i} className="h-24 w-full rounded-xl" />)}
          {picked.data?.videos.length === 0 && <p className="py-12 text-center text-muted-foreground">{t.picked.empty[state]}</p>}
          {picked.data?.videos.map((c) => <PickedRow key={c.id} api={api} clip={c} driveOn={driveOn} />)}
        </div>
      </div>
    </>
  );
}
