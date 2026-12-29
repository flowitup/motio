import { CheckIcon } from "@phosphor-icons/react";
import { useEffect, useRef, useState } from "react";
import { usePick } from "@/components/pick-for-content";
import { useSkip } from "@/components/use-browse";
import { Cover } from "@/components/video-cover";
import { LANGS, useApi, type Api, type Lang } from "@/lib/api";
import { hidePickBar, usePickBar, type PickBarState } from "@/lib/pick-bar";
import { cn } from "@/lib/utils";
import { t } from "@/i18n";

const STAYS = 8_000; // ms, longer while it is pointed at or typed in
const QUIET = "h-9 shrink-0 rounded-[10px] px-[13px] text-[13.5px] font-medium whitespace-nowrap text-[#E9EAEE] transition-colors hover:bg-fill disabled:opacity-50";

/** What a click on "pick" or "skip" did, at the bottom of the window: change it, add to it, or undo it. */
function Bar({ api, state }: { api: Api; state: PickBarState }) {
  const { clip, kind, error } = state;
  const editable = (kind === "picked" || kind === "change") && !error;
  const { pick, unpick } = usePick(api);
  const { undo } = useSkip(api);
  const [lang, setLang] = useState<Lang>(clip.picked_at && clip.target_lang ? clip.target_lang : "fr");
  const [note, setNote] = useState(clip.picked_at ? (clip.pick_note ?? "") : "");
  const [saved, setSaved] = useState(note);
  const [writing, setWriting] = useState(false);
  const [held, setHeld] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (held || writing) return;
    const timer = setTimeout(() => hidePickBar(clip.id), STAYS);
    return () => clearTimeout(timer);
  }, [clip.id, held, writing, lang, saved]);
  const save = () => {
    const text = note.trim();
    setWriting(false);
    setNote(text);
    if (text === saved) return;
    setSaved(text); // an empty note takes it away
    pick(clip, { note: text, lang });
  };
  const last = () => {
    if (kind === "change") hidePickBar(clip.id);
    else if (kind === "picked") unpick(clip, true);
    else if (kind === "unpicked") pick(clip, { note: clip.pick_note ?? undefined, lang: clip.target_lang ?? undefined });
    else undo(clip);
  };
  const title = clip.title || clip.url;
  return (
    <div
      ref={box}
      role="status"
      onMouseEnter={() => setHeld(true)}
      onMouseLeave={() => setHeld(false)}
      onFocus={() => setHeld(true)}
      onBlur={(e) => !box.current?.contains(e.relatedTarget) && setHeld(false)}
      className="pointer-events-auto flex max-w-full min-w-0 animate-rise-in items-center gap-3.5 rounded-2xl bg-raised py-[9px] pr-2.5 pl-[9px] shadow-float"
    >
      <Cover clip={clip} className="h-10 w-[71px] shrink-0 rounded-lg" />
      <div className="min-w-0">
        <strong className={cn("flex items-center gap-1.5 text-sm font-semibold", error && "text-danger")}>
          {error ? t.pickBar.failed : t.pickBar[kind === "change" ? "picked" : kind]}
          {editable && <CheckIcon weight="bold" className="size-3.5 text-rise" />}
        </strong>
        <small className="block max-w-60 truncate text-[12.5px] leading-[18px] text-[#B6B9C4]" title={error || title}>
          {error || title}
        </small>
      </div>
      {editable && writing && (
        <form
          className="flex min-w-0 items-center gap-1.5"
          onSubmit={(e) => {
            e.preventDefault();
            save();
          }}
        >
          <input
            autoFocus
            value={note}
            maxLength={500}
            onChange={(e) => setNote(e.target.value)}
            onKeyDown={(e) => {
              if (e.key !== "Escape") return;
              e.stopPropagation();
              setNote(saved);
              setWriting(false);
            }}
            aria-label={t.pickBar.noteLabel}
            placeholder={t.pickBar.notePlaceholder}
            className="h-9 w-72 min-w-0 rounded-[10px] bg-black/28 px-3 text-sm outline-none placeholder:text-ink-3 focus:shadow-[0_0_0_2px_rgb(255_255_255/0.85)]"
          />
          <button type="submit" className={cn(QUIET, "bg-pressed text-white hover:bg-[#51546a]")}>
            {t.pickBar.save}
          </button>
        </form>
      )}
      {editable && !writing && (
        <>
          <div role="radiogroup" aria-label={t.pickBar.langLabel} className="flex shrink-0 rounded-[11px] bg-black/28 p-[3px]">
            {LANGS.map((l) => (
              <button
                key={l}
                type="button"
                role="radio"
                aria-checked={lang === l}
                onClick={() => {
                  if (l === lang) return;
                  setLang(l);
                  pick(clip, { lang: l });
                }}
                className={cn("h-[30px] rounded-lg px-[13px] text-[13.5px] font-medium whitespace-nowrap", lang === l ? "bg-pressed text-white" : "text-[#B6B9C4] hover:text-white")}
              >
                {t.pickBar.langs[l]}
              </button>
            ))}
          </div>
          <button type="button" className={cn(QUIET, "-ml-1.5")} onClick={() => setWriting(true)}>
            {saved ? t.pickBar.editNote : t.pickBar.addNote}
          </button>
        </>
      )}
      {!error && !writing && (
        <button type="button" className={cn(QUIET, editable && "-ml-3.5")} onClick={last}>
          {kind === "change" ? t.pickBar.close : t.pickBar.undo}
        </button>
      )}
    </div>
  );
}

export function PickBar() {
  const api = useApi();
  const state = usePickBar();
  if (!api || !state) return null;
  return (
    <div className="pointer-events-none absolute inset-x-4 bottom-[22px] left-[calc(76px+1rem)] z-20 flex justify-center">
      <Bar key={`${state.kind}:${state.clip.id}`} api={api} state={state} />
    </div>
  );
}
