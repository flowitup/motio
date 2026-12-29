import { FilmStripIcon } from "@phosphor-icons/react";
import { useState } from "react";
import type { Clip } from "@/lib/api";
import { cn } from "@/lib/utils";
import { coverOf } from "@/lib/video";

type Size = { w: number; h: number };

/**
 * A video's picture, filling its box. It tries the size it needs, then the picture the site gave; a cover that is gone
 * (TikTok, Douyin and Facebook links expire) leaves a quiet ground. `onSize` tells the picture's real shape.
 */
export function Cover({ clip, size = "card", className, imgClassName, onSize }: {
  clip: Clip;
  size?: "card" | "large";
  className?: string;
  imgClassName?: string;
  onSize?: (s: Size) => void;
}) {
  const urls = [...new Set([coverOf(clip, size), clip.thumbnail])].filter((u): u is string => !!u);
  const [failed, setFailed] = useState<string[]>([]);
  const src = urls.find((u) => !failed.includes(u));
  const next = () => src && setFailed((f) => [...f, src]);
  return (
    <span className={cn("block overflow-hidden bg-blank", className)}>
      {src ? (
        <img
          key={src}
          src={src}
          alt=""
          loading="lazy"
          decoding="async"
          draggable={false}
          referrerPolicy="no-referrer"
          onError={next}
          onLoad={(e) => {
            const { naturalWidth: w, naturalHeight: h } = e.currentTarget;
            // YouTube answers a size it does not have with a grey 120 × 90 picture
            if (w <= 120 && src !== urls.at(-1)) next();
            else onSize?.({ w, h });
          }}
          className={cn("size-full object-cover", imgClassName)}
        />
      ) : (
        <span className="grid size-full place-items-center text-ink-3/50">
          <FilmStripIcon className="size-[28%] max-h-10 max-w-10" />
        </span>
      )}
    </span>
  );
}
