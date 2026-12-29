import { ChevronDown, ChevronUp, Flame, Search, TrendingUp } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router";
import { SiteBadge } from "@/components/clip-views";
import { ExternalA } from "@/components/external-link";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { MarketRising, RisingTopic } from "@/lib/api";
import { cn } from "@/lib/utils";
import { t } from "@/i18n";

const SHOWN = 8;
const OPEN_STORE = "motio.market.rising"; // topics and searches shown before "More"
const compact = (n: number) => (n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1e3 ? `${Math.round(n / 1e3)}k` : `${n}`);
const times = (x: number) => (x >= 10 ? x.toFixed(0) : x.toFixed(1));

/** Scan starts from what it last had in its box (pages/scan.tsx keeps it in this key). */
function scanFor(term: string) {
  try {
    localStorage.setItem("motio.scan.text", term);
  } catch {
    // storage blocked: Scan opens with its last text
  }
}

function TopicChip({ topic, on, onClick }: { topic: RisingTopic; on: boolean; onClick: () => void }) {
  const up = topic.speedup != null && topic.speedup >= 1.5;
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={on}
      className={cn(
        "flex min-w-0 flex-col gap-1 rounded-lg border bg-panel px-3 py-2 text-left transition-colors hover:border-cyan",
        on && "border-cyan ring-1 ring-cyan",
      )}
    >
      <span className="flex items-center gap-1.5">
        <span className="truncate font-medium">#{topic.tag}</span>
        {topic.niche && (
          <Badge variant="outline" className="border-violet text-violet">
            {t.market.niche}
          </Badge>
        )}
      </span>
      <span className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-muted-foreground">
        <span className="font-mono tabular-nums">{t.market.perHour(compact(topic.vph_now))}</span>
        {topic.speedup != null && (
          <span className={cn("inline-flex items-center gap-0.5", up && "font-semibold text-lime")}>
            <TrendingUp className="size-3" aria-hidden />
            {t.market.topicSpeedup(times(topic.speedup))}
          </span>
        )}
        {topic.beats > 0 && (
          <span className="inline-flex items-center gap-0.5 text-orange">
            <Flame className="size-3" aria-hidden />
            {t.market.topicBeats(topic.beats)}
          </span>
        )}
      </span>
      <span className="flex flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
        {t.market.topicVideos(topic.videos)} · {t.market.topicChannels(topic.channels)}
        {topic.sites.map((s) => (
          <SiteBadge key={s} site={s} />
        ))}
      </span>
    </button>
  );
}

/** The Market's rising topics (hashtags of its lists) and what rises on Google in the country. */
export function RisingTopics({ data, countryName, tag, onTag }: {
  data: MarketRising | undefined;
  countryName: string;
  tag: string | null;
  onTag: (tag: string | null) => void;
}) {
  const navigate = useNavigate();
  const [allTopics, setAllTopics] = useState(false);
  const [allSearches, setAllSearches] = useState(false);
  const [open, setOpenState] = useState(() => {
    try {
      return localStorage.getItem(OPEN_STORE) !== "0";
    } catch {
      return true;
    }
  });
  const setOpen = (v: boolean) => {
    setOpenState(v);
    try {
      localStorage.setItem(OPEN_STORE, v ? "1" : "0");
    } catch {
      // storage blocked: kept until the page closes
    }
  };
  if (!data) return null;
  if (!open)
    return (
      <Button variant="outline" size="sm" onClick={() => setOpen(true)}>
        <ChevronDown />
        {t.market.rising} · {t.market.google}
      </Button>
    );
  const topics = allTopics ? data.topics : data.topics.slice(0, SHOWN);
  const searches = allSearches ? data.google.items : data.google.items.slice(0, SHOWN * 2);
  return (
    <section className="space-y-4 rounded-xl border bg-panel/60 p-4">
      <div className="space-y-2">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <h2 className="font-heading text-base font-semibold">{t.market.rising}</h2>
          <span className="text-xs text-muted-foreground">{t.market.risingHint}</span>
          <span className="ml-auto flex items-center gap-1">
            {tag && (
              <Button variant="ghost" size="sm" onClick={() => onTag(null)}>
                {t.market.showAll}
              </Button>
            )}
            <Button variant="ghost" size="sm" onClick={() => setOpen(false)}>
              <ChevronUp />
              {t.market.hide}
            </Button>
          </span>
        </div>
        {data.topics.length ? (
          <div className="grid grid-cols-[repeat(auto-fill,minmax(14rem,1fr))] gap-2">
            {topics.map((tp) => (
              <TopicChip key={tp.tag} topic={tp} on={tag === tp.tag} onClick={() => onTag(tag === tp.tag ? null : tp.tag)} />
            ))}
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">{t.market.noTopics}</p>
        )}
        {data.topics.length > SHOWN && (
          <Button variant="ghost" size="sm" onClick={() => setAllTopics(!allTopics)}>
            {allTopics ? <ChevronUp /> : <ChevronDown />}
            {allTopics ? t.market.less : t.market.more}
          </Button>
        )}
      </div>
      <div className="space-y-2 border-t pt-3">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <h3 className="text-sm font-semibold">{t.market.google}</h3>
          <span className="text-xs text-muted-foreground">
            {data.country === "CN" ? t.market.googleNone : t.market.googleHint(countryName)}
          </span>
        </div>
        {data.google.error && <p className="text-sm text-destructive">{data.google.error}</p>}
        {data.country !== "CN" && !data.google.error && !data.google.items.length && (
          <p className="text-sm text-muted-foreground">{t.market.googleEmpty}</p>
        )}
        <div className="flex flex-wrap gap-2">
          {searches.map((g) => (
            <span key={g.term} className="inline-flex items-center overflow-hidden rounded-full border text-sm">
              <button
                type="button"
                className="inline-flex items-center gap-1.5 px-3 py-1 hover:bg-muted"
                title={g.news[0] ? `${g.news[0].title} (${g.news[0].source})` : undefined}
                onClick={() => {
                  scanFor(g.term);
                  navigate("/scan");
                }}
              >
                <Search className="size-3 text-muted-foreground" aria-hidden />
                {g.term}
                {g.traffic_text && <span className="font-mono text-xs text-muted-foreground">{g.traffic_text}</span>}
              </button>
              {g.news[0] && (
                <ExternalA href={g.news[0].url} className="border-l px-2 py-1 text-xs text-muted-foreground hover:bg-muted">
                  {t.market.googleNews(g.news[0].source || "↗")}
                </ExternalA>
              )}
            </span>
          ))}
        </div>
        {data.google.items.length > SHOWN * 2 && (
          <Button variant="ghost" size="sm" onClick={() => setAllSearches(!allSearches)}>
            {allSearches ? <ChevronUp /> : <ChevronDown />}
            {allSearches ? t.market.less : t.market.more}
          </Button>
        )}
      </div>
    </section>
  );
}
