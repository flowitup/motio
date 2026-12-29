import { ArrowClockwiseIcon, ArrowSquareOutIcon, CheckCircleIcon, CircleNotchIcon, ClockIcon, ListChecksIcon, StopCircleIcon, WarningIcon } from "@phosphor-icons/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router";
import { Empty, FilterMenu, Filters, HeadRow, HeadTabs, Notice, PageHead } from "@/components/page";
import { Button } from "@/components/ui/button";
import { useApi, type Job, type JobKind, type JobStatus } from "@/lib/api";
import { openExternal } from "@/lib/engine";
import { cn } from "@/lib/utils";
import { t } from "@/i18n";

const STATUSES: (JobStatus | "all")[] = ["all", "running", "waiting", "done", "failed", "stopped"];
const KINDS: JobKind[] = ["download", "drive", "dub", "parts", "optimize", "scan"];

function StatusIcon({ status }: { status: JobStatus }) {
  if (status === "running") return <CircleNotchIcon className="size-4 animate-spin text-ink-2" />;
  if (status === "waiting") return <ClockIcon className="size-4 text-ink-3" />;
  if (status === "done") return <CheckCircleIcon weight="fill" className="size-4 text-rise" />;
  if (status === "failed") return <WarningIcon weight="bold" className="size-4 text-danger" />;
  return <StopCircleIcon className="size-4 text-ink-3" />;
}

/** One line of the board: what it is, where it stands, and the one thing to do with it (open, try again). */
function JobRow({ job, onRetry, retrying }: { job: Job; onRetry: (j: Job) => void; retrying: boolean }) {
  const navigate = useNavigate();
  const inApp = job.link?.startsWith("/");
  const said = job.error ?? job.message ?? job.step;
  return (
    <li className="flex items-center gap-3 border-b border-line py-2.5">
      <StatusIcon status={job.status} />
      <span className="w-24 shrink-0 text-[12.5px] text-ink-3">{t.jobs.kinds[job.kind] ?? job.kind}</span>
      <span className="min-w-0 flex-1">
        <span className="block truncate text-[14.5px] font-medium">{job.title}</span>
        <span className={cn("block truncate text-[12.5px] text-ink-3", job.status === "failed" && "text-danger")}>
          {[job.batch && t.jobs.batch(job.batch), job.count != null && t.jobs.videos(job.count), said].filter(Boolean).join(" · ")}
        </span>
      </span>
      {job.pct != null && job.status === "running" && (
        <span className="flex w-28 shrink-0 items-center gap-2">
          <span className="h-1 flex-1 overflow-hidden rounded-full bg-white/8">
            <span className="block h-full rounded-full bg-primary" style={{ width: `${Math.max(3, Math.min(100, job.pct))}%` }} />
          </span>
          <span className="w-9 text-right text-[12px] text-ink-3 tabular-nums">{Math.round(job.pct)}%</span>
        </span>
      )}
      {job.at != null && <span className="w-20 shrink-0 text-right text-[12px] text-ink-3">{t.age(job.at)}</span>}
      <span className="flex w-28 shrink-0 justify-end gap-1">
        {job.retry && job.status === "failed" && (
          <Button size="sm" variant="secondary" onClick={() => onRetry(job)} disabled={retrying}>
            {retrying ? <CircleNotchIcon className="animate-spin" /> : <ArrowClockwiseIcon />}
            {t.jobs.retry}
          </Button>
        )}
        {job.link && !(job.retry && job.status === "failed") && (
          <Button size="sm" variant="ghost" onClick={() => (inApp ? navigate(job.link!) : openExternal(job.link!))}>
            <ArrowSquareOutIcon />
            {t.jobs.open}
          </Button>
        )}
      </span>
    </li>
  );
}

/** The board's lines, read again every few seconds while something runs. `kind` narrows it to one kind (Downloads). */
export function JobList({ kind, status = "all", limit }: { kind?: JobKind; status?: JobStatus | "all"; limit?: number }) {
  const api = useApi()!;
  const qc = useQueryClient();
  const jobs = useQuery({
    queryKey: ["jobs", kind ?? "all", status],
    queryFn: () => api.jobs(kind, status === "all" ? undefined : status),
    refetchInterval: (q) => (q.state.data?.counts.running || q.state.data?.counts.waiting ? 3_000 : 20_000),
  });
  const retry = useMutation({
    mutationFn: (j: Job) => api.retryDownload(j.id),
    onSettled: () => qc.invalidateQueries({ queryKey: ["jobs"] }),
  });
  if (jobs.error)
    return (
      <Notice tone="danger" icon={<WarningIcon weight="bold" className="size-[18px]" />}>
        {jobs.error.message}
      </Notice>
    );
  const list = (jobs.data?.jobs ?? []).slice(0, limit);
  if (jobs.isSuccess && !list.length) return <Empty icon={<ListChecksIcon />} title={t.jobs.empty} />;
  return (
    <>
      {retry.error && (
        <div className="pb-3">
          <Notice tone="danger">{retry.error.message}</Notice>
        </div>
      )}
      <ul>
        {list.map((j) => (
          <JobRow key={`${j.kind}:${j.id}`} job={j} onRetry={(x) => retry.mutate(x)} retrying={retry.isPending && retry.variables?.id === j.id} />
        ))}
      </ul>
    </>
  );
}

/**
 * Jobs: every download, Google Drive copy, dub, part, optimize and scan in one board (owner, 2026-12-29, from
 * Poiiky), counted by where they stand, with Try again for a failed download.
 */
export default function JobsPage() {
  const api = useApi()!;
  const [status, setStatus] = useState<JobStatus | "all">("all");
  const [kind, setKind] = useState<JobKind | "all">("all");
  const all = useQuery({ queryKey: ["jobs", "all", "all"], queryFn: () => api.jobs(), refetchInterval: 5_000 });
  const counts = all.data?.counts;
  return (
    <>
      <PageHead>
        <HeadRow>
          <HeadTabs<JobStatus | "all">
            label={t.jobs.title}
            value={status}
            onChange={setStatus}
            tabs={STATUSES.map((s) => ({ id: s, label: t.jobs.statuses[s], count: s === "all" ? counts?.total : counts?.[s] }))}
          />
          <Filters>
            <FilterMenu<JobKind | "all">
              label={t.jobs.kindLabel}
              value={kind}
              onChange={setKind}
              options={[["all", t.jobs.allKinds], ...KINDS.map((k): [JobKind, string] => [k, `${t.jobs.kinds[k]}${all.data?.kinds[k] ? ` (${all.data.kinds[k]})` : ""}`])]}
            />
          </Filters>
        </HeadRow>
      </PageHead>
      <section aria-label={t.jobs.title} className="px-4 pb-24 min-[1140px]:pr-6 min-[1140px]:pl-5">
        <JobList kind={kind === "all" ? undefined : kind} status={status} />
      </section>
    </>
  );
}
