import { ArrowClockwiseIcon, CheckIcon, CircleNotchIcon, CopyIcon, MagnifyingGlassIcon, TranslateIcon, WarningIcon } from "@phosphor-icons/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router";
import { Empty, FilterMenu, Filters, HeadRow, HeadTabs, Notice, PageHead } from "@/components/page";
import { Button } from "@/components/ui/button";
import { TIME_WINDOWS, useApi, type TrendBoard, type TrendItem, type TrendWindow } from "@/lib/api";
import { store } from "@/lib/store";
import { t } from "@/i18n";

const BOARDS: TrendBoard[] = ["douyin", "bilibili", "baidu", "toutiao", "google", "tiktok"];
const COUNTRY_BOARDS: TrendBoard[] = ["google", "tiktok"];
const COUNTRIES = { google: ["FR", "DE", "VN", "US"], tiktok: ["FR", "DE", "VN", "US"] } as Record<string, string[]>;

/**
 * Trending: the keywords people search for right now, one platform at a time (owner, 2026-12-29). Douyin, Bilibili,
 * Baidu and Toutiao are China's; Google and TikTok are per country (in the filter). A keyword opens a scan of it on its
 * platform (Baidu's and Toutiao's on Douyin, Google's on YouTube), or is copied to be pasted in the Douyin app (owner,
 * 2026-12-30: "cho 2 nút, 1 là mở trong quét 2 là chép riêng"). The Chinese words can be put into Vietnamese.
 * A window (24 h … a month) lists every word the engine saw on the board in that time (it reads the China boards every
 * 30 minutes on its own): no board gives its past.
 */
const WINDOWS: TrendWindow[] = ["now", ...TIME_WINDOWS];
export default function TrendsPage() {
  const api = useApi()!;
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [board, setBoardState] = useState<TrendBoard>(() => {
    const b = store.get("motio.trends.board", "douyin") as TrendBoard;
    return BOARDS.includes(b) ? b : "douyin";
  });
  const [country, setCountryState] = useState(() => store.get("motio.trends.country", "FR"));
  const [win, setWinState] = useState<TrendWindow>(() => {
    const w = store.get("motio.trends.window", "now") as TrendWindow;
    return WINDOWS.includes(w) ? w : "now";
  });
  const setWin = (w: TrendWindow) => {
    setWinState(w);
    store.set("motio.trends.window", w);
  };
  const [copied, setCopied] = useState<string | null>(null);
  const setBoard = (b: TrendBoard) => {
    setBoardState(b);
    store.set("motio.trends.board", b);
  };
  const setCountry = (c: string) => {
    setCountryState(c);
    store.set("motio.trends.country", c);
  };
  const where = COUNTRY_BOARDS.includes(board) ? country : "CN";
  const key = ["trends", board, where, win];
  const list = useQuery({ queryKey: key, queryFn: () => api.trends(board, where, false, win), staleTime: 10 * 60_000 });
  const refresh = useMutation({
    mutationFn: () => api.trends(board, where, true, win),
    onSuccess: (d) => qc.setQueryData(key, d),
  });
  const translate = useMutation({
    mutationFn: () => api.trendsTranslate(board, where, win),
    onSuccess: (d) => qc.setQueryData(key, d),
  });
  const data = list.data;
  const site = data?.scan_site ?? "douyin";
  const scan = (item: TrendItem) => navigate("/scan", { state: { text: item.word, site } });
  const copy = async (item: TrendItem) => {
    await navigator.clipboard.writeText(item.word);
    setCopied(item.word);
    setTimeout(() => setCopied((w) => (w === item.word ? null : w)), 1500);
  };
  const chinese = !COUNTRY_BOARDS.includes(board);
  const top = Math.max(1, ...(data?.items ?? []).map((i) => i.heat ?? 0));

  return (
    <>
      <PageHead>
        <HeadRow>
          <HeadTabs<TrendBoard> label={t.trends.title} value={board} onChange={setBoard} tabs={BOARDS.map((b) => ({ id: b, label: t.trends.boards[b] }))} />
          <Filters>
            <FilterMenu label={t.trends.window} value={win} onChange={setWin} options={WINDOWS.map((w): [TrendWindow, string] => [w, t.trends.windows[w]])} />
            {COUNTRY_BOARDS.includes(board) && (
              <FilterMenu
                label={t.trends.country}
                value={country}
                onChange={setCountry}
                options={(COUNTRIES[board] ?? ["FR"]).map((c): [string, string] => [c, t.market.countries[c] ?? c])}
              />
            )}
            {chinese && (
              <Button variant="ghost" size="sm" onClick={() => translate.mutate()} disabled={translate.isPending || !data?.items.length}>
                {translate.isPending ? <CircleNotchIcon className="animate-spin" /> : <TranslateIcon />}
                {translate.isPending ? t.trends.translating : t.trends.translate}
              </Button>
            )}
            <Button variant="ghost" size="sm" onClick={() => refresh.mutate()} disabled={refresh.isPending}>
              {refresh.isPending ? <CircleNotchIcon className="animate-spin" /> : <ArrowClockwiseIcon />}
              {t.trends.refresh}
            </Button>
          </Filters>
        </HeadRow>
        <HeadRow className="flex-wrap gap-x-4 text-[13px] text-ink-3">
          <span>{t.trends.about[board]}</span>
          {data?.checked_at && <span>{t.trends.checked(t.since(data.checked_at, "long"))}</span>}
          {win !== "now" && data?.since != null && <span>{t.trends.since(t.day(data.since))}</span>}
          {board === "google" && <span>{t.trends.youtube}</span>}
        </HeadRow>
      </PageHead>
      <section aria-label={t.trends.boards[board]} aria-busy={list.isLoading} className="px-4 pb-10 min-[1140px]:pr-6 min-[1140px]:pl-5">
        {board === "tiktok" && data && (
          <div className="pb-4">
            <Notice>{data.logged_in ? t.trends.tiktokLogin : t.trends.tiktokVisitor}</Notice>
          </div>
        )}
        {(data?.error || translate.error || refresh.error) && (
          <div className="pb-4">
            <Notice tone="danger" icon={<WarningIcon weight="bold" className="size-[18px]" />}>
              {data?.error ?? (translate.error as Error | null)?.message ?? (refresh.error as Error | null)?.message}
            </Notice>
          </div>
        )}
        {list.isLoading ? (
          <p className="py-8 text-center text-ink-3">
            <CircleNotchIcon className="mr-2 inline size-4 animate-spin" />
            {t.scan.reading}
          </p>
        ) : !data?.items.length ? (
          <Empty title={t.trends.empty} />
        ) : (
          <ol className="grid gap-x-8 min-[900px]:grid-cols-2">
            {data.items.map((i) => {
              const moved = i.prev_rank == null ? null : i.prev_rank - i.rank;
              return (
                <li key={i.word} className="group flex items-center gap-3 border-b border-line py-1.5">
                  <span className="w-7 shrink-0 text-right text-[13px] text-ink-3 tabular-nums">{i.rank}</span>
                  <span className="min-w-0 flex-1" title={i.reads && i.last_at ? t.trends.seen(i.reads, t.since(i.last_at, "long")) : undefined}>
                    <span className="block truncate text-[15px] font-medium">{i.word}</span>
                    {(i.vi || i.note) && <span className="block truncate text-[12.5px] text-ink-3">{i.vi ?? i.note}</span>}
                  </span>
                  {data.items.some((x) => x.prev_rank !== undefined) && (
                    <span className="w-10 shrink-0 text-right text-[12px] text-ink-3">
                      {i.prev_rank === null ? t.trends.new : moved ? (moved > 0 ? t.trends.up(moved) : t.trends.down(-moved)) : ""}
                    </span>
                  )}
                  {i.heat != null && (
                    <span className="flex w-24 shrink-0 items-center gap-2" title={`${t.trends.heat}: ${i.heat.toLocaleString()}`}>
                      <span className="h-1 flex-1 overflow-hidden rounded-full bg-white/8">
                        <span className="block h-full rounded-full bg-ink-2" style={{ width: `${Math.max(4, (i.heat / top) * 100)}%` }} />
                      </span>
                      <span className="w-10 text-right text-[12px] text-ink-3 tabular-nums">{t.short(i.heat)}</span>
                    </span>
                  )}
                  <span className="flex shrink-0 items-center gap-1">
                    <Button variant="ghost" size="sm" onClick={() => scan(i)} title={t.trends.scanIt(t.market.tabs[site] ?? site)}>
                      <MagnifyingGlassIcon />
                      {t.trends.scan}
                    </Button>
                    <Button variant="ghost" size="sm" onClick={() => copy(i)} title={t.trends.copyIt} aria-live="polite">
                      {copied === i.word ? <CheckIcon /> : <CopyIcon />}
                      {copied === i.word ? t.trends.copied : t.trends.copy}
                    </Button>
                  </span>
                </li>
              );
            })}
          </ol>
        )}
      </section>
    </>
  );
}
