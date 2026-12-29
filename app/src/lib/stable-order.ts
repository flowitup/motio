import { useRef } from "react";

/** What is on screen keeps its place while the list grows or is read again; `reset` starts a new order. */
export function useStableOrder<T extends { id: string }>(items: T[], reset: string): T[] {
  const last = useRef<{ reset: string; ids: string[] }>({ reset: "", ids: [] });
  const byId = new Map(items.map((c) => [c.id, c]));
  const kept = last.current.reset === reset ? last.current.ids.filter((id) => byId.has(id)) : [];
  const known = new Set(kept);
  const ids = [...kept, ...items.filter((c) => !known.has(c.id)).map((c) => c.id)];
  last.current = { reset, ids };
  return ids.map((id) => byId.get(id)!);
}
