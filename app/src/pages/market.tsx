import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2, RefreshCw, Settings as SettingsIcon } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router";
import { SiteBadge } from "@/components/clip-views";
import { Choice } from "@/components/form";
import { SectionTabs } from "@/components/section-tabs";
import { FilterChip, PageTitle, Segmented, TopBar } from "@/components/studio";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { EndlessFooter, useEndless } from "@/components/endless";
import { RisingTopics } from "@/components/rising-topics";
import { VideoBrowser, saveMode, savedMode, type BrowseGroup, type BrowseMode } from "@/components/video-browser";
import { useApi, type MarketClip, type MarketList } from "@/lib/api";
import { cn } from "@/lib/utils";
import { t } from "@/i18n";

export const FLAGS: Record<string, string> = { FR: "🇫🇷", DE: "🇩🇪", VN: "🇻🇳", US: "🇺🇸", CN: "🇨🇳" };
const ALL = "all";
const OVERVIEW = 12; // videos of each list on the "All" view
const COUNTRY_STORE = "motio.market.country";
type Order = "rank" | "speedup" | "outlier";
/** Fastest-growing (or most above its channel) first; videos without the number keep their list order after them. */
function ordered(clips: MarketClip[], order: Order): MarketClip[] {
  if (order === "rank") return clips;
  const value = (c: MarketClip) => (order === "speedup" ? c.speedup : (c.outlier ?? c.reach)) ?? null;
  return [...clips].sort((a, b) => {
    const va = value(a), vb = value(b);
    return va == null ? (vb == null ? 0 : 1) : vb == null ? -1 : vb - va;
  });
}
const BY_COUNTRY = new Set(["youtube", "tiktok"]); // the lists that change with the country; Douyin and Bilibili are China's
const store = {
  get: (k: string, fallback: string) => {
    try {
      return localStorage.getItem(k) ?? fallback;
    } catch {
      return fallback;
    }
  },
  set: (k: string, v: string) => {
    try {
      localStorage.setItem(k, v);
    } catch {
      // storage blocked: the choice lasts until the page closes
    }
  },
};
/** The country last chosen on the Market (Scan starts from it too). */
export const savedCountry = () => store.get(COUNTRY_STORE, "FR");
/** The Market's own country: China is not one, its Douyin and Bilibili lists are shown with every country. */
const marketCountry = () => (savedCountry() === "CN" ? "FR" : savedCountry());

/** What a list's header says when it could not be read: the engine's message, and where to fix it when we know. */
function ListProblem({ list, youtubeKey, facebookCookies }: { list: MarketList; youtubeKey: boolean; facebookCookies: boolean }) {
  const failed = !!list.error || !list.videos.length;
  const fix = !failed
    ? null
    : list.site === "youtube" && !youtubeKey
      ? { text: t.market.noKey, to: "/settings?tab=general#youtube-api" }
      : list.site === "facebook" && !facebookCookies
        ? { text: t.market.noCookies, to: "/settings?tab=advanced" }
        : null;
  const navigate = useNavigate();
  if (!fix && !list.error) return null;
  return (
    <div className="flex flex-wrap items-center gap-3 rounded-lg border border-dashed px-4 py-3 text-sm">
      <span className={cn(fix ? "text-muted-foreground" : "text-destructive")}>{fix?.text ?? list.error}</span>
      {fix && (
        <Button variant="outline" size="sm" onClick={() => navigate(fix.to)}>
          <SettingsIcon />
          {t.market.openSettings}
        </Button>
      )}
    </div>
  );
}

function ListHeader({ list, onAll }: { list: MarketList; onAll?: () => void }) {
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
      <SiteBadge site={list.site} />
      <h2 className="font-heading text-base font-semibold">{t.market.lists[list.site] ?? list.site}</h2>
      <span className="text-xs text-muted-foreground">
        {t.market.count(list.videos.length)} · {list.checked_at ? t.market.read(t.age(list.checked_at)) : t.market.notRead}
      </span>
      {list.reading && <Loader2 className="size-4 animate-spin text-muted-foreground" aria-label={t.market.reading} />}
      {t.market.notes[list.site] && <span className="text-xs text-muted-foreground">· {t.market.notes[list.site]}</span>}
      {onAll && list.videos.length > OVERVIEW && (
        <Button variant="ghost" size="sm" className="ml-auto" onClick={onAll}>
          {t.market.seeAll(list.videos.length)}
        </Button>
      )}
    </div>
  );
}

/** Market: each platform's trending list in one country, read by the engine every 3 hours. */
export default function MarketPage() {
  const api = useApi()!;
  const qc = useQueryClient();
  const [country, setCountryState] = useState(marketCountry);
  const [category, setCategory] = useState("0");
  const [site, setSite] = useState(ALL);
  const [mode, setModeState] = useState<BrowseMode>(savedMode);
  const [hideSeen, setHideSeenState] = useState(() => store.get("motio.market.hideSeen", "1") === "1");
  const [order, setOrderState] = useState<Order>(() => (store.get("motio.market.order", "rank") as Order));
  const [tag, setTag] = useState<string | null>(null);
  const setOrder = (o: Order) => {
    setOrderState(o);
    store.set("motio.market.order", o);
  };
  const setCountry = (c: string) => {
    setCountryState(c);
    store.set(COUNTRY_STORE, c);
  };
  const setMode = (m: BrowseMode) => {
    setModeState(m);
    saveMode(m);
  };
  const setHideSeen = (on: boolean) => {
    setHideSeenState(on);
    store.set("motio.market.hideSeen", on ? "1" : "0");
  };

  const options = useQuery({ queryKey: ["market", "options"], queryFn: () => api.marketOptions() });
  const market = useQuery({
    queryKey: ["market", country, category],
    queryFn: () => api.market(country, category),
    refetchInterval: (q) => (q.state.data?.reading ? 2_000 : 60_000),
    refetchIntervalInBackground: true, // a read ends while the window is behind another one: show it when it is back
  });
  const rising = useQuery({
    queryKey: ["market", "rising", country, category, market.data?.lists.map((l) => l.checked_at).join(",")],
    queryFn: () => api.marketRising(country, category),
    enabled: !!market.data,
    placeholderData: (prev) => prev,
  });
  const refresh = async () => {
    await api.market(country, category, true);
    qc.invalidateQueries({ queryKey: ["market", country, category] });
    qc.invalidateQueries({ queryKey: ["market", "rising", country, category] });
  };
  const tagIds = tag ? new Set(rising.data?.topics.find((x) => x.tag === tag)?.clip_ids ?? []) : null;

  const countries = (options.data?.countries ?? ["FR", "DE", "VN", "US"]).filter((c) => c !== "CN");
  const lists = market.data?.lists ?? [];
  const reading = !!market.data?.reading;
  const one = lists.find((l) => l.key.split(":")[0] === site);
  const chosen = site === ALL ? lists : one ? [one] : lists;
  // endless scroll on one platform's list (the overview of all shows a few each, with "See all")
  const endless = useEndless(async () => {
    if (!one) return { added: 0, end: true };
    const r = await api.marketMore(one.key);
    await qc.invalidateQueries({ queryKey: ["market", country, category] });
    return r;
  }, `${country}:${category}:${site}`);
  const groups: BrowseGroup[] = (tagIds ? chosen.filter((l) => l.videos.some((v) => tagIds.has(v.id))) : chosen).map((l) => ({
    key: l.key,
    header: (
      <div className="space-y-2">
        <ListHeader list={l} onAll={site === ALL ? () => setSite(l.site) : undefined} />
        <ListProblem list={l} youtubeKey={!!options.data?.youtube_key} facebookCookies={!!options.data?.facebook_cookies} />
        {!l.error && !l.reading && !l.videos.length && <p className="text-sm text-muted-foreground">{t.market.empty}</p>}
      </div>
    ),
    clips: (() => {
      const vs = ordered(tagIds ? l.videos.filter((v) => tagIds.has(v.id)) : l.videos, order);
      return site === ALL && mode === "grid" && !tagIds ? vs.slice(0, OVERVIEW) : vs;
    })(),
  }));

  return (
    <>
      <TopBar>
        <PageTitle>{t.nav.discover}</PageTitle>
        <SectionTabs section="discover" />
        <div className="ml-auto flex items-center gap-3">
          <Button variant="outline" onClick={refresh} disabled={reading}>
            {reading ? <Loader2 className="animate-spin" /> : <RefreshCw />}
            {reading ? t.market.reading : t.market.refresh}
          </Button>
        </div>
      </TopBar>
      <div className="mx-auto max-w-[1920px] space-y-5 p-6">
        <p className="text-sm text-muted-foreground">{t.market.hint}</p>
        <div className="flex flex-wrap items-center gap-2">
          <FilterChip on={site === ALL} onClick={() => setSite(ALL)}>
            {t.market.all}
          </FilterChip>
          {lists.map((l) => (
            <FilterChip key={l.key} on={site === l.site} onClick={() => setSite(l.site)} count={l.videos.length}>
              {t.clips.sites[l.site] ?? l.site}
            </FilterChip>
          ))}
          {(site === ALL || BY_COUNTRY.has(site)) && (
            <Choice
              label={t.market.countryFor}
              value={country}
              onChange={setCountry}
              options={countries.map((c): [string, string] => [c, `${FLAGS[c] ?? ""} ${t.market.countries[c] ?? c}`.trim()])}
              className="h-9 w-40"
            />
          )}
          {(site === ALL || site === "youtube") && (
            <Choice
              label={t.market.category}
              value={category}
              onChange={setCategory}
              options={Object.keys(options.data?.youtube_categories ?? { "0": "" }).map((id): [string, string] => [id, t.market.categories[id] ?? options.data?.youtube_categories[id] ?? id])}
              className="h-9 w-44"
            />
          )}
          <div className="ml-auto flex items-center gap-4">
            <Segmented
              label={t.market.order}
              value={order}
              onChange={setOrder}
              options={[
                { value: "rank", label: t.market.orderRank },
                { value: "speedup", label: t.market.orderSpeedup },
                { value: "outlier", label: t.market.orderOutlier },
              ]}
              className="h-9"
            />
            <label className="flex items-center gap-2 text-sm text-muted-foreground">
              <Switch checked={hideSeen} onCheckedChange={setHideSeen} />
              {t.browse.hideSeen}
            </label>
            <Segmented
              label={t.clips.layout}
              value={mode}
              onChange={setMode}
              options={[
                { value: "grid", label: t.browse.grid },
                { value: "quick", label: t.browse.quick },
              ]}
              className="h-9"
            />
          </div>
        </div>
        <RisingTopics
          data={rising.data}
          countryName={t.market.countries[country] ?? country}
          tag={tag}
          onTag={setTag}
        />
        {tag && <p className="text-sm font-medium">{t.market.showing(tag)}</p>}
        {market.isLoading ? (
          <div className="grid grid-cols-[repeat(auto-fill,minmax(11.5rem,1fr))] gap-3">
            {Array.from({ length: 8 }, (_, i) => (
              <Skeleton key={i} className="aspect-[4/5] rounded-xl" />
            ))}
          </div>
        ) : market.error ? (
          <p className="text-sm text-destructive">{market.error.message}</p>
        ) : (
          <>
            <VideoBrowser
              key={`${country}:${category}:${site}`}
              api={api}
              groups={groups}
              mode={mode}
              hideSeen={hideSeen}
              onNearEnd={one && !one.reading ? endless.run : undefined}
            />
            {one && !one.reading && !!one.videos.length && mode === "grid" && <EndlessFooter endless={endless} />}
          </>
        )}
      </div>
    </>
  );
}
