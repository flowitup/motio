import { ArrowSquareOutIcon, CheckIcon, CircleNotchIcon, FileCsvIcon, MagnifyingGlassIcon, StopIcon, UserPlusIcon, WarningIcon } from "@phosphor-icons/react";
import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useLocation, useNavigate } from "react-router";
import { EndlessFooter, useEndless } from "@/components/endless";
import { ActionItem, ActionMenu, Chip, ChipRow, Empty, FilterMenu, FilterPanel, Filters, HeadRow, Notice, PageHead, PanelItem, PanelTitle, SearchBox, type FilterGroup } from "@/components/page";
import { RisingChips, RisingPanel } from "@/components/rising-searches";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useBrowse } from "@/components/use-browse";
import { GridSkeleton, VideoGrid } from "@/components/video-grid";
import { Viewer } from "@/components/viewer";
import { useApi, type ScanJob, type ScanMode, type ScanRow, type Site } from "@/lib/api";
import { useDubFilm } from "@/lib/dub";
import { openExternal } from "@/lib/engine";
import { LANGUAGES } from "@/lib/language";
import { SITES, asClip, inChina, planScans, saveCsv, siteOfLink, sitesWith } from "@/lib/scan";
import { useGlow } from "@/lib/shell";
import { useStableOrder } from "@/lib/stable-order";
import { savedCountry, store } from "@/lib/store";
import { holds, isLink, wordsOf } from "@/lib/text";
import { coverOf, isTall } from "@/lib/video";
import { t } from "@/i18n";

const BOX = "scan-box";
const AUTO = "__country__"; // the title language follows the country; Chinese platforms keep every title
const ANY = "__any__";
const DAYS = 30;
const LIMIT = 100;
const ENOUGH = 12; // a batch that brings fewer videos than this waits for a click before the next one

type Sort = "hot" | "new" | "views";
const number = (r: ScanRow, sort: Sort) => (sort === "hot" ? r.hot : sort === "new" ? r.pubdate : (r.views ?? r.likes)) ?? -1;
const saved = (key: string, fallback: string) => store.get(`motio.scan.${key}`, fallback);
const save = (key: string, value: string) => store.set(`motio.scan.${key}`, value);
const savedJobs = (): string[] => {
  try {
    const v = JSON.parse(saved("jobs", "[]"));
    return Array.isArray(v) ? v.filter((x) => typeof x === "string") : [];
  } catch {
    return [];
  }
};
/** Scan's own country, else the Market's. China is not one here: its platforms have their own tabs. */
const firstCountry = () => {
  const c = saved("country", savedCountry());
  return c === "CN" ? "FR" : c;
};

/**
 * Scan: one box (a keyword, a #hashtag or an account's link), then the videos found, one platform at a time. A search
 * reads the platforms of one side of the world together (YouTube, TikTok, Reels or Douyin, Bilibili); another platform
 * is read when its chip is clicked. The filters work on what was read, so they answer at once.
 */
export default function ScanPage() {
  const api = useApi()!;
  const qc = useQueryClient();
  const navigate = useNavigate();
  const { state: arrived } = useLocation();
  const options = useQuery({ queryKey: ["scan", "options"], queryFn: () => api.scanOptions() });
  const market = useQuery({ queryKey: ["market", "options"], queryFn: () => api.marketOptions() });
  const [searched, setSearched] = useState(() => saved("text", "")); // what the videos below were searched with
  const [text, setText] = useState(searched);
  const [site, setSiteState] = useState<Site>(() => {
    const s = saved("site", "youtube") as Site;
    return SITES.includes(s) ? s : "youtube";
  });
  const [jobIds, setJobIds] = useState<string[]>(savedJobs);
  const [round, setRound] = useState(0);
  const [country, setCountryState] = useState(firstCountry);
  const [days, setDaysState] = useState(() => Number(saved("days", String(DAYS))));
  const [language, setLanguageState] = useState(() => saved("langChoice", AUTO));
  const [limit, setLimitState] = useState(() => Number(saved("limit", String(LIMIT))));
  const [title, setTitle] = useState("");
  const [sort, setSortState] = useState<Sort>(() => saved("sort", "hot") as Sort);
  const [hideSeen, setHideSeenState] = useState(() => saved("hideSeen", "0") === "1");
  const [notice, setNotice] = useState<string | null>(null);

  const rising = useQuery({ queryKey: ["market", "rising", country, "0"], queryFn: () => api.marketRising(country, "0"), staleTime: 15 * 60_000 });
  const modes = useMemo(
    () => Object.fromEntries((options.data?.platforms ?? []).map((p) => [p.site, p.modes])) as Record<string, ScanMode[]>,
    [options.data],
  );

  const jobs = useQueries({
    queries: jobIds.map((id) => ({
      queryKey: ["scan", "job", id],
      queryFn: () => api.scan(id),
      retry: false,
      refetchInterval: (q: { state: { data?: ScanJob } }) => (q.state.data?.status === "running" ? 1000 : false),
      refetchIntervalInBackground: true,
    })),
  }).flatMap((q) => (q.data ? [q.data] : []));
  const bySite = new Map(jobs.map((j) => [j.site, j]));
  const account = jobs.find((j) => j.mode === "account"); // a link is read alone: one account of one platform
  const job = account ?? bySite.get(site);
  const running = jobs.filter((j) => j.status === "running");

  const top = () => document.querySelector("main")?.scrollTo(0, 0);
  const setSite = (s: Site) => {
    setSiteState(s);
    save("site", s);
    top();
  };
  const keepJobs = (ids: string[]) => {
    setJobIds(ids);
    save("jobs", JSON.stringify(ids));
  };
  // with an API key, YouTube itself searches in that country and since that day; the others are only filtered here
  const byApi = (s: Site, mode: ScanMode) => s === "youtube" && mode === "keyword" && !!market.data?.youtube_key;

  const start = useMutation({
    mutationFn: async ({ text, sites, since = days, where = country }: { text: string; sites: Site[]; add?: boolean; since?: number; where?: string }) => {
      const made = await Promise.allSettled(
        planScans(text, sites, modes).map((p) =>
          api.startScan({ site: p.site, mode: p.mode, text: p.text, limit, keyword: "", lang: "", days: byApi(p.site, p.mode) ? since : 0, country: where }),
        ),
      );
      return {
        ok: made.flatMap((x) => (x.status === "fulfilled" ? [x.value] : [])),
        failed: made.flatMap((x) => (x.status === "rejected" ? [(x.reason as Error).message] : [])),
      };
    },
    onSuccess: ({ ok, failed }, { text, add }) => {
      for (const j of ok) qc.setQueryData(["scan", "job", j.id], j);
      const others = add ? jobs.filter((j) => !ok.some((o) => o.site === j.site)).map((j) => j.id) : [];
      keepJobs([...others, ...ok.map((j) => j.id)]);
      setNotice(failed.length ? failed.join(" · ") : null);
      setRound((n) => n + 1);
      if (add) return;
      setSearched(text);
      save("text", text);
    },
    onError: (e) => setNotice(e.message),
  });
  const stop = () =>
    Promise.all(running.map((j) => api.stopScan(j.id).then((x) => qc.setQueryData(["scan", "job", x.id], x)))).catch((e: unknown) => setNotice(e instanceof Error ? e.message : String(e)));
  const search = (what: string, on: Site = site) => {
    const s = what.trim();
    const link = isLink(s) ? siteOfLink(s) : null;
    if (!s || (isLink(s) && !link)) return;
    setText(s);
    setSite(link ?? on);
    (document.activeElement as HTMLElement | null)?.blur(); // closes the box's panel, and the video keys work
    stop();
    start.mutate({ text: s, sites: sitesWith(link ?? on) });
  };
  const look = (s: Site) => {
    setSite(s);
    // a platform not read yet for these words is read now
    if (jobs.length && !account && !bySite.has(s) && !start.isPending) start.mutate({ text: searched, sites: [s], add: true });
  };

  // another screen sent something to scan
  const sent = arrived as { text?: string; site?: Site } | null;
  const asked = useRef("");
  useEffect(() => {
    if (!sent?.text || !options.data || asked.current === sent.text) return;
    asked.current = sent.text;
    navigate("/scan", { replace: true });
    search(sent.text, sent.site ?? site);
  });

  // ---------- what is shown of what was read ----------
  const words = wordsOf(title);
  const lang = (s: Site) => (language === ANY ? "" : language === AUTO ? (inChina(s) ? "" : (market.data?.languages[country] ?? "")) : language);
  const now = Date.now() / 1000;
  const keptOf = (j: ScanJob) =>
    j.rows.filter(
      (r) =>
        holds(`${r.title} ${r.uploader}`, words) &&
        // an account is read whole; a video with no date is kept, some lists do not say
        (j.mode === "account" || ((!lang(j.site) || r.language === lang(j.site)) && (!days || !r.pubdate || now - r.pubdate <= days * 86_400))),
    );
  const kept = job ? keptOf(job) : [];
  const picked = useQuery({ queryKey: ["picked"], queryFn: () => api.picked() });
  const pickedMap = useMemo(() => new Map((picked.data?.videos ?? []).map((c) => [c.id, c])), [picked.data]);
  const videos = useStableOrder(
    [...kept].sort((a, b) => number(b, sort) - number(a, sort)).map((r) => asClip(r, pickedMap)),
    [job?.site, round, sort, days, language, country, words.join(" ")].join("|"),
  );

  const here = useRef(true);
  useEffect(() => {
    here.current = true;
    return () => {
      here.current = false;
    };
  }, []);
  const endless = useEndless(async () => {
    if (!job?.more) return { added: 0, end: true };
    const next = await api.moreScan(job.id); // a new job: the next videos, with the ones read so far
    qc.setQueryData(["scan", "job", next.id], next);
    keepJobs(jobIds.map((id) => (id === job.id ? next.id : id)));
    let done = next;
    while (here.current && done.status === "running") {
      await new Promise((r) => setTimeout(r, 400)); // the page's own polling reads the job
      done = qc.getQueryData<ScanJob>(["scan", "job", next.id]) ?? done;
    }
    const added = keptOf(done).length - kept.length;
    return { added: added >= ENOUGH ? added : 0, end: !done.more };
  }, `${job?.site}|${round}|${days}|${language}|${country}|${title}`);
  const loads = !!job && (job.more || endless.busy) && job.rows.length > 0;
  const browse = useBrowse(api, videos, { hideSeen, onNearEnd: loads ? endless.run : undefined });
  useGlow(browse.shown[0] && coverOf(browse.shown[0], "card"));

  const follow = useMutation({
    mutationFn: (j: ScanJob) => api.addWatch({ target: j.lines[0] ?? "", site: j.site }),
    onSuccess: () => {
      setNotice(null);
      for (const k of ["watches", "state"]) qc.invalidateQueries({ queryKey: [k] });
    },
    onError: (e) => setNotice(e.message),
  });
  const followed = follow.isSuccess && follow.variables?.id === account?.id;

  // ---------- filters ----------
  const setCountry = (c: string) => {
    setCountryState(c);
    save("country", c);
    top();
    if (byApi("youtube", bySite.get("youtube")?.mode ?? "account")) start.mutate({ text: searched, sites: ["youtube"], add: true, where: c });
  };
  const setDays = (n: number) => {
    setDaysState(n);
    save("days", String(n));
    top();
    if (byApi("youtube", bySite.get("youtube")?.mode ?? "account")) start.mutate({ text: searched, sites: ["youtube"], add: true, since: n });
  };
  const setLanguage = (v: string) => {
    setLanguageState(v);
    save("langChoice", v);
    top();
  };
  const setLimit = (n: number) => {
    setLimitState(n);
    save("limit", String(n));
  };
  const setHideSeen = (on: boolean) => {
    setHideSeenState(on);
    save("hideSeen", on ? "1" : "0");
  };
  const reset = () => {
    if (days !== DAYS) setDays(DAYS);
    setLanguage(AUTO);
    setLimit(LIMIT);
    setTitle("");
  };
  const showAll = () => {
    if (days) setDays(0);
    setLanguage(ANY);
    setTitle("");
  };
  const auto = market.data?.languages[country];
  const groups: FilterGroup[] = [
    ...(account
      ? []
      : [
          { label: t.scan.days, value: String(days), onChange: (v: string) => setDays(Number(v)), options: (options.data?.days ?? [0, 7, 30, 90]).map((d): [string, string] => [String(d), t.scan.daysOption(d)]) },
          {
            label: t.page.language,
            hint: t.page.languageHint,
            value: inChina(site) && language === AUTO ? ANY : language,
            onChange: setLanguage,
            options: [
              ...(auto && !inChina(site) ? [[AUTO, t.scan.countryLanguage(t.page.languages[auto] ?? auto)] as [string, string]] : []),
              [ANY, t.page.anyLanguage] as [string, string],
              ...LANGUAGES.filter((l) => l !== auto || inChina(site)).map((l): [string, string] => [l, t.page.languages[l] ?? l]),
            ],
          },
        ]),
    { label: t.scan.limit, value: String(limit), onChange: (v) => setLimit(Number(v)), options: (options.data?.limits ?? [20, 50, 100]).map((n): [string, string] => [String(n), t.scan.found(n)]) },
  ];
  const changed = (account ? [] : [days !== DAYS, language !== AUTO]).concat(limit !== LIMIT, words.length > 0).filter(Boolean).length;

  // ---------- the page ----------
  const draft = text.trim();
  const known = isLink(draft) ? siteOfLink(draft) : null;
  const names = (sites: Site[]) => sites.map((s) => t.market.tabs[s] ?? s).join(", ");
  const countryName = t.market.countries[country] ?? country;
  const tall = isTall(job?.site ?? site);
  const reading = start.isPending || job?.status === "running";
  // nothing kept: the page itself says so
  const said = !job
    ? null
    : !job.rows.length || !kept.length
      ? reading && t.scan.reading
      : job.status === "stopped"
        ? t.scan.stopped(kept.length)
        : kept.length < job.rows.length
          ? t.scan.foundOf(kept.length, job.rows.length)
          : t.scan.found(kept.length);
  const dub = useDubFilm();
  const allKept = jobs.flatMap(keptOf);

  let panel: ReactNode = null;
  if (isLink(draft))
    panel = known ? (
      <>
        <PanelItem onClick={() => search(draft)}>
          <MagnifyingGlassIcon />
          {t.market.linkScan}
        </PanelItem>
        <PanelItem onClick={() => navigate("/clips", { state: { follow: draft } })}>
          <UserPlusIcon />
          {t.market.linkFollow}
        </PanelItem>
        {known === "facebook" && <PanelTitle>{t.scan.facebookLink}</PanelTitle>}
      </>
    ) : (
      <PanelTitle>{t.scan.unknownLink}</PanelTitle>
    );
  else if (draft && draft !== searched)
    panel = (
      <PanelItem onClick={() => search(draft)}>
        <MagnifyingGlassIcon />
        <span className="min-w-0 truncate">{t.market.scanFor(draft, names(sitesWith(site)))}</span>
      </PanelItem>
    );
  else if (!draft && jobs.length) panel = <RisingPanel items={rising.data?.google.items} country={countryName} onPick={(term) => search(term, "youtube")} />;

  return (
    <>
      <PageHead>
        <HeadRow className="gap-2.5">
          <SearchBox wide id={BOX} autoFocus={!jobIds.length} value={text} onChange={setText} onSubmit={() => search(draft)} placeholder={t.scan.box} label={t.scan.boxLabel}>
            {panel}
          </SearchBox>
          {running.length > 0 && draft === searched ? (
            <Button variant="secondary" onClick={stop}>
              <StopIcon weight="fill" />
              {t.scan.stop}
            </Button>
          ) : (
            <Button onClick={() => search(draft)} disabled={!draft || (isLink(draft) && !known) || !options.data || start.isPending}>
              {t.scan.start}
            </Button>
          )}
          {said && <p className="ml-auto min-w-0 truncate pl-2 text-[13.5px] text-ink-3">{said}</p>}
        </HeadRow>
        <HeadRow>
          {account ? (
            <div className="flex min-w-0 flex-1 items-center gap-3">
              <p className="min-w-0 truncate text-[15px] leading-[34px] font-semibold">
                {account.rows[0]?.uploader || account.lines[0].replace(/^https?:\/\/(www\.)?/, "")}
                <span className="ml-2 text-[13.5px] font-normal text-ink-3">{t.market.tabs[account.site] ?? account.site}</span>
              </p>
              <Button variant="secondary" size="sm" className="shrink-0" disabled={follow.isPending || followed} onClick={() => follow.mutate(account)}>
                {follow.isPending ? <CircleNotchIcon className="animate-spin" /> : followed ? <CheckIcon weight="bold" /> : <UserPlusIcon weight="bold" />}
                {followed ? t.scan.followed : t.scan.follow}
              </Button>
            </div>
          ) : (
            <ChipRow label={t.scan.platforms}>
              {SITES.map((s) => {
                const j = bySite.get(s);
                const n = j && keptOf(j).length;
                return (
                  <Chip key={s} on={site === s} onClick={() => look(s)}>
                    {t.market.tabs[s] ?? s}
                    {j?.status === "running" && !j.rows.length ? (
                      <CircleNotchIcon weight="bold" className="size-3.5 animate-spin" />
                    ) : (
                      !!j && <span className={site === s ? "font-normal text-on-primary/65" : "font-normal text-ink-3"}>{j.status === "failed" ? "!" : n}</span>
                    )}
                  </Chip>
                );
              })}
            </ChipRow>
          )}
          <Filters>
            {!account && !inChina(site) && (
              <FilterMenu
                label={t.market.country}
                value={country}
                onChange={setCountry}
                options={(market.data?.countries ?? ["FR", "DE", "VN", "US"]).filter((c) => c !== "CN").map((c): [string, string] => [c, t.market.countries[c] ?? c])}
              />
            )}
            <FilterMenu<Sort>
              label={t.market.sort}
              value={sort}
              onChange={(s) => {
                setSortState(s);
                save("sort", s);
                top();
              }}
              options={[
                ["hot", t.following.sorts.hot],
                ["new", t.following.sorts.new],
                ["views", t.market.sorts.views],
              ]}
              checks={[{ label: t.browse.hideSeen, on: hideSeen, onChange: setHideSeen }]}
            />
            <FilterPanel groups={groups} changed={changed} onReset={reset}>
              <label className="block">
                <span className="mb-2 block text-[12.5px] leading-4 text-ink-3">{t.scan.titleWords}</span>
                <Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder={t.scan.titleWordsPlaceholder} />
              </label>
            </FilterPanel>
            <ActionMenu label={t.scan.more}>
              <ActionItem disabled={!allKept.length} onClick={() => saveCsv(allKept)}>
                <FileCsvIcon />
                {t.scan.csv(allKept.length)}
              </ActionItem>
              {account && (
                <ActionItem onClick={() => openExternal(account.lines[0])}>
                  <ArrowSquareOutIcon />
                  {t.following.openPage}
                </ActionItem>
              )}
            </ActionMenu>
          </Filters>
        </HeadRow>
      </PageHead>
      <section aria-label={t.market.tabs[site] ?? site} aria-busy={reading}>
        {(notice || (!!job?.errors.length && job.rows.length > 0)) && (
          <div className="px-4 pb-4 min-[1140px]:pr-6 min-[1140px]:pl-5">
            <Notice tone="danger" icon={<WarningIcon weight="bold" className="size-[18px]" />}>
              {notice ?? job?.errors.join(" · ")}
            </Notice>
          </div>
        )}
        {reading && !browse.shown.length ? (
          <GridSkeleton tall={tall} />
        ) : !job ? (
          jobs.length ? (
            <Empty icon={<MagnifyingGlassIcon />} title={t.market.scanFor(searched, t.market.tabs[site] ?? site)} action={<Button onClick={() => look(site)}>{t.scan.start}</Button>} />
          ) : (
            <Empty title={t.scan.startTitle}>
              <p>{t.scan.startText}</p>
              <RisingChips items={rising.data?.google.items} country={countryName} onPick={(term) => search(term, "youtube")} />
            </Empty>
          )
        ) : browse.shown.length ? (
          <VideoGrid browse={browse} tall={tall} byline={!account} onDub={dub} />
        ) : job.rows.length > kept.length ? (
          <Empty icon={<MagnifyingGlassIcon />} title={t.scan.noneMatch(job.rows.length)} action={<Button variant="secondary" onClick={showAll}>{t.scan.showAll}</Button>} />
        ) : job.rows.length ? (
          <Empty title={t.browse.allDone} action={hideSeen && <Button variant="secondary" onClick={() => setHideSeen(false)}>{t.browse.showSeen}</Button>} />
        ) : (
          <Empty
            icon={job.errors.length ? <WarningIcon /> : <MagnifyingGlassIcon />}
            title={job.errors.length ? t.market.failed(t.market.tabs[job.site] ?? job.site) : job.status === "stopped" ? t.scan.stoppedEmpty : t.scan.none(account ? "" : job.lines[0])}
            action={(job.errors.length > 0 || job.status === "stopped") && <Button variant="secondary" onClick={() => start.mutate({ text: searched, sites: [job.site], add: true })}>{t.scan.again}</Button>}
          >
            {job.errors.join(" · ")}
          </Empty>
        )}
        {loads && <EndlessFooter endless={endless} />}
      </section>
      {browse.open && <Viewer browse={browse} onDub={dub} />}
    </>
  );
}
