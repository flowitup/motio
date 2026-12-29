import { CaretDownIcon, CaretUpIcon } from "@phosphor-icons/react";
import { Cover } from "@/components/video-cover";
import type { Clip, ScanRow } from "@/lib/api";
import { cn } from "@/lib/utils";
import { length } from "@/lib/video";
import { t } from "@/i18n";

export type Col = "n" | "title" | "views" | "likes" | "comments" | "gain" | "posted" | "length" | "account" | "hot";
export type TableSort = { col: Col; up: boolean };

/** The number a column sorts by: a missing number sorts last. */
export function valueOf(r: ScanRow, col: Col, n: number): number | string {
  switch (col) {
    case "n":
      return n;
    case "title":
      return r.title.toLowerCase();
    case "account":
      return (r.uploader || "").toLowerCase();
    case "views":
      return r.views ?? -1;
    case "likes":
      return r.likes ?? -1;
    case "comments":
      return r.comments ?? -1;
    case "gain":
      return r.gain_h ?? (r.fresh ? -0.5 : -1);
    case "posted":
      return r.pubdate ?? -1;
    case "length":
      return r.duration ?? -1;
    case "hot":
      return r.hot ?? -1;
  }
}

const num = (n: number | null | undefined) => (n == null ? "–" : t.short(n));
const RIGHT: Col[] = ["views", "likes", "comments", "gain", "posted", "length", "hot"];

/**
 * The Scan results as a table, like Poiiky's Xưởng Video: a box to select each row, its number (#, the order the scan
 * read it in), cover, title, numbers and account. A click on the title opens the video in the viewer; a click on a
 * column's head sorts by it.
 */
export function ScanTable({
  rows,
  numbers,
  clips,
  selected,
  onSelect,
  onSelectPage,
  sort,
  onSort,
  onOpen,
  compared,
  cursor,
}: {
  rows: ScanRow[];
  numbers: Map<string, number>;
  clips: Map<string, Clip>;
  selected: Set<string>;
  onSelect: (id: string, on: boolean) => void;
  onSelectPage: (on: boolean) => void;
  sort: TableSort;
  onSort: (s: TableSort) => void;
  onOpen: (c: Clip) => void;
  compared: boolean;
  cursor?: string;
}) {
  const cols: Col[] = ["n", "title", "views", "likes", "comments", ...(compared ? (["gain"] as Col[]) : []), "posted", "length", "account", "hot"];
  const all = rows.length > 0 && rows.every((r) => selected.has(r.id));
  const head = (c: Col) => (
    <th key={c} scope="col" aria-sort={sort.col === c ? (sort.up ? "ascending" : "descending") : undefined} className={cn("px-2 py-2 font-medium whitespace-nowrap text-ink-3", RIGHT.includes(c) && "text-right", c === "title" && "w-full")}>
      <button type="button" onClick={() => onSort({ col: c, up: sort.col === c ? !sort.up : c === "n" || c === "title" || c === "account" })} className="inline-flex items-center gap-1 rounded hover:text-white">
        {t.scan.cols[c]}
        {sort.col === c && (sort.up ? <CaretUpIcon weight="bold" className="size-3" /> : <CaretDownIcon weight="bold" className="size-3" />)}
      </button>
    </th>
  );
  return (
    <div className="overflow-x-auto px-4 min-[1140px]:pr-6 min-[1140px]:pl-5">
      <table className="w-full border-separate border-spacing-0 text-[13.5px] leading-5">
        <thead className="sticky top-0 z-10 bg-ground">
          <tr className="text-left">
            <th scope="col" className="w-9 px-2 py-2">
              <input type="checkbox" aria-label={t.scan.selectAll} checked={all} onChange={(e) => onSelectPage(e.target.checked)} className="size-4 accent-[var(--color-primary)]" />
            </th>
            {cols.map(head)}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const n = numbers.get(r.id) ?? 0;
            const c = clips.get(r.id)!;
            const on = selected.has(r.id);
            return (
              <tr key={r.id} data-clip={r.id} className={cn("group", on && "bg-white/[0.04]", cursor === r.id && "outline-2 -outline-offset-2 outline-ink/60")}>
                <td className="border-t border-line px-2 py-1.5">
                  <input type="checkbox" aria-label={t.scan.selectRow(n)} checked={on} onChange={(e) => onSelect(r.id, e.target.checked)} className="size-4 accent-[var(--color-primary)]" />
                </td>
                <td className="border-t border-line px-2 py-1.5 text-right text-ink-3 tabular-nums">{n}</td>
                <td className="border-t border-line px-2 py-1.5">
                  <button type="button" onClick={() => onOpen(c)} className="flex min-w-0 items-center gap-3 rounded-md text-left hover:text-white">
                    <Cover clip={c} className="h-[45px] w-[80px] shrink-0 rounded-md" imgClassName="size-full object-cover" />
                    <span className="line-clamp-2 min-w-[180px] max-w-[520px]">{r.title || r.url}</span>
                    {r.fresh && <span className="shrink-0 rounded-full bg-white/10 px-1.5 text-[11.5px] text-ink-2">{t.scan.fresh}</span>}
                  </button>
                </td>
                <td className="border-t border-line px-2 py-1.5 text-right tabular-nums">{num(r.views)}</td>
                <td className="border-t border-line px-2 py-1.5 text-right tabular-nums">{num(r.likes)}</td>
                <td className="border-t border-line px-2 py-1.5 text-right tabular-nums">{num(r.comments)}</td>
                {compared && (
                  <td className="border-t border-line px-2 py-1.5 text-right whitespace-nowrap tabular-nums">
                    {r.gain_h != null ? (
                      <span title={r.gain != null ? `+${r.gain.toLocaleString()}` : undefined} className={r.gain_h > 0 ? "text-white" : "text-ink-3"}>
                        {t.scan.gainH(t.short(r.gain_h))}
                      </span>
                    ) : (
                      <span className="text-ink-3">–</span>
                    )}
                  </td>
                )}
                <td className="border-t border-line px-2 py-1.5 text-right whitespace-nowrap text-ink-2">{r.pubdate ? t.since(r.pubdate) : "–"}</td>
                <td className="border-t border-line px-2 py-1.5 text-right text-ink-2 tabular-nums">{r.duration ? length(r.duration) : "–"}</td>
                <td className="max-w-[180px] truncate border-t border-line px-2 py-1.5 text-ink-2">{r.uploader || "–"}</td>
                <td className="border-t border-line px-2 py-1.5 text-right tabular-nums">{r.hot ?? "–"}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
