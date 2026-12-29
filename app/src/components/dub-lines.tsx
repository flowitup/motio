import { useEffect, useMemo, useState } from "react";
import { isBusy } from "@/components/dub-state";
import { SaveBar } from "@/components/save-bar";
import { Button } from "@/components/ui/button";
import type { Api, Dub, DubEdit, DubLine } from "@/lib/api";
import { useDubChange } from "@/lib/dub";
import { clock } from "@/lib/timecode";
import { t } from "@/i18n";

const PAGE = 120; // lines shown at a time (a two-hour film has well over a thousand)
const FASTER = 1.15; // what reading a line faster absorbs

/** One line: when it is said (a click plays the film from there), the original words, and the French under them. */
function Line({ line, lang, text, speaker, speakers, locked, onText, onSpeaker, onSeek }: {
  line: DubLine;
  lang?: string;
  text: string;
  speaker: string;
  speakers: [string, string][]; // label, and who it is
  locked: boolean;
  onText: (v: string) => void;
  onSpeaker: (v: string) => void;
  onSeek: (at: number) => void;
}) {
  const at = line.placed?.at ?? line.at;
  const long = line.max != null && text.length > line.max * FASTER;
  return (
    <li className="grid grid-cols-[52px_minmax(0,1fr)_auto] gap-x-2 rounded-xl px-2.5 py-2 transition-colors focus-within:bg-white/4 hover:bg-white/4">
      <button type="button" onClick={() => onSeek(at)} title={t.dub.playFrom(clock(at))} aria-label={t.dub.playFrom(clock(at))} className="h-fit rounded-md text-left text-[12.5px] leading-[18px] text-ink-3 tabular-nums hover:text-white">
        {clock(at)}
      </button>
      <div className="min-w-0">
        <p lang={lang} className="text-[12.5px] leading-[18px] text-ink-3">
          {line.src}
        </p>
        <textarea
          rows={Math.max(1, Math.ceil(text.length / 64))} // for a WebKit without field-sizing
          value={text}
          onChange={(e) => onText(e.target.value)}
          disabled={locked}
          lang="fr"
          aria-label={`${t.dub.lineFrench} ${clock(line.at)}`}
          placeholder={t.dub.lineSilent}
          className="-mx-2 mt-px block field-sizing-content w-[calc(100%+1rem)] resize-none rounded-lg bg-transparent px-2 py-1 text-[15px] leading-[22px] transition-colors outline-none placeholder:text-ink-3 enabled:hover:bg-fill enabled:focus:bg-fill disabled:text-ink-2"
        />
        {long && <p className="text-[12.5px] leading-[18px] text-danger">{t.dub.lineTooLong(text.length, line.max!)}</p>}
      </div>
      {speakers.length > 1 && (
        <select
          value={speaker}
          onChange={(e) => onSpeaker(e.target.value)}
          disabled={locked}
          aria-label={t.dub.lineSpeaker}
          title={t.dub.lineSpeaker}
          className="h-[30px] w-[108px] appearance-none self-end truncate rounded-lg bg-transparent px-2.5 text-right text-[13px] text-ink-2 transition-colors [text-align-last:right] enabled:hover:bg-fill enabled:hover:text-white"
        >
          {/* a speaker whose lines were all cut is no longer in the list, but a line can still be theirs */}
          {(speakers.some(([s]) => s === speaker) ? speakers : [[speaker, speaker], ...speakers]).map(([s, who]) => (
            <option key={s} value={s}>
              {who}
            </option>
          ))}
        </select>
      )}
    </li>
  );
}

/** The French lines, under the original's: write over one, give it to another speaker, play the film from it. */
export function DubLines({ api, dub, onSeek, setDirty }: { api: Api; dub: Dub; onSeek: (at: number) => void; setDirty: (n: number) => void }) {
  const [texts, setTexts] = useState<Record<number, string>>({});
  const [who, setWho] = useState<Record<number, string>>({});
  const [shown, setShown] = useState(PAGE);
  const lines = useMemo(() => dub.script ?? [], [dub.script]);
  const byI = useMemo(() => new Map(lines.map((l) => [l.i, l])), [lines]);
  const textChanges = Object.entries(texts).filter(([i, v]) => byI.get(Number(i))?.text !== v);
  const whoChanges = Object.entries(who).filter(([i, v]) => byI.get(Number(i))?.speaker !== v);
  const n = textChanges.length + whoChanges.length;
  useEffect(() => setDirty(n), [n, setDirty]);
  const reset = () => {
    setTexts({});
    setWho({});
  };
  const save = useDubChange(dub.id, (body: DubEdit) => api.editDub(dub.id, body), reset);
  const locked = isBusy(dub);
  if (!lines.length) return <p className="px-2.5 py-3 text-sm text-ink-3">{t.dub.noLines}</p>;
  const speakers = dub.speakers.map((s): [string, string] => [s.label, s.who || s.label]);
  const left = lines.length - shown;
  const register = dub.register && t.dub.register(dub.register);
  return (
    <>
      {register && <p className="px-2.5 pb-1.5 text-[12.5px] leading-[18px] text-ink-3">{register}</p>}
      <ul className="grid">
        {lines.slice(0, shown).map((l) => (
          <Line
            key={l.i}
            line={l}
            lang={dub.language ?? undefined}
            text={texts[l.i] ?? l.text}
            speaker={who[l.i] ?? l.speaker}
            speakers={speakers}
            locked={locked}
            onText={(v) => setTexts((d) => ({ ...d, [l.i]: v }))}
            onSpeaker={(v) => setWho((d) => ({ ...d, [l.i]: v }))}
            onSeek={onSeek}
          />
        ))}
      </ul>
      {left > 0 && (
        <Button variant="secondary" size="sm" className="mt-3 ml-2.5" onClick={() => setShown((s) => s + PAGE)}>
          {t.dub.moreLines(Math.min(PAGE, left))}
        </Button>
      )}
      <SaveBar
        n={n}
        pending={save.isPending}
        error={save.error?.message}
        onDiscard={reset}
        onSave={() =>
          save.mutate({
            ...(textChanges.length ? { lines: Object.fromEntries(textChanges) } : {}),
            ...(whoChanges.length ? { speakers_of: Object.fromEntries(whoChanges) } : {}),
          })
        }
      />
    </>
  );
}
