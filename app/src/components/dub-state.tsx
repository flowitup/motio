import { CheckCircleIcon, CircleNotchIcon, FilmStripIcon, GoogleDriveLogoIcon, WarningIcon } from "@phosphor-icons/react";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router";
import { ExternalA } from "@/components/external-link";
import { Notice } from "@/components/page";
import { Button } from "@/components/ui/button";
import { DUB_STEPS, type Api, type Dub } from "@/lib/api";
import { clock } from "@/lib/timecode";
import { cn } from "@/lib/utils";
import { t } from "@/i18n";

// What the list of dubs and the page of one film both show: where a dub stands.

export const isWorking = (d: Pick<Dub, "status">) => d.status === "queued" || d.status === "running";
/** The film, or one of its parts, is being made: nothing can be changed meanwhile. */
export const isBusy = (d: Pick<Dub, "status" | "parts">) => isWorking(d) || d.parts.some((p) => p.status === "queued" || p.status === "running");

/** A still of the film (the engine makes one when the film is downloaded). */
export function Still({ api, dub, className }: { api: Api; dub: Dub; className?: string }) {
  const src = api.media(dub.urls.cover);
  const [failed, setFailed] = useState(false);
  return (
    <span className={cn("block overflow-hidden bg-blank", className)}>
      {src && !failed ? (
        <img src={src} alt="" draggable={false} onError={() => setFailed(true)} className="size-full object-cover" />
      ) : (
        <span className="grid size-full place-items-center text-ink-3/50">
          <FilmStripIcon className="size-[28%] max-h-10 max-w-10" />
        </span>
      )}
    </span>
  );
}

/** Platform, channel, length, and how much was made of it. */
export function dubFacts(dub: Dub): string {
  const { platform, uploader, duration } = dub.source;
  const site = (platform ?? "").toLowerCase();
  return [
    t.clips.sites[site] ?? platform,
    uploader,
    (dub.length || duration) && clock(dub.length || duration),
    dub.lines != null && t.dub.lineCount(dub.lines),
    dub.parts.length > 0 && t.dub.partCount(dub.parts.length),
  ]
    .filter(Boolean)
    .join(" · ");
}

/** The original film's copy in the owner's Google Drive (it goes there before anything is dubbed). */
export function OriginalInDrive({ drive, className }: { drive: Dub["drive"]; className?: string }) {
  if (!drive) return null;
  const look = cn("flex w-fit items-center gap-1.5 text-[12.5px] leading-[18px] text-ink-2", className);
  const said = (
    <>
      <GoogleDriveLogoIcon weight="fill" className="size-4 shrink-0" />
      {drive.status === "copied" ? t.dub.driveCopied : drive.status === "failed" ? t.dub.driveFailed : t.dub.driveOff}
    </>
  );
  return drive.status === "copied" && drive.link ? (
    <ExternalA href={drive.link} title={drive.folder} className={cn(look, "rounded-md hover:text-white")}>
      {said}
    </ExternalA>
  ) : (
    <span title={drive.error || drive.folder} className={cn(look, drive.status === "failed" && "text-danger")}>
      {said}
    </span>
  );
}

/** What a dub is doing or waiting for, in one line. */
export function DubState({ dub, className }: { dub: Dub; className?: string }) {
  const step = t.dub.steps[dub.step] ?? dub.step;
  const look = cn("flex min-w-0 items-center gap-1.5", className);
  if (dub.status === "done" && dub.stale) return <span className={cn(look, "text-ink-2")}>{t.dub.stale}</span>;
  if (dub.status === "done")
    return (
      <span className={cn(look, "font-medium text-rise")}>
        <CheckCircleIcon weight="fill" className="size-4 shrink-0" />
        {t.dub.status.done}
      </span>
    );
  if (dub.status === "failed")
    return (
      <span className={cn(look, "text-danger")} title={dub.error ?? undefined}>
        <WarningIcon weight="bold" className="size-3.5 shrink-0" />
        <span className="truncate">{dub.error || t.dub.failedAt(step)}</span>
      </span>
    );
  if (dub.status === "running")
    return (
      <span className={cn(look, "text-ink-2")}>
        <CircleNotchIcon className="size-3.5 shrink-0 animate-spin" />
        <span className="truncate">{dub.message || step}</span>
      </span>
    );
  return <span className={cn(look, "text-ink-2")}>{dub.status === "review" ? t.dub.reviewWaits : dub.status === "stopped" ? t.dub.stoppedAt(step) : t.dub.status[dub.status]}</span>;
}

/** The steps of a dub as one line of small bars: white is done, the one at work is lit. */
export function StepBar({ dub, className }: { dub: Dub; className?: string }) {
  const at = DUB_STEPS.indexOf(dub.step);
  return (
    <ol aria-label={t.dub.stepsLabel} className={cn("flex gap-1", className)}>
      {DUB_STEPS.map((s, i) => {
        const done = dub.status === "done" || i < at;
        const now = !done && i === at;
        return (
          <li key={s} aria-current={now ? "step" : undefined} title={t.dub.steps[s]} className="flex-1 py-1.5">
            <span className="sr-only">{t.dub.steps[s]}</span>
            <span
              aria-hidden
              className={cn("block h-1 rounded-full", done ? "bg-primary" : now && dub.status === "failed" ? "bg-danger" : now && isWorking(dub) ? "animate-pulse bg-primary/70" : "bg-fill-2")}
            />
          </li>
        );
      })}
    </ol>
  );
}

/** A dub needs Claude and ElevenLabs keys: say which ones are missing, with the way to Settings. */
export function KeysNotice({ api, className }: { api: Api; className?: string }) {
  const navigate = useNavigate();
  const { data: h } = useQuery({ queryKey: ["health"], queryFn: () => api.health(), refetchInterval: 60_000 });
  if (!h?.dub) return null;
  const missing = [!h.dub.anthropic && t.dub.missingAnthropic, !h.dub.elevenlabs && t.dub.missingElevenlabs].filter(Boolean);
  if (!missing.length) return null;
  return (
    <div className={className}>
      <Notice
        icon={<WarningIcon weight="bold" className="size-[18px]" />}
        action={
          <Button variant="secondary" size="sm" onClick={() => navigate("/settings?tab=dub")}>
            {t.dub.openSettings}
          </Button>
        }
      >
        {t.dub.missingKeys(missing.join(", "))}
      </Notice>
    </div>
  );
}
