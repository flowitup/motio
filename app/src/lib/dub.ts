import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import type { Clip, Dub, DubEdit } from "@/lib/api";

/** "Dub" on a video, anywhere: the Dubbing screen opens with that film ready to start (nothing is spent before). */
export function useDubFilm() {
  const navigate = useNavigate();
  return (film: Clip) => navigate("/dubs", { state: { film } });
}
/** The film the Dubbing screen was opened with, from the router's state. */
export const filmOf = (state: unknown): Clip | null => {
  const film = (state as { film?: Clip } | null)?.film;
  return film?.url ? film : null;
};

/**
 * What one tab of a dub has changed and not saved yet. The page has one Save for every tab (QA 2026-12-29: each tab had
 * its own, so saving the Look tab left the sound changes unsaved): `body` is the tab's part of one edit, or `save` its
 * own request (the parts), `saved` runs once it went through, `discard` puts the tab back as saved.
 */
export type DubDraft = { n: number; body?: () => DubEdit; save?: () => Promise<Dub>; saved?: () => void; discard: () => void };

/** Changes one dub and shows at once what the engine answers. */
export function useDubChange<T>(id: number, change: (v: T) => Promise<Dub>, done?: () => void) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: change,
    onSuccess: (d) => {
      qc.setQueryData(["dub", id], d);
      qc.invalidateQueries({ queryKey: ["dubs"] });
      done?.();
    },
  });
}
