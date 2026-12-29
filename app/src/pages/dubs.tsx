import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2, Mic, TriangleAlert } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { ExternalA } from "@/components/external-link";
import { Field } from "@/components/form";
import { Section } from "@/components/section";
import { HUE_BORDER, HUE_TEXT, LedLabel, PageTitle, SITE_HUE, TopBar, type ProjectStatus } from "@/components/studio";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { useApi, type Api, type Dub, type DubStatus } from "@/lib/api";
import { clock } from "@/lib/timecode";
import { cn } from "@/lib/utils";
import { t } from "@/i18n";

/** A dub's status on the shared LED scale: stopped looks like waiting (a ring), the word tells them apart. */
export const dubLed = (s: DubStatus): ProjectStatus => (s === "stopped" ? "queued" : s);

export function DubStatusLabel({ dub, className }: { dub: Pick<Dub, "status">; className?: string }) {
  return (
    <LedLabel status={dubLed(dub.status)} className={className}>
      {t.dub.status[dub.status] ?? dub.status}
    </LedLabel>
  );
}

export const isBusy = (d: Pick<Dub, "status" | "parts">) =>
  d.status === "queued" || d.status === "running" || d.parts.some((p) => p.status === "queued" || p.status === "running");

/** A thin bar for a running step or part. */
export function Bar({ pct, label, className }: { pct: number; label: string; className?: string }) {
  const v = Math.max(0, Math.min(100, pct));
  return (
    <div role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(v)} className={cn("h-1.5 w-full overflow-hidden rounded-full bg-lift", className)}>
      <div className="h-full rounded-full bg-cyan transition-[width] duration-300" style={{ width: `${v}%` }} />
    </div>
  );
}

/** The dub needs Claude and ElevenLabs keys: say which ones are missing, with the way to Settings. */
export function KeysNotice({ api }: { api: Api }) {
  const { data: h } = useQuery({ queryKey: ["health"], queryFn: () => api.health(), refetchInterval: 60_000 });
  if (!h?.dub) return null;
  const missing = [!h.dub.anthropic && t.dub.missingAnthropic, !h.dub.elevenlabs && t.dub.missingElevenlabs].filter(Boolean);
  if (!missing.length) return null;
  return (
    <div role="status" className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border border-amber/50 bg-amber/10 px-4 py-3 text-sm">
      <TriangleAlert className="size-4 shrink-0 text-amber" />
      <span>
        {t.dub.missingKeys} {missing.join(", ")}
      </span>
      <Link to="/settings?tab=dub" className="text-cyan underline underline-offset-2 hover:text-cyan-hover">
        {t.dub.openSettings}
      </Link>
    </div>
  );
}

/** Where a dub comes from: platform, channel, length. */
export function DubSource({ dub }: { dub: Dub }) {
  const site = (dub.source.platform || "").toLowerCase();
  const hue = SITE_HUE[site];
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
      {dub.source.platform && (
        <Badge variant="outline" className={cn("font-mono font-semibold uppercase", hue && [HUE_BORDER[hue], HUE_TEXT[hue]])}>
          {dub.source.platform}
        </Badge>
      )}
      {dub.source.uploader && <span>{dub.source.uploader}</span>}
      {(dub.length || dub.source.duration) && <span className="font-mono tabular-nums">· {t.dub.length(clock(dub.length || dub.source.duration))}</span>}
      {dub.lines != null && <span>· {t.dub.lineCount(dub.lines)}</span>}
      {dub.parts.length > 0 && <span>· {t.dub.partCount(dub.parts.length)}</span>}
      {dub.drive?.status === "copied" && (
        <span title={dub.drive.folder}>
          ·{" "}
          {dub.drive.link ? (
            <ExternalA href={dub.drive.link} className="text-mint underline underline-offset-2">
              {t.dub.driveCopied}
            </ExternalA>
          ) : (
            <span className="text-mint">{t.dub.driveCopied}</span>
          )}
        </span>
      )}
      {dub.drive?.status === "failed" && <span className="text-amber" title={dub.drive.error}>· {t.dub.driveFailed}</span>}
      {dub.drive?.status === "off" && <span className="text-amber">· {t.dub.driveOff}</span>}
      <span>· {t.age(dub.updated_at)}</span>
    </div>
  );
}

function DubRow({ dub }: { dub: Dub }) {
  const running = dub.status === "running" || dub.status === "queued";
  return (
    <Link to={`/dubs/${dub.id}`} className="block rounded-xl focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan">
      <Card className="gap-2 p-4 transition-colors hover:bg-raised">
        <div className="flex items-start gap-4">
          <div className="min-w-0 flex-1 space-y-1">
            <div className="card-headline truncate font-medium leading-snug">{dub.title || dub.source.title || dub.link}</div>
            <DubSource dub={dub} />
          </div>
          <div className="flex shrink-0 flex-col items-end gap-1 text-right">
            <DubStatusLabel dub={dub} />
            {dub.status === "review" && dub.credits != null && <span className="text-xs text-muted-foreground">{t.dub.credits(dub.credits)}</span>}
          </div>
        </div>
        {(running || dub.status === "failed") && (
          <div className="space-y-1.5 pt-1">
            {running && <Bar pct={dub.pct} label={t.dub.steps[dub.step] ?? dub.step} />}
            <p className={cn("truncate text-xs", dub.status === "failed" ? "text-destructive" : "text-muted-foreground")}>
              {dub.status === "failed" ? dub.error || dub.message : `${t.dub.steps[dub.step] ?? dub.step} · ${dub.message ?? ""}`}
            </p>
          </div>
        )}
      </Card>
    </Link>
  );
}

/** Dub: whole films dubbed into French in Motio, newest first, and the form that starts a new one. */
export default function DubsPage() {
  const api = useApi()!;
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [link, setLink] = useState("");
  const [review, setReview] = useState(true);
  const dubs = useQuery({
    queryKey: ["dubs"],
    queryFn: () => api.dubs(),
    refetchInterval: (q) => (q.state.data?.some(isBusy) ? 3_000 : 20_000),
  });
  const create = useMutation({
    mutationFn: () => api.createDub({ link: link.trim(), review }),
    onSuccess: (d) => {
      qc.invalidateQueries({ queryKey: ["dubs"] });
      navigate(`/dubs/${d.id}`);
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (link.trim()) create.mutate();
  };
  return (
    <>
      <TopBar>
        <PageTitle>{t.nav.dubs}</PageTitle>
      </TopBar>
      <div className="max-w-5xl space-y-5 p-6">
        <p className="text-sm text-muted-foreground">{t.dub.hint}</p>
        <KeysNotice api={api} />
        <Section id="new-dub" title={t.dub.start}>
          <form onSubmit={submit} className="grid gap-4">
            <Field label={t.dub.link}>
              <Input value={link} onChange={(e) => setLink(e.target.value)} placeholder={t.dub.linkPlaceholder} inputMode="url" autoComplete="off" spellCheck={false} />
            </Field>
            <div className="flex flex-wrap items-center justify-between gap-4">
              <label className="flex items-center gap-3 text-[13px]">
                <Switch checked={review} onCheckedChange={setReview} />
                <span>
                  {t.dub.review}
                  <span className="block text-xs text-muted-foreground">{t.dub.reviewHint}</span>
                </span>
              </label>
              <Button type="submit" disabled={!link.trim() || create.isPending}>
                {create.isPending ? <Loader2 className="animate-spin" /> : <Mic />}
                {t.dub.start}
              </Button>
            </div>
            {create.error && <p role="alert" className="text-sm text-destructive">{create.error.message}</p>}
          </form>
        </Section>
        {dubs.error && <p role="alert" className="text-sm text-destructive">{dubs.error.message}</p>}
        <div className="space-y-3">
          {dubs.isLoading && Array.from({ length: 2 }, (_, i) => <Skeleton key={i} className="h-20 w-full rounded-xl" />)}
          {dubs.data?.length === 0 && <p className="py-12 text-center text-muted-foreground">{t.dub.empty}</p>}
          {dubs.data?.map((d) => <DubRow key={d.id} dub={d} />)}
        </div>
      </div>
    </>
  );
}
