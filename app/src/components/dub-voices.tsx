import { PlayIcon } from "@phosphor-icons/react";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { isBusy } from "@/components/dub-state";
import { Choice, Row } from "@/components/form";
import { Notice } from "@/components/page";
import { SaveBar } from "@/components/save-bar";
import { Button } from "@/components/ui/button";
import type { Api, Dub, DubEdit } from "@/lib/api";
import { useDubChange } from "@/lib/dub";
import { t } from "@/i18n";

/** Who reads the film: the main voice, then one for each speaker. */
export function DubVoices({ api, dub, setDirty }: { api: Api; dub: Dub; setDirty: (n: number) => void }) {
  const voices = useQuery({ queryKey: ["voices"], queryFn: () => api.voices(), staleTime: 10 * 60_000, retry: 0 });
  const [picks, setPicks] = useState<Record<string, string>>({});
  const [main, setMain] = useState<string | null>(null);
  const changes = Object.entries(picks).filter(([k, v]) => (dub.voices[k] ?? "") !== v);
  const mainChanged = main !== null && main !== (dub.main_voice ?? "");
  const n = changes.length + (mainChanged ? 1 : 0);
  useEffect(() => setDirty(n), [n, setDirty]);
  const reset = () => {
    setPicks({});
    setMain(null);
  };
  const save = useDubChange(dub.id, (body: DubEdit) => api.editDub(dub.id, body), reset);
  const list = voices.data ?? [];
  const name = (id: string) => list.find((v) => v.voice_id === id)?.name ?? dub.voice_names[id] ?? id;
  const options: [string, string][] = [["", t.dub.voiceAuto], ...list.map((v): [string, string] => [v.voice_id, [v.name, v.labels.gender, v.labels.accent].filter(Boolean).join(" · ")])];
  // a voice picked before stays readable when the account's list cannot be read
  const withPick = (id: string): [string, string][] => (!id || options.some(([k]) => k === id) ? options : [...options, [id, name(id)]]);
  const listen = (id: string | undefined) => {
    const url = list.find((v) => v.voice_id === id)?.preview_url;
    return (
      <Button variant="ghost" size="icon-sm" disabled={!url} onClick={() => url && void new Audio(url).play().catch(() => {})} title={t.dub.preview} aria-label={t.dub.preview}>
        <PlayIcon weight="fill" />
      </Button>
    );
  };
  const mainPick = main ?? dub.main_voice ?? "";
  return (
    <div className="grid gap-3">
      {voices.error && (
        <Notice tone="danger">
          {t.dub.voicesError} {voices.error.message}
        </Notice>
      )}
      <div className="rounded-[18px] bg-panel px-4">
        <Row label={t.dub.mainVoice} hint={t.dub.mainVoiceHint} className="gap-3">
          <Choice value={mainPick} onChange={setMain} options={withPick(mainPick)} className="w-[190px] min-[1140px]:w-[230px]" />
          {listen(mainPick)}
        </Row>
        {dub.speakers.map((s) => {
          const pick = picks[s.label] ?? dub.voices[s.label] ?? "";
          const used = dub.assigned[s.label];
          return (
            <Row
              key={s.label}
              label={s.who || s.label}
              hint={[t.dub.gender[s.gender], t.dub.speakerLines(s.lines), used && t.dub.voiceUsed(name(used))].filter(Boolean).join(" · ")}
              className="gap-3"
            >
              <Choice value={pick} onChange={(v) => setPicks((d) => ({ ...d, [s.label]: v }))} options={withPick(pick)} className="w-[190px] min-[1140px]:w-[230px]" />
              {listen(pick || used)}
            </Row>
          );
        })}
      </div>
      {!isBusy(dub) && (
        <SaveBar
          n={n}
          pending={save.isPending}
          error={save.error?.message}
          onDiscard={reset}
          onSave={() => save.mutate({ ...(changes.length ? { voices: Object.fromEntries(changes) } : {}), ...(mainChanged ? { main_voice: main ?? "" } : {}) })}
        />
      )}
    </div>
  );
}
