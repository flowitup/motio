import { ArrowSquareOutIcon } from "@phosphor-icons/react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Cover } from "@/components/video-cover";
import type { Clip } from "@/lib/api";
import { openExternal, useEngine } from "@/lib/engine";
import { cn } from "@/lib/utils";
import { ownId } from "@/lib/video";
import { t } from "@/i18n";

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

/** The clip's player, filling its frame: its picture until the player is there, or with a link to the page when the site
 * has no embedded player. Give it `key={clip.id}`, so each video starts from its own picture. */
export function VideoPlayer({ clip }: { clip: Clip }) {
  const { info } = useEngine();
  const [loaded, setLoaded] = useState(false);
  const src = embedUrl(clip, info.status === "ready" ? info.url : "");
  if (!src)
    return (
      <>
        <Cover clip={clip} size="large" className="size-full" imgClassName="opacity-35" />
        <div className="absolute inset-0 flex flex-col items-center justify-center gap-4 p-6 text-center">
          <p className="text-sm">{t.video.noEmbed}</p>
          <Button variant="default" onClick={() => openExternal(clip.url)}>
            <ArrowSquareOutIcon weight="bold" />
            {t.video.watchThere}
          </Button>
        </div>
      </>
    );
  return (
    <>
      <iframe
        src={src}
        title={clip.title || clip.url}
        onLoad={() => setLoaded(true)}
        className="absolute inset-0 size-full border-0"
        allow="autoplay; encrypted-media; fullscreen; picture-in-picture"
        allowFullScreen
        referrerPolicy="strict-origin-when-cross-origin"
      />
      <Cover clip={clip} size="large" className={cn("pointer-events-none absolute inset-0 transition-opacity duration-300", loaded && "opacity-0")} />
    </>
  );
}
