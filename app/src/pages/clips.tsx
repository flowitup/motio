import {
  ArrowSquareOutIcon,
  ArrowsClockwiseIcon,
  CalendarBlankIcon,
  CircleNotchIcon,
  EyeIcon,
  EyeSlashIcon,
  PauseIcon,
  PlayIcon,
  PlusIcon,
  TrashIcon,
  UserPlusIcon,
  UsersThreeIcon,
  WarningIcon,
} from "@phosphor-icons/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useLocation, useNavigate } from "react-router";
import { ConfirmAction } from "@/components/confirm-action";
import { EndlessFooter, useEndless } from "@/components/endless";
import { ActionItem, ActionMenu, Chip, ChipRow, Empty, FilterButton, FilterMenu, FilterPanel, Filters, HeadRow, HeadTabs, Notice, PageHead, PanelItem, PanelTitle, SearchBox } from "@/components/page";
import { Button } from "@/components/ui/button";
import { useBrowse } from "@/components/use-browse";
import { GridSkeleton, VideoGrid } from "@/components/video-grid";
import { Viewer } from "@/components/viewer";
import { useApi, type Api, type Clip, type Site, type Watch, type WatchKind } from "@/lib/api";
import { useDubFilm } from "@/lib/dub";
import { openExternal } from "@/lib/engine";
import { languageOptions } from "@/lib/language";
import { forget } from "@/lib/seen";
import { useGlow } from "@/lib/shell";
import { useStableOrder } from "@/lib/stable-order";
import { store } from "@/lib/store";
import { holds, isLink, matches, wordsOf } from "@/lib/text";
import { cn } from "@/lib/utils";
import { coverOf } from "@/lib/video";
import { ACCOUNT_KINDS, watchName } from "@/lib/watch";
import { t } from "@/i18n";

type Tab = "new" | "hidden";
type Sort = "hot" | "new";
const ALL = "";
const SEARCH = "follow-search";
const BELOW = [20, 30, 40, 50, 60]; // "hide what is under hot …" choices
const MIN_HOT = [0, 30, 50, 70];
const WITHIN = [0, 24, 72, 168]; // hours, 0 = any time

type Narrow = { topic: string; language: string; minHot: number; within: number };
const NOTHING: Narrow = { topic: ALL, language: ALL, minHot: 0, within: 0 };

/** Keep the videos that match the filters: topic, title language, how hot, how recent. */
function narrow(list: Clip[], f: Narrow, now = Date.now() / 1000): Clip[] {
  return list.filter(
    (c) =>
      (!f.topic || c.category === f.topic) &&
      (!f.language || c.language === f.language) &&
      (!f.minHot || (c.hot ?? 0) >= f.minHot) &&
      (!f.within || now - (c.pubdate ?? c.first_seen) <= f.within * 3600),
  );
}

/** An account's round picture: its newest video's cover (the engine keeps no portrait), or its first letter. */
function Face({ name, picture }: { name: string; picture?: string | null }) {
  const [gone, setGone] = useState<string | null>(null);
  return (
    <span className="grid size-8 shrink-0 place-items-center overflow-hidden rounded-full bg-fill text-[13px] font-semibold text-ink-2 min-[1140px]:size-9">
      {picture && gone !== picture ? (
        <img src={picture} alt="" referrerPolicy="no-referrer" onError={() => setGone(picture)} className="size-full object-cover" />
      ) : (
        [...name.replace(/^@/, "")][0]?.toUpperCase()
      )}
    </span>
  );
}

function AccountRow({ face, name, line, count, on, dim, onClick, menu }: {
  face: ReactNode;
  name: string;
  line: ReactNode;
  count: number;
  on: boolean;
  dim?: boolean;
  onClick: () => void;
  menu?: ReactNode;
}) {
  return (
    <li className="group/row relative">
      <button
        type="button"
        aria-pressed={on}
        onClick={onClick}
        className={cn("flex w-full items-center gap-1.5 rounded-xl py-2 pr-1.5 pl-2 text-left transition-colors focus-visible:-outline-offset-2 min-[1140px]:gap-2.5 min-[1140px]:pr-2", on ? "bg-fill" : "hover:bg-white/5", dim && "opacity-55")}
      >
        {face}
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm font-medium">{name}</span>
          <span className="block truncate text-[12.5px] leading-[17px] text-ink-3">{line}</span>
        </span>
        {count > 0 && <span className={cn("shrink-0 text-right text-[12.5px] font-semibold", menu && "group-focus-within/row:opacity-0 group-hover/row:opacity-0")}>{count}</span>}
      </button>
      {menu && <span className="absolute top-1/2 right-1 -translate-y-1/2 opacity-0 transition-opacity group-focus-within/row:opacity-100 group-hover/row:opacity-100 has-data-popup-open:opacity-100">{menu}</span>}
    </li>
  );
}

/** The followed accounts, in a column beside their videos, chosen one at a time. */
function Accounts({ api, watches, pictures, selected, onSelect, onError }: {
  api: Api;
  watches: Watch[];
  pictures: Map<number, string>;
  selected: string;
  onSelect: (id: string) => void;
  onError: (message: string | null) => void;
}) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [removing, setRemoving] = useState<Watch | null>(null);
  const changed = () => {
    onError(null);
    for (const k of ["watches", "state", "clips"]) qc.invalidateQueries({ queryKey: [k] });
  };
  const patch = useMutation({
    mutationFn: ({ id, enabled }: { id: number; enabled: boolean }) => api.patchWatch(id, { enabled }),
    onSuccess: changed,
    onError: (e) => onError(e.message),
  });
  const remove = useMutation({
    mutationFn: (id: number) => api.deleteWatch(id),
    onSuccess: (_, id) => {
      if (selected === String(id)) onSelect(ALL);
      changed();
    },
    onError: (e) => onError(e.message),
  });
  const total = watches.reduce((n, w) => n + (w.enabled ? w.new_count : 0), 0);
  const broken = watches.filter((w) => w.enabled && w.last_error).length;
  return (
    <aside aria-label={t.following.accounts} className="sticky top-28 max-h-[calc(100dvh-112px)] self-start overflow-y-auto pb-6 pl-2 [scrollbar-width:none] min-[1140px]:pl-3.5">
      <ul className="grid grid-cols-1 gap-0.5">
        <AccountRow
          face={
            <span className="grid size-8 shrink-0 place-items-center rounded-full bg-fill text-ink-2 min-[1140px]:size-9">
              <UsersThreeIcon className="size-5" />
            </span>
          }
          name={t.following.all}
          line={
            <>
              <span className={cn(broken > 0 && "max-[1139px]:hidden")}>
                {t.following.accountsCount(watches.length)}
                {broken > 0 && " · "}
              </span>
              {broken > 0 && <span className="text-danger">{t.following.failedCount(broken)}</span>}
            </>
          }
          count={total}
          on={selected === ALL}
          onClick={() => onSelect(ALL)}
        />
        {watches.map((w) => {
          const name = watchName(w);
          return (
            <AccountRow
              key={w.id}
              face={<Face name={name} picture={pictures.get(w.id)} />}
              name={name}
              line={
                !w.enabled ? (
                  t.following.paused
                ) : w.last_error ? (
                  <span className="text-danger" title={w.last_error}>
                    {t.following.failed}
                  </span>
                ) : (
                  <>
                    {/* the narrowest window keeps the age; the platform is on the chips above */}
                    <span className="max-[1139px]:hidden">{t.clips.sites[w.site] ?? w.site} · </span>
                    {w.last_checked ? t.age(w.last_checked) : t.following.notChecked}
                  </>
                )
              }
              count={w.enabled ? w.new_count : 0}
              on={selected === String(w.id)}
              dim={!w.enabled}
              onClick={() => onSelect(String(w.id))}
              menu={
                <ActionMenu label={t.following.actions(name)} className="h-[30px] bg-raised px-1.5">
                  <ActionItem onClick={() => navigate(`/clips/${w.id}`)}>
                    <CalendarBlankIcon />
                    {t.following.byDay}
                  </ActionItem>
                  {/^https?:/.test(w.target) && (
                    <ActionItem onClick={() => openExternal(w.target)}>
                      <ArrowSquareOutIcon />
                      {t.following.openPage}
                    </ActionItem>
                  )}
                  <ActionItem onClick={() => patch.mutate({ id: w.id, enabled: !w.enabled })}>
                    {w.enabled ? <PauseIcon /> : <PlayIcon />}
                    {w.enabled ? t.following.pause : t.following.resume}
                  </ActionItem>
                  <ActionItem danger rule onClick={() => setRemoving(w)}>
                    <TrashIcon />
                    {t.following.remove}
                  </ActionItem>
                </ActionMenu>
              }
            />
          );
        })}
      </ul>
      <button
        type="button"
        onClick={() => document.getElementById(SEARCH)?.focus()}
        className="mt-1 flex w-full items-center gap-1.5 rounded-xl p-2 text-left text-sm font-medium text-ink-2 transition-colors hover:bg-white/5 hover:text-white focus-visible:-outline-offset-2 min-[1140px]:gap-2.5"
      >
        <span className="grid size-8 place-items-center rounded-full bg-fill min-[1140px]:size-9">
          <PlusIcon weight="bold" className="size-4" />
        </span>
        {t.following.add}
      </button>
      <ConfirmAction
        open={!!removing}
        onOpenChange={(o) => !o && setRemoving(null)}
        title={t.following.removeTitle}
        body={removing ? t.following.removeBody(watchName(removing)) : ""}
        confirm={t.following.remove}
        icon={<TrashIcon />}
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

/** Hide many videos at once (all that are shown, or those under a hot threshold), or show the hidden ones again. */
function BulkMenu({ api, tab, list, onError }: { api: Api; tab: Tab; list: Clip[]; onError: (message: string | null) => void }) {
  const qc = useQueryClient();
  const run = useMutation({
    mutationFn: (ids: string[]) => Promise.all(ids.map((id) => api.setClipStatus(id, tab === "hidden" ? "new" : "hidden"))),
    onSuccess: (_, ids) => {
      onError(null);
      if (tab === "hidden") forget("skipped", ...ids);
    },
    onError: (e) => onError(e.message),
    onSettled: () => {
      for (const k of ["clips", "watches"]) qc.invalidateQueries({ queryKey: [k] });
    },
  });
  const ids = (l: Clip[]) => l.map((c) => c.id);
  if (tab === "hidden")
    return (
      <ActionMenu label={t.following.bulk}>
        <ActionItem disabled={!list.length || run.isPending} onClick={() => run.mutate(ids(list))}>
          <EyeIcon />
          {t.following.showAll(list.length)}
        </ActionItem>
      </ActionMenu>
    );
  const under = BELOW.map((n) => ({ n, low: list.filter((c) => c.hot != null && c.hot < n) })).filter((x) => x.low.length);
  return (
    <ActionMenu label={t.following.bulk}>
      <ActionItem disabled={!list.length || run.isPending} onClick={() => run.mutate(ids(list))}>
        <EyeSlashIcon />
        {t.following.hideAll(list.length)}
      </ActionItem>
      {under.map(({ n, low }, i) => (
        <ActionItem key={n} rule={i === 0} disabled={run.isPending} onClick={() => run.mutate(ids(low))}>
          {t.following.hideBelow(n, low.length)}
        </ActionItem>
      ))}
    </ActionMenu>
  );
}

/** Following: the accounts the owner follows and what they posted since the last look. */
export default function ClipsPage() {
  const api = useApi()!;
  const qc = useQueryClient();
  const navigate = useNavigate();
  const dub = useDubFilm();
  const { state: arrived } = useLocation();
  const [tab, setTabState] = useState<Tab>("new");
  const [site, setSite] = useState<string>(ALL);
  const [watchId, setWatchId] = useState<string>(ALL);
  const [sort, setSortState] = useState<Sort>(() => (store.get("motio.following.sort", "hot") === "new" ? "new" : "hot"));
  const [filters, setFilters] = useState<Narrow>(NOTHING);
  const [q, setQ] = useState("");
  const [failed, setFailed] = useState<string | null>(null);

  const watches = useQuery({ queryKey: ["watches"], queryFn: () => api.watches() });
  const state = useQuery({
    queryKey: ["state"],
    queryFn: () => api.state(),
    refetchInterval: (query) => (query.state.data?.watching ? 1_500 : 30_000),
    refetchIntervalInBackground: true,
  });
  const watching = !!state.data?.watching;
  const clips = useQuery({
    queryKey: ["clips", tab, watchId, sort],
    queryFn: () => api.clips(tab, watchId ? Number(watchId) : undefined, sort),
  });
  // a check that ends brings new videos and new counts
  useEffect(() => {
    if (watching) return;
    qc.invalidateQueries({ queryKey: ["clips"] });
    qc.invalidateQueries({ queryKey: ["watches"] });
  }, [watching, qc]);

  const top = () => document.querySelector("main")?.scrollTo(0, 0);
  const choose = (id: string) => {
    setWatchId(id);
    top();
  };
  const accounts = (watches.data ?? []).filter((w) => ACCOUNT_KINDS.includes(w.kind));
  const sites = [...new Set(accounts.map((w) => w.site))];
  const listed = accounts.filter((w) => !site || w.site === site);
  const current = accounts.find((w) => String(w.id) === watchId);

  const add = useMutation({
    mutationFn: (body: { target: string; site: Site }) => api.addWatch(body),
    onSuccess: (w) => {
      setQ("");
      setFailed(null);
      setSite(ALL);
      choose(String(w.id));
      document.getElementById(SEARCH)?.blur(); // closes its panel: the new account's videos are under it
      for (const k of ["watches", "state", "clips"]) qc.invalidateQueries({ queryKey: [k] });
    },
    onError: (e) => setFailed(e.message),
  });
  const follow = (target: string, on: Site = "youtube") => !add.isPending && add.mutate({ target, site: on });
  // "Follow this account" on another screen brings the link here
  const link = (arrived as { follow?: string } | null)?.follow;
  const asked = useRef("");
  useEffect(() => {
    if (!link || asked.current === link) return;
    asked.current = link;
    navigate("/clips", { replace: true });
    setQ(link);
    follow(link);
  });
  const check = useMutation({
    mutationFn: () => api.checkWatches(),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["state"] }),
    onError: (e) => setFailed(e.message),
  });

  // clips of the lists and searches followed before 29/12 stay out
  const ofAccounts = (list: Clip[]) => list.filter((c) => (!c.watch_kind || ACCOUNT_KINDS.includes(c.watch_kind as WatchKind)) && (!site || c.site === site));
  const followed = ofAccounts(clips.data ?? []);
  const pictures = useRef(new Map<number, string>());
  for (const c of clips.data ?? []) {
    const picture = coverOf(c, "card");
    if (c.watch_id != null && picture && !pictures.current.has(c.watch_id)) pictures.current.set(c.watch_id, picture);
  }
  const words = wordsOf(q);
  const videos = useStableOrder(
    narrow(followed, filters).filter((c) => matches(c, words)),
    [tab, watchId, site, sort, JSON.stringify(filters), words.join(" ")].join("|"),
  );
  const endless = useEndless(async () => {
    const r = await api.moreWatchVideos(watchId ? Number(watchId) : undefined);
    await Promise.all(["clips", "watches"].map((k) => qc.invalidateQueries({ queryKey: [k] })));
    // only what matches the filters counts: a filter that no older video matches must not read an account to its end
    const now = narrow(ofAccounts(qc.getQueryData<Clip[]>(["clips", tab, watchId, sort]) ?? []), filters).length;
    return { added: now > narrow(followed, filters).length ? r.added : 0 };
  }, [watchId, tab, site, JSON.stringify(filters)].join("|"));
  const loads = tab === "new" && accounts.length > 0 && clips.isSuccess && !words.length;
  const browse = useBrowse(api, videos, { hidden: tab === "hidden", onNearEnd: loads ? endless.run : undefined });
  useGlow(browse.shown[0] && coverOf(browse.shown[0], "card"));

  const topics = [...new Set(followed.map((c) => c.category).filter((x): x is string => !!x))].sort();
  const languages = languageOptions(followed, t.page.anyLanguage, ALL);
  const set = (patch: Partial<Narrow>) => {
    setFilters((f) => ({ ...f, ...patch }));
    top();
  };
  const narrowed = Object.keys(NOTHING).filter((k) => filters[k as keyof Narrow] !== NOTHING[k as keyof Narrow]).length;
  const reset = () => {
    setFilters(NOTHING);
    setQ("");
  };

  const text = q.trim();
  const named = words.length ? accounts.filter((w) => holds(watchName(w), words)).slice(0, 5) : [];
  const handle = /^@?([\w.-]{2,30})$/.exec(text)?.[1]; // the only site that is followed by name alone is TikTok
  const checkHint = watching
    ? t.following.checking
    : [state.data?.last_watch ? t.following.check(t.age(state.data.last_watch)) : t.following.checkNow, state.data?.next_watch && t.following.next(t.clock(state.data.next_watch))].filter(Boolean).join(", ");
  // an account that failed says so in its row, and why once it is chosen
  const problem = failed ?? clips.error?.message ?? watches.error?.message ?? current?.last_error ?? state.data?.last_watch_result?.error ?? null;
  const none = watches.isSuccess && !accounts.length;
  const first = clips.isLoading || (watching && !followed.length);

  let panel: ReactNode = <PanelTitle>{t.following.hint}</PanelTitle>;
  if (isLink(text) || text)
    panel = (
      <>
        {named.map((w) => (
          <PanelItem
            key={w.id}
            onClick={() => {
              setQ("");
              setSite(ALL);
              choose(String(w.id));
            }}
          >
            <Face name={watchName(w)} picture={pictures.current.get(w.id)} />
            <span className="min-w-0 truncate">{watchName(w)}</span>
          </PanelItem>
        ))}
        {isLink(text) ? (
          <PanelItem data-stay disabled={add.isPending} onClick={() => follow(text)}>
            {add.isPending ? <CircleNotchIcon className="animate-spin" /> : <UserPlusIcon />}
            {t.market.linkFollow}
          </PanelItem>
        ) : (
          handle && (
            <PanelItem data-stay disabled={add.isPending} onClick={() => follow(handle, "tiktok")}>
              {add.isPending ? <CircleNotchIcon className="animate-spin" /> : <UserPlusIcon />}
              <span className="min-w-0 truncate">{t.following.followTiktok(handle)}</span>
            </PanelItem>
          )
        )}
        {!named.length && !isLink(text) && !handle && <PanelTitle>{t.following.hint}</PanelTitle>}
      </>
    );

  return (
    <>
      <PageHead>
        <HeadRow>
          <HeadTabs<Tab>
            label={t.nav.clips}
            value={tab}
            onChange={(x) => {
              setTabState(x);
              top();
            }}
            tabs={[
              { id: "new", label: t.following.tabs.new },
              { id: "hidden", label: t.following.tabs.hidden },
            ]}
          />
          <SearchBox
            id={SEARCH}
            value={q}
            onChange={(v) => {
              setQ(v);
              setFailed(null);
            }}
            onSubmit={() => isLink(text) && follow(text)}
            placeholder={t.following.search}
            label={t.following.searchLabel}
          >
            {panel}
          </SearchBox>
        </HeadRow>
        <HeadRow>
          {sites.length > 1 ? (
            <ChipRow label={t.following.platforms}>
              <Chip on={!site} onClick={() => (setSite(ALL), choose(ALL))}>
                {t.market.all}
              </Chip>
              {sites.map((s) => (
                <Chip key={s} on={site === s} onClick={() => (setSite(site === s ? ALL : s), choose(ALL))}>
                  {t.clips.sites[s] ?? s}
                </Chip>
              ))}
            </ChipRow>
          ) : (
            <p className="min-w-0 truncate text-[13.5px] leading-[34px] text-[#B4B7C2]">{none ? "" : checkHint}</p>
          )}
          {!none && (
            <Filters>
              <FilterMenu
                label={t.market.sort}
                value={sort}
                onChange={(s) => {
                  setSortState(s);
                  store.set("motio.following.sort", s);
                  top();
                }}
                options={[
                  ["hot", t.following.sorts.hot],
                  ["new", t.following.sorts.new],
                ]}
              />
              <FilterPanel
                changed={narrowed}
                onReset={() => setFilters(NOTHING)}
                groups={[
                  { label: t.page.within, value: String(filters.within), onChange: (v) => set({ within: Number(v) }), options: WITHIN.map((h): [string, string] => [String(h), h ? t.page.withinHours(h) : t.page.anyTime]) },
                  { label: t.page.minHot, hint: t.video.hotHint, value: String(filters.minHot), onChange: (v) => set({ minHot: Number(v) }), options: MIN_HOT.map((n): [string, string] => [String(n), n ? t.page.hotFrom(n) : t.page.anyHot]) },
                  ...(languages.length > 2 || filters.language ? [{ label: t.page.language, hint: t.page.languageHint, value: filters.language, onChange: (v: string) => set({ language: v }), options: languages }] : []),
                  ...(topics.length > 0 ? [{ label: t.page.topic, value: filters.topic, onChange: (v: string) => set({ topic: v }), options: [[ALL, t.page.anyTopic], ...topics.map((x): [string, string] => [x, x])] as [string, string][] }] : []),
                ]}
              />
              <BulkMenu api={api} tab={tab} list={browse.shown} onError={setFailed} />
              <FilterButton onClick={() => check.mutate()} disabled={watching || check.isPending} className="px-2" title={checkHint} aria-label={checkHint}>
                <ArrowsClockwiseIcon className={cn("size-[18px]", watching && "animate-spin")} />
              </FilterButton>
            </Filters>
          )}
        </HeadRow>
      </PageHead>
      {none ? (
        <>
          {problem && <Problem>{problem}</Problem>}
          <Empty icon={<UsersThreeIcon />} title={t.following.none} action={<Button onClick={() => document.getElementById(SEARCH)?.focus()}>{t.following.paste}</Button>}>
            {t.following.noneText}
          </Empty>
        </>
      ) : (
        <div className="grid grid-cols-[208px_minmax(0,1fr)] min-[1140px]:grid-cols-[252px_minmax(0,1fr)]">
          <Accounts api={api} watches={listed} pictures={pictures.current} selected={watchId} onSelect={choose} onError={setFailed} />
          <section aria-label={current ? watchName(current) : t.following.all} className="min-w-0">
            {problem && <Problem>{problem}</Problem>}
            {first || (loads && !browse.shown.length && !narrowed && !endless.idle && !endless.error) ? (
              <GridSkeleton />
            ) : browse.shown.length ? (
              <VideoGrid browse={browse} byline={!current} onDub={dub} />
            ) : followed.length && (narrowed || words.length) ? (
              <Empty title={t.page.noMatch} action={<Button variant="secondary" onClick={reset}>{t.page.resetFilters}</Button>} />
            ) : (
              <Empty
                icon={tab === "new" ? <UsersThreeIcon /> : <EyeSlashIcon />}
                title={tab === "new" ? t.following.nothingNew : t.following.nothingHidden}
                action={
                  tab === "new" && (
                    <Button variant="secondary" onClick={() => check.mutate()} disabled={watching || check.isPending}>
                      <ArrowsClockwiseIcon weight="bold" className={cn(watching && "animate-spin")} />
                      {watching ? t.following.checking : t.following.checkNow}
                    </Button>
                  )
                }
              />
            )}
            {loads && !first && (browse.shown.length > 0 || !endless.idle) && <EndlessFooter endless={endless} />}
          </section>
        </div>
      )}
      {browse.open && <Viewer browse={browse} onDub={dub} />}
    </>
  );
}

const Problem = ({ children }: { children: ReactNode }) => (
  <div className="px-4 pb-4 min-[1140px]:pr-6 min-[1140px]:pl-5">
    <Notice tone="danger" icon={<WarningIcon weight="bold" className="size-[18px]" />}>
      {children}
    </Notice>
  </div>
);
