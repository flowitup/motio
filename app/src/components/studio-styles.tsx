import { useQuery } from "@tanstack/react-query";
import { Check, Loader2, Wand2 } from "lucide-react";
import { useMemo, useState } from "react";
import { Input } from "@/components/ui/input";
import type { Api, StudioStyle } from "@/lib/api";
import { cn } from "@/lib/utils";
import { t } from "@/i18n";

/** The Studio's style picker: "Let Claude choose" first, then the 132 styles by collection, with a search box.
 *  `value` is a style id, or "" for "let Claude choose". Styles too large to adapt are shown but cannot be picked. */
export function StudioStyles({ api, value, onChange }: { api: Api; value: string; onChange: (id: string) => void }) {
  const { data, isLoading } = useQuery({ queryKey: ["studio-styles"], queryFn: () => api.studioStyles(), staleTime: 600_000 });
  const [source, setSource] = useState("all");
  const [collection, setCollection] = useState("all");
  const [search, setSearch] = useState("");
  const shown = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (data?.styles ?? []).filter(
      (s) =>
        (source === "all" || s.source === source) &&
        (collection === "all" || s.collection === collection) &&
        (!q || `${s.title} ${s.tagline} ${s.best_for.join(" ")} ${s.id}`.toLowerCase().includes(q)),
    );
  }, [data, source, collection, search]);
  const inSource = (data?.collections ?? []).filter((c) => source === "all" || data?.styles.some((s) => s.collection === c.id && s.source === source));
  if (isLoading || !data) return <Loader2 className="size-4 animate-spin text-muted-foreground" aria-label={t.studioVideo.loading} />;
  const chosen = data.styles.find((s) => s.id === value);
  return (
    <div className="grid gap-3">
      <div className="flex flex-wrap gap-1.5" role="group" aria-label={t.studioVideo.sources}>
        {["all", "explainer-video", "lumreels", "lemo", "stickman"].map((id) => (
          <button
            key={id}
            type="button"
            aria-pressed={source === id}
            onClick={() => {
              setSource(id);
              setCollection("all");
            }}
            className={cn(
              "rounded-md border px-2.5 py-1 text-xs leading-4 font-medium transition-colors",
              source === id ? "border-foreground bg-foreground text-ground" : "text-muted-foreground hover:text-foreground",
            )}
          >
            {t.studioVideo.sourceNames[id]} · {id === "all" ? data.styles.length : data.styles.filter((s) => s.source === id).length}
          </button>
        ))}
      </div>
      <div className="flex flex-wrap gap-1.5" role="group" aria-label={t.studioVideo.collections}>
        {[{ id: "all", title: t.studioVideo.all, count: shownCount(data.styles, source) }, ...inSource].map((c) => (
          <button
            key={c.id}
            type="button"
            aria-pressed={collection === c.id}
            onClick={() => setCollection(c.id)}
            className={cn(
              "rounded-md border px-2.5 py-1 text-xs leading-4 transition-colors",
              collection === c.id ? "border-foreground bg-tint/12 text-foreground" : "text-muted-foreground hover:text-foreground",
            )}
          >
            {c.title} · {c.id === "all" ? c.count : data.styles.filter((x) => x.collection === c.id).length}
          </button>
        ))}
      </div>
      <Input
        value={search}
        onChange={(e) => setSearch(e.target.value)}
        placeholder={t.studioVideo.search}
        aria-label={t.studioVideo.search}
        className="h-10 max-w-[420px]"
      />
      <div className="grid max-h-[420px] grid-cols-2 gap-3 overflow-y-auto pr-1 md:grid-cols-3">
        <StyleTile selected={value === ""} onClick={() => onChange("")}>
          <div className="flex aspect-[9/16] max-h-40 w-full items-center justify-center rounded-md bg-tint/8">
            <Wand2 className="size-6 text-muted-foreground" aria-hidden />
          </div>
          <div className="mt-2 text-[13px] leading-5 font-semibold">{t.studioVideo.auto}</div>
          <div className="text-xs leading-[18px] text-muted-foreground">{t.studioVideo.autoHint}</div>
        </StyleTile>
        {shown.map((s) => (
          <StyleTile key={s.id} selected={value === s.id} disabled={s.heavy} onClick={() => onChange(s.id)}>
            <Preview api={api} style={s} />
            <div className="mt-2 text-[13px] leading-5 font-semibold">{s.title}</div>
            <div className="line-clamp-2 text-xs leading-[18px] text-muted-foreground">{s.heavy ? t.studioVideo.heavy : s.guided ? t.studioVideo.described : s.best_for[0] ?? s.tagline}</div>
          </StyleTile>
        ))}
      </div>
      {chosen && <p className="max-w-[672px] text-xs leading-[18px] text-muted-foreground">{chosen.tagline}</p>}
    </div>
  );
}

function shownCount(styles: StudioStyle[], source: string) {
  return source === "all" ? styles.length : styles.filter((s) => s.source === source).length;
}

function StyleTile({ selected, disabled, onClick, children }: { selected: boolean; disabled?: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      type="button"
      disabled={disabled}
      aria-pressed={selected}
      onClick={onClick}
      className={cn(
        "relative rounded-lg border p-2 text-left transition-colors disabled:cursor-not-allowed disabled:opacity-50",
        selected ? "border-foreground bg-tint/8" : "hover:border-hairline-strong",
      )}
    >
      {selected && <Check className="absolute top-3 right-3 z-10 size-4 rounded-full bg-foreground p-0.5 text-ground" aria-hidden />}
      {children}
    </button>
  );
}

/** The poster of a style when one ships with the app, otherwise its palette. */
function Preview({ api, style }: { api: Api; style: StudioStyle }) {
  const [failed, setFailed] = useState(false);
  if (style.preview && !failed) {
    return <img src={api.studioPreviewUrl(style.id)} alt="" loading="lazy" onError={() => setFailed(true)} className="aspect-[9/16] max-h-40 w-full rounded-md bg-muted object-cover" />;
  }
  return (
    <div className="flex aspect-[9/16] max-h-40 w-full overflow-hidden rounded-md" aria-hidden>
      {style.palette.slice(0, 5).map((c, i) => (
        <span key={`${c}${i}`} className="h-full flex-1" style={{ background: c }} />
      ))}
    </div>
  );
}
