import type { Clip, ScanMode, ScanRow, Site } from "@/lib/api";

/** Scanned together: one search fills these at once. The Chinese ones are searched when their tab is looked at. */
const WEST: Site[] = ["youtube", "tiktok", "facebook"];
const CHINA: Site[] = ["douyin", "bilibili"];
export const SITES: Site[] = [...WEST, ...CHINA];
export const inChina = (site: Site) => CHINA.includes(site);
/** The platforms one search reads: the one on screen first, then the others of its side of the world. */
export const sitesWith = (site: Site): Site[] => [site, ...(inChina(site) ? CHINA : WEST).filter((s) => s !== site)];

/** The platform an account link belongs to, from its host. */
export function siteOfLink(url: string): Site | null {
  let host = "";
  try {
    host = new URL(url.trim()).hostname.toLowerCase();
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
  if (!word) return [];
  return sites.flatMap((site): { site: Site; mode: ScanMode; text: string }[] => {
    const m = modes[site] ?? [];
    if (tag && m.includes("hashtag")) return [{ site, mode: "hashtag", text: word.replace(/\s+/g, "") }];
    if (m.includes("keyword")) return [{ site, mode: "keyword", text: word }];
    if (m.includes("hashtag")) return [{ site, mode: "hashtag", text: word.replace(/\s+/g, "") }];
    return [];
  });
}

/** A Scan row as a video of a grid; picking it sends the row to the engine. */
export function asClip(r: ScanRow, picked: Map<string, Clip>): Clip {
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
export function saveCsv(rows: ScanRow[]) {
  const head = ["platform", "video_id", "url", "title", "account", "hot", "language", "likes", "views", "duration_s", "posted"];
  const lines = rows.map((r) =>
    [r.site, r.video_id, r.url, r.title, r.uploader, r.hot, r.language, r.likes, r.views, r.duration, r.pubdate ? new Date(r.pubdate * 1000).toISOString() : ""]
      .map(cell)
      .join(","),
  );
  const body = "\uFEFF" + [head.join(","), ...lines].join("\r\n"); // BOM: Excel reads the Chinese titles as UTF-8
  const url = URL.createObjectURL(new Blob([body], { type: "text/csv;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = `motio-scan-${new Date().toISOString().slice(0, 16).replace(/[:T]/g, "-")}.csv`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
