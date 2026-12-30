import {
  ArrowClockwiseIcon,
  ArrowSquareOutIcon,
  BookmarkSimpleIcon,
  CaretLeftIcon,
  CaretRightIcon,
  CheckIcon,
  CircleNotchIcon,
  DownloadSimpleIcon,
  FileCsvIcon,
  MagnifyingGlassIcon,
  PaperPlaneTiltIcon,
  StopIcon,
  TranslateIcon,
  UserPlusIcon,
  WarningIcon,
} from "@phosphor-icons/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router";
import { ActionItem, ActionMenu, Chip, ChipRow, Empty, FilterMenu, FilterPanel, Filters, HeadRow, HeadTabs, Notice, PageHead, SearchBox, type FilterGroup } from "@/components/page";
import { ScanTable, valueOf, type TableSort } from "@/components/scan-table";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { useBrowse } from "@/components/use-browse";
import { GridSkeleton, VideoGrid } from "@/components/video-grid";
import { Viewer } from "@/components/viewer";
import { useApi, type ScanJob, type ScanMode, type ScanRow, type Site } from "@/lib/api";
import { useDubFilm } from "@/lib/dub";
import { openExternal } from "@/lib/engine";
import { LANGUAGES } from "@/lib/language";
import { SITES, asClip, saveCsv, siteOfLink } from "@/lib/scan";
import { store } from "@/lib/store";
import { holds, isLink, wordsOf } from "@/lib/text";
import { isTall } from "@/lib/video";
import { t } from "@/i18n";

const BOX = "scan-box";
const ANY = "__any__";
const LIMIT = 100;
const PAGE = 50; // rows a table page shows, like Xưởng Video
type View = "table" | "grid";
type Tab = "results" | "history";

const saved = (key: string, fallback: string) => store.get(`motio.scan.${key}`, fallback);
const save = (key: string, value: string) => store.set(`motio.scan.${key}`, value);

/** What a line asks for on one platform: an account (a link, or @name), a #hashtag, else a keyword. */
function modeOf(text: string, modes: ScanMode[]): ScanMode | null {
  const s = text.trim();
  if (isLink(s) || /^@[\w.-]+$/.test(s)) return modes.includes("account") ? "account" : null;
  if (s.startsWith("#") || s.startsWith("＃")) return modes.includes("hashtag") ? "hashtag" : modes.includes("keyword") ? "keyword" : null;
  return modes.includes("keyword") ? "keyword" : modes.includes("hashtag") ? "hashtag" : null;
}

/**
 * Scan: pick one platform, then search it (owner, 2026-12-29: "phải chọn platform rồi tìm, không tìm cùng 1 lúc").
 * Douyin and Bilibili search a keyword in Chinese, unless the switch is off. Up to 1000 videos come into a table like
 * Poiiky's Xưởng Video (# order, cover, numbers, select a range, download the selected into one Drive folder), or a
 * grid. Every finished scan is kept in History; scanning the same words again shows the views each video gained.
 */
export default function ScanPage() {
  const api = useApi()!;
  const qc = useQueryClient();
  const navigate = useNavigate();
  const { state: arrived } = useLocation();
  const options = useQuery({ queryKey: ["scan", "options"], queryFn: () => api.scanOptions() });
  const drive = useQuery({ queryKey: ["drive"], queryFn: () => api.drive() });
  const [site, setSiteState] = useState<Site>(() => {
    const s = saved("site", "youtube") as Site;
    return SITES.includes(s) ? s : "youtube";
  });
  const [text, setText] = useState(() => saved("text", ""));
  const [jobId, setJobId] = useState<string | null>(() => saved("job", "") || null);
  const [opened, setOpened] = useState<ScanJob | null>(null); // a scan opened from History
  const [tab, setTab] = useState<Tab>("results");
  const [view, setViewState] = useState<View>(() => (saved("view", "table") === "grid" ? "grid" : "table"));
  const [limit, setLimitState] = useState(() => Number(saved("limit", String(LIMIT))));
  const [translateOff, setTranslateOff] = useState(() => saved("translateOff", "0") === "1");
  const [within, setWithinState] = useState(() => Number(saved("window", "7")) || 7);
  const [days, setDays] = useState(0);
  const [language, setLanguage] = useState(ANY);
  const [title, setTitle] = useState("");
  const [sort, setSort] = useState<TableSort>({ col: "n", up: true });
  const [page, setPage] = useState(0);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [batchName, setBatchName] = useState("");
  const [notice, setNotice] = useState<{ text: string; tone: "plain" | "danger"; jobs?: boolean } | null>(null);

  const platform = options.data?.platforms.find((p) => p.site === site);
  const modes = platform?.modes ?? [];
  const translates = !!platform?.translate;
  const translate = translates && !translateOff;

  const live = useQuery({
    queryKey: ["scan", "job", jobId],
    queryFn: () => api.scan(jobId!),
    enabled: !!jobId && !opened,
    retry: false,
    refetchInterval: (q) => (q.state.data?.status === "running" || (q.state.data?.status === "done" && !q.state.data.saved) ? 1000 : false),
    refetchIntervalInBackground: true,
  });
  const job: ScanJob | undefined = opened ?? (live.data && live.data.site === site ? live.data : undefined);
  const running = live.data?.status === "running";
  const history = useQuery({ queryKey: ["scan", "history", site], queryFn: () => api.scanRuns(site), refetchInterval: running ? 5000 : false });
  // a scan that just ended is saved in History a moment later: read History again then, not only while it runs (QA
  // 2026-12-29: the finished scan showed only after reloading the page)
  const savedId = live.data?.saved ? live.data.id : null;
  useEffect(() => {
    if (savedId) qc.invalidateQueries({ queryKey: ["scan", "history"] });
  }, [savedId, qc]);

  const setSite = (s: Site) => {
    setSiteState(s);
    save("site", s);
    setOpened(null);
    setSelected(new Set());
    setPage(0);
  };
  const setView = (v: View) => {
    setViewState(v);
    save("view", v);
  };
  const setWithin = (n: number) => {
    setWithinState(n);
    save("window", String(n));
  };
  const setLimit = (n: number) => {
    setLimitState(n);
    save("limit", String(n));
  };
  const keep = (j: ScanJob) => {
    qc.setQueryData(["scan", "job", j.id], j);
    setJobId(j.id);
    save("job", j.id);
    setOpened(null);
    setSelected(new Set());
    setPage(0);
    setTab("results");
    setSort({ col: "n", up: true });
  };

  const start = useMutation({
    mutationFn: ({ what, on }: { what: string; on: Site }) => {
      const p = options.data?.platforms.find((x) => x.site === on);
      const mode = modeOf(what, p?.modes ?? []);
      if (!mode) throw new Error(t.scan.unknownLink);
      const line = mode === "hashtag" ? what.replace(/\s+/g, "") : what;
      return api.startScan({ site: on, mode, text: line, limit, keyword: "", lang: "", days: 0, translate: p?.translate ? !translateOff : undefined, window: p?.windows?.length && mode !== "account" ? within : undefined });
    },
    onSuccess: (j) => {
      keep(j);
      setNotice(null);
    },
    onError: (e) => setNotice({ text: e.message, tone: "danger" }),
  });
  const stop = () => jobId && api.stopScan(jobId).then((x) => qc.setQueryData(["scan", "job", x.id], x)).catch((e: Error) => setNotice({ text: e.message, tone: "danger" }));
  const search = (what: string, on: Site = site) => {
    const s = what.trim();
    if (!s) return;
    const link = isLink(s) ? siteOfLink(s) : null;
    if (isLink(s) && !link) return setNotice({ text: t.scan.unknownLink, tone: "danger" });
    if (link && link !== on) setSite(link);
    setText(s);
    save("text", s);
    (document.activeElement as HTMLElement | null)?.blur();
    if (running) stop();
    start.mutate({ what: s, on: link ?? on });
  };
  const again = useMutation({
    mutationFn: (id: string) => api.scanAgain(id),
    onSuccess: (j) => keep(j),
    onError: (e) => setNotice({ text: e.message, tone: "danger" }),
  });
  const open = useMutation({
    mutationFn: (id: string) => api.scanRun(id),
    onSuccess: (j) => {
      setOpened(j);
      setText(j.lines.join(" "));
      setSelected(new Set());
      setPage(0);
      setTab("results");
    },
    onError: (e) => setNotice({ text: e.message, tone: "danger" }),
  });

  // another screen sent something to scan (Trending, the Market)
  const sent = arrived as { text?: string; site?: Site } | null;
  const asked = useRef("");
  useEffect(() => {
    if (!sent?.text || !options.data || asked.current === sent.text) return;
    asked.current = sent.text;
    navigate("/scan", { replace: true });
    if (sent.site) setSite(sent.site);
    search(sent.text, sent.site ?? site);
  });

  // ---------- what is shown ----------
  const words = wordsOf(title);
  const now = Date.now() / 1000;
  const numbers = useMemo(() => new Map((job?.rows ?? []).map((r, i) => [r.id, i + 1])), [job?.rows]);
  const kept = (job?.rows ?? []).filter(
    (r) => holds(`${r.title} ${r.uploader}`, words) && (language === ANY || r.language === language) && (!days || !r.pubdate || now - r.pubdate <= days * 86_400),
  );
  const sorted = [...kept].sort((a, b) => {
    const [x, y] = [valueOf(a, sort.col, numbers.get(a.id) ?? 0), valueOf(b, sort.col, numbers.get(b.id) ?? 0)];
    const d = typeof x === "string" ? x.localeCompare(String(y)) : x - (y as number);
    return sort.up ? d : -d;
  });
  const picked = useQuery({ queryKey: ["picked"], queryFn: () => api.picked() });
  const pickedMap = useMemo(() => new Map((picked.data?.videos ?? []).map((c) => [c.id, c])), [picked.data]);
  const clips = useMemo(() => sorted.map((r) => asClip(r, pickedMap)), [sorted, pickedMap]);
  const clipMap = useMemo(() => new Map(clips.map((c) => [c.id, c])), [clips]);
  const pages = Math.max(1, Math.ceil(sorted.length / PAGE));
  const at = Math.min(page, pages - 1);
  const pageRows = sorted.slice(at * PAGE, at * PAGE + PAGE);
  const browse = useBrowse(api, view === "table" ? pageRows.map((r) => clipMap.get(r.id)!) : clips, { all: true });
  const dub = useDubFilm();
  const compared = !!job?.versus;
  const chosen = (job?.rows ?? []).filter((r) => selected.has(r.id));

  const select = (id: string, on: boolean) =>
    setSelected((s) => {
      const n = new Set(s);
      if (on) n.add(id);
      else n.delete(id);
      return n;
    });
  const selectPage = (on: boolean) =>
    setSelected((s) => {
      const n = new Set(s);
      for (const r of pageRows) on ? n.add(r.id) : n.delete(r.id);
      return n;
    });
  const selectRange = () => {
    const [a, b] = [Number(from) || 1, Number(to) || job?.rows.length || 0];
    const [lo, hi] = a <= b ? [a, b] : [b, a];
    setSelected(new Set((job?.rows ?? []).filter((r) => (numbers.get(r.id) ?? 0) >= lo && (numbers.get(r.id) ?? 0) <= hi).map((r) => r.id)));
  };

  const download = useMutation({
    mutationFn: (rows: ScanRow[]) => api.startBatch({ rows, name: batchName.trim() || job?.lines.join(" ").slice(0, 60) || "" }),
    onSuccess: (r) => {
      setNotice({ text: [t.scan.batchStarted(r.count, r.batch), r.drive ? "" : t.scan.batchLocal].filter(Boolean).join(" "), tone: "plain", jobs: true });
      setSelected(new Set());
    },
    onError: (e) => setNotice({ text: e.message, tone: "danger" }),
  });
  const keepFor = useMutation({
    mutationFn: async ({ rows, how }: { rows: ScanRow[]; how: "save" | "pick" }) => {
      for (const r of rows) await (how === "save" ? api.saveClip(r.id, r) : api.pickClip(r.id, { row: r }));
    },
    onSuccess: () => {
      setSelected(new Set());
      for (const k of ["picked", "saved"]) qc.invalidateQueries({ queryKey: [k] });
    },
    onError: (e) => setNotice({ text: e.message, tone: "danger" }),
  });
  const follow = useMutation({
    mutationFn: (j: ScanJob) => api.addWatch({ target: j.lines[0] ?? "", site: j.site }),
    onSuccess: () => {
      for (const k of ["watches", "state"]) qc.invalidateQueries({ queryKey: [k] });
    },
    onError: (e) => setNotice({ text: e.message, tone: "danger" }),
  });

  // ---------- the head ----------
  const draft = text.trim();
  const mode = modeOf(draft, modes);
  const siteName = t.market.tabs[site] ?? site;
  const reading = start.isPending || (!opened && job?.status === "running");
  const searchedAs = Object.values(job?.translated ?? {});
  const groups: FilterGroup[] = [
    { label: t.scan.days, value: String(days), onChange: (v) => setDays(Number(v)), options: (options.data?.days ?? [0, 7, 30, 90]).map((d): [string, string] => [String(d), t.scan.daysOption(d)]) },
    {
      label: t.page.language,
      hint: t.page.languageHint,
      value: language,
      onChange: setLanguage,
      options: [[ANY, t.page.anyLanguage] as [string, string], ...LANGUAGES.map((l): [string, string] => [l, t.page.languages[l] ?? l])],
    },
  ];
  const changed = [days !== 0, language !== ANY, words.length > 0].filter(Boolean).length;
  const status = !job
    ? null
    : reading
      ? job.message ?? t.scan.reading
      : job.status === "stopped"
        ? t.scan.stopped(kept.length)
        : kept.length < job.rows.length
          ? t.scan.foundOf(kept.length, job.rows.length)
          : t.scan.found(kept.length);
  const ago = (ts: number) => t.since(ts, "long");

  return (
    <>
      <PageHead>
        <HeadRow>
          <ChipRow label={t.scan.pickPlatform}>
            {/* Douyin's words come from Trending (owner, 2026-12-30): its chip shows only for a scan opened there */}
            {SITES.filter((s) => s !== "douyin" || site === "douyin").map((s) => (
              <Chip key={s} on={site === s} onClick={() => setSite(s)}>
                {t.market.tabs[s] ?? s}
                {!!history.data?.counts[s] && site !== s && <span className="font-normal text-ink-3">{history.data.counts[s]}</span>}
              </Chip>
            ))}
          </ChipRow>
        </HeadRow>
        <HeadRow className="flex-wrap gap-2.5">
          <SearchBox wide id={BOX} autoFocus={!jobId} value={text} onChange={setText} onSubmit={() => search(draft)} placeholder={t.scan.boxFor(siteName)} label={t.scan.boxLabel} />
          {draft && mode && <span className="shrink-0 text-[13px] text-ink-3">{t.scan.modes[mode]}</span>}
          {translates && (
            <label className="flex shrink-0 items-center gap-2 text-[13.5px]" title={options.data?.translate_ready ? t.scan.translateHint : t.scan.translateNoKey}>
              <Switch checked={translate} onCheckedChange={(on) => { setTranslateOff(!on); save("translateOff", on ? "0" : "1"); }} disabled={!options.data?.translate_ready} />
              <TranslateIcon className="size-4 text-ink-3" />
              {t.scan.translate}
            </label>
          )}
          {!!platform?.windows?.length && mode !== "account" && (
            <FilterMenu label={t.scan.window} value={String(within)} onChange={(v) => setWithin(Number(v))} options={platform.windows.map((n): [string, string] => [String(n), t.scan.windowOption(n)])} />
          )}
          <FilterMenu label={t.scan.count} value={String(limit)} onChange={(v) => setLimit(Number(v))} options={(options.data?.limits ?? [50, 100]).map((n): [string, string] => [String(n), t.scan.countOption(n)])} />
          {running ? (
            <Button variant="secondary" onClick={stop}>
              <StopIcon weight="fill" />
              {t.scan.stop}
            </Button>
          ) : (
            <Button onClick={() => search(draft)} disabled={!draft || !mode || !options.data || start.isPending}>
              {t.scan.start}
            </Button>
          )}
        </HeadRow>
        {translates && !options.data?.translate_ready && <p className="px-4 pb-2 text-[12.5px] text-ink-3 min-[1140px]:pl-5">{t.scan.translateNoKey}</p>}
        <HeadRow>
          <HeadTabs<Tab>
            label={siteName}
            value={tab}
            onChange={setTab}
            tabs={[
              { id: "results", label: t.scan.tabs.results, count: job?.rows.length },
              { id: "history", label: t.scan.tabs.history, count: history.data?.runs.length },
            ]}
          />
          {tab === "results" && (
            <Filters>
              <FilterMenu<View> label={t.scan.viewLabel} value={view} onChange={setView} options={[["table", t.scan.views.table], ["grid", t.scan.views.grid]]} />
              <FilterMenu
                label={t.market.sort}
                value={`${sort.col}`}
                onChange={(c) => setSort({ col: c as TableSort["col"], up: c === "n" })}
                options={[
                  ["n", t.scan.cols.n],
                  ["hot", t.following.sorts.hot],
                  ["posted", t.following.sorts.new],
                  ["views", t.market.sorts.views],
                  ...(compared ? [["gain", t.scan.sortGain] as [string, string]] : []),
                ]}
              />
              <FilterPanel groups={groups} changed={changed} onReset={() => { setDays(0); setLanguage(ANY); setTitle(""); }}>
                <label className="block">
                  <span className="mb-2 block text-[12.5px] leading-4 text-ink-3">{t.scan.titleWords}</span>
                  <Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder={t.scan.titleWordsPlaceholder} />
                </label>
              </FilterPanel>
              <ActionMenu label={t.scan.more}>
                <ActionItem disabled={!kept.length} onClick={() => saveCsv(sorted)}>
                  <FileCsvIcon />
                  {t.scan.csv(kept.length)}
                </ActionItem>
                {job?.mode === "account" && (
                  <ActionItem onClick={() => follow.mutate(job)} disabled={follow.isPending || follow.isSuccess}>
                    {follow.isSuccess ? <CheckIcon /> : <UserPlusIcon />}
                    {follow.isSuccess ? t.scan.followed : t.scan.follow}
                  </ActionItem>
                )}
                {job?.mode === "account" && isLink(job.lines[0]) && (
                  <ActionItem onClick={() => openExternal(job.lines[0])}>
                    <ArrowSquareOutIcon />
                    {t.following.openPage}
                  </ActionItem>
                )}
              </ActionMenu>
            </Filters>
          )}
        </HeadRow>
        {tab === "results" && job && (
          <HeadRow className="flex-wrap gap-x-4 gap-y-1 text-[13px] text-ink-3">
            {status && <span>{reading && <CircleNotchIcon className="mr-1 inline size-3.5 animate-spin" />}{status}</span>}
            {searchedAs.length > 0 && <span>{t.scan.searchedAs(searchedAs.join(", "))}</span>}
            {job.versus && <span>{t.scan.compared(ago(job.versus.at))}</span>}
          </HeadRow>
        )}
      </PageHead>

      {tab === "history" ? (
        <section aria-label={t.scan.tabs.history} className="px-4 pb-8 min-[1140px]:pr-6 min-[1140px]:pl-5">
          {!history.data?.runs.length ? (
            <Empty title={t.scan.historyEmpty} />
          ) : (
            <ul className="divide-y divide-line">
              {history.data.runs.map((r) => (
                <li key={r.id} className="flex items-center gap-3 py-3">
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-[15px] font-medium">
                      {r.lines.join(", ")}
                      {Object.values(r.translated).length > 0 && <span className="ml-2 font-normal text-ink-3">{Object.values(r.translated).join(", ")}</span>}
                    </p>
                    <p className="text-[13px] text-ink-3">
                      {t.scan.modes[r.mode]} · {t.scan.historyRun(r.total, ago(r.finished_at ?? r.created_at))}
                    </p>
                  </div>
                  <Button variant="secondary" size="sm" onClick={() => open.mutate(r.id)} disabled={open.isPending}>
                    {t.scan.openRun}
                  </Button>
                  <Button size="sm" title={t.scan.runAgainHint} onClick={() => again.mutate(r.id)} disabled={again.isPending || running}>
                    <ArrowClockwiseIcon weight="bold" />
                    {t.scan.runAgain}
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </section>
      ) : (
        <section aria-label={siteName} aria-busy={reading}>
          {(notice || (!!job?.errors.length && job.rows.length > 0)) && (
            <div className="px-4 pb-4 min-[1140px]:pr-6 min-[1140px]:pl-5">
              <Notice
                tone={notice?.tone ?? "danger"}
                icon={notice?.tone === "plain" ? <DownloadSimpleIcon weight="bold" className="size-[18px]" /> : <WarningIcon weight="bold" className="size-[18px]" />}
                action={notice?.jobs && <Button variant="secondary" size="sm" onClick={() => navigate("/jobs")}>{t.scan.openJobs}</Button>}
              >
                {notice?.text ?? job?.errors.join(" · ")}
              </Notice>
            </div>
          )}
          {selected.size > 0 || (job && job.rows.length > 0 && view === "table") ? (
            <div className="flex flex-wrap items-center gap-2 px-4 pb-3 text-[13.5px] min-[1140px]:pr-6 min-[1140px]:pl-5">
              <span className="text-ink-3">{t.scan.range}</span>
              <Input aria-label={t.scan.range} inputMode="numeric" value={from} onChange={(e) => setFrom(e.target.value.replace(/\D/g, ""))} placeholder="1" className="h-8 w-16" />
              <span className="text-ink-3">{t.scan.rangeTo}</span>
              <Input aria-label={t.scan.rangeTo} inputMode="numeric" value={to} onChange={(e) => setTo(e.target.value.replace(/\D/g, ""))} placeholder={String(job?.rows.length ?? "")} className="h-8 w-16" />
              <Button variant="secondary" size="sm" onClick={selectRange} disabled={!job?.rows.length}>
                {t.scan.rangeGo}
              </Button>
              {selected.size > 0 && (
                <>
                  <span className="ml-2 font-medium">{t.scan.selected(selected.size)}</span>
                  <Input aria-label={t.scan.batchName} title={t.scan.batchHint} value={batchName} onChange={(e) => setBatchName(e.target.value)} placeholder={job?.lines.join(" ").slice(0, 40) || t.scan.batchName} className="h-8 w-44" />
                  <Button size="sm" onClick={() => download.mutate(chosen)} disabled={download.isPending}>
                    <DownloadSimpleIcon weight="bold" />
                    {t.scan.download(chosen.length)}
                  </Button>
                  <Button variant="secondary" size="sm" onClick={() => keepFor.mutate({ rows: chosen, how: "save" })} disabled={keepFor.isPending}>
                    <BookmarkSimpleIcon weight="bold" />
                    {t.scan.saveSome(chosen.length)}
                  </Button>
                  <Button variant="secondary" size="sm" onClick={() => keepFor.mutate({ rows: chosen, how: "pick" })} disabled={keepFor.isPending}>
                    <PaperPlaneTiltIcon weight="bold" />
                    {t.scan.pickSome(chosen.length)}
                  </Button>
                  <Button variant="ghost" size="sm" onClick={() => setSelected(new Set())}>
                    {t.scan.clear}
                  </Button>
                </>
              )}
              {!drive.data?.signed_in && selected.size > 0 && <span className="text-[12.5px] text-ink-3">{t.scan.batchLocal}</span>}
            </div>
          ) : null}
          {reading && !job?.rows.length ? (
            <GridSkeleton tall={isTall(site)} />
          ) : !job ? (
            <Empty title={t.scan.startTitle}>
              <p>{t.scan.startText}</p>
            </Empty>
          ) : !job.rows.length ? (
            <Empty
              icon={job.errors.length ? <WarningIcon /> : <MagnifyingGlassIcon />}
              title={job.errors.length ? t.market.failed(siteName) : job.status === "stopped" ? t.scan.stoppedEmpty : t.scan.none(job.mode === "account" ? "" : job.lines[0])}
            >
              {job.errors.join(" · ")}
            </Empty>
          ) : !kept.length ? (
            <Empty icon={<MagnifyingGlassIcon />} title={t.scan.noneMatch(job.rows.length)} action={<Button variant="secondary" onClick={() => { setDays(0); setLanguage(ANY); setTitle(""); }}>{t.scan.showAll}</Button>} />
          ) : view === "table" ? (
            <>
              <ScanTable
                rows={pageRows}
                numbers={numbers}
                clips={clipMap}
                selected={selected}
                onSelect={select}
                onSelectPage={selectPage}
                sort={sort}
                onSort={setSort}
                onOpen={browse.show}
                compared={compared}
                cursor={browse.keyed ? browse.clip?.id : undefined}
              />
              {pages > 1 && (
                <div className="flex items-center justify-center gap-2 py-5 text-[13.5px] text-ink-2">
                  <Button variant="ghost" size="sm" aria-label={t.scan.prev} disabled={at === 0} onClick={() => setPage(at - 1)}>
                    <CaretLeftIcon weight="bold" />
                  </Button>
                  {t.scan.pageOf(at + 1, pages)}
                  <Button variant="ghost" size="sm" aria-label={t.scan.next} disabled={at >= pages - 1} onClick={() => setPage(at + 1)}>
                    <CaretRightIcon weight="bold" />
                  </Button>
                </div>
              )}
            </>
          ) : (
            <VideoGrid browse={browse} tall={isTall(site)} byline={job.mode !== "account"} onDub={dub} />
          )}
        </section>
      )}
      {browse.open && <Viewer browse={browse} onDub={dub} />}
    </>
  );
}

