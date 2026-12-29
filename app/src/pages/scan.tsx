import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, FileSpreadsheet, Loader2, Plus, ScanSearch, SkipForward, Square } from "lucide-react";
import { useMemo, useState } from "react";
import { SiteBadge } from "@/components/clip-views";
import { Choice, Field } from "@/components/form";
import { SectionTabs } from "@/components/section-tabs";
import { FilterChip, PageTitle, Segmented, TopBar } from "@/components/studio";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { VideoBrowser, saveMode, savedMode, type BrowseGroup, type BrowseMode } from "@/components/video-browser";
import { LANGUAGES } from "@/lib/language";
import { useApi, type Clip, type ScanJob, type ScanMode, type ScanRow, type Site } from "@/lib/api";
import { cn } from "@/lib/utils";
import { FLAGS, savedCountry } from "@/pages/market";
import { t } from "@/i18n";

const COUNTRY_LANGUAGE: Record<string, string> = { FR: "fr", DE: "de", VN: "vi", US: "en", CN: "zh" };
const COUNTRY_SITES: Record<string, Site[]> = { CN: ["bilibili", "douyin"] };
const DEFAULT_SITES: Site[] = ["youtube", "tiktok", "facebook"];
const FOLLOWABLE: Site[] = ["youtube", "bilibili", "facebook", "tiktok"]; // a keyword (a hashtag on TikTok) can be followed
const COUNTRY_LANG = "__country__";
const ANY_LANG = "__any__";

const store = {
  get: (k: string, fallback: string) => {
    try {
      return localStorage.getItem(`motio.scan.${k}`) ?? fallback;
    } catch {
      return fallback;
    }
  },
  set: (k: string, v: string) => {
    try {
      localStorage.setItem(`motio.scan.${k}`, v);
    } catch {
      // storage blocked: kept until the page closes
    }
  },
};
const storedJobs = (): string[] => {
  try {
    const v = JSON.parse(store.get("jobs", "[]"));
    return Array.isArray(v) ? v.filter((x) => typeof x === "string") : [];
  } catch {
    return [];
  }
};

/** The platform an account link belongs to, from its host. */
export function siteOfLink(url: string): Site | null {
  let host = "";
  try {
    host = new URL(url).hostname.toLowerCase();
  } catch {
    return null;
  }
  const on = (d: string) => host === d || host.endsWith(`.${d}`);
  if (on("youtube.com") || on("youtu.be")) return "youtube";
  if (on("bilibili.com") || on("b23.tv")) return "bilibili";
  if (on("douyin.com") || on("iesdouyin.com")) return "douyin";
  if (on("tiktok.com")) return "tiktok";
  if (on("facebook.com") || on("fb.com") || on("fb.watch")) return "facebook";
  return null;
}

/** One scan per platform from what was typed: a link is that account; "#word" a hashtag; words a keyword search
 * (a hashtag on TikTok, whose search shows a visitor nothing). */
export function planScans(text: string, sites: Site[], modes: Record<string, ScanMode[]>): { site: Site; mode: ScanMode; text: string }[] {
  const s = text.trim().replace(/\s+/g, " ");
  if (!s) return [];
  if (/^https?:\/\//i.test(s)) {
    const site = siteOfLink(s);
    return site ? [{ site, mode: "account", text: s }] : [];
  }
  const tag = s.startsWith("#");
  const word = s.replace(/^#+/, "").trim();
  return sites.flatMap((site): { site: Site; mode: ScanMode; text: string }[] => {
    const m = modes[site] ?? [];
    if (tag && m.includes("hashtag")) return [{ site, mode: "hashtag" as const, text: word.replace(/\s+/g, "") }];
    if (m.includes("keyword")) return [{ site, mode: "keyword" as const, text: word }];
    if (m.includes("hashtag")) return [{ site, mode: "hashtag" as const, text: word.replace(/\s+/g, "") }];
    return [];
  });
}

/** A Scan row as a video the browser shows; picking it sends the row to the engine. */
function asClip(r: ScanRow, picked: Map<string, Clip>): Clip {
  const saved = picked.get(r.id);
  return {
    id: r.id,
    watch_id: null,
    watch_name: null,
    site: r.site,
    url: r.url,
    title: r.title,
    uploader: r.uploader || null,
    duration: r.duration,
    views: r.views,
    likes: r.likes,
    pubdate: r.pubdate,
    category: null,
    rank: null,
    thumbnail: r.thumbnail,
    hot: r.hot,
    language: r.language,
    first_seen: r.pubdate ?? Date.now() / 1000,
    status: "new",
    picked_at: saved?.picked_at ?? null,
    pick_note: saved?.pick_note ?? null,
    scan_row: true,
  };
}

/** One CSV cell: quoted when it holds a comma, a quote or a line break. */
const cell = (v: unknown) => {
  const s = v == null ? "" : String(v);
  return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
};
function saveCsv(rows: ScanRow[]) {
  const head = ["platform", "video_id", "url", "title", "account", "hot", "language", "likes", "views", "duration_s", "posted"];
  const lines = rows.map((r) =>
    [r.site, r.video_id, r.url, r.title, r.uploader, r.hot, r.language, r.likes, r.views, r.duration, r.pubdate ? new Date(r.pubdate * 1000).toISOString() : ""]
      .map(cell)
      .join(","),
  );
  const body = "﻿" + [head.join(","), ...lines].join("\r\n"); // BOM: Excel reads the Chinese titles as UTF-8
  const url = URL.createObjectURL(new Blob([body], { type: "text/csv;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = `motio-scan-${new Date().toISOString().slice(0, 16).replace(/[:T]/g, "-")}.csv`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

function jobStatus(j: ScanJob) {
  if (j.status === "running") return j.message ?? t.scan.reading;
  if (j.status === "stopped") return t.scan.stopped(j.rows.length);
  if (j.status === "failed") return t.scan.failed;
  return j.read > j.rows.length ? t.scan.doneFiltered(j.rows.length, j.read) : t.scan.done(j.rows.length);
}

/** Scan: one box (keyword, #hashtag or an account link), a country and the platforms; the results in the video browser. */
export default function ScanPage() {
  const api = useApi()!;
  const qc = useQueryClient();
  const options = useQuery({ queryKey: ["scan", "options"], queryFn: () => api.scanOptions() });
  const market = useQuery({ queryKey: ["market", "options"], queryFn: () => api.marketOptions() });
  const [text, setText] = useState(() => store.get("text", ""));
  const [country, setCountryState] = useState(() => store.get("country", savedCountry()));
  const [sites, setSitesState] = useState<Site[]>(() => {
    const v = store.get("sites", "").split(",").filter(Boolean) as Site[];
    return v.length ? v : (COUNTRY_SITES[country] ?? DEFAULT_SITES);
  });
  const [days, setDays] = useState(() => Number(store.get("days", "30")));
  const [langChoice, setLangChoice] = useState(() => store.get("langChoice", COUNTRY_LANG));
  const [keyword, setKeyword] = useState("");
  const [limit, setLimit] = useState<number | null>(null);
  const [advanced, setAdvanced] = useState(false);
  const [jobIds, setJobIdsState] = useState<string[]>(storedJobs);
  const [mode, setModeState] = useState<BrowseMode>(savedMode);
  const [hideSeen, setHideSeen] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const setCountry = (c: string) => {
    setCountryState(c);
    store.set("country", c);
    const next = COUNTRY_SITES[c] ?? DEFAULT_SITES;
    if ((c === "CN") !== (country === "CN")) setSites(next); // China has its own platforms
  };
  const setSites = (v: Site[]) => {
    setSitesState(v);
    store.set("sites", v.join(","));
  };
  const toggleSite = (s: Site) => setSites(sites.includes(s) ? sites.filter((x) => x !== s) : [...sites, s]);
  const setJobIds = (ids: string[]) => {
    setJobIdsState(ids);
    store.set("jobs", JSON.stringify(ids));
  };
  const setMode = (m: BrowseMode) => {
    setModeState(m);
    saveMode(m);
  };

  const modes = useMemo(
    () => Object.fromEntries((options.data?.platforms ?? []).map((p) => [p.site, p.modes])) as Record<string, ScanMode[]>,
    [options.data],
  );
  const planned = planScans(text, sites, modes);
  const isLink = /^https?:\/\//i.test(text.trim());
  const lang = langChoice === COUNTRY_LANG ? (COUNTRY_LANGUAGE[country] ?? "") : langChoice === ANY_LANG ? "" : langChoice;

  const jobs = useQueries({
    queries: jobIds.map((id) => ({
      queryKey: ["scan", "job", id],
      queryFn: () => api.scan(id),
      retry: false,
      refetchInterval: (q: { state: { data?: ScanJob } }) => (q.state.data?.status === "running" ? 1000 : false),
      refetchIntervalInBackground: true,
    })),
  });
  const current = jobs.flatMap((q) => (q.data ? [q.data] : []));
  const running = current.some((j) => j.status === "running");
  const picked = useQuery({ queryKey: ["picked"], queryFn: () => api.picked() });
  const pickedMap = useMemo(() => new Map((picked.data?.videos ?? []).map((c) => [c.id, c])), [picked.data]);

  const start = useMutation({
    mutationFn: async () => {
      const list = planScans(text, sites, modes);
      const made = await Promise.allSettled(
        list.map((p) =>
          api.startScan({
            site: p.site,
            mode: p.mode,
            text: p.text,
            limit: limit ?? options.data?.default_limit ?? 100,
            keyword,
            lang: p.mode === "account" ? "" : lang, // an account is read whole: its own language
            days,
            country,
          }),
        ),
      );
      const ok = made.flatMap((x) => (x.status === "fulfilled" ? [x.value] : []));
      const failed = made.flatMap((x) => (x.status === "rejected" ? [(x.reason as Error).message] : []));
      return { ok, failed };
    },
    onSuccess: ({ ok, failed }) => {
      ok.forEach((j) => qc.setQueryData(["scan", "job", j.id], j));
      setJobIds(ok.map((j) => j.id));
      setNotice(failed.length ? failed.join(" · ") : null);
      store.set("text", text);
    },
  });
  const stop = useMutation({
    mutationFn: () => Promise.all(current.filter((j) => j.status === "running").map((j) => api.stopScan(j.id))),
    onSuccess: (list) => list.forEach((j) => qc.setQueryData(["scan", "job", j.id], j)),
  });
  // the next batch of each platform that has more: a new job from the next video, the rows read so far kept
  const next = useMutation({
    mutationFn: () => Promise.all(current.map((j) => (j.status === "done" && j.more ? api.moreScan(j.id) : Promise.resolve(j)))),
    onSuccess: (list) => {
      list.forEach((j) => qc.setQueryData(["scan", "job", j.id], j));
      setJobIds(list.map((j) => j.id));
    },
  });
  const follow = useMutation({
    mutationFn: async () => {
      const targets = current.flatMap((j) => {
        const line = j.lines[0] ?? "";
        if (j.mode === "account") return [{ target: line, site: j.site }];
        if (!FOLLOWABLE.includes(j.site)) return [];
        return [{ target: j.site === "tiktok" ? `#${line.replace(/^#/, "")}` : line, site: j.site }];
      });
      const done = await Promise.allSettled(targets.map((x) => api.addWatch(x)));
      const failed = done.flatMap((x) => (x.status === "rejected" ? [(x.reason as Error).message] : []));
      return { ok: done.length - failed.length, failed };
    },
    onSuccess: ({ ok, failed }) => {
      qc.invalidateQueries({ queryKey: ["watches"] });
      setNotice([ok ? t.scan.followedOn(ok) : "", ...failed.map((m) => `${t.scan.followFailed}: ${m}`)].filter(Boolean).join(" · "));
    },
  });

  const rows = current.flatMap((j) => j.rows);
  const minDone = current.length > 0 && !running;
  const groups: BrowseGroup[] = current.map((j) => ({
    key: j.id,
    header: (
      <div className="space-y-1">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <SiteBadge site={j.site} />
          <span className="text-sm font-medium">
            {t.scan.modes[j.mode]}: {j.lines.join(", ")}
          </span>
          <span className={cn("text-xs", j.status === "failed" ? "text-destructive" : "text-muted-foreground")}>{jobStatus(j)}</span>
          {j.status === "running" && <Loader2 className="size-4 animate-spin text-muted-foreground" />}
          {j.country && j.site === "youtube" && j.mode === "keyword" && (
            <span className="text-xs text-muted-foreground">
              · {FLAGS[j.country]} {t.scan.viaApi}
            </span>
          )}
        </div>
        {j.errors.map((e) => (
          <p key={e} className="text-xs text-destructive">
            {e}
          </p>
        ))}
      </div>
    ),
    clips: [...j.rows].sort((a, b) => (b.hot ?? -1) - (a.hot ?? -1)).map((r) => asClip(r, pickedMap)),
  }));
  const canFollow = current.some((j) => j.mode === "account" || FOLLOWABLE.includes(j.site));
  const hasMore = current.some((j) => j.status === "done" && j.more);
  const batch = current.find((j) => j.more);
  const countries = ["FR", "DE", "VN", "US", "CN"];
  const allSites = (options.data?.platforms ?? []).map((p) => p.site);

  return (
    <>
      <TopBar>
        <PageTitle>{t.nav.discover}</PageTitle>
        <SectionTabs section="discover" />
      </TopBar>
      <div className="mx-auto max-w-[1920px] space-y-5 p-6">
        <Card>
          <CardContent className="grid gap-4">
            <form
              className="flex flex-wrap gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                if (planned.length && !running) start.mutate();
              }}
            >
              <Input
                value={text}
                onChange={(e) => setText(e.target.value)}
                placeholder={t.scan.boxPlaceholder}
                aria-label={t.scan.box}
                className="h-12 min-w-64 flex-1 text-base"
              />
              {running ? (
                <Button type="button" size="lg" variant="outline" className="h-12" onClick={() => stop.mutate()} disabled={stop.isPending}>
                  <Square />
                  {stop.isPending ? t.scan.stopping : t.scan.stop}
                </Button>
              ) : (
                <Button type="submit" size="lg" className="h-12" disabled={!planned.length || start.isPending}>
                  {start.isPending ? <Loader2 className="animate-spin" /> : <ScanSearch />}
                  {t.scan.start}
                </Button>
              )}
            </form>
            <p className="-mt-2 text-xs text-muted-foreground">
              {isLink
                ? planned.length
                  ? t.scan.linkIs(t.clips.sites[planned[0].site])
                  : t.scan.unknownLink
                : t.scan.boxHint}
              {isLink && planned[0]?.site === "facebook" && ` ${t.scan.fbPageCookies}`}
            </p>
            <div className="flex flex-wrap items-center gap-3">
              <div role="group" aria-label={t.market.country} className="flex flex-wrap gap-2">
                {countries.map((c) => (
                  <FilterChip key={c} on={country === c} onClick={() => setCountry(c)}>
                    <span aria-hidden>{FLAGS[c]}</span>
                    {c}
                  </FilterChip>
                ))}
              </div>
              <span className="h-6 w-px bg-hairline-strong" aria-hidden />
              <div role="group" aria-label={t.scan.platforms} className={cn("flex flex-wrap gap-2", isLink && "opacity-50")}>
                {allSites.map((s) => (
                  <FilterChip key={s} on={sites.includes(s)} onClick={() => toggleSite(s)}>
                    {t.clips.sites[s] ?? s}
                  </FilterChip>
                ))}
              </div>
              <Button variant="ghost" size="sm" className="ml-auto" aria-expanded={advanced} onClick={() => setAdvanced(!advanced)}>
                {t.scan.advanced}
                <ChevronDown className={cn("transition-transform", advanced && "rotate-180")} />
              </Button>
            </div>
            {!isLink && (
              <p className="-mt-2 text-xs text-muted-foreground">
                {t.scan.filtersNow(
                  t.scan.daysOption(days),
                  lang ? (t.feed.languages[lang] ?? lang) : t.scan.anyLanguage,
                  sites.includes("youtube") && market.data?.youtube_key && !text.trim().startsWith("#") ? t.scan.youtubeCountry(t.market.countries[country] ?? country) : "",
                )}
              </p>
            )}
            {advanced && (
              <div className="grid gap-4 border-t pt-4 sm:grid-cols-2 lg:grid-cols-4">
                <Field label={t.scan.days}>
                  <Choice
                    value={String(days)}
                    onChange={(v) => {
                      setDays(Number(v));
                      store.set("days", v);
                    }}
                    options={(options.data?.days ?? [0, 7, 30, 90]).map((d): [string, string] => [String(d), t.scan.daysOption(d)])}
                  />
                </Field>
                <Field label={t.scan.videoLanguage} hint={t.scan.videoLanguageHint}>
                  <Choice
                    value={langChoice}
                    onChange={(v) => {
                      setLangChoice(v);
                      store.set("langChoice", v);
                    }}
                    options={[
                      [COUNTRY_LANG, t.scan.countryLanguage(t.feed.languages[COUNTRY_LANGUAGE[country]] ?? COUNTRY_LANGUAGE[country])],
                      [ANY_LANG, t.scan.anyLanguage],
                      ...LANGUAGES.map((l): [string, string] => [l, t.feed.languages[l] ?? l]),
                    ]}
                  />
                </Field>
                <Field label={t.scan.limit}>
                  <Choice
                    value={String(limit ?? options.data?.default_limit ?? 100)}
                    onChange={(v) => setLimit(Number(v))}
                    options={(options.data?.limits ?? [20, 50, 100]).map((n): [string, string] => [String(n), t.scan.limitOption(n)])}
                  />
                </Field>
                <Field label={t.scan.keyword} hint={t.scan.keywordHint}>
                  <Input value={keyword} onChange={(e) => setKeyword(e.target.value)} placeholder={t.scan.keywordPlaceholder} />
                </Field>
              </div>
            )}
            {notice && <p className="text-sm text-muted-foreground">{notice}</p>}
          </CardContent>
        </Card>

        {current.length > 0 && (
          <div className="flex flex-wrap items-center gap-2">
            {hasMore && batch && (
              <Button variant="outline" title={t.scan.scanNextHint} disabled={next.isPending || running} onClick={() => next.mutate()}>
                {next.isPending ? <Loader2 className="animate-spin" /> : <SkipForward />}
                {t.scan.scanNext((batch.offset ?? 0) + batch.limit + 1, (batch.offset ?? 0) + 2 * batch.limit)}
              </Button>
            )}
            {minDone && !hasMore && current.some((j) => j.offset) && <span className="text-sm text-muted-foreground">{t.scan.noMore}</span>}
            {canFollow && (
              <Button variant="outline" disabled={follow.isPending} onClick={() => follow.mutate()}>
                {follow.isPending ? <Loader2 className="animate-spin" /> : <Plus />}
                {current.every((j) => j.mode === "account") ? t.scan.followAccount : t.scan.followWord}
              </Button>
            )}
            <Button variant="ghost" disabled={!rows.length} onClick={() => saveCsv(rows)}>
              <FileSpreadsheet />
              {t.scan.exportCsv}
            </Button>
            <div className="ml-auto flex items-center gap-4">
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
        )}

        {current.length === 0 ? (
          <p className="py-10 text-center text-sm text-muted-foreground">{t.scan.empty}</p>
        ) : (
          <VideoBrowser key={jobIds.join(",")} api={api} groups={groups} mode={mode} hideSeen={hideSeen} empty={t.scan.noRows} />
        )}
      </div>
    </>
  );
}
