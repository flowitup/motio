import { useSyncExternalStore } from "react";
import type { Clip } from "@/lib/api";

/** What the bar at the bottom says: a video was just picked (or that failed), taken back, or skipped; "change" opens it
 * on an older pick, for its language and its note. */
export type PickBarState = { kind: "picked" | "change" | "unpicked" | "skipped"; clip: Clip; error?: string };
type Shown = PickBarState & { at: number };

let shown: Shown | null = null;
const listeners = new Set<() => void>();
const set = (s: Shown | null) => {
  shown = s;
  listeners.forEach((f) => f());
};

export const showPickBar = (s: PickBarState) => set({ ...s, at: Date.now() });
/** Take the bar away; with an id, only while it is about that video. */
export const hidePickBar = (id?: string) => shown && (!id || shown.clip.id === id) && set(null);

export function usePickBar(): Shown | null {
  return useSyncExternalStore(
    (f) => {
      listeners.add(f);
      return () => {
        listeners.delete(f);
      };
    },
    () => shown,
  );
}
