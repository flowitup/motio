import { useEffect, useSyncExternalStore } from "react";

/** The picture whose light fills the top of the window (`.glow` in index.css). A page sets it, the shell draws it. */
let glow: string | null = null;
const listeners = new Set<() => void>();
const setGlow = (url: string | null) => {
  if (glow === url) return;
  glow = url;
  listeners.forEach((f) => f());
};

/** Light the page with this picture while the page is open. */
export function useGlow(url: string | null | undefined) {
  useEffect(() => {
    setGlow(url || null);
    return () => setGlow(null);
  }, [url]);
}

export function useGlowUrl(): string | null {
  return useSyncExternalStore(
    (f) => {
      listeners.add(f);
      return () => {
        listeners.delete(f);
      };
    },
    () => glow,
  );
}
