import { CircleNotchIcon, MagicWandIcon, RectangleDashedIcon, XIcon } from "@phosphor-icons/react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type CSSProperties } from "react";
import { isBusy } from "@/components/dub-state";
import { Pills, Row } from "@/components/form";
import { SaveBar } from "@/components/save-bar";
import { Section } from "@/components/section";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import type { Api, Dub, DubBand, DubBox, DubCaptionLook, DubEdit, DubLogo } from "@/lib/api";
import { useDubChange } from "@/lib/dub";
import { t } from "@/i18n";

/** Where the box over the film's own subtitles sits, as parts of the picture's height. */
export type Band = DubBand | null;
export type Boxes = DubBox[];
const FIRST: DubBand = { top: 0.8, height: 0.12 };
const FIRST_LOGO: DubLogo = { corner: "tr", size: 12, opacity: 90 };
const SIZES = ["small", "medium", "large"] as const;
const WIDTHS = ["none", "thin", "normal", "thick"] as const;
const CORNERS = ["tl", "tr", "bl", "br"] as const;
const OUTLINE: Record<DubCaptionLook["width"], number> = { none: 0, thin: 0.05, normal: 0.09, thick: 0.14 };
const close = (a = 0, b = 0) => Math.abs(a - b) < 1e-4;
const sameBand = (a: Band, b: Band) =>
  (!a && !b) || (!!a && !!b && close(a.top, b.top) && close(a.height, b.height) && (a.mode ?? "blur") === (b.mode ?? "blur") && (a.mode !== "solid" || a.color === b.color));
const sameBoxes = (a: Boxes, b: Boxes) => a.length === b.length && a.every((x, k) => close(x.x, b[k].x) && close(x.y, b[k].y) && close(x.w, b[k].w) && close(x.h, b[k].h));
const sameLogo = (a: DubLogo | null, b: DubLogo | null) => (!a && !b) || (!!a && !!b && a.corner === b.corner && a.size === b.size && a.opacity === b.opacity);
const pct = (v: number) => Math.round(v * 1000) / 10;
const num = (raw: string, lo: number, hi: number) => {
  const v = Number(raw.replace(",", "."));
  return Number.isFinite(v) ? Math.max(lo, Math.min(hi, v)) : null;
};

/** A colour well with its #RRGGBB beside it. */
function Colour({ value, onChange, label }: { value: string; onChange: (v: string) => void; label: string }) {
  return (
    <label className="flex items-center gap-2 text-[13px] text-ink-2 tabular-nums">
      <input type="color" aria-label={label} value={value} onChange={(e) => onChange(e.target.value.toUpperCase())} className="size-8 cursor-pointer rounded-lg border border-line bg-transparent p-0.5" />
      {value}
    </label>
  );
}

/** The French caption as it will be drawn, on a dark strip like the film's. */
function Preview({ look, bilingual, size }: { look: DubCaptionLook; bilingual: boolean; size: Dub["caption_size"] }) {
  const px = { small: 17, medium: 20, large: 24 }[size];
  const w = OUTLINE[look.width] * px;
  const stroke = (c: string, r: number): CSSProperties =>
    r ? { WebkitTextStroke: `${r * 2}px ${c}`, paintOrder: "stroke fill", textShadow: `0 0 ${r}px ${c}` } : {};
  return (
    <div aria-label={t.dub.captionPreview} className="grid place-items-center gap-1 rounded-xl bg-[linear-gradient(160deg,#3a4152,#1b1f29)] px-4 py-5 text-center font-semibold">
      {bilingual && (
        <span style={{ color: look.color, fontSize: px * 0.62, ...stroke(look.outline, w * 0.62) }}>{t.dub.previewSource}</span>
      )}
      <span style={{ color: look.color, fontSize: px, ...stroke(look.outline, w) }}>{t.dub.previewLine}</span>
    </div>
  );
}

/** The French captions, the boxes over the source's own subtitles and logo, and the owner's logo. The boxes are drawn
 * on the player while this tab is open; they are for this film only. */
export function DubCaptions({ api, dub, band, setBand, boxes, setBoxes, drawing, setDrawing, setDirty }: {
  api: Api;
  dub: Dub;
  band: Band;
  setBand: (b: Band) => void;
  boxes: Boxes;
  setBoxes: (b: Boxes) => void;
  drawing: boolean;
  setDrawing: (on: boolean) => void;
  setDirty: (n: number) => void;
}) {
  const qc = useQueryClient();
  const [size, setSize] = useState(dub.caption_size);
  const [burn, setBurn] = useState(dub.burn);
  const [look, setLook] = useState<DubCaptionLook>(dub.caption_look);
  const [bilingual, setBilingual] = useState(dub.bilingual);
  const [logo, setLogo] = useState<DubLogo | null>(dub.logo);
  const [note, setNote] = useState<{ what: "subtitles" | "logos"; text: string } | null>(null);
  const saved = dub.delogo ?? [];
  const lookChanged = (Object.keys(look) as (keyof DubCaptionLook)[]).filter((k) => look[k] !== dub.caption_look[k]);
  const n = [
    size !== dub.caption_size,
    burn !== dub.burn,
    !sameBand(band, dub.band),
    ...lookChanged.map(() => true),
    bilingual !== dub.bilingual,
    !sameLogo(logo, dub.logo),
    !sameBoxes(boxes, saved),
  ].filter(Boolean).length;
  useEffect(() => setDirty(n), [n, setDirty]);
  const reset = () => {
    setSize(dub.caption_size);
    setBurn(dub.burn);
    setBand(dub.band);
    setLook(dub.caption_look);
    setBilingual(dub.bilingual);
    setLogo(dub.logo);
    setBoxes(saved);
    setDrawing(false);
  };
  const save = useDubChange(dub.id, (body: DubEdit) => api.editDub(dub.id, body), () => setDrawing(false));
  const find = useMutation({
    mutationFn: (what: "subtitles" | "logos") => api.findOnDub(dub.id, what),
    onSuccess: (r, what) => {
      setNote({ what, text: r.note ?? t.dub.found });
      if (what === "subtitles" && r.band) setBand({ ...r.band, mode: band?.mode ?? "blur", ...(band?.mode === "solid" ? { color: band.color } : {}) });
      if (what === "logos" && r.boxes?.length) setBoxes(r.boxes);
    },
  });
  const file = useRef<HTMLInputElement>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ["dub", dub.id] });
  const upload = useMutation({ mutationFn: (f: File) => api.uploadDubLogo(f), onSuccess: refresh });
  const drop = useMutation({ mutationFn: () => api.deleteDubLogo(), onSuccess: refresh });
  const setBandPart = (key: "top" | "height", raw: string) => {
    const v = num(raw, 0, 100);
    if (v != null) setBand({ ...(band ?? FIRST), [key]: v / 100 });
  };
  const setLogoPart = (key: "size" | "opacity", raw: string, lo: number, hi: number) => {
    const v = num(raw, lo, hi);
    if (v != null) setLogo({ ...(logo ?? FIRST_LOGO), [key]: Math.round(v) });
  };
  const canFind = !!dub.urls.source_file && !isBusy(dub);
  const findButton = (what: "subtitles" | "logos") => (
    <Button variant="secondary" size="sm" disabled={!canFind || find.isPending} onClick={() => find.mutate(what)}>
      {find.isPending && find.variables === what ? <CircleNotchIcon className="animate-spin" /> : <MagicWandIcon weight="bold" />}
      {find.isPending && find.variables === what ? t.dub.finding : t.dub.find}
    </Button>
  );
  const noteOf = (what: "subtitles" | "logos") =>
    (note?.what === what || (find.error && find.variables === what)) && (
      <p role="status" className="pb-3 text-[12.5px] leading-[18px] text-ink-2">
        {find.error && find.variables === what ? find.error.message : note?.text}
      </p>
    );
  return (
    <div className="grid gap-6">
      <Section title={t.dub.captions}>
        <Row label={t.dub.burn} hint={t.dub.burnHint}>
          <Switch checked={burn} onCheckedChange={setBurn} />
        </Row>
        <Row label={t.dub.captionSize}>
          <Pills label={t.dub.captionSize} value={size} onChange={setSize} options={SIZES.map((s) => [s, t.dub.sizes[s]])} />
        </Row>
        <Row label={t.dub.captionColor}>
          <Colour label={t.dub.captionColor} value={look.color} onChange={(color) => setLook({ ...look, color })} />
        </Row>
        <Row label={t.dub.outlineWidth}>
          <Pills label={t.dub.outlineWidth} value={look.width} onChange={(width) => setLook({ ...look, width })} options={WIDTHS.map((w) => [w, t.dub.widths[w]])} />
        </Row>
        {look.width !== "none" && (
          <Row label={t.dub.outlineColor}>
            <Colour label={t.dub.outlineColor} value={look.outline} onChange={(outline) => setLook({ ...look, outline })} />
          </Row>
        )}
        <Row label={t.dub.bilingual} hint={t.dub.bilingualHint}>
          <Switch checked={bilingual} onCheckedChange={setBilingual} />
        </Row>
        <div className="pb-3">
          <Preview look={look} bilingual={bilingual} size={size} />
        </div>
      </Section>
      <Section title={t.dub.band} aside={findButton("subtitles")}>
        {noteOf("subtitles")}
        <Row label={t.dub.bandOn} hint={t.dub.bandHint}>
          <Switch checked={!!band} onCheckedChange={(on) => setBand(on ? (dub.band ?? FIRST) : null)} />
        </Row>
        {band && (
          <>
            <Row label={t.dub.bandMode}>
              <Pills
                label={t.dub.bandMode}
                value={band.mode ?? "blur"}
                onChange={(mode) => setBand(mode === "solid" ? { ...band, mode, color: band.color ?? "#000000" } : { top: band.top, height: band.height })}
                options={(["blur", "solid"] as const).map((m) => [m, t.dub.bandModes[m]])}
              />
            </Row>
            {band.mode === "solid" && (
              <Row label={t.dub.bandColor}>
                <Colour label={t.dub.bandColor} value={band.color ?? "#000000"} onChange={(color) => setBand({ ...band, color })} />
              </Row>
            )}
            <Row label={t.dub.bandTop}>
              <Input type="number" min={0} max={95} step={0.5} value={pct(band.top)} onChange={(e) => setBandPart("top", e.target.value)} className="w-24" />
            </Row>
            <Row label={t.dub.bandHeight}>
              <Input type="number" min={2} max={40} step={0.5} value={pct(band.height)} onChange={(e) => setBandPart("height", e.target.value)} className="w-24" />
            </Row>
          </>
        )}
      </Section>
      <Section title={t.dub.delogo} aside={findButton("logos")}>
        <p className="py-3 text-[12.5px] leading-[18px] text-ink-3">{t.dub.delogoHint}</p>
        {noteOf("logos")}
        <ul className="grid">
          {boxes.map((b, k) => (
            <li key={k} className="flex min-h-[52px] items-center gap-4 border-t border-line py-2">
              <span className="min-w-0 flex-1 text-sm">
                {t.dub.boxN(k + 1)}
                <span className="ml-2 text-[12.5px] text-ink-3 tabular-nums">{t.dub.boxAt(pct(b.x), pct(b.y), pct(b.w), pct(b.h))}</span>
              </span>
              <Button variant="ghost" size="icon-sm" aria-label={t.dub.removeBox} title={t.dub.removeBox} onClick={() => setBoxes(boxes.filter((_, j) => j !== k))}>
                <XIcon weight="bold" />
              </Button>
            </li>
          ))}
          {!boxes.length && <li className="border-t border-line py-3 text-[13px] text-ink-3">{t.dub.noBoxes}</li>}
        </ul>
        <div className="flex items-center gap-3 border-t border-line py-3">
          <Button variant={drawing ? "default" : "secondary"} size="sm" disabled={boxes.length >= 4 || isBusy(dub)} onClick={() => setDrawing(!drawing)}>
            <RectangleDashedIcon weight="bold" />
            {t.dub.draw}
          </Button>
          {drawing && <span className="text-[12.5px] text-ink-2">{t.dub.drawing}</span>}
        </div>
      </Section>
      <Section title={t.dub.myLogo}>
        <div className="flex items-center gap-4 py-3">
          <span className="grid size-16 shrink-0 place-items-center overflow-hidden rounded-xl bg-[repeating-conic-gradient(#2a2e38_0_25%,#20232b_0_50%)] bg-[length:12px_12px]">
            {dub.urls.logo && <img src={api.media(dub.urls.logo) ?? undefined} alt="" className="max-h-full max-w-full object-contain" />}
          </span>
          <div className="min-w-0 flex-1">
            <p className="text-[12.5px] leading-[18px] text-ink-3">{t.dub.myLogoHint}</p>
            <div className="mt-2 flex flex-wrap gap-2">
              <Button variant="secondary" size="sm" disabled={upload.isPending} onClick={() => file.current?.click()}>
                {upload.isPending && <CircleNotchIcon className="animate-spin" />}
                {dub.urls.logo ? t.dub.logoReplace : t.dub.logoPick}
              </Button>
              {dub.urls.logo && (
                <Button variant="ghost" size="sm" disabled={drop.isPending} onClick={() => drop.mutate()}>
                  {t.dub.logoRemove}
                </Button>
              )}
            </div>
            {(upload.error || drop.error) && <p role="alert" className="mt-1 text-[12.5px] text-danger">{(upload.error ?? drop.error)!.message}</p>}
          </div>
          <input
            ref={file}
            type="file"
            accept="image/png,image/jpeg,image/webp"
            hidden
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) upload.mutate(f);
              e.target.value = "";
            }}
          />
        </div>
        <Row label={t.dub.myLogoOn}>
          <Switch checked={!!logo} disabled={!dub.urls.logo && !logo} onCheckedChange={(on) => setLogo(on ? (dub.logo ?? FIRST_LOGO) : null)} />
        </Row>
        {logo && (
          <>
            <Row label={t.dub.corner}>
              <Pills label={t.dub.corner} value={logo.corner} onChange={(corner) => setLogo({ ...logo, corner })} options={CORNERS.map((c) => [c, t.dub.corners[c]])} />
            </Row>
            <Row label={t.dub.logoSize}>
              <Input type="number" min={4} max={30} value={logo.size} onChange={(e) => setLogoPart("size", e.target.value, 4, 30)} className="w-24" />
            </Row>
            <Row label={t.dub.opacity}>
              <Input type="number" min={10} max={100} step={5} value={logo.opacity} onChange={(e) => setLogoPart("opacity", e.target.value, 10, 100)} className="w-24" />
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
              ...(sameBand(band, dub.band) ? {} : { band }),
              ...(lookChanged.length ? { caption_look: Object.fromEntries(lookChanged.map((k) => [k, look[k]])) } : {}),
              ...(bilingual !== dub.bilingual ? { bilingual } : {}),
              ...(sameLogo(logo, dub.logo) ? {} : { logo }),
              ...(sameBoxes(boxes, saved) ? {} : { delogo: boxes.length ? boxes : null }),
            })
          }
        />
      )}
    </div>
  );
}
