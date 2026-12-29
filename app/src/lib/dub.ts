import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import type { Clip, Dub } from "@/lib/api";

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
