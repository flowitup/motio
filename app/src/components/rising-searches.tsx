import { TrendUpIcon } from "@phosphor-icons/react";
import { Chip, PanelItem, PanelTitle } from "@/components/page";
import type { GoogleSearch } from "@/lib/api";
import { t } from "@/i18n";

const SHOWN = 7;
const news = (s: GoogleSearch) => (s.news[0] ? `${s.news[0].title} (${s.news[0].source})` : undefined);

type Props = { items: GoogleSearch[] | undefined; country: string; onPick: (term: string) => void };

/** Google's rising searches of a country, under an empty search box: a click scans one. */
export function RisingPanel({ items = [], country, onPick }: Props) {
  if (!items.length) return null;
  return (
    <>
      <PanelTitle>{t.market.google(country)}</PanelTitle>
      {items.slice(0, SHOWN).map((s) => (
        <PanelItem key={s.term} onClick={() => onPick(s.term)} title={news(s)}>
          <TrendUpIcon className="text-ink-3" />
          <span className="min-w-0 flex-1 truncate">{s.term}</span>
          {s.traffic_text && <span className="text-[12.5px] font-normal text-ink-3">{s.traffic_text}</span>}
        </PanelItem>
      ))}
    </>
  );
}

/** The same, as chips on an empty page. */
export function RisingChips({ items = [], country, onPick }: Props) {
  if (!items.length) return null;
  return (
    <div className="mt-9">
      <p className="mb-3 text-[13px] text-ink-3">{t.market.google(country)}</p>
      <div className="flex flex-wrap justify-center gap-2">
        {items.slice(0, SHOWN + 3).map((s) => (
          <Chip key={s.term} onClick={() => onPick(s.term)} title={news(s)}>
            <span className="max-w-64 truncate">{s.term}</span>
            {s.traffic_text && <span className="text-[12.5px] font-normal text-ink-3">{s.traffic_text}</span>}
          </Chip>
        ))}
      </div>
    </div>
  );
}
