import { useMutation, useQueryClient } from "@tanstack/react-query";
import { BookmarkCheck, BookmarkPlus, Loader2 } from "lucide-react";
import { useState } from "react";
import { Choice, Field } from "@/components/form";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { LANGS, type Api, type Clip, type Lang, type PickBody } from "@/lib/api";
import { cn } from "@/lib/utils";
import { t } from "@/i18n";

/** What the engine stores for a Scan row it has not saved (it keeps it as "old" so it can be picked). */
function rowOf(c: Clip): Partial<Clip> {
  const { id, site, url, title, uploader, duration, views, likes, comments, pubdate, thumbnail, language } = c;
  return { id, site, url, title, uploader, duration, views, likes, comments, pubdate, thumbnail, language };
}

/** Pick a clip for Content (with a note and a language) or take it back; every list showing it reloads. */
export function usePick(api: Api, clip: Clip) {
  const qc = useQueryClient();
  const done = () => {
    qc.invalidateQueries({ queryKey: ["clips"] });
    qc.invalidateQueries({ queryKey: ["picked"] });
    qc.invalidateQueries({ queryKey: ["watch-videos"] });
    qc.invalidateQueries({ queryKey: ["market"] });
  };
  const pick = useMutation({
    mutationFn: (body?: PickBody) => api.pickClip(clip.id, clip.scan_row ? { ...body, row: rowOf(clip) } : body),
    onSuccess: done,
  });
  const unpick = useMutation({ mutationFn: () => api.unpickClip(clip.id), onSuccess: done });
  return { pick, unpick, busy: pick.isPending || unpick.isPending, error: pick.error ?? unpick.error };
}

/** The pick button: opens a small form (note for Content, target language); once picked, it takes the pick back. */
export function PickButton({ api, clip, size, className }: { api: Api; clip: Clip; size?: "sm" | "lg"; className?: string }) {
  const { pick, unpick, busy } = usePick(api, clip);
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  const [lang, setLang] = useState<Lang>("fr");
  const picked = !!clip.picked_at;
  return (
    <>
      <Button
        variant={picked ? "outline" : "default"}
        size={size}
        className={className}
        title={picked ? t.clips.unpick : t.clips.pickHint}
        aria-pressed={picked}
        disabled={busy}
        onClick={() => (picked ? unpick.mutate() : setOpen(true))}
      >
        {busy ? <Loader2 className="animate-spin" /> : picked ? <BookmarkCheck className="text-mint" /> : <BookmarkPlus />}
        {picked ? t.clips.picked : t.clips.pick}
      </Button>
      <AlertDialog open={open} onOpenChange={setOpen}>
        <AlertDialogContent>
          <form
            className="grid gap-4"
            onSubmit={(e) => {
              e.preventDefault();
              pick.mutate({ note: note.trim() || undefined, lang }, { onSuccess: () => setOpen(false) });
            }}
          >
            <AlertDialogHeader>
              <AlertDialogTitle>{t.clips.pick}</AlertDialogTitle>
              <AlertDialogDescription className="line-clamp-2">{clip.title || clip.url}</AlertDialogDescription>
            </AlertDialogHeader>
            <Field label={t.pick.note} hint={t.pick.noteHint}>
              <Textarea value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} rows={3} placeholder={t.pick.notePlaceholder} />
            </Field>
            <Field label={t.pick.lang}>
              <Choice value={lang} onChange={(v) => setLang(v as Lang)} options={LANGS.map((l) => [l, t.pick.langs[l]])} className="w-48" />
            </Field>
            {pick.error && <p className="text-sm text-destructive">{pick.error.message}</p>}
            <AlertDialogFooter>
              <AlertDialogCancel type="button">{t.common.cancel}</AlertDialogCancel>
              <Button type="submit" disabled={pick.isPending}>
                {pick.isPending ? <Loader2 className="animate-spin" /> : <BookmarkPlus />}
                {t.clips.pick}
              </Button>
            </AlertDialogFooter>
          </form>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}

/** Once picked: where the pick stands for Content (waiting, taken, done), its language and the note. */
export function PickNote({ clip, className }: { clip: Clip; className?: string }) {
  if (!clip.picked_at || !clip.pick_state) return null;
  const lang = clip.target_lang && clip.target_lang in t.pick.langs ? t.pick.langs[clip.target_lang as Lang] : null;
  return (
    <div className={cn("text-muted-foreground", className)}>
      <span className="font-medium text-foreground">{t.pick.states[clip.pick_state]}</span>
      {lang && <span> · {lang}</span>}
      {clip.pick_note && <span> · “{clip.pick_note}”</span>}
    </div>
  );
}
