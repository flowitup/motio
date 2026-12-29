import { BookmarkSimpleIcon } from "@phosphor-icons/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { useApi, type Clip } from "@/lib/api";
import { cn } from "@/lib/utils";
import { t } from "@/i18n";

/** "Save for later": the video goes to the Saved tab, nothing is handed to Content (owner, 2026-12-29, from Poiiky). */
export function useSaved() {
  const api = useApi()!;
  const qc = useQueryClient();
  const saved = useQuery({ queryKey: ["saved"], queryFn: () => api.saved(), staleTime: 30_000 });
  const ids = new Set((saved.data ?? []).map((c) => c.id));
  const toggle = useMutation({
    mutationFn: (c: Clip) => {
      const { id, site, url, title, uploader, duration, views, likes, comments, pubdate, thumbnail } = c;
      return ids.has(c.id) ? api.unsaveClip(c.id) : api.saveClip(c.id, c.scan_row ? { id, site, url, title, uploader, duration, views, likes, comments, pubdate, thumbnail } : undefined);
    },
    onSettled: () => qc.invalidateQueries({ queryKey: ["saved"] }),
  });
  return { isSaved: (c: Clip) => ids.has(c.id), toggle: (c: Clip) => toggle.mutate(c), busy: toggle.isPending, list: saved.data ?? [] };
}

export function SaveButton({ clip, className }: { clip: Clip; className?: string }) {
  const { isSaved, toggle, busy } = useSaved();
  const on = isSaved(clip);
  return (
    <Button variant="glass" onClick={() => toggle(clip)} disabled={busy} aria-pressed={on} title={on ? t.saved.unsave : t.saved.save} className={cn(className)}>
      <BookmarkSimpleIcon weight={on ? "fill" : "bold"} />
      {on ? t.saved.saved : t.saved.save}
    </Button>
  );
}
