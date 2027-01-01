import {
  ArrowsClockwiseIcon,
  BinocularsIcon,
  GearSixIcon,
  MagnifyingGlassIcon,
  MicrophoneIcon,
  TrendUpIcon,
  UserPlusIcon,
  WarningIcon,
} from "@phosphor-icons/react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { useNavigate } from "react-router";
import { EndlessFooter, useEndless } from "@/components/endless";
import { Chip, ChipRow, Empty, FilterButton, FilterMenu, Filters, HeadRow, HeadTabs, Notice, PageHead, PanelItem, SearchBox } from "@/components/page";
import { RisingPanel } from "@/components/rising-searches";
import { useBrowse } from "@/components/use-browse";
import { GridSkeleton, VideoGrid } from "@/components/video-grid";
import { Viewer } from "@/components/viewer";
import { Button } from "@/components/ui/button";
import { TIME_WINDOWS, useApi, type Clip, type MarketClip, type MarketList, type RisingTopic, type Site, type TimeWindow } from "@/lib/api";
import { useDubFilm } from "@/lib/dub";
import { useGlow } from "@/lib/shell";
import { useStableOrder } from "@/lib/stable-order";
import { saveCountry, savedCountry, store } from "@/lib/store";
import { isLink, matches, wordsOf } from "@/lib/text";
import { cn } from "@/lib/utils";
import { coverOf, isTall, RISING } from "@/lib/video";
import { t } from "@/i18n";

const BY_COUNTRY = new Set<Site>(["youtube", "tiktok"]); // the lists that change with the country; Douyin and Bilibili are China's
const BY_KEYWORD = new Set<Site>(["youtube", "tiktok", "bilibili"]); // sites Scan can search a word on
/** Bilibili and TikTok: the videos posted in a window, most viewed first (owner, 2026-12-30). Douyin left the Market
 * that day: the owner watches it in its own app, and its hot words are on Trending. */
const WINDOWED = new Set<Site>(["bilibili", "tiktok"]);

type Sort = "rising" | "beats" | "views" | "likes" | "new" | "list";
const SORTS: Record<"windowed" | "other", Sort[]> = {
  windowed: ["views", "rising", "beats", "new"], // the engine already gives the window most viewed first
  other: ["rising", "beats", "views", "new", "list"],
};
const sortsOf = (site: Site) => SORTS[WINDOWED.has(site) ? "windowed" : "other"];
const savedWindow = (): TimeWindow => {
  const w = store.get("motio.market.window", "24h") as TimeWindow;
  return TIME_WINDOWS.includes(w) ? w : "24h";
};
const savedSort = (site: Site): Sort => {
  const s = store.get(`motio.market.sort.${site}`, "") as Sort;
  return sortsOf(site).includes(s) ? s : sortsOf(site)[0];
};

/** Rising: what gains faster than its own average first, then the platform's own order. The others: largest first,
 * videos without the number after them, in the platform's order. */
function sorted(clips: MarketClip[], sort: Sort): MarketClip[] {
  if (sort === "list") return clips;
  const value = (c: MarketClip): number | null => {
    if (sort === "rising") return c.speedup != null && c.speedup >= RISING ? c.speedup : null;
    if (sort === "beats") return c.outlier ?? null;
    return (sort === "views" ? c.views : sort === "likes" ? c.likes : c.pubdate) ?? null;
  };
  return [...clips].sort((a, b) => {
    const [va, vb] = [value(a), value(b)];
    return va == null ? (vb == null ? 0 : 1) : vb == null ? -1 : vb - va;
  });
}

/** Why a list has nothing, and where to fix it when we know. */
function ListProblem({ list, youtubeKey, facebookCookies }: { list: MarketList; youtubeKey: boolean; facebookCookies: boolean }) {
  const navigate = useNavigate();
  const fix =
    list.site === "youtube" && !youtubeKey
      ? { text: t.market.noKey, to: "/settings?tab=general#youtube-api" }
      : list.site === "facebook" && !facebookCookies
        ? { text: t.market.noCookies, to: "/settings?tab=advanced" }
        : null;
  if (list.videos.length)
    return list.error ? (
      <div className="px-4 pb-4 min-[1140px]:pr-6 min-[1140px]:pl-5">
        <Notice tone="danger" icon={<WarningIcon weight="bold" className="size-[18px]" />}>
          {t.market.staleList(list.error)}
        </Notice>
      </div>
    ) : null;
  if (fix)
    return (
      <Empty
        icon={<GearSixIcon />}
        title={t.market.needsSetup(t.market.tabs[list.site] ?? list.site)}
        action={<Button onClick={() => navigate(fix.to)}>{t.market.openSettings}</Button>}
      >
        {fix.text}
      </Empty>
    );
  if (list.error)
    return (
      <Empty icon={<WarningIcon />} title={t.market.failed(t.market.tabs[list.site] ?? list.site)}>
        {list.error}
      </Empty>
    );
  return <Empty icon={<BinocularsIcon />} title={t.market.empty} />;
}

function TopicChips({ topics, tag, onTag }: { topics: RisingTopic[]; tag: string | null; onTag: (tag: string | null) => void }) {
  // one hot video often carries several tags: each chip takes a picture no chip before it shows
  const used = new Set<string>();
  const picture = (x: RisingTopic) => {
    const url = x.thumbnails.find((u) => !used.has(u)) ?? x.thumbnails[0];
    if (url) used.add(url);
    return url;
  };
  return (
    <ChipRow label={t.market.topics}>
      <Chip on={!tag} onClick={() => onTag(null)}>
        {t.market.all}
      </Chip>
      {topics.map((x) => {
        const on = x.tag === tag;
        return (
          <Chip key={x.tag} on={on} picture={picture(x)} title={t.market.topicHint(x)} onClick={() => onTag(on ? null : x.tag)}>
            <span>{x.tag}</span>
            {x.niche && <span className={cn("text-[12.5px] font-normal", on ? "text-on-primary/65" : "text-ink-3")}>{t.market.niche}</span>}
            {x.speedup != null && x.speedup >= RISING && (
              <span className={cn("flex items-center gap-0.5 font-semibold", on ? "text-rise-deep" : "text-rise")}>
                <TrendUpIcon weight="bold" className="size-3.5" aria-hidden />
                {t.times(x.speedup)}x
              </span>
            )}
          </Chip>
        );
      })}
    </ChipRow>
  );
}

/** Market: what each platform shows as trending in a country, one platform at a time, read by the engine every 3 hours. */
export default function MarketPage() {
  const api = useApi()!;
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [country, setCountryState] = useState(() => (savedCountry() === "CN" ? "FR" : savedCountry())); // China's lists show with every country
  const [category, setCategory] = useState("0");
  const [win, setWinState] = useState<TimeWindow>(savedWindow);
  const [wanted, setWanted] = useState(() => store.get("motio.market.site", ""));
  const [hideSeen, setHideSeenState] = useState(() => store.get("motio.market.hideSeen", "1") === "1");
  const [sortBy, setSortBy] = useState<Partial<Record<Site, Sort>>>({});
  const [tag, setTag] = useState<string | null>(null);
  const [q, setQ] = useState("");

  const options = useQuery({ queryKey: ["market", "options"], queryFn: () => api.marketOptions() });
  const market = useQuery({
    queryKey: ["market", country, category, win],
    queryFn: () => api.market(country, category, false, win),
    placeholderData: (prev) => prev, // another window keeps the tabs while it loads
    refetchInterval: (query) => (query.state.data?.reading ? 2_000 : 60_000),
    refetchIntervalInBackground: true, // a read ends while the window is behind another one: show it when it is back
  });
  const rising = useQuery({
    queryKey: ["market", "rising", country, category, market.data?.lists.map((l) => l.checked_at).join(",")],
    queryFn: () => api.marketRising(country, category),
    enabled: !!market.data,
    placeholderData: (prev) => prev,
  });
  const lists = market.data?.lists ?? [];
  // the source looked at last; the first time, the first one that has videos
  const list = lists.find((l) => l.site === wanted) ?? lists.find((l) => l.videos.length) ?? lists[0];
  const site: Site = list?.site ?? "youtube";
  const sort = sortBy[site] ?? savedSort(site);
  const tall = isTall(site);

  const top = () => document.querySelector("main")?.scrollTo(0, 0);
  const setSite = (s: Site) => {
    setWanted(s);
    store.set("motio.market.site", s);
    setTag(null);
    setQ("");
    top();
  };
  const setCountry = (c: string) => {
    setCountryState(c);
    saveCountry(c);
    setTag(null);
    top();
  };
  const setWin = (w: TimeWindow) => {
    setWinState(w);
    store.set("motio.market.window", w);
    setTag(null);
    top();
  };
  const setSort = (s: Sort) => {
    setSortBy((all) => ({ ...all, [site]: s }));
    store.set(`motio.market.sort.${site}`, s);
    top();
  };
  const setHideSeen = (on: boolean) => {
    setHideSeenState(on);
    store.set("motio.market.hideSeen", on ? "1" : "0");
  };
  const reread = async () => {
    await api.market(country, category, true, win);
    qc.invalidateQueries({ queryKey: ["market", country, category] });
  };

  const inList = new Set(list?.videos.map((v) => v.id));
  const topics = (rising.data?.topics ?? []).filter((x) => x.clip_ids.some((id) => inList.has(id)));
  const topic = topics.find((x) => x.tag === tag);
  const words = wordsOf(q);
  const wantedIds = topic ? new Set(topic.clip_ids) : null;
  const videos = useStableOrder(
    sorted(list?.videos ?? [], sort).filter((c) => (!wantedIds || wantedIds.has(c.id)) && matches(c, words)),
    // a new window is a new list, ranked afresh. The window and country come from the data, not from the menus: while
    // the new list loads, the old one stays on screen, and its order must not be kept for the new one (QA 2027-01-01)
    [list?.key, list?.checked_at, market.data?.country, market.data?.window, sort, topic?.tag, words.join(" ")].join("|"),
  );
  const narrowed = !!topic || words.length > 0;

  const endless = useEndless(async () => {
    if (!list) return { added: 0, end: true };
    const r = await api.marketMore(list.key);
    await qc.invalidateQueries({ queryKey: ["market", country, category] });
    return r;
  }, `${list?.key}:${list?.checked_at}:${country}:${win}`);
  // a window is the whole list the engine keeps: nothing more to load at its end
  const loads = !!list && !list.reading && !!list.videos.length && !narrowed && !list.windowed;
  const browse = useBrowse(api, videos, { hideSeen, onNearEnd: loads && !endless.end ? endless.run : undefined });
  useGlow(browse.shown[0] && coverOf(browse.shown[0], "card"));

  const dub = useDubFilm();
  const scan = (text: string, on?: Site) => navigate("/scan", { state: { text, site: on } });
  const text = q.trim();
  const scanSite: Site = BY_KEYWORD.has(site) ? site : "youtube";
  const countryName = t.market.countries[country] ?? country;

  let panel: ReactNode = null;
  if (isLink(text))
    panel = (
      <>
        <PanelItem onClick={() => scan(text)}>
          <MagnifyingGlassIcon />
          {t.market.linkScan}
        </PanelItem>
        <PanelItem onClick={() => navigate("/clips", { state: { follow: text } })}>
          <UserPlusIcon />
          {t.market.linkFollow}
        </PanelItem>
        <PanelItem onClick={() => navigate("/dubs", { state: { link: text } })}>
          <MicrophoneIcon />
          {t.market.linkDub}
        </PanelItem>
      </>
    );
  else if (text)
    panel = (
      <PanelItem onClick={() => scan(text, scanSite)}>
        <MagnifyingGlassIcon />
        <span className="min-w-0 truncate">{t.market.scanFor(text, t.clips.sites[scanSite] ?? scanSite)}</span>
      </PanelItem>
    );
  else panel = <RisingPanel items={rising.data?.google.items} country={countryName} onPick={(term) => scan(term, "youtube")} />;

  const reading = !!list?.reading;
  return (
    <>
      <PageHead>
        <HeadRow>
          <HeadTabs
            label={t.market.sources}
            value={site}
            onChange={setSite}
            tabs={(lists.length ? lists.map((l) => l.site) : (["youtube", "tiktok", "facebook", "bilibili"] as Site[])).map((s) => ({ id: s, label: t.market.tabs[s] ?? s }))}
          />
          <SearchBox value={q} onChange={setQ} onSubmit={() => text && (isLink(text) ? scan(text) : scan(text, scanSite))} placeholder={t.market.search} label={t.market.searchLabel}>
            {panel}
          </SearchBox>
        </HeadRow>
        <HeadRow>
          {topics.length ? (
            <TopicChips
              topics={topics}
              tag={topic?.tag ?? null}
              onTag={(x) => {
                setTag(x);
                top();
              }}
            />
          ) : (
            <p className="min-w-0 truncate text-[13.5px] leading-[34px] text-[#B4B7C2]">{t.market.about[site]}</p>
          )}
          <Filters>
            {WINDOWED.has(site) && (
              <FilterMenu label={t.market.window} value={win} onChange={setWin} options={TIME_WINDOWS.map((w): [TimeWindow, string] => [w, t.market.windows[w]])} />
            )}
            {BY_COUNTRY.has(site) && (
              <FilterMenu
                label={t.market.country}
                value={country}
                onChange={setCountry}
                options={(options.data?.countries ?? ["FR", "DE", "VN", "US"]).filter((c) => c !== "CN").map((c): [string, string] => [c, t.market.countries[c] ?? c])}
              />
            )}
            {site === "youtube" && (
              <FilterMenu
                label={t.market.category}
                value={category}
                onChange={(c) => {
                  setCategory(c);
                  setTag(null);
                  top();
                }}
                options={Object.keys(options.data?.youtube_categories ?? { "0": "" }).map((id): [string, string] => [id, t.market.categories[id] ?? options.data?.youtube_categories[id] ?? id])}
              />
            )}
            <FilterMenu
              label={t.market.sort}
              value={sort}
              onChange={setSort}
              options={sortsOf(site).map((s): [Sort, string] => [s, s === "list" ? (t.market.listOrder[site] ?? t.market.sorts.list) : t.market.sorts[s]])}
              checks={[{ label: t.browse.hideSeen, on: hideSeen, onChange: setHideSeen }]}
            />
            <FilterButton
              onClick={reread}
              disabled={reading}
              className="px-2"
              title={reading ? t.market.reading : list?.checked_at ? t.market.reread(t.clock(list.checked_at)) : t.market.rereadNow}
              aria-label={reading ? t.market.reading : list?.checked_at ? t.market.reread(t.clock(list.checked_at)) : t.market.rereadNow}
            >
              <ArrowsClockwiseIcon className={cn("size-[18px]", reading && "animate-spin")} />
            </FilterButton>
          </Filters>
        </HeadRow>
      </PageHead>
      <section aria-label={t.market.tabs[site] ?? site}>
        {market.error ? (
          <Empty icon={<WarningIcon />} title={t.market.noAnswer}>
            {market.error.message}
          </Empty>
        ) : !list || (reading && !list.videos.length) ? (
          <GridSkeleton tall={tall} hero={!tall} />
        ) : (
          <>
            {site === "tiktok" && options.data && !options.data.tiktok_login && (
              <div className="px-4 pb-4 min-[1140px]:pr-6 min-[1140px]:pl-5">
                <Notice>{t.market.tiktokVisitor}</Notice>
              </div>
            )}
            {list.windowed && !list.videos.length && !list.error ? (
              <Empty icon={<BinocularsIcon />} title={t.market.windowEmpty}>
                {t.market.windowEmptyText}
              </Empty>
            ) : (
              <ListProblem list={list} youtubeKey={!!options.data?.youtube_key} facebookCookies={!!options.data?.facebook_cookies} />
            )}
            <VideoGrid browse={browse} tall={tall} hero={!narrowed && {}} onDub={dub} />
            {!!list.videos.length &&
              (narrowed ? (
                <div className="flex flex-col items-center gap-3.5 px-6 pt-1 pb-11 text-center text-[13.5px] text-ink-3">
                  <span>{browse.shown.length ? t.market.found(browse.shown.length) : t.market.foundNone}</span>
                  <Button variant="secondary" size="sm" onClick={() => scan(topic?.tag ?? text, scanSite)}>
                    <MagnifyingGlassIcon weight="bold" />
                    {t.market.scanFor(topic?.tag ?? text, t.clips.sites[scanSite] ?? scanSite)}
                  </Button>
                </div>
              ) : (
                <>
                  {!browse.shown.length && <Empty icon={<BinocularsIcon />} title={t.browse.allDone} action={hideSeen && <Button variant="secondary" onClick={() => setHideSeen(false)}>{t.browse.showSeen}</Button>} />}
                  {loads && <EndlessFooter endless={endless} endText={t.market.end} />}
                </>
              ))}
          </>
        )}
      </section>
      {browse.open && <Viewer browse={browse} topic={viewTopic(topics, topic, browse.clip)} onDub={dub} />}
    </>
  );
}

/** The topic the open video belongs to: the chosen one, else its first. */
function viewTopic(topics: RisingTopic[], chosen: RisingTopic | undefined, clip: Clip | undefined) {
  const x = chosen ?? topics.find((x) => clip && x.clip_ids.includes(clip.id));
  return x ? { tag: x.tag, ids: new Set(x.clip_ids) } : null;
}
