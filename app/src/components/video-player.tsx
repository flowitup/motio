import { ExternalLink } from "lucide-react";
import { ExternalA } from "@/components/external-link";
import type { Clip } from "@/lib/api";
import { useEngine } from "@/lib/engine";
import { cn } from "@/lib/utils";
import { t } from "@/i18n";

const VERTICAL = new Set(["tiktok", "douyin"]);

/** The video's own id on its site: the part of the clip id after "site:". */
const ownId = (c: Clip) => c.id.slice(c.id.indexOf(":") + 1);

/** The site's own embedded player for a clip, or null when it has none that plays inside the app. `engine`: the
 * engine's address. YouTube's player answers "Error 153" without a Referer, and the macOS app's page
 * (tauri://localhost) sends none, so a YouTube video plays inside the engine's small http page (/embed/youtube/). */
export function embedUrl(c: Clip, engine = ""): string | null {
  const id = encodeURIComponent(ownId(c));
  switch (c.site) {
    case "youtube":
      return engine
        ? `${engine}/embed/youtube/${id}?autoplay=1`
        : `https://www.youtube-nocookie.com/embed/${id}?autoplay=1&rel=0&playsinline=1`;
    case "tiktok":
      return `https://www.tiktok.com/player/v1/${id}?autoplay=1&description=1&music_info=1&rel=0`;
    case "bilibili":
      return `https://player.bilibili.com/player.html?bvid=${id}&autoplay=1&high_quality=1&danmaku=0`;
    case "facebook":
      return `https://www.facebook.com/plugins/video.php?href=${encodeURIComponent(c.url)}&show_text=false&autoplay=1`;
    case "douyin":
      return `https://open.douyin.com/player/video?vid=${id}&autoplay=1`;
    default:
      return null; // AcFun, Pear: open the page
  }
}

/** Upright (9:16) for the short-video sites and Facebook reels, wide (16:9) for the rest. */
export const isVertical = (c: Clip) => VERTICAL.has(c.site) || (c.site === "facebook" && c.url.includes("/reel"));

/** The clip's player in a frame of its shape; a link to the original when the site has no embedded player. */
export function VideoPlayer({ clip, className }: { clip: Clip; className?: string }) {
  const { info } = useEngine();
  const src = embedUrl(clip, info.status === "ready" ? info.url : "");
  const frame = cn("w-full overflow-hidden rounded-xl bg-black", isVertical(clip) ? "mx-auto aspect-[9/16] h-[70vh] max-h-[760px] w-auto" : "aspect-video", className);
  if (!src)
    return (
      <div className={cn(frame, "flex flex-col items-center justify-center gap-3 p-6 text-center text-sm text-white/80")}>
        <p>{t.browse.noEmbed}</p>
        <ExternalA href={clip.url} className="inline-flex items-center gap-1 font-medium text-white underline">
          <ExternalLink className="size-4" />
          {t.browse.openBrowser}
        </ExternalA>
      </div>
    );
  return (
    <iframe
      key={clip.id}
      src={src}
      title={clip.title || clip.url}
      className={frame}
      allow="autoplay; encrypted-media; fullscreen; picture-in-picture"
      allowFullScreen
      referrerPolicy="strict-origin-when-cross-origin"
    />
  );
}
