import type { Watch, WatchKind } from "@/lib/api";

/** Following is accounts only (owner, 2026-12-29): saved searches and the Douyin / Bilibili lists stay in the database,
 * unshown and unchecked; the Market shows those lists and Scan searches keywords. Same list as `watch.ACCOUNT_KINDS`. */
export const ACCOUNT_KINDS: WatchKind[] = ["account", "channel", "space", "playlist"];

/** The account's name, or its address while the site has not given one. */
export const watchName = (w: Watch) => w.name || w.target.replace(/^https?:\/\/(www\.)?/, "");
