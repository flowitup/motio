import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useSyncExternalStore } from "react";
import type { Api, Clip, Lang, PickBody } from "@/lib/api";
import { hidePickBar, showPickBar } from "@/lib/pick-bar";
import { cn } from "@/lib/utils";
import { t } from "@/i18n";

/** What the engine stores for a Scan row it has not saved (it keeps it as "old" so it can be picked). */
function rowOf(c: Clip): Partial<Clip> {
  const { id, site, url, title, uploader, duration, views, likes, comments, pubdate, thumbnail, language } = c;
  return { id, site, url, title, uploader, duration, views, likes, comments, pubdate, thumbnail, language };
}

// A click shows at once: until the lists are read again, what was just clicked wins over what they say.
const clicked = new Map<string, boolean>();
let version = 0;
const listeners = new Set<() => void>();
function setClicked(id: string, picked: boolean | null) {
  if (picked === null) clicked.delete(id);
  else clicked.set(id, picked);
  version++;
  listeners.forEach((f) => f());
}
/** Whether a video is picked, from the last click or from its row. Re-renders on a click. */
export function usePicked(): (c: Clip) => boolean {
  useSyncExternalStore(
    (f) => {
      listeners.add(f);
      return () => {
        listeners.delete(f);
      };
    },
    () => version,
  );
  return (c) => clicked.get(c.id) ?? !!c.picked_at;
}

/**
 * Pick a video for Content or take it back. One click picks it (French, no note); the bar that shows then changes the
 * language, adds a note or takes it back. Taking back a pick forgets its note, so the bar offers to undo that too
 * (`quiet`: not when it was the bar's own undo). Every list showing the video reloads.
 */
export function usePick(api: Api) {
  const qc = useQueryClient();
  const done = async (id: string) => {
    await Promise.all(["clips", "picked", "watch-videos", "market"].map((k) => qc.invalidateQueries({ queryKey: [k] })));
    setClicked(id, null);
  };
  const pick = useMutation({
    mutationFn: ({ clip, body }: { clip: Clip; body?: PickBody }) => api.pickClip(clip.id, clip.scan_row ? { ...body, row: rowOf(clip) } : body),
    onMutate: ({ clip }) => {
      setClicked(clip.id, true);
      showPickBar({ kind: "picked", clip });
    },
    onSuccess: (_, { clip }) => done(clip.id),
    onError: (e, { clip }) => {
      setClicked(clip.id, null);
      showPickBar({ kind: "picked", clip, error: e.message });
    },
  });
  const unpick = useMutation({
    mutationFn: ({ clip }: { clip: Clip; quiet?: boolean }) => api.unpickClip(clip.id),
    onMutate: ({ clip, quiet }) => {
      setClicked(clip.id, false);
      if (quiet) hidePickBar(clip.id);
      else showPickBar({ kind: "unpicked", clip });
    },
    onSuccess: (_, { clip }) => done(clip.id),
    onError: (e, { clip }) => {
      setClicked(clip.id, null);
      showPickBar({ kind: "unpicked", clip, error: e.message });
    },
  });
  return {
    toggle: (clip: Clip, picked: boolean) => (picked ? unpick.mutate({ clip }) : pick.mutate({ clip })),
    pick: (clip: Clip, body?: PickBody) => pick.mutate({ clip, body }),
    unpick: (clip: Clip, quiet?: boolean) => unpick.mutate({ clip, quiet }),
  };
}

/** Once picked: where the pick stands for Content (waiting, taken, done), its language and the note. */
export function PickNote({ clip, className }: { clip: Clip; className?: string }) {
  if (!clip.picked_at || !clip.pick_state) return null;
  const lang = clip.target_lang && clip.target_lang in t.pick.langs ? t.pick.langs[clip.target_lang as Lang] : null;
  return (
    <p className={cn("text-ink-2", className)}>
      {[t.pick.states[clip.pick_state], lang].filter(Boolean).join(" · ")}
      {clip.pick_note && <span className="text-ink-3"> · {clip.pick_note}</span>}
    </p>
  );
}
