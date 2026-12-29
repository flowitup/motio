import type { Clip, MarketClip, Site } from "@/lib/api";
import { t } from "@/i18n";

/** What the numbers must reach before they are said (motio/growth.py: SPEEDUP_SHOWN, OUTLIER_SHOWN, REACH_SHOWN). */
export const RISING = 1.5;
export const BEATS_CHANNEL = 3;
export const BEATS_FOLLOWERS = 10;

/** ×1.5 and more: views an hour now against the video's own average since it was posted. */
export const rising = (c: Clip) => (c.speedup != null && c.speedup >= RISING ? c.speedup : null);

/** Sites whose covers stand upright. Douyin's list holds both shapes: its covers are cut wide, its player looks. */
export const isTall = (site: Site | string) => site === "tiktok" || site === "facebook";

/** 9:16 or 16:9, for the player. `cover` is the picture's real size, once loaded. */
export function isUpright(c: Clip, cover?: { w: number; h: number } | null): boolean {
  if (c.site === "tiktok") return true;
  if (c.site === "facebook") return c.url.includes("/reel");
  if (c.site === "youtube") return c.url.includes("/shorts/");
  if (c.site === "douyin") return cover ? cover.h > cover.w : false;
  return false;
}

/** The video's own id on its site: the part of the clip id after "site:". */
export const ownId = (c: Clip) => c.id.slice(c.id.indexOf(":") + 1);

/** The cover at the size it is drawn: YouTube and Bilibili serve small copies, so a grid loads fast. */
export function coverOf(c: Clip, size: "card" | "large"): string | null {
  const url = c.thumbnail;
  if (!url) return null;
  if (/^https:\/\/i\d*\.ytimg\.com\/vi\//.test(url) && !url.includes("?"))
    return url.replace(/[^/]+\.jpg$/, size === "card" ? "hqdefault.jpg" : "maxresdefault.jpg");
  if (/^https:\/\/[a-z0-9]+\.hdslb\.com\/bfs\//.test(url) && !url.includes("@"))
    return `${url}@${size === "card" ? "480w_300h" : "1280w_800h"}_1c.webp`;
  return url;
}

/** "3:05", "1:02:05". */
export function length(sec: number): string {
  const s = Math.round(sec);
  const [h, m] = [Math.floor(s / 3600), Math.floor((s % 3600) / 60)];
  const ss = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${ss}` : `${m}:${ss}`;
}

/** "Grand Dehors · 512K views in 19 hours, 9× the channel's usual": the numbers of one video, said once. */
export function sentence(c: Clip, withChannel = true): string {
  const count = c.views != null ? t.video.views(t.short(c.views)) : c.likes != null ? t.video.likes(t.short(c.likes)) : null;
  const age = c.pubdate ? t.since(c.pubdate, "long") : null;
  let said = count && age ? t.video.countIn(count, age) : (count ?? (age ? t.video.postedFor(age) : ""));
  const beats =
    c.outlier != null && c.outlier >= 2
      ? t.video.beatsChannel(t.times(c.outlier))
      : c.reach != null && c.reach >= BEATS_FOLLOWERS
        ? t.video.beatsFollowers(t.times(c.reach))
        : null;
  if (said && beats) said = `${said}, ${beats}`;
  return [withChannel ? c.uploader : null, said].filter(Boolean).join(" · ");
}

/** Since the read before: new on its list, or how many places it moved. Null when the list has no rank. */
export function movement(c: Clip): string | null {
  if (c.rank == null || !("prev_rank" in c)) return null;
  const prev = (c as MarketClip).prev_rank;
  if (prev == null) return t.market.rankNew;
  const moved = prev - c.rank;
  return moved > 0 ? t.market.rankUp(moved) : moved < 0 ? t.market.rankDown(-moved) : null;
}

export type Tag = "short" | "vertical" | "engaging";
export const SHORT_SECONDS = 60;
export const ENGAGING = 0.08; // likes + comments ÷ views: 8% and more is well above what most videos get

/** Quick labels for a card (owner, 2026-12-29, from Poiiky): short, vertical when it is known, high engagement. */
export function tagsOf(c: Clip): { tag: Tag; pct?: number }[] {
  const out: { tag: Tag; pct?: number }[] = [];
  if (c.duration && c.duration <= SHORT_SECONDS) out.push({ tag: "short" });
  if (c.site === "tiktok" || (c.site === "youtube" && c.url.includes("/shorts/")) || (c.site === "facebook" && c.url.includes("/reel"))) out.push({ tag: "vertical" });
  const talk = (c.likes ?? 0) + (c.comments ?? 0);
  if (c.views && c.views >= 1000 && talk / c.views >= ENGAGING) out.push({ tag: "engaging", pct: Math.round((talk / c.views) * 100) });
  return out;
}
