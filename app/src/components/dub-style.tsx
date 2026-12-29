import { useEffect, useState } from "react";
import { isBusy } from "@/components/dub-state";
import { Row } from "@/components/form";
import { Chip } from "@/components/page";
import { SaveBar } from "@/components/save-bar";
import { Section } from "@/components/section";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { DUB_STYLES, type Api, type Dub, type DubEdit, type DubSound, type DubStyle } from "@/lib/api";
import { useDubChange } from "@/lib/dub";
import { t } from "@/i18n";

/** The tones Claude can write in, picked as chips (none: natural). */
export function StyleChips({ value, onChange, disabled }: { value: DubStyle[]; onChange: (v: DubStyle[]) => void; disabled?: boolean }) {
  return (
    <div role="group" aria-label={t.dub.styleTitle} className="flex flex-wrap gap-1.5">
      {DUB_STYLES.map((k) => {
        const on = value.includes(k);
        return (
          <Chip key={k} on={on} disabled={disabled} onClick={() => onChange(on ? value.filter((v) => v !== k) : [...value, k])} className="disabled:opacity-50">
            {t.dub.styles[k]}
          </Chip>
        );
      })}
    </div>
  );
}

const LIMITS: Record<Exclude<keyof DubSound, "enhance">, [number, number, number]> = {
  voice: [0, 200, 5],
  background: [0, 200, 5],
  speed: [70, 120, 1],
  pitch: [-4, 4, 0.5],
};

/** A number field kept inside its limits. */
function Num({ value, onChange, k }: { value: number; onChange: (v: number) => void; k: keyof typeof LIMITS }) {
  const [lo, hi, step] = LIMITS[k];
  return (
    <Input
      type="number"
      min={lo}
      max={hi}
      step={step}
      value={value}
      onChange={(e) => {
        const v = Number(e.target.value.replace(",", "."));
        if (Number.isFinite(v)) onChange(Math.max(lo, Math.min(hi, v)));
      }}
      className="w-24"
    />
  );
}

const sameStyle = (a: DubStyle[], b: DubStyle[]) => a.length === b.length && a.every((k) => b.includes(k));

/** The tone of the translation and the sound of the film: on this film; the next film starts with the same sound. */
export function DubStyleTab({ api, dub, setDirty }: { api: Api; dub: Dub; setDirty: (n: number) => void }) {
  const [style, setStyle] = useState<DubStyle[]>(dub.style);
  const [sound, setSound] = useState<DubSound>(dub.sound);
  const changed = (Object.keys(sound) as (keyof DubSound)[]).filter((k) => sound[k] !== dub.sound[k]);
  const n = (sameStyle(style, dub.style) ? 0 : 1) + changed.length;
  useEffect(() => setDirty(n), [n, setDirty]);
  const save = useDubChange(dub.id, (body: DubEdit) => api.editDub(dub.id, body));
  const set = <K extends keyof DubSound>(k: K, v: DubSound[K]) => setSound((s) => ({ ...s, [k]: v }));
  return (
    <div className="grid gap-6">
      <Section title={t.dub.styleTitle}>
        <div className="grid gap-3 py-3">
          <p className="text-[12.5px] leading-[18px] text-ink-3">{t.dub.styleHint}</p>
          <StyleChips value={style} onChange={setStyle} disabled={isBusy(dub)} />
          {!sameStyle(style, dub.style) && dub.lines != null && <p className="text-[12.5px] leading-[18px] text-ink-2">{t.dub.styleRedo}</p>}
        </div>
      </Section>
      <Section title={t.dub.sound}>
        <Row label={t.dub.voiceVolume}>
          <Num k="voice" value={sound.voice} onChange={(v) => set("voice", v)} />
        </Row>
        <Row label={t.dub.backgroundVolume}>
          <Num k="background" value={sound.background} onChange={(v) => set("background", v)} />
        </Row>
        <Row label={t.dub.speed} hint={t.dub.speedHint}>
          <Num k="speed" value={sound.speed} onChange={(v) => set("speed", v)} />
        </Row>
        <Row label={t.dub.pitch} hint={t.dub.pitchHint}>
          <Num k="pitch" value={sound.pitch} onChange={(v) => set("pitch", v)} />
        </Row>
        <Row label={t.dub.enhance} hint={t.dub.enhanceHint}>
          <Switch checked={sound.enhance} onCheckedChange={(v) => set("enhance", v)} />
        </Row>
      </Section>
      {!isBusy(dub) && (
        <SaveBar
          n={n}
          pending={save.isPending}
          error={save.error?.message}
          onDiscard={() => {
            setStyle(dub.style);
            setSound(dub.sound);
          }}
          onSave={() =>
            save.mutate({
              ...(sameStyle(style, dub.style) ? {} : { style }),
              ...(changed.length ? { sound: Object.fromEntries(changed.map((k) => [k, sound[k]])) } : {}),
            })
          }
        />
      )}
    </div>
  );
}
