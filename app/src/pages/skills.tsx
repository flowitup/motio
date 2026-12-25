import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, ChevronRight, Download, Loader2, Plus, RefreshCw, Trash2, Upload } from "lucide-react";
import { useId, useRef, useState } from "react";
import { Link } from "react-router";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { ExternalA } from "@/components/external-link";
import { Field } from "@/components/form";
import { Section } from "@/components/section";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { ApiError, useApi, type Api, type SkillGroup, type SkillJob, type SkillRow, type SkillsView } from "@/lib/api";
import { cn } from "@/lib/utils";
import { t } from "@/i18n";

const KEY = ["skills"];

/** A change on the engine that answers with the whole page. */
function useChange() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (run: () => Promise<SkillsView>) => run(),
    onSuccess: (next) => qc.setQueryData(KEY, next),
  });
}

/** Switches move at once and are confirmed by the engine; several can be on their way. */
function useSwitch(api: Api) {
  const qc = useQueryClient();
  return useMutation({
    mutationKey: ["skill-switch"],
    mutationFn: ({ id, on }: { id: string; on: boolean }) => api.switchSkill(id, on),
    onMutate: async ({ id, on }) => {
      await qc.cancelQueries({ queryKey: KEY });
      qc.setQueryData<SkillsView>(KEY, (d) => d && { ...d, groups: d.groups.map((g) => flip(g, id, on)) });
    },
    onSettled: () => {
      if (qc.isMutating({ mutationKey: ["skill-switch"] }) === 1) qc.invalidateQueries({ queryKey: KEY });
    },
  });
}
const flip = (g: SkillGroup, id: string, on: boolean): SkillGroup =>
  g.id === id ? { ...g, on } : { ...g, skills: g.skills.map((s) => (s.id === id ? { ...s, on } : s)) };

/** A skill's name without the set or plugin it belongs to (Claude sees "papercut-explainer:papercut-hook"). */
const shortName = (s: SkillRow) => s.name.slice(s.name.lastIndexOf(":") + 1);
const onIn = (g: SkillGroup) => (g.on ? g.skills.filter((s) => s.on).length : 0);
const allOn = (view: SkillsView) => view.groups.reduce((n, g) => n + onIn(g), 0);
const Hint = ({ children }: { children: React.ReactNode }) => <p className="text-xs leading-[18px] text-muted-foreground">{children}</p>;
const Failed = ({ error }: { error: Error | null }) =>
  error && (
    <p role="alert" className="text-[13px] text-destructive">
      {error.message}
    </p>
  );

/** How the download of a set goes, or how it went. */
function JobLine({ job, name }: { job: SkillJob; name?: boolean }) {
  return (
    <p role="status" className={cn("flex items-start gap-1.5 text-xs", job.status === "failed" ? "text-destructive" : "text-muted-foreground")}>
      {job.status === "running" && <Loader2 className="mt-px size-3.5 shrink-0 animate-spin" />}
      {job.status === "done" && <Check className="mt-px size-3.5 shrink-0 text-mint" />}
      <span className="min-w-0 break-words">
        {name && `${job.title}: `}
        {job.error ?? job.message}
      </span>
    </p>
  );
}

function UseCard({ api, view }: { api: Api; view: SkillsView }) {
  const qc = useQueryClient();
  const save = useMutation({
    mutationFn: (on: boolean) => api.saveSettings({ SKILLS: on }),
    onSuccess: (next) => {
      qc.setQueryData(["settings"], next);
      return qc.invalidateQueries({ queryKey: KEY });
    },
  });
  const on = save.isPending ? save.variables : view.on;
  return (
    <Section title={t.skills.title} bodyClassName="grid gap-3">
      <Hint>{t.skills.intro(view.machine)}</Hint>
      <label className="flex items-center justify-between gap-4">
        <span className="text-[13px] font-medium">{t.skills.use}</span>
        <Switch checked={on} onCheckedChange={(v) => save.mutate(v)} />
      </label>
      <Hint>{on ? t.skills.useOn(view.active, view.active < allOn(view)) : t.skills.useOff}</Hint>
      <Failed error={save.error} />
    </Section>
  );
}

function AddCard({ api, view }: { api: Api; view: SkillsView }) {
  const [source, setSource] = useState("");
  const file = useRef<HTMLInputElement>(null);
  const add = useChange();
  // The reference sets and the installed ones show their own downloads.
  const shown = new Set([...view.catalogue.map((c) => c.slug), ...view.groups.map((g) => g.id.replace(/^set:/, ""))]);
  return (
    <Section title={t.skills.add} bodyClassName="grid gap-3">
      <form
        className="grid gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          if (source.trim()) add.mutate(() => api.addSkills(source), { onSuccess: () => setSource("") });
        }}
      >
        <Field label={t.skills.addLabel(view.machine)} hint={t.skills.addHint}>
          <Input value={source} placeholder="owner/name" spellCheck={false} onChange={(e) => setSource(e.target.value)} />
        </Field>
        <div className="flex flex-wrap items-center gap-2">
          <Button type="submit" disabled={!source.trim() || add.isPending}>
            {add.isPending ? <Loader2 className="animate-spin" /> : <Plus />}
            {t.skills.addButton}
          </Button>
          <Button type="button" variant="secondary" disabled={add.isPending} onClick={() => file.current?.click()}>
            <Upload />
            {t.skills.addFile}
          </Button>
          <span className="text-xs text-muted-foreground">{t.skills.addFileHint}</span>
          <input
            ref={file}
            type="file"
            accept=".zip,.skill,.md"
            hidden
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) add.mutate(() => api.uploadSkills(f));
              e.target.value = "";
            }}
          />
        </div>
      </form>
      <Failed error={add.error} />
      {view.jobs.filter((j) => !shown.has(j.slug)).map((j) => <JobLine key={j.slug} job={j} name />)}
    </Section>
  );
}

function SetsCard({ api, view }: { api: Api; view: SkillsView }) {
  const change = useChange();
  const jobs = new Map(view.jobs.map((j) => [j.slug, j]));
  const running = (slug: string) => jobs.get(slug)?.status === "running";
  const left = view.catalogue.filter((c) => !c.installed && !c.restricted && !running(c.slug)).length;
  const installed = view.catalogue.filter((c) => c.installed).length;
  return (
    <Section title={t.skills.sets} aside={t.skills.setsCount(installed, view.catalogue.length)} bodyClassName="grid gap-3">
      <Hint>{t.skills.setsHint}</Hint>
      <div className="flex flex-wrap items-center gap-2">
        {left > 0 && (
          <Button onClick={() => change.mutate(() => api.addAllSkills())} disabled={change.isPending}>
            <Download />
            {t.skills.installAll(left)}
          </Button>
        )}
        {view.groups.some((g) => g.repo) && (
          <Button variant="secondary" onClick={() => change.mutate(() => api.updateSkills())} disabled={change.isPending || view.jobs.some((j) => j.status === "running")}>
            <RefreshCw />
            {t.skills.updateAll}
          </Button>
        )}
      </div>
      <Failed error={change.error} />
      <ul className="divide-y rounded-lg border">
        {view.catalogue.map((c) => {
          const job = jobs.get(c.slug);
          return (
            <li key={c.slug} className="flex items-start gap-3 p-3">
              <div className="grid min-w-0 flex-1 gap-1">
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                  <ExternalA href={`https://github.com/${c.repo}`} className="text-[13px] font-semibold">
                    {c.title}
                  </ExternalA>
                  <Badge variant="outline">{c.licence}</Badge>
                </div>
                <p className="text-xs text-muted-foreground">{c.what}</p>
                {c.restricted && <p className="text-xs text-amber">{t.skills.restrictedHint}</p>}
                {job && job.status !== "done" && <JobLine job={job} />}
              </div>
              {c.installed ? (
                <span role="status" className="flex h-8 shrink-0 items-center gap-1 text-xs text-muted-foreground">
                  <Check className="size-3.5 text-mint" />
                  {job?.status === "done" ? job.message : t.skills.installed}
                </span>
              ) : (
                <Button
                  variant="outline"
                  size="sm"
                  className="shrink-0"
                  aria-label={t.skills.installOne(c.title)}
                  onClick={() => change.mutate(() => api.addSkills(c.repo))}
                  disabled={change.isPending || running(c.slug)}
                >
                  {t.skills.install}
                </Button>
              )}
            </li>
          );
        })}
      </ul>
    </Section>
  );
}

function SkillText({ api, id }: { api: Api; id: string }) {
  const { data, error } = useQuery({ queryKey: ["skill-text", id], queryFn: () => api.skillText(id) });
  if (error) return <Failed error={error} />;
  if (!data) return <Loader2 className="size-4 animate-spin" />;
  return (
    <div className="grid gap-2">
      <p className="font-mono text-xs break-all text-muted-foreground">{data.path}</p>
      <pre tabIndex={0} className="max-h-80 overflow-auto rounded-lg border bg-ground p-3 font-mono text-xs leading-[18px] whitespace-pre-wrap">
        {data.text}
      </pre>
      {data.files.length > 0 && (
        <details className="text-xs text-muted-foreground">
          <summary className="cursor-pointer">{t.skills.moreFiles(data.files.length)}</summary>
          <p className="mt-1 max-h-40 overflow-auto font-mono break-words">{data.files.join(", ")}</p>
        </details>
      )}
    </div>
  );
}

function SkillItem({ api, skill, groupOn, onSwitch }: { api: Api; skill: SkillRow; groupOn: boolean; onSwitch: (on: boolean) => void }) {
  const [open, setOpen] = useState(false);
  const body = useId();
  return (
    <li className="grid gap-2 py-2.5 first:pt-0 last:pb-0">
      <div className="flex items-start gap-3">
        <div className="grid min-w-0 flex-1 gap-0.5">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <button
              type="button"
              aria-expanded={open}
              aria-controls={body}
              aria-label={t.skills.read(shortName(skill))}
              title={skill.name}
              onClick={() => setOpen((o) => !o)}
              className="min-w-0 text-left text-[13px] font-medium break-words hover:underline"
            >
              {shortName(skill)}
            </button>
            {skill.manual && (
              <Badge variant="outline" title={t.skills.manualHint}>
                {t.skills.manual}
              </Badge>
            )}
          </div>
          <p className={cn("text-xs break-words text-muted-foreground", !open && "line-clamp-2")}>{skill.description}</p>
          {skill.used && (
            <p className="text-xs text-cyan">
              {t.skills.used(skill.used.n)}
              {skill.used.project != null && (
                <>
                  {", "}
                  <Link to={`/projects/${skill.used.project}`} className="underline">
                    {t.skills.lastIn(skill.used.project)}
                  </Link>
                </>
              )}
            </p>
          )}
        </div>
        <Switch checked={skill.on} disabled={!groupOn} onCheckedChange={onSwitch} aria-label={shortName(skill)} />
      </div>
      {open && (
        <div id={body}>
          <SkillText api={api} id={skill.id} />
        </div>
      )}
    </li>
  );
}

function GroupItem({ api, group, job, found, onSwitch, onRemove }: { api: Api; group: SkillGroup; job?: SkillJob; found?: SkillRow[]; onSwitch: (id: string, on: boolean) => void; onRemove: () => void }) {
  const [opened, setOpened] = useState(false);
  const body = useId();
  const change = useChange();
  const open = opened || !!found; // a search opens the groups that have a match
  const own = group.kind === "set" || group.kind === "folder";
  return (
    <li className="rounded-lg border">
      <div className="flex items-center gap-3 px-3 py-2">
        <button type="button" aria-expanded={open} aria-controls={body} onClick={() => setOpened((o) => !o)} className="flex min-w-0 flex-1 items-center gap-2 text-left">
          <ChevronRight aria-hidden className={cn("size-4 shrink-0 text-muted-foreground transition-transform", open && "rotate-90")} />
          <span className="min-w-0">
            <span className="block truncate text-[13px] font-semibold">{group.title}</span>
            <span className="block truncate text-xs text-muted-foreground">
              {[t.skills.kinds[group.kind], group.licence].filter(Boolean).join(" · ")}
            </span>
          </span>
        </button>
        {group.restricted && (
          <Badge variant="outline" title={t.skills.restrictedHint} className="text-amber">
            {t.skills.restricted}
          </Badge>
        )}
        <span className="shrink-0 font-mono text-xs text-muted-foreground tabular-nums">
          {onIn(group)}/{group.skills.length}
        </span>
        <Switch checked={group.on} onCheckedChange={(on) => onSwitch(group.id, on)} aria-label={t.skills.allOf(group.title)} />
      </div>
      {job && job.status !== "done" && (
        <div className="px-3 pb-2">
          <JobLine job={job} />
        </div>
      )}
      {open && (
        <div id={body} className="grid gap-3 border-t p-3">
          {!found && (
            <div className="grid gap-2">
              {own ? (
                <>
                  <div className="flex flex-wrap items-center gap-2">
                    {group.repo && (
                      <Button variant="outline" size="sm" onClick={() => change.mutate(() => api.updateSkills(group.id.slice(4)))} disabled={change.isPending || job?.status === "running"}>
                        <RefreshCw />
                        {t.skills.update}
                      </Button>
                    )}
                    <Button variant="outline" size="sm" onClick={() => (group.kind === "set" ? onRemove() : change.mutate(() => api.removeSkills(group.id)))} disabled={change.isPending || job?.status === "running"}>
                      <Trash2 />
                      {group.kind === "set" ? t.skills.remove : t.skills.forget}
                    </Button>
                    {group.at && <span className="text-xs text-muted-foreground">{t.skills.updated(t.age(group.at))}</span>}
                  </div>
                  {group.repo ? (
                    <ExternalA href={`https://github.com/${group.repo}`} className="text-xs text-cyan">
                      {group.repo}
                    </ExternalA>
                  ) : (
                    <p className="font-mono text-xs break-all text-muted-foreground">{group.path}</p>
                  )}
                  {job?.status === "done" && <JobLine job={job} />}
                </>
              ) : (
                <Hint>{group.kind === "builtin" ? t.skills.builtinHint : t.skills.readOnly}</Hint>
              )}
              <Failed error={change.error} />
            </div>
          )}
          <ul className="divide-y">
            {(found ?? group.skills).map((s) => (
              <SkillItem key={s.id} api={api} skill={s} groupOn={group.on} onSwitch={(on) => onSwitch(s.id, on)} />
            ))}
          </ul>
        </div>
      )}
    </li>
  );
}

function InstalledCard({ api, view }: { api: Api; view: SkillsView }) {
  const [query, setQuery] = useState("");
  const [removing, setRemoving] = useState<SkillGroup | null>(null);
  const flipOne = useSwitch(api);
  const remove = useChange();
  const total = view.groups.reduce((n, g) => n + g.skills.length, 0);
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const hits = (g: SkillGroup) => g.skills.filter((s) => words.every((w) => `${s.name} ${s.description}`.toLowerCase().includes(w)));
  const rows = view.groups.map((group) => ({ group, found: words.length ? hits(group) : undefined })).filter((r) => !r.found || r.found.length);
  return (
    <Section title={t.skills.mine} aside={t.skills.mineCount(allOn(view), total)} bodyClassName="grid gap-3">
      <Input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder={t.skills.search} aria-label={t.skills.search} />
      <Failed error={flipOne.error} />
      {rows.length ? (
        <ul className="grid gap-2">
          {rows.map(({ group, found }) => (
            <GroupItem
              key={group.id}
              api={api}
              group={group}
              found={found}
              job={view.jobs.find((j) => `set:${j.slug}` === group.id)}
              onSwitch={(id, next) => flipOne.mutate({ id, on: next })}
              onRemove={() => {
                remove.reset();
                setRemoving(group);
              }}
            />
          ))}
        </ul>
      ) : (
        <p className="py-6 text-center text-[13px] text-muted-foreground">{t.skills.noMatch}</p>
      )}
      <ConfirmDialog
        open={removing !== null}
        onOpenChange={(o) => !o && setRemoving(null)}
        title={t.skills.removeTitle(removing?.title ?? "")}
        description={removing?.repo ? t.skills.removeBody(view.machine) : t.skills.removeFileBody(view.machine)}
        confirmLabel={t.skills.remove}
        pending={remove.isPending}
        error={remove.error?.message}
        onConfirm={() => removing && remove.mutate(() => api.removeSkills(removing.id), { onSuccess: () => setRemoving(null) })}
      />
    </Section>
  );
}

/** Settings → Skills: the guides Claude may use on the engine's machine, and the sets that can be added there. Every change is saved at once. */
export function SkillsPanel() {
  const api = useApi()!;
  const { data, error } = useQuery({
    queryKey: KEY,
    queryFn: () => api.skills(),
    refetchInterval: (q) => (q.state.data?.jobs.some((j) => j.status === "running") ? 1000 : false),
  });
  if (error && !data)
    return (
      <p role="alert" className="text-sm text-destructive">
        {error instanceof ApiError && error.status === 404 ? t.skills.oldEngine : error.message}
      </p>
    );
  if (!data) return <Skeleton className="h-40 w-full rounded-xl" />;
  return (
    <div className="grid items-start gap-5 xl:grid-cols-2">
      <UseCard api={api} view={data} />
      <AddCard api={api} view={data} />
      <SetsCard api={api} view={data} />
      <InstalledCard api={api} view={data} />
    </div>
  );
}
