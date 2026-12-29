import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Eye, EyeOff, Loader2, Pause, Play, Plus, RefreshCw, Trash2 } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router";
import { ClipCard } from "@/components/clip-card";
import { ClipFocus, ClipTile } from "@/components/clip-views";
import { ConfirmAction } from "@/components/confirm-action";
import { EndlessFooter, useEndless } from "@/components/endless";
import { Choice } from "@/components/form";
import { SectionTabs } from "@/components/section-tabs";
import { PageTitle, Segmented, TopBar } from "@/components/studio";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { VideoBrowser } from "@/components/video-browser";
import { useApi, type Api, type Clip, type ClipStatus, type Site, type Watch, type WatchKind } from "@/lib/api";
import { languageOptions } from "@/lib/language";
import { listName } from "@/lib/watch-name";
import { cn } from "@/lib/utils";
import { t } from "@/i18n";

const ALL = "__all__";
const TABS: ClipStatus[] = ["new", "hidden"];
const BELOW = [20, 30, 40, 50, 60]; // "Hide below hot" choices
const MIN_HOT = [0, 30, 50, 70];
const WITHIN = [0, 24, 72, 168]; // hours, 0 = any time
type Sort = "hot" | "new";
export type Filters = { site: string; topic: string; language: string; minHot: number; within: number; sort: Sort };
const NO_FILTERS: Filters = { site: ALL, topic: ALL, language: ALL, minHot: 0, within: 0, sort: "hot" };

/** Keep the clips that match the Feed filters (platform, topic, title language, how hot, how recent). */
export function applyFilters(list: Clip[], f: Filters, now = Date.now() / 1000): Clip[] {
  return list.filter(
    (c) =>
      (f.site === ALL || c.site === f.site) &&
      (f.topic === ALL || c.category === f.topic) &&
      (f.language === ALL || c.language === f.language) &&
      (!f.minHot || (c.hot ?? 0) >= f.minHot) &&
      (!f.within || now - (c.pubdate ?? c.first_seen) <= f.within * 3600),
  );
}

/** One small select of the filter bar. */
function FilterSelect({ label, value, onChange, options }: { label: string; value: string; onChange: (v: string) => void; options: [string, string][] }) {
  return (
    <Select value={value} onValueChange={(v) => v != null && onChange(v)}>
      <SelectTrigger className="h-8 w-auto min-w-28" aria-label={label}>
        <SelectValue>{(v: string) => options.find(([k]) => k === v)?.[1] ?? v}</SelectValue>
      </SelectTrigger>
      <SelectContent>
        {options.map(([k, name]) => (
          <SelectItem key={k} value={k}>
            {name}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

/** Feed filters: platform, topic, language, minimum hot, posted within, sort. The choices come from the clips loaded. */
function FilterBar({ list, value, onChange }: { list: Clip[]; value: Filters; onChange: (f: Filters) => void }) {
  const sites = [...new Set(list.map((c) => c.site))].sort();
  const topics = [...new Set(list.map((c) => c.category).filter((x): x is string => !!x))].sort();
  const languages = languageOptions(list, t.feed.allLanguages, ALL);
  const set = (patch: Partial<Filters>) => onChange({ ...value, ...patch });
  const changed = JSON.stringify(value) !== JSON.stringify(NO_FILTERS);
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      <FilterSelect
        label={t.feed.platform}
        value={value.site}
        onChange={(v) => set({ site: v })}
        options={[[ALL, t.feed.allPlatforms], ...sites.map((x): [string, string] => [x, t.clips.sites[x] ?? x])]}
      />
      {topics.length > 0 && (
        <FilterSelect
          label={t.feed.topic}
          value={value.topic}
          onChange={(v) => set({ topic: v })}
          options={[[ALL, t.feed.allTopics], ...topics.map((x): [string, string] => [x, x])]}
        />
      )}
      {languages.length > 1 && (
        <span title={t.feed.languageHint}>
          <FilterSelect label={t.feed.language} value={value.language} onChange={(v) => set({ language: v })} options={languages} />
        </span>
      )}
      <FilterSelect
        label={t.feed.minHot}
        value={String(value.minHot)}
        onChange={(v) => set({ minHot: Number(v) })}
        options={MIN_HOT.map((n): [string, string] => [String(n), n ? t.feed.hotAtLeast(n) : t.feed.anyHot])}
      />
      <FilterSelect
        label={t.feed.within}
        value={String(value.within)}
        onChange={(v) => set({ within: Number(v) })}
        options={WITHIN.map((h): [string, string] => [String(h), h ? t.feed.withinHours(h) : t.feed.anyTime])}
      />
      <FilterSelect
        label={t.feed.sort}
        value={value.sort}
        onChange={(v) => set({ sort: v as Sort })}
        options={[["hot", t.feed.sorts.hot], ["new", t.feed.sorts.new]]}
      />
      {changed && (
        <Button variant="ghost" size="sm" onClick={() => onChange(NO_FILTERS)}>
          {t.feed.reset}
        </Button>
      )}
    </div>
  );
}

/** Following is accounts only (owner, 2026-12-29): saved searches and the Douyin / Bilibili lists stay in the database,
 * unshown and unchecked; the Market shows those lists and Scan searches keywords. Same list as `watch.ACCOUNT_KINDS`. */
const ACCOUNT_KINDS: WatchKind[] = ["account", "channel", "space", "playlist"];
const watchName = (w: Watch) => (w.kind === "trending" ? listName(w.target) : undefined) ?? (w.name || w.target);

/** The followed accounts, one row each, chosen one at a time (owner, 2026-12-29: "thiết kế lại ngay phần following, quá
 * khó để nhìn"), with a small add form and, per row, pause / remove. */
function AccountsPanel({ api, watches, selected, onSelect }: { api: Api; watches: Watch[]; selected: string; onSelect: (id: string) => void }) {
  const qc = useQueryClient();
  const [adding, setAdding] = useState(false);
  const [target, setTarget] = useState("");
  const [site, setSite] = useState<Site>("youtube");
  const [removing, setRemoving] = useState<Watch | null>(null);
  const isLink = /^https?:\/\//i.test(target.trim());
  const changed = () => {
    qc.invalidateQueries({ queryKey: ["watches"] });
    qc.invalidateQueries({ queryKey: ["state"] });
    qc.invalidateQueries({ queryKey: ["clips"] });
  };
  const add = useMutation({
    mutationFn: () => api.addWatch({ target: target.trim(), site }),
    onSuccess: (w) => {
      setTarget("");
      setAdding(false);
      changed();
      onSelect(String(w.id));
    },
  });
  const patch = useMutation({
    mutationFn: ({ id, ...body }: { id: number; enabled?: boolean }) => api.patchWatch(id, body),
    onSuccess: changed,
  });
  const remove = useMutation({
    mutationFn: (id: number) => api.deleteWatch(id),
    onSuccess: (_, id) => {
      if (selected === String(id)) onSelect(ALL);
      changed();
    },
  });
  // the error of the action tried last: an older failure of another form must not hide it, nor outlive a later success
  const latest = [add, patch, remove].reduce((a, b) => (b.submittedAt > a.submittedAt ? b : a));
  const error = latest.error;
  const totalNew = watches.reduce((n, w) => n + (w.enabled ? w.new_count : 0), 0);
  const open = adding || watches.length === 0;

  const row = (key: string, active: boolean, body: React.ReactNode, onClick: () => void, extra?: React.ReactNode, dim = false) => (
    <li key={key} className={cn("group flex items-center rounded-md", active ? "bg-primary/15 ring-1 ring-primary/40" : "hover:bg-muted/60", dim && "opacity-55")}>
      <button type="button" aria-pressed={active} onClick={onClick} className="flex min-w-0 flex-1 items-center gap-2 px-2.5 py-2 text-left">
        {body}
      </button>
      {extra}
    </li>
  );

  return (
    <aside className="flex flex-col gap-3 md:sticky md:top-20 md:max-h-[calc(100vh-7rem)] md:self-start">
      <div className="flex items-center justify-between">
        <h2 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
          {t.following.accounts} ({watches.length})
        </h2>
        <Button variant={open ? "secondary" : "ghost"} size="sm" onClick={() => setAdding(!adding)} aria-expanded={open}>
          <Plus />
          {t.following.add}
        </Button>
      </div>
      {open && (
        <form
          className="grid gap-2 rounded-lg border bg-card p-3"
          onSubmit={(e) => {
            e.preventDefault();
            if (target.trim()) add.mutate();
          }}
        >
          <Input value={target} onChange={(e) => setTarget(e.target.value)} placeholder={t.watches.placeholder} aria-label={t.watches.target} autoFocus={adding} />
          <div className="flex items-center gap-2">
            {!isLink && target.trim() && (
              <Choice
                label={t.watches.searchOn}
                value={site}
                onChange={(v) => setSite(v as Site)}
                options={[["youtube", "YouTube"], ["bilibili", "Bilibili"], ["facebook", "Facebook"], ["tiktok", t.watches.tiktokUser]]}
                className="h-8 min-w-0 flex-1"
              />
            )}
            <Button type="submit" size="sm" className="ml-auto" disabled={!target.trim() || add.isPending}>
              {add.isPending ? <Loader2 className="animate-spin" /> : <Plus />}
              {t.watches.add}
            </Button>
          </div>
          <p className="text-xs leading-snug text-muted-foreground">{t.watches.hint}</p>
        </form>
      )}
      {error && <p className="text-sm text-destructive">{error.message}</p>}
      {watches.length > 0 && (
        <ul className="-mx-1 space-y-0.5 overflow-y-auto px-1">
          {row(
            ALL,
            selected === ALL,
            <>
              <span className="flex-1 truncate text-sm font-medium">{t.following.allAccounts}</span>
              {totalNew > 0 && <NewPill n={totalNew} />}
            </>,
            () => onSelect(ALL),
          )}
          {watches.map((w) =>
            row(
              String(w.id),
              selected === String(w.id),
              <>
                <SiteDot site={w.site} />
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm font-medium">{watchName(w)}</span>
                  <span className={cn("block truncate text-xs", w.last_error ? "text-destructive" : "text-muted-foreground")} title={w.last_error ?? undefined}>
                    {t.clips.sites[w.site] ?? w.site}
                    {" · "}
                    {w.last_error ? t.following.error : w.last_checked ? t.age(w.last_checked) : t.watches.notChecked}
                  </span>
                </span>
                {w.enabled && w.new_count > 0 && <NewPill n={w.new_count} />}
              </>,
              () => onSelect(String(w.id)),
              <span className="flex items-center pr-1 opacity-0 transition-opacity group-focus-within:opacity-100 group-hover:opacity-100">
                <Button
                  variant="ghost"
                  size="icon-sm"
                  aria-label={`${w.enabled ? t.following.pause : t.following.resume}: ${watchName(w)}`}
                  title={w.enabled ? t.following.pause : t.following.resume}
                  onClick={() => patch.mutate({ id: w.id, enabled: !w.enabled })}
                >
                  {w.enabled ? <Pause /> : <Play />}
                </Button>
                <Button variant="ghost" size="icon-sm" aria-label={`${t.watches.remove}: ${watchName(w)}`} title={t.watches.remove} onClick={() => setRemoving(w)}>
                  <Trash2 />
                </Button>
              </span>,
              !w.enabled,
            ),
          )}
        </ul>
      )}
      <ConfirmAction
        open={!!removing}
        onOpenChange={(o) => !o && setRemoving(null)}
        title={t.watches.remove}
        body={removing ? t.watches.confirmRemove(watchName(removing)) : ""}
        confirm={t.watches.remove}
        icon={<Trash2 />}
        destructive
        busy={remove.isPending}
        onConfirm={() => {
          if (removing) remove.mutate(removing.id);
          setRemoving(null);
        }}
      />
    </aside>
  );
}

const SITE_COLORS: Record<string, string> = {
  youtube: "bg-red-500",
  tiktok: "bg-cyan-400",
  bilibili: "bg-sky-400",
  douyin: "bg-pink-500",
  facebook: "bg-blue-500",
};
const SiteDot = ({ site }: { site: string }) => <span aria-hidden className={cn("size-2.5 shrink-0 rounded-full", SITE_COLORS[site] ?? "bg-muted-foreground")} />;
const NewPill = ({ n }: { n: number }) => (
  <span className="shrink-0 rounded-full bg-primary px-2 py-0.5 text-xs font-semibold tabular-nums text-primary-foreground">{n}</span>
);

/** Hide (or show again) many videos at once: all of those shown, or those under a hot threshold. */
function BulkBar({ api, tab, list }: { api: Api; tab: ClipStatus; list: Clip[] }) {
  const qc = useQueryClient();
  const [below, setBelow] = useState("60");
  const target = tab === "hidden" ? "new" : "hidden";
  const low = list.filter((c) => c.hot != null && c.hot < Number(below));
  const run = useMutation({
    mutationFn: (ids: string[]) => Promise.all(ids.map((id) => api.setClipStatus(id, target))),
    onSettled: () => {
      qc.invalidateQueries({ queryKey: ["clips"] });
      qc.invalidateQueries({ queryKey: ["watches"] });
    },
  });
  return (
    <div className="flex flex-wrap items-center gap-1">
      <Button variant="ghost" size="sm" onClick={() => run.mutate(list.map((c) => c.id))} disabled={run.isPending}>
        {run.isPending ? <Loader2 className="animate-spin" /> : tab === "hidden" ? <Eye /> : <EyeOff />}
        {tab === "hidden" ? t.clips.showAll(list.length) : t.clips.hideAll(list.length)}
      </Button>
      {tab === "new" && (
        <div className="flex items-center gap-2">
          <Select value={below} onValueChange={(v) => v != null && setBelow(v)}>
            <SelectTrigger className="h-8 w-20" aria-label={t.clips.belowLabel}>
              <SelectValue>{(v: string) => `< ${v}`}</SelectValue>
            </SelectTrigger>
            <SelectContent>
              {BELOW.map((n) => (
                <SelectItem key={n} value={String(n)}>
                  {`< ${n}`}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Button variant="ghost" size="sm" onClick={() => run.mutate(low.map((c) => c.id))} disabled={run.isPending || !low.length}>
            <EyeOff />
            {t.clips.hideBelow(Number(below), low.length)}
          </Button>
        </div>
      )}
      {run.error && <span className="text-sm text-destructive">{run.error.message}</span>}
    </div>
  );
}

type Layout = "list" | "grid" | "focus";
const LAYOUTS: Layout[] = ["list", "grid", "focus"];
const LAYOUT_STORE = "motio.followingLayout"; // new key 2026-12-29: the redesign opens on the grid
function savedLayout(): Layout {
  try {
    const v = localStorage.getItem(LAYOUT_STORE);
    return LAYOUTS.includes(v as Layout) ? (v as Layout) : "grid";
  } catch {
    return "grid";
  }
}

export default function ClipsPage() {
  const api = useApi()!;
  const [layout, setLayoutState] = useState<Layout>(savedLayout);
  const setLayout = (v: Layout) => {
    setLayoutState(v);
    try {
      localStorage.setItem(LAYOUT_STORE, v);
    } catch {
      // storage blocked: the choice lasts until the page closes
    }
  };
  const qc = useQueryClient();
  const [tab, setTab] = useState<ClipStatus>("new");
  const [watchId, setWatchId] = useState<string>(ALL);
  const [filters, setFilters] = useState<Filters>(NO_FILTERS);

  const watches = useQuery({ queryKey: ["watches"], queryFn: () => api.watches() });
  const state = useQuery({
    queryKey: ["state"],
    queryFn: () => api.state(),
    refetchInterval: (q) => (q.state.data?.watching ? 1_500 : 30_000),
    refetchIntervalInBackground: true,
  });
  const watching = !!state.data?.watching;
  const clips = useQuery({
    queryKey: ["clips", tab, watchId, filters.sort],
    queryFn: () => api.clips(tab, watchId === ALL ? undefined : Number(watchId), filters.sort),
  });
  const followed = clips.data?.filter((c) => !c.watch_kind || ACCOUNT_KINDS.includes(c.watch_kind as WatchKind));
  const filtered = followed ? applyFilters(followed, filters) : undefined;
  // endless scroll: videos already on screen keep their place, the ones a "load more" brings go after them
  const order = useRef({ key: "", at: new Map<string, number>() });
  const orderKey = `${tab}|${watchId}|${JSON.stringify(filters)}`;
  if (order.current.key !== orderKey) order.current = { key: orderKey, at: new Map() };
  const shown = useMemo(() => {
    if (!filtered) return undefined;
    const at = order.current.at;
    for (const c of filtered) if (!at.has(c.id)) at.set(c.id, at.size);
    return [...filtered].sort((a, b) => at.get(a.id)! - at.get(b.id)!);
  }, [filtered]);
  const endless = useEndless(async () => {
    const r = await api.moreWatchVideos(watchId === ALL ? undefined : Number(watchId));
    await Promise.all([qc.invalidateQueries({ queryKey: ["clips"] }), qc.invalidateQueries({ queryKey: ["watches"] })]);
    return { added: r.added };
  }, `${watchId}|${tab}`);

  // Kiểm tra xong → tải lại nguồn và video.
  useEffect(() => {
    if (!watching) {
      qc.invalidateQueries({ queryKey: ["clips"] });
      qc.invalidateQueries({ queryKey: ["watches"] });
    }
  }, [watching, qc]);

  const check = useMutation({
    mutationFn: () => api.checkWatches(),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["state"] }),
  });

  const list = (watches.data ?? []).filter((w) => ACCOUNT_KINDS.includes(w.kind));
  const last = state.data?.last_watch_result;
  const errors = Object.keys(last?.errors ?? {}).length;

  const current = list.find((w) => String(w.id) === watchId);

  return (
    <>
      <TopBar>
        <PageTitle>{t.nav.discover}</PageTitle>
        <SectionTabs section="discover" />
        <div className="ml-auto flex flex-wrap items-center gap-3">
          <span className="hidden text-xs text-muted-foreground lg:inline" title={state.data?.refresh_every_min ? t.clips.autoCheck(state.data.refresh_every_min) : t.clips.manualCheck}>
            {t.clips.lastCheck}: {t.age(state.data?.last_watch)}
            {state.data?.next_watch ? ` · ${t.clips.next} ${t.clock(state.data.next_watch)}` : ""}
          </span>
          <Button onClick={() => check.mutate()} disabled={watching || check.isPending || list.length === 0}>
            {watching ? <Loader2 className="animate-spin" /> : <RefreshCw />}
            {watching ? t.clips.checking : t.clips.check}
          </Button>
        </div>
      </TopBar>
      <div className="mx-auto grid max-w-[1600px] gap-6 p-6 md:grid-cols-[17rem_minmax(0,1fr)]">
        <AccountsPanel api={api} watches={list} selected={watchId} onSelect={setWatchId} />

        <section className="min-w-0 space-y-4">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
            <h2 className="min-w-0 truncate text-lg font-semibold">
              {current ? (
                <Link to={`/clips/${current.id}`} className="underline-offset-4 hover:underline" title={t.account.open}>
                  {watchName(current)}
                </Link>
              ) : (
                t.following.allAccounts
              )}
            </h2>
            <div className="flex items-center gap-1 rounded-lg bg-muted/50 p-0.5">
              {TABS.map((s) => (
                <button
                  key={s}
                  type="button"
                  aria-pressed={tab === s}
                  onClick={() => setTab(s)}
                  className={cn("rounded-md px-3 py-1 text-sm transition-colors", tab === s ? "bg-background font-medium shadow-sm" : "text-muted-foreground hover:text-foreground")}
                >
                  {t.clips.tabs[s]}
                  {s === "new" && !!followed && tab === "new" ? ` (${followed.length})` : ""}
                </button>
              ))}
            </div>
            <Segmented
              label={t.clips.layout}
              value={layout}
              onChange={setLayout}
              options={LAYOUTS.map((v) => ({ value: v, label: t.clips.layouts[v] }))}
              className="ml-auto h-8"
            />
          </div>
          {(last?.error || errors > 0 || current?.last_error) && (
            <p className="text-sm text-destructive">
              {t.clips.checkError}: {current?.last_error ?? last?.error ?? errors}
            </p>
          )}

          {clips.error && <p className="text-sm text-destructive">{clips.error.message}</p>}
          {!!followed?.length && (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border bg-card/50 px-3 py-2">
              <FilterBar list={followed} value={filters} onChange={setFilters} />
              {!!shown?.length && <BulkBar key={tab} api={api} tab={tab} list={shown} />}
            </div>
          )}
          <div className={cn(layout === "grid" && tab === "hidden" ? "grid grid-cols-[repeat(auto-fill,minmax(200px,1fr))] gap-3" : "space-y-3")}>
            {clips.isLoading && Array.from({ length: 4 }, (_, i) => <Skeleton key={i} className="h-28 w-full rounded-xl" />)}
            {list.length === 0 && watches.isSuccess && <p className="py-16 text-center text-muted-foreground">{t.following.start}</p>}
            {list.length > 0 && followed?.length === 0 && <p className="py-16 text-center text-muted-foreground">{t.clips.empty[tab]}</p>}
            {!!followed?.length && shown?.length === 0 && <p className="py-16 text-center text-muted-foreground">{t.feed.noMatch}</p>}
            {layout === "list" && shown?.map((c) => <ClipCard key={c.id} api={api} clip={c} />)}
            {layout === "grid" && tab === "hidden" && shown?.map((c) => <ClipTile key={c.id} api={api} clip={c} />)}
          </div>
          {layout === "focus" && tab === "hidden" && !!shown?.length && <ClipFocus key={`${tab}-${watchId}-${JSON.stringify(filters)}`} api={api} list={shown} />}
          {layout !== "list" && tab === "new" && !!shown?.length && (
            <VideoBrowser
              key={`${watchId}-${JSON.stringify(filters)}`}
              api={api}
              groups={[{ key: "followed", clips: shown }]}
              mode={layout === "grid" ? "grid" : "quick"}
              hideSeen={false}
              onNearEnd={endless.run}
            />
          )}
          {tab === "new" && list.length > 0 && followed && !(layout === "focus" && shown?.length) && <EndlessFooter endless={endless} />}
        </section>
      </div>
    </>
  );
}
