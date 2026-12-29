import { useEffect, useState } from "react";
import { isBusy } from "@/components/dub-state";
import { Pills, Row } from "@/components/form";
import { SaveBar } from "@/components/save-bar";
import { Section } from "@/components/section";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import type { Api, Dub, DubEdit } from "@/lib/api";
import { useDubChange } from "@/lib/dub";
import { t } from "@/i18n";

/** Where the box over the film's own subtitles sits, as parts of the picture's height. */
export type Band = Dub["band"];
const FIRST: NonNullable<Band> = { top: 0.8, height: 0.12 };
const SIZES = ["small", "medium", "large"] as const;
const same = (a: Band, b: Band) => (!a && !b) || (!!a && !!b && Math.abs(a.top - b.top) < 1e-4 && Math.abs(a.height - b.height) < 1e-4);
const pct = (v: number) => Math.round(v * 1000) / 10;

/** The French captions, and the box over the film's own subtitles: drawn on the player while it is set, on this film only. */
export function DubCaptions({ api, dub, band, setBand, setDirty }: { api: Api; dub: Dub; band: Band; setBand: (b: Band) => void; setDirty: (n: number) => void }) {
  const [size, setSize] = useState(dub.caption_size);
  const [burn, setBurn] = useState(dub.burn);
  const n = [size !== dub.caption_size, burn !== dub.burn, !same(band, dub.band)].filter(Boolean).length;
  useEffect(() => setDirty(n), [n, setDirty]);
  const reset = () => {
    setSize(dub.caption_size);
    setBurn(dub.burn);
    setBand(dub.band);
  };
  const save = useDubChange(dub.id, (body: DubEdit) => api.editDub(dub.id, body));
  const setPart = (key: "top" | "height", raw: string) => {
    const v = Number(raw.replace(",", "."));
    if (Number.isFinite(v)) setBand({ ...(band ?? FIRST), [key]: Math.max(0, Math.min(100, v)) / 100 });
  };
  return (
    <div className="grid gap-6">
      <Section title={t.dub.captions}>
        <Row label={t.dub.burn} hint={t.dub.burnHint}>
          <Switch checked={burn} onCheckedChange={setBurn} />
        </Row>
        <Row label={t.dub.captionSize}>
          <Pills label={t.dub.captionSize} value={size} onChange={setSize} options={SIZES.map((s) => [s, t.dub.sizes[s]])} />
        </Row>
      </Section>
      <Section title={t.dub.band}>
        <Row label={t.dub.bandOn} hint={t.dub.bandHint}>
          <Switch checked={!!band} onCheckedChange={(on) => setBand(on ? (dub.band ?? FIRST) : null)} />
        </Row>
        {band && (
          <>
            <Row label={t.dub.bandTop}>
              <Input type="number" min={0} max={95} step={0.5} value={pct(band.top)} onChange={(e) => setPart("top", e.target.value)} className="w-24" />
            </Row>
            <Row label={t.dub.bandHeight}>
              <Input type="number" min={2} max={40} step={0.5} value={pct(band.height)} onChange={(e) => setPart("height", e.target.value)} className="w-24" />
            </Row>
          </>
        )}
      </Section>
      {!isBusy(dub) && (
        <SaveBar
          n={n}
          pending={save.isPending}
          error={save.error?.message}
          onDiscard={reset}
          onSave={() =>
            save.mutate({
              ...(size !== dub.caption_size ? { caption_size: size } : {}),
              ...(burn !== dub.burn ? { burn } : {}),
              ...(same(band, dub.band) ? {} : { band }),
            })
          }
        />
      )}
    </div>
  );
}
