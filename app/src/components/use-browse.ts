import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { usePick, usePicked } from "@/components/pick-for-content";
import type { Api, Clip } from "@/lib/api";
import { hidePickBar, showPickBar } from "@/lib/pick-bar";
import { forget, isSeen, isSkipped, remember, useSeenVersion } from "@/lib/seen";

/** Skip a video, or take the skip back: a saved one is hidden in the engine (it leaves every list), a Scan row the
 * engine has not saved is only remembered here. */
export function useSkip(api: Api) {
  const qc = useQueryClient();
  const reload = () => {
    for (const k of ["market", "clips", "watches", "watch-videos"]) qc.invalidateQueries({ queryKey: [k] });
  };
  const skip = useMutation({
    mutationFn: async (c: Clip) => {
      if (!c.scan_row) await api.setClipStatus(c.id, "hidden");
    },
    onMutate: (c) => {
      remember("skipped", c.id);
      showPickBar({ kind: "skipped", clip: c });
    },
    onSuccess: reload,
    onError: (e, c) => {
      forget("skipped", c.id);
      showPickBar({ kind: "skipped", clip: c, error: e.message });
    },
  });
  const undo = useMutation({
    mutationFn: async (c: Clip) => {
      if (!c.scan_row) await api.setClipStatus(c.id, "new");
    },
    onMutate: (c) => {
      forget("skipped", c.id);
      hidePickBar(c.id);
    },
    onSuccess: reload,
    onError: (e, c) => showPickBar({ kind: "skipped", clip: c, error: e.message }),
  });
  return { skip: (c: Clip) => skip.mutate(c), undo: (c: Clip) => undo.mutate(c) };
}

export type Browse = ReturnType<typeof useBrowse>;

/**
 * Going through a list of videos: which are shown, where the cursor is, what is open, and the keys that move it.
 * Space opens and closes, J / K or the arrows move, P picks (French, no note), X skips. Skipped videos leave the list;
 * with `hideSeen`, videos opened before this visit are left out too. `hidden`: the list is the hidden ones (X shows
 * them again). `all`: every video given is shown, as on the Picked screen. `onNearEnd` runs within three videos of the
 * end, for a list that loads as it goes.
 */
export function useBrowse(
  api: Api,
  clips: Clip[],
  { hideSeen = false, hidden = false, all = false, onNearEnd }: { hideSeen?: boolean; hidden?: boolean; all?: boolean; onNearEnd?: () => void } = {},
) {
  useSeenVersion();
  const isPicked = usePicked();
  const { toggle } = usePick(api);
  const { skip, undo } = useSkip(api);
  // seen during this visit stays on screen (it would jump away under the cursor); seen before is left out. Hiding them
  // on purpose hides those of this visit too.
  const visit = useRef(new Set<string>());
  const hiding = useRef(hideSeen);
  if (hiding.current !== hideSeen) {
    hiding.current = hideSeen;
    visit.current = new Set([...visit.current].filter((id) => id.startsWith("back:")));
  }
  const shown = clips.filter((c) =>
    all
      ? true
      : hidden
      ? c.status === "hidden" && !visit.current.has(`back:${c.id}`)
      : !isSkipped(c.id) && c.status !== "hidden" && !(hideSeen && (c.seen_at || isSeen(c.id)) && !visit.current.has(c.id)),
  );
  const [cursorId, setCursorId] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [keyed, setKeyed] = useState(false); // the cursor shows once the keys are used
  // a skipped video leaves the list: the cursor stays at its place, on the next one
  const lastAt = useRef(0);
  const found = cursorId ? shown.findIndex((c) => c.id === cursorId) : 0;
  const index = found >= 0 ? found : Math.max(0, Math.min(lastAt.current, shown.length - 1));
  lastAt.current = index;
  const clip: Clip | undefined = shown[index];

  const go = (i: number) => {
    const next = shown[Math.min(Math.max(0, i), shown.length - 1)];
    if (!next) return;
    setCursorId(next.id);
    document.querySelector(`[data-clip="${CSS.escape(next.id)}"]`)?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  };
  const show = (c: Clip) => {
    setCursorId(c.id);
    setOpen(true);
  };
  const remove = (c: Clip) => {
    // the cursor goes to the removed video's place, so the next one takes it
    if (c.id === clip?.id) setCursorId(c.id);
    if (hidden) {
      visit.current.add(`back:${c.id}`);
      undo(c);
    } else skip(c);
  };

  useEffect(() => {
    if (!open || !clip) return;
    visit.current.add(clip.id);
    if (isSeen(clip.id)) return;
    remember("seen", clip.id);
    if (!clip.scan_row) api.seenClip(clip.id).catch(() => undefined); // best effort: the local mark is enough
  }, [api, clip, open]);
  useEffect(() => {
    if (open && onNearEnd && shown.length && index >= shown.length - 3) onNearEnd();
  }, [open, onNearEnd, index, shown.length]);
  useEffect(() => {
    if (open && !clip) setOpen(false); // the last one was skipped
  }, [open, clip]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement | null;
      if (el && (/^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName) || el.isContentEditable)) return;
      if (e.metaKey || e.ctrlKey || e.altKey || !clip) return;
      if (document.querySelector('[role="alertdialog"], [role="menu"], [role="listbox"], [data-filters]')) return;
      const k = e.key.toLowerCase();
      const step = k === "j" || e.key === "ArrowRight" || (open && e.key === "ArrowDown") ? 1 : k === "k" || e.key === "ArrowLeft" || (open && e.key === "ArrowUp") ? -1 : 0;
      if (step) {
        e.preventDefault();
        setKeyed(true);
        // the first press only shows where the cursor is
        go(keyed || open ? index + step : index);
      } else if (e.key === " ") {
        if (!open && el?.closest("button, a, [role=tab]")) return; // Space presses the focused control
        e.preventDefault();
        if (open) setOpen(false);
        else show(clip);
      } else if (e.key === "Escape" && open) setOpen(false);
      else if ((open || keyed) && k === "p") toggle(clip, isPicked(clip));
      else if ((open || keyed) && k === "x") remove(clip);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  return { shown, clip, index, open, keyed, show, close: () => setOpen(false), go, remove, isPicked, togglePick: (c: Clip) => toggle(c, isPicked(c)), hidden };
}
