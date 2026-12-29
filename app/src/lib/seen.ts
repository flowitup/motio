import { useSyncExternalStore } from "react";

/** Videos seen (preview opened) or skipped on this machine. Saved videos also carry `seen_at` / status "hidden" in the
 * engine; a Scan row the engine has not saved is only known here. Each list keeps its newest KEEP ids. */
const KEEP = 5000;
type Kind = "seen" | "skipped";

const load = (kind: Kind): string[] => {
  try {
    const v = JSON.parse(localStorage.getItem(`motio.browse.${kind}`) ?? "[]");
    return Array.isArray(v) ? v.filter((x) => typeof x === "string") : [];
  } catch {
    return [];
  }
};

const sets: Record<Kind, Set<string>> = { seen: new Set(load("seen")), skipped: new Set(load("skipped")) };
let version = 0;
const listeners = new Set<() => void>();

function save(kind: Kind, ids: string[]) {
  sets[kind] = new Set(ids);
  try {
    localStorage.setItem(`motio.browse.${kind}`, JSON.stringify(ids));
  } catch {
    // storage full or blocked: kept until the app closes
  }
  version++;
  listeners.forEach((f) => f());
}

export function remember(kind: Kind, id: string) {
  if (!sets[kind].has(id)) save(kind, [...sets[kind], id].slice(-KEEP));
}

/** Take marks back (a skip undone, hidden videos shown again). */
export function forget(kind: Kind, ...ids: string[]) {
  if (ids.some((id) => sets[kind].has(id))) save(kind, [...sets[kind]].filter((x) => !ids.includes(x)));
}

export const isSeen = (id: string) => sets.seen.has(id);
export const isSkipped = (id: string) => sets.skipped.has(id);

/** Re-render when a video is marked seen or skipped. */
export function useSeenVersion() {
  return useSyncExternalStore(
    (f) => {
      listeners.add(f);
      return () => {
        listeners.delete(f);
      };
    },
    () => version,
  );
}
